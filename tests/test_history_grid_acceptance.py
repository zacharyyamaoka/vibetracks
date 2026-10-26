"""Acceptance for test history (V1 grid, V4 ledger data, V2 health KPIs). FROZEN: builders may not edit this file.

Zach, 2026-10-25: commits on the x-axis, "easy to identify if there was an exact point where things started to go
badly"; "working towards like 100% green at all times". Semantics: SPEC-test-history.md §1 (docs/peps/0012 at merge).

Fixture: 12 first-parent commits c01..c12, one suite "tests", three tests:
  t_ok      passes wherever it runs
  t_broken  fails from c09 on (c08 never ran, so the gap is [c08])
  t_flaky   one failing and one passing run at c05 and at c10
c03's run errored on import for every test (infra). A dirty lane run at c06 fails t_ok and must change nothing.
"""

import json
import os
import statistics
import subprocess
import sys
import tempfile
import textwrap
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from vibetracks.spec import grid as grid_mod

T0 = datetime(2026, 10, 20, 9, 0, tzinfo=timezone.utc)
DELAYS_MIN = [10, 12, 13, 14, 16, 18, 20, None, 22, 24, 26, 28]   # first counted run after each commit; c08 untested


def sha(i: int) -> str:
    return f"{i:02d}" + "a" * 10


def commits(n: int = 12) -> list[dict]:
    return [{"sha": sha(i), "title": f"commit {i}", "t": (T0 + timedelta(hours=6 * i)).isoformat(), "author": "agent"}
            for i in range(1, n + 1)]


def run(run_id: str, i: int, start: datetime, channel: str = "release", dirty: bool = False) -> dict:
    return {"schema": "vt-run/1", "run_id": run_id, "t": start.isoformat(),
            "facets": {"suite": "tests", "channel": channel, "sha": sha(i), "dirty": dirty,
                       "branch": "main" if channel == "release" else "claude/lane"}, "metrics": {}}


def item(test: str, status: str, message: str | None = None) -> dict:
    return {"item_id": f"tests/test_x.py::{test}", "title": test, "file": "tests/test_x.py", "suite": "tests",
            "status": status, "message": message}


def fixture(n_commits: int = 12):
    cs = commits(n_commits)
    runs: list[dict] = []
    items: dict[str, list[dict]] = {}
    offset = n_commits - 12   # the 12-commit story sits on the newest 12 commits
    for k in range(1, 13):
        i = k + offset
        delay = DELAYS_MIN[k - 1]
        if delay is None:
            continue
        start = datetime.fromisoformat(cs[i - 1]["t"]) + timedelta(minutes=delay)
        rid = f"r{i:02d}"
        runs.append(run(rid, i, start))
        if k == 3:
            items[rid] = [item(t, "error", "ImportError: libGL.so.1: cannot open shared object file")
                          for t in ("t_ok", "t_broken", "t_flaky")]
            continue
        items[rid] = [item("t_ok", "pass"),
                      item("t_broken", "fail" if k >= 9 else "pass", "AssertionError: joint 3 exceeds limit" if k >= 9 else None),
                      item("t_flaky", "fail" if k in (5, 10) else "pass", "TimeoutError: took 31.2 s" if k in (5, 10) else None)]
        if k in (5, 10):   # a second counted run at the same sha where the flaky test passes
            rid2 = f"r{i:02d}b"
            runs.append(run(rid2, i, start + timedelta(minutes=30)))
            items[rid2] = [item("t_ok", "pass"), item("t_broken", "fail" if k >= 9 else "pass", "AssertionError" if k >= 9 else None),
                           item("t_flaky", "pass")]
    lane_i = 6 + offset
    lane_start = datetime.fromisoformat(cs[lane_i - 1]["t"]) + timedelta(minutes=5)
    runs.append(run("lane06", lane_i, lane_start, channel="lane", dirty=True))
    items["lane06"] = [item("t_ok", "fail", "lane breakage"), item("t_broken", "fail"), item("t_flaky", "fail")]
    return cs, runs, items


def by_id(grid: dict) -> dict:
    return {t["id"].rsplit("::", 1)[-1]: t for t in grid["tests"]}


def states(grid: dict) -> dict:
    return {c["sha"]: c["state"] for c in grid["commits"]}


def kpis(points: list[dict]) -> dict:
    return {p["kpi"]: p["value"] for p in points if not p.get("slice")}


