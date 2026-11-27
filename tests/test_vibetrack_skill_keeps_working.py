"""The agent that creates a track keeps working it past kickoff (Zach, 2026-11-27, Vibe Tracks feedback fb-665d6d3e:
"But it seems you worked for 12 minutes and then stopped ... after you create The vibe tracks, you should become an
agent that continues to work on it").

The Robot Recovery Skill chat built the track, posted the New Track Report and stopped. d25ef7e changed the skill:
onboarding is a checkpoint, and the creating session owns the sprint through verified success. This holds that rule
in both agents' copies of the skill. Red before d25ef7e.
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLAUDE_SKILL = ROOT / "agent" / "claude" / "vibetrack" / "SKILL.md"
NEW_TRACK = ROOT / "agent" / "claude" / "vibetrack" / "references" / "new-track.md"
CODEX_SKILL = ROOT / "agent" / "codex" / "vibetrack.md"


def _flat(path: Path) -> str:
    return " ".join(path.read_text().split())


def test_the_skill_says_it_owns_the_track_through_verified_success():
    skill = _flat(CLAUDE_SKILL)
    assert "Create a Vibe Tracks track and own its work through verified success" in skill
    assert "**Own the track in this session.** Onboarding is a checkpoint." in skill


def test_the_checklist_makes_the_creating_session_the_working_agent():
    checklist = _flat(NEW_TRACK)
    assert "## Continue after kickoff" in NEW_TRACK.read_text()
    assert "The creating session becomes the track's working agent." in checklist
    assert "The report, the first run, and the sprint's target date are progress checkpoints." in checklist
    assert "End at verified track success, Zach's explicit boundary, or a concrete blocker" in checklist


def test_codex_gets_the_same_rule():
    codex = _flat(CODEX_SKILL)
    assert "Own the first sprint and subsequent milestones through verified track success." in codex
    assert "A completed report or first run is a progress update." in codex


def test_an_explicit_setup_only_request_still_wins():
    assert "Honor any explicit request to stop at setup or review." in _flat(CODEX_SKILL)
    assert "An explicit brief, setup-only, or review-first request controls scope." in _flat(CLAUDE_SKILL)
