"""The golden spaces and the expected bundle (fixtures/, core build plan step 0.3): valid, reproducible, synthetic,
and equal to today's computed home except for the differences fixtures/README.md names.

    python3 -m pytest -q tests/test_fixture_spaces.py          (from the repo root)

WHY these hold the golden against today's home (storybook/fixtures/synthetic/home.json, built by the home's own code
from the same claude-fixa account): the expected bundle is computed by fixtures/make_spaces.py, so its verdicts need a
ruler from outside that script. Today's home is one; the generator's hand table (HAND) is the other.
"""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from vibetracks.core import check, schema

try:
    from jsonschema import Draft202012Validator as Oracle
except ImportError:  # pragma: no cover
    Oracle = None

REPO = Path(__file__).resolve().parents[1]
FIXTURES = REPO / "fixtures"
SPACES = FIXTURES / "spaces"
BUNDLE = FIXTURES / "expected" / "bundle"
TODAY = REPO / "storybook" / "fixtures" / "synthetic" / "home.json"
CONTEXT = json.loads((FIXTURES / "expected" / "context.json").read_text(encoding="utf-8"))
#: Today's verdicts that change, and why (fixtures/README.md, "Named differences").
CHANGED = {"t-stale": ("stale", "working"),      # the builder subagent's own branch now beats its parent
           "t-subagent": ("working", "idle")}    # ... so its activity left this track


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def state() -> dict:
    return load(BUNDLE / "state.json")


def tracks() -> dict[str, dict]:
    return {t["id"]: t for t in state()["tracks"]}


def today() -> dict[str, dict]:
    doc = load(TODAY)
    return {t["id"]: t for project in doc["projects"] for t in project["tracks"]}


class ValidTest(unittest.TestCase):
    def test_the_fixtures_pass_vt_check_strict(self) -> None:
        with redirect_stdout(io.StringIO()):
            code, report, _ = check.run([str(SPACES / "home"), str(SPACES / "work"), str(BUNDLE), "--strict",
                                         "--now", CONTEXT["now"]])
        self.assertEqual(code, 0, [p.as_dict() for p in report.problems])
        self.assertEqual((report.count("error"), report.count("warning")), (0, 0), [p.as_dict() for p in report.problems])
        self.assertEqual(report.newer, 1, "the laptop's line of a newer type is skipped and counted")
        self.assertGreaterEqual(report.lines, 450)

    def test_vt_check_finds_both_spaces_in_the_fixtures_folder(self) -> None:
        with redirect_stdout(io.StringIO()):
            code, report, _ = check.run([str(FIXTURES), "--strict", "--now", CONTEXT["now"]])
        self.assertEqual(code, 0, [p.as_dict() for p in report.problems])
        self.assertEqual(report.newer, 1)

    def test_every_bundle_file_validates_with_both_validators(self) -> None:
        files = [(BUNDLE / "bundle.json", "vt-bundle-1"), (BUNDLE / "state.json", "vt-state-1")]
        files += [(path, "vt-state-track-1") for path in sorted((BUNDLE / "tracks").glob("*.json"))]
        self.assertEqual(len(files), 2 + 13)
        for path, name in files:
            with self.subTest(path.name):
                data = load(path)
                self.assertEqual(schema.validator(name).errors(data), [])
                if Oracle is not None:
                    strict = load(REPO / "schemas" / f"{name}.schema.json")
                    self.assertEqual(list(Oracle(strict).iter_errors(data)), [])

    def test_each_track_file_holds_its_state_summary(self) -> None:
        for summary in state()["tracks"]:
            with self.subTest(summary["id"]):
                self.assertEqual(load(BUNDLE / summary["detail"])["summary"], summary)

    def test_no_compute_time_in_state_files(self) -> None:
        # PEP 0011 §2.6: state files carry data times only, so an export changes bytes only when its content does.
        self.assertNotIn("generated_at", state())
        self.assertEqual(load(BUNDLE / "bundle.json")["generated_at"], CONTEXT["now"])


