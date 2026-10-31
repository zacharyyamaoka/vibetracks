"""PEP 0023: the feedback registry: one folder, one Markdown note per row. Files are written here by hand, in a temp folder, and read
back from disk: the oracle is the bytes, never vt's own answer. Nothing here touches a real vault."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from vibetracks.core import feedback_notes as fn
from vibetracks.core.state import local_key
from vibetracks.views import vault

NOW = datetime(2026, 10, 31, 22, 0, 0, tzinfo=timezone.utc)
REF = fn.ref_maker({}, local_key)
NOTE = """---
id: fb-00000001
polarity: negative
added: 2026-10-31T14:50:12
from: Zach
filed_by: Zach
words: exact
tracks:
  - vibetracks
  - data-ui
tags:
  - ui
source: "[[Daily Note#^abc]]"
unknown_key: stays
---

# Observed

The panel looks wrong.

## A sub-heading

![[../attachments/aaaabbbbccccddddeeeeffff00001111.png]]

```
# not a heading
```

# Desired

Not sure

# Why

# My own heading

Words of his own.
"""


class Folder(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="vt-notes-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.folder = self.root / "vibetracks" / "feedback"
        self.folder.mkdir(parents=True)

    def write(self, name: str, text: str = NOTE) -> Path:
        path = self.folder / name
        path.write_text(text, encoding="utf-8")
        return path


class ReadTest(Folder):
    def test_a_note_reads_as_properties_and_sections(self) -> None:
        note = fn.read_note(self.write("2026-10-31 Panel.md"))
        self.assertEqual(note.id, "fb-00000001")
        self.assertEqual(note.tracks, ["vibetracks", "data-ui"])
        self.assertEqual(note.sections["Desired"], "Not sure")
        self.assertEqual(note.sections["Why"], "")
        self.assertIn("## A sub-heading", note.sections["Observed"])
        self.assertIn("# not a heading", note.sections["Observed"])
        self.assertEqual(note.sections["My own heading"], "Words of his own.")

    def test_the_folder_is_flat_and_a_readme_or_a_dot_file_is_no_row(self) -> None:
        self.write("one.md")
        self.write("README.md")
        self.write(".hidden.md")
        (self.folder / "sub").mkdir()
        (self.folder / "sub" / "deep.md").write_text(NOTE, encoding="utf-8")
        self.assertEqual([n.path.name for n in fn.notes_in(self.folder)], ["one.md"])

    def test_a_copied_note_keeps_both_rows_and_says_so(self) -> None:
        self.write("a.md")
        self.write("b copy.md")
        notes = fn.notes_in(self.folder)
        self.assertEqual(len({n.id for n in notes}), 2)
        self.assertEqual(notes[0].id, "fb-00000001")
        self.assertIn("same id", notes[1].problems[0])

    def test_broken_properties_are_a_problem_not_a_lost_row(self) -> None:
        note = fn.read_note(self.write("broken.md", "---\nid: [unclosed\n---\n\n# Observed\n\nwords\n"))
        self.assertEqual(note.sections["Observed"], "words")
        self.assertIn("can't be read", note.problems[0])

    def test_a_time_with_no_zone_is_local_and_a_z_is_utc(self) -> None:
        zone = timezone.utc
        self.assertEqual(fn.parse_added("2026-10-31T14:50:12", zone), datetime(2026, 10, 31, 14, 50, 12, tzinfo=timezone.utc))
        self.assertEqual(fn.parse_added("2026-10-31T14:50:12Z"), datetime(2026, 10, 31, 14, 50, 12, tzinfo=timezone.utc))
        self.assertIsNone(fn.parse_added("soon"))

    def test_what_a_row_says_comes_from_the_note_and_nothing_computed_goes_back(self) -> None:
        note = fn.read_note(self.write("a.md"))
        row = fn.row_fields(note, timezone.utc, None, REF)
        self.assertEqual(row["polarity"], "negative")
        self.assertEqual(row["observed_media"][0]["missing"], True)
        self.assertEqual(row["link"], {"kind": "note", "ref": "[[Daily Note#^abc]]"})
        self.assertNotIn("uri", row["note"], "no vault: no link")
        for word in ("status", "proof", "work", "repeats", "conflicts", "unguarded"):
            self.assertNotIn(word, note.text)

    def test_an_absent_polarity_says_none(self) -> None:
        note = fn.read_note(self.write("a.md", NOTE.replace("polarity: negative\n", "")))
        self.assertNotIn("polarity", fn.row_fields(note, timezone.utc, None, REF))


class WriteTest(Folder):
    def test_a_new_note_has_every_section_and_its_properties_in_order(self) -> None:
        note = fn.create(self.folder, {"polarity": "positive", "from": "Zach", "filed_by": "Zach", "words": "exact", "tracks": ["a"]},
                         {"Observed": "Love this", "Desired": "", "Why": ""}, NOW)
        text = note.path.read_text(encoding="utf-8")
        self.assertRegex(text, r"\A---\nid: fb-[0-9a-f]{8}\npolarity: positive\nadded: \d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\nfrom: Zach\nfiled_by: Zach\nwords: exact\ntracks:\n  - a\n---\n\n# Observed\n\nLove this\n\n# Desired\n\n# Why\n\Z")
        self.assertRegex(note.path.name, r"^\d{4}-\d\d-\d\d Love this\.md$")

    def test_a_name_reads_in_the_switcher_and_windows_can_hold_it(self) -> None:
        self.assertEqual(fn.clean_title('Why "this": a/b? *x* [[link]] #tag', "fb-1"), "Why ”this” a b？ x link tag")
        self.assertEqual(fn.clean_title("![[a.png]]", "fb-2"), "fb-2")
        self.assertLessEqual(len(fn.clean_title("word " * 40, "fb-3")), fn.TITLE_MAX)
        self.assertFalse(fn.clean_title("ends with a dot.", "fb-4").endswith("."))
        one = fn.create(self.folder, {"tracks": []}, {"Observed": "same words"}, NOW)
        two = fn.create(self.folder, {"tracks": []}, {"Observed": "same words"}, NOW)
        self.assertNotEqual(one.path, two.path)

    def test_an_edit_touches_only_its_section_and_its_key(self) -> None:
        path = self.write("a.md")
        note = fn.read_note(path)
        text = fn.edit(note, {"desired": "Better"})
        self.assertEqual(text, NOTE.replace("Not sure", "Better"))
        text = fn.edit(note, {"polarity": "positive"})
        self.assertEqual(text, NOTE.replace("polarity: negative", "polarity: positive"))
        self.assertEqual(fn.edit(note, {"desired": "Not sure", "polarity": "negative"}), NOTE, "a value equal to itself writes the same bytes")

    def test_withdrawn_is_a_property_and_going_back_removes_it(self) -> None:
        path = self.write("a.md")
        note = fn.read_note(path)
        off = fn.edit(note, {"withdrawn": True})
        self.assertIn("withdrawn: true", off)
        path.write_text(off, encoding="utf-8")
        back = fn.read_note(path)
        self.assertTrue(back.withdrawn)
        self.assertEqual(fn.edit(back, {"withdrawn": None}), NOTE)

    def test_an_agent_never_rewrites_a_persons_exact_words(self) -> None:
        note = fn.read_note(self.write("a.md"))
        with self.assertRaises(fn.Refused):
            fn.edit(note, {"observed": "Tidier words"}, by_agent=True)
        self.assertIn("tracks", fn.edit(note, {"tags": ["x"]}, by_agent=True))
        loose = fn.read_note(self.write("b.md", NOTE.replace("words: exact", "words: ai").replace("fb-00000001", "fb-00000002")))
        self.assertIn("Tidier", fn.edit(loose, {"observed": "Tidier words"}, by_agent=True))

    def test_commentary_lands_in_an_ai_callout_under_why(self) -> None:
        text = fn.with_comment(NOTE, "claude-code", "Looks like a repeat.\nOf that one.", "2026-10-31")
        self.assertIn("# Why\n\n> [!ai] claude-code, 2026-10-31\n> Looks like a repeat.\n> Of that one.\n\n# My own heading", text)
        self.assertEqual(fn.split(text)[1]["Desired"], "Not sure")

    def test_the_tick_gives_a_new_note_an_id_and_a_time_and_never_rewrites_one_that_has_them(self) -> None:
        class Space:
            path = self.root / "space"

        class Config:
            spaces = {"me": Space}
            def section(_self, name):  # noqa: N805
                return {"folder": str(self.folder)}

        made = self.write("made in obsidian.md", "just words\n")
        kept = self.write("a.md")
        before = kept.read_bytes()
        self.assertEqual(fn.adopt(Config())["written"], 1)
        text = made.read_text(encoding="utf-8")
        self.assertRegex(text, r"\A---\nid: fb-[0-9a-f]{8}\nadded: ")
        self.assertTrue(text.endswith("just words\n"))
        self.assertEqual(kept.read_bytes(), before)
        rid = fn.read_note(made).id
        made.rename(self.folder / "renamed by hand.md")
        self.assertEqual(fn.read_note(self.folder / "renamed by hand.md").id, rid, "a rename loses nothing")
        self.assertEqual(fn.adopt(Config())["written"], 0)


class TrailTest(Folder):
    """Zach: "what did AI do intially and then what did I add or edit". Read from the files, never back from vt's answer."""

    def made(self, **more):
        return fn.create(self.folder, {"filed_by": "claude-code", "words": "ai", "tracks": [], **more}, {"Observed": "Written by an agent", "Desired": "", "Why": ""}, NOW, via="cli")

    def first(self, note) -> Path:
        return self.folder / fn.TRAIL / f"{note.id}.md"

    def test_the_first_copy_is_written_once_and_is_read_only(self) -> None:
        note = self.made()
        copy = self.first(note)
        self.assertEqual(copy.read_text(encoding="utf-8"), note.text)
        self.assertFalse(copy.stat().st_mode & 0o222, "nobody writes it by accident")
        fn.capture(note.path, note.id, "something else", "x", "cli", NOW)
        self.assertEqual(copy.read_text(encoding="utf-8"), note.text, "a second capture changes nothing")
        self.assertEqual([n.id for n in fn.notes_in(self.folder)], [note.id], "the dot folder is no row")

    def test_a_write_through_vt_says_who_when_and_what(self) -> None:
        note = self.made()
        fn.save(note, fn.edit(note, {"desired": "Better"}), "Zach", "page", ["desired"], NOW)
        trail = fn.trail_of(fn.read_note(note.path))
        self.assertEqual((trail["captured"]["by"], trail["captured"]["via"]), ("claude-code", "cli"))
        self.assertEqual([(e["by"], e["via"], e["what"]) for e in trail["edits"]], [("Zach", "page", ["desired"])])
        self.assertFalse(trail["outside"])
        self.assertTrue(trail["changed"])
        self.assertIn({"op": "new", "text": "Better"}, trail["diff"])
        self.assertEqual(self.first(note).read_text(encoding="utf-8"), note.text, "the first copy never moves")

    def test_an_edit_with_no_line_reads_as_outside_vt(self) -> None:
        note = self.made()
        note.path.write_text(note.text.replace("Written by an agent", "Rewritten in Obsidian"), encoding="utf-8")
        trail = fn.trail_of(fn.read_note(note.path))
        self.assertTrue(trail["outside"])
        self.assertIn({"op": "gone", "text": "Written by an agent"}, trail["diff"])
        self.assertIn({"op": "new", "text": "Rewritten in Obsidian"}, trail["diff"])

    def test_an_outside_edit_keeps_its_place_when_vt_writes_after_it(self) -> None:
        note = self.made()
        note.path.write_text(note.text + "\nBy hand.\n", encoding="utf-8")
        held = fn.read_note(note.path)
        fn.save(held, fn.edit(held, {"desired": "Better"}), "claude-code", "cli", ["desired"], NOW)
        trail = fn.trail_of(fn.read_note(note.path))
        self.assertEqual([(e["by"], e["via"]) for e in trail["edits"]], [(None, "outside"), ("claude-code", "cli")])
        self.assertFalse(trail["outside"])

    def test_nothing_of_it_is_written_into_the_note(self) -> None:
        note = self.made()
        fn.trail_of(note)
        self.assertEqual(note.path.read_text(encoding="utf-8"), note.text)
        for word in ("Captured", "captured", "edited"):
            self.assertNotIn(word, note.text)


