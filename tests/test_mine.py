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
from unittest import mock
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


class SameWordsTest(unittest.TestCase):
    """The dedupe rule, as a table: case, white space and punctuation never make a moment new; other words do."""

    def earlier(self, observed: str = "", desired: str = "") -> mine.Earlier:
        pool = mine.Earlier()
        pool.add("fb-00000001", observed, desired)
        return pool

    def test_case_white_space_and_punctuation_only_is_the_same_moment(self) -> None:
        pool = self.earlier(observed="The Cad should be shown as a 3D preview not just a link:")
        for again in ("the cad should be shown as a 3d preview, not just a link!", "  The  CAD should\nbe shown as a 3D preview -- not just a link ",
                      "THE CAD SHOULD BE SHOWN AS A 3D PREVIEW NOT JUST A LINK"):
            self.assertEqual(pool.same(again, ""), "fb-00000001", again)

    def test_other_words_are_not(self) -> None:
        pool = self.earlier(observed="The Cad should be shown as a 3D preview not just a link:")
        for other in ("The Cad should be shown as a 3D model not just a link", "Show the part in 3D instead of a download link",
                      "The Cad should be shown as a 3D preview and a link"):
            self.assertIsNone(pool.same(other, ""), other)

    def test_either_box_and_both_together(self) -> None:
        both = self.earlier(observed="the price column is hidden on mobile", desired="show the price under the part name")
        self.assertEqual(both.same("the price column is hidden on mobile", ""), "fb-00000001", "observed alone")
        self.assertEqual(both.same("", "show the price under the part name"), "fb-00000001", "desired alone")
        self.assertEqual(both.same("The price column is hidden on mobile.", "Show the price under the part name!"), "fb-00000001")
        self.assertEqual(both.same("The price column is hidden on mobile. Show the price under the part name!", ""), "fb-00000001",
                         "the same words typed into one box")
        small = self.earlier(observed="too slow", desired="fix it now")
        self.assertEqual(small.same("Too slow, fix it now.", ""), "fb-00000001", "two short boxes make one claim together")
        self.assertIsNone(small.same("too slow", ""), "and neither alone is enough")
        only = self.earlier(desired="show the price under the part name")
        self.assertEqual(only.same("the price column is hidden on mobile", "show the price under the part name"), "fb-00000001",
                         "a longer row that holds the earlier one's words")

    def test_a_row_inside_a_longer_one_counts_both_ways_round(self) -> None:
        long_row = "The Cad should be shown as a 3D preview not just a link:"
        self.assertEqual(self.earlier(observed=long_row).same("not just a link", ""), "fb-00000001")
        self.assertEqual(self.earlier(observed="not just a link").same(long_row, ""), "fb-00000001")

    def test_a_short_fragment_is_never_enough(self) -> None:
        # WHY the floor is MIN_WORDS: "too slow" or "looks good" is said about a dozen different things; 4 words is the
        # shortest real fragment seen ("not just a link") that names one claim
        self.assertEqual(mine.MIN_WORDS, 4)
        for fragment in ("not a link", "too slow", "looks good"):
            self.assertIsNone(self.earlier(observed="The Cad should be shown as a 3D preview not just a link: too slow, looks good").same(fragment, ""), fragment)
            self.assertIsNone(self.earlier(observed=fragment).same(fragment, ""), "even the identical short words: two moments")
        self.assertEqual(self.earlier(observed="it is much too slow").same("It is much too slow.", ""), "fb-00000001")

    def test_whole_words_only(self) -> None:
        self.assertIsNone(self.earlier(observed="we cannot just a linked thing now").same("not just a link", ""))
        self.assertIsNone(self.earlier(observed="a notable just a linkage here").same("not just a link", ""))

    def test_empty_words_match_nothing(self) -> None:
        self.assertIsNone(self.earlier(observed="the price column is hidden on mobile").same("", ""))
        self.assertIsNone(self.earlier().same("the price column is hidden on mobile", ""))

    def test_a_row_found_earlier_in_the_run_is_in_the_pool(self) -> None:
        pool = mine.Earlier()
        self.assertIsNone(pool.same("the price column is hidden on mobile", ""))
        pool.add("fb-00000002", "the price column is hidden on mobile", "")
        self.assertEqual(pool.same("The price column is hidden on mobile.", ""), "fb-00000002")


