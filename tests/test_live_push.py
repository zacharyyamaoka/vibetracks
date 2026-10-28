"""Live push (PEP 0017): a file a producer writes reaches the open page as soon as it lands, not on a timer.

What must hold:
- a point appended to a producer folder wakes vt serve's tick, and an open ``GET /api/events`` stream says "state
  changed, version N" within ``PUSH_MS``, with the tick's own timer pushed out of reach (so only the watcher can do it);
- the tick's own writes (its ingest, its bundle) never wake it again: no pass after pass;
- whatever writes the served bundle, a ``--no-tick`` launch pushes it too;
- ``/api/events`` takes the rules act/* takes: a loopback Host, this launch's token, this server's Origin when one is
  sent; a stream that is refused or never opened changes nothing for the page's poll, which reads the new value;
- remembering each line's schema check (state.valid_line) changes no byte of the bundle.
"""

from __future__ import annotations

import http.client
import json
import os
import shutil
import tempfile
import threading
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from vibetracks.core import state
from vibetracks.views import live
from vibetracks.views import serve as serve_mod
from vibetracks.views.serve import TOKEN_HEADER

# WHY the module, not its classes: a TestCase imported by name is collected here again, with all its tests
from . import test_vt_serve as served_tests
from .test_vt_serve import FIXTURES, wait_for

#: From a producer's write to the stream's event: the watcher's look (1 s), the settle, a state pass on the fixtures
PUSH_MS = 4000
CONTEXT = json.loads((FIXTURES / "expected" / "context.json").read_text(encoding="utf-8"))


class Stream:
    """One ``GET /api/events`` reader on its own thread: the frames as (event, data, ms since open)."""

    def __init__(self, port: int, token: str | None, origin: str | None = None, host: str | None = None) -> None:
        self.conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        headers = {"Host": host or f"127.0.0.1:{port}", "Accept": "text/event-stream"}
        if token is not None:
            headers[TOKEN_HEADER] = token
        if origin is not None:
            headers["Origin"] = origin
        self.conn.request("GET", "/api/events", headers=headers)
        self.response = self.conn.getresponse()
        self.status = self.response.status
        self.headers = {k.lower(): v for k, v in self.response.getheaders()}
        self.frames: list[tuple[str, dict, float]] = []
        self.comments = 0
        self.opened = time.monotonic()
        if self.status == 200:
            threading.Thread(target=self._read, daemon=True).start()
        else:
            self.body = json.loads(self.response.read() or b"{}")

    def _read(self) -> None:
        name, data = "message", ""
        try:
            for raw in self.response:
                line = raw.decode("utf-8").rstrip("\r\n")
                if line.startswith(":"):
                    self.comments += 1
                elif line.startswith("event: "):
                    name = line[len("event: "):]
                elif line.startswith("data: "):
                    data += line[len("data: "):]
                elif line == "" and data:
                    self.frames.append((name, json.loads(data), time.monotonic()))
                    name, data = "message", ""
        except (OSError, ValueError):
            pass

    def states(self) -> list[dict]:
        return [data for name, data, _ in self.frames if name == "state"]

    def close(self) -> None:
        self.conn.close()


def point(value: float) -> str:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return json.dumps({"schema": "vt-kpi-point/1", "t": now, "status": "measured", "kpi": "sppm", "value": value,
                       "labels": {"model": "M9.live", "role": "champion", "lane": "models", "tier": "full"},
                       "source": {"code_sha": "live0017", "bench_version": "v2"}, "n": None}) + "\n"


