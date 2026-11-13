"""State when someone will read it (2026-11-13): with no page open, vt serve's tick computes state for what a person
makes and at the minute floor, never for each agent event or each producer write; a page (an open ``/api/events`` stream,
or a bundle file read over HTTP in the last minute) brings back today's cadence, and its arrival computes at once.

WHY: Zach is not looking at the dashboard most of the time (the Stable serve log, 9 days: a page read the bundle in about
22 of 220 hours), yet a full state pass (4.8 s CPU on the real data) ran every 20-30 s for nobody: the agent-event stream
every 30 s, and a watcher wake each time a producer wrote (ClaudeParty's KPI folders, every minute). The readers that are
not a page get what they need from the floor: the online copy (built at most once a minute, and from the floor's own
bundle), ``vt brief`` and the CLI (they read the owner bundle while it is under ``brief.FRESH_S`` old), the raw files and
``vt feedback mine``; what a person makes (a record, an ask, a hand edit, a note) is still computed in the pass that finds
it. PEP 0017 §7 has the reader table.

What must hold:
- no reader: a steady agent-event stream and a producer writing every 20 s compute at the floor only (t = 0, 60, 120 ...),
  no state pass in between, where main computed every 10-30 s;
- no reader: a record, an ask, a person's edit compute in the pass that finds them; a producer's write waits;
- a reader: today's cadence exactly (tests/test_tick_coalesce.py's numbers, a wake at once);
- a reader arriving computes in its first pass, or the next one when that pass was skipped (the ingest lock);
- no reader: a floor pass also starts sync, so the online copy it builds is the floor's bundle;
- the floor stays under ``brief.FRESH_S``: with no page open, no CLI read falls back to a cold compute in memory.
"""

from __future__ import annotations

import inspect
import os
import sys
import threading
import types
from datetime import timedelta
from unittest import mock

from tests.test_core_spaces import T0, Machine, TempCase, event, record
from vibetracks.core import brief, ingest, service

PASS_S = 10.0


