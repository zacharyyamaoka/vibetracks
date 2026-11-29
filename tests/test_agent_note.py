"""Every new track gets its AGENT - <name>.md hub note in the vault root, linked both ways (core/agent_note.py).

Zach, 2026-11-29: "Update my vibetracks so when I do /vibetrack it also makes sure that its create like an associated
AGENT - ... .md file in my personal vault".

- `vt new` makes the note from the skill's template: the box's folder in `repo:`, the track id in `track:`, a wikilink to
  the parent's note, and the tree entry's `vault_note` points back at it;
- an existing note (matched by `repo:`, whatever it is called) is never written, and `vt new` still succeeds;
- with no vault (`VT_VAULT=""`) a track is made exactly as before.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from vibetracks.core import agent_note, boxes, schema

from .test_track_onboarding import make_fixture


@pytest.fixture
def home(tmp_path, monkeypatch):
    home, vt, vault = tmp_path / "home", tmp_path / "vt", tmp_path / "vault"
    home.mkdir()
    (vault / ".obsidian").mkdir(parents=True)
    for key, value in {"HOME": str(home), "VT_HOME": str(vt), "VT_VAULT": str(vault), "GIT_AUTHOR_NAME": "Fixture",
                       "GIT_AUTHOR_EMAIL": "fixture@example.invalid", "GIT_COMMITTER_NAME": "Fixture",
                       "GIT_COMMITTER_EMAIL": "fixture@example.invalid", "GIT_CONFIG_NOSYSTEM": "1"}.items():
        monkeypatch.setenv(key, value)
    parent, _ = make_fixture(home, "parent_agent")
    boxes.update(boxes.tree_path(vt), "add", {"path": str(parent)})
    (vault / "AGENT - Parent.md").write_text(f"---\ntype: agent\nrepo: {parent}\n---\n# Purpose\n", encoding="utf-8")
    return home, vt, vault


def test_new_track_makes_its_note_linked_both_ways(home):
    home_dir, vt, vault = home
    said = boxes.make("Homing Thing Agent", parent="parent_agent", dest=str(home_dir / "homing_thing_agent"), vt_home=vt)
    note = vault / "AGENT - Homing Thing Agent.md"
    assert said["agent_note"]["created"] is True and Path(said["agent_note"]["path"]) == note
    text = note.read_text(encoding="utf-8")
    assert f"repo: {(home_dir / 'homing_thing_agent').resolve()}" in text
    assert "track: homing_thing_agent" in text and "[[AGENT - Parent]]" in text and "{{" not in text
    assert "made its vault note AGENT - Homing Thing Agent.md" in said["said"]
    tree = boxes.read(boxes.tree_path(vt))
    assert schema.validator("vt-tree-1").errors(tree) == []
    entry = next(e for e in tree["tracks"] if e["id"] == "homing_thing_agent")
    assert entry["vault_note"] == str(note)


def test_an_existing_note_is_found_by_repo_and_never_written(home):
    home_dir, vt, vault = home
    folder = home_dir / "grasp_agent"
    existing = vault / "AGENT - Grasp.md"
    body = f"---\ntype: agent\nrepo: {folder}\n---\nZach's own words.\n"
    existing.write_text(body, encoding="utf-8")
    said = boxes.make("Grasp Agent", dest=str(folder), vt_home=vt)
    assert said["agent_note"]["created"] is False and said["agent_note"]["missing"] == []
    assert existing.read_text(encoding="utf-8") == body
    assert not (vault / "AGENT - Grasp Agent.md").exists()
    entry = next(e for e in boxes.read(boxes.tree_path(vt))["tracks"] if e["id"] == "grasp_agent")
    assert entry["vault_note"] == str(existing)


def test_a_note_found_by_its_track_id_is_told_to_add_its_repo(home):
    home_dir, vt, vault = home
    (vault / "AGENT - Named.md").write_text("---\ntype: agent\ntrack: named_agent\n---\n", encoding="utf-8")
    said = boxes.make("Named Agent", dest=str(home_dir / "named_agent"), vt_home=vt)
    assert said["agent_note"]["created"] is False
    assert said["agent_note"]["missing"] == [f"repo: {(home_dir / 'named_agent').resolve()}"]
    assert "(add repo: " in said["said"]


def test_a_note_with_the_same_name_is_never_replaced(home):
    home_dir, vt, vault = home
    same = vault / "AGENT - Busy Agent.md"
    same.write_text("---\ndate created: 2026-11-29\n---\n", encoding="utf-8")   # another session is writing it
    said = boxes.make("Busy Agent", dest=str(home_dir / "busy_agent"), vt_home=vt)
    assert said["agent_note"]["created"] is False and said["agent_note"]["path"] == str(same)
    assert same.read_text(encoding="utf-8") == "---\ndate created: 2026-11-29\n---\n"


def test_no_vault_makes_the_track_as_before(home, monkeypatch):
    home_dir, vt, vault = home
    monkeypatch.setenv("VT_VAULT", "")
    said = boxes.make("Quiet Agent", dest=str(home_dir / "quiet_agent"), vt_home=vt)
    assert said["agent_note"]["skipped"] is True and "vault" not in said["said"]
    assert sorted(p.name for p in vault.glob("AGENT - *.md")) == ["AGENT - Parent.md"]
    assert "vault_note" not in next(e for e in boxes.read(boxes.tree_path(vt))["tracks"] if e["id"] == "quiet_agent")


def test_the_module_cli_backfills_an_existing_track(home, capsys):
    home_dir, vt, vault = home
    folder, _ = make_fixture(home_dir, "old_agent")
    boxes.update(boxes.tree_path(vt), "add", {"path": str(folder), "parent": "parent_agent"})
    assert agent_note.main([str(folder), "--title", "Old Agent"]) == 0
    assert "made its vault note AGENT - Old Agent.md" in capsys.readouterr().out
    assert agent_note.main([str(folder), "--title", "Old Agent"]) == 0     # a second run finds it, writes nothing
    assert "exists" in capsys.readouterr().out
    entry = next(e for e in boxes.read(boxes.tree_path(vt))["tracks"] if e["id"] == "old_agent")
    assert entry["vault_note"] == str(vault / "AGENT - Old Agent.md")


def test_a_name_keeps_its_words_but_not_unsafe_characters():
    assert agent_note.note_name("Robot: Hand / SW [v2]") == "AGENT - Robot Hand SW v2.md"


def test_both_agents_copies_of_the_skill_carry_the_rule():
    root = Path(__file__).resolve().parents[1] / "agent"
    flat = {p: " ".join((root / p).read_text(encoding="utf-8").split())
            for p in ("claude/vibetrack/SKILL.md", "claude/vibetrack/references/new-track.md", "codex/vibetrack.md")}
    assert "AGENT - <name>.md" in flat["claude/vibetrack/SKILL.md"]
    assert "## The AGENT note" in (root / "claude/vibetrack/references/new-track.md").read_text(encoding="utf-8")
    assert "Never overwrite an existing note." in flat["claude/vibetrack/references/new-track.md"]
    assert "python3 -m vibetracks.core.agent_note" in flat["codex/vibetrack.md"]
    assert agent_note.TEMPLATE.is_file()
