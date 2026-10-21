"""The spec runner on a space (PEP 0011 §2.1; core lane D): a note in a space, suites in another repo, pytest.

A throwaway machine (HOME, VT_HOME) holds a space whose track note declares ``vibe-spec.repo``; the repo is a temporary
git checkout with an origin, found through config.toml's ``[repos]`` (``vt init --scan``), never from where the note
sits. Every run is stamped release (a clean checkout of the release branch) or lane, and only release runs count.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from vibetracks.core import check, config as cfg, init as vt_init, rules
from vibetracks.spec import config as spec_config, registry

REPO = Path(__file__).resolve().parents[1]

PROJECT = """filters:
  and:
    - 'note["vibe-track"] == "feature"'
    - 'file.inFolder("features")'
vibetracks:
  version: 1
  title: Robot plan
  source: features
  idPrefix: RB
  areas:
    arm: The arm
  roadmap:
    axes:
      arm: Arm and gripper
"""

FEATURE = """---
vibe-track: feature
vibe-id: RB-1
vibe-status: running
vibe-description: 'The arm reaches the bin.'
vibe-areas:
- arm
---

# Reach

The arm reaches the bin and the gripper closes.
"""

TESTS = '''import pytest

from vibetracks.spec.marks import proves


@proves("RB-1", purpose="The arm's reach covers the bin")
def test_reach():
    assert REACH_OK


def test_skipped():
    pytest.skip("no rig today")


@pytest.mark.xfail(reason="a known gap")
def test_known_gap():
    assert False


class TestGrip:
    @proves("RB-1", purpose="The gripper closes on the part")
    def test_close(self):
        assert 1 + 1 == 2


@pytest.fixture
def broken():
    raise RuntimeError("setup broke")


def test_setup_error(broken):
    pass
'''

NOTE = """---
vibe-track: 1
vibe-id: robot
vibe-title: Robot
vibe-kpi: [producers/spec-robot]
vibe-spec:
  repo: github.com/example/robot
  branch: main
  features: Project.vibetrack
  suites:
    unit: {runner: pytest, start: tests, title: Unit tests}
