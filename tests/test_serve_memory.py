"""What vt serve keeps resident between passes (2026-11-25): the file cache holds what its readers read, once.

The bug, measured on a copy of the real machine (main 8ba03b2, one state pass): the file cache held 1.25 GB, RSS 1.55 GB
(peak 2.64 GB); Preview's vt serve sat at 1.96 GB. The bulk:

- **A spec run's items, every row in full, once per run** (558 MB): ClaudeParty's unit suite writes ~2,800 rows a run,
  120 counted runs so far (1.4 MB each on disk), and the issue guards read every run since an issue was reported. A
  verdict reads four fields of a row, and run after run the rows are the same. Grows ~5.5 MB with each run.
- **The event log's lines with every value its own string** (458 MB): the host, the schema, the source and the session
  id are the same in most lines, and ``json.loads`` makes each anew. A beat read inside the window stayed a full line
  after it turned old, so a long-running vt serve kept more than the window.
- **The producers' series** (228 MB), the same way.

Checks: what a run's items hold (the fields a verdict reads, one row per distinct row, bounded in the number of runs);
that kept lines share their repeated values; that a beat that turned old is kept as its time only. The readers' answers
are the golden bundle's (tests/test_filecache.py) and the scan's (``test_hits_is_the_scan_it_replaced``).
"""

from __future__ import annotations

import gc
import json
import tempfile
import tracemalloc
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from vibetracks.core import filecache, records, rules, state

HOST = "7c0d68b8-8d9a-42d5-8833-ce6cd8361b18"
TESTS = 400


def _row(n: int, success: bool, duration: float) -> dict:
    """An item row as a spec run writes it (vt-spec-check/1): what a verdict reads, and all the rest."""

    return {"schema": "vt-spec-check/1", "item_id": f"unit:test/unit/part{n % 17}.test.js::case number {n} does its thing",
            "title": f"case number {n} does its thing", "suite": "unit", "file": f"test/unit/part{n % 17}.test.js",
            "line": 10 + n, "features": [f"F-{n % 9}"] if n % 3 == 0 else [], "purposes": {}, "bugs": {},
            "linked": False, "with_purpose": False, "status": "pass" if success else "fail", "success": success,
            "ran": True, "failed": not success, "skipped": False, "duration_s": duration,
            "message": None if success else f"expected {n} got {n + 1}", "failure_mode": None if success else "assert",
            "facets": {"suite": "unit"}, "attachments": [], "links": [], "media": []}


def _held(make) -> int:
    """Bytes ``make()`` leaves allocated (what it keeps), by tracemalloc."""

    gc.collect()
    tracemalloc.start()
    try:
        kept = make()
        gc.collect()
        size = tracemalloc.get_traced_memory()[0]
    finally:
        tracemalloc.stop()
    del kept
    return size


class SpecRunItemsTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "items").mkdir()
        for patcher in (mock.patch.object(filecache, "_kept", {}), mock.patch.object(filecache, "RACY_NS", 0),
                        mock.patch.object(filecache, "_values", {}, create=True), mock.patch.dict(vars(records), {"_ROWS": {}})):
            patcher.start()
            self.addCleanup(patcher.stop)

    @staticmethod
    def _cold() -> None:
        """Nothing kept and nothing shared yet: a measurement counts every row it holds."""

        filecache._kept.clear()
        filecache._values.clear()
        getattr(records, "_ROWS", {}).clear()

    def _runs(self, count: int) -> list[dict]:
        runs = []
        for k in range(count):
            name = f"items/unit-{k:03d}.jsonl"
            # each run times every test anew; test 5 fails in every other run
            rows = [_row(n, not (n == 5 and k % 2), round(0.001 * (n + k), 4)) for n in range(TESTS)]
            (self.root / name).write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
            runs.append({"t": (datetime(2026, 11, 1) + timedelta(hours=k)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                         "facets": {"dirty": False, "suite": "unit", "channel": "release"}, "items": {"path": name}})
        return runs

    def _verdicts(self, runs: list[dict]) -> records.SpecVerdicts:
        verdicts = records.SpecVerdicts([{"path": str(self.root), "runs": runs}])
        # the guards' timeline: each counted run's time, a test asked at each (state.Pass.proof)
        for when, _run, _path in verdicts.runs:
            for test in ("case number 5 does its thing", "unit:test/unit/part3.test.js::case number 3 does its thing"):
                verdicts.hits(test, when)
        return verdicts

    def test_runs_of_the_same_tests_are_held_once(self) -> None:
        """40 runs of the same 400 tests hold little more than one: each kept row is one per distinct row, and holds
        what a verdict reads. Main: 40 runs held 40 times one (every row in full, once per run)."""

        one, forty = self._runs(1), self._runs(40)
        self._cold()
        held_one = _held(lambda: (self._verdicts(one), dict(filecache._kept)))
        self._cold()
        held_forty = _held(lambda: (self._verdicts(forty), dict(filecache._kept)))
        self.assertLess(held_forty, 4 * held_one, f"40 runs hold {held_forty} bytes, one run {held_one}")

        rows = [row for (name, _parse), (_seal, (kept, _matched)) in filecache._kept.items() for row in kept]
        self.assertEqual(len(rows), 40 * TESTS)
        self.assertLessEqual({key for row in rows for key in row}, {"item_id", "title", "success", "features"},
                             "a kept row holds what a verdict reads")
        self.assertEqual(len({id(row) for row in rows}), TESTS + 1, "one row per distinct row: test 5 passes and fails")

    def test_every_answer_is_the_one_full_rows_give(self) -> None:
        """Verdicts, and the hits' title, features and success the guards read, against the reader that kept every row
        in full (main's ``_item_rows``)."""

        def full_rows(raw: bytes) -> tuple[list[dict], dict]:
            rows = [json.loads(body) for body in raw.decode("utf-8").split("\n")[:-1] if body.strip()]
            return [row for row in rows if isinstance(row, dict) and row.get("ran") is not False], {}

        runs = self._runs(6)
        asked = [("test", "case number 5 does its thing"), ("test", "unit:test/unit/part2.test.js::case number 2 does its thing"),
                 ("test", "case number 2 does its thing"), ("feature", "F-3"), ("feature", "F-missing"), ("test", "missing")]
        times = [None, *(rules.parse_ts(run["t"]) for run in runs)]

        def answers() -> list:
            verdicts = records.SpecVerdicts([{"path": str(self.root), "runs": runs}])
            out = []
            for kind, target in asked:
                for at in times:
                    out.append(verdicts.verdict(kind, target, at))
                    if kind == "test":
                        out.append([(run["t"], {key: row.get(key) for key in ("title", "features", "success")})
                                    for run, row in verdicts.hits(target, at)])
            return out

        with mock.patch.object(filecache, "_kept", {}), mock.patch.object(records, "_item_rows", full_rows):
            expected = answers()
        self.assertEqual(answers(), expected)
        self.assertEqual(answers(), expected, "from the cache")

    def test_rows_that_differ_in_what_a_verdict_reads_stay_apart(self) -> None:
        lines = [{"item_id": "a", "title": "t", "success": True, "duration_s": 1},
                 {"item_id": "a", "title": "t", "success": True, "duration_s": 2, "message": "x"},
                 {"item_id": "a", "title": "t", "success": 1},
                 {"item_id": "a", "title": "t", "success": None},
                 {"item_id": "a", "title": "t"},
                 {"item_id": "a", "title": ["not", "a", "name"], "success": True},
                 {"item_id": "a", "title": "t", "success": True, "features": ["F-1"]},
                 {"item_id": "a", "title": "t", "success": True, "ran": False}]
        rows, matched = records._item_rows("".join(json.dumps(line) + "\n" for line in lines).encode("utf-8"))
        self.assertEqual(matched, {})
        self.assertEqual(rows, [{"item_id": "a", "title": "t", "success": True}, {"item_id": "a", "title": "t", "success": True},
                                {"item_id": "a", "title": "t", "success": 1}, {"item_id": "a", "title": "t", "success": None},
                                {"item_id": "a", "title": "t"}, {"item_id": "a", "title": ["not", "a", "name"], "success": True},
                                {"item_id": "a", "title": "t", "success": True, "features": ["F-1"]}])
        self.assertIs(rows[0], rows[1])
        self.assertIs(type(rows[2]["success"]), int, "1 is not true: a verdict asks `is True`")


def _beat(n: int, ts: str, sid: int) -> dict:
    return {"schema": "vt-event/1", "id": f"{n:016x}", "ts": ts, "host": HOST, "src": "claude-code/log",
            "sid": f"claude-code:f2db474e-9191-487a-879d-4f5ddc97{sid:04d}/a24a8c991b42c0087", "type": "beat",
            "t0": ts, "t1": ts, "n": 1 + n % 7}


class KeptLinesTest(unittest.TestCase):
    NOW = datetime.fromisoformat("2026-11-20T12:00:00+00:00")

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name) / HOST
        self.folder.mkdir()
        start = datetime.fromisoformat("2026-11-20T00:00:00+00:00")
        lines = [_beat(n, (start + timedelta(seconds=15 * n)).strftime("%Y-%m-%dT%H:%M:%SZ"), n % 4) for n in range(2000)]
        (self.folder / "2026-11-20.jsonl").write_text("".join(json.dumps(line, separators=(",", ":")) + "\n" for line in lines),
                                                       encoding="utf-8")
        for patcher in (mock.patch.object(filecache, "_kept", {}), mock.patch.object(filecache, "RACY_NS", 0)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def _read(self, now: datetime, times: bool = False):
        reader = state.Reader(state.Context(now=now, host=HOST, host_name="ws", person="p", vt="0", home="home",
                                            hosts={}, spaces=[]))
        lines = reader.day_files(self.folder, "vt-event/1", "vt-event-1", "home", HOST)
        if times:
            row = reader.inputs[("home", HOST)]
            return lines, row.times, row.kinds
        return lines

    def _steps(self) -> list[tuple]:
        (held,) = [value for (_name, _tag), (_seal, value) in filecache._kept.items()]
        return held[2]

    def test_kept_lines_share_their_repeated_values(self) -> None:
        """Main: each of the 2,000 lines held its own host, schema, source and session id."""

        lines = self._read(self.NOW)
        self.assertEqual(len(lines), 2000)
        kept = [step[1] for step in self._steps()]
        for key, distinct in (("host", 1), ("schema", 1), ("src", 1), ("type", 1), ("sid", 4)):
            self.assertEqual(len({id(line[key]) for line in kept}), distinct, key)
        self.assertEqual(lines, [json.loads(body) for body in (self.folder / "2026-11-20.jsonl").read_text().splitlines()])

    def test_a_kept_beat_costs_its_own_values_only(self) -> None:
        filecache._kept.clear()
        held = _held(lambda: (self._read(self.NOW), dict(filecache._kept)))
        # a beat's own values are its id, ts, t0, t1 (~4 x 60 bytes) and its dict (~270); main held ~1,100 bytes a line
        self.assertLess(held / 2000, 750, f"{held / 2000:.0f} bytes a kept beat")

    def test_a_beat_that_turned_old_is_kept_as_its_time(self) -> None:
        """Main kept a beat read inside the window as a full line for as long as vt serve ran."""

        self._read(self.NOW)
        self.assertTrue(all(step[0] == state._LINE for step in self._steps()))
        # the window moved past half the file's beats (the cutoff is now - 8 days: 2026-11-20 04:00): those are old, the
        # rest still count, and every line, time and count is a cold read's
        part = self.NOW + timedelta(days=7, hours=16)
        warm = self._read(part, times=True)
        with mock.patch.object(filecache, "_kept", {}):
            self.assertEqual(self._read(part, times=True), warm)
        self.assertEqual(len(warm[0]), 1040)
        self.assertEqual([step[0] for step in self._steps()], [state._OLD_BEAT] * 960 + [state._LINE] * 1040)
        later = self.NOW + timedelta(days=9)                     # every beat of the file is past the window now
        warm = self._read(later)
        self.assertEqual(warm, [])
        self.assertTrue(all(step[0] == state._OLD_BEAT for step in self._steps()), "an old beat is its time only")
        with mock.patch.object(filecache, "_kept", {}):
            self.assertEqual(self._read(later), warm)
        self.assertEqual(self._read(self.NOW), self._read(self.NOW), "an earlier now reads the file again")


class SharedValuesTest(unittest.TestCase):
    def test_equal_and_repeated_strings_are_one(self) -> None:
        data = [{"kpi": "sync_up_ms", "t": f"2026-10-28T09:{n:02d}:07-07:00", "value": n, "status": "measured",
                 "labels": {"stack": "local", "host": "bam-GPU", "branch": "lane/latency-kpi"},
                 "source": {"run_ids": [f"latency-local-{n}"], "dirty": False}, "slice": {"stack": "local"}} for n in range(50)]
        decoded = [json.loads(json.dumps(line)) for line in data]
        shared = [filecache.shared_keys(line) for line in decoded]
        self.assertEqual(shared, data)
        self.assertEqual(json.dumps(shared), json.dumps(data), "key order kept")
        self.assertEqual(len({id(line["kpi"]) for line in shared}), 1)
        self.assertEqual(len({id(line["labels"]["host"]) for line in shared}), 1)
        self.assertEqual(len({id(line["slice"]["stack"]) for line in shared} | {id(line["labels"]["stack"]) for line in shared}), 1)

    def test_the_value_table_is_bounded(self) -> None:
        with mock.patch.object(filecache, "_values", {}), mock.patch.object(filecache, "MAX_VALUES", 100):
            for n in range(1000):
                filecache.shared_keys({"id": f"unique-{n}"})
                self.assertLessEqual(len(filecache._values), 100)
            long = "x" * (filecache.MAX_VALUE_LEN + 1)
            filecache.shared_keys({"message": long})
            self.assertNotIn(long, filecache._values, "a long text is not shared")


if __name__ == "__main__":
    unittest.main()
