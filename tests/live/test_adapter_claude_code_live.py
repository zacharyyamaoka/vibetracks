"""Opt-in, on this host's real Claude Code homes (never in the gate, which runs fixtures only, PEP 0011 §10 P8):

    VT_LIVE=1 python3 -m pytest -q tests/live/test_adapter_claude_code_live.py

It reads the transcripts read-only, writes nothing, and prints counts only. It checks what the fixtures can't:

- every event this host's real transcripts give is valid against the strict vt-event-1 schema;
- the beats' worked time equals today's ``harness.py`` + ``derive.worked_seconds`` for every session, over 24 h and
  7 d, on the same clock. The clock is a whole minute, a few minutes back, so both windows start on a minute and every
  minute they cover has closed (a beat goes out once its minute is over).
"""

from __future__ import annotations

import collections
import os
import time
import unittest
from datetime import datetime

from vibetracks.activity import harness
from vibetracks.activity.derive import worked_seconds
from vibetracks.core import schema
from vt_adapters.claude_code import reader
from vt_adapters.claude_code.poll import Poll


@unittest.skipUnless(os.environ.get("VT_LIVE") == "1", "live data: set VT_LIVE=1")
class LiveWorkedTimeTest(unittest.TestCase):
    def test_beats_equal_todays_harness_on_this_hosts_transcripts(self) -> None:
        now = (int(time.time()) // 60) * 60 - 300
        until = now - 180
        homes = reader.claude_homes()
        self.assertTrue(homes, "no Claude Code home on this host")
        result = Poll(homes, now=now, host="00000000-0000-4000-8000-000000000000",
                      pid_domain=reader.my_pid_domain()).run()
        validator = schema.validator("vt-event-1")
        self.assertEqual([line["id"] for line in result.lines if validator.errors(line)], [])
        today: dict[str, set] = collections.defaultdict(set)
        for state in harness.TranscriptIndex(homes, cache_dir=None).refresh(now).values():
            today[state.session].update(state.agent_ts)
        beats: dict[str, set] = collections.defaultdict(set)
        for line in result.lines:
            if line["type"] == "beat":
                native = line["sid"].split(":", 1)[1].split("/")[0]
                for key in ("t0", "t1"):
                    beats[native].add(datetime.fromisoformat(line[key].replace("Z", "+00:00")).timestamp())
        differ = []
        for native in sorted(set(today) | set(beats)):
            for since in (now - 86400, now - 7 * 86400):
                if worked_seconds(today.get(native, ()), since, until) != worked_seconds(beats.get(native, ()), since, until):
                    differ.append(native[-6:])
        print(f"\n[live] {len(set(today) | set(beats))} sessions x 2 windows, {len(differ)} differ; "
              f"{len(result.lines)} events, all schema-valid")
        self.assertEqual(differ, [])


if __name__ == "__main__":
    unittest.main()