class PatchTest(Folder):
    def bundle(self, items=()) -> Path:
        path = self.root / "bundle"
        path.mkdir(exist_ok=True)
        (path / "state.json").write_text(json.dumps({"schema": "vt-state/1", "tracks": [{"id": "vibetracks"}], "issues": {"items": list(items)}}), encoding="utf-8")
        return path

    def patch(self, bundle: Path, *paths: Path) -> bool:
        return fn.patch_bundle(bundle, paths or sorted(self.folder.glob("*.md")), None, timezone.utc, REF)

    def test_a_hand_edit_lands_at_once_and_what_was_computed_stays(self) -> None:
        path = self.write("a.md")
        row = {"id": "fb-00000001", "track": "vibetracks", "kind": "feedback", "filed_as": "person", "title": "old", "reported": "2026-10-31T21:50:12Z",
               "observed": "old words", "proof": {"state": "green", "why": "w"}, "work": {"state": "done", "why": "w"}, "suggest": {"repeat_of": []}}
        bundle = self.bundle([row])
        self.assertTrue(self.patch(bundle))
        got = json.loads((bundle / "state.json").read_text(encoding="utf-8"))["issues"]["items"][0]
        self.assertEqual(got["observed"].splitlines()[0], "The panel looks wrong.")
        self.assertEqual(got["proof"]["state"], "green")
        self.assertIn("suggest", got)
        self.assertFalse(self.patch(bundle), "the same notes change nothing")
        got["note"] = {"file": path.name, "ref": "x"}
        (bundle / "state.json").write_text(json.dumps({"tracks": [], "issues": {"items": [got]}}), encoding="utf-8")
        path.unlink()
        self.assertTrue(self.patch(bundle, path))
        self.assertEqual(json.loads((bundle / "state.json").read_text(encoding="utf-8"))["issues"]["items"], [])

    def test_a_rename_keeps_the_row_and_what_was_computed(self) -> None:
        path = self.write("old name.md")
        bundle = self.bundle()
        self.patch(bundle)
        state = json.loads((bundle / "state.json").read_text(encoding="utf-8"))
        state["issues"]["items"][0]["proof"]["state"] = "red"
        (bundle / "state.json").write_text(json.dumps(state), encoding="utf-8")
        renamed = path.with_name("new name.md")
        path.rename(renamed)
        self.assertTrue(self.patch(bundle, path, renamed))
        items = json.loads((bundle / "state.json").read_text(encoding="utf-8"))["issues"]["items"]
        self.assertEqual([(x["note"]["file"], x["proof"]["state"]) for x in items], [("new name.md", "red")])

    def test_only_the_notes_that_moved_are_read(self) -> None:
        one, two = self.write("one.md"), self.write("two.md", NOTE.replace("fb-00000001", "fb-00000002"))
        bundle = self.bundle()
        self.patch(bundle)
        two.write_text(NOTE.replace("fb-00000001", "fb-00000002").replace("Not sure", "Changed"), encoding="utf-8")
        self.patch(bundle, one)
        rows = {x["id"]: x for x in json.loads((bundle / "state.json").read_text(encoding="utf-8"))["issues"]["items"]}
        self.assertEqual(rows["fb-00000002"]["desired"], "Not sure", "a note not named is not read")

    def test_a_new_note_is_a_row_and_withdrawn_moves_it(self) -> None:
        path = self.write("a.md")
        bundle = self.bundle()
        self.assertTrue(self.patch(bundle))
        block = json.loads((bundle / "state.json").read_text(encoding="utf-8"))["issues"]
        self.assertEqual(block["items"][0]["proof"]["state"], "unguarded")
        self.assertEqual(block["counts"]["total"], 1)
        path.write_text(NOTE.replace("polarity: negative", "withdrawn: true\npolarity: negative"), encoding="utf-8")
        self.patch(bundle)
        block = json.loads((bundle / "state.json").read_text(encoding="utf-8"))["issues"]
        self.assertEqual(block["items"], [])
        self.assertEqual(block["withdrawn"][0]["id"], "fb-00000001")

    def test_a_producers_row_is_never_touched(self) -> None:
        row = {"id": "rate-1", "track": "vibetracks", "kind": "feedback", "filed_as": "vt-issue/1", "title": "t", "reported": "2026-10-31T21:50:12Z",
               "proof": {"state": "unguarded", "why": "w"}, "work": {"state": "ready", "why": "w"}}
        bundle = self.bundle([row])
        self.write("a.md")
        self.patch(bundle)
        ids = [x["id"] for x in json.loads((bundle / "state.json").read_text(encoding="utf-8"))["issues"]["items"]]
        self.assertEqual(sorted(ids), ["fb-00000001", "rate-1"])


