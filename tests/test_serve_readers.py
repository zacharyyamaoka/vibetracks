"""Who reads the owner bundle, as vt serve sees it (2026-11-13; the tick's side is tests/test_tick_readers.py).

- A reader is a page: an open ``GET /api/events`` stream, or a bundle file (bundle.json, state.json, tracks/<id>.json)
  read over HTTP in the last ``serve.READ_KEEPS_S``. ``/health`` is a liveness check, not a reader.
- With no reader, a producer's point waits for the floor; the page that opens gets it in the pass its arrival wakes, and
  that bundle is byte for byte what a cold ``vt state`` computes from the same files at the same time.
- With no reader, a person's edit (a note) is still computed in the pass the watcher wakes.
- The watcher tells a producer's file (and the spool, which ingest reads and judges itself) from a person's: a note,
  config.toml, a feedback note, a peer's records.
- A page on a launch that does not tick (a lane's ``--no-tick`` over the owner bundle) is a reader for the one that does.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from vibetracks.core import service
from vibetracks.views import live
from vibetracks.views import serve as serve_mod

# WHY the modules, not their classes: a TestCase imported by name is collected here again, with all its tests
from . import test_live_push as push_tests
from . import test_vt_serve as served_tests
from .test_vt_serve import wait_for

REPO = Path(__file__).resolve().parents[1]
PUSH_MS = push_tests.PUSH_MS


class ServeReaderTest(unittest.TestCase):
    """The tick on a throwaway machine (test_vt_serve.TickTest's), its own timer at an hour: only the watcher and a
    reader's arrival start a pass."""

    start = served_tests.TickTest.start
    get = served_tests.TickTest.get

    def setUp(self) -> None:
        served_tests.TickTest.setUp(self)
        for target, name, value in ((serve_mod, "TICK_INTERVAL_S", 3600.0), (live, "HEARTBEAT_S", 0.5),
                                    (serve_mod, "READ_KEEPS_S", 1.5),
                                    # whole seconds: bundle.json's generated_at is then the pass's own now
                                    (service, "_now", lambda: datetime.now(timezone.utc).replace(microsecond=0))):
            patch = mock.patch.object(target, name, value, create=True)
            patch.start()
            self.addCleanup(patch.stop)
        self.bundle = self.machine.vt_home / "bundle"
        self.series = self.machine.spaces["work"] / "producers" / "syn" / "kpi_series.jsonl"

    def ready(self):
        served = self.start()
        self.assertTrue(wait_for(lambda: (self.bundle / "tracks" / "t-claim.json").is_file(), 60), served.tick())
        self.assertTrue(wait_for(lambda: served.watcher.files > 0, 10))
        # the first pass's own writes have been looked at, and woke nothing
        time.sleep(live.WATCH_S * 2.5)
        return served

    def track_file(self) -> dict:
        """t-claim's file read from disk: an HTTP GET would be a reader."""

        try:
            return json.loads((self.bundle / "tracks" / "t-claim.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def sppm(self) -> list[float]:
        return [row.get("latest", {}).get("value") for row in self.track_file().get("kpis") or [] if row.get("id") == "sppm"]

    def reader(self, served) -> bool:
        probe = getattr(served, "reader", None)
        self.assertIsNotNone(probe, "vt serve says whether a page reads its bundle (Served.reader)")
        return probe()

    def test_with_no_reader_a_point_waits_and_the_page_that_opens_gets_it_at_once(self) -> None:
        served = self.ready()
        self.assertFalse(self.reader(served), "nothing has read the bundle")
        with self.series.open("a", encoding="utf-8") as handle:
            handle.write(push_tests.point(4321.5))
        # the watcher wakes the tick: its pass ingests, and leaves state for a reader or the floor
        self.assertTrue(wait_for(lambda: "deferred" in served.tick()["last"], 8, 0.05), served.tick())
        time.sleep(0.5)
        self.assertNotIn(4321.5, self.sppm(), "computed for nobody")
        opened = time.monotonic()
        status, _raw = self.get(served, "/bundle.json")        # the page's first read
        self.assertEqual(status, 200)
        self.assertTrue(self.reader(served))
        self.assertTrue(wait_for(lambda: 4321.5 in self.sppm(), PUSH_MS / 1000 + 2, 0.05), served.tick())
        took = time.monotonic() - opened
        self.assertLess(took * 1000, PUSH_MS, f"the arriving page waited {took:.1f} s")
        # what the page then reads is what a cold `vt state` computes from the same files, as of the same time
        time.sleep(live.WATCH_S * 1.5)
        generated = json.loads((self.bundle / "bundle.json").read_text(encoding="utf-8"))["generated_at"]
        cold = self.machine.root / "cold-bundle"
        done = subprocess.run([sys.executable, "-B", "-m", "vibetracks", "state", "--now", generated, "--out", str(cold)],
                              cwd=REPO, env=dict(os.environ), capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        names = sorted(p.relative_to(cold).as_posix() for p in cold.rglob("*.json"))
        self.assertEqual(names, sorted(p.relative_to(self.bundle).as_posix() for p in self.bundle.rglob("*.json")))
        for name in names:
            self.assertEqual((self.bundle / name).read_bytes(), (cold / name).read_bytes(), name)

    def test_with_no_reader_a_persons_edit_is_computed_at_once(self) -> None:
        served = self.ready()
        note = self.machine.spaces["work"] / "tracks" / "t-claim.md"
        text = note.read_text(encoding="utf-8")
        self.assertIn("vibe-title: Claim fixture\n", text)
        note.write_text(text.replace("vibe-title: Claim fixture\n", "vibe-title: Claim fixture, edited by hand\n"),
                        encoding="utf-8")
        self.assertTrue(wait_for(lambda: (self.track_file().get("summary") or {}).get("title")
                                 == "Claim fixture, edited by hand", PUSH_MS / 1000 + 2, 0.05), served.tick())
        self.assertFalse(self.reader(served), "nothing read the bundle over HTTP")

    def test_an_open_stream_is_a_reader_and_a_health_check_is_not(self) -> None:
        served = self.ready()
        self.assertFalse(self.reader(served))
        self.assertEqual(self.get(served, "/health")[0], 200)
        self.assertFalse(self.reader(served), "a liveness check reads no bundle")
        # a raw socket, so closing it closes the connection (http.client hands a Connection: close socket to its
        # response, which a reading thread keeps open)
        page = socket.create_connection(("127.0.0.1", served.port), timeout=10)
        self.addCleanup(page.close)
        page.sendall((f"GET /api/events HTTP/1.1\r\nHost: 127.0.0.1:{served.port}\r\n{serve_mod.TOKEN_HEADER}: "
                      f"{served.token}\r\nAccept: text/event-stream\r\n\r\n").encode())
        self.assertIn(b"200", page.recv(4096).split(b"\r\n", 1)[0])
        self.assertTrue(wait_for(lambda: served.live()["clients"] == 1, 5, 0.02), served.live())
        self.assertTrue(self.reader(served), "an open stream is a page")
        health = json.loads(self.get(served, "/health")[1])
        self.assertIs(health["live"].get("reader"), True, health)
        page.shutdown(socket.SHUT_RDWR)
        page.close()
        # the server hears the page go at its next heartbeat; then the last read ages out
        self.assertTrue(wait_for(lambda: not self.reader(served), 6, 0.1), served.live())
        self.assertEqual(served.live()["clients"], 0)

    def test_a_bundle_read_keeps_the_reader_for_a_while(self) -> None:
        served = self.ready()
        self.assertEqual(self.get(served, "/tracks/t-claim.json")[0], 200)
        self.assertTrue(self.reader(served))
        self.assertTrue(wait_for(lambda: not self.reader(served), serve_mod.READ_KEEPS_S + 3, 0.1))

    def test_a_page_on_a_launch_that_does_not_tick_is_a_reader_for_the_one_that_does(self) -> None:
        # a lane (`sps dev`: --no-tick) shows the owner bundle Stable or Preview computes (PEP 0017 §2.4): its page is
        # theirs to compute for, though it reads through another process
        ticking = self.ready()
        lane = self.start(tick=False)
        self.assertIsNone(lane.ticker)
        self.assertFalse(self.reader(ticking))
        self.assertEqual(self.get(lane, "/bundle.json")[0], 200)
        self.assertTrue(self.reader(ticking), "the lane's page reads the bundle the ticking launch keeps")
        self.assertTrue(wait_for(lambda: not self.reader(ticking), serve_mod.READ_KEEPS_S + 3, 0.1))


class WatcherKindTest(unittest.TestCase):
    """Which changes are a person's (computed at once with no page open) and which are a producer's data (the floor)."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.space = self.root / "space"
        self.local = self.root / "local-producer"
        self.spool = self.root / "spool"
        peer = "0b5d3c1e-2f4a-4b6c-8d9e-0f1a2b3c4d5e"
        self.files = {
            "note": self.space / "tracks" / "t.md",
            "space": self.space / "space.yaml",
            "view": self.space / "views" / "feedback.base",
            "peer-records": self.space / "hosts" / peer / "records" / peer / "2026-11-13.jsonl",
            "peer-note": self.space / "hosts" / peer / "tracks" / "t.md",
            "producer": self.space / "producers" / "p" / "kpi_series.jsonl",
            "peer-producer": self.space / "hosts" / peer / "producers" / "p" / "kpi_series.jsonl",
            "peer-events": self.space / "hosts" / peer / "events" / peer / "2026-11-13.jsonl",
            "local": self.local / "kpi_series.jsonl",
            "spool": self.spool / "abc.json",
        }
        for path in self.files.values():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("{}\n", encoding="utf-8")

    def roots(self) -> list:
        try:
            return [live.Root(self.space, kind="space"), live.Root(self.local, kind="data"),
                    live.Root(self.spool, kind="data")]
        except TypeError as error:
            self.fail(f"a watched root says what kind of files it holds (live.Root kind=): {error}")

    def change(self, name: str) -> tuple[bool, bool]:
        wake, person = threading.Event(), threading.Event()
        try:
            watcher = live.Watcher(wake, roots=self.roots, interval=0.05, settle=0.02, settle_max=0.2, person=person)
        except TypeError as error:
            self.fail(f"the watcher says when a change is a person's (live.Watcher person=): {error}")
        watcher.start()
        self.addCleanup(watcher.close)
        time.sleep(0.25)
        with self.files[name].open("a", encoding="utf-8") as handle:
            handle.write('{"n": 1}\n')
        woke = wake.wait(3)
        time.sleep(0.1)
        return woke, person.is_set()

    def test_a_persons_files_wake_the_tick_as_a_persons(self) -> None:
        for name in ("note", "space", "view", "peer-records", "peer-note"):
            with self.subTest(name):
                self.assertEqual(self.change(name), (True, True), name)

    def test_a_producers_files_and_the_spool_wake_it_as_data(self) -> None:
        for name in ("producer", "peer-producer", "peer-events", "local", "spool"):
            with self.subTest(name):
                self.assertEqual(self.change(name), (True, False), name)


if __name__ == "__main__":
    unittest.main()
