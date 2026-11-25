"""Core lane F (PEP 0011 §5): ``vt brief`` against stored copies, the next leg, the budget, the best-effort bind, the
read-only sandbox, ``vt agents-md``, and the old briefings folded into it.

WHY stored copies: the brief is a pure render of the track's computed state (``tracks/<id>.json``), deterministic
because every age is measured from the state's compute time. ``tests/fixtures/brief/<track>.txt`` was rendered once
from the barrier's golden bundle (``fixtures/expected/bundle``), read line by line, and committed; the test never
rewrites it. A second test renders the same brief from ``vt state``'s own fold of the fixture spaces, so the stored
copy is what an agent gets from the real path too.
"""

from __future__ import annotations

import copy
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import yaml

from vibetracks.core import brief, check, ingest, rules, state

REPO = Path(__file__).resolve().parents[1]
FIXTURES = REPO / "fixtures"
BUNDLE = FIXTURES / "expected" / "bundle"
CONTEXT = json.loads((FIXTURES / "expected" / "context.json").read_text(encoding="utf-8"))
STORED = REPO / "tests" / "fixtures" / "brief"
#: a leaf with claims and memory; a top-level track (memory of its own, a number read ` in t-claim`); a needs-only track
GOLDEN_TRACKS = ("t-claim", "fixture-robotics", "t-needs")


def _note(track: str) -> dict:
    for space in ("work", "home"):
        path = FIXTURES / "spaces" / space / "tracks" / f"{track}.md"
        if path.is_file():
            data, _ = check.front_matter(path.read_text(encoding="utf-8"))
            return data
    raise KeyError(track)


def _owner(track: str) -> str:
    doc = json.loads((BUNDLE / "tracks" / f"{track}.json").read_text(encoding="utf-8"))
    return yaml.safe_load((FIXTURES / "spaces" / doc["summary"]["space"] / "space.yaml").read_text())["owner"]


def _computed() -> dict:
    return {"at": CONTEXT["now"], "on": CONTEXT["host_name"], "source": "read from --bundle"}


def golden_render(track: str, doc: dict | None = None, full: bool = False) -> str:
    doc = doc or json.loads((BUNDLE / "tracks" / f"{track}.json").read_text(encoding="utf-8"))
    text, _data = brief.render(doc, computed=_computed(), note=_note(track), owner=_owner(track), full=full)
    return text


class StoredCopyTest(unittest.TestCase):
    def test_the_brief_matches_its_stored_copy(self) -> None:
        for track in GOLDEN_TRACKS:
            with self.subTest(track=track):
                stored = (STORED / f"{track}.txt").read_text(encoding="utf-8")
                self.assertEqual(golden_render(track), stored)

    def test_the_stored_copy_is_what_vt_states_own_fold_gives(self) -> None:
        spaces = [state.Space(name, FIXTURES / value["path"], value["writer"])
                  for name, value in sorted(CONTEXT["spaces"].items())]
        ctx = state.Context(now=rules.parse_ts(CONTEXT["now"]), host=CONTEXT["host"], host_name=CONTEXT["host_name"],
                            person=CONTEXT["person"], vt=CONTEXT["vt"], home=CONTEXT["home_space"], spaces=spaces,
                            hosts=CONTEXT["hosts"])
        result = state.compute(ctx)
        for track in GOLDEN_TRACKS:
            with self.subTest(track=track):
                self.assertEqual(golden_render(track, result["tracks"][track]),
                                 (STORED / f"{track}.txt").read_text(encoding="utf-8"))

    def test_a_changed_measurement_changes_the_brief(self) -> None:
        """The ruler can fail: the same doc with its gate passing is not the stored copy, and its leg moves on."""

        doc = json.loads((BUNDLE / "tracks" / "t-claim.json").read_text(encoding="utf-8"))
        flipped = copy.deepcopy(doc)
        flipped["gates"][0]["pass"] = True
        text = golden_render("t-claim", flipped)
        self.assertNotEqual(text, (STORED / "t-claim.txt").read_text(encoding="utf-8"))
        self.assertIn("[pass] gate.success_floor", text)
        self.assertNotIn("Make it pass", text)

    def test_seven_sections_in_the_peps_order(self) -> None:
        text = (STORED / "t-claim.txt").read_text(encoding="utf-8")
        heads = [line for line in text.splitlines() if line.startswith("## ")]
        self.assertEqual([h.split(" ", 2)[1] for h in heads], ["1.", "2.", "3.", "4.", "5.", "6.", "7."])
        for words in ("Destination", "Position", "Next leg", "Rules of the road", "Dead ends", "How to verify",
                      "How to report"):
            self.assertTrue(any(words in h for h in heads), words)

    def test_the_memory_of_the_tracks_above_comes_first_and_superseded_is_not_a_rule(self) -> None:
        # PEP 0011 §14: a parent's memory is inherited by every track under it, each line naming where it is filed
        text = (STORED / "t-claim.txt").read_text(encoding="utf-8")
        road = text.split("## 4.")[1].split("## 5.")[0]
        self.assertLess(road.index("[from fixture-robotics · convention] Fixture tracks never point"),
                        road.index("[track · decision] The success floor reads success_rate at 55 %"))
        self.assertNotIn("gate reads success_rate, not sppm", road, "the superseded entry is not a rule of the road")
        self.assertIn("1 superseded not shown", road)
        self.assertIn("gate reads success_rate, not sppm", golden_render("t-claim", full=True))

    def test_a_claim_is_shown_with_its_check_never_as_a_fact(self) -> None:
        text = (STORED / "t-claim.txt").read_text(encoding="utf-8")
        self.assertIn('done "The success floor holds" — disagrees: gate gate.success_floor last evaluated fail', text)
        self.assertIn("claimed (checked against what was measured, never trusted)", text)


