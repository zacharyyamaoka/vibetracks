"""The test-history producer (docs/peps/0012 §2, §6): the release rule, historical points, backfill, the grid file,
the pytest spool and its filing by ``vt ingest``. Lane P's required builder tests; the frozen acceptance is
tests/test_history_grid_acceptance.py.

    python3 -m pytest -q tests/test_history_producer.py          (from the repo root)

A throwaway machine (HOME, VT_HOME) holds a space whose track notes name a temporary git repo through ``[repos]``. The
repo's main line has a merge, so one commit (``side``) is an ancestor of main but off its first-parent line:

    c1 ── c2 ── m3 ── c4        (main, first parent)
            └─ side ─┘
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from vibetracks.core import check, config as cfg, ingest, init as vt_init, rules, schema
from vibetracks.spec import config as spec_config, grid as grid_mod, history, run as run_mod, spool
from vibetracks.spec.tree import head_of, read_jsonl

REPO = Path(__file__).resolve().parents[1]
PLUGIN_DIR = REPO / "vibetracks" / "spec" / "pytest_plugin"

TESTS = '''import unittest


class Robot(unittest.TestCase):
    def test_reach(self):
        self.assertTrue(True)

    def test_grip(self):
        self.assertEqual(1 + 1, 2)
'''

NOTE = """---
vibe-track: 1
vibe-id: robot
vibe-title: Robot
vibe-kpi: [producers/spec-robot]
vibe-spec:
  repo: github.com/example/robot
  branch: main
  suites:
    unit: {runner: unittest, start: tests, title: Unit tests}
---
The robot.
"""

PY_NOTE = """---
vibe-track: 1
vibe-id: robot-py
vibe-title: Robot (pytest)
vibe-kpi: [producers/spec-robot-py]
vibe-spec:
  repo: github.com/example/robot
  branch: main
  suites:
    pyt: {runner: pytest, start: tests, title: Pytest}
