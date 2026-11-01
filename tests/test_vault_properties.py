"""PEP 0023: what the note panel's Properties and `[[` completion read of the vault (views/properties.py), and the one write behind them,
a key's type in ``.obsidian/types.json`` (core/properties.py, ``act/property``, ``vt property-type``).

A small fixture vault is written here, in a temp folder, and every answer is checked against what was put in it: the oracle is the files,
never vt's own index. Nothing here touches a real vault.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from urllib.parse import quote

from vibetracks.core import properties as types_file
from vibetracks.views import properties

from .test_vt_serve import Server

TYPES = {"types": {"rating": "text", "tags": "tags", "unused": "checkbox", "status": "text"}}
NOTES = {
    "Notes/Alpha.md": "---\ntags:\n  - project\n  - ui/design\nstatus: done\nrating: 3\nwhen: 2026-10-01\nat: 2026-10-01T14:50\nstamp: 2026-10-01T14:50:12\nlist: [a, b]\nflag: true\n---\n\n# Heading\n\nBody with #inline and #project and a url http://x.test/#anchor and #123.\n\n```\n#incode\n```\n\nAnd `#inlinecode` too.\n",
    "Notes/Beta.md": "---\nstatus: open\nrating: 4\nlist: [a, c]\nflag: false\ntags: \"lonely, project, #second\"\n---\nNothing.\n",
    "Other/Alpha.md": "---\nstatus: done\n---\n",
    "Other/alpha beta gamma.md": "Plain note #bodytag\n",
    "Broken.md": "---\nfoo: [unclosed\nstatus: ???: :\n---\nStill has a #brokentag.\n",
    "Bare.md": "no front matter\n",
    ".hidden/Secret.md": "---\nsecret: 1\n---\n",
    "Space/feedback/2026-10-31 A row.md": "---\nid: fb-00000001\nstatus: open\n---\n# Observed\n\nx\n",
}


class Vault(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="vt-props-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.vault = self.tmp / "vault"
        (self.vault / ".obsidian").mkdir(parents=True)
        (self.vault / ".obsidian" / "types.json").write_text(json.dumps(TYPES, indent=2), encoding="utf-8")
        for name, text in NOTES.items():
            path = self.vault / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        outside = self.tmp / "outside.md"
        outside.write_text("---\nleaked: yes\n---\n#leakedtag\n", encoding="utf-8")
        (self.vault / "Notes" / "Link.md").symlink_to(outside)
        (self.vault / "Linked").symlink_to(self.tmp, target_is_directory=True)

    def keys(self) -> dict[str, dict]:
        return {k["key"]: k for k in properties.properties(self.vault)["keys"]}


class KeysTest(Vault):
    def test_types_are_the_vaults_file_verbatim(self) -> None:
        self.assertEqual(properties.properties(self.vault)["types"], TYPES["types"])

    def test_assigned_keys_come_first_in_file_order_and_then_by_count_and_name(self) -> None:
        names = [k["key"] for k in properties.properties(self.vault)["keys"]]
        self.assertEqual(names[:4], ["rating", "tags", "unused", "status"], "assigned: types.json order, an unused one too")
        rest = names[4:]
        counts = [self.keys()[k]["count"] for k in rest]
        self.assertEqual(counts, sorted(counts, reverse=True))
        self.assertEqual(rest[:2], ["flag", "list"], "two notes each, and nothing else beyond the assigned ones is in more: then by name")
        tied = [k for k in rest if self.keys()[k]["count"] == 1]
        self.assertEqual(tied, sorted(tied, key=str.casefold))

    def test_counts_are_notes_that_hold_the_key(self) -> None:
        keys = self.keys()
        self.assertEqual((keys["status"]["count"], keys["rating"]["count"], keys["unused"]["count"]), (4, 2, 0))

    def test_an_assigned_type_wins_and_the_rest_are_inferred_from_what_the_key_holds(self) -> None:
        keys = self.keys()
        self.assertEqual(keys["rating"]["type"], "text", "rating holds numbers, but the vault says text")
        want = {"list": "multitext", "flag": "checkbox", "when": "date", "at": "datetime", "stamp": "text", "id": "text"}
        self.assertEqual({k: keys[k]["type"] for k in want}, want)

    def test_tags_and_aliases_are_themselves_when_nothing_assigned_them(self) -> None:
        (self.vault / ".obsidian" / "types.json").write_text('{"types": {}}', encoding="utf-8")
        self.assertEqual(self.keys()["tags"]["type"], "tags")
        self.assertEqual(properties.kind_of("aliases", "x"), "aliases")

    def test_the_commonest_value_decides(self) -> None:
        for i in range(3):
            (self.vault / f"Num{i}.md").write_text("---\nmixed: 1\n---\n", encoding="utf-8")
        (self.vault / "Txt.md").write_text("---\nmixed: words\n---\n", encoding="utf-8")
        self.assertEqual(properties.kind_of("mixed", 1), "number")
        self.assertEqual(self.keys()["mixed"]["type"], "number")

    def test_a_malformed_note_breaks_nothing_and_a_dot_folder_a_symlink_and_a_space_s_row_are_handled(self) -> None:
        keys = self.keys()
        self.assertNotIn("foo", keys, "the malformed note has no front matter")
        self.assertNotIn("secret", keys, "a dot folder is no part of the vault")
        self.assertNotIn("leaked", keys, "nothing is read through a symlink, to a note or to a folder")
        self.assertIn("brokentag", properties.property_values(self.vault, "tags"), "a malformed note still has its tags")
        self.assertIn("id", keys, "a feedback row is a note like any other")

    def test_an_unreadable_vault_is_an_empty_answer(self) -> None:
        empty = self.tmp / "empty"
        empty.mkdir()
        self.assertEqual(properties.properties(empty), {"types": {}, "keys": []})
        self.assertEqual(properties.property_values(empty, "tags"), [])
        self.assertEqual(properties.links(empty, "a"), [])


class ValuesTest(Vault):
    def test_a_key_s_values_are_distinct_and_most_frequent_first(self) -> None:
        self.assertEqual(properties.property_values(self.vault, "status"), ["done", "open"], "two each: then by name")
        (self.vault / "Third.md").write_text("---\nstatus: open\n---\n", encoding="utf-8")
        properties.index_of(self.vault).refresh()
        self.assertEqual(properties.property_values(self.vault, "status"), ["open", "done"])

    def test_a_list_contributes_each_item_and_a_boolean_says_true_or_false(self) -> None:
        self.assertEqual(properties.property_values(self.vault, "list"), ["a", "b", "c"])
        self.assertEqual(sorted(properties.property_values(self.vault, "flag")), ["false", "true"])
        self.assertEqual(properties.property_values(self.vault, "rating"), ["3", "4"])

    def test_tags_are_every_tag_in_the_vault_without_the_hash(self) -> None:
        tags = properties.property_values(self.vault, "tags")
        self.assertEqual(tags[0], "project", "front matter in one note and inline in the same: counted once per note, so it is the most used")
        for want in ("ui/design", "inline", "lonely", "second", "bodytag", "brokentag"):
            self.assertIn(want, tags)
        for never in ("anchor", "123", "incode", "inlinecode", "Heading", "leakedtag"):
            self.assertNotIn(never, tags)
        self.assertFalse(any(t.startswith("#") for t in tags))

    def test_an_unknown_key_has_no_values(self) -> None:
        self.assertEqual(properties.property_values(self.vault, "nope"), [])


class LinksTest(Vault):
    def test_best_match_first_case_insensitively_with_the_folder_as_detail(self) -> None:
        got = properties.links(self.vault, "ALPHA")
        self.assertEqual([g["label"] for g in got], ["Alpha", "Alpha", "alpha beta gamma"])
        self.assertEqual({g["detail"] for g in got[:2]}, {"Notes", "Other"})
        self.assertEqual(got[2]["detail"], "Other")

    def test_a_name_two_notes_share_links_by_path_and_a_unique_one_by_name(self) -> None:
        got = {g["detail"]: g["target"] for g in properties.links(self.vault, "alpha") if g["label"] == "Alpha"}
        self.assertEqual(got, {"Notes": "Notes/Alpha", "Other": "Other/Alpha"})
        self.assertEqual(properties.links(self.vault, "Beta")[0]["target"], "Beta")

    def test_a_note_in_the_vault_s_root_has_no_detail(self) -> None:
        self.assertEqual(properties.links(self.vault, "Broken"), [{"target": "Broken", "label": "Broken"}])

    def test_every_word_must_match_and_a_word_may_be_in_the_folder(self) -> None:
        self.assertEqual([g["label"] for g in properties.links(self.vault, "gamma alpha")], ["alpha beta gamma"])
        self.assertEqual([g["label"] for g in properties.links(self.vault, "other beta")], ["alpha beta gamma"])
        self.assertEqual(properties.links(self.vault, "zzz"), [])

    def test_at_most_twelve_and_the_latest_touched_when_nothing_is_typed(self) -> None:
        for i in range(20):
            path = self.vault / "Many" / f"Note {i:02d}.md"
            path.parent.mkdir(exist_ok=True)
            path.write_text("x", encoding="utf-8")
            os.utime(path, (1_900_000_000 + i, 1_900_000_000 + i))
        self.assertEqual(len(properties.links(self.vault, "note")), 12)
        self.assertEqual(properties.links(self.vault, "")[0]["label"], "Note 19")
        self.assertEqual(len(properties.links(self.vault, "")), 12)

    def test_prefix_beats_a_later_part_of_the_name(self) -> None:
        for name in ("Zeta cat.md", "Cat food.md", "Concatenate.md"):
            (self.vault / name).write_text("x", encoding="utf-8")
        self.assertEqual([g["label"] for g in properties.links(self.vault, "cat")], ["Cat food", "Zeta cat", "Concatenate"])


class RefreshTest(Vault):
    def test_only_what_moved_is_read_again_and_a_deleted_note_is_gone(self) -> None:
        index = properties.index_of(self.vault)
        self.assertNotIn("fresh", self.keys())
        (self.vault / "New.md").write_text("---\nfresh: 1\n---\n#newtag\n", encoding="utf-8")
        (self.vault / "Notes" / "Beta.md").unlink()
        before = dict(index.files)
        index.refresh()
        self.assertIn("fresh", self.keys())
        self.assertIn("newtag", properties.property_values(self.vault, "tags"))
        self.assertNotIn("Notes/Beta.md", index.files)
        self.assertNotIn("lonely", properties.property_values(self.vault, "tags"))
        self.assertIs(index.files["Notes/Alpha.md"], before["Notes/Alpha.md"], "a note that did not move is not read again")

    def test_a_failed_scan_keeps_what_the_index_held(self) -> None:
        index = properties.index_of(self.vault)
        held = index.snap
        scan, properties.SCAN = properties.SCAN, "raise SystemExit(3)"
        self.addCleanup(setattr, properties, "SCAN", scan)
        index.refresh()
        self.assertIs(index.snap, held)


class RouteTest(unittest.TestCase):
    """The three reads over HTTP: the owner's page only, loopback only, and a vault only."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="vt-props-http-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.vault = self.tmp / "vault"
        (self.vault / ".obsidian").mkdir(parents=True)
        (self.vault / ".obsidian" / "types.json").write_text(json.dumps(TYPES, indent=2), encoding="utf-8")
        for name, text in NOTES.items():
            (self.vault / name).parent.mkdir(parents=True, exist_ok=True)
            (self.vault / name).write_text(text, encoding="utf-8")

    def serve(self, folder: Path, audience: str = "owner") -> Server:
        server = Server(self.tmp / "serve", {"edit": True}, audience=audience, spaces=[f"s={folder}"])
        self.addCleanup(server.close)
        return server

    def test_the_owner_s_page_reads_the_vault(self) -> None:
        server = self.serve(self.vault / "Space")
        status, headers, body = server.request("GET", "/api/vault/properties")
        self.assertEqual(status, 200)
        self.assertIn("application/json", headers["content-type"])
        answer = json.loads(body)
        self.assertEqual(answer["types"], TYPES["types"])
        self.assertEqual(answer["keys"][0], {"key": "rating", "type": "text", "count": 2})
        status, _, body = server.request("GET", "/api/vault/property-values?key=list")
        self.assertEqual((status, json.loads(body)), (200, ["a", "b", "c"]))
        status, _, body = server.request("GET", f"/api/vault/links?q={quote('alpha beta')}")
        self.assertEqual((status, json.loads(body)), (200, [{"target": "alpha beta gamma", "label": "alpha beta gamma", "detail": "Other"}]))

    def test_a_share_has_no_vault(self) -> None:
        server = self.serve(self.vault / "Space", audience="share")
        for path in ("properties", "property-values?key=list", "links?q=a"):
            with self.subTest(path):
                status, _, body = server.request("GET", f"/api/vault/{path}")
                self.assertEqual(status, 404, body)
                self.assertNotIn(b"Alpha", body)

    def test_only_a_loopback_host_is_answered(self) -> None:
        server = self.serve(self.vault / "Space")
        status, _, body = server.request("GET", "/api/vault/properties", headers={"Host": "evil.example"})
        self.assertGreaterEqual(status, 400)
        self.assertNotIn(b"rating", body)

    def test_a_folder_that_is_no_vault_is_not_walked(self) -> None:
        plain = self.tmp / "plain"
        (plain / "Space").mkdir(parents=True)
        (plain / "n.md").write_text("---\nkey: 1\n---\n", encoding="utf-8")
        status, _, body = self.serve(plain / "Space").request("GET", "/api/vault/properties")
        self.assertEqual(status, 404, body)
        self.assertNotIn(b"key", body.replace(b"error", b""))