def _doc(**over) -> dict:
    doc = json.loads((BUNDLE / "tracks" / "t-claim.json").read_text(encoding="utf-8"))
    doc.update(over)
    return doc


class NextLegTest(unittest.TestCase):
    def test_the_failing_gate_with_the_lowest_order(self) -> None:
        gates = [{"id": "g.late", "pass": False, "order": 5}, {"id": "g.none", "pass": False, "order": None},
                 {"id": "g.first", "pass": False, "order": 2}, {"id": "g.ok", "pass": True, "order": 1}]
        self.assertEqual(brief.next_leg(_doc(gates=gates), [])["id"], "g.first")

    def test_else_the_first_failing_test_else_the_first_unmet_condition(self) -> None:
        doc = _doc(gates=[{"id": "g", "pass": True, "order": 1}])
        self.assertEqual(brief.next_leg(doc, [{"id": "tests/a.py::T::t", "title": "t"}])["kind"], "test")
        leg = brief.next_leg(doc, [])
        self.assertEqual((leg["kind"], leg["id"]), ("condition", "gate:gate.success_floor"))
        doc["destination"]["conditions"] = [{"cond": "gate:g", "met": True, "why": "pass"}]
        doc["summary"]["destination"]["status"] = "reached"
        self.assertEqual(brief.next_leg(doc, [])["kind"], "reached")

    def test_an_unset_destination_asks_its_owner(self) -> None:
        doc = json.loads((BUNDLE / "tracks" / "t-busy.json").read_text(encoding="utf-8"))
        text, data = brief.render(doc, computed=_computed(), note=_note("t-busy"), owner="owner@example.com")
        self.assertIn("unset — ask owner@example.com", text)
        self.assertEqual(data["next_leg"]["kind"], "none")


class BudgetTest(unittest.TestCase):
    def test_about_80_lines_with_the_cut_said_and_full_shows_all(self) -> None:
        doc = _doc()
        doc["memory"] = [{"id": f"rec-mem-{i:04d}", "scope": "track", "kind": "gotcha", "text": f"gotcha number {i}",
                          "why": None, "by": {"person": "owner@example.com"}, "ts": "2026-10-09T10:00:00Z",
                          "evidence": [], "status": "current"} for i in range(150)]
        text, _ = brief.render(doc, computed=_computed(), note=_note("t-claim"))
        lines = text.splitlines()
        self.assertLessEqual(len(lines), brief.BUDGET)
        self.assertTrue(any("more entries → --full" in line or "more lines → --full" in line for line in lines))
        self.assertIn("## 7. How to report", text, "the how-to sections survive the budget")
        full, _ = brief.render(doc, computed=_computed(), note=_note("t-claim"), full=True)
        self.assertEqual(sum(1 for line in full.splitlines() if "gotcha number" in line), 150)


