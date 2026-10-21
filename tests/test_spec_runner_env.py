"""Where a suite runs: the interpreter a pytest suite gets, the page the browser suites get, and how a harness runs.

- P-02: a pytest suite runs under the nearest ``.venv`` walking up from its start folder to the checkout (a monorepo
  may keep one uv env per package), then the main checkout's the same way, then this Python. A suite whose every
  check errors at import says so as the run's problem: "no test could import (…)".
- P-05: ``--target lane`` starts ``python3 -m vibetracks.views serve`` over the fixture bundle on a free port and waits
  on ``/health`` (the Clank backend and its ``/home/doc`` are retired, PEP 0011 §6). A harness file ending in ``.mjs``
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


if __name__ == "__main__":
    unittest.main()