class ClassifierPromptTest(unittest.TestCase):
    """The adapter's classify: told the tracks, asked to name one, never trusted to."""

    def test_the_prompt_lists_the_tracks_and_the_schema_has_a_track(self) -> None:
        seen = {}

        def run(command, **kw):
            seen["command"], seen["input"] = command, kw["input"]
            body = {"items": [{"n": 0, "polarity": "negative", "observed": "x", "desired": "", "track": "robotparts"}]}
            return subprocess.CompletedProcess(command, 0, stdout=json.dumps({"structured_output": body}), stderr="")

        tracks = [{"id": "robotparts", "title": "Robot Parts", "purpose": "The open parts library"}]
        got = said.classify([{"n": 0, "text": "the search box is off"}], tracks=tracks, run=run)
        self.assertEqual(got[0]["track"], "robotparts")
        self.assertIn("robotparts", seen["input"])
        self.assertIn("Robot Parts", seen["input"])
        self.assertIn("The open parts library", seen["input"])
        schema = json.loads(seen["command"][seen["command"].index("--json-schema") + 1])
        item = schema["properties"]["items"]["items"]
        self.assertIn("track", item["required"])
        self.assertIn("track", item["properties"])
        self.assertIn("track", said.SYSTEM)


#: What ``claude -p --output-format json`` printed, exit 1, when the account the hourly miner runs as had signed out
#: (2026-11-24 23:00 on): the error is the ``result``, far past the first 300 characters the classifier kept.
SIGNED_OUT = {
    "duration_api_ms": 0, "stop_reason": "stop_sequence", "session_id": "23dcdac6-efde-43e4-9697-cff39d095a95",
    "total_cost_usd": 0, "usage": {"output_tokens_details": {"thinking_tokens": 0}, "input_tokens": 0,
                                   "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0, "output_tokens": 0,
                                   "server_tool_use": {"web_search_requests": 0, "web_fetch_requests": 0},
                                   "service_tier": "standard"},
    "terminal_reason": "api_error", "fast_mode_state": "off", "is_error": True, "num_turns": 1, "subtype": "success",
    "api_error_status": None,
    "result": "Failed to authenticate: this login reached its time limit and cannot be renewed. Run `claude auth login` "
              "to sign in again, or use `claude setup-token` and set CLAUDE_CODE_OAUTH_TOKEN for unattended jobs",
    "type": "result", "duration_ms": 164,
}


class AccountFallbackTest(unittest.TestCase):
    """An account that refuses (its usage limit, a signed-out login) hands the classification to the next logged-in
    account. WHY (vt-feedback-mine.service, 2026-11-25 15:00 on): the hourly miner ran on one account, which hit its
    weekly limit ("You've hit your weekly limit · resets Dec 1"), and every run failed until the reset."""

    LIMITED = {"type": "result", "is_error": True, "result": "You've hit your weekly limit · resets Dec 1, 10am (America/Vancouver)"}
    BODY = {"items": [{"n": 0, "polarity": "negative", "observed": "x", "desired": "", "track": ""}]}

    def test_a_refusing_account_hands_over_to_the_next(self) -> None:
        used = []

        def run(command, **kw):
            used.append(kw["env"].get("CLAUDE_CONFIG_DIR"))
            if kw["env"].get("CLAUDE_CONFIG_DIR") == "/acct/a":
                return subprocess.CompletedProcess(command, 1, stdout=json.dumps(self.LIMITED), stderr="")
            return subprocess.CompletedProcess(command, 0, stdout=json.dumps({"structured_output": self.BODY}), stderr="")

        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": "/acct/a", "VT_CLAUDE_ACCOUNTS": os.pathsep.join(["/acct/a", "/acct/b"])}):
            got = said.classify([{"n": 0, "text": "the search box is off"}], run=run)
        self.assertEqual(got[0]["polarity"], "negative")
        self.assertEqual(used, ["/acct/a", "/acct/b"])

    def test_when_every_account_refuses_it_says_each_and_fails(self) -> None:
        def run(command, **kw):
            return subprocess.CompletedProcess(command, 1, stdout=json.dumps(self.LIMITED), stderr="")

        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": "/acct/a", "VT_CLAUDE_ACCOUNTS": os.pathsep.join(["/acct/a", "/acct/b"])}):
            with self.assertRaises(RuntimeError) as caught:
                said.classify([{"n": 0, "text": "the search box is off"}], run=run)
        self.assertIn("claude -p exit 1: You've hit your weekly limit", str(caught.exception))
        self.assertIn("/acct/b", str(caught.exception))

    def test_any_other_error_is_not_retried(self) -> None:
        used = []

        def run(command, **kw):
            used.append(kw["env"].get("CLAUDE_CONFIG_DIR"))
            return subprocess.CompletedProcess(command, 1, stdout="", stderr="model not found")

        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": "/acct/a", "VT_CLAUDE_ACCOUNTS": os.pathsep.join(["/acct/a", "/acct/b"])}):
            with self.assertRaises(RuntimeError):
                said.classify([{"n": 0, "text": "the search box is off"}], run=run)
        self.assertEqual(used, ["/acct/a"])


