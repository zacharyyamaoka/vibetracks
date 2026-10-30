"""``vt feedback mine`` (PEP 0020): his exact words, each row linked to that point, never the same moment twice, never a
guessed track. The classifier is a stand-in here, so every expectation is by hand; the real one is measured on a sample in
the PEP. The transcripts are synthetic, and hold what a real one holds: harness lines, a subagent, an SDK session.
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from vibetracks.core import mine
from vt_adapters.claude_code import said

from .test_core_records import REPO, TwoMachines

SID = "11111111-1111-4111-8111-111111111111"


def user(uuid: str, text, at: str = "2026-10-30T10:00:00.000Z", **extra) -> dict:
    return {"type": "user", "uuid": uuid, "timestamp": at, "sessionId": SID, "cwd": "/work/arm", "gitBranch": "main",
            "userType": "external", "entrypoint": "claude-desktop", "message": {"role": "user", "content": text}, **extra}


class WhoseWordsTest(unittest.TestCase):
    """Only what a person typed reaches the classifier."""

    def transcript(self, lines: list[dict]) -> str:
        fd, path = tempfile.mkstemp(suffix=".jsonl")
        self.addCleanup(os.unlink, path)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            for line in lines:
                handle.write(json.dumps(line) + "\n")
        return path

    def words(self, *lines: dict) -> list[str]:
        return [m["text"] for m in said.messages(self.transcript(list(lines)), 0, 2e10)]

    def test_a_person_s_message_stands(self) -> None:
        self.assertEqual(self.words(user("a", "The chart is too loud for me")), ["The chart is too loud for me"])

    def test_what_the_harness_says_is_not_him(self) -> None:
        for text in ("<task-notification>\n<task-id>x</task-id>", "Another Claude session sent a message: hi there",
                     "<command-name>/rate</command-name>", "Base directory for this skill: /x",
                     "<system-reminder>you are in a worktree, friend</system-reminder>"):
            with self.subTest(text):
                self.assertEqual(self.words(user("a", text)), [])

    def test_meta_sidechain_and_sdk_are_not_him(self) -> None:
        self.assertEqual(self.words(user("a", "long enough to read", isMeta=True), user("b", "long enough to read", isSidechain=True),
                                    user("c", "long enough to read", entrypoint="sdk-cli")), [])

    def test_a_tool_result_is_not_him(self) -> None:
        self.assertEqual(self.words(user("a", [{"type": "tool_result", "content": "a long tool output here"}])), [])

    def test_injected_blocks_go_and_his_words_stay(self) -> None:
        text = "<system-reminder>hello agent</system-reminder>\n\nThis page feels slow to me\n<pasted_content id=\"1\">log log log</pasted_content>"
        self.assertEqual(self.words(user("a", text)), ["This page feels slow to me"])

    def test_a_pasted_image_comes_with_the_message(self) -> None:
        got = list(said.messages(self.transcript([user("a", [{"type": "text", "text": "this looks broken here"},
                                                             {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AAAA"}}])]), 0, 2e10))
        self.assertEqual(got[0]["images"], [{"media_type": "image/png", "data": "AAAA"}])


class ExactWordsTest(unittest.TestCase):
    def test_a_quote_is_his_words_or_nothing(self) -> None:
        text = "I like it but\nthe  button is too low.\nMove it up."
        self.assertEqual(mine.exact_span(text, "the  button is too low."), "the  button is too low.")
        self.assertEqual(mine.exact_span(text, "I like it but the button"), "I like it but\nthe  button", "only white space differs")
        self.assertEqual(mine.exact_span(text, "I like it, but the button"), None, "a comma he did not type")
        self.assertEqual(mine.exact_span(text, "too low. Move it"), "too low.\nMove it", "his own line break is kept")
        self.assertEqual(mine.exact_span(text, "the button is low"), None)
        self.assertEqual(mine.exact_span(text, ""), None)

    def test_a_row_id_is_the_moment_and_the_words(self) -> None:
        self.assertEqual(mine.row_id("m", "a", "b"), mine.row_id("m", "a", "b"))
        self.assertNotEqual(mine.row_id("m", "a", "b"), mine.row_id("n", "a", "b"))
        self.assertRegex(mine.row_id("m", "a", ""), r"^fb-[0-9a-f]{8}$")


class Mining(TwoMachines):
    """A real machine and a real ``vt feedback mine``; the adapter is a stand-in with the modes the verb asks for."""

    def setUp(self) -> None:
        super().setUp()
        (self.ws.home / "messages.jsonl").write_text("", encoding="utf-8")
        adapter = self.base / "bin" / "vt-adapter-fake"
        adapter.write_text(textwrap.dedent(f"""\
            #!{sys.executable}
            import json, os, sys
            mode = sys.argv[1]
            home = os.environ["HOME"]
            if mode == "said":
                sys.stdout.write(open(home + "/messages.jsonl", encoding="utf-8").read())
            elif mode == "classify":
                ask = json.load(sys.stdin)["messages"]
                table = json.load(open(home + "/classified.json", encoding="utf-8"))
                print(json.dumps([{{**row, "n": m["n"]}} for m in ask for row in table.get(m["text"], [])]))
            elif mode == "poll":
                print(json.dumps({{"schema": "vt-adapter/1", "name": "fake", "ok": True, "sees_all": True, "open": [], "unsure": [], "session_env": "FAKE_SESSION_ID"}}))
            else:
                sys.exit(1)
            """), encoding="utf-8")
        adapter.chmod(adapter.stat().st_mode | stat.S_IEXEC)
        note = self.work / "tracks" / "arm.md"
        text = note.read_text(encoding="utf-8")
        self.assertIn("vibe-sessions:\n", text)
        note.write_text(text.replace("vibe-sessions:\n", "vibe-sessions:\n  cwds: [/work/arm]\n", 1), encoding="utf-8")
        self.table = {}

    def messages(self, *lines: dict) -> None:
        (self.ws.home / "messages.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
        (self.ws.home / "classified.json").write_text(json.dumps(self.table), encoding="utf-8")

    def said(self, message: str, text: str, cwd: str = "/work/arm", **extra) -> dict:
        return {"session": f"fake:{SID}", "message": message, "at": "2026-10-30T10:00:00Z", "cwd": cwd, "branch": "main", "title": None,
                "text": text, "images": [], **extra}

    def rows(self) -> dict:
        doc = json.loads(self.ws.ok("state", "--json"))
        return {x["id"]: x for x in (doc.get("issues") or {}).get("items", [])}

    def mine(self, *args: str) -> dict:
        return json.loads(self.ws.ok("feedback", "mine", "--json", "--since", "2026-10-01T00:00:00Z", *args))

    def test_a_dry_run_writes_nothing_at_all(self) -> None:
        self.table = {"The chart is too loud": [{"polarity": "negative", "observed": "The chart is too loud", "desired": ""}]}
        self.messages(self.said("m-1", "The chart is too loud"))
        before = sorted(p for p in self.ws.home.rglob("*") if p.is_file())
        report = self.mine("--dry-run")
        self.assertEqual([r["observed"] for r in report["rows"]], ["The chart is too loud"])
        self.assertEqual(report["rows"][0]["track"], "arm")
        self.assertEqual(sorted(p for p in self.ws.home.rglob("*") if p.is_file()), before)

    def test_his_exact_words_a_link_and_never_twice(self) -> None:
        self.table = {"The chart is too loud. Make it calm.": [{"polarity": "negative", "observed": "The chart is too loud.", "desired": "Make it calm."}]}
        self.messages(self.said("m-1", "The chart is too loud. Make it calm."))
        report = self.mine()
        self.assertEqual(len(report["rows"]), 1)
        self.ws.ok("tick")
        rows = self.rows()
        row = next(iter(rows.values()))
        self.assertEqual((row["track"], row["observed"], row["desired"]), ("arm", "The chart is too loud.", "Make it calm."))
        self.assertEqual(row["link"]["message"], "m-1")
        self.assertEqual(row["link"]["session"], f"fake:{SID}")
        self.assertEqual(row["link"]["join"], "cwd:/work/arm")
        self.assertEqual(row["reported"], "2026-10-30T10:00:00Z", "the row is dated when it was said")
        said_records = [r for r in self.ws.records(self.work) if r["type"] == "feedback"]
        self.assertEqual(said_records[0]["by"]["via"], "mine")
        again = self.mine()
        self.assertEqual((again["known"], again["rows"]), (1, []), "a re-run files nothing")
        self.ws.ok("tick")
        self.assertEqual(len(self.rows()), 1)

    def test_a_moment_a_person_withdrew_stays_withdrawn(self) -> None:
        self.table = {"The chart is too loud": [{"polarity": "negative", "observed": "The chart is too loud", "desired": ""}]}
        self.messages(self.said("m-1", "The chart is too loud"))
        self.mine()
        self.ws.ok("tick")
        rid = next(iter(self.rows()))
        self.ws.ok("feedback", "arm", "withdraw", rid)
        self.ws.ok("tick")
        self.assertEqual(self.mine()["rows"], [])

    def test_a_paraphrase_is_dropped_and_counted(self) -> None:
        self.table = {"The chart is too loud": [{"polarity": "negative", "observed": "The charts are noisy", "desired": ""}]}
        self.messages(self.said("m-1", "The chart is too loud"))
        report = self.mine()
        self.assertEqual((report["rows"], report["not_exact"]), ([], 1))

    def test_no_rule_no_guess_the_inbox(self) -> None:
        self.table = {"This other thing is broken": [{"polarity": "negative", "observed": "This other thing is broken", "desired": ""}]}
        self.messages(self.said("m-2", "This other thing is broken", cwd="/somewhere/else"))
        report = self.mine("--dry-run")
        self.assertEqual((report["rows"][0]["track"], report["rows"][0]["link"]["join"]), ("inbox", "inbox"))
        self.mine()
        self.ws.ok("tick")
        rows = self.rows()
        row = next(iter(rows.values()))
        self.assertEqual(row["track"], "inbox")
        self.ws.ok("feedback", "inbox", "move", row["id"], "--to", "arm")
        self.ws.ok("tick")
        moved = next(iter(self.rows().values()))
        self.assertEqual((moved["track"], moved["id"], moved["reported"], moved["observed"]),
                         ("arm", row["id"], row["reported"], "This other thing is broken"), "its words and its date move with it")

    def test_a_link_command_gives_the_row_its_place(self) -> None:
        self.table = {"The chart is too loud": [{"polarity": "negative", "observed": "The chart is too loud", "desired": ""}]}
        self.messages(self.said("m-1", "The chart is too loud"))
        tool = self.base / "link.py"
        tool.write_text("import json, sys\nask = json.loads(sys.stdin.read())\nprint(json.dumps({'ref': '[[chat#^' + ask['message'] + ']]', 'url': 'obsidian://open?x=' + str(ask['dry_run'])}))\n")
        report = self.mine("--dry-run", "--link-command", f"{sys.executable} {tool}")
        link = report["rows"][0]["link"]
        self.assertEqual((link["ref"], link["url"]), ("[[chat#^m-1]]", "obsidian://open?x=True"))

    def test_the_watermark_moves_only_on_a_real_run(self) -> None:
        self.table = {}
        self.messages(self.said("m-1", "Nothing to see here at all"))
        state = self.ws.home / ".vibetracks" / "mine.json"
        self.mine("--dry-run")
        self.assertFalse(state.exists())
        self.ws.ok("feedback", "mine", "--json")
        self.assertEqual(json.loads(state.read_text())["fake"], "2026-10-30T10:00:00Z")


class TranscriptLinkTest(unittest.TestCase):
    """tools/transcript_link.py over a synthetic vault: the note's own block link, written only when a row is filed."""

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="vt-link-")).resolve()
        self.vault = self.base / "brain"
        self.chats = self.vault / "Sources" / "Chats" / "Claude Code"
        self.chats.mkdir(parents=True)
        self.scripts = self.vault / "Settings" / "Scripts"
        self.scripts.mkdir(parents=True)
        (self.scripts / "obsidian-edit.py").write_text(textwrap.dedent("""\
            import pathlib, sys
            args = sys.argv[1:]
            path = pathlib.Path(__file__).parents[2] / args[args.index("--path") + 1]
            find, new = args[args.index("--find") + 1], args[args.index("--replace") + 1]
            text = path.read_text(encoding="utf-8")
            assert find in text
            path.write_text(text.replace(find, new), encoding="utf-8")
            """), encoding="utf-8")
        self.linkfor = self.base / "link-for"
        self.linkfor.write_text(f"#!{sys.executable}\nimport sys\nprint('[[' + sys.argv[1].rsplit('/', 1)[1][:-3] + '#' + sys.argv[sys.argv.index('--fragment') + 1] + ']]')\n", encoding="utf-8")
        self.linkfor.chmod(0o755)
        self.note = self.chats / "2026-10-30 — 11111111 (CHAT).md"
        self.note.write_text("---\nsession: x\n---\n\n**Zach:** The chart is too loud for me\n\n---\n\n**Claude:** ok\n", encoding="utf-8")

    def tearDown(self) -> None:
        import shutil
        shutil.rmtree(self.base, ignore_errors=True)

    def ask(self, quote: str, dry: bool) -> dict:
        done = subprocess.run([sys.executable, str(REPO / "tools" / "transcript_link.py"), "--vault", str(self.vault), "--link-for", str(self.linkfor)],
                              input=json.dumps({"session": f"claude-code:{SID}", "message": "m-1", "at": "x", "quote": quote, "dry_run": dry}),
                              capture_output=True, text=True, timeout=30, check=True)
        return json.loads(done.stdout)

    def test_a_dry_run_says_where_and_writes_nothing(self) -> None:
        before = self.note.read_bytes()
        got = self.ask("The chart is too loud", True)
        self.assertRegex(got["ref"], r"^\[\[2026-10-30 — 11111111 \(CHAT\)#\^vt-[0-9a-f]{8}\]\]$")
        self.assertIn("obsidian://open?vault=brain&file=Sources%2FChats%2FClaude%20Code%2F2026-10-30%20%E2%80%94%2011111111%20%28CHAT%29%23%5Evt-", got["url"])
        self.assertEqual(self.note.read_bytes(), before)

    def test_a_real_run_adds_the_block_id_once(self) -> None:
        first = self.ask("The chart is too loud", False)
        anchor = first["ref"].split("#^")[1].rstrip("]")
        self.assertIn(f"The chart is too loud for me ^{anchor}\n", self.note.read_text(encoding="utf-8"))
        second = self.ask("The chart is too loud", False)
        self.assertEqual(first, second)
        self.assertEqual(self.note.read_text(encoding="utf-8").count(f"^{anchor}"), 1)

    def test_words_not_in_the_note_give_no_link(self) -> None:
        self.assertEqual(self.ask("Something he never said", True), {})


