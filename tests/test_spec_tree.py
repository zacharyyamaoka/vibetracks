"""The feature tree (docs/peps/0007), measured on a synthetic checkout: a real ``spec run`` of a tiny unittest suite in
a temporary git repository, then the tree, the gaps and the vt-kpi/1 files it leaves.

The fixture (``SpecRepo``) is a git checkout with ``Project.vibetrack`` and five feature notes (DM-4 a sub-feature of
DM-1 by ``vibe-parent``), a workspace whose activity note declares ``vibe-spec`` with one unittest suite, and that
suite: a pass, a fail, a skip, a failing subtest, an unlinked test, a test proving two features for two purposes, and
a marker naming a feature that does not exist. tests/test_spec_cancel.py reuses it.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from vibetracks.kpi.loader import kpi_set
from vibetracks.spec import config as spec_config
from vibetracks.spec.run import Busy, held, run_spec
from vibetracks.spec.tree import build_tree, format_gaps, gaps, walk

REPO = Path(__file__).resolve().parents[1]
WORKSPACE = REPO / "workspace"

PROJECT = """filters:
  and:
    - 'note["vibe-track"] == "feature"'
    - 'file.inFolder("features")'
vibetracks:
  version: 1
  title: Demo plan
  source: features
  idPrefix: DM
  statuses: [backlog, ready, running, review, done, archived]
  areas:
    home: The home page
    data: The data layer
"""

FEATURES = {
    "DM-1": ("Rows on one grid", "done", "home", None, "Every row of the home on one grid."),
    "DM-2": ("Rename in place", "review", "home", None, "Double-click a title to rename it."),
    "DM-3": ("Board writes", "done", "data", None, "Drag a card to Done and the note says so."),
    "DM-4": ("Rows keep their order", "ready", "home", "DM-1", "The order survives a reload."),
    "DM-5": ("Phone drawer", "backlog", "home", None, "At 390 px the sidebar is a drawer."),
}

NOTE = """---
vibe-track: activity
vibe-id: demo
vibe-title: Demo track
vibe-status: running
vibe-spec:
  features: Project.vibetrack
  suites:
    unit: {runner: unittest, start: checks, title: Unit checks}
    later: {runner: unittest, start: later, title: Later checks}
---