---
The robot.
"""


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", str(cwd), *args],
                          capture_output=True, text=True, check=True)
    return done.stdout.strip()


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []


class SpaceSpecTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="vt-laneD-spec-")).resolve()
        cls.home = cls.tmp / "home"
        cls.home.mkdir()
        cls.env = {"HOME": str(cls.home), "VT_HOME": str(cls.home / ".vibetracks")}
        cls.patch = mock.patch.dict(os.environ, cls.env)
        cls.patch.start()
        for name in ("VIBETRACKS_SPEC_HOME", "VIBETRACKS_WORKSPACE", "VT_PROCESS_ID", "VT_SPOOL"):
            os.environ.pop(name, None)
        cls.code = cls.tmp / "code"
        cls.repo = cls.code / "robot"
        (cls.repo / "features").mkdir(parents=True)
        (cls.repo / "tests").mkdir()
        git(cls.repo, "init", "-q", "-b", "main")
        git(cls.repo, "remote", "add", "origin", "https://github.com/example/robot.git")
        (cls.repo / "Project.vibetrack").write_text(PROJECT)
        (cls.repo / "features" / "RB-1 - Reach.md").write_text(FEATURE)
        (cls.repo / "tests" / "test_robot.py").write_text("REACH_OK = True\n" + TESTS)
        git(cls.repo, "add", "-A")
        git(cls.repo, "commit", "-q", "-m", "robot")
        (cls.code / "other").mkdir()
        git(cls.code / "other", "init", "-q", "-b", "main")
        vt_init.init(person="owner@example.com", scan=[str(cls.code)])
        cls.space = cls.home / "vt" / "home"
        (cls.space / "tracks" / "robot.md").write_text(NOTE)
        cls.out = cls.space / "producers" / "spec-robot"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.patch.stop()
        subprocess.run(["git", "-C", str(cls.repo), "worktree", "prune"], capture_output=True)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def vt(self, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
        env = {**os.environ, "PYTHONPATH": str(REPO), "PYTHONDONTWRITEBYTECODE": "1"}
        return subprocess.run([sys.executable, "-m", "vibetracks", *args], cwd=str(cwd or self.tmp), env=env,
                              capture_output=True, text=True, timeout=300)

    def test_1_a_release_run_in_another_repo(self) -> None:
        done = self.vt("spec", "run", "robot", "--suite", "unit")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn(f"checkout {self.repo}", done.stdout, "the repo from [repos], never the note's folder")
        self.assertIn("release run: a clean checkout of main", done.stdout)
        rows = read_jsonl(self.out / "runs_table.jsonl")
        self.assertEqual(len(rows), 1)
        facets = rows[0]["facets"]
        self.assertEqual((facets["channel"], facets["branch"], facets["dirty"]), ("release", "main", False))
        items = {i["title"]: i for i in read_jsonl(self.out / rows[0]["items"]["path"])}
        self.assertEqual({k: v["status"] for k, v in items.items()},
                         {"test_reach": "pass", "test_skipped": "skip", "test_known_gap": "pass", "test_close": "pass",
                          "test_setup_error": "error"})
        self.assertEqual(items["test_reach"]["features"], ["RB-1"])
        self.assertEqual(items["test_reach"]["purposes"], {"RB-1": "The arm's reach covers the bin"})
        self.assertEqual(items["test_close"]["features"], ["RB-1"])
        catalog = json.loads((self.out / "kpi_catalog.json").read_text())
        role = {k["id"]: k.get("headline_role") for k in catalog["kpis"]}["checks_passing"]
        self.assertEqual(role, "release")
        points = rules.headline_points(read_jsonl(self.out / "kpi_series.jsonl"), "checks_passing", role)
        self.assertEqual([p["value"] for p in points], [0.75], "3 of the 4 tests that ran passed")
        self.assertEqual(check.main([str(self.out), "--strict"]), 0, "the results are a valid vt-kpi/1 producer")
        record = registry.records("robot")[0]
        self.assertTrue(Path(registry.home()).is_relative_to(self.home / ".vibetracks" / "processes"))
        self.assertEqual(record["state"], "failed", "a red check makes the run's process failed")
        tree = self.vt("spec", "tree", "robot")
        self.assertEqual(tree.returncode, 0, tree.stderr)
        areas = json.loads(tree.stdout)
        self.assertIn("Arm and gripper", json.dumps(areas), "axis titles come from spec/axes.py")

    def test_2_a_dirty_run_never_moves_the_headline(self) -> None:
        if not (self.out / "runs_table.jsonl").exists():
            self.test_1_a_release_run_in_another_repo()
        test_file = self.repo / "tests" / "test_robot.py"
        original = test_file.read_text()
        test_file.write_text(original.replace("REACH_OK = True", "REACH_OK = False"))
        try:
            done = self.vt("spec", "run", "robot", "--suite", "unit")
        finally:
            test_file.write_text(original)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        series = read_jsonl(self.out / "kpi_series.jsonl")
        # the measured claim first: the headline, as vt check --summary and vt state read it, did not move
        points = rules.headline_points(series, "checks_passing", "release")
        self.assertEqual([p["value"] for p in points], [0.75], "a dirty run never moves the headline")
        summary = check.summarize(self.out, datetime.now(timezone.utc))
        latest = {k["id"]: k["latest"] for k in summary["kpis"]}["checks_passing"]
        self.assertEqual(latest["value"], 0.75)
        # and the run is still shown: a lane run, its own points labelled lane
        self.assertIn("lane run (shown, never counted): main with uncommitted changes", done.stdout)
        rows = read_jsonl(self.out / "runs_table.jsonl")
        self.assertEqual((rows[-1]["facets"]["channel"], rows[-1]["metrics"]["passed"]), ("lane", 2))
        newest = [p for p in series if p["kpi"] == "checks_passing" and not p.get("slice")][-1]
        self.assertEqual((newest["labels"]["role"], newest["value"]), ("lane", 0.5), "the lane run is shown")

    def test_3_a_lane_checkout_of_the_same_repo(self) -> None:
        lane = self.tmp / "robot-lane"
        git(self.repo, "worktree", "add", "-q", "-b", "vt/robot-x", str(lane))
        done = self.vt("spec", "run", "robot", "--suite", "unit", "--checkout", str(lane))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn(f"checkout {lane}", done.stdout)
        self.assertIn("lane run (shown, never counted): on vt/robot-x, not main", done.stdout)
        row = read_jsonl(self.out / "runs_table.jsonl")[-1]
        self.assertEqual((row["facets"]["channel"], row["facets"]["branch"]), ("lane", "vt/robot-x"))
        refused = self.vt("spec", "run", "robot", "--suite", "unit", "--checkout", str(self.code / "other"))
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("is a checkout of local/other, not github.com/example/robot", refused.stderr)

    def test_4_rules_of_a_note_in_a_space(self) -> None:
        note = self.space / "tracks" / "norepo.md"
        note.write_text("---\nvibe-track: 1\nvibe-id: norepo\nvibe-title: No repo\nvibe-spec:\n  suites:\n"
                        "    unit: {runner: pytest, start: tests}\n---\n")
        with self.assertRaisesRegex(spec_config.SpecError, "names the repo its suites live in"):
            spec_config.read_spec(note)
        escape = self.space / "tracks" / "escape.md"
        escape.write_text(NOTE.replace("vibe-id: robot", "vibe-id: escape").replace("start: tests", "start: ../x"))
        with self.assertRaisesRegex(spec_config.SpecError, "must stay inside the checkout"):
            spec_config.read_spec(escape)
        unmapped = self.space / "tracks" / "unmapped.md"
        unmapped.write_text(NOTE.replace("vibe-id: robot", "vibe-id: unmapped")
                            .replace("github.com/example/robot", "github.com/example/elsewhere"))
        with self.assertRaisesRegex(spec_config.SpecError, "has no checkout on this host"):
            spec_config.read_spec(unmapped)
        # a note read from the writer's copy under hosts/ still writes this host's own producer folder
        peer = "0f1e2d3c-4b5a-4968-8776-5a4b3c2d1e0f"
        copy = self.space / "hosts" / peer / "tracks" / "robot.md"
        copy.parent.mkdir(parents=True)
        copy.write_text(NOTE)
        (copy.parent.parent / "space.yaml").write_text((self.space / "space.yaml").read_text())
        found = spec_config.read_spec(copy)
        self.assertEqual(found.results, self.out)
        self.assertEqual(found.root, self.repo)
        for path in (note, escape, unmapped):
            path.unlink()
        shutil.rmtree(self.space / "hosts")

    def test_5_the_spec_tree_imports_with_the_roadmap_package_gone(self) -> None:
        pkg = self.tmp / "pkg"
        shutil.copytree(REPO / "vibetracks", pkg / "vibetracks", ignore=shutil.ignore_patterns("roadmap", "__pycache__",
                                                                                                "node_modules", "static"))
        shutil.copytree(REPO / "schemas", pkg / "schemas")
        self.assertFalse((pkg / "vibetracks" / "roadmap").exists())
        script = textwrap.dedent(f'''
            import sys
            from vibetracks.spec import config, tree
            spec = config.read_spec({str(self.space / "tracks" / "robot.md")!r})
            index = tree.feature_index(spec)
            assert "vibetracks.roadmap" not in sys.modules, sorted(m for m in sys.modules if "roadmap" in m)
            print([a["title"] for a in index["areas"]])
            ''')
        env = {**os.environ, "PYTHONPATH": str(pkg), "PYTHONDONTWRITEBYTECODE": "1"}
        done = subprocess.run([sys.executable, "-c", script], env=env, cwd=str(self.tmp), capture_output=True,
                              text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(), "['Arm and gripper']")


if __name__ == "__main__":
    unittest.main()
