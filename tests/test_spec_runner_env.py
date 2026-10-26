"""Where a suite runs: the interpreter a pytest suite gets, the page the browser suites get, and how a harness runs.

- P-02: a pytest suite runs under the nearest ``.venv`` walking up from its start folder to the checkout (a monorepo
  may keep one uv env per package), then the main checkout's the same way, then this Python. A suite whose every
  check errors at import says so as the run's problem: "no test could import (…)".
- P-05: ``--target lane`` starts ``python3 -m vibetracks.views serve`` over the fixture bundle on a free port and waits
  on ``/health`` (the old computed ``/home/doc`` is retired, PEP 0011 §6). A harness file ending in ``.mjs``
  runs as ``node <file> --json <out>`` with ``VT_PORT`` set to a free lane port; its ``ok`` / ``FAIL`` lines are its
  checks when it writes no JSON (the bundle-page harnesses in tests/browser start their own ``vt serve``).

No server is started here and no port is bound: ``subprocess.Popen``, the readiness probe and the port picker are
stand-ins. Synthetic data only.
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

from vibetracks.spec import config as spec_config, run
from vibetracks.spec.config import SpecConfig, Suite

REPO = Path(__file__).resolve().parents[1]


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", str(cwd), *args],
                          capture_output=True, text=True, check=True)
    return done.stdout.strip()


def fake_python(folder: Path, windows: bool = False) -> Path:
    path = folder / ".venv" / ("Scripts/python.exe" if windows else "bin/python")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n", encoding="utf-8")
    path.chmod(0o755)
    return path


class Recorded:
    """``run._execute`` that records each command and its env instead of running it."""

    def __init__(self, write=None) -> None:
        self.calls: list[tuple[list[str], dict]] = []
        self.write = write

    def __call__(self, command, cwd, env, log, timeout):
        self.calls.append((list(command), dict(env)))
        if self.write is not None:
            return self.write(command, log)
        return 0, None


class SuitePythonTest(unittest.TestCase):
    """P-02: the package's own environment, found by walking up from the suite's start folder."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="vt-spec-venv-")).resolve()
        self.root = self.tmp / "ws"
        (self.root / "src" / "pkg" / "tests").mkdir(parents=True)
        (self.root / "src" / "pkg" / "tests" / "test_a.py").write_text("def test_a():\n    pass\n")
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "ws")
        self.suite = Suite("bench", "pytest", "Bench", start="src/pkg/tests")

    def tearDown(self) -> None:
        subprocess.run(["git", "-C", str(self.root), "worktree", "prune"], capture_output=True)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def command(self, root: Path) -> list[str]:
        recorded = Recorded()
        scratch = self.tmp / "scratch"
        scratch.mkdir(exist_ok=True)
        with mock.patch.object(run, "_execute", recorded):
            run.run_pytest(self.suite, root, self.tmp / "log.txt", scratch, self.tmp / "art")
        return recorded.calls[0][0]

    def test_p02_a_package_venv_is_the_suites_interpreter(self) -> None:
        package = fake_python(self.root / "src" / "pkg")
        self.assertEqual(self.command(self.root)[0], str(package))

    def test_p02_the_nearest_venv_wins_and_the_root_one_still_counts(self) -> None:
        top = fake_python(self.root)
        self.assertEqual(self.command(self.root)[0], str(top), "no package env: the checkout's own, as before")
        package = fake_python(self.root / "src" / "pkg", windows=True)
        self.assertEqual(self.command(self.root)[0], str(package), "the nearer one wins (Scripts/python.exe too)")

    def test_p02_a_lane_worktree_uses_the_main_checkouts_package_env(self) -> None:
        lane = self.tmp / "ws-lane"
        git(self.root, "worktree", "add", "-q", "-b", "vt/bench-x", str(lane))
        package = fake_python(self.root / "src" / "pkg")      # gitignored: only the main checkout has it
        self.assertEqual(self.command(lane)[0], str(package))

    def test_p02_no_env_anywhere_is_this_python(self) -> None:
        self.assertEqual(self.command(self.root)[0], sys.executable)


