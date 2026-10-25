"""``tree.json`` is the track's spec as the release branch holds it, whichever checkout ran (fix round Q-03).

Before, the tree came from whichever checkout wrote last: a lane run (``vt spec run --checkout <lane>``) published the
lane's unmerged feature notes, HEAD and stale marks as the track's spec, and the next ``vt spec tree --write`` from the
[repos] checkout flipped it back (measured on a real track: 753 differences between the two). Now:

- the spec (the feature notes, HEAD, and which tests ran before the latest change) is read from the [repos] checkout
  of ``vibe-spec.repo`` at ``vibe-spec.branch``'s tip, as committed: never a lane's notes, never the main checkout's
  uncommitted edits or another branch it has checked out;
- the runs stay as they were: each suite's latest run, a lane run too, labelled with its channel (shown, never
  counted). A lane test that names a feature the release has not got says so in the tree's problems;
- a host with no [repos] checkout of the repo writes no tree, and says why; the run's results are kept.

A throwaway machine (HOME, VT_HOME) holds a space; the repo is a temporary git checkout found through config.toml's
``[repos]``, plus a lane worktree. Synthetic data only (this repo is public).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from vibetracks.core import config as core_config
from vibetracks.core import init as vt_init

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
"""


def feature(fid: str, title: str) -> str:
    return (f"---\nvibe-track: feature\nvibe-id: {fid}\nvibe-status: running\nvibe-description: '{title}.'\n"
            f"vibe-areas:\n- arm\n---\n\n# {title}\n\n{title}.\n")


REACH = '''from vibetracks.spec.marks import proves


@proves("RB-1", purpose="The arm's reach covers the bin")
def test_reach():
    assert True
'''

GRIP = '''from vibetracks.spec.marks import proves


@proves("RB-1", purpose="The gripper closes on the part")
def test_grip():
    assert True
'''