class VaultTest(unittest.TestCase):
    """Obsidian's order, against the whole vault."""

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="vt-vault-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        for name in ("vibetracks/feedback/a.md", "World Model/C - Topic.md", "Other/C - Topic.md", "C - Topic.md", "vibetracks/attachments/x.png", "Sources/Images/Pasted image.png"):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"x")
        (self.root / ".obsidian").mkdir()
        self.index = vault.Index(self.root)
        self.index.refresh()

    def test_a_name_anywhere_the_shortest_path_first_and_the_notes_own_folder_before_that(self) -> None:
        self.assertEqual(vault.resolve(self.index, "C - Topic"), "C - Topic.md")
        self.assertEqual(vault.resolve(self.index, "C - Topic", "Other/here.md"), "Other/C - Topic.md")
        self.assertEqual(vault.resolve(self.index, "Pasted image.png", "vibetracks/feedback/a.md"), "Sources/Images/Pasted image.png")

    def test_a_heading_and_an_alias_do_not_change_the_file(self) -> None:
        self.assertEqual(vault.resolve(self.index, "C - Topic#Heading|words"), "C - Topic.md")

    def test_a_path_from_the_root_or_from_the_note(self) -> None:
        self.assertEqual(vault.resolve(self.index, "World Model/C - Topic"), "World Model/C - Topic.md")
        self.assertEqual(vault.resolve(self.index, "../attachments/x.png", "vibetracks/feedback/a.md"), "vibetracks/attachments/x.png")

    def test_nothing_outside_the_vault_and_nothing_made_up(self) -> None:
        self.assertIsNone(vault.resolve(self.index, "../../etc/passwd", "a.md"))
        self.assertIsNone(vault.resolve(self.index, "No such note"))
        secret = self.root.parent / f"{self.root.name}-secret.png"
        secret.write_bytes(b"s")
        self.addCleanup(secret.unlink)
        (self.root / "link.png").symlink_to(secret)
        self.index.refresh()
        self.assertIsNone(vault.file_of(self.root, [], {"target": ["link.png"]}), "a symlink out of the vault is no file of it")

    def test_a_uri_only_for_a_file_in_the_vault(self) -> None:
        where = {"name": "My Vault", "root": str(self.root)}
        self.assertEqual(fn.obsidian_uri(self.root / "vibetracks/feedback/2026 a b.md", where), "obsidian://open?vault=My%20Vault&file=vibetracks%2Ffeedback%2F2026%20a%20b.md")
        self.assertIsNone(fn.obsidian_uri(Path("/elsewhere/a.md"), where))
        self.assertIsNone(fn.obsidian_uri(self.root / "a.md", None))
        self.assertEqual(fn.vault_of(self.root / "vibetracks" / "feedback")["root"], str(self.root))
        self.assertIsNone(fn.vault_of(Path("/tmp/no/vault/here")))


