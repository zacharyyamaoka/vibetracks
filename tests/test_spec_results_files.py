"""What ``vt spec run`` leaves in ``producers/spec-<slug>/`` (PEP 0011 §2.1, contract C(3)): the feature tree file the
bundle refs for the Spec tab, files a peer and vt serve can read, and item rows with no host's absolute path.

- P-01: every run writes ``tree.json`` (vt-spec-tree/1 as ``build_tree`` returns it, with ``results`` relative, no
  ``run`` block and no absolute path); ``vt spec tree --write`` writes the same bytes, and only when they change.
- P-03: every file the runner writes atomically has the mode ``open()`` would give it (``0o666 & ~umask``), never
  mkstemp's 0600.
- P-04: item rows name paths relative to the checkout; a path outside it is its basename plus "(outside the repo)",
  in a traceback too, so the export's leak scan finds nothing in them.

A throwaway machine (HOME, VT_HOME) holds a space whose note declares ``vibe-spec.repo``; the repo is a temporary git
checkout found through config.toml's ``[repos]``. Synthetic data only (this repo is public).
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

from vibetracks.core import init as vt_init
from vibetracks.core.export import ABSOLUTE
from vibetracks.spec import registry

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

#: A failing test whose message names its own file (inside the checkout) and a file in someone's home (outside it),
#: and a regression check whose report was written down outside the repo.
PYTESTS = '''from vibetracks.spec.marks import proves


@proves("RB-1", purpose="The arm's reach covers the bin")
def test_reach():
    assert True


@proves("RB-1", purpose="The plan is read before a pick", bug="the plan is never read", reported="2026-10-16",
        source="/home/someone/notes/Daily Note - Oct 16 2026.md#Grip")
def test_reads_the_plan():
    raise AssertionError("expected the plan at /home/someone/notes/plan.md, read by " + __file__)
'''

#: A unittest failure: its traceback names the test file by its absolute path ("File \"/.../utests/test_u.py\"").
UNITTESTS = '''import unittest


class Grip(unittest.TestCase):
    def test_closes(self):
        self.assertTrue(False, "the gripper stayed open")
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
    legacy: {runner: unittest, start: utests, title: Legacy tests}
---
The robot.
"""


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", str(cwd), *args],
                          capture_output=True, text=True, check=True)
    return done.stdout.strip()


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []


def current_umask() -> int:
    mask = os.umask(0)
    os.umask(mask)
    return mask


class SpecResultsFilesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="vt-spec-files-")).resolve()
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
        (cls.repo / "utests").mkdir()
        git(cls.repo, "init", "-q", "-b", "main")
        git(cls.repo, "remote", "add", "origin", "https://github.com/example/robot.git")
        (cls.repo / "Project.vibetrack").write_text(PROJECT)
        (cls.repo / "features" / "RB-1 - Reach.md").write_text(FEATURE)
        (cls.repo / "tests" / "test_robot.py").write_text(PYTESTS)
        (cls.repo / "utests" / "test_u.py").write_text(UNITTESTS)
        git(cls.repo, "add", "-A")
        git(cls.repo, "commit", "-q", "-m", "robot")
        vt_init.init(person="owner@example.com", scan=[str(cls.code)])
        cls.space = cls.home / "vt" / "home"
        (cls.space / "tracks" / "robot.md").write_text(NOTE)
        cls.out = cls.space / "producers" / "spec-robot"
        cls.first = cls.vt("spec", "run", "robot")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.patch.stop()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def vt(cls, *args: str, umask: int = -1) -> subprocess.CompletedProcess:
        env = {**os.environ, "PYTHONPATH": str(REPO), "PYTHONDONTWRITEBYTECODE": "1"}
        return subprocess.run([sys.executable, "-m", "vibetracks", *args], cwd=str(cls.tmp), env=env,
                              capture_output=True, text=True, timeout=300, umask=umask)

    def setUp(self) -> None:
        self.assertEqual(self.first.returncode, 0, self.first.stdout + self.first.stderr)

    # ------------------------------------------------------------------------------------------------ P-01
    def test_p01_every_run_writes_a_portable_tree_file(self) -> None:
        path = self.out / "tree.json"
        self.assertTrue(path.is_file(), f"no tree.json in {sorted(p.name for p in self.out.iterdir())}")
        from vibetracks.spec import tree   # noqa: PLC0415 - after the red: check_tree is part of the fix

        text = path.read_text(encoding="utf-8")
        doc = json.loads(text)
        self.assertEqual(tree.check_tree(doc), [], "tree.json is a valid vt-spec-tree/1 document")
        self.assertEqual(doc["schema"], "vt-spec-tree/1")
        self.assertEqual(doc["results"], "producers/spec-robot", "results is relative to the space")
        self.assertNotIn("run", doc, "live run status comes from vt serve /processes, never the file")
        self.assertNotIn(str(self.repo), text)
        self.assertNotIn(os.path.realpath(self.repo), text)
        self.assertNotIn(str(self.space), text)
        self.assertNotIn("/home/", text)
        self.assertIsNone(ABSOLUTE.search(text), "the export's leak scan finds no absolute path in it")
        # the content is the tree: both suites ran, 2 of 3 tests failed, the feature is under its area
        self.assertEqual({s["id"]: s["run"]["metrics"]["failed"] for s in doc["suites"]}, {"unit": 1, "legacy": 1})
        self.assertEqual((doc["counts"]["checks"], doc["counts"]["passed"]), (3, 1))
        feature = next(n for a in doc["root"]["children"] for n in a["children"] if n["id"] == "feature:RB-1")
        self.assertEqual((feature["passed"], feature["total"]), (1, 2))
        # a mutation the validator must catch, so the check above can fail
        self.assertTrue(tree.check_tree({**doc, "run": {"busy": False}}))
        self.assertTrue(tree.check_tree({**doc, "results": str(self.out)}))

    def test_p01_the_tree_says_which_runs_count(self) -> None:
        """Each suite's latest run says its channel, so a view styles a lane run (shown, never counted) apart from a
        release run (PEP 0011 §2.1; P6: claimed and proposed are styled apart): the tree holds lane runs too."""
        from vibetracks.spec import tree   # noqa: PLC0415

        doc = json.loads((self.out / "tree.json").read_text(encoding="utf-8"))
        rows = {row["run_id"]: row for row in read_jsonl(self.out / "runs_table.jsonl")}
        for suite in doc["suites"]:
            run = suite["run"]
            self.assertIn(run.get("channel"), ("release", "lane"), suite["id"])
            self.assertEqual(run["channel"], rows[run["run_id"]]["facets"]["channel"], suite["id"])
        broken = {**doc, "suites": [{**doc["suites"][0], "run": {**doc["suites"][0]["run"], "channel": "maybe"}}]}
        self.assertTrue(tree.check_tree(broken), "the validator refuses a channel that is neither")

    def test_p01_an_unchanged_write_keeps_the_bytes(self) -> None:
        path = self.out / "tree.json"
        self.assertTrue(path.is_file(), "no tree.json after vt spec run")
        before = path.read_bytes()
        stat = path.stat()
        done = self.vt("spec", "tree", "robot", "--write")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("unchanged", done.stdout)
        self.assertEqual(path.read_bytes(), before, "vt spec tree --write gives the bytes the run wrote")
        after = path.stat()
        self.assertEqual((after.st_ino, after.st_mtime_ns), (stat.st_ino, stat.st_mtime_ns),
                         "an unchanged tree is never rewritten")
        # a new run changes what the tree says, so the file is rewritten
        again = self.vt("spec", "run", "robot", "--suite", "unit")
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        doc = json.loads(path.read_text(encoding="utf-8"))
        newest = read_jsonl(self.out / "runs_table.jsonl")[-1]["run_id"]
        self.assertEqual(next(s for s in doc["suites"] if s["id"] == "unit")["run"]["run_id"], newest)

    # ------------------------------------------------------------------------------------------------ P-03
    def test_p03_results_files_have_the_umask_mode(self) -> None:
        wanted = 0o666 & ~current_umask()
        names = ["kpi_catalog.json", "history.json", "tree.json",
                 read_jsonl(self.out / "runs_table.jsonl")[0]["items"]["path"]]
        modes = {name: oct((self.out / name).stat().st_mode & 0o777) for name in names if (self.out / name).exists()}
        self.assertEqual(modes, {name: oct(wanted) for name in names})
        record = registry.home() / f"{registry.records('robot')[0]['id']}.json"
        self.assertEqual(oct(record.stat().st_mode & 0o777), oct(wanted), "the process record too")

    def test_p03_the_mode_follows_the_umask_not_a_constant(self) -> None:
        done = self.vt("spec", "run", "robot", "--suite", "legacy", umask=0o027)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        newest = read_jsonl(self.out / "runs_table.jsonl")[-1]["items"]["path"]
        modes = {name: oct((self.out / name).stat().st_mode & 0o777)
                 for name in ("kpi_catalog.json", "history.json", "tree.json", newest)}
        self.assertEqual(modes, {name: oct(0o640) for name in modes})

    # ------------------------------------------------------------------------------------------------ P-04
    def test_p04_item_rows_carry_no_absolute_path(self) -> None:
        rows = read_jsonl(self.out / "runs_table.jsonl")[:2]
        items = [item for row in rows for item in read_jsonl(self.out / row["items"]["path"])]
        self.assertEqual(len(items), 3)
        for item in items:
            text = json.dumps(item, ensure_ascii=False)
            self.assertNotIn(str(self.repo), text, item["item_id"])
            self.assertNotIn(os.path.realpath(self.repo), text, item["item_id"])
            self.assertNotIn("/home/", text, item["item_id"])
            self.assertIsNone(ABSOLUTE.search(text), item["item_id"])
        by = {item["title"]: item for item in items}
        plan = by["test_reads_the_plan"]
        self.assertEqual(plan["file"], "tests/test_robot.py")
        self.assertEqual(plan["bugs"]["RB-1"]["source"], "Daily Note - Oct 16 2026.md#Grip (outside the repo)")
        self.assertIn("plan.md (outside the repo)", plan["message"])
        self.assertIn("read by tests/test_robot.py", plan["message"], "a path inside the checkout is relative")
        grip = by["test_closes"]
        self.assertIn('File "utests/test_u.py"', grip["message"], "a traceback names the file relative to the checkout")
        self.assertEqual(grip["file"], "utests/test_u.py")



