"""filecache (2026-11-13): a file vt state reads is parsed once per change, and a pass from what it keeps is the pass a
cold read makes.

- The memo: kept while the file's stat holds; a change (a new size, a rewrite that restores the old modification time, a
  replace) is parsed again; a file changed within ``RACY_NS`` is parsed every time and never kept; a parse that fails is
  never kept.
- The golden spaces computed cold, then from the cache (``RACY_NS`` 0, so every fixture file is kept): the same bundle,
  the golden ``state.json``, and every kept value exactly as it was before the second pass (no reader changes what it is
  handed).
- The event log's replay (``Reader.lines``): a later ``now`` that turns beats old, and an earlier one, give what a cold
  read gives.
- What the caches sit under: a Note is its caller's own to change; ``SpecVerdicts.hits`` is the scan it replaced;
  ``rules.parse_ts`` answers and fails as before.
"""

from __future__ import annotations

import io
import json
import os
import pickle
import shutil
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock

from vibetracks.core import feedback_notes, filecache, records, rules, state

from .test_vt_serve import FIXTURES

CONTEXT = json.loads((FIXTURES / "expected" / "context.json").read_text(encoding="utf-8"))
PARSED: list[bytes] = []


def counted(data: bytes) -> str:
    PARSED.append(data)
    return data.decode("utf-8")


def refused(data: bytes) -> str:
    PARSED.append(data)
    raise ValueError("not this one")


class MemoTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "lines.jsonl"
        PARSED.clear()
        patcher = mock.patch.object(filecache, "_kept", {})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_kept_until_the_file_changes(self) -> None:
        with mock.patch.object(filecache, "RACY_NS", 0):
            self.path.write_text("a\n", encoding="utf-8")
            self.assertEqual(filecache.parsed(self.path, counted), "a\n")
            self.assertEqual(filecache.parsed(self.path, counted), "a\n")
            self.assertEqual(len(PARSED), 1, "an unchanged file is parsed once")

            self.path.write_text("bb\n", encoding="utf-8")
            self.assertEqual(filecache.parsed(self.path, counted), "bb\n")
            self.assertEqual(len(PARSED), 2, "a new size is a change")

            # the same size, the modification time put back: the change time still moved (not on Windows, where
            # st_ctime is the creation time and is left out of the stamp)
            before = os.stat(self.path)
            time.sleep(0.05)
            self.path.write_text("cc\n", encoding="utf-8")
            if os.name != "nt":
                os.utime(self.path, ns=(before.st_atime_ns, before.st_mtime_ns))
            self.assertEqual(filecache.parsed(self.path, counted), "cc\n")
            self.assertEqual(len(PARSED), 3, "a rewrite that restores the modification time is still a change")

            # a replace (temp file, then rename), same bytes: a new inode
            temp = self.path.with_name("lines.tmp")
            temp.write_text("cc\n", encoding="utf-8")
            os.replace(temp, self.path)
            self.assertEqual(filecache.parsed(self.path, counted), "cc\n")
            self.assertEqual(len(PARSED), 4, "a replaced file is read again")

    def test_a_file_changed_just_now_is_never_kept(self) -> None:
        self.path.write_text("a\n", encoding="utf-8")
        filecache.parsed(self.path, counted)
        filecache.parsed(self.path, counted)
        self.assertEqual(len(PARSED), 2, "racily clean: parsed every time")
        self.assertEqual(filecache._kept, {})
        # a same-size rewrite inside the window is therefore seen at once
        self.path.write_text("b\n", encoding="utf-8")
        self.assertEqual(filecache.parsed(self.path, counted), "b\n")

    def test_a_parse_that_fails_is_never_kept(self) -> None:
        with mock.patch.object(filecache, "RACY_NS", 0):
            self.path.write_text("a\n", encoding="utf-8")
            for _ in range(2):
                with self.assertRaises(ValueError):
                    filecache.parsed(self.path, refused)
            self.assertEqual(len(PARSED), 2)
            self.assertEqual(filecache._kept, {})

    def test_a_missing_file_raises_as_opening_it_does(self) -> None:
        with self.assertRaises(FileNotFoundError):
            filecache.parsed(self.path, counted)

    def test_the_parser_is_part_of_the_key(self) -> None:
        with mock.patch.object(filecache, "RACY_NS", 0):
            self.path.write_text("a\n", encoding="utf-8")
            filecache.parsed(self.path, counted)
            self.assertEqual(filecache.parsed(self.path, len), 2)


def _context(root: Path, now: datetime) -> state.Context:
    return state.Context(now=now, host=CONTEXT["host"], host_name=CONTEXT["host_name"], person=CONTEXT["person"],
                         vt=CONTEXT["vt"], home=CONTEXT["home_space"], hosts=CONTEXT["hosts"],
                         spaces=[state.Space(name, root / value["path"], value["writer"])
                                 for name, value in sorted(CONTEXT["spaces"].items())])