class ClassifierErrorTest(unittest.TestCase):
    """A failed classification says why, in claude's own words (vt-feedback-mine.service, 2026-11-25: it failed every
    hour and its journal never said why)."""

    def test_a_failed_claude_call_raises_with_claudes_own_error(self) -> None:
        def run(command, **kw):
            return subprocess.CompletedProcess(command, 1, stdout=json.dumps(SIGNED_OUT), stderr="")

        with self.assertRaises(RuntimeError) as caught:
            said.classify([{"n": 0, "text": "the search box is off"}], run=run)
        self.assertIn("Failed to authenticate: this login reached its time limit", str(caught.exception))
        self.assertIn("claude auth login", str(caught.exception))

    def test_an_error_answer_with_exit_0_is_an_error_too(self) -> None:
        def run(command, **kw):
            return subprocess.CompletedProcess(command, 0, stdout=json.dumps(SIGNED_OUT), stderr="")

        with self.assertRaises(RuntimeError) as caught:
            said.classify([{"n": 0, "text": "the search box is off"}], run=run)
        self.assertIn("Failed to authenticate", str(caught.exception))

    @unittest.skipIf(os.name == "nt", "the stand-in claude is a POSIX script")
    def test_every_adapter_says_the_error_in_one_line_and_exits_1(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            claude = Path(tmp) / "claude"
            claude.write_text(f"#!{sys.executable}\nimport json, sys\nsys.stdin.read()\n"
                              f"print(json.dumps({SIGNED_OUT!r}))\nsys.exit(1)\n", encoding="utf-8")
            claude.chmod(claude.stat().st_mode | stat.S_IEXEC)
            env = {**os.environ, "PATH": f"{tmp}{os.pathsep}{os.environ.get('PATH', '')}", "PYTHONPATH": str(REPO)}
            ask = json.dumps({"messages": [{"n": 0, "text": "the search box is off"}], "tracks": []})
            for module, name in (("claude_code", "vt-adapter-claude-code"), ("codex", "vt-adapter-codex"),
                                 ("notes", "vt-adapter-notes")):
                with self.subTest(adapter=name):
                    done = subprocess.run([sys.executable, "-m", f"vt_adapters.{module}", "classify"], input=ask,
                                          env=env, capture_output=True, text=True, timeout=60, cwd=str(REPO))
                    self.assertEqual(done.returncode, 1, done.stderr)
                    self.assertEqual(done.stdout, "")
                    self.assertNotIn("Traceback", done.stderr)
                    self.assertIn(f"{name} classify: claude -p exit 1: Failed to authenticate", done.stderr)


class AdapterNamedOnceTest(unittest.TestCase):
    @unittest.skipIf(os.name == "nt", "the stand-in adapter is a POSIX script")
    def test_an_adapter_that_names_itself_is_named_once(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "vt-adapter-x"
            exe.write_text(f"#!{sys.executable}\nimport sys\nprint('vt-adapter-x classify: claude -p exit 1: no', "
                           "file=sys.stderr)\nsys.exit(1)\n", encoding="utf-8")
            exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
            with self.assertRaises(mine.records.VerbError) as caught:
                mine._adapter(exe, "classify", stdin="{}")
        self.assertEqual(str(caught.exception), "vt-adapter-x classify: claude -p exit 1: no")


class AdapterErrorTailTest(unittest.TestCase):
    """The miner names an adapter's failure by the end of what it said: a traceback's error is its last line."""

    def test_a_short_error_is_kept_whole(self) -> None:
        self.assertEqual(mine.adapter_said("  not logged in \n"), "not logged in")

    def test_a_long_traceback_keeps_its_last_line_and_stays_bounded(self) -> None:
        frames = "".join(f'  File "/x/{i}.py", line {i}, in f{i}\n    return f{i + 1}()\n' for i in range(200))
        text = "Traceback (most recent call last):\n" + frames + "RuntimeError: claude -p exit 1: Failed to authenticate"
        kept = mine.adapter_said(text)
        self.assertTrue(kept.endswith("RuntimeError: claude -p exit 1: Failed to authenticate"), kept[-200:])
        self.assertLessEqual(len(kept), mine.ADAPTER_SAID_MAX + 2)
        self.assertTrue(kept.startswith("…\n"), "says it was cut")
        self.assertIn(kept[2:].split("\n")[0], text.split("\n"), "cut at a line's start")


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
                if os.path.exists(home + "/classify-fails"):
                    sys.stderr.write("claude -p exit 1: not logged in")
                    sys.exit(1)
                if os.path.exists(home + "/classify-traceback"):
                    sys.stderr.write("Traceback (most recent call last):\\n" + "".join(
                        f'  File "/x/{{i}}.py", line {{i}}, in f{{i}}\\n    return f{{i + 1}}()\\n' for i in range(40))
                        + "RuntimeError: claude -p exit 1: Failed to authenticate: this login reached its time limit\\n")
                    sys.exit(1)
                body = json.load(sys.stdin)
                open(os.path.dirname(home) + "/classify-in.json", "w", encoding="utf-8").write(json.dumps(body))
                ask = body["messages"]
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
        self.assertEqual(row["reacting_to"], f"fake:{SID}#m-1")
        self.assertEqual(report["rows"][0]["link"]["join"], "cwd:/work/arm")
        self.assertEqual(row["words"], "exact")
        self.assertEqual(row["reported"], "2026-10-30T10:00:00Z", "the row is dated when it was said")
        self.assertEqual([r for r in self.ws.records(self.work) if r["type"] == "feedback"], [], "the note is the row: no record")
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

    def test_no_rule_no_guess_an_untagged_row_is_just_a_row(self) -> None:
        self.table = {"This other thing is broken": [{"polarity": "negative", "observed": "This other thing is broken", "desired": ""}]}
        self.messages(self.said("m-2", "This other thing is broken", cwd="/somewhere/else"))
        report = self.mine("--dry-run")
        self.assertEqual((report["rows"][0]["track"], report["rows"][0]["link"]["join"]), (None, "no rule"))
        self.mine()
        self.ws.ok("tick")
        row = next(iter(self.rows().values()))
        self.assertEqual((row["track"], row["tracks"]), (None, []))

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

    # --- the same words, pasted again (dedupe) -------------------------------------------------------------------

    CAD = "The Cad should be shown as a 3D preview not just a link:"

    def found(self, text: str, track: str | None = None, **box) -> dict:
        row = {"polarity": "negative", "observed": text, "desired": "", **box}
        return {**row, **({"track": track} if track is not None else {})}

    def hand(self, track: str, **words: str) -> str:
        """A row filed by hand, as `vt feedback <track> add` does it; returns its id."""

        out = self.ws.ok("feedback", track, "add", *[a for k, v in words.items() for a in (f"--{k}", v)])
        self.ws.ok("tick")
        return next(i for i in self.rows() if i in out)

    def test_words_already_filed_by_hand_are_a_duplicate_not_a_row(self) -> None:
        self.hand("arm", observed="the CAD should be shown as a 3D preview, not just a link!")
        self.table = {self.CAD: [self.found(self.CAD)]}
        self.messages(self.said("m-1", self.CAD))
        for flags in (("--dry-run",), ()):
            with self.subTest(flags):
                report = self.mine(*flags)
                self.assertEqual((report["rows"], report["duplicates"], report["not_exact"]), ([], 1, 0))
        self.ws.ok("tick")
        self.assertEqual(len(self.rows()), 1, "nothing was filed")

    def test_a_withdrawn_row_and_a_row_on_another_track_still_count(self) -> None:
        self.ws.ok("new", "work", "robotparts", "--title", "Robot Parts", "--goal", "A parts catalog")
        gone = self.hand("arm", observed="the filter column hides the price when narrow")
        self.ws.ok("feedback", "arm", "withdraw", gone)
        self.hand("robotparts", desired="search should sit centred above the results grid")
        self.ws.ok("tick")
        one, two = "the filter column hides the price when narrow", "Search should sit centred above the results grid."
        self.table = {one: [self.found(one)], two: [self.found("", desired=two)]}
        self.messages(self.said("m-1", one), self.said("m-2", two))
        report = self.mine("--dry-run")
        self.assertEqual((report["rows"], report["duplicates"]), ([], 2))

    def test_the_same_words_found_in_two_sessions_are_one_row(self) -> None:
        pasted = f"Look at this: {self.CAD}"
        self.table = {self.CAD: [self.found(self.CAD)], pasted: [self.found(self.CAD)]}
        self.messages(self.said("m-1", self.CAD), self.said("m-2", pasted, session="fake:other"))
        report = self.mine("--dry-run")
        self.assertEqual((len(report["rows"]), report["duplicates"]), (1, 1))
        self.assertEqual(report["rows"][0]["link"]["message"], "m-1", "the first one said keeps it")
        self.ws.ok("tick")
        self.assertEqual(len(self.rows()), 0, "the dry run filed nothing")
        report = self.mine()
        self.assertEqual((len(report["rows"]), report["duplicates"]), (1, 1))

    def test_the_same_idea_in_other_words_is_a_real_repeat_and_is_filed(self) -> None:
        self.hand("arm", observed="the CAD should be shown as a 3D preview, not just a link!")
        said_again = "Show a rotatable 3D model of the part right there instead of a download link"
        self.table = {said_again: [self.found(said_again)]}
        self.messages(self.said("m-1", said_again))
        report = self.mine("--dry-run")
        self.assertEqual((len(report["rows"]), report["duplicates"]), (1, 0))

    def test_a_duplicate_names_the_row_it_matched(self) -> None:
        rid = self.hand("arm", observed="the CAD should be shown as a 3D preview, not just a link!")
        self.table = {self.CAD: [self.found(self.CAD)]}
        self.messages(self.said("m-1", self.CAD))
        report = self.mine("--dry-run")
        self.assertEqual(report["duplicate_rows"], [{"message": "m-1", "of": rid, "words": self.CAD}])

    # --- the content decides the track -----------------------------------------------------------------------------

    def parts_track(self) -> None:
        self.ws.ok("new", "work", "robotparts", "--title", "Robot Parts", "--goal", "A parts catalog")
        note = self.work / "tracks" / "robotparts.md"
        note.write_text(note.read_text(encoding="utf-8").replace("# Robot Parts", "# Robot Parts\n\nThe open parts library, a McMaster-style catalog.\nSecond line."), encoding="utf-8")

    def test_the_classifier_is_told_the_tracks(self) -> None:
        self.parts_track()
        self.table = {}
        self.messages(self.said("m-1", "Nothing to see here at all"))
        self.mine("--dry-run")
        asked = json.loads((self.base / "classify-in.json").read_text(encoding="utf-8"))
        tracks = {t["id"]: t for t in asked["tracks"]}
        self.assertEqual(tracks["robotparts"], {"id": "robotparts", "title": "Robot Parts", "purpose": "The open parts library, a McMaster-style catalog."})
        self.assertEqual(tracks["arm"]["title"], "Arm tracking")
        self.assertEqual(tracks["arm"]["purpose"], "Pick one object", "no prose in the note: its goal")
        self.assertNotIn("inbox", tracks)

    def test_the_track_the_feedback_is_about_beats_the_chat_it_was_said_in(self) -> None:
        self.parts_track()
        text = "The search box on the parts page should be centred"
        self.table = {text: [self.found(text, track="robotparts")]}
        self.messages(self.said("m-1", text, cwd="/work/arm"))
        row = self.mine("--dry-run")["rows"][0]
        self.assertEqual((row["track"], row["link"]["join"]), ("robotparts", "classifier:robotparts"))
        self.mine()
        self.ws.ok("tick")
        self.assertEqual(next(iter(self.rows().values()))["track"], "robotparts")

    def test_a_track_that_does_not_exist_is_never_accepted(self) -> None:
        text = "The search box on the parts page should be centred"
        for named in ("robot-parts", "../arm", "Arm", "nope"):
            with self.subTest(named):
                self.table = {text: [self.found(text, track=named)]}
                self.messages(self.said("m-1", text, cwd="/work/arm"))
                row = self.mine("--dry-run")["rows"][0]
                self.assertEqual((row["track"], row["link"]["join"]), ("arm", "cwd:/work/arm"), "the session rule")
        self.table = {text: [self.found(text, track="nope")]}
        self.messages(self.said("m-1", text, cwd="/somewhere/else"))
        row = self.mine("--dry-run")["rows"][0]
        self.assertEqual((row["track"], row["link"]["join"]), (None, "no rule"))

    def test_no_track_named_falls_back_to_the_session_rule_then_to_none(self) -> None:
        text = "The search box on the parts page should be centred"
        for answer in (self.found(text, track=""), self.found(text)):
            self.table = {text: [answer]}
            self.messages(self.said("m-1", text, cwd="/work/arm"))
            self.assertEqual(self.mine("--dry-run")["rows"][0]["track"], "arm")
            self.messages(self.said("m-1", text, cwd="/somewhere/else"))
            self.assertIsNone(self.mine("--dry-run")["rows"][0]["track"])

    # --- the watermark -------------------------------------------------------------------------------------------

    def test_a_failed_classifier_call_leaves_the_watermark_and_nothing_is_lost(self) -> None:
        state = self.ws.home / ".vibetracks" / "mine.json"
        text = "The chart is too loud for me"
        self.table = {text: [self.found(text)]}
        self.messages(self.said("m-0", "Nothing to see here at all", at="2026-10-30T09:00:00Z"))
        self.ws.ok("feedback", "mine", "--json")
        before = state.read_bytes()
        self.messages(self.said("m-1", text, at="2026-10-30T11:00:00Z"))
        (self.ws.home / "classify-fails").write_text("", encoding="utf-8")
        done = self.ws.vt("feedback", "mine", "--json")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("not logged in", done.stderr)
        self.assertEqual(state.read_bytes(), before, "the watermark did not move")
        (self.ws.home / "classify-fails").unlink()
        report = json.loads(self.ws.ok("feedback", "mine", "--json"))
        self.assertEqual([r["observed"] for r in report["rows"]], [text], "the next run still sees it")

    def test_a_failed_adapter_is_named_by_its_error_line_however_long_its_traceback(self) -> None:
        text = "The chart is too loud for me"
        self.table = {text: [self.found(text)]}
        self.messages(self.said("m-1", text, at="2026-10-30T11:00:00Z"))
        (self.ws.home / "classify-traceback").write_text("", encoding="utf-8")
        done = self.ws.vt("feedback", "mine", "--json")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("RuntimeError: claude -p exit 1: Failed to authenticate: this login reached its time limit",
                      done.stderr)
        self.assertLess(len(done.stderr), mine.ADAPTER_SAID_MAX + 400, "bounded, not the whole traceback")

    def test_the_default_start_is_the_watermark_and_since_overrides_it(self) -> None:
        self.table = {}
        self.messages(self.said("m-1", "Nothing to see here at all", at="2026-10-30T09:00:00Z"))
        self.ws.ok("feedback", "mine", "--json", "--since", "2026-10-01T00:00:00Z")
        report = json.loads(self.ws.ok("feedback", "mine", "--json"))
        self.assertEqual(report["agents"]["fake"]["since"], "2026-10-30T09:00:00Z")
        report = json.loads(self.ws.ok("feedback", "mine", "--json", "--since", "2026-10-02T00:00:00Z"))
        self.assertEqual(report["agents"]["fake"]["since"], "2026-10-02T00:00:00Z")

    def test_an_older_window_never_moves_the_watermark_back(self) -> None:
        state = self.ws.home / ".vibetracks" / "mine.json"
        self.table = {}
        self.messages(self.said("m-2", "Nothing to see here at all", at="2026-10-30T12:00:00Z"))
        self.ws.ok("feedback", "mine", "--json")
        self.messages(self.said("m-1", "Nothing to see here either", at="2026-10-30T09:00:00Z"))
        self.ws.ok("feedback", "mine", "--json", "--since", "2026-10-01T00:00:00Z", "--until", "2026-10-30T10:00:00Z")
        self.assertEqual(json.loads(state.read_text())["fake"], "2026-10-30T12:00:00Z")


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

    def test_a_cwd_the_branch_contradicts_is_no_track(self) -> None:
        track, how = self.tracks().checked(("brain", "cwd:/vault"), {"branch": "claude/robotparts-data-ui-1a73c8"})
        self.assertIsNone(track)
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