class PortablePathsTest(unittest.TestCase):
    """P-04's rule on its own: what is rewritten, and what a message may say about URLs and routes untouched."""

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="vt-spec-paths-")).resolve()

    def tearDown(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)

    def test_p04_paths_in_text(self) -> None:
        from vibetracks.spec.paths import portable, portable_path, portable_text  # noqa: PLC0415

        root = str(self.root)
        cases = {
            f'File "{root}/tests/test_a.py", line 3': 'File "tests/test_a.py", line 3',
            f"{root}/tests/test_a.py:12: AssertionError": "tests/test_a.py:12: AssertionError",
            f"(in {root})": "(in .)",
            f"{root}-lane/tests/a.py": "a.py (outside the repo)",     # a sibling folder is not the checkout
            "see /home/alice/notes/plan.md, then": "see plan.md (outside the repo), then",
            'File "/usr/lib/python3/x/case.py", line 9': 'File "case.py (outside the repo)", line 9',
            "C:\\Users\\alice\\repo\\a.py failed": "a.py (outside the repo) failed",
            "~/notes/plan.md": "plan.md (outside the repo)",
            "file:///home/alice/x.html": "x.html (outside the repo)",
            "GET /spec/doc answered 404": "GET /spec/doc answered 404",
            "/health is up": "/health is up",
            "see https://example.com/home/alice/x and vibetracks/home/static/a.js":
                "see https://example.com/home/alice/x and vibetracks/home/static/a.js",
        }
        for given, wanted in cases.items():
            self.assertEqual(portable_text(given, self.root), wanted, given)
            self.assertIsNone(ABSOLUTE.search(portable_text(given, self.root)), given)
        self.assertEqual(portable_path("/home/alice/notes/Daily Note - Oct 16 2026.md#Grip", self.root),
                         "Daily Note - Oct 16 2026.md#Grip (outside the repo)")
        self.assertEqual(portable_path(f"{root}/features/RB-1 - Reach.md", self.root), "features/RB-1 - Reach.md")
        self.assertEqual(portable_path("chat", self.root), "chat")
        self.assertEqual(portable({"a": [f"{root}/x.py", 3, None], "b": {"c": "/home/alice/y.md"}}, self.root),
                         {"a": ["x.py", 3, None], "b": {"c": "y.md (outside the repo)"}})


if __name__ == "__main__":
    unittest.main()
