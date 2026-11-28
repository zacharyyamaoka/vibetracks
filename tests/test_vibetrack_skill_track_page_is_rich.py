"""A new track's own page carries the evidence, not only its report (Zach, 2026-11-28, Vibe Tracks feedback
fb-a6f6d2cc: "I am a bit upset the track is not really looking as rich as I want it to be looking ... your media rich
report makes way more sense than what I see when I see the homing agent").

The Homing Agent's New Track Report had three videos; its track page led with "score = 1 - success rate" (0 from the
first run) and had no replay, because the skill asked for media only inside the report. bdc1086 changed the skill: the
headline is a reading that can move, and the landing gets saved runs, an overview and a look before handoff. This holds
that rule in both agents' copies of the skill. Red before bdc1086.
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLAUDE_SKILL = ROOT / "agent" / "claude" / "vibetrack" / "SKILL.md"
NEW_TRACK = ROOT / "agent" / "claude" / "vibetrack" / "references" / "new-track.md"
CODEX_SKILL = ROOT / "agent" / "codex" / "vibetrack.md"

STEP = "the same evidence on the track page (saved-run replay, overview, a headline reading that can move)"


def _flat(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


def test_both_skills_name_the_track_page_step():
    assert STEP in _flat(CLAUDE_SKILL)
    assert STEP in _flat(CODEX_SKILL)


def test_the_checklist_puts_saved_runs_and_a_landing_block_on_the_track_page():
    checklist = _flat(NEW_TRACK)
    assert "## Put the same evidence on the track page" in checklist
    assert "also gets a saved-run record (`bb-run/1`" in checklist
    assert "at least one failed or refused run per failure kind" in checklist
    assert "Give `site/nav.json` a `landing` block" in checklist
    assert "`progress_metrics`" in checklist and "`overview`" in checklist


def test_the_checklist_makes_the_agent_look_at_the_page_before_handoff():
    checklist = _flat(NEW_TRACK)
    assert "open the landing and the dashboard's first tab, screenshot both and read them" in checklist
    assert "Put both screenshots at the top of the handoff next to the report link." in checklist


def test_the_headline_is_a_reading_that_can_move():
    checklist = _flat(NEW_TRACK)
    assert "**The headline is a number that can move.**" in checklist
    assert "away from its floor and its target at baseline" in checklist
    assert "any reading already at 0 or 1 on day one is a hard gate" in checklist
    assert "keep one reading per member rather than a pooled score" in checklist
