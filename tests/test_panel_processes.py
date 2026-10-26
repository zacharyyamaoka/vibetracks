"""The process registry and ``GET /processes``, the bottom panel's list (docs/peps/0007, "Processes").

A record is one JSON file a runner writes; the mount passes the contract's fields through in order, newest first, and
reads a running record whose process is gone as failed. A run started from a terminal is a process too: it writes its
own record (no Stop: this backend did not start it) and a combined log of every suite's output.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import test_spec_tree as fixture
from clank.backend import mounts
from vibetracks.home import processes
from vibetracks.spec import registry
from vibetracks.spec.marks import proves

REPO = Path(__file__).resolve().parents[1]


def body(answer) -> object:
    return json.loads(b"".join(answer[2]))


class PanelMarkupTest(unittest.TestCase):
    def test_the_output_log_has_a_role_that_may_carry_a_label(self) -> None:
        """axe aria-prohibited-attr (found on a Mac 2026-10-25): a bare ``<pre>`` has no role, and an ``aria-label`` on
        a role-less element is prohibited. ``role="log"`` names what it is: a live region of appended output."""

        source = (REPO / "vibetracks" / "home" / "static" / "panel.js").read_text(encoding="utf-8")
        tags = re.findall(r'<pre class="vpn-log"[^>]*>', source)
        self.assertEqual(len(tags), 1, tags)
        self.assertIn('role="log"', tags[0])
        self.assertIn('aria-label="Output log"', tags[0], "the label stays: it is the log's accessible name")


class RegistryTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patch = mock.patch.dict(os.environ, {"VIBETRACKS_SPEC_HOME": folder.name})
        patch.start()
        self.addCleanup(patch.stop)

    def make(self, state: str = "passed", pid: int | None = None, **extra) -> dict:
        return registry.create({"id": registry.new_id(), "kind": "spec-run", "label": "Demo · unit · headless",
                                "track": extra.pop("track", "demo"), "state": state, "started_at": registry.now_iso(),
                                "ended_at": None, "pid": pid, "log_url": None, "results_url": None, "cancel": None,
                                **extra})

    def test_records_are_newest_first_and_filtered_by_track(self) -> None:
        first, second, other = self.make(), self.make(), self.make(track="other")
        self.assertEqual([r["id"] for r in registry.records()], [other["id"], second["id"], first["id"]])
        self.assertEqual([r["id"] for r in registry.records("demo")], [second["id"], first["id"]])
        self.assertTrue(registry.home().name.startswith("_"), "never a track slug")

    def test_a_running_record_whose_process_is_gone_reads_as_failed(self) -> None:
        gone = subprocess.Popen([sys.executable, "-c", "pass"])
        gone.wait()
        record = self.make(state="running", pid=gone.pid, cancel={"route": "spec-run", "body": {}})
        seen = registry.records()[0]
        self.assertEqual(seen["state"], "failed")
        self.assertIsNone(seen["cancel"], "nothing to stop")
        self.assertIn("ended without", seen["note"])
        self.assertEqual(registry.read(record["id"])["state"], "running", "a read never rewrites the file")

    def test_a_live_pid_that_is_not_a_vibetracks_runner_is_a_reused_pid(self) -> None:
        """Not read from /proc here: that path does not exist on a Mac (found there 2026-10-25, where a reused pid read
        as the runner). The command line comes through ``command_line``, which the test replaces; the Linux and the
        macOS ways of asking are each tested on their own below."""

        with mock.patch.object(registry, "command_line", lambda pid, platform=None, ps=None: b"/usr/bin/vim notes.txt"):
            self.assertFalse(registry.alive(os.getpid()))
        with mock.patch.object(registry, "command_line", lambda pid, platform=None, ps=None: b"python3 -m vibetracks run"):
            self.assertTrue(registry.alive(os.getpid()))
        with mock.patch.object(registry, "command_line", lambda pid, platform=None, ps=None: None):
            self.assertTrue(registry.alive(os.getpid()), "unreadable is not proof of death")

    @staticmethod
    def ps_says(stdout: bytes = b"", code: int = 0, error: Exception | None = None):
        calls = []

        def runner(argv, **kwargs):
            calls.append(argv)
            if error is not None:
                raise error
            return subprocess.CompletedProcess(argv, code, stdout, b"")
        runner.calls = calls
        return runner

    def test_off_linux_the_command_line_is_asked_of_ps(self) -> None:
        mine = os.getpid()                     # a live pid, so os.kill passes and only the command line decides
        runner = self.ps_says(b"/opt/homebrew/bin/python3 -m vibetracks.spec.run demo\n")
        self.assertTrue(registry.alive(mine, platform="darwin", ps=runner))
        self.assertEqual(runner.calls, [["ps", "-o", "command=", "-p", str(mine)]])
        self.assertFalse(registry.alive(mine, platform="darwin", ps=self.ps_says(b"/usr/bin/vim notes.txt\n")),
                         "a reused pid is not the record's process")
        self.assertFalse(registry.alive(mine, platform="darwin", ps=self.ps_says(b"", code=1)), "ps: no such pid")
        for label, bad in (("no ps", self.ps_says(error=FileNotFoundError("ps"))),
                           ("timeout", self.ps_says(error=subprocess.TimeoutExpired("ps", 5))),
                           ("ps failed", self.ps_says(b"", code=2))):
            with self.subTest(label):
                self.assertTrue(registry.alive(mine, platform="darwin", ps=bad), "can't tell is not dead")

    def test_off_linux_never_reads_proc(self) -> None:
        with mock.patch.object(Path, "read_bytes", side_effect=AssertionError("read /proc off Linux")):
            self.assertFalse(registry.alive(os.getpid(), platform="darwin", ps=self.ps_says(b"/usr/bin/vim\n")))

    def test_on_linux_it_still_reads_proc(self) -> None:
        if not Path(f"/proc/{os.getpid()}/cmdline").exists():
            self.skipTest("no /proc here")
        self.assertEqual(registry.command_line(os.getpid(), platform="linux"), Path(f"/proc/{os.getpid()}/cmdline").read_bytes())
        self.assertIsNone(registry.command_line(2 ** 22 + 1234567, platform="linux"))

    def test_old_finished_records_are_pruned_running_ones_kept(self) -> None:
        keep = self.make(state="running", pid=os.getpid())
        made = [self.make() for _ in range(5)]
        with mock.patch.object(registry, "alive", lambda pid: pid == os.getpid()):
            registry.prune(keep=3)
            left = [r["id"] for r in registry.records()]
        self.assertEqual(left, [m["id"] for m in reversed(made[-3:])] + [keep["id"]],
                         "the three newest, and the running one however old")

    def test_an_id_is_never_a_path(self) -> None:
        for bad in ("../x", "/etc/passwd", "", "a/b", "A", "a\x00b"):
            with self.assertRaises(ValueError):
                registry.read(bad)
        self.assertIsNone(registry.read("spec-nothing-here"))

    # ---------------------------------------------------------------- the mount
    @proves("VT-058", purpose="GET /processes lists every process newest first with the contract's fields in order, "
                              "so a new runner appears in the bottom panel without a UI change")
    def test_the_mount_passes_the_contract_through(self) -> None:
        self.make(state="running", pid=os.getpid(), log_url="spec/log?track=demo&process=x", progress={"suite": "unit"})
        self.make(state="weird")
        self.assertIn(("/processes", "vibetracks.home.processes:handle"), mounts.MOUNTS)
        answer = processes.handle("GET", "", {}, {})
        self.assertEqual(answer[0], 200)
        listed = body(answer)
        self.assertEqual(list(listed[0])[:10], list(processes.FIELDS))
        self.assertEqual(listed[0]["state"], "failed", "a state outside the contract is never passed on")
        self.assertEqual(listed[1]["progress"], {"suite": "unit"}, "a runner's own fields follow")
        self.assertNotIn("schema", listed[1])
        self.assertEqual(body(processes.handle("GET", "/", {"track": ["nope"]}, {})), [])
        self.assertEqual(processes.handle("POST", "", {}, {})[0], 501)
        self.assertEqual(processes.handle("GET", "/x", {}, {})[0], 404)


class TerminalRunTest(unittest.TestCase):
    """``python3 -m vibetracks spec run`` from a terminal is listed too, with its combined log and no Stop."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.repo = fixture.SpecRepo()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.repo.close()

    def test_a_terminal_run_writes_its_own_record_and_log(self) -> None:
        env = {**os.environ, "PYTHONPATH": str(REPO)}
        env.pop("VT_PROCESS_ID", None)
        done = subprocess.run([sys.executable, "-m", "vibetracks", "spec", "run", "--note", str(self.repo.note),
                               "--suite", "later"], cwd=str(self.repo.root), env=env, capture_output=True, text=True,
                              timeout=180)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        record = registry.records("demo")[0]
        self.assertEqual(record["state"], "passed")
        self.assertEqual(record["origin"], "terminal")
        self.assertIsNone(record["cancel"])
        self.assertEqual(record["exit_code"], 0)
        self.assertEqual(len(record["run_ids"]), 1)
        log = (registry.results_home() / record["log"]).read_text()
        self.assertIn("later: running", log)
        self.assertIn("Ran 1 test", log, "the suite's own output is in the combined log")
        self.assertIn("HEAD ", log)
        self.assertIn("later: running", done.stdout, "the terminal still sees the runner's lines")

    def test_sigterm_stops_a_terminal_run_as_cancelled(self) -> None:
        env = {**os.environ, "PYTHONPATH": str(REPO), "SPEC_DEMO_SLOW": "60"}
        env.pop("VT_PROCESS_ID", None)
        runner = subprocess.Popen([sys.executable, "-m", "vibetracks", "spec", "run", "--note", str(self.repo.note),
                                   "--suite", "unit"], cwd=str(self.repo.root), env=env, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, start_new_session=True)
        try:
            deadline = time.monotonic() + 60
            record = None
            while time.monotonic() < deadline:
                mine = [r for r in registry.records("demo") if r.get("pid") == runner.pid]
                record = mine[0] if mine else None
                if record and record.get("child_pid"):
                    break
                time.sleep(0.1)
            self.assertTrue(record and record.get("child_pid"), "the suite started")
            os.killpg(runner.pid, 15)
            asked = time.monotonic()
            code = runner.wait(timeout=15)
            self.assertLess(time.monotonic() - asked, 5)
        finally:
            if runner.poll() is None:
                runner.kill()
            runner.stdout.close()
        self.assertEqual(code, 130)
        record = registry.read(record["id"])
        self.assertEqual(record["state"], "cancelled")
        self.assertFalse(os.path.exists(f"/proc/{record.get('child_pid') or 0}") and record.get("child_pid"))
        self.assertIn("CANCELLED", (registry.results_home() / record["log"]).read_text())


if __name__ == "__main__":
    unittest.main()