class ReadOnlyGitTest(unittest.TestCase):
    """Reading a checkout's state for the tree never writes its index (no index.lock a person's git could trip on)."""

    def test_head_of_leaves_the_index_alone(self) -> None:
        from vibetracks.spec import tree  # noqa: PLC0415

        with tempfile.TemporaryDirectory(prefix="vt-spec-git-") as tmp:
            root = Path(tmp).resolve()
            (root / "a.txt").write_text("a\n")
            git(root, "init", "-q", "-b", "main")
            git(root, "add", "-A")
            git(root, "commit", "-q", "-m", "a")
            index = root / ".git" / "index"
            os.utime(root / "a.txt", ns=(index.stat().st_mtime_ns + 5_000_000_000,) * 2)   # stat changed, bytes not
            before = index.stat().st_mtime_ns
            head = tree.head_of(root)
            self.assertFalse(head["dirty"])
            self.assertEqual(index.stat().st_mtime_ns, before, "git status refreshed (rewrote) the index")


class ImportProblemTest(unittest.TestCase):
    """P-02: a suite whose every check errors at import says why, instead of reading as 0 of N passed."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="vt-spec-import-")).resolve()
        cls.root = cls.tmp / "pkg"
        (cls.root / "tests").mkdir(parents=True)
        (cls.root / "tests" / "test_a.py").write_text("import vt_missing_module_xyz\n\n\ndef test_a():\n    pass\n")
        (cls.root / "tests" / "test_b.py").write_text("from vt_missing_module_xyz import thing\n\n\ndef test_b():\n"
                                                      "    pass\n")
        git(cls.root, "init", "-q", "-b", "main")
        git(cls.root, "add", "-A")
        git(cls.root, "commit", "-q", "-m", "pkg")
        cls.env = mock.patch.dict(os.environ, {"VIBETRACKS_SPEC_HOME": str(cls.tmp / "spec-home")})
        cls.env.start()
        config = SpecConfig(track="pkg", note=cls.root / "note.md", root=cls.root, slug="pkg",
                            features=cls.root / "Project.vibetrack",
                            suites={"unit": Suite("unit", "pytest", "Unit", start="tests")}, branch="main",
                            results=cls.tmp / "space" / "producers" / "spec-pkg")
        cls.done = run.run_spec(config, ["unit"], "lane", say=lambda _text: None)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.env.stop()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_p02_every_check_failing_at_import_is_the_runs_problem(self) -> None:
        row = self.done["rows"][0]
        self.assertEqual((row["metrics"]["run"], row["metrics"]["passed"]), (2, 0))
        self.assertEqual(row["problem"], "no test could import (No module named 'vt_missing_module_xyz')")


class ImportInterruptedTest(unittest.TestCase):
    """P-02 as it happens for real (a monorepo package's suite under the wrong interpreter): one test file fails at
    import, pytest stops at the collection error, and every other collected test "never reported an outcome". The
    suite never ran, and its problem says so, instead of reading as 0 of N passed."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="vt-spec-interrupted-")).resolve()
        cls.root = cls.tmp / "pkg"
        (cls.root / "tests").mkdir(parents=True)
        (cls.root / "tests" / "test_a.py").write_text("import vt_missing_module_xyz\n\n\ndef test_a():\n    pass\n")
        (cls.root / "tests" / "test_c.py").write_text("def test_c1():\n    pass\n\n\ndef test_c2():\n    pass\n")
        git(cls.root, "init", "-q", "-b", "main")
        git(cls.root, "add", "-A")
        git(cls.root, "commit", "-q", "-m", "pkg")
        cls.env = mock.patch.dict(os.environ, {"VIBETRACKS_SPEC_HOME": str(cls.tmp / "spec-home")})
        cls.env.start()
        config = SpecConfig(track="pkg", note=cls.root / "note.md", root=cls.root, slug="pkg",
                            features=cls.root / "Project.vibetrack",
                            suites={"unit": Suite("unit", "pytest", "Unit", start="tests")}, branch="main",
                            results=cls.tmp / "space" / "producers" / "spec-pkg")
        cls.done = run.run_spec(config, ["unit"], "lane", say=lambda _text: None)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.env.stop()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_p02_an_import_error_that_stops_collection_is_the_runs_problem(self) -> None:
        row = self.done["rows"][0]
        self.assertEqual((row["metrics"]["checks"], row["metrics"]["passed"]), (3, 0), "pytest ran none of them")
        self.assertEqual(row["problem"], "no test could import (No module named 'vt_missing_module_xyz'): 1 of 3 "
                                         "checks failed at import and pytest ran none of the other 2")

    def test_p02_a_suite_that_ran_is_never_called_unimportable(self) -> None:
        failed_import = {"failed": True, "message": "E   ModuleNotFoundError: No module named 'x'"}
        never_ran = {"failed": True, "message": "the test was collected and never reported an outcome"}
        self.assertIsNone(run.import_problem([failed_import, {"failed": True, "message": "assert 1 == 2"}]))
        self.assertIsNone(run.import_problem([failed_import, {"failed": False, "message": None}]))
        self.assertIsNone(run.import_problem([never_ran, never_ran]), "a run killed mid-way is not an import problem")
        self.assertIsNone(run.import_problem([]))


class LaneServerTest(unittest.TestCase):
    """P-05: the ephemeral lane is ``vt serve`` over the fixture bundle, ready when ``/health`` answers."""

    def test_p05_the_lane_is_vt_serve_ready_on_health(self) -> None:
        started: list[tuple[list[str], dict]] = []
        probes: list[str] = []

        class Process:
            pid = 4242
            returncode = None

            def poll(self):
                return self.returncode

            def terminate(self):
                self.returncode = -15

            def wait(self, timeout=None):
                return self.returncode

        def popen(command, **kwargs):
            started.append((list(command), dict(kwargs.get("env") or {})))
            return Process()

        def get(url, timeout):
            probes.append(url)
            return 200

        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "lane.txt"
            with mock.patch.object(run.subprocess, "Popen", popen), mock.patch.object(run, "_get", get):
                with run.lane_server(REPO, log, port=4824, scratch=Path(tmp)) as url:
                    self.assertEqual(url, "http://127.0.0.1:4824/")
            text = log.read_text()
        command, env = started[0]
        self.assertEqual(command[1:4], ["-m", "vibetracks.views", "serve"])
        self.assertTrue({"vibetracks.views", "serve"} <= set(command), "the lane is vt serve")
        flags = dict(zip(command[4::2], command[5::2]))
        self.assertEqual(flags["--port"], "4824")
        self.assertEqual(Path(flags["--bundle"]), REPO / "fixtures" / "expected" / "bundle")
        self.assertTrue(Path(flags["--spool"]).is_relative_to(Path(tmp)), "act/* from a lane page never reach "
                        "this machine's spool")
        self.assertEqual(Path(env["VT_HOME"]).parent, Path(tmp), "nor its config.toml or bundle")
        self.assertEqual(probes, ["http://127.0.0.1:4824/health"])
        self.assertNotIn("/home/doc", text)
        self.assertIn("vibetracks.views serve", text)


class MjsHarnessTest(unittest.TestCase):
    """P-05: an ``.mjs`` harness runs under node, on a free lane port, its ``ok`` / ``FAIL`` lines its checks."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="vt-spec-mjs-")).resolve()
        self.root = self.tmp / "repo"
        (self.root / "tests" / "browser").mkdir(parents=True)
        (self.root / "tests" / "browser" / "page_check.mjs").write_text(
            "console.log(`ok   the page draws (VT_PORT ${process.env.VT_PORT})`)\n"
            "console.log('FAIL the Stop button has no box')\n"
            "console.log('page_check: FAIL (1)')\nprocess.exit(1)\n", encoding="utf-8")
        self.scratch = self.tmp / "scratch"
        self.scratch.mkdir()
        self.art = self.tmp / "art"
        self.art.mkdir()

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_p05_harness_files_may_be_mjs(self) -> None:
        suite = spec_config._suite(self.root, "browser", {"runner": "harness", "files": ["tests/browser/page_check.mjs"]})
        self.assertEqual(suite.files, ("tests/browser/page_check.mjs",))
        self.assertFalse(suite.needs_target, "an .mjs harness starts its own vt serve: no lane page to start")
        with self.assertRaisesRegex(spec_config.SpecError, "harness files"):
            spec_config._suite(self.root, "browser", {"runner": "harness", "files": ["tests/browser/x.sh"]})

    def test_p05_an_mjs_harness_runs_with_node_on_the_lane_port(self) -> None:
        def write(command, log):
            with open(log, "a", encoding="utf-8") as sink:
                sink.write("ok   the page draws\nFAIL the Stop button has no box\npage_check: FAIL (1)\n")
            return 1, None

        recorded = Recorded(write)
        suite = Suite("browser", "harness", "Browser", files=("tests/browser/page_check.mjs",))
        log = self.tmp / "log.txt"
        log.write_text("HEAD abc;\n")
        with mock.patch.object(run, "_execute", recorded), mock.patch.object(run, "lane_port", lambda *a, **k: 4824), \
                mock.patch.object(run, "_node", lambda: "/usr/bin/node"):
            items, reported, code, problem = run.run_harness(suite, self.root, log, self.scratch, "", self.art)
        command, env = recorded.calls[0]
        self.assertEqual(command, ["/usr/bin/node", str(self.root / "tests/browser/page_check.mjs"), "--json",
                                   str(self.scratch / "browser-page_check.json")])
        self.assertEqual(env["VT_PORT"], "4824")
        self.assertEqual([(i["title"], i["status"]) for i in items],
                         [("the page draws", "pass"), ("the Stop button has no box", "fail")])
        self.assertEqual((reported, code), (2, 1))

    def test_p05_a_real_node_run(self) -> None:
        node = shutil.which("node")
        if node is None:
            self.skipTest("node is not installed")
        suite = Suite("browser", "harness", "Browser", files=("tests/browser/page_check.mjs",))
        log = self.tmp / "log.txt"
        log.write_text("HEAD abc;\n")
        with mock.patch.object(run, "lane_port", lambda *a, **k: 4824):
            items, reported, code, problem = run.run_harness(suite, self.root, log, self.scratch, "", self.art)
        self.assertEqual([(i["title"], i["status"]) for i in items],
                         [("the page draws (VT_PORT 4824)", "pass"), ("the Stop button has no box", "fail")])
        self.assertEqual((reported, code, problem), (2, 1, None))

    def test_p05_a_crash_after_greens_and_a_skip_are_said(self) -> None:
        if shutil.which("node") is None:
            self.skipTest("node is not installed")
        browser = self.root / "tests" / "browser"
        (browser / "crash.mjs").write_text("console.log('ok   the page draws')\nthrow new Error('boom')\n")
        (browser / "skipped.mjs").write_text("console.log('SKIP skipped: no Playwright here')\nprocess.exit(0)\n")
        suite = Suite("browser", "harness", "Browser", files=("tests/browser/crash.mjs", "tests/browser/skipped.mjs"))
        log = self.tmp / "log.txt"
        log.write_text("HEAD abc;\n")
        with mock.patch.object(run, "lane_port", lambda *a, **k: 4824):
            items, reported, code, problem = run.run_harness(suite, self.root, log, self.scratch, "", self.art)
        self.assertEqual([(i["title"], i["status"]) for i in items],
                         [("the page draws", "pass"), ("crash exited 1 after its checks", "error"),
                          ("skipped did not report", "skip")])
        self.assertEqual(items[2]["message"], "SKIP skipped: no Playwright here")


if __name__ == "__main__":
    unittest.main()