def _machine(base: Path, *, agent: str | None = None, read_only: bool = False) -> tuple[dict, Path]:
    """A throwaway machine that is the fixture's writer host ``ws``, its spaces a copy of fixtures/spaces."""

    home = base / "home"
    spaces = base / "spaces"
    shutil.copytree(FIXTURES / "spaces", spaces)
    (home / ".folder-sync").mkdir(parents=True)
    (home / ".folder-sync" / "host.json").write_text(json.dumps(
        {"schema": "folder-sync-host/1", "id": CONTEXT["host"], "name": "ws", "created_at": "2026-10-01T00:00:00Z"}))
    local = home / ".vibetracks"
    local.mkdir()
    (local / "config.toml").write_text(textwrap.dedent(f"""\
        person = "owner@example.com"
        home = "home"

        [spaces.home]
        path = "{spaces / 'home'}"
        writer = "{CONTEXT['host']}"

        [spaces.work]
        path = "{spaces / 'work'}"
        writer = "{CONTEXT['host']}"
        """))
    bin_dir = base / "bin"
    bin_dir.mkdir()
    adapter = bin_dir / "vt-adapter-fake"
    adapter.write_text(textwrap.dedent('''\
        #!/usr/bin/env python3
        import json, os, sys
        if sys.argv[1:] == ["session-env"]:
            native = os.environ.get("FAKE_SESSION_ID")
            print(json.dumps({"agent": "fake", "env": "FAKE_SESSION_ID", "sid": f"fake:{native}" if native else None}))
            sys.exit(0 if native else 1)
        '''))
    adapter.chmod(0o755)
    tmp = base / "tmp"
    tmp.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "CODEX", "VT_", "VIBETRACKS_", "FAKE_"))}
    env.update(HOME=str(home), USERPROFILE=str(home), VT_HOME=str(local), TMPDIR=str(tmp), PYTHONPATH=str(REPO),
               PATH=f"{bin_dir}{os.pathsep}/usr/bin{os.pathsep}/bin", PYTHONDONTWRITEBYTECODE="1")
    if agent:
        env["FAKE_SESSION_ID"] = agent
    if read_only:
        for folder in (local, tmp):
            folder.chmod(0o500)
    return env, local


class CommandTest(unittest.TestCase):
    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="vt-laneF-brief-")).resolve()

        def cleanup() -> None:
            for folder in self.base.rglob("*"):
                if folder.is_dir():
                    folder.chmod(0o755)
            shutil.rmtree(self.base, True)

        self.addCleanup(cleanup)

    def vt(self, env: dict, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-m", "vibetracks", *args], env=env, cwd=str(self.base),
                              capture_output=True, text=True, timeout=180)

    def test_inside_an_agent_session_the_brief_spools_its_bind(self) -> None:
        env, local = _machine(self.base, agent="s-brief")
        done = self.vt(env, "brief", "t-claim")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("## 3. Next leg", done.stdout)
        self.assertIn("(computed in memory just now)", done.stdout, "no fresh owner bundle: the fold, read-only")
        lines = [json.loads(line) for path in (local / "spool").glob("*.jsonl") for line in path.read_text().splitlines()]
        self.assertEqual([(l["type"], l["sid"], l["track"], l["by"]) for l in lines],
                         [("bind", "fake:s-brief", "t-claim", "agent")])
        bundle = local / "bundle"
        self.assertFalse(bundle.exists(), "the brief never writes the bundle")

    def test_it_prints_in_a_read_only_sandbox(self) -> None:
        """In-process, with every spool write failing as a read-only filesystem fails. WHY not a chmod'ed TMPDIR:
        Python then falls back to the real /tmp, and the bind would land in this machine's own fallback spool."""

        env, local = _machine(self.base, agent="s-ro", read_only=True)
        out, err = io.StringIO(), io.StringIO()
        refuse = mock.Mock(side_effect=OSError(30, "Read-only file system"))
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(ingest, "spool", refuse), \
                redirect_stdout(out), redirect_stderr(err):
            code = brief.main(["t-claim"])
        self.assertEqual(code, 0, err.getvalue())
        self.assertIn("## 1. Destination", out.getvalue())
        self.assertIn("## 7. How to report", out.getvalue())
        self.assertIn("could not spool this session's bind to t-claim", err.getvalue())
        self.assertEqual(refuse.call_count, 1, "the bind was tried once")
        self.assertEqual(refuse.call_args.args[0][0]["sid"], "fake:s-ro")

    def test_a_person_gets_no_bind_and_json_carries_the_same_parts(self) -> None:
        env, local = _machine(self.base)
        done = self.vt(env, "brief", "t-claim", "--json")
        self.assertEqual(done.returncode, 0, done.stderr)
        data = json.loads(done.stdout)
        self.assertEqual(data["next_leg"]["id"], "gate.success_floor")
        self.assertEqual([m["id"] for m in data["rules_of_the_road"]], ["rec-fixture-0001", "rec-fixture-0003"])
        self.assertFalse((local / "spool").exists() and any((local / "spool").iterdir()))

    def test_an_unknown_track_says_which_exist(self) -> None:
        env, _ = _machine(self.base)
        done = self.vt(env, "brief", "no-such")
        self.assertEqual(done.returncode, 1)
        self.assertIn("t-claim", done.stderr)

    def test_a_just_said_memory_is_named_as_not_drained(self) -> None:
        env, _ = _machine(self.base)
        said = self.vt(env, "remember", "t-claim", "gotcha", "The bench clock drifts")
        self.assertEqual(said.returncode, 0, said.stderr)
        done = self.vt(env, "brief", "t-claim")
        self.assertIn("1 record said on this host for t-claim not drained", done.stdout)
        self.assertEqual(self.vt(env, "ingest", "--once", "--no-adapters").returncode, 0)
        done = self.vt(env, "brief", "t-claim")
        self.assertIn("[track · gotcha] The bench clock drifts", done.stdout)
        self.assertNotIn("not drained", done.stdout)

    def test_no_track_finds_the_one_this_branch_joins(self) -> None:
        env, _ = _machine(self.base)
        repo = self.base / "repo"
        repo.mkdir()
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", str(repo)]
        subprocess.run([*git, "init", "-q", "-b", "vt/t-claim-gate"], check=True, env=env)
        done = subprocess.run([sys.executable, "-m", "vibetracks", "brief"], env=env, cwd=str(repo),
                              capture_output=True, text=True, timeout=180)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("vt brief: t-claim (joined by branch vt/t-claim-*)", done.stderr)
        self.assertIn("vt brief · t-claim", done.stdout)