---
The robot under pytest.
"""

DATES = {"c1": "2026-10-01T09:00:00+00:00", "c2": "2026-10-02T09:00:00+00:00", "side": "2026-10-02T12:00:00+00:00",
         "m3": "2026-10-03T09:00:00+00:00", "c4": "2026-10-04T09:00:00+00:00"}


def git(cwd: Path, *args: str, when: str | None = None) -> str:
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0")
    if when:
        env.update(GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
    done = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", str(cwd), *args],
                          capture_output=True, text=True, check=True, env=env)
    return done.stdout.strip()


def snapshot(repo: Path) -> dict:
    """What a backfill must leave exactly as it was: the worktree list, HEAD, its branch, the index and the status."""

    index = repo / ".git" / "index"
    return {"worktrees": git(repo, "worktree", "list", "--porcelain"), "head": git(repo, "rev-parse", "HEAD"),
            "branch": git(repo, "symbolic-ref", "HEAD"), "index": hashlib.sha256(index.read_bytes()).hexdigest(),
            "index_mtime": index.stat().st_mtime_ns, "status": git(repo, "status", "--porcelain")}


class HistoryProducerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="vt-history-")).resolve()
        cls.home = cls.tmp / "home"
        cls.home.mkdir()
        cls.patch = mock.patch.dict(os.environ, {"HOME": str(cls.home), "VT_HOME": str(cls.home / ".vibetracks"),
                                                 "PYTHONDONTWRITEBYTECODE": "1"})
        cls.patch.start()
        for name in ("VIBETRACKS_SPEC_HOME", "VIBETRACKS_WORKSPACE", "VT_PROCESS_ID", "VT_SPOOL", "PYTEST_PLUGINS"):
            os.environ.pop(name, None)
        cls.code = cls.tmp / "code"
        cls.repo = cls.code / "robot"
        (cls.repo / "tests").mkdir(parents=True)
        git(cls.repo, "init", "-q", "-b", "main")
        git(cls.repo, "remote", "add", "origin", "https://github.com/example/robot.git")
        (cls.repo / ".gitignore").write_text("__pycache__/\n")
        (cls.repo / "tests" / "test_robot.py").write_text(TESTS)
        git(cls.repo, "add", "-A")
        git(cls.repo, "commit", "-q", "-m", "c1", when=DATES["c1"])
        (cls.repo / "README.md").write_text("robot\n")
        git(cls.repo, "add", "-A")
        git(cls.repo, "commit", "-q", "-m", "c2", when=DATES["c2"])
        git(cls.repo, "checkout", "-q", "-b", "lane/side")
        (cls.repo / "side.txt").write_text("side\n")
        git(cls.repo, "add", "-A")
        git(cls.repo, "commit", "-q", "-m", "side", when=DATES["side"])
        git(cls.repo, "checkout", "-q", "main")
        git(cls.repo, "merge", "-q", "--no-ff", "-m", "m3", "lane/side", when=DATES["m3"])
        (cls.repo / "CHANGES.md").write_text("c4\n")
        git(cls.repo, "add", "-A")
        git(cls.repo, "commit", "-q", "-m", "c4", when=DATES["c4"])
        cls.sha = {name: git(cls.repo, "rev-parse", ref) for name, ref in
                   (("c1", "main~3"), ("c2", "main~2"), ("side", "lane/side"), ("m3", "main~1"), ("c4", "main"))}
        vt_init.init(person="owner@example.com", scan=[str(cls.code)])
        cls.space = cls.home / "vt" / "home"
        (cls.space / "tracks" / "robot.md").write_text(NOTE)
        (cls.space / "tracks" / "robot-py.md").write_text(PY_NOTE)
        cls.out = cls.space / "producers" / "spec-robot"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.patch.stop()
        subprocess.run(["git", "-C", str(cls.repo), "worktree", "prune"], capture_output=True)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self) -> None:
        for name in ("spec-robot", "spec-robot-py"):
            shutil.rmtree(self.space / "producers" / name, ignore_errors=True)
        shutil.rmtree(spool.spool_dir(), ignore_errors=True)

    def config(self, checkout: Path | None = None) -> spec_config.SpecConfig:
        found = spec_config.read_spec(self.space / "tracks" / "robot.md", checkout=checkout)
        assert found is not None
        return found

    def detached(self, name: str) -> Path:
        """A clean detached worktree of the test repo at commit ``name`` (removed after the test)."""

        path = self.tmp / f"wt-{name}"
        git(self.repo, "worktree", "add", "-q", "--detach", str(path), self.sha[name])
        self.addCleanup(lambda: (subprocess.run(["git", "-C", str(self.repo), "worktree", "remove", "--force",
                                                 str(path)], capture_output=True),
                                 subprocess.run(["git", "-C", str(self.repo), "worktree", "prune"], capture_output=True)))
        return path

    # -- §6.1: the release rule
    def test_a_clean_detached_checkout_on_the_first_parent_line_is_release_and_off_it_lane(self) -> None:
        self.assertEqual(self.sha["c2"], git(self.repo, "rev-parse", "lane/side~1"), "fixture: side forks from c2")
        on_line = self.detached("c2")
        off_line = self.detached("side")
        head = head_of(on_line)
        self.assertEqual((head["branch"], head["dirty"]), ("HEAD", False), "a clean detached checkout")
        self.assertEqual(run_mod.channel_of(head, "main", on_line)[0], "release")
        side = head_of(off_line)
        git(self.repo, "merge-base", "--is-ancestor", self.sha["side"], "main")   # an ancestor of main ...
        self.assertEqual(run_mod.channel_of(side, "main", off_line)[0], "lane", "... but off the first-parent line")
        (on_line / "scratch.txt").write_text("dirty\n")
        self.assertEqual(run_mod.channel_of(head_of(on_line), "main", on_line)[0], "lane", "a dirty tree never counts")
        self.assertEqual(run_mod.channel_of(head_of(self.repo), "main", self.repo)[0], "release", "main itself")

    def test_a_lane_branch_at_mains_tip_is_lane_and_a_detached_checkout_there_is_release(self) -> None:
        # WHY (P8 and the round-2 rule): only the release branch itself or a detached HEAD can be release
        lane = self.tmp / "wt-lane-at-tip"
        git(self.repo, "worktree", "add", "-q", "-b", "lane/at-tip", str(lane), "main")
        self.addCleanup(lambda: (subprocess.run(["git", "-C", str(self.repo), "worktree", "remove", "--force",
                                                 str(lane)], capture_output=True),
                                 subprocess.run(["git", "-C", str(self.repo), "worktree", "prune"], capture_output=True),
                                 subprocess.run(["git", "-C", str(self.repo), "branch", "-q", "-D", "lane/at-tip"],
                                                capture_output=True)))
        head = head_of(lane)
        self.assertEqual((head["sha"], head["branch"], head["dirty"]), (self.sha["c4"], "lane/at-tip", False))
        channel, why = run_mod.channel_of(head, "main", lane)
        self.assertEqual(channel, "lane", "a clean lane branch at main's tip is still a lane")
        self.assertEqual(why, "lane run (shown, never counted): on lane/at-tip, not main")
        detached = self.detached("c4")
        self.assertEqual(head_of(detached)["sha"], self.sha["c4"], "the same sha")
        self.assertEqual(run_mod.channel_of(head_of(detached), "main", detached)[0], "release")

    # -- §6.1: a historical release point is at its commit's time
    def test_a_historical_release_run_carries_the_commit_time_and_run_t(self) -> None:
        old = self.detached("c2")
        done = run_mod.run_spec(self.config(old), ["unit"], say=lambda _text: None)
        row = done["rows"][0]
        commit_t = git(self.repo, "show", "-s", "--format=%cI", self.sha["c2"])
        self.assertEqual(row["facets"]["channel"], "release")
        self.assertEqual(row["t"], commit_t, "t is the commit's committer time")
        self.assertIn("run_t", row["facets"], "the run's own start is kept beside it")
        self.assertGreater(grid_mod._epoch(row["facets"]["run_t"]), grid_mod._epoch(commit_t))
        series = read_jsonl(self.out / "kpi_series.jsonl")
        mine = [p for p in series if p["kpi"] in ("checks_passing", "passing_unit") and not p.get("slice")]
        self.assertTrue(mine)
        for point in mine:
            self.assertEqual(point["t"], commit_t, f"{point['kpi']} is a point at the commit, never the latest")
            self.assertEqual(point["source"]["run_t"], row["facets"]["run_t"])
        # a live run of the tip keeps its own time
        live = run_mod.run_spec(self.config(), ["unit"], say=lambda _text: None)["rows"][0]
        self.assertNotIn("run_t", live["facets"])
        self.assertNotEqual(live["t"], git(self.repo, "show", "-s", "--format=%cI", self.sha["c4"]))

    # -- §2.3 / §6.7: backfill
    def test_backfill_runs_each_commit_once_writes_one_kpi_batch_and_leaves_the_checkout_alone(self) -> None:
        config = self.config()
        before = snapshot(self.repo)
        done = run_mod.run_backfill(config, say=lambda _text: None)
        self.assertEqual(snapshot(self.repo), before, "worktree list, HEAD, branch, index and status unchanged")
        self.assertIsNone(done["stopped"])
        runs = read_jsonl(self.out / "runs_table.jsonl")
        line = [self.sha[name][:12] for name in ("c1", "c2", "m3", "c4")]
        self.assertEqual([r["facets"]["sha"] for r in runs], line, "each first-parent commit once, oldest first")
        self.assertNotIn(self.sha["side"][:12], [r["facets"]["sha"] for r in runs], "never a second-parent commit")
        self.assertEqual({r["facets"]["channel"] for r in runs}, {"release"})
        for run, name in zip(runs[:3], ("c1", "c2", "m3")):
            self.assertEqual(run["t"], git(self.repo, "show", "-s", "--format=%cI", self.sha[name]),
                             f"{name}: t is the commit's time")
            self.assertIn("run_t", run["facets"])
        self.assertNotIn("run_t", runs[3]["facets"], "the tip's run is live: its own time")
        series = read_jsonl(self.out / "kpi_series.jsonl")
        for kpi in grid_mod.HEALTH:
            self.assertEqual(sum(1 for p in series if p["kpi"] == kpi), 1, f"one {kpi} point for the whole batch")
        green = next(p for p in series if p["kpi"] == "main_green")
        self.assertEqual((green["value"], green["n"]), (1.0, 4))
        base = run_mod.backfill_home() / "github.com" / "example" / "robot"
        self.assertTrue(str(base).startswith(str(self.home / ".cache" / "vibetracks" / "backfill")))
        self.assertEqual(list(base.iterdir()) if base.exists() else [], [], "every worktree removed")
        doc = json.loads((self.out / grid_mod.GRID_FILE).read_text())
        self.assertEqual([c["sha"] for c in doc["commits"]], line)
        self.assertEqual({c["state"] for c in doc["commits"]}, {"green"})
        # idempotent: nothing left to run, nothing written
        again = run_mod.run_backfill(config, say=lambda _text: None)
        self.assertEqual((again["rows"], again["plan"]), ([], []))
        self.assertEqual(read_jsonl(self.out / "kpi_series.jsonl"), series, "a second backfill adds no batch")
        self.assertEqual(snapshot(self.repo), before)

    def test_a_backfill_after_a_live_tip_run_never_becomes_the_latest(self) -> None:
        config = self.config()
        live = run_mod.run_spec(config, ["unit"], say=lambda _text: None)["rows"][0]
        said: list[str] = []
        done = run_mod.run_backfill(config, commits=3, say=said.append)
        self.assertEqual([sha for sha, _suites in done["plan"]], [self.sha["c2"], self.sha["m3"]], "two old commits")
        runs = read_jsonl(self.out / "runs_table.jsonl")
        self.assertEqual(runs[-1]["facets"]["sha"], self.sha["m3"][:12], "file order alone would pick the backfill")
        self.assertEqual(sum(1 for line in said if line.startswith("feature tree")), 1, "one tree write per batch")
        tree = json.loads((self.out / "tree.json").read_text())
        self.assertEqual(tree["suites"][0]["run"]["run_id"], live["run_id"], "the tip run stays the suite's latest")
        point = next(p for p in run_mod.series_points(config, self.out, run_mod.now_iso(), "lane", channel="release")
                     if p["kpi"] == "checks_passing" and not p.get("slice"))
        self.assertEqual(point["source"]["run_ids"], [live["run_id"]], "the next checks_passing point is over it")
        headline = rules.headline_points(read_jsonl(self.out / "kpi_series.jsonl"), "checks_passing", "release")
        self.assertEqual(headline[-1]["source"]["run_ids"], [live["run_id"]], "and the headline's latest point too")
        # the files that carry run_t (source.run_t on points, facets.run_t on runs) are the contracts, strictly
        self.assertTrue(any("run_t" in (p.get("source") or {}) for p in read_jsonl(self.out / "kpi_series.jsonl")))
        self.assertTrue(any("run_t" in r["facets"] for r in runs))
        code, report, _args = check.run([str(self.space), "--strict"])
        self.assertEqual((code, report.count("error")), (0, 0), [p.as_dict() for p in report.problems])

    def test_the_cli_backfill_runs_and_says_what_it_did(self) -> None:
        env = {**os.environ, "PYTHONPATH": str(REPO)}
        done = subprocess.run([sys.executable, "-m", "vibetracks", "spec", "backfill", "robot", "--commits", "2"],
                              cwd=str(self.tmp), env=env, capture_output=True, text=True, timeout=300)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("backfill: 2 suite run(s) at 2 commit(s)", done.stdout)
        self.assertEqual([r["facets"]["sha"] for r in read_jsonl(self.out / "runs_table.jsonl")],
                         [self.sha["m3"][:12], self.sha["c4"][:12]])

    def test_a_backfill_alone_gives_no_time_to_signal_for_the_replayed_commits(self) -> None:
        # WHY (found on bam_ruckig, 2026-10-25): replays days later read as 14,965 min; a replay is history, not signal
        env = {**os.environ, "PYTHONPATH": str(REPO)}
        done = subprocess.run([sys.executable, "-m", "vibetracks", "spec", "backfill", "robot"],
                              cwd=str(self.tmp), env=env, capture_output=True, text=True, timeout=300)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        doc = json.loads((self.out / grid_mod.GRID_FILE).read_text())
        replayed, tip = doc["commits"][:-1], doc["commits"][-1]
        self.assertEqual([c["sha"] for c in replayed], [self.sha[name][:12] for name in ("c1", "c2", "m3")])
        self.assertEqual({c["state"] for c in replayed}, {"green"}, "a replay still decides the commit's state")
        self.assertEqual([c["first_run_t"] for c in replayed], [None] * 3, "no live run, no signal time")
        self.assertIsNotNone(tip["first_run_t"], "the tip's run is live")
        only_replays = next(p for p in grid_mod.health_points({**doc, "commits": replayed}, "2026-10-25T12:00:00+00:00")
                            if p["kpi"] == "time_to_signal_min")
        self.assertEqual((only_replays["value"], only_replays["status"]), (None, "not_measured"))
        flaky = next(p for p in grid_mod.health_points({**doc, "commits": replayed}, "2026-10-25T12:00:00+00:00")
                     if p["kpi"] == "flaky_tests")
        self.assertEqual(flaky["value"], 0, "a window of replays is still tested")
        whole = next(p for p in read_jsonl(self.out / "kpi_series.jsonl") if p["kpi"] == "time_to_signal_min")
        self.assertEqual(whole["n"], 1, "only the tip's live run is a signal")

    # -- §6.2: the grid file
    def test_the_grid_file_is_not_rewritten_when_only_generated_at_changes(self) -> None:
        config = self.config()
        run_mod.run_spec(config, ["unit"], say=lambda _text: None)
        path = self.out / grid_mod.GRID_FILE
        path.unlink()
        first = run_mod.write_history(config, generated_at="2026-10-25T10:00:00+00:00")
        self.assertTrue(first[1])
        stat = path.stat()
        second = run_mod.write_history(config, generated_at="2026-10-25T11:00:00+00:00")
        self.assertFalse(second[1], "same content: not written")
        self.assertEqual((path.stat().st_mtime_ns, path.stat().st_ino), (stat.st_mtime_ns, stat.st_ino))
        self.assertEqual(json.loads(path.read_text())["generated_at"], "2026-10-25T10:00:00+00:00")
        run_mod.run_spec(config, ["unit"], say=lambda _text: None)   # a new run id in the cell's run_ids: written
        self.assertNotEqual(path.stat().st_ino, stat.st_ino)

    def test_vt_check_strict_accepts_a_producer_folder_with_the_grid(self) -> None:
        config = self.config()
        run_mod.run_spec(config, ["unit"], say=lambda _text: None)
        doc = json.loads((self.out / grid_mod.GRID_FILE).read_text())
        self.assertEqual(schema.validator("vt-spec-history-grid-1").errors(doc), [])
        code, report, _args = check.run([str(self.out), "--strict"])
        self.assertEqual((code, report.count("error")), (0, 0), [p.as_dict() for p in report.problems])
        catalog = json.loads((self.out / "kpi_catalog.json").read_text())
        levels = {k["id"]: (k["level"], k.get("parent"), k.get("headline_role"), "aggregate" in k)
                  for k in catalog["kpis"]}
        self.assertEqual(levels["main_green"], (0, None, "release", True))
        self.assertEqual(levels["checks_passing"], (1, "main_green", "release", True))
        for kpi in ("red_broken", "red_flaky_only", "time_to_signal_min", "flaky_tests"):
            self.assertEqual(levels[kpi], (1, "main_green", "release", True))
        self.assertEqual(next(k for k in catalog["kpis"] if k["id"] == "main_green")["target"], 1.0)
        self.assertEqual(catalog["gates"], [], "main_green is a target line, not a gate")
        broken = dict(doc, commits=[dict(doc["commits"][0], state="red")])
        (self.out / grid_mod.GRID_FILE).write_text(json.dumps(broken))
        code, report, _args = check.run([str(self.out), "--strict"])
        self.assertEqual(code, 1, "a grid that is not the contract is refused")

    # -- §2.4 / §6.5: the spool
    def plugin(self):
        sys.path.insert(0, str(PLUGIN_DIR))
        self.addCleanup(sys.path.remove, str(PLUGIN_DIR))
        import vt_pytest_json  # noqa: PLC0415 - a top-level module on the plugin's own path
        return vt_pytest_json

    def spool_recorder(self, plugin):
        config = SimpleNamespace(rootpath=self.repo, invocation_params=SimpleNamespace(dir=self.repo, args=("tests",)))
        recorder = plugin._Spool(config)
        recorder.rows["tests/test_robot.py::test_reach"] = {
            "id": "tests/test_robot.py::test_reach", "title": "test_reach", "class": None, "file": "tests/test_robot.py",
            "line": 5, "features": [], "status": "fail", "duration_s": 0.1, "message": "AssertionError: 3 != 4",
            "attempt": 1, "failure_hash": None}
        return recorder

    def test_the_spool_file_is_written_atomically(self) -> None:
        plugin = self.plugin()
        recorder = self.spool_recorder(plugin)
        calls = []
        real = os.replace

        def replace(src, dst):
            calls.append((Path(src), Path(dst)))
            self.assertTrue(Path(src).is_file(), "the whole file exists before the rename")
            real(src, dst)

        with mock.patch.object(plugin.os, "replace", replace):
            recorder.pytest_sessionfinish(None, 1)
        self.assertFalse(recorder.broken)
        self.assertEqual(len(calls), 1)
        (src, dst), = calls
        self.assertEqual((src.parent, dst.parent), (spool.spool_dir(), spool.spool_dir()))
        self.assertTrue(src.name.startswith(".") and src.name.endswith(".tmp"), "a hidden temp file beside it")
        self.assertEqual([p.name for p in spool.spool_dir().iterdir()], [dst.name], "no temp file left")
        doc = json.loads(dst.read_text())
        self.assertEqual((doc["sha"], doc["branch"], doc["dirty"]), (self.sha["c4"], "main", False))
        self.assertEqual((doc["rootdir"], doc["invocation"]), (".", ["tests"]))
        self.assertEqual(doc["checks"][0]["failure_hash"], plugin.failure_hash("AssertionError: 7 != 8"),
                         "digits blanked: one cause, one hash")
        # a failed rename leaves nothing, raises nothing
        failing = self.spool_recorder(plugin)
        dst.unlink()
        with mock.patch.object(plugin.os, "replace", side_effect=OSError("disk full")):
            failing.pytest_sessionfinish(None, 1)
        self.assertTrue(failing.broken)
        self.assertEqual(list(spool.spool_dir().iterdir()), [], "no spool file, no temp file")

    def test_an_unmatched_spool_file_is_kept_and_counted_by_vt_check(self) -> None:
        folder = spool.spool_dir()
        folder.mkdir(parents=True)
        elsewhere = self.tmp / "not-a-repo"
        elsewhere.mkdir(exist_ok=True)
        doc = {"schema": spool.SPOOL_SCHEMA, "summary": {}, "checks": [{"id": "t.py::t", "title": "t", "file": "t.py",
                                                                         "status": "pass"}],
               "sha": None, "branch": None, "dirty": None, "host": None, "attempt": 1, "t_start": None, "t_end": None,
               "repo_top": str(elsewhere), "rootdir": ".", "invocation": ["t.py"]}
        (folder / "20261025T120000000000Z-1.json").write_text(json.dumps(doc))
        stale = folder / spool.UNMATCHED / "20261001T120000000000Z-2.json"
        stale.parent.mkdir()
        stale.write_text(json.dumps(doc))
        notes = spool.drain(cfg.read_config())
        self.assertFalse((folder / "20261025T120000000000Z-1.json").exists())
        self.assertEqual([p.name for p in spool.unmatched_files()], ["20261025T120000000000Z-1.json"],
                         "kept in unmatched/, and one older than 7 days deleted")
        self.assertIn("1 matched no track", " ".join(notes))
        _code, report, _args = check.run([str(self.out.parent)])
        found = [p for p in report.problems if p.where == "spool/pytest"]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].level, "warning")
        self.assertIn("1 pytest spool file(s) matched no track", found[0].what)

    def test_vt_ingest_files_a_real_spooled_pytest_run_under_its_track(self) -> None:
        env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTEST_", "VT_"))}
        env.update(HOME=str(self.home), VT_HOME=str(self.home / ".vibetracks"), PYTHONPATH=str(PLUGIN_DIR),
                   PYTEST_PLUGINS="vt_pytest_json", PYTHONDONTWRITEBYTECODE="1")
        done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"],
                              cwd=self.repo, env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(len(list(spool.spool_dir().glob("*.json"))), 1)
        result = ingest.run_once(poll=False)
        self.assertIn("pytest spool: 1 → robot-py/pyt", " ".join(result.notes))
        self.assertEqual(list(spool.spool_dir().glob("*.json")), [], "the spool file is deleted once filed")
        out = self.space / "producers" / "spec-robot-py"
        row, = read_jsonl(out / "runs_table.jsonl")
        self.assertEqual((row["facets"]["suite"], row["facets"]["origin"], row["facets"]["sha"]),
                         ("pyt", "pytest-spool", self.sha["c4"][:12]))
        self.assertEqual(row["facets"]["channel"], "release", "a clean checkout of main's tip (PEP 0012 §6.1)")
        self.assertEqual(row["metrics"]["passed"], 2)
        items = read_jsonl(out / row["items"]["path"])
        self.assertEqual(sorted(i["item_id"] for i in items), ["pyt:tests/test_robot.py::Robot::test_grip",
                                                                "pyt:tests/test_robot.py::Robot::test_reach"])
        self.assertTrue(all(i["attempt"] == 1 for i in items))
        self.assertNotIn(str(self.tmp), json.dumps(row) + json.dumps(items), "no absolute path is filed")
        self.assertTrue((out / grid_mod.GRID_FILE).is_file())
        self.assertFalse((self.out / "runs_table.jsonl").exists(), "the unittest track takes no pytest run")



BUG_TEST = '''import unittest
from pathlib import Path

from vibetracks.spec.marks import proves

ROOT = Path(__file__).resolve().parents[1]


class Gripper(unittest.TestCase):
    @proves("GR-1", purpose="The gripper lets go of the part when told", bug="the gripper never lets go",
            reported="2026-10-20", source="chat")
    def test_release(self):
        self.assertEqual((ROOT / "STATE.txt").read_text().strip(), "green")
'''

GRIPPER_NOTE = """---
vibe-track: 1
vibe-id: gripper
vibe-title: Gripper
vibe-kpi: [producers/spec-gripper]
vibe-spec:
  repo: github.com/example/gripper
  branch: main
  suites:
    unit: {runner: unittest, start: tests, title: Unit tests}