class PushTest(unittest.TestCase):
    """The tick on a throwaway machine (test_vt_serve.TickTest's), its own timer at an hour: only the watcher can start
    a pass."""

    start = served_tests.TickTest.start
    get = served_tests.TickTest.get

    def setUp(self) -> None:
        served_tests.TickTest.setUp(self)
        slow = mock.patch.object(serve_mod, "TICK_INTERVAL_S", 3600.0)
        slow.start()
        self.addCleanup(slow.stop)
        self.series = self.machine.spaces["work"] / "producers" / "syn" / "kpi_series.jsonl"

    def ready(self):
        served = self.start()
        self.assertIsNotNone(served.watcher, "a ticking launch watches its inputs")
        self.assertTrue(wait_for(lambda: (self.machine.vt_home / "bundle" / "tracks" / "t-claim.json").is_file(), 60),
                        served.tick())
        # the first pass's own writes (its ingest, the bundle) have been looked at once, and woke nothing more
        self.assertTrue(wait_for(lambda: served.watcher.files > 0, 10))
        time.sleep(live.WATCH_S * 2.5)
        return served

    def sppm(self, served) -> list[float]:
        status, raw = self.get(served, "/tracks/t-claim.json")
        if status != 200:
            return []
        doc = json.loads(raw)
        return [row.get("latest", {}).get("value") for row in doc.get("kpis") or [] if row.get("id") == "sppm"]

    def test_a_producer_point_reaches_an_open_stream_as_soon_as_it_lands(self) -> None:
        served = self.ready()
        stream = Stream(served.port, served.token)
        self.addCleanup(stream.close)
        self.assertEqual(stream.status, 200)
        self.assertEqual(stream.headers["content-type"], "text/event-stream; charset=utf-8")
        self.assertTrue(wait_for(lambda: stream.frames, 5, 0.02))
        name, hello, _ = stream.frames[0]
        self.assertEqual(name, "hello")
        before = hello["version"]
        self.assertNotIn(4321.5, self.sppm(served))
        wrote = time.monotonic()
        with self.series.open("a", encoding="utf-8") as handle:
            handle.write(point(4321.5))
        self.assertTrue(wait_for(lambda: any("tracks/t-claim.json" in (s["changed"] or []) for s in stream.states()),
                                 PUSH_MS / 1000 + 2, 0.02), (stream.frames, served.live(), served.tick()))
        event = next(s for s in stream.states() if "tracks/t-claim.json" in (s["changed"] or []))
        at = next(t for name, data, t in stream.frames if data is event)
        took = (at - wrote) * 1000
        self.assertLess(took, PUSH_MS, f"the push took {took:.0f} ms")
        self.assertGreater(event["version"], before)
        # what the event announced is what the page then reads
        self.assertIn(4321.5, self.sppm(served))
        self.assertGreaterEqual(served.live()["watch"]["changes"], 1)

    def test_the_poll_reads_the_new_point_with_no_stream_open(self) -> None:
        served = self.ready()
        self.assertEqual(served.live()["clients"], 0)
        with self.series.open("a", encoding="utf-8") as handle:
            handle.write(point(8765.25))
        self.assertTrue(wait_for(lambda: 8765.25 in self.sppm(served), PUSH_MS / 1000 + 2, 0.05),
                        (served.live(), served.tick()))

    def test_the_ticks_own_writes_never_wake_it(self) -> None:
        served = self.ready()
        passes = []
        say = served.ticker._say

        def counted(text: str) -> None:
            passes.append(text)
            say(text)

        served.ticker._say = counted
        changes = served.watcher.changes
        time.sleep(live.WATCH_S * 5)
        self.assertEqual(served.watcher.changes, changes, served.live())
        self.assertEqual(passes, [], "no pass ran with nothing new")


class EventsAuthTest(served_tests.ServeCase):
    """``/api/events`` on the fixture bundle, no tick: the act/* rules, and a hello with the bundle's version."""

    def open(self, **kwargs) -> Stream:
        stream = Stream(self.server.port, **kwargs)
        self.addCleanup(stream.close)
        return stream

    def test_a_stream_needs_this_launchs_token(self) -> None:
        for token in (None, "", "not-the-token"):
            stream = self.open(token=token)
            self.assertEqual(stream.status, 403, token)
            self.assertIn("token", stream.body["error"])

    def test_a_stream_needs_this_servers_origin_when_one_is_sent(self) -> None:
        token = self.server.served.token
        stream = self.open(token=token, origin="http://evil.example")
        self.assertEqual(stream.status, 403)
        self.assertIn("origin", stream.body["error"])
        stream = self.open(token=token, origin=f"http://127.0.0.1:{self.server.port + 1}")
        self.assertEqual(stream.status, 403)
        self.assertEqual(self.open(token=token, origin=f"http://localhost:{self.server.port}").status, 200)
        self.assertEqual(self.open(token=token).status, 200)

    def test_a_stream_needs_a_loopback_host(self) -> None:
        stream = self.open(token=self.server.served.token, host=f"evil.example:{self.server.port}")
        self.assertEqual(stream.status, 403)
        self.assertIn("loopback", stream.body["error"])

    def test_a_bundle_written_by_someone_else_is_pushed_too(self) -> None:
        stream = self.open(token=self.server.served.token)
        self.assertTrue(wait_for(lambda: stream.frames, 5, 0.02))
        self.assertEqual(stream.frames[0][0], "hello")
        self.assertEqual(self.server.served.live()["clients"], 1)
        target = self.server.bundle / "tracks" / "t-claim.json"
        doc = json.loads(target.read_text(encoding="utf-8"))
        doc["title"] = "Claim fixture, rewritten by another vt state"
        wrote = time.monotonic()
        tmp = target.with_name(".t-claim.json.tmp")
        tmp.write_text(json.dumps(doc), encoding="utf-8")
        os.replace(tmp, target)
        self.assertTrue(wait_for(lambda: stream.states(), live.BUNDLE_S + 2, 0.02))
        event = stream.states()[0]
        self.assertEqual(event["changed"], ["tracks/t-claim.json"])
        self.assertLess((stream.frames[-1][2] - wrote) * 1000, (live.BUNDLE_S + 0.5) * 1000)
        self.assertEqual(json.loads(self.server.request("GET", "/health")[2])["live"]["version"], event["version"])

    def test_closing_the_server_ends_its_streams(self) -> None:
        stream = self.open(token=self.server.served.token)
        self.assertTrue(wait_for(lambda: stream.frames, 5, 0.02))
        self.server.close()
        self.assertTrue(wait_for(lambda: self.server.served.live()["clients"] == 0, 5, 0.05))


