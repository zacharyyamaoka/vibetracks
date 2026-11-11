"""The tick coalesces an agent-event stream (2026-11-11): a steady stream of new events costs at most one apply + state
per ``service.INGEST_STATE_EVERY_S``, never one per pass, while what a person makes (a spooled record, a watcher wake,
an ask) is still computed in the pass that finds it.

WHY: the Stable vt serve burned 60-100 % of a core for 11 h. Every 10 s pass's ingest found a few new agent events
(``ingest +1 pending``, ``+9 pending``), each one ran the full apply + state (~15 s on the real machine), so the tick never
went idle: back-to-back recomputes, on the desktop that froze under a load of 181 the same morning.
"""

from __future__ import annotations

import os
import sys
import threading
import types
from datetime import timedelta
from unittest import mock

from tests.test_core_spaces import T0, Machine, TempCase, event, record
from vibetracks.core import ingest, service

PASS_S = 10.0


class CoalesceTest(TempCase):
    def run_passes(self, machine: Machine, plan: list[dict]) -> list[float]:
        """One loop pass per ``plan`` entry, ``PASS_S`` apart on a fake clock. Before pass ``i`` its entry's ``spool``
        lines are spooled and, with ``wake``, the watcher's wake is set. Returns the clock at each state call."""

        clock = [0.0]
        computed: list[float] = []
        fake = types.ModuleType("vt_fake_state")
        fake.tick = lambda *, config, now: computed.append(clock[0]) or {"tracks": 0}
        wake = threading.Event()
        said: list[str] = []
        done = [0]

        def prepare(index: int) -> None:
            entry = plan[index]
            if entry.get("spool"):
                ingest.spool(entry["spool"], now=T0)
            if entry.get("wake"):
                wake.set()

        def say(text: str) -> None:
            said.append(text)
            done[0] += 1
            clock[0] += PASS_S
            if done[0] < len(plan):
                prepare(done[0])

        prepare(0)
        with mock.patch.dict(os.environ, {"PATH": str(self.tmp / "no-bin")}), \
                mock.patch.dict(sys.modules, {"vt_fake_state": fake}), \
                mock.patch.object(service, "STEPS", (("apply", "vt_absent_apply_module", "F"),
                                                     ("state", "vt_fake_state", "A"))), \
                mock.patch.object(service, "time", types.SimpleNamespace(monotonic=lambda: clock[0])):
            code = service.loop(threading.Event(), interval=0, say=say, steps=("ingest", "apply", "state"),
                                passes=len(plan), wake=wake)
        self.assertEqual(code, 0, said)
        self.said = said
        return computed

    def beat(self, machine: Machine, n: int) -> dict:
        return event(machine.host, "beat", T0 + timedelta(minutes=n), key=f"coalesce-beat-{n:04d}")

    def test_a_steady_event_stream_recomputes_at_most_once_per_window(self) -> None:
        with Machine(self.tmp, "m") as machine:
            machine.init()
            # new agent events in every pass from t=0 to t=40, then the stream stops
            plan = [{"spool": [self.beat(machine, n)]} for n in range(5)] + [{}, {}]
            computed = self.run_passes(machine, plan)
            for line in self.said[:5]:
                self.assertIn("ingest +1 pending", line, "every pass of the stream found a new event")
            # t=0 the first pass; t=30 the window is up; t=60 the event of t=40 is computed though nothing new came
            self.assertEqual(computed, [0.0, 30.0, 60.0], self.said)
        self.assertEqual(getattr(service, "INGEST_STATE_EVERY_S", None), 30.0, "the window the test above assumes")

    def test_what_a_person_makes_is_computed_in_the_pass_that_finds_it(self) -> None:
        with Machine(self.tmp, "m") as machine:
            machine.init()
            plan = [
                {"spool": [self.beat(machine, 0)]},                                      # t=0  first pass
                {"spool": [self.beat(machine, 1)]},                                      # t=10 stream: deferred
                {"spool": [self.beat(machine, 2), record("arm", T0, "coalesce-rec-0001")]},  # t=20 a record: now
                {"spool": [event(machine.host, "ask.open", T0, key="coalesce-ask-0001")]},   # t=30 an ask: now
                {"spool": [self.beat(machine, 3)], "wake": True},                        # t=40 a watcher wake: now
                {"spool": [self.beat(machine, 4)]},                                      # t=50 stream: deferred
            ]
            computed = self.run_passes(machine, plan)
            self.assertEqual(computed, [0.0, 20.0, 30.0, 40.0], self.said)