---
The gripper.
"""


class RedFirstOrderTest(unittest.TestCase):
    """history.json's red-first stamps after a backfill (docs/peps/0007 addendum "Views and debug runs" §6; PEP 0012
    §6.1). The definition: a bug test's first red is its first failing run, its first green the first passing run
    after that red, and "never seen red" means no run has seen it fail. "First" is ambiguous once old commits are run
    late; read in code order (the release line), it stays truthful: any red seen anywhere is a red, and the fix is
    compared with the commit that first showed the bug, never with a later one.

        m1 green ── m2 green ── m3 RED ── m4 RED ── m5 green       (main, first parent)
        recorded:  m4 (live, red) → m5 (live, green) → backfill m2 (green), m3 (red)
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="vt-redfirst-")).resolve()
        cls.home = cls.tmp / "home"
        cls.home.mkdir()
        cls.patch = mock.patch.dict(os.environ, {"HOME": str(cls.home), "VT_HOME": str(cls.home / ".vibetracks"),
                                                 "PYTHONDONTWRITEBYTECODE": "1"})
        cls.patch.start()
        for name in ("VIBETRACKS_SPEC_HOME", "VIBETRACKS_WORKSPACE", "VT_PROCESS_ID", "VT_SPOOL", "PYTEST_PLUGINS"):
            os.environ.pop(name, None)
        cls.code = cls.tmp / "code"
        cls.repo = cls.code / "gripper"
        (cls.repo / "tests").mkdir(parents=True)
        git(cls.repo, "init", "-q", "-b", "main")
        git(cls.repo, "remote", "add", "origin", "https://github.com/example/gripper.git")
        (cls.repo / ".gitignore").write_text("__pycache__/\n")
        (cls.repo / "tests" / "test_gripper.py").write_text(BUG_TEST)
        cls.sha: dict[str, str] = {}
        for day, (name, state) in enumerate((("m1", "green"), ("m2", "green"), ("m3", "red"), ("m4", "red")), start=1):
            cls.commit(name, state, day)
        vt_init.init(person="owner@example.com", scan=[str(cls.code)])
        cls.space = cls.home / "vt" / "home"
        (cls.space / "tracks" / "gripper.md").write_text(GRIPPER_NOTE)
        cls.out = cls.space / "producers" / "spec-gripper"

    @classmethod
    def commit(cls, name: str, state: str, day: int) -> None:
        (cls.repo / "STATE.txt").write_text(state + "\n")
        (cls.repo / "LOG.txt").write_text(name + "\n")
        git(cls.repo, "add", "-A")
        git(cls.repo, "commit", "-q", "-m", name, when=f"2026-10-{10 + day:02d}T09:00:00+00:00")
        cls.sha[name] = git(cls.repo, "rev-parse", "HEAD")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.patch.stop()
        subprocess.run(["git", "-C", str(cls.repo), "worktree", "prune"], capture_output=True)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_a_backfilled_older_red_is_the_first_red_and_the_fix_stays_the_first_green(self) -> None:
        config = spec_config.read_spec(self.space / "tracks" / "gripper.md")
        quiet = lambda _text: None  # noqa: E731
        red = run_mod.run_spec(config, ["unit"], say=quiet)["rows"][0]                 # live at m4: red
        self.assertEqual((red["facets"]["sha"], red["metrics"]["failed"]), (self.sha["m4"][:12], 1))
        self.commit("m5", "green", 5)
        green = run_mod.run_spec(config, ["unit"], say=quiet)["rows"][0]               # live at m5: green
        self.assertEqual((green["facets"]["sha"], green["metrics"]["passed"]), (self.sha["m5"][:12], 1))
        done = run_mod.run_backfill(config, commits=4, say=quiet)                      # m2 green, then m3 red
        self.assertEqual([sha for sha, _suites in done["plan"]], [self.sha["m2"], self.sha["m3"]])
        held = json.loads((self.out / "history.json").read_text())
        entry, = held["checks"].values()
        sha_of = (lambda stamp: stamp["sha"] if stamp else None)
        self.assertEqual(sha_of(entry["first_red"]), self.sha["m3"][:12], "the earliest red on the line, not the first "
                         "red recorded (m4)")
        self.assertEqual(sha_of(entry["first_green"]), self.sha["m5"][:12], "the fix: the first pass after that red")
        self.assertEqual(sha_of(entry["first_seen_green"]), self.sha["m2"][:12], "the earliest pass on the line")
        verdict = history.verdict(entry)
        self.assertFalse(verdict["never_red"])
        line = grid_mod.line_positions(self.repo, "main")
        self.assertLess(line[entry["first_red"]["sha"]], line[entry["first_green"]["sha"]], "never green before red")
        self.assertIs(verdict["changed_with_fix"], False, "both stamps hashed the test file as it ran; it never changed")
        tree = json.loads((self.out / "tree.json").read_text())
        self.assertEqual(tree["suites"][0]["run"]["run_id"], green["run_id"], "m5's run is still the latest")


if __name__ == "__main__":
    unittest.main()
