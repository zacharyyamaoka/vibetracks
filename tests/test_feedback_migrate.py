"""PEP 0023: ``vt feedback migrate``: the rows the records hold, as notes. Over a throwaway machine; the notes are read back as text."""

from __future__ import annotations

import json
from pathlib import Path

from vibetracks.core import feedback_notes as fn, viewfiles

from .test_core_records import TwoMachines

PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000" "1f15c4890000000d49444154789c6360f8cf00000301010018dd8db00000000049454e44ae426082")


class Migrate(TwoMachines):
    def setUp(self) -> None:
        super().setUp()
        self.to = self.base / "vault" / "vibetracks" / "feedback"

    def record(self, kind: str, rid: str, by: dict | None = None, **fields) -> None:
        """A row as the older vt said it: a record, as they are in every space today."""

        line = {"schema": "vt-record/1", "id": f"rec-{rid}-{kind}-{len(fields)}-{sum(map(len, map(str, fields.values())))}", "ts": "2026-10-30T10:00:00Z",
                "host": self.ws.host, "type": "feedback", "track": "arm", "by": by or {"person": "owner@example.com", "via": "page"},
                "kind": kind, "target": {"kind": "issue", "id": rid}, **fields}
        folder = self.work / "records" / self.ws.host
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / "2026-10-30.jsonl").open("a", encoding="utf-8") as out:
            out.write(json.dumps(line, ensure_ascii=False) + "\n")

    def migrate(self, *more: str) -> dict:
        return json.loads(self.ws.ok("feedback", "migrate", "--to", str(self.to), "--json", *more))

    def text_of(self, rid: str) -> str:
        return next(p for p in self.to.glob("*.md") if f"id: {rid}\n" in p.read_text(encoding="utf-8")).read_text(encoding="utf-8")

    def seed(self) -> None:
        (self.work / "attachments").mkdir(exist_ok=True)
        (self.work / "attachments" / ("a" * 32 + ".png")).write_bytes(PNG)
        mine = {"person": "owner@example.com", "agent": "claude-code", "model": "claude-opus-5-5", "via": "mine"}
        self.record("filed", "fb-00000001", polarity="negative", observed="His own  exact\nwords", desired="", observed_media=["a" * 32 + ".png", "b" * 32 + ".png"])
        self.record("filed", "fb-00000002", by=mine, polarity="positive", observed="Love this", said_at="2026-10-29T08:00:00Z",
                    link={"kind": "transcript", "session": "claude-code:s", "message": "m-1", "ref": "[[Chat#^x]]"})
        self.record("filed", "fb-00000003", by={"person": "owner@example.com", "agent": "claude-code", "model": "claude-opus-5-5", "via": "cli"},
                    observed="The chart is hard to read for people", title="Chart hard to read")
        self.record("filed", "fb-00000004", polarity="negative", observed="Take this back")
        self.record("filed", "fb-00000004", withdrawn=True)

    def test_a_dry_run_counts_and_writes_nothing(self) -> None:
        self.seed()
        report = self.migrate("--dry-run")
        self.assertEqual((report["rows"], report["live"], report["withdrawn"], report["written"]), (4, 3, 1, 4))
        self.assertEqual(report["words"], {"exact": 3, "ai": 1})
        self.assertEqual((report["attachments"], report["attachments_missing"]), (1, ["b" * 32 + ".png"]))
        self.assertFalse(self.to.exists())
        self.assertNotIn("[feedback]\nfolder", (self.ws.home / ".vibetracks" / "config.toml").read_text(encoding="utf-8"))

    def test_words_stay_exact_and_each_row_says_who_truthfully(self) -> None:
        self.seed()
        self.migrate()
        typed = self.text_of("fb-00000001")
        self.assertIn("# Observed\n\nHis own  exact\nwords\n\n![[../attachments/" + "a" * 32 + ".png]]\n", typed)
        self.assertIn("from: Owner\nfiled_by: Owner\nwords: exact\ntracks:\n  - arm\n", typed)
        mined = self.text_of("fb-00000002")
        self.assertIn("from: Owner\nfiled_by: claude-code\nwords: exact\n", mined)
        self.assertIn('source: "[[Chat#^x]]"\nreacting_to: "claude-code:s#m-1"\n', mined)
        self.assertNotIn("model:", mined, "a mined record names the miner's model, not the session's: no claim is better than a wrong one")
        self.assertIn("added: 2026-10-29", mined, "dated when it was said")
        agent = self.text_of("fb-00000003")
        self.assertIn("filed_by: claude-code\nwords: ai\n", agent)
        self.assertIn("model: claude-opus-5-5\n", agent)
        self.assertIn("withdrawn: true\n", self.text_of("fb-00000004"))
        self.assertEqual((self.to.parent / "attachments" / ("a" * 32 + ".png")).read_bytes(), PNG)
        self.assertTrue(any(p.name.endswith(" Chart hard to read.md") for p in self.to.glob("*.md")), "a row's own title names its file")

    def test_it_is_safe_to_run_again_and_an_edited_note_stays(self) -> None:
        self.seed()
        self.migrate()
        path = next(p for p in self.to.glob("*.md") if "id: fb-00000001\n" in p.read_text(encoding="utf-8"))
        edited = path.read_text(encoding="utf-8").replace("# Why\n", "# Why\n\nBecause.\n")
        path.write_text(edited, encoding="utf-8")
        again = self.migrate()
        self.assertEqual((again["written"], again["already"]), (0, 4))
        self.assertEqual(path.read_text(encoding="utf-8"), edited)

    def test_the_config_names_the_folder_and_vt_state_reads_it(self) -> None:
        self.seed()
        self.migrate()
        self.assertIn(f'folder = "{self.to}"', (self.ws.home / ".vibetracks" / "config.toml").read_text(encoding="utf-8"))
        doc = json.loads(self.ws.ok("state", "--json"))
        rows = {x["id"]: x for x in doc["issues"]["items"]}
        self.assertEqual(sorted(rows), ["fb-00000001", "fb-00000002", "fb-00000003"])
        self.assertEqual([x["id"] for x in doc["issues"]["withdrawn"]], ["fb-00000004"])

    def test_an_old_view_file_gives_way_and_stays_beside_the_new_one(self) -> None:
        self.seed()
        views = self.work / "views"
        views.mkdir(exist_ok=True)
        (views / "feedback.base").write_text("views:\n  - { type: table, name: Mine }\n", encoding="utf-8")
        self.assertEqual(len(self.migrate()["views"]), 1)
        self.assertIn("Per day by track", (views / "feedback.base").read_text(encoding="utf-8"))
        self.assertIn("Mine", (views / "feedback-pre-0023.base").read_text(encoding="utf-8"))
        self.assertEqual(self.migrate()["views"], [], "once")
        # a file from after the notes is the person's, whatever presets it holds: the migration leaves it
        mine = viewfiles.default_text("feedback").replace("name: Table", "name: Mine")
        (views / "feedback.base").write_text(mine, encoding="utf-8")
        self.assertEqual(self.migrate()["views"], [])
        self.assertEqual((views / "feedback.base").read_text(encoding="utf-8"), mine)


class NoteName(TwoMachines):
    def test_a_note_written_by_vt_reads_back_the_same(self) -> None:
        added = self.ws.json("feedback", "arm", "add", "--observed", 'A "quoted": word/slash?', "--desired", "Not sure", "--tags", "ui,polish")
        path = Path(added["path"])
        self.assertNotRegex(path.name, r'[<>:"/\\|*?]')
        note = fn.read_note(path)
        self.assertEqual((note.sections["Observed"], note.sections["Desired"], note.tags), ('A "quoted": word/slash?', "Not sure", ["ui", "polish"]))