class WatcherTest(unittest.TestCase):
    """What the watcher looks at, and what it leaves alone."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_a_look_skips_dot_names_and_the_skipped_folders(self) -> None:
        for rel in ("producers/a/kpi_series.jsonl", "producers/a/.kpi_series.jsonl.tmp", "exports/x/state.json",
                    "events/me/2026-10-28.jsonl", "events/peer/2026-10-28.jsonl", ".folder-sync/state"):
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.root / rel).write_text("{}\n", encoding="utf-8")
        seen = live.look([live.Root(self.root, [self.root / "exports", self.root / "events" / "me"])])
        self.assertEqual(sorted(Path(p).relative_to(self.root).as_posix() for p in seen),
                         ["events/peer/2026-10-28.jsonl", "producers/a/kpi_series.jsonl"])

    def test_a_change_wakes_once_after_the_writer_is_done(self) -> None:
        series = self.root / "kpi_series.jsonl"
        series.write_text("", encoding="utf-8")
        wake = threading.Event()
        watcher = live.Watcher(wake, roots=lambda: [live.Root(self.root)], interval=0.05, settle=0.05).start()
        self.addCleanup(watcher.close)
        time.sleep(0.2)
        self.assertFalse(wake.is_set())
        for n in range(3):
            with series.open("a", encoding="utf-8") as handle:
                handle.write(f'{{"n": {n}}}\n')
            time.sleep(0.01)
        self.assertTrue(wake.wait(2))
        time.sleep(0.3)
        self.assertEqual(watcher.changes, 1, "three quick writes are one change")
        self.assertEqual(watcher.last_path, str(series))


class MemoTest(unittest.TestCase):
    """state.valid_line remembers a line's schema check; the bundle it gives is byte for byte the uncached one."""

    def test_a_warm_memo_writes_the_same_bundle(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        shutil.copytree(FIXTURES / "spaces", root / "spaces")
        ctx = state.Context(now=datetime.fromisoformat(CONTEXT["now"].replace("Z", "+00:00")), host=CONTEXT["host"],
                            host_name=CONTEXT["host_name"], person=CONTEXT["person"], vt=CONTEXT["vt"],
                            home=CONTEXT["home_space"], hosts=CONTEXT["hosts"],
                            spaces=[state.Space(name, root / value["path"], value["writer"])
                                    for name, value in sorted(CONTEXT["spaces"].items())])
        with mock.patch.object(state, "_VALID", {}):
            cold = state.bundle_files(state.compute(ctx))
            remembered = len(state._VALID)
            self.assertGreater(remembered, 0)
            warm = state.bundle_files(state.compute(ctx))
            self.assertEqual(len(state._VALID), remembered, "the second pass checked no line again")
        cold.pop("bundle.json")
        warm.pop("bundle.json")
        self.assertEqual(cold, warm)
        expected = FIXTURES / "expected" / "bundle"
        self.assertEqual(warm["state.json"], (expected / "state.json").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