class AgentsMdTest(unittest.TestCase):
    def test_idempotent_five_lines_between_markers_and_no_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / ".git").mkdir()
            (repo / "AGENTS.md").write_text("# House rules\n\nKeep it simple.\n")
            self.assertEqual(brief.write_agents_md(repo, "arm"), "written")
            first = (repo / "AGENTS.md").read_text()
            self.assertEqual(brief.write_agents_md(repo, "arm"), "unchanged")
            self.assertEqual((repo / "AGENTS.md").read_text(), first)
            self.assertTrue(first.startswith("# House rules\n\nKeep it simple.\n"), "the person's text is kept")
            block = first[first.index(brief.MARK_START):]
            self.assertLessEqual(len(block.splitlines()), 5)
            self.assertIn("`vt brief arm`", block)
            for word in ("stale", "working", "kpi:", "gate:", "%"):
                self.assertNotIn(word, block, "a pointer, never a copy of state")
            self.assertEqual(brief.write_agents_md(repo, None), "written", "the track can change; one block stays")
            self.assertEqual((repo / "AGENTS.md").read_text().count(brief.MARK_START), 1)
            self.assertEqual(brief.write_agents_md(repo, remove=True), "removed")
            self.assertEqual((repo / "AGENTS.md").read_text().rstrip("\n"), "# House rules\n\nKeep it simple.")


class FoldedBriefingsTest(unittest.TestCase):
    def test_the_old_briefings_point_at_vt_brief(self) -> None:
        self.assertFalse((REPO / "vibetracks" / "AGENT.md").exists(), "AGENT.md is folded into vt brief")
        # the skill is /vibetrack since 2026-11-25 (Zach: "/vibetrack as it sounds like I am tracking something")
        skill = (REPO / "agent" / "claude" / "vibetrack" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("vt brief", skill)
        self.assertIn("vt create", skill, "a new track is made with vt create (= vt new)")
        codex = (REPO / "agent" / "codex" / "vibetrack.md").read_text(encoding="utf-8")
        self.assertIn("vt brief", codex)
        from vibetracks import tracks

        self.assertFalse(hasattr(tracks, "track_briefing"), "the Aug 25 per-lane brief is folded into vt brief")


if __name__ == "__main__":
    unittest.main()
