"""Stop ends a suite's whole process tree before the run says cancelled (round 3, bernini3d).

WHY: stopping a bernini3d spec run left its work running while the page said "cancelled in 31 s". vt spec run signalled
the suite's process group (vibetracks/spec/run.py ``_stop``), but bernini's harness starts each step in a session of its
own (``start_new_session=True``), so the ruler and its browser driver were outside that group and kept running. Here a
suite starts a child in a new session and a grandchild under it, the run is stopped, and nothing of the tree may be
left when ``_execute`` returns "cancelled". Linux only (the tree is read from /proc), like the bug.
"""

from __future__ import annotations

import os
import signal
import sys
import tempfile
import textwrap
import threading
import time
import unittest
from pathlib import Path

from vibetracks.spec import run


def alive(pid: int) -> bool:
    """A process that exists and is not a zombie (a zombie has exited; it only waits to be reaped)."""

    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return False
    return stat.rsplit(")", 1)[1].split()[0] != "Z"


SUITE = textwrap.dedent("""
    import os, subprocess, sys, time
    pids = sys.argv[1]
    # a step in a session of its own, as bernini's spec_harness starts each one, with a child of its own
    step = subprocess.Popen([sys.executable, "-c", (
        "import subprocess, sys, time\\n"
        "kid = subprocess.Popen([sys.executable, '-c', 'import time\\\\nwhile True: time.sleep(1)'])\\n"
        "open(sys.argv[1] + '.kid', 'w').write(str(kid.pid))\\n"
        "while True: time.sleep(1)\\n"), pids + ".step"], start_new_session=True)
    open(pids + ".me", "w").write(str(os.getpid()))
    open(pids + ".stepid", "w").write(str(step.pid))
    while True:
        time.sleep(1)
""")


@unittest.skipUnless(sys.platform.startswith("linux"), "the tree is read from /proc")
class StopEndsTheTreeTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.pids: list[int] = []

    def tearDown(self) -> None:
        for pid in self.pids:                  # never leave a process of this test behind, red or green
            try:
                os.kill(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
        run.CONTROL.stop.clear()
        self._tmp.cleanup()

    def read_pid(self, name: str, seconds: float = 20) -> int:
        path = self.dir / f"pids{name}"
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if path.is_file() and path.read_text().strip():
                pid = int(path.read_text())
                self.pids.append(pid)
                return pid
            time.sleep(0.05)
        self.fail(f"the suite never wrote {path.name}")

    def test_a_stopped_suite_leaves_no_process_behind(self) -> None:
        script = self.dir / "suite.py"
        script.write_text(SUITE, encoding="utf-8")
        log = self.dir / "suite.log"
        result: dict = {}

        def go() -> None:
            result["out"] = run._execute([sys.executable, str(script), str(self.dir / "pids")], self.dir,
                                         dict(os.environ), log, timeout=120)
            result["at"] = time.monotonic()

        worker = threading.Thread(target=go, daemon=True)
        worker.start()
        tree = [self.read_pid(".me"), self.read_pid(".stepid"), self.read_pid(".step.kid")]
        self.assertTrue(all(alive(pid) for pid in tree), "the whole tree is running before the stop")
        self.assertNotEqual(os.getsid(tree[1]), os.getsid(tree[0]), "the step runs in a session of its own")
        run.CONTROL.stop.set()
        worker.join(timeout=run.STOP_GRACE_S + 15)
        self.assertFalse(worker.is_alive(), "the stop returned")
        self.assertEqual(result["out"], (run.CANCEL_EXIT, "cancelled"))
        left = [pid for pid in tree if alive(pid)]
        self.assertEqual(left, [], "nothing of the suite's tree is left when the run says cancelled")
        self.assertIn("CANCELLED", log.read_text(encoding="utf-8"))


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