class GridAcceptance(unittest.TestCase):
    def setUp(self):
        self.cs, self.runs, self.items = fixture()
        self.grid = grid_mod.build_grid(self.cs, self.runs, self.items, window=30)

    def test_schema_and_commit_order(self):
        self.assertEqual(self.grid["schema"], "vt-spec-history-grid/1")
        self.assertEqual([c["sha"] for c in self.grid["commits"]], [c["sha"] for c in self.cs], "oldest → newest, first-parent order kept")

    def test_first_red_last_green_and_gap(self):
        t = by_id(self.grid)["t_broken"]
        for i in range(9, 13):
            self.assertEqual(t["cells"][sha(i)], "fail")
        self.assertEqual(t["first_red"], sha(9))
        self.assertEqual(t["last_green"], sha(7))
        self.assertEqual(t["gap"], [sha(8)])
        self.assertNotIn(sha(8), t["cells"], "an untested commit has no cell")

    def test_flaky_is_its_own_state_and_not_broken(self):
        t = by_id(self.grid)["t_flaky"]
        self.assertEqual(t["cells"][sha(5)], "flaky")
        self.assertEqual(t["cells"][sha(10)], "flaky")
        self.assertEqual(states(self.grid)[sha(5)], "flaky_only")
        self.assertEqual(states(self.grid)[sha(10)], "broken", "a commit with a real failure is broken even if it also has a flake")

    def test_infra_is_not_red(self):
        for name in ("t_ok", "t_broken", "t_flaky"):
            self.assertEqual(by_id(self.grid)[name]["cells"][sha(3)], "infra")
        self.assertEqual(states(self.grid)[sha(3)], "undecided")

    def test_commit_states(self):
        expected = {1: "green", 2: "green", 3: "undecided", 4: "green", 5: "flaky_only", 6: "green", 7: "green",
                    8: "undecided", 9: "broken", 10: "broken", 11: "broken", 12: "broken"}
        self.assertEqual(states(self.grid), {sha(i): s for i, s in expected.items()})

    def test_lane_runs_change_nothing(self):
        self.assertEqual(by_id(self.grid)["t_ok"]["cells"][sha(6)], "pass")
        self.assertIn("lane06", [r["run_id"] for r in self.grid["lane_runs"]])
        without = [r for r in self.runs if r["run_id"] != "lane06"]
        alone = grid_mod.build_grid(self.cs, without, self.items, window=30)
        strip = lambda g: {k: v for k, v in g.items() if k not in ("lane_runs", "generated_at")}
        self.assertEqual(strip(self.grid), strip(alone))

    def test_health_kpis(self):
        values = kpis(grid_mod.health_points(self.grid, "2026-10-25T12:00:00+00:00"))
        self.assertAlmostEqual(values["main_green"], 0.5)
        self.assertAlmostEqual(values["red_broken"], 0.4)
        self.assertAlmostEqual(values["red_flaky_only"], 0.1)
        self.assertEqual(values["flaky_tests"], 1)
        decided_delays = [10, 12, 14, 16, 18, 20, 22, 24, 26, 28]   # c03 infra and c08 untested are not decided
        self.assertAlmostEqual(values["time_to_signal_min"], statistics.median(decided_delays))

    def test_window_keeps_newest_30(self):
        cs, runs, items = fixture(n_commits=40)
        g = grid_mod.build_grid(cs, runs, items, window=30)
        self.assertEqual([c["sha"] for c in g["commits"]], [c["sha"] for c in cs[-30:]])
        values = kpis(grid_mod.health_points(g, "2026-10-25T12:00:00+00:00"))
        self.assertAlmostEqual(values["main_green"], 0.5, msg="the 12-commit story is inside the window; older untested commits add nothing")

    def test_missing_is_null_not_zero(self):
        g = grid_mod.build_grid(commits(3), [], {}, window=30)
        values = kpis(grid_mod.health_points(g, "2026-10-25T12:00:00+00:00"))
        self.assertIsNone(values["main_green"])
        self.assertIsNone(values["time_to_signal_min"])


PLUGIN_DIR = Path(__file__).resolve().parents[1] / "vibetracks" / "spec" / "pytest_plugin"


class RecorderAcceptance(unittest.TestCase):
    """Spool mode: loaded without --vt-json it writes one stamped file, and it can never change a run's outcome."""

    def _project(self, root: Path) -> None:
        (root / "test_demo.py").write_text(textwrap.dedent("""
            def test_passes():
                assert True
            def test_fails():
                assert 1 == 2
        """))

    def _run(self, project: Path, home: Path) -> subprocess.CompletedProcess:
        env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTEST_", "VT_"))}
        env.update(HOME=str(home), PYTHONPATH=str(PLUGIN_DIR), PYTEST_PLUGINS="vt_pytest_json")
        return subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(project)],
                              cwd=project, env=env, capture_output=True, text=True, timeout=120)

    def test_spool_file_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            project, home = Path(tmp, "p"), Path(tmp, "h")
            project.mkdir(); home.mkdir()
            self._project(project)
            done = self._run(project, home)
            self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
            spooled = list((home / ".vibetracks" / "spool" / "pytest").glob("*.json"))
            self.assertEqual(len(spooled), 1)
            doc = json.loads(spooled[0].read_text())
            statuses = {c["title"]: c["status"] for c in doc["checks"]}
            self.assertEqual(statuses, {"test_passes": "pass", "test_fails": "fail"})
            for key in ("sha", "branch", "dirty", "host", "t_start", "t_end", "invocation"):
                self.assertIn(key, doc)

    def test_fail_safe_when_spool_unwritable(self):
        with tempfile.TemporaryDirectory() as tmp:
            project, home = Path(tmp, "p"), Path(tmp, "h")
            project.mkdir(); home.mkdir()
            self._project(project)
            (home / ".vibetracks").write_text("a file where the spool folder should be")   # every write must fail
            done = self._run(project, home)
            self.assertEqual(done.returncode, 1, "same exit code as without the plugin")
            self.assertIn("1 failed, 1 passed", done.stdout)
            self.assertNotIn("INTERNALERROR", done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main()