# Demo track
"""

CHECKS = '''import os
import time
import unittest

from vibetracks.spec.marks import proves


class Demo(unittest.TestCase):
    @proves("DM-1", purpose="One plus one is two on the home grid")
    def test_pass(self):
        if os.environ.get("SPEC_DEMO_SLOW"):
            time.sleep(float(os.environ["SPEC_DEMO_SLOW"]))
        self.assertEqual(1 + 1, 2)

    @proves("DM-2", purpose="A rename keeps the old title when the write fails")
    def test_fail(self):
        self.assertEqual(2, 3)

    @unittest.skip("not on this machine")
    @proves("DM-5", purpose="The drawer opens at 390 px")
    def test_skip(self):
        pass

    def test_unlinked(self):
        self.assertTrue(True)

    @proves("DM-4", purpose="The order survives a reload")
    @proves("DM-1", purpose="Rows stay on one grid after a reload")
    def test_two_features(self):
        self.assertTrue(True)

    @proves("DM-99", purpose="A feature that has no note")
    def test_unknown_feature(self):
        self.assertTrue(True)

    def test_subtests(self):
        for value in (1, 2):
            with self.subTest(value=value):
                self.assertEqual(value, 1)
'''


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", str(cwd), *args],
                          capture_output=True, text=True, check=True)
    return done.stdout.strip()


class SpecRepo:
    """A temporary checkout with a feature plan, a vibe-spec note and a unittest suite, committed (clean)."""

    def __init__(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="vt-spec-repo-")).resolve()
        self.home = Path(tempfile.mkdtemp(prefix="vt-spec-home-")).resolve()
        git(self.root, "init", "-q", "-b", "main")
        (self.root / "Project.vibetrack").write_text(PROJECT, encoding="utf-8")
        (self.root / "features").mkdir()
        for fid, (title, status, area, parent, text) in FEATURES.items():
            lines = ["---", "vibe-track: feature", f"vibe-id: {fid}", f"vibe-status: {status}",
                     f"vibe-description: '{text}'", "vibe-areas:", f"- {area}"]
            if parent:
                lines.append(f"vibe-parent: {parent}")
            lines += ["---", "", f"# {title}", "", f"{text} The intent paragraph of {fid}.", ""]
            (self.root / "features" / f"{fid} - {title}.md").write_text("\n".join(lines), encoding="utf-8")
        space = self.root / "workspace"
        (space / "tracks" / "activity").mkdir(parents=True)
        for name in ("Agent work.vtdash", "Work tracks.vibetrack"):
            shutil.copy(WORKSPACE / name, space / name)
        self.note = space / "tracks" / "activity" / "demo.md"
        self.note.write_text(NOTE, encoding="utf-8")
        (space / "tracks" / "activity" / "plain.md").write_text(
            "---\nvibe-track: activity\nvibe-id: plain\nvibe-title: Plain\nvibe-status: running\n---\n# Plain\n",
            encoding="utf-8")
        (self.root / "checks").mkdir()
        self.checks = self.root / "checks" / "test_demo.py"
        self.checks.write_text(CHECKS, encoding="utf-8")
        (self.root / "later").mkdir()
        (self.root / "later" / "test_later.py").write_text(
            "import unittest\n\n\nclass Later(unittest.TestCase):\n    def test_one(self):\n        pass\n", encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "fixture")
        self.env = mock.patch.dict(os.environ, {"VIBETRACKS_SPEC_HOME": str(self.home)})
        self.env.start()

    @property
    def workspace(self) -> Path:
        return self.root / "workspace"

    def config(self) -> spec_config.SpecConfig:
        found = spec_config.read_spec(self.note)
        assert found is not None
        return found

    def run(self, suites=("unit",)) -> dict:
        return run_spec(self.config(), list(suites), "lane", say=lambda _text: None)

    def close(self) -> None:
        self.env.stop()
        shutil.rmtree(self.root, ignore_errors=True)
        shutil.rmtree(self.home, ignore_errors=True)


def node(tree: dict, node_id: str) -> dict:
    return next(n for n in walk(tree["root"]) if n["id"] == node_id)


class SpecFixtureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.repo = SpecRepo()
        cls.done = cls.repo.run()
        cls.tree = build_tree(cls.repo.config())

    @classmethod
    def tearDownClass(cls) -> None:
        cls.repo.close()


class RunTest(SpecFixtureTest):
    """Acceptance 1 on the fixture: one row per test, stamped with the commit it ran on, as vt-kpi/1 files."""

    def test_one_item_per_test_the_suite_ran(self) -> None:
        row = self.done["rows"][0]
        out = Path(self.done["out"])
        items = [json.loads(line) for line in (out / row["items"]["path"]).read_text().splitlines()]
        self.assertEqual(row["reported"], 7, "unittest's own count: Ran 7 tests")
        self.assertEqual(len(items), row["reported"])
        self.assertEqual(row["items"]["n"], 7)
        self.assertEqual([item["status"] for item in items][:2], ["fail", "fail"], "the drill-down leads with failures")
        by = {item["title"]: item for item in items}
        self.assertEqual(by["test_pass"]["status"], "pass")
        self.assertEqual(by["test_fail"]["status"], "fail")
        self.assertIn("AssertionError", by["test_fail"]["message"])
        self.assertEqual(by["test_skip"]["status"], "skip")
        self.assertEqual(by["test_subtests"]["status"], "fail", "a failing subtest fails its test")
        self.assertEqual(by["test_pass"]["file"], "checks/test_demo.py")
        self.assertEqual(by["test_pass"]["line"], 9, "the test's first line: its @proves, where its purpose is")
        self.assertEqual(by["test_two_features"]["features"], ["DM-1", "DM-4"], "the inner marker applies first")
        self.assertEqual(by["test_two_features"]["purposes"], {"DM-1": "Rows stay on one grid after a reload",
                                                              "DM-4": "The order survives a reload"})
        self.assertEqual(row["metrics"], {**row["metrics"], "run": 6, "passed": 4, "failed": 2, "skipped": 1, "checks": 7,
                                          "linked": 5, "with_purpose": 5})

    def test_every_run_is_stamped_with_its_commit(self) -> None:
        head = git(self.repo.root, "rev-parse", "HEAD")
        self.assertEqual(self.done["head_line"], f"HEAD {head};")
        log = Path(self.done["out"]) / self.done["rows"][0]["log"]
        self.assertEqual(log.read_text().splitlines()[0], f"HEAD {head};")
        self.assertEqual(self.done["rows"][0]["head"], head)
        self.assertFalse(self.done["rows"][0]["facets"]["dirty"])

    def test_the_results_are_a_vt_kpi_producer(self) -> None:
        out = Path(self.done["out"])
        ks = kpi_set([str(out)])
        self.assertEqual(ks.problems, [])
        # PEP 0012 §6.3 (contract owner, 2026-10-25): main_green is the headline; checks_passing is a driver
        self.assertEqual(ks.kpis["main_green"]["level"], 0)
        self.assertEqual(ks.kpis["checks_passing"]["level"], 1)
        self.assertEqual({k for k, v in ks.kpis.items() if v["level"] == 1},
                         {"checks_passing", "passing_unit", "passing_later", "checks_with_purpose",
                          "red_broken", "red_flaky_only", "time_to_signal_min", "flaky_tests"})
        whole = [p for p in ks.series if p["kpi"] == "checks_passing" and "slice" not in p]
        self.assertEqual(whole[-1]["value"], 4 / 6)
        self.assertEqual(whole[-1]["source"]["run_ids"], [self.done["rows"][0]["run_id"]])
        sliced = {p["slice"]["feature"]: p["value"] for p in ks.series if p.get("slice", {}).get("feature")}
        self.assertEqual(sliced["DM-2"], 0.0)
        self.assertEqual(sliced["DM-1"], 1.0)
        purpose = [p for p in ks.series if p["kpi"] == "checks_with_purpose"]
        self.assertEqual(purpose[-1]["value"], 5 / 7)

    def test_one_run_at_a_time(self) -> None:
        with held(self.repo.config().out, "a test holding the lock"):
            with self.assertRaises(Busy):
                self.repo.run()


class TreeTest(SpecFixtureTest):
    """Acceptance 2 and 5 on the fixture: area -> feature -> test, states pass / fail / not run yet / no tests."""

    def test_area_feature_test_with_counts_equal_to_the_run(self) -> None:
        root = self.tree["root"]
        self.assertEqual(root["title"], "Demo track")
        self.assertEqual([c["id"] for c in root["children"]], ["area:home", "area:data", "unlinked:unit"])
        row = self.done["rows"][0]
        self.assertEqual((root["passed"], root["total"]), (row["metrics"]["passed"], row["items"]["n"]))
        self.assertEqual(root["state"], "fail")

    def test_a_failure_rolls_up_to_every_ancestor(self) -> None:
        self.assertEqual(node(self.tree, "feature:DM-2")["state"], "fail")
        self.assertEqual(node(self.tree, "area:home")["state"], "fail")
        self.assertEqual(node(self.tree, "track")["state"], "fail")

    def test_a_feature_whose_tests_pass_is_pass_and_counts_its_sub_features(self) -> None:
        dm1 = node(self.tree, "feature:DM-1")
        self.assertEqual(dm1["state"], "pass")
        self.assertIn("feature:DM-4", [c["id"] for c in dm1["children"]], "vibe-parent nests DM-4 under DM-1")
        self.assertEqual((dm1["passed"], dm1["total"]), (2, 2), "test_two_features counts once")

    def test_no_tests_and_not_run_yet(self) -> None:
        self.assertEqual(node(self.tree, "feature:DM-3")["state"], "notests")
        self.assertEqual(node(self.tree, "feature:DM-3")["total"], 0)
        self.assertEqual(node(self.tree, "feature:DM-5")["state"], "notrun", "its only test was skipped")
        later = next(s for s in self.tree["suites"] if s["id"] == "later")
        self.assertEqual((later["state"], later["run"]), ("notrun", None))

    def test_a_done_feature_keeps_its_status_as_written(self) -> None:
        dm3 = node(self.tree, "feature:DM-3")
        self.assertEqual(dm3["feature"]["status"], "done")
        self.assertNotIn("badge", dm3)
        self.assertNotIn("vv", dm3)

    def test_each_link_carries_its_purpose(self) -> None:
        under1 = {c["title"]: c["purpose"] for c in node(self.tree, "feature:DM-1")["children"] if c["kind"] == "check"}
        under4 = {c["title"]: c["purpose"] for c in node(self.tree, "feature:DM-4")["children"] if c["kind"] == "check"}
        self.assertEqual(under1["test_two_features"], "Rows stay on one grid after a reload")
        self.assertEqual(under4["test_two_features"], "The order survives a reload")
        self.assertEqual(node(self.tree, "feature:DM-1")["feature"]["description"], "Every row of the home on one grid.")
        self.assertIn("The intent paragraph of DM-1", node(self.tree, "feature:DM-1")["feature"]["intent"])

    def test_unlinked_and_unknown_tests_are_shown(self) -> None:
        group = node(self.tree, "unlinked:unit")
        self.assertEqual(sorted(c["title"] for c in group["children"]),
                         ["test_subtests", "test_unknown_feature", "test_unlinked"])
        self.assertTrue(any("DM-99" in p for p in self.tree["problems"]))

    def test_gaps_match_the_tree(self) -> None:
        found = gaps(self.tree)
        no_tests = [n["feature"]["id"] for n in walk(self.tree["root"]) if n["kind"] == "feature" and n["total"] == 0]
        self.assertEqual([row["id"] for row in found["features_without_tests"]], no_tests)
        self.assertEqual(no_tests, ["DM-3"])
        self.assertEqual(found["tests_without_purpose"]["unlinked"], {"unit": node(self.tree, "unlinked:unit")["total"]})
        text = format_gaps(self.tree)
        self.assertIn("Features with no tests (1):", text)
        self.assertIn("data: DM-3 (done)", text)
        self.assertIn("3 not linked (unit 3)", text)


class StaleTest(unittest.TestCase):
    """Acceptance 4 on the fixture: a test whose file changed after its run says so; its state stays its result."""

    def setUp(self) -> None:
        self.repo = SpecRepo()
        self.addCleanup(self.repo.close)
        self.repo.run()

    def test_a_committed_change_marks_the_files_tests(self) -> None:
        before = build_tree(self.repo.config())
        self.assertEqual(node(before, "track")["stale"], 0)
        run_sha = git(self.repo.root, "rev-parse", "HEAD")[:12]
        self.repo.checks.write_text(CHECKS + "\n# a later edit\n", encoding="utf-8")
        git(self.repo.root, "commit", "-q", "-am", "edit the checks")
        after = build_tree(self.repo.config())
        dm1 = node(after, "feature:DM-1")
        self.assertEqual(dm1["state"], "pass", "stale is a note, never a state")
        self.assertEqual(dm1["stale"], dm1["total"])
        self.assertEqual(dm1["last_run"]["sha"], run_sha)
        self.assertTrue(all(c["stale"] for c in dm1["children"] if c["kind"] == "check"))
        self.assertEqual(node(after, "feature:DM-2")["state"], "fail")
        suite = next(s for s in after["suites"] if s["id"] == "unit")
        self.assertFalse(suite["run"]["at_head"])

    def test_an_edit_after_the_run_at_head_marks_it_too(self) -> None:
        time.sleep(1.1)
        self.repo.checks.write_text(CHECKS + "\n# not committed\n", encoding="utf-8")
        after = build_tree(self.repo.config())
        self.assertTrue(after["head"]["dirty"])
        self.assertGreater(node(after, "feature:DM-1")["stale"], 0)

    def test_a_dirty_run_says_so_in_its_head_line(self) -> None:
        (self.repo.root / "scratch.txt").write_text("x", encoding="utf-8")
        done = self.repo.run()
        head = git(self.repo.root, "rev-parse", "HEAD")
        self.assertEqual(done["head_line"], f"HEAD {head} + dirty;")
        self.assertTrue(done["rows"][0]["facets"]["dirty"])


class ConfigTest(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = SpecRepo()
        self.addCleanup(self.repo.close)

    def parse(self, suites: dict) -> spec_config.SpecConfig:
        return spec_config.parse_spec("demo", self.repo.note, {"suites": suites})

    def test_a_suite_never_carries_a_command(self) -> None:
        with self.assertRaisesRegex(spec_config.SpecError, "never carries a command"):
            self.parse({"x": {"runner": "unittest", "start": "checks", "command": "rm -rf /"}})
        with self.assertRaisesRegex(spec_config.SpecError, "runner must be one of"):
            self.parse({"x": {"runner": "shell", "start": "checks"}})

    def test_paths_stay_inside_the_checkout(self) -> None:
        for bad in ("../elsewhere", "/etc", "checks/../../x"):
            with self.subTest(bad=bad), self.assertRaises(spec_config.SpecError):
                self.parse({"x": {"runner": "unittest", "start": bad}})
        with self.assertRaisesRegex(spec_config.SpecError, "VITE_"):
            self.parse({"sb": {"runner": "vitest", "dir": "checks", "env": {"NODE_OPTIONS": "--require=x"}}})

    def test_select_names_only_declared_suites(self) -> None:
        config = self.repo.config()
        self.assertEqual(spec_config.select(config, "all"), ["unit", "later"])
        self.assertEqual(spec_config.select(config, ["later", "unit"]), ["unit", "later"], "the note's order")
        with self.assertRaisesRegex(spec_config.SpecError, "unknown suite"):
            spec_config.select(config, ["unit", "rm"])

    def test_results_go_under_the_main_checkouts_name(self) -> None:
        config = self.repo.config()
        self.assertEqual(config.slug, self.repo.root.name)
        self.assertEqual(config.out, self.repo.home / self.repo.root.name)
        self.assertEqual(config.title, "Demo track")


if __name__ == "__main__":
    unittest.main()
