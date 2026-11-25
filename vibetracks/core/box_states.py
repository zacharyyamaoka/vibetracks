"""A box's own status word as the page's state word: the one table (PEP 0028 §4).

A box says what it is doing in its ``status.json`` (``status``, schema ai-team-status/1). The schema names no closed
list, so each source's words are mapped here, and only here (``boxes.facts`` reads ``word()``; the roll-ups read the
result):

- ai-team-status/1 as the AI Team directory reads it (the vault's ``Settings/Scripts/ai-team-status.py``, ``CLAIMED``):
  ``working``, ``on_track``, ``waiting_on_zach``, ``blocked``, ``idle``;
- PEP 0024 §5 and the box template's own: ``working``, ``idle``, ``done``, ``blocked`` (``blackbox new`` writes ``idle``);
- the words Zach's boxes write today (seen 2026-11-25): robot_viz_agent ``watching``, agent_activity_agent ``running``;
- the page's own words (``core.js`` ``VT.WORD``), each meaning itself when a box writes one.

A word not here reads ``unknown``; the box's own word is always kept beside it (``why``, ``raw_state``), never replaced.
"""

from __future__ import annotations

import re
from typing import Any

#: status.json ``status`` -> the page's state word. WHY each non-obvious one:
#: - ``running`` -> working: agent_activity_agent writes it while its own loop runs (its remit: "never go quiet
#:   itself"), so it is at work;
#: - ``watching`` -> idle: robot_viz_agent "is asleep, and that is the point ... done until an input moves" (its
#:   AGENTS.md); a timer re-checks it and wakes a chat only when red, so nobody is working on it;
#: - ``on_track`` -> working and ``waiting_on_zach`` -> needs_you: the AI Team directory's own reading;
#: - ``blocked`` -> needs_you: a blocked box waits on someone, and Claude's amber dot is "waits on you" (PEP 0024 §5).
WORDS: dict[str, str] = {
    "working": "working",
    "on_track": "working",
    "running": "working",
    "watching": "idle",
    "idle": "idle",
    "blocked": "needs_you",
    "waiting_on_zach": "needs_you",
    "needs_you": "needs_you",
    "error": "error",
    "paused": "paused",
    "done": "done",
}
UNKNOWN = "unknown"


def normal(raw: Any) -> str | None:
    """A box's word as the table keys it: lower case, spaces and dashes as ``_`` ("Waiting on Zach" -> waiting_on_zach)."""

    if not isinstance(raw, str) or not raw.strip():
        return None
    return re.sub(r"[\s-]+", "_", raw.strip().lower())


def word(raw: Any) -> str:
    """The page's state word for a box's ``status`` (``unknown`` for a word no source uses, or none)."""

    key = normal(raw)
    return WORDS.get(key, UNKNOWN) if key else UNKNOWN
