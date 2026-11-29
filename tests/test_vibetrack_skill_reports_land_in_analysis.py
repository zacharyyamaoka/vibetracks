"""Every report made for a track shows up in that track's Analysis tab (Zach, 2026-11-28, Vibe Tracks feedback
fb-4973abaa, on the Like Keras Agent's Analysis tab showing one row, PROGRESS.md: "all reports related to the tracks
should show up in analysis!").

The reports existed: they sat in the code repo's own `reports/` folder (where every other repo's reports go), and the
Analysis tab reads only the box's committed files. Nothing in the skill said a report written for a track's work also
gets an Analysis entry in its box. This holds that rule in both agents' copies of the skill.
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLAUDE_SKILL = ROOT / "agent" / "claude" / "vibetrack" / "SKILL.md"
CODEX_SKILL = ROOT / "agent" / "codex" / "vibetrack.md"


def _flat(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


def test_the_skill_puts_every_track_report_in_the_box_analysis():
    skill = _flat(CLAUDE_SKILL)
    assert "**Every report for a track lands in its Analysis tab.**" in skill
    assert "wherever the code or the report file lives" in skill
    assert "the Analysis tab reads only the box's committed files" in skill


def test_the_skill_makes_the_agent_check_the_row_before_handoff():
    skill = _flat(CLAUDE_SKILL)
    assert "open Black box → Analysis and find the row for each report" in skill
    assert "A report in another repo's `reports/` folder with no Analysis row is not handed over yet." in skill


def test_codex_gets_the_same_rule():
    codex = _flat(CODEX_SKILL)
    assert "Every report you write for a track's work also gets an entry in that box's Analysis" in codex
    assert "wherever the code or the report file lives" in codex
