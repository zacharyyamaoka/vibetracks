"""vt serve's long-lived child processes never sit in the caller's working folder.

WHY (2026-11-25, vibetracks-dev CI run 45693736250, windows): a test killed `vt serve` (TerminateProcess) and the box
watch child it had started (PEP 0028 §10) lived on with the test's temporary folder as its working directory; Windows
refuses to delete a folder that is a process's working directory, so the folder's cleanup failed (WinError 32). A
child that outlives its parent for a moment must not pin a folder someone may delete: a person's checkout, a scratch
HOME, a test's temp dir.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from vibetracks.views import boxwatch, live


def cwd_of(pid: int) -> Path | None:
    try:
        return Path(os.readlink(f"/proc/{pid}/cwd"))
    except OSError:
        return None


@unittest.skipUnless(Path("/proc/self/cwd").exists(), "reads a child's working directory from /proc")
class ChildCwdTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.here = Path(folder.name).resolve()
        before = os.getcwd()
        os.chdir(self.here)
        self.addCleanup(os.chdir, before)

    def test_the_box_watch_child_does_not_sit_in_the_callers_folder(self) -> None:
        watch = boxwatch.BoxWatch(interval=0.05).start()
        self.addCleanup(watch.close)
        self.assertIsNotNone(cwd_of(watch.proc.pid))
        self.assertNotEqual(cwd_of(watch.proc.pid), self.here)

    def test_the_notes_watch_child_does_not_sit_in_the_callers_folder(self) -> None:
        watch = live.NotesWatch([self.here], lambda moved: None).start()
        self.addCleanup(watch.close)
        self.assertIsNotNone(cwd_of(watch.proc.pid))
        self.assertNotEqual(cwd_of(watch.proc.pid), self.here)

    def test_vt_serve_itself_leaves_the_folder_it_was_started_in(self) -> None:
        # WHY (vibetracks-dev run 45698376148, windows): under a venv the test's process is a launcher and vt serve the
        # real interpreter below it, which lives ~0.4 s after the launcher is killed; started in the test's temp folder,
        # it held that folder past the cleanup (WinError 32). vt serve leaves the folder it was started in once its
        # config is read, so no process it is or starts pins a folder someone may delete.
        repo = Path(__file__).resolve().parents[1]
        env = {**os.environ, "VT_HOME": str(self.here / "vthome"), "HOME": str(self.here), "PYTHONPATH": str(repo),
               "PYTHONDONTWRITEBYTECODE": "1"}
        bundle = self.here / "bundle"
        bundle.mkdir()
        serve = subprocess.Popen([sys.executable, "-m", "vibetracks.views", "serve", "--port", "0", "--bundle", str(bundle)],
                                 cwd=str(self.here), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.addCleanup(serve.wait, 10)
        self.addCleanup(serve.terminate)
        line, end = "", time.time() + 30
        while "http://127.0.0.1:" not in line and time.time() < end:
            line = serve.stdout.readline()
            if not line:
                break
        self.assertIn("http://127.0.0.1:", line, "vt serve did not start")
        self.assertNotEqual(cwd_of(serve.pid), self.here)


if __name__ == "__main__":
    unittest.main()
