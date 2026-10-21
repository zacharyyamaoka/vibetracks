"""The seam between ``vt ingest`` (core lane D) and a real adapter (core lane C, ``vt-adapter-codex``), PEP 0011 §2.3.

    python3 -m pytest -q tests/test_ingest_adapter_seam.py     (from the repo root)

Every step runs in a throwaway HOME: ``vt init`` writes that machine's id, the synthetic Codex home of
``tests/fixtures/codex`` is copied to ``~/.codex``, and ``vt-adapter-codex`` on PATH is the real adapter (a shim adds
``--since``, because the fixture is older than the 7-day window). The rulers are the golden ``expected-events.jsonl``
(how many lines, which sessions) and ``vt check --strict`` on the space ingest wrote.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from vibetracks.core import ingest

REPO = Path(__file__).resolve().parents[1]
FIX = REPO / "tests" / "fixtures" / "codex"
OTHER_HOST = "11111111-2222-4333-8444-555555555555"


@unittest.skipIf(os.name == "nt", "the adapter shim is a POSIX script")
class IngestCodexSeamTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="vt-seam-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = self.tmp / "home"
        shutil.copytree(FIX / "home", self.home / ".codex")      # copied, so the fixture is never written
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        shim = bin_dir / "vt-adapter-codex"
        shim.write_text(textwrap.dedent(f"""\
            #!{sys.executable}
            import os, sys
            os.execv(sys.executable, [sys.executable, "-m", "vt_adapters.codex", *sys.argv[1:],
                                      "--since", "2026-10-01T00:00:00Z"])
            """), encoding="utf-8")
        shim.chmod(0o755)
        # A clean environment: no real Codex home, spool or host leaks in from the machine running the tests.
        self.env = {"HOME": str(self.home), "VT_HOME": str(self.home / ".vibetracks"), "USERPROFILE": str(self.home),
                    "PATH": os.pathsep.join([str(bin_dir), "/usr/bin", "/bin"]), "PYTHONPATH": str(REPO),
                    "PYTHONDONTWRITEBYTECODE": "1", "TZ": "UTC", "LANG": "C.UTF-8"}
        self.vt("init", "--person", "owner@example.com", "--no-scan")
        self.host = json.loads((self.home / ".folder-sync" / "host.json").read_text(encoding="utf-8"))["id"]
        self.golden = [json.loads(x) for x in (FIX / "expected-events.jsonl").read_text(encoding="utf-8").splitlines()]

    def vt(self, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
        done = subprocess.run([sys.executable, "-m", "vibetracks", *args], capture_output=True, text=True,
                              cwd=str(self.tmp), env=env or self.env, timeout=120)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done

    def ingested(self) -> list[dict]:
        days = sorted((self.home / "vt" / "home" / "events" / self.host).glob("20*.jsonl"))
        return [json.loads(x) for day in days for x in day.read_text(encoding="utf-8").splitlines()]

    def run_ingest(self, env: dict) -> dict:
        return json.loads(self.vt("ingest", "--once", "--flush", "--json", env=env).stdout)

    def test_every_adapter_line_lands_under_this_host(self) -> None:
        report = self.run_ingest(self.env)
        self.assertEqual(report["adapter_events"], len(self.golden), report)
        lines = self.ingested()
        self.assertEqual(len(lines), len(self.golden))
        self.assertEqual({line["host"] for line in lines}, {self.host})
        self.assertEqual(sorted((e["sid"], e["type"], e["ts"]) for e in lines),
                         sorted((e["sid"], e["type"], e["ts"]) for e in self.golden))
        checked = self.vt("check", "--strict", str(self.home / "vt" / "home"))
        self.assertIn(" 0 errors", checked.stdout)

    def test_a_stray_vt_host_never_loses_the_lines(self) -> None:
        """Ingest passes its own host as VT_HOST (the name the adapters read), so a different VT_HOST left in its
        environment can't make the adapter name another host and have every line dropped behind its cursor."""

        report = self.run_ingest(dict(self.env, VT_HOST=OTHER_HOST))
        self.assertEqual(report["adapter_events"], len(self.golden), report)
        self.assertEqual({line["host"] for line in self.ingested()}, {self.host})


class DroppedLinesShowTest(unittest.TestCase):
    @unittest.skipIf(os.name == "nt", "the fake adapter is a POSIX script")
    def test_a_drop_is_named_beside_the_adapters_own_problem(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "vt-adapter-fake"
            exe.write_text(textwrap.dedent(f"""\
                #!{sys.executable}
                import json
                print(json.dumps({{"schema": "vt-event/1", "id": "0123456789abcdef", "host": {OTHER_HOST!r},
                                  "ts": "2026-10-09T15:00:00Z", "src": "fake/log", "sid": "fake:s1", "type": "beat",
                                  "t0": "2026-10-09T15:00:00Z", "t1": "2026-10-09T15:00:00Z", "n": 1}}))
                print(json.dumps({{"schema": "vt-adapter/1", "name": "fake", "ok": True,
                                  "problem": "1 compressed rollout(s) skipped", "sees_all": False, "open": [],
                                  "unsure": []}}))
                """), encoding="utf-8")
            exe.chmod(0o755)
            polled = ingest.poll_adapter("fake", exe, "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee")
        self.assertEqual((polled.events, polled.dropped), ([], 1))
        self.assertIn("1 line(s) were not vt-event/1 lines for this host; dropped", polled.status["problem"])
        self.assertIn("compressed rollout(s) skipped", polled.status["problem"])


if __name__ == "__main__":
    unittest.main()