class ReaderTickTest(TempCase):
    def run_passes(self, plan: list[dict], *, sync: bool = False, reader: bool = False) -> tuple[list[float], list[float]]:
        """One loop pass per ``plan`` entry, ``PASS_S`` apart on a fake clock. Before pass ``i``: its entry's ``spool``
        lines are spooled; ``wake`` "data" (a producer's file) or "person" (a note) sets the watcher's wake; ``reader``
        says whether a page is open during the pass (default ``reader``); ``busy`` makes its ingest find the lock held.
        Returns the clock at each state call, and at each sync call when ``sync``."""

        clock = [0.0]
        computed: list[float] = []
        synced: list[float] = []
        fake_state = types.ModuleType("vt_fake_state")
        fake_state.tick = lambda *, config, now: computed.append(clock[0]) or {"tracks": 0}
        fake_sync = types.ModuleType("vt_fake_sync")
        fake_sync.tick = lambda *, config, now: synced.append(clock[0]) or {"state": "signed_out"}
        wake, person = threading.Event(), threading.Event()
        present = [reader]
        busy = [False]
        said: list[str] = []
        done = [0]

        def prepare(index: int) -> None:
            entry = plan[index]
            if entry.get("spool"):
                ingest.spool(entry["spool"], now=T0)
            if entry.get("wake") == "person":
                person.set()
            if entry.get("wake"):
                wake.set()
            present[0] = entry.get("reader", reader)
            busy[0] = bool(entry.get("busy"))

        def say(text: str) -> None:
            said.append(text)
            done[0] += 1
            clock[0] += PASS_S
            if done[0] < len(plan):
                prepare(done[0])

        real_ingest = service._ingest_step

        def ingest_step(config, now, flush):
            if busy[0]:
                return {"step": "ingest", "status": "skipped", "text": "another vt ingest holds the lock (test)"}, False
            return real_ingest(config, now, flush)

        # WHY by signature: main's loop has no reader to ask, so it runs here as it does in vt serve today and the
        # assertions below say what it computes instead (a red that names the times, not a TypeError)
        accepts = inspect.signature(service.loop).parameters
        extra = {name: value for name, value in (("demand", lambda: present[0]), ("person", person)) if name in accepts}
        steps = ("ingest", "apply", "state", "sync") if sync else ("ingest", "apply", "state")
        prepare(0)
        with mock.patch.dict(os.environ, {"PATH": str(self.tmp / "no-bin")}), \
                mock.patch.dict(sys.modules, {"vt_fake_state": fake_state, "vt_fake_sync": fake_sync}), \
                mock.patch.object(service, "STEPS", (("apply", "vt_absent_apply_module", "F"),
                                                     ("state", "vt_fake_state", "A"), ("sync", "vt_fake_sync", "S"))), \
                mock.patch.object(service, "_ingest_step", ingest_step), \
                mock.patch.object(service, "time", types.SimpleNamespace(monotonic=lambda: clock[0])):
            code = service.loop(threading.Event(), interval=0, say=say, steps=steps, passes=len(plan), wake=wake,
                                sync_inline=True, **extra)
        self.assertEqual(code, 0, said)
        self.said = said
        return computed, synced

    def beat(self, machine: Machine, n: int) -> dict:
        return event(machine.host, "beat", T0 + timedelta(minutes=n), key=f"reader-beat-{n:04d}")

    # ------------------------------------------------------------------------------------------- no page open

    def test_with_no_reader_the_stream_and_a_producer_wait_for_the_floor(self) -> None:
        with Machine(self.tmp, "m") as machine:
            machine.init()
            # 3 minutes: a new agent event in every pass, a producer's write every 20 s, nobody looking
            plan = [{"spool": [self.beat(machine, n)], "wake": "data" if n % 2 else None} for n in range(19)]
            computed, _ = self.run_passes(plan)
            for line in self.said[1:]:
                self.assertIn("ingest +1 pending", line, "every pass found a new agent event")
            self.assertEqual(computed, [0.0, 60.0, 120.0, 180.0], self.said)
            # the minute between two floors had no state pass, although events and producer data kept landing
            self.assertTrue(any("state deferred" in line and "no page" in line for line in self.said), self.said)
        self.assertEqual(service.STATE_EVERY_S, 60, "the floor the test above assumes")

    def test_with_no_reader_what_a_person_makes_is_computed_at_once(self) -> None:
        with Machine(self.tmp, "m") as machine:
            machine.init()
            plan = [
                {"spool": [self.beat(machine, 0)]},                                          # t=0   first pass
                {"spool": [self.beat(machine, 1)], "wake": "data"},                          # t=10  producer: waits
                {"spool": [self.beat(machine, 2), record("arm", T0, "reader-rec-0001")]},    # t=20  a record: now
                {"spool": [event(machine.host, "ask.open", T0, key="reader-ask-0001")]},     # t=30  an ask: now
                {"spool": [self.beat(machine, 3)], "wake": "person"},                        # t=40  a note edit: now
                {"spool": [self.beat(machine, 4)], "wake": "data"},                          # t=50  producer: waits
                {"spool": [self.beat(machine, 5)]}, {}, {},                                  # t=60-80 waits
                {},                                                                          # t=90  waits
                {},                                                                          # t=100 the floor
            ]
            computed, _ = self.run_passes(plan)
            self.assertEqual(computed, [0.0, 20.0, 30.0, 40.0, 100.0], self.said)

    def test_a_reader_leaving_takes_the_stream_back_to_the_floor(self) -> None:
        with Machine(self.tmp, "m") as machine:
            machine.init()
            plan = [{"spool": [self.beat(machine, n)], "reader": n < 3} for n in range(7)]
            computed, _ = self.run_passes(plan)
            # the page closed at t=30, when the stream's 30 s window was up: nobody reads it before the floor
            self.assertEqual(computed, [0.0, 60.0], self.said)

    # ------------------------------------------------------------------------------------------- a page open

    def test_a_reader_gets_todays_cadence(self) -> None:
        with Machine(self.tmp, "m") as machine:
            machine.init()
            plan = [{"spool": [self.beat(machine, n)]} for n in range(5)]                    # t=0-40 the stream
            plan += [{"wake": "data"}, {}, {}, {}, {}, {}, {}]                               # t=50 a producer; t=60-110
            computed, _ = self.run_passes(plan, reader=True)
            # t=0 first; t=30 the stream's window (tests/test_tick_coalesce.py); t=50 the producer at once; t=110 floor
            self.assertEqual(computed, [0.0, 30.0, 50.0, 110.0], self.said)

    def test_a_reader_arriving_is_computed_in_its_first_pass(self) -> None:
        with Machine(self.tmp, "m") as machine:
            machine.init()
            plan = [{}, {"wake": "data"}, {"spool": [self.beat(machine, 0)]},                # t=0-20 nobody looks
                    {"reader": True},                                                        # t=30 a page opens: now
                    {"reader": True, "spool": [self.beat(machine, 1)]}, {"reader": True}]    # t=40-50 its stream waits
            computed, _ = self.run_passes(plan)
            self.assertEqual(computed, [0.0, 30.0], self.said)

    def test_a_reader_arriving_in_a_skipped_pass_is_computed_in_the_next(self) -> None:
        with Machine(self.tmp, "m") as machine:
            machine.init()
            plan = [{}, {"wake": "data"},                                                    # t=0-10 nobody looks
                    {"reader": True, "busy": True},                                          # t=20 a page; lock held
                    {"reader": True}, {"reader": True}]                                      # t=30 computed for it
            computed, _ = self.run_passes(plan)
            self.assertEqual(computed, [0.0, 30.0], self.said)

    # ------------------------------------------------------------------------------------------- the floor's readers

    def test_a_floor_pass_with_no_reader_starts_sync_so_the_online_copy_is_its_bundle(self) -> None:
        with Machine(self.tmp, "m") as machine:
            machine.init()
            plan = [{"spool": [self.beat(machine, n)]} for n in range(15)]
            plan[2]["spool"].append(record("arm", T0, "reader-rec-0002"))                   # t=20 a record: now
            computed, synced = self.run_passes(plan, sync=True)
            # the floor counts from the record's pass: t=80, then t=140
            self.assertEqual(computed, [0.0, 20.0, 80.0, 140.0], self.said)
            for at in (80.0, 140.0):
                self.assertIn(at, synced, f"the floor pass at t={at:g} starts sync: {self.said}")
            # sync's own cadence is kept: never twice inside half its interval
            gaps = [b - a for a, b in zip(synced, synced[1:])]
            self.assertGreaterEqual(min(gaps), service.SYNC_EVERY_S / 2, synced)
            self.assertEqual(synced, [0.0, 30.0, 60.0, 80.0, 110.0, 140.0], self.said)

    def test_the_floor_keeps_every_cli_read_on_the_owner_bundle(self) -> None:
        # vt brief, vt spec <track> list and vt iteration <track> list read the owner bundle while it is younger than
        # brief.FRESH_S, else fold every file in memory (a cold pass, ~12 s on the real data): the floor plus one pass's
        # wait must stay under it, so no CLI read pays that while vt serve runs
        self.assertLess(service.STATE_EVERY_S + service.INTERVAL_S, brief.FRESH_S)
        with Machine(self.tmp, "m") as machine:
            machine.init()
            plan = [{"spool": [self.beat(machine, n)], "wake": "data" if n % 3 == 0 else None} for n in range(61)]
            computed, _ = self.run_passes(plan)
            gaps = [b - a for a, b in zip(computed, computed[1:])]
            self.assertTrue(gaps, self.said)
            self.assertLessEqual(max(gaps), service.STATE_EVERY_S, computed)