class ReproducibleTest(unittest.TestCase):
    def test_the_generator_gives_the_same_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            (root / "fixtures").mkdir()
            shutil.copy(FIXTURES / "make_spaces.py", root / "fixtures" / "make_spaces.py")
            for part in ("vibetracks", "tests", "schemas"):
                (root / part).symlink_to(REPO / part)          # read-only inputs; the script writes under fixtures/
            env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
            run = subprocess.run([sys.executable, str(root / "fixtures" / "make_spaces.py")], capture_output=True,
                                 text=True, env=env)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            for part in ("spaces", "expected"):
                ours = sorted(p.relative_to(root / "fixtures").as_posix() for p in (root / "fixtures" / part).rglob("*")
                              if p.is_file())
                committed = sorted(p.relative_to(FIXTURES).as_posix() for p in (FIXTURES / part).rglob("*") if p.is_file())
                self.assertEqual(ours, committed)
                for rel in ours:
                    with self.subTest(rel):
                        self.assertEqual((root / "fixtures" / rel).read_bytes(), (FIXTURES / rel).read_bytes())


class AgainstTodayTest(unittest.TestCase):
    def test_state_words_equal_todays_except_the_named_differences(self) -> None:
        mine, theirs = tracks(), today()
        self.assertEqual(set(theirs) - set(mine), set(), "every rule case of today's home is in the golden")
        for track_id, old in theirs.items():
            with self.subTest(track_id):
                expect = CHANGED.get(track_id, (old["state"]["word"], old["state"]["word"]))
                self.assertEqual(old["state"]["word"], expect[0], "today's home changed; re-read the named differences")
                self.assertEqual(mine[track_id]["state"]["word"], expect[1])
                self.assertEqual(mine[track_id]["health"], {"needs_you": "yellow", "error": "red", "stale": "red",
                                                            "working": "green", "idle": "green"}[expect[1]])

    def test_worked_time_equals_todays_except_where_the_subagent_moved(self) -> None:
        mine, theirs = tracks(), today()
        for track_id in ("t-waiting", "t-ratelimit", "t-busy", "t-openask", "t-claim"):
            with self.subTest(track_id):
                moving = mine[track_id]["answer"]["moving"]
                self.assertEqual((moving["worked_s_24h"], moving["worked_s_7d"]),
                                 (theirs[track_id]["worked"]["h24_s"], theirs[track_id]["worked"]["d7_s"]))
        # the builder subagent's 3360 s moved from t-subagent to t-stale; together they are still today's numbers
        sub, stale = mine["t-subagent"]["answer"]["moving"], mine["t-stale"]["answer"]["moving"]
        self.assertEqual(sub["worked_s_24h"] + 3360, theirs["t-subagent"]["worked"]["h24_s"])
        self.assertEqual(stale["worked_s_7d"] - 3360, theirs["t-stale"]["worked"]["d7_s"])

    def test_the_whys_keep_todays_facts(self) -> None:
        # Today's whys give ages ("50 min ago"); the golden's give the data time those ages were measured from (UTC, to
        # the minute), because a state file never holds an age (PEP 0011 §2.6, fix round C-04). The facts are the same:
        # today's age is the context's now minus the golden's time.
        mine, theirs = tracks(), today()
        self.assertEqual(mine["t-waiting"]["state"]["why"], theirs["t-waiting"]["state"]["why"])
        self.assertEqual(mine["t-busy"]["state"]["why"], theirs["t-busy"]["state"]["why"])
        self.assertTrue(theirs["t-openask"]["state"]["why"].endswith("(50 min ago)"))
        self.assertEqual(mine["t-openask"]["state"]["why"],
                         theirs["t-openask"]["state"]["why"].replace("(50 min ago)", "(asked at 2026-10-09 18:10Z)"))
        self.assertIn("32 h", theirs["t-claim"]["state"]["why"])
        self.assertEqual(mine["t-claim"]["state"]["why"],                     # 19:00Z minus 32 h
                         "no activity since 2026-10-08 11:00Z (agent time; vibe-stall-hours 24)")
        self.assertTrue(theirs["t-ratelimit"]["state"]["why"].startswith("last agent entry is an error, 40 min ago · rate limit"))
        self.assertEqual(mine["t-ratelimit"]["state"]["why"],                 # 40 min before 19:00Z; 5 h 20 min after
                         "last agent entry is an error at 2026-10-09 18:20Z · rate limit · resets at 2026-10-10 00:20Z")

    def test_live_sessions_are_todays(self) -> None:
        doc = load(TODAY)
        live_today = {s["id"] for t in today().values() for s in t["sessions"] if s["live"]}
        live_today |= {s["id"] for s in doc["other_sessions"] if s["live"]}
        live_now = {s["sid"].split(":", 1)[1] for t in tracks() for s in load(BUNDLE / "tracks" / f"{t}.json")["sessions"]
                    if s["live"] is True}
        self.assertEqual(live_now, live_today)

    def test_every_session_is_joined_once_or_counted_as_other(self) -> None:
        sids = [s["sid"] for t in tracks() for s in load(BUNDLE / "tracks" / f"{t}.json")["sessions"]]
        self.assertEqual(len(sids), len(set(sids)))
        self.assertEqual(len(sids) + state()["other_sessions"], 13)