class TypesFileTest(Vault):
    def raw(self) -> str:
        return (self.vault / ".obsidian" / "types.json").read_text(encoding="utf-8")

    def test_a_type_is_set_in_place_and_a_new_one_goes_last_in_obsidian_s_own_formatting(self) -> None:
        types_file.set_type(self.vault, "tags", "multitext")
        types_file.set_type(self.vault, "weight", "number")
        want = {"types": {"rating": "text", "tags": "multitext", "unused": "checkbox", "status": "text", "weight": "number"}}
        self.assertEqual(self.raw(), json.dumps(want, indent=2, ensure_ascii=False))
        self.assertEqual(list(json.loads(self.raw())["types"]), ["rating", "tags", "unused", "status", "weight"])

    def test_auto_removes_the_key_and_leaves_the_rest(self) -> None:
        types_file.set_type(self.vault, "unused", "auto")
        types_file.set_type(self.vault, "never-there", None)
        self.assertEqual(json.loads(self.raw()), {"types": {"rating": "text", "tags": "tags", "status": "text"}})

    def test_another_top_level_key_survives_and_a_non_ascii_name_is_written_as_is(self) -> None:
        (self.vault / ".obsidian" / "types.json").write_text(json.dumps({"types": {}, "other": [1]}, indent=2), encoding="utf-8")
        types_file.set_type(self.vault, "énergie", "number")
        self.assertEqual(self.raw(), json.dumps({"types": {"énergie": "number"}, "other": [1]}, indent=2, ensure_ascii=False))

    def test_no_file_yet_is_made_and_no_temp_file_is_left(self) -> None:
        (self.vault / ".obsidian" / "types.json").unlink()
        types_file.set_type(self.vault, "a", "date")
        self.assertEqual(json.loads(self.raw()), {"types": {"a": "date"}})
        self.assertEqual(sorted(p.name for p in (self.vault / ".obsidian").iterdir()), ["types.json"])

    def test_refusals_leave_the_file_as_it_was(self) -> None:
        before = self.raw()
        for key, type_ in (("a", "colour"), ("", "text"), ("a\nb", "text"), ("x" * 201, "text"), (5, "text")):
            with self.subTest((key, type_)), self.assertRaises(types_file.PropertyError):
                types_file.set_type(self.vault, key, type_)
        (self.vault / ".obsidian" / "types.json").write_text("{not json", encoding="utf-8")
        with self.assertRaises(types_file.PropertyError):
            types_file.set_type(self.vault, "a", "text")
        self.assertEqual(self.raw(), "{not json", "a file that is not Obsidian's is never replaced")
        (self.vault / ".obsidian" / "types.json").write_text(before, encoding="utf-8")
        with self.assertRaises(types_file.PropertyError):
            types_file.set_type(self.tmp, "a", "text")

    def test_the_write_is_visible_to_the_next_read(self) -> None:
        properties.index_of(self.vault)
        types_file.set_type(self.vault, "flag", "text")
        self.assertEqual(self.keys()["flag"]["type"], "text")
        types_file.set_type(self.vault, "flag", "auto")
        self.assertEqual(self.keys()["flag"]["type"], "checkbox", "automatic is inferred again")