class WritesAsObsidian(unittest.TestCase):
    """WHY: Obsidian's next save of a note rewrites any other style, a diff of nothing in the vault's git."""

    def _note(self, folder: Path, text: str):
        path = folder / "a.md"
        path.write_text(text, encoding="utf-8")
        return fn.read_note(path)

    def test_a_list_edit_keeps_the_two_space_indent(self):
        with tempfile.TemporaryDirectory() as tmp:
            note = self._note(Path(tmp), "---\nid: fb-00000001\ntracks:\n  - one\ntags:\n  - keep\n---\n\n# Observed\n\nwords\n")
            text = fn.edit(note, {"tracks": ["one", "two"]})
            self.assertIn("tracks:\n  - one\n  - two\ntags:\n  - keep\n", text)

    def test_a_list_added_to_a_note_with_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            note = self._note(Path(tmp), "---\nid: fb-00000001\n---\n\n# Observed\n\nwords\n")
            self.assertIn("tags:\n  - new\n", fn.edit(note, {"tags": ["new"]}))

    def test_added_stays_unquoted(self):
        text = fn.set_property("---\nid: fb-00000001\n---\n\nwords\n", "added", "2026-10-31T16:43:01")
        self.assertIn("added: 2026-10-31T16:43:01\n", text)


if __name__ == "__main__":
    unittest.main()