class HandTableTest(unittest.TestCase):
    def test_the_bundle_agrees_with_the_hand_table(self) -> None:
        sys.path.insert(0, str(FIXTURES))
        try:
            import make_spaces
        finally:
            sys.path.remove(str(FIXTURES))
        for track_id, summary in tracks().items():
            with self.subTest(track_id):
                answer = summary["answer"]
                self.assertEqual((summary["state"]["word"], summary["state"]["rule"], answer["moving"]["word"],
                                  answer["improving"]["word"], answer["waiting"]["count"]), make_spaces.HAND[track_id])
        self.assertEqual(set(make_spaces.HAND), set(tracks()))

    def test_each_need_group_and_the_core_rules_show_once(self) -> None:
        needs = load(BUNDLE / "tracks" / "t-needs.json")["needs"]
        self.assertEqual([n["group"] for n in needs], ["blocking", "no_default", "waiting", "defaulted", "answered", "done"])
        claims = {c["id"]: c for c in load(BUNDLE / "tracks" / "t-claim.json")["claims"]}
        self.assertEqual(claims["rec-fixture-0004"]["check"], "disagrees", "a claim is checked, never trusted")
        memory = {m["id"]: m["status"] for m in load(BUNDLE / "tracks" / "t-claim.json")["memory"]}
        self.assertEqual(memory, {"rec-fixture-0001": "current", "rec-fixture-0002": "superseded",
                                  "rec-fixture-0003": "current"})
        claim = tracks()["t-claim"]
        self.assertEqual(claim["state"]["word"], "stale", "a catalog generated_at after the cut never reads as activity")
        self.assertLess(claim["last_producer_write"], load(SPACES / "work" / "producers" / "syn" / "kpi_catalog.json")["generated_at"])
        self.assertEqual(tracks()["t-needs"]["destination"]["status"], "unset", "an agent's edit is no proposal (§16)")
        self.assertEqual(tracks()["fixture-robotics"]["headline"]["track"], "t-claim")


class SyntheticTest(unittest.TestCase):
    def test_no_private_paths_names_or_emails(self) -> None:
        for path in sorted(FIXTURES.rglob("*")):
            if path.is_file() and path.suffix in (".json", ".jsonl", ".md", ".yaml", ".toml", ".html", ".py"):
                with self.subTest(str(path.relative_to(FIXTURES))):
                    self.assertEqual(check._hits(path.read_text(encoding="utf-8"), [], []), [])

    def test_the_laptop_carries_a_newer_vts_lines(self) -> None:
        laptop = next((SPACES / "home" / "hosts").glob("*/events/*/2026-10-09.jsonl"))
        lines = [json.loads(line) for line in laptop.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(sum(1 for line in lines if "tokens" in line), 1, "a field this vt doesn't know")
        self.assertEqual(sum(1 for line in lines if line["type"] not in schema.known_types("vt-event-1")), 1)
        problems = [i["problems"] for i in state()["inputs"] if i["host_name"] == "laptop"]
        self.assertEqual(problems, [["1 line of a type newer than this vt, skipped"]])


if __name__ == "__main__":
    unittest.main()