class DisagreeingSignalsTest(unittest.TestCase):
    """PEP 0020's sample: a weak rule that the branch contradicts goes to the inbox, a decision stands."""

    def tracks(self) -> mine.Tracks:
        tracks = mine.Tracks.__new__(mine.Tracks)
        tracks.known = {"brain", "robotparts"}
        return tracks

    def test_a_cwd_the_branch_contradicts_is_the_inbox(self) -> None:
        track, how = self.tracks().checked(("brain", "cwd:/vault"), {"branch": "claude/robotparts-data-ui-1a73c8"})
        self.assertEqual(track, "inbox")
        self.assertIn("robotparts", how)

    def test_a_branch_rule_or_a_bind_stands(self) -> None:
        for how in ("branch:claude/robotparts-*", "bind:human:2026-10-30T10:00:00Z", "parent:x"):
            self.assertEqual(self.tracks().checked(("brain", how), {"branch": "claude/robotparts-x"})[0], "brain")

    def test_a_branch_naming_no_other_track_stands(self) -> None:
        self.assertEqual(self.tracks().checked(("brain", "cwd:/vault"), {"branch": "claude/clean-up"})[0], "brain")


class CliParserTest(unittest.TestCase):
    def test_the_defaults(self) -> None:
        args = mine.build_parser().parse_args([])
        self.assertEqual((args.dry_run, args.limit), (False, mine.DEFAULT_LIMIT))
        self.assertEqual(said.MODEL, "sonnet", "Sonnet, never Haiku (Zach, 2026-10-04)")


if __name__ == "__main__":
    unittest.main()
