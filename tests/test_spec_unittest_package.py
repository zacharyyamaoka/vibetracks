"""The gate's temp-dir sandbox holds under both runners (fix round Q-02, the C-16 gap).

``vt spec run vibetracks`` runs the python suite with ``runner: unittest``, which never loads tests/conftest.py, so
every spec run of that suite ran without the sandbox, and SandboxTest's own check went red there. The sandbox now
lives in tests/__init__.py, and the spec runner's unittest reporter imports a start folder that is a package before
it discovers the tests, so the package's setup runs under unittest as it does under pytest. Test modules are still
discovered as ``discover -s START`` names them, so check ids never move.

Synthetic folders only (this repo is public).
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

REPO = Path(__file__).resolve().parents[1]

SET_UP = 'import os\nos.environ["VT_PKG_SET_UP"] = "yes"\n'

SET_UP_TEST = '''import os
import unittest


class SetUpTest(unittest.TestCase):
    def test_the_package_was_set_up_first(self):
        self.assertEqual(os.environ.get("VT_PKG_SET_UP"), "yes")
'''

#: The scenario of tests/test_core_spaces.py SandboxTest, outside any Machine: what ingest would drain is the run's own.
GATE_TEST = '''import os
import tempfile
import unittest
from pathlib import Path

from vibetracks.core import ingest


class GateTest(unittest.TestCase):
    def test_the_run_has_a_temp_dir_of_its_own(self):
        gate = os.environ.get("VT_GATE_TMP")
        self.assertTrue(gate, "the package gave the run a temp dir of its own")
        self.assertEqual(tempfile.gettempdir(), gate)
        self.assertTrue(Path(ingest.fallback_spool()).is_relative_to(gate), ingest.fallback_spool())
        print("GATE", gate)
'''


class UnittestPackageTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="vt-spec-pkg-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def run_unittest(self, root: Path, start: str) -> tuple[subprocess.CompletedProcess, dict]:
        """The python suite as ``vt spec run`` starts it (vibetracks/spec/run.py run_unittest), outside the gate's
        sandbox: no VT_GATE_TMP, and a TMPDIR that stands for the machine's real one."""

        out = self.tmp / "result.json"
        outer = self.tmp / "machine-tmp"
        outer.mkdir(exist_ok=True)
        env = {k: v for k, v in os.environ.items() if k not in ("VT_GATE_TMP", "VT_LIVE", "VT_PKG_SET_UP")}
        env.update(PYTHONPATH=str(REPO), PYTHONDONTWRITEBYTECODE="1", TMPDIR=str(outer), TEMP=str(outer),
                   TMP=str(outer), HOME=str(self.tmp / "home"))
        done = subprocess.run([sys.executable, "-m", "vibetracks.spec.unittest_json", "--start", start, "--root",
                               str(root), "--out", str(out)], cwd=str(root), env=env, capture_output=True, text=True,
                              timeout=120)
        result = json.loads(out.read_text(encoding="utf-8")) if out.is_file() else {}
        return done, result

    def test_a_start_folder_that_is_a_package_is_set_up_before_its_tests(self) -> None:
        root = self.tmp / "repo"
        (root / "pkgtests").mkdir(parents=True)
        (root / "pkgtests" / "__init__.py").write_text(SET_UP)
        (root / "pkgtests" / "test_setup.py").write_text(SET_UP_TEST)
        done, result = self.run_unittest(root, "pkgtests")
        checks = {c["id"]: c["status"] for c in result.get("checks") or []}
        self.assertEqual(checks, {"test_setup.SetUpTest.test_the_package_was_set_up_first": "pass"},
                         done.stdout + done.stderr)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_the_gate_sandbox_holds_under_the_unittest_runner(self) -> None:
        root = self.tmp / "repo"
        (root / "tests").mkdir(parents=True)
        shutil.copy(REPO / "tests" / "__init__.py", root / "tests" / "__init__.py")
        (root / "tests" / "test_gate.py").write_text(GATE_TEST)
        done, result = self.run_unittest(root, "tests")
        checks = {c["id"]: c["status"] for c in result.get("checks") or []}
        self.assertEqual(checks, {"test_gate.GateTest.test_the_run_has_a_temp_dir_of_its_own": "pass"},
                         done.stdout + done.stderr)
        gate = next(line.split(" ", 1)[1] for line in done.stdout.splitlines() if line.startswith("GATE "))
        self.assertTrue(Path(gate).is_relative_to(self.tmp / "machine-tmp"), "made inside the temp dir it was given")
        self.assertFalse(Path(gate).exists(), "the run's own temp dir is removed when the run ends")


if __name__ == "__main__":
    unittest.main()
