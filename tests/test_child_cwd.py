"""vt serve's long-lived child processes never sit in the caller's working folder.

WHY (2026-11-25, vibetracks-dev CI run 45693736250, windows): a test killed `vt serve` (TerminateProcess) and the box
watch child it had started (PEP 0028 §10) lived on with the test's temporary folder as its working directory; Windows
refuses to delete a folder that is a process's working directory, so the folder's cleanup failed (WinError 32). A
child that outlives its parent for a moment must not pin a folder someone may delete: a person's checkout, a scratch
HOME, a test's temp dir.
"""

from __future__ import annotations

import os
import tempfile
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


if __name__ == "__main__":
    unittest.main()