class WriteRouteTest(unittest.TestCase):
    """``act/property`` and ``vt property-type`` are one write."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="vt-props-act-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.vault = self.tmp / "vault"
        (self.vault / ".obsidian").mkdir(parents=True)
        (self.vault / ".obsidian" / "types.json").write_text(json.dumps(TYPES, indent=2), encoding="utf-8")
        (self.vault / "Space").mkdir()
        self.server = Server(self.tmp / "serve", {"edit": True}, spaces=[f"s={self.vault / 'Space'}"])
        self.addCleanup(self.server.close)

    def types(self) -> dict:
        return json.loads((self.vault / ".obsidian" / "types.json").read_text(encoding="utf-8"))["types"]

    def test_the_page_sets_and_clears_a_type(self) -> None:
        status, body = self.server.act("property", {"key": "status", "type": "multitext"})
        self.assertEqual((status, body["types"]["status"]), (202, "multitext"), body)
        self.assertEqual(self.types()["status"], "multitext")
        status, body = self.server.act("property", {"key": "status", "type": "auto"})
        self.assertEqual(status, 202, body)
        self.assertNotIn("status", self.types())

    def test_the_page_s_refusals(self) -> None:
        for body, words in (({"key": "a", "type": "colour"}, "must be one of"), ({"key": "", "type": "text"}, "property name"),
                            ({"key": "a", "type": "text", "extra": 1}, "unknown field")):
            with self.subTest(body):
                status, said = self.server.act("property", body)
                self.assertEqual(status, 400, said)
                self.assertIn(words, said["error"])
        self.assertEqual(self.types(), TYPES["types"])

    def test_it_needs_the_token_the_origin_and_the_edit_capability(self) -> None:
        self.assertEqual(self.server.act("property", {"key": "a", "type": "text"}, token=None)[0], 403)
        self.assertEqual(self.server.act("property", {"key": "a", "type": "text"}, origin="http://evil.example")[0], 403)
        read_only = Server(self.tmp / "ro", {"edit": False}, spaces=[f"s={self.vault / 'Space'}"])
        self.addCleanup(read_only.close)
        self.assertEqual(read_only.act("property", {"key": "a", "type": "text"})[0], 403)
        self.assertEqual(self.types(), TYPES["types"])

    def test_the_cli_is_the_same_write(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(types_file.main(["status", "multitext", "--vault", str(self.vault)]), 0)
        self.assertEqual((out.getvalue().strip(), self.types()["status"]), ("status → multitext", "multitext"))
        self.assertEqual(types_file.main(["status", "auto", "--vault", str(self.vault)]), 0)
        self.assertNotIn("status", self.types())
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(types_file.main(["status", "colour", "--vault", str(self.vault)]), 1)
        self.assertIn("must be one of", err.getvalue())

    def test_vt_has_the_verb(self) -> None:
        from vibetracks import cli

        self.assertEqual(cli.CORE_VERBS["property-type"], ("vibetracks.core.properties", "main"))


class WarmLatencyTest(Vault):
    def test_a_warm_answer_is_fast_over_a_few_thousand_notes(self) -> None:
        for i in range(3000):
            path = self.vault / "Bulk" / f"n{i // 100}" / f"Note {i}.md"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"---\nkey{i % 40}: v{i % 7}\ntags: [t{i % 25}]\n---\nbody #in{i % 30}\n", encoding="utf-8")
        properties.index_of(self.vault)
        for run in (lambda: properties.properties(self.vault), lambda: properties.property_values(self.vault, "tags"),
                    lambda: properties.links(self.vault, "note 12")):
            started = time.perf_counter()
            run()
            self.assertLess(time.perf_counter() - started, 0.1)


if __name__ == "__main__":
    unittest.main()