def _bundle(ctx: state.Context) -> dict[str, str]:
    files = state.bundle_files(state.compute(ctx))
    files.pop("bundle.json")          # it carries the compute time
    return files


class GoldenFromTheCacheTest(unittest.TestCase):
    """A pass from the cache is the cold pass, on the golden spaces."""

    NOW = datetime.fromisoformat(CONTEXT["now"].replace("Z", "+00:00"))

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        shutil.copytree(FIXTURES / "spaces", self.root / "spaces")
        for patcher in (mock.patch.object(filecache, "_kept", {}), mock.patch.object(filecache, "RACY_NS", 0)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_a_warm_pass_opens_no_file_that_did_not_change(self) -> None:
        """The bug: each pass opened and parsed every file again (on the real machine ~150 MB, every ~30 s)."""

        ctx = _context(self.root, self.NOW)
        _bundle(ctx)
        opened: list[str] = []
        real = io.open

        def spy(file: Any, *args: Any, **kwargs: Any) -> Any:
            if isinstance(file, (str, os.PathLike)):
                opened.append(os.fspath(file))
            return real(file, *args, **kwargs)

        with mock.patch("builtins.open", spy), mock.patch("io.open", spy):
            _bundle(ctx)
        # the logs, the series and the run items (the bulk); a live file is rewritten every 10 s and read as it comes
        self.assertEqual([path for path in opened if path.endswith(".jsonl")], [])

    def test_the_cache_gives_the_golden_bundle_and_keeps_what_it_holds(self) -> None:
        ctx = _context(self.root, self.NOW)
        cold = _bundle(ctx)
        kept = {key: pickle.dumps(value[1]) for key, value in filecache._kept.items()}
        self.assertTrue(any("events" in key[0] for key in kept), "the event log went through the cache")
        warm = _bundle(ctx)
        self.assertEqual(warm, cold)
        self.assertEqual(warm["state.json"], (FIXTURES / "expected" / "bundle" / "state.json").read_text(encoding="utf-8"))
        changed = [key for key, value in filecache._kept.items() if key in kept and pickle.dumps(value[1]) != kept[key]]
        self.assertEqual(changed, [], "a pass changed a value the cache keeps")

    def test_a_later_now_and_an_earlier_now_replay_as_a_cold_read(self) -> None:
        _bundle(_context(self.root, self.NOW))                  # every file kept, read at NOW
        for shift in (timedelta(days=9), timedelta(days=-3)):  # beats turn old; then a pass with an earlier now
            ctx = _context(self.root, self.NOW + shift)
            warm = _bundle(ctx)
            with mock.patch.object(filecache, "_kept", {}):
                cold = _bundle(ctx)
            self.assertEqual(warm, cold, f"now shifted by {shift}")


HOST = CONTEXT["host"]
PEER = "0f1e2d3c-4b5a-4968-8776-5a4b3c2d1e0f"


def _event(ident: str, ts: str, kind: str = "beat", host: str = HOST) -> str:
    line = {"schema": "vt-event/1", "id": ident, "ts": ts, "host": host, "src": "claude-code/log",
            "sid": "claude-code:11111111-0000-4000-8000-000000000007", "type": kind}
    if kind == "beat":
        line.update({"t0": ts, "t1": ts, "n": 1})
    else:
        line.update({"turn": "p-1", "by": "human"})
    return json.dumps(line) + "\n"


class ReplayTest(unittest.TestCase):
    """Reader.lines from the cache is a cold read, whatever ``now`` the pass has: every count, time and line."""

    NOW = datetime.fromisoformat("2026-10-20T12:00:00+00:00")

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name) / HOST
        self.folder.mkdir()
        # the window is 8 days back from now: at NOW the 10-10 beats are old, the 10-15 ones not; at NOW + 4 days those
        # are old too; at NOW - 3 days the 10-10 ones are not old any more
        (self.folder / "2026-10-10.jsonl").write_text(
            _event("0000000000a1a1a1", "2026-10-10T10:00:00Z") + _event("0000000000a2a2a2", "2026-10-10T10:01:00Z", host=PEER)
            + _event("0000000000a3a3a3", "2026-10-10T10:02:00Z", kind="turn.start") + "not json\n"
            + json.dumps({"schema": "vt-event/1", "id": "0000000000n1n1n1", "ts": "2026-10-10T10:03:00Z", "host": HOST, "type": "from.the.future"}) + "\n"
            + json.dumps({"schema": "vt-event/9", "id": "v9"}) + "\n" + json.dumps(["a", "list"]) + "\n", encoding="utf-8")
        (self.folder / "2026-10-15.jsonl").write_text(
            _event("0000000000b1b1b1", "2026-10-15T10:00:00Z") + _event("0000000000a3a3a3", "2026-10-15T10:01:00Z", kind="turn.start")
            + _event("0000000000b2b2b2", "2026-10-15T10:02:00Z", kind="turn.start", host=PEER)
            + json.dumps({"schema": "vt-event/1", "id": "0000000000x1x1x1", "ts": "2026-10-15T10:03:00Z", "host": HOST, "type": "beat"}) + "\n"
            + _event("0000000000b3b3b3", "2026-10-15T10:04:00Z")[:-1], encoding="utf-8")        # torn: no newline yet
        for patcher in (mock.patch.object(filecache, "_kept", {}), mock.patch.object(filecache, "RACY_NS", 0)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def _read(self, now: datetime) -> tuple:
        reader = state.Reader(state.Context(now=now, host=HOST, host_name="ws", person="p", vt="0", home="home",
                                            hosts={}, spaces=[]))
        lines = reader.day_files(self.folder, "vt-event/1", "vt-event-1", "home", HOST)
        row = reader.inputs[("home", HOST)]
        return [line["id"] for line in lines], row.times, row.kinds, row.bad, row.newer, row.torn, row.problems

    def test_every_now_replays_as_a_cold_read(self) -> None:
        self._read(self.NOW)                                     # kept, read at NOW
        for now in (self.NOW, self.NOW + timedelta(days=4), self.NOW - timedelta(days=3), self.NOW + timedelta(days=30)):
            warm = self._read(now)
            with mock.patch.object(filecache, "_kept", {}):
                cold = self._read(now)
            self.assertEqual(warm, cold, now)
        ids, _times, _kinds, bad, newer, torn, problems = self._read(self.NOW)
        self.assertEqual(ids, ["0000000000a3a3a3", "0000000000b1b1b1"], "the old beat, the duplicate id and the other host's lines do not count")
        self.assertEqual((bad, newer, torn), (3, 1, 1))
        self.assertEqual(len(problems), 2)


class ReadersTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for patcher in (mock.patch.object(filecache, "_kept", {}), mock.patch.object(filecache, "RACY_NS", 0)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_a_note_is_its_callers_own(self) -> None:
        path = self.root / "Hello.md"
        path.write_text("---\nid: fb-0123abcd\ntags:\n  - one\n---\n# Observed\nit broke\n", encoding="utf-8")
        first = feedback_notes.read_note(path)
        first.data["tags"].append("two")
        first.data["id"] = "changed"
        first.sections["Observed"] = "changed"
        second = feedback_notes.read_note(path)
        self.assertEqual(second.data, {"id": "fb-0123abcd", "tags": ["one"]})
        self.assertEqual(second.sections, {"Observed": "it broke"})
        self.assertEqual(second.id, "fb-0123abcd")

    def test_hits_is_the_scan_it_replaced(self) -> None:
        items = self.root / "items.jsonl"
        rows = [{"item_id": "suite:test_a", "title": "first", "success": True},
                {"item_id": "test_a", "title": "test_b", "success": False},
                {"item_id": "other:test_c", "title": ["not", "a", "name"], "success": True},
                {"item_id": "", "title": None, "success": None},
                {"item_id": "suite:test_a", "title": "first", "ran": False},
                {"title": "test_c", "success": True}]
        items.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        runs = [{"t": f"2026-11-1{day}T00:00:00Z", "facets": {"dirty": False, "suite": suite}, "items": {"path": "items.jsonl"}}
                for day, suite in ((1, "s1"), (2, "s2"), (3, "s1"))]
        verdicts = records.SpecVerdicts([{"path": str(self.root), "runs": runs}])
        for test in ("test_a", "suite:test_a", "test_b", "test_c", "first", "missing", ""):
            for at in (None, rules.parse_ts("2026-11-12T12:00:00Z")):
                scanned = [(run, row) for run, rows_ in verdicts.latest(at) for row in rows_ if verdicts._is(row, test)]
                self.assertEqual(verdicts.hits(test, at), scanned, (test, at))

    def test_parse_ts_answers_and_fails_as_before(self) -> None:
        for value in ("2026-11-13T13:55:00Z", "2026-11-13T06:55:00.5-07:00"):
            for _ in range(2):
                self.assertEqual(rules.parse_ts(value), datetime.fromisoformat(value.replace("Z", "+00:00")))
                self.assertEqual(state.parse(value), rules.parse_ts(value).astimezone(state.UTC))
        for value, error in (("2026-11-13T13:55:00", ValueError), ("soon", ValueError), (None, AttributeError),
                             (5, AttributeError)):
            for _ in range(2):
                with self.assertRaises(error):
                    rules.parse_ts(value)


if __name__ == "__main__":
    unittest.main()
