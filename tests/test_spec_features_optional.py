"""``vibe-spec.features`` is optional (vt-track-1): a note that names no descriptor has no feature list, and that is
not a problem (fix round Q-01).

The Spec tab showed "cannot read Project.vibetrack: Descriptor does not exist" for every note without a ``features``
key, because the parser defaulted it to the Aug 25 descriptor model's file name. A note that does name a descriptor
still reads its features, and one that names a missing descriptor still says so: absent is not broken, broken is.

A throwaway machine (HOME, VT_HOME) holds a space; the repo is a temporary git checkout found through config.toml's
``[repos]``. Synthetic data only (this repo is public).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from vibetracks.core import init as vt_init
from vibetracks.spec import config as spec_config
from vibetracks.spec import tree as spec_tree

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

FEATURE = """---
vibe-track: feature
vibe-id: RB-1
vibe-status: running
vibe-description: 'The arm reaches the bin.'
vibe-areas:
- arm
---

# Reach

The arm reaches the bin.
"""

TESTS = '''from vibetracks.spec.marks import proves


@proves("RB-1", purpose="The arm's reach covers the bin")
def test_reach():
    assert True


def test_unlinked():
    assert True
'''


def note(track: str, features: str | None) -> str:
    line = f"  features: {features}\n" if features is not None else ""
    return (f"---\nvibe-track: 1\nvibe-id: {track}\nvibe-title: Robot\nvibe-spec:\n  repo: github.com/example/robot\n"
            f"  branch: main\n{line}  suites:\n    unit: {{runner: pytest, start: tests, title: Unit tests}}\n---\n")


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", str(cwd), *args],
                          capture_output=True, text=True, check=True)
    return done.stdout.strip()


class FeaturesOptionalTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="vt-spec-nofeat-")).resolve()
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
        # WHY not Project.vibetrack: the old default found that name on its own; this repo names its descriptor
        (cls.repo / "Plan.vibetrack").write_text(PROJECT)
        (cls.repo / "features" / "RB-1 - Reach.md").write_text(FEATURE)
        (cls.repo / "tests" / "test_robot.py").write_text(TESTS)
        git(cls.repo, "add", "-A")
        git(cls.repo, "commit", "-q", "-m", "robot")
        vt_init.init(person="owner@example.com", scan=[str(cls.code)])
        cls.space = cls.home / "vt" / "home"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.patch.stop()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def spec(self, track: str, features: str | None) -> spec_config.SpecConfig:
        path = self.space / "tracks" / f"{track}.md"
        path.write_text(note(track, features))
        self.addCleanup(path.unlink)
        config = spec_config.read_spec(path)
        assert config is not None
        return config

    def test_no_features_key_is_no_feature_list_and_no_problem(self) -> None:
        config = self.spec("bare", None)
        doc = spec_tree.tree_document(config)
        self.assertEqual(doc["problems"], [], "absent is not a problem: no 'cannot read Project.vibetrack' line")
        self.assertIsNone(config.features, "no features key names no descriptor (vt-track-1: optional)")
        self.assertNotIn("Project.vibetrack", json.dumps(doc))
        self.assertEqual((doc["counts"]["features"], doc["counts"]["features_with_checks"]), (0, 0))
        self.assertEqual([n["kind"] for n in doc["root"]["children"]], [], "no areas, no features: nothing has run")
        self.assertEqual(spec_tree.check_tree(doc), [], "still a valid vt-spec-tree/1 document")

    def test_a_named_descriptor_still_reads_its_features(self) -> None:
        config = self.spec("named", "Plan.vibetrack")
        self.assertEqual(config.features, self.repo / "Plan.vibetrack")
        doc = spec_tree.tree_document(config)
        self.assertEqual(doc["problems"], [])
        self.assertEqual(doc["counts"]["features"], 1)
        self.assertEqual([n["id"] for n in doc["root"]["children"]], ["area:arm"])

    def test_a_named_descriptor_that_is_missing_is_still_a_problem(self) -> None:
        # WHY: a note that names a descriptor and gets nothing is broken, and the tab says so; only absence is quiet
        config = self.spec("missing", "Gone.vibetrack")
        doc = spec_tree.tree_document(config)
        self.assertEqual(len(doc["problems"]), 1, doc["problems"])
        self.assertIn("Gone.vibetrack", doc["problems"][0])
        self.assertNotIn(str(self.repo), doc["problems"][0], "the problem names no checkout path")


if __name__ == "__main__":
    unittest.main()