#: The lane's new test, proving the lane's new feature (RB-2), which main has not got yet.
LIFT = '''from vibetracks.spec.marks import proves


@proves("RB-2", purpose="The arm lifts the part clear of the bin")
def test_lift():
    assert True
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


def features_of(doc: dict) -> list[str]:
    def walk(node):
        yield node
        for child in node.get("children") or []:
            yield from walk(child)
    return sorted({n["feature"]["id"] for n in walk(doc["root"]) if n["kind"] == "feature"})


def checks_of(doc: dict) -> dict[str, dict]:
    def walk(node):
        yield node
        for child in node.get("children") or []:
            yield from walk(child)
    return {n["title"]: n for n in walk(doc["root"]) if n["kind"] == "check"}


class ReleaseTreeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="vt-spec-release-")).resolve()
        cls.home = cls.tmp / "home"
        cls.home.mkdir()
        cls.patch = mock.patch.dict(os.environ, {"HOME": str(cls.home), "VT_HOME": str(cls.home / ".vibetracks")})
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
        (cls.repo / "features" / "RB-1 - Reach.md").write_text(feature("RB-1", "Reach"))
        (cls.repo / "tests" / "test_reach.py").write_text(REACH)
        (cls.repo / "tests" / "test_grip.py").write_text(GRIP)
        git(cls.repo, "add", "-A")
        git(cls.repo, "commit", "-q", "-m", "robot")
        cls.main_tip = git(cls.repo, "rev-parse", "HEAD")
        # the lane: a new feature note and its test, and a changed test, committed on vt/robot-x only
        cls.lane = cls.tmp / "robot-lane"
        git(cls.repo, "worktree", "add", "-q", "-b", "vt/robot-x", str(cls.lane))
        (cls.lane / "features" / "RB-2 - Lift.md").write_text(feature("RB-2", "Lift"))
        (cls.lane / "tests" / "test_lift.py").write_text(LIFT)
        (cls.lane / "tests" / "test_grip.py").write_text(GRIP.replace("assert True", "assert 2 > 1"))
        git(cls.lane, "add", "-A")
        git(cls.lane, "commit", "-q", "-m", "lift")
        vt_init.init(person="owner@example.com", scan=[str(cls.code)])
        cls.space = cls.home / "vt" / "home"
        (cls.space / "tracks" / "robot.md").write_text(NOTE)
        cls.out = cls.space / "producers" / "spec-robot"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.patch.stop()
        subprocess.run(["git", "-C", str(cls.repo), "worktree", "prune"], capture_output=True)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self) -> None:
        shutil.rmtree(self.out, ignore_errors=True)       # every test starts from no results

    def vt(self, *args: str) -> subprocess.CompletedProcess:
        env = {**os.environ, "PYTHONPATH": str(REPO), "PYTHONDONTWRITEBYTECODE": "1"}
        done = subprocess.run([sys.executable, "-m", "vibetracks", *args], cwd=str(self.tmp), env=env,
                              capture_output=True, text=True, timeout=300)
        return done

    def tree(self) -> dict:
        return json.loads((self.out / "tree.json").read_text(encoding="utf-8"))

    def test_a_lane_run_publishes_the_release_spec_and_keeps_its_results_as_a_run(self) -> None:
        done = self.vt("spec", "run", "robot", "--checkout", str(self.lane))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("lane run (shown, never counted): on vt/robot-x, not main", done.stdout)
        doc = self.tree()
        # the spec is main's: the lane's unmerged RB-2 note is not a feature of the track yet
        self.assertEqual(features_of(doc), ["RB-1"], "the lane's unmerged feature list is never the track's spec")
        self.assertEqual(doc["head"], {"sha": self.main_tip, "short": self.main_tip[:12], "dirty": False,
                                       "branch": "main"})
        # the run is the lane's, shown with its channel; its new test names a feature the release has not got
        row = read_jsonl(self.out / "runs_table.jsonl")[-1]
        run = doc["suites"][0]["run"]
        self.assertEqual((run["run_id"], run["channel"], run["branch"]), (row["run_id"], "lane", "vt/robot-x"))
        self.assertIn("1 check(s) name RB-2, which is not a feature note: unit:tests/test_lift.py::test_lift", doc["problems"])
        checks = checks_of(doc)
        self.assertEqual(sorted(checks), ["test_grip", "test_lift", "test_reach"], "the lane's results are all there")
        # stale against the release: a test file the lane changed ran on code main has not got; an unchanged one did not
        self.assertTrue(checks["test_grip"]["stale"], "test_grip.py differs between the lane run and main")
        self.assertFalse(checks["test_reach"]["stale"], "test_reach.py is the same on the lane and on main")
        self.assertIn("feature tree written", done.stdout)
        self.assertIn(f"main at {self.main_tip[:12]}", done.stdout, "the run says which spec the tree is")

    def test_the_spec_is_the_branch_tip_not_the_main_checkouts_working_tree(self) -> None:
        # uncommitted work in the [repos] checkout (a peer's new note, an edited one) is not the release's spec
        draft = self.repo / "features" / "RB-3 - Sort.md"
        draft.write_text(feature("RB-3", "Sort"))
        reach = self.repo / "features" / "RB-1 - Reach.md"
        reach.write_text(feature("RB-1", "Reach far"))
        try:
            done = self.vt("spec", "tree", "robot", "--write")
        finally:
            draft.unlink()
            git(self.repo, "checkout", "-q", "--", "features")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        doc = self.tree()
        self.assertEqual(features_of(doc), ["RB-1"])
        self.assertEqual(checks_of(doc), {}, "no run yet: no checks")
        self.assertEqual((doc["head"]["sha"], doc["head"]["dirty"], doc["head"]["branch"]),
                         (self.main_tip, False, "main"), "built from main's tip, never the dirty working tree")
        title = next(n for n in doc["root"]["children"][0]["children"] if n["kind"] == "feature")["title"]
        self.assertEqual(title, "Reach", "the committed note, not the edit in the working tree")

    def test_the_spec_is_the_release_branch_when_the_main_checkout_is_on_another(self) -> None:
        git(self.repo, "checkout", "-q", "-b", "wip")
        try:
            (self.repo / "features" / "RB-4 - Wip.md").write_text(feature("RB-4", "Wip"))
            git(self.repo, "add", "-A")
            git(self.repo, "commit", "-q", "-m", "wip")
            done = self.vt("spec", "tree", "robot", "--write")
        finally:
            git(self.repo, "checkout", "-q", "main")
            git(self.repo, "branch", "-q", "-D", "wip")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        doc = self.tree()
        self.assertEqual(features_of(doc), ["RB-1"])
        self.assertEqual(doc["head"]["branch"], "main")

    def test_a_tree_write_from_a_lane_checkout_is_the_same_release_tree(self) -> None:
        release = self.vt("spec", "run", "robot")
        self.assertEqual(release.returncode, 0, release.stdout + release.stderr)
        self.assertIn("release run: a clean checkout of main", release.stdout)
        before = (self.out / "tree.json").read_bytes()
        done = self.vt("spec", "tree", "robot", "--write", "--checkout", str(self.lane))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("unchanged", done.stdout)
        self.assertEqual((self.out / "tree.json").read_bytes(), before, "--checkout never changes whose spec it is")

    def test_no_release_checkout_on_this_host_writes_no_tree(self) -> None:
        release = self.vt("spec", "run", "robot")
        self.assertEqual(release.returncode, 0, release.stdout + release.stderr)
        before = (self.out / "tree.json").read_bytes()
        config = core_config.read_config()
        mapped = dict(config.data["repos"])
        config.data["repos"] = {k: v for k, v in mapped.items() if k != "github.com/example/robot"}
        core_config.write_config(config)
        try:
            done = self.vt("spec", "run", "robot", "--checkout", str(self.lane))
        finally:
            config = core_config.read_config()
            config.data["repos"] = mapped
            core_config.write_config(config)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("feature tree not written", done.stdout)
        self.assertIn("has no checkout on this host", done.stdout)
        self.assertEqual((self.out / "tree.json").read_bytes(), before, "the release tree is left as it was")
        self.assertEqual(read_jsonl(self.out / "runs_table.jsonl")[-1]["facets"]["channel"], "lane",
                         "the lane run's results are kept")


if __name__ == "__main__":
    unittest.main()
