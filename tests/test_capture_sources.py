"""Every place Zach's words are written, in one register (PEP 0020, Zach 2026-10-31: "All feedback I every give should now
be captured"): Codex's ``said`` and the notes adapter, run for real over fixture homes and a fixture vault, with ``claude``
a stand-in on PATH. Everything here is synthetic and holds what the real files hold: what the harness injects into a Codex
message, the callouts and pastes in a daily note, a Plaud transcript with and without his name.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from vibetracks.core import ingest, schema
from vt_adapters.claude_code import said as claude_said
from vt_adapters.codex import said as codex_said
from vt_adapters.notes import said as notes_said

from .test_core_records import REPO, TwoMachines, _clean_env

THREAD = "01a19176-7478-7b53-ae24-3443c2283a79"
DAILY = "Sources/Daily Notes/Daily Note - Oct 31 2026.md"
PLAUD = "Sources/Voice Notes/Plaud"
T0 = "2026-10-31T00:00:00Z"
FAR = "2030-01-01T00:00:00Z"

#: A stand-in for the logged-in ``claude`` CLI: every message's text in ``$HOME/claude-table.json`` answers as the table says.
FAKE_CLAUDE = textwrap.dedent(f"""\
    #!{sys.executable}
    import json, os, re, sys
    prompt = sys.stdin.read()
    table = json.load(open(os.environ["HOME"] + "/claude-table.json", encoding="utf-8"))
    items = []
    for n, text in re.findall(r"<message n=(\\d+)>\\n(.*?)\\n</message>", prompt, re.S):
        for row in table.get(text, []):
            items.append({{"n": int(n), "polarity": "negative", "observed": "", "desired": "", "track": "", **row}})
    print(json.dumps({{"structured_output": {{"items": items}}}}))
    """)


def meta(thread: str = THREAD, originator: str = "Codex Desktop", source="vscode", **extra) -> dict:
    return {"timestamp": "2026-10-31T09:00:00.000Z", "type": "session_meta",
            "payload": {"id": thread, "session_id": thread, "timestamp": "2026-10-31T09:00:00.000Z", "cwd": "/work/arm",
                        "originator": originator, "source": source, "thread_source": "user",
                        "git": {"branch": "main"}, **extra}}


def said_line(*blocks, at: str = "2026-10-31T10:00:00.000Z") -> dict:
    content = [b if isinstance(b, dict) else {"type": "input_text", "text": b} for b in blocks]
    return {"timestamp": at, "type": "response_item", "payload": {"type": "message", "role": "user", "content": content}}


class CodexHome(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="vt-codex-said-")).resolve()
        self.addCleanup(shutil.rmtree, self.home, True)
        self.count = 0

    def rollout(self, *lines: dict) -> Path:
        self.count += 1
        path = self.home / "sessions" / "2026" / "10" / "31" / f"rollout-2026-10-31T09-00-0{self.count}-{THREAD}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
        return path

    def said(self, limit: int | None = None) -> list[dict]:
        return codex_said.said([self.home], codex_said.parse_ts("2026-01-01T00:00:00Z"), codex_said.parse_ts(FAR), limit)

    def words(self) -> list[str]:
        return [m["text"] for m in self.said()]


class CodexWhoseWordsTest(CodexHome):
    """The same rule as Claude's: only what a person typed reaches the classifier."""

    def test_the_shape_is_claude_s(self) -> None:
        self.rollout(meta(), said_line("these all suck, make 20 more"))
        (self.home / "session_index.jsonl").write_text(json.dumps({"id": THREAD, "thread_name": "Logo ideas"}) + "\n", encoding="utf-8")
        got = self.said()
        self.assertEqual(len(got), 1)
        self.assertEqual({k: got[0][k] for k in ("session", "at", "cwd", "branch", "text", "images", "title")},
                         {"session": f"codex:{THREAD}", "at": "2026-10-31T10:00:00.000Z", "cwd": "/work/arm", "branch": "main",
                          "text": "these all suck, make 20 more", "images": [], "title": "Logo ideas"})
        self.assertRegex(got[0]["message"], r"^[0-9a-f]{16}$")

    def test_what_codex_injects_is_not_him_and_his_block_stays(self) -> None:
        injected = ("<environment_context>\n  <cwd>/x</cwd>\n</environment_context>", "# AGENTS.md instructions\n\n<INSTRUCTIONS>\nyou are",
                    "<recommended_plugins>\nHere is a list", "<skill>\n<name>merge-ready</name>", "<heartbeat>\n<automation_id>m",
                    "<in-app-browser-context source=x>", "# Files mentioned by the user:\n\n## a.png: /tmp/a.png",
                    "# Files pasted by the user:\n\n## a", "<image name=[Image #1] path=\"/tmp/a.png\">", "</image>",
                    "<subagent_notification>\n{\"agent\": 1}", "<task-notification>\n<task-id>x", "<codex_internal_context source=x>",
                    "<system-reminder>be nice</system-reminder>", "[external unsupported block: x]")
        self.rollout(meta(), said_line(*injected))
        self.assertEqual(self.words(), [])
        self.rollout(meta(), said_line(*injected, "[Image #1] the sidebar is too wide for me"))
        self.assertEqual(self.words(), ["the sidebar is too wide for me"])

    def test_a_pasted_image_comes_with_the_message(self) -> None:
        self.rollout(meta(), said_line({"type": "input_image", "image_url": "data:image/png;base64,AAAA"}, "this looks broken here"))
        self.assertEqual(self.said()[0]["images"], [{"media_type": "image/png", "data": "AAAA"}])

    def test_a_session_a_program_started_is_not_him(self) -> None:
        his = said_line("the sidebar is too wide for me")
        for head in (meta(originator="codex_exec", source="exec"), meta(originator="Claude Code"), meta(originator="obsidian-vibe-kanban"),
                     meta(source={"subagent": {"thread_spawn": {"parent_thread_id": "p"}}}), meta(thread_source="guardian_review")):
            with self.subTest(head["payload"]["originator"], source=str(head["payload"]["source"])[:9]):
                shutil.rmtree(self.home / "sessions", ignore_errors=True)
                self.rollout(head, his)
                self.assertEqual(self.words(), [])

    def test_a_turn_another_agent_started_is_not_him(self) -> None:
        self.rollout(meta(), {"timestamp": "2026-10-31T10:00:00.000Z", "type": "event_msg", "payload": {"type": "task_started", "turn_id": "t1"}},
                     {"timestamp": "2026-10-31T10:00:00.100Z", "type": "inter_agent_communication_metadata", "payload": {"trigger_turn": True}},
                     said_line("an agent wrote this to the thread", at="2026-10-31T10:00:00.200Z"),
                     {"timestamp": "2026-10-31T10:01:00.000Z", "type": "event_msg", "payload": {"type": "task_started", "turn_id": "t2"}},
                     said_line("and this one is really Zach", at="2026-10-31T10:01:00.100Z"))
        self.assertEqual(self.words(), ["and this one is really Zach"])

    def test_a_fork_copies_its_lines_and_a_message_is_printed_once(self) -> None:
        self.rollout(meta(), said_line("the sidebar is too wide for me"))
        self.rollout(meta(thread="01a19176-c1ac-78d2-bbac-ac80b1b8725a"), said_line("the sidebar is too wide for me"))
        self.assertEqual(len(self.said()), 1)

    def test_a_window_and_a_limit_the_newest(self) -> None:
        self.rollout(meta(), said_line("the first thing I said", at="2026-10-31T10:00:00.000Z"),
                     said_line("the second thing I said", at="2026-10-31T11:00:00.000Z"))
        self.assertEqual([m["text"] for m in self.said(1)], ["the second thing I said"])
        window = codex_said.said([self.home], codex_said.parse_ts("2026-10-31T10:30:00Z"), codex_said.parse_ts(FAR))
        self.assertEqual([m["text"] for m in window], ["the second thing I said"])

    def test_a_rollout_older_than_the_window_is_not_opened(self) -> None:
        path = self.rollout(meta(), said_line("the sidebar is too wide for me"))
        os.utime(path, (1_000_000, 1_000_000))
        self.assertEqual(self.words(), [])


class AdapterRun(unittest.TestCase):
    """Runs an adapter the way the core does: ``python -m``, in a clean environment."""

    module = "vt_adapters.notes"

    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="vt-capture-")).resolve()
        self.addCleanup(shutil.rmtree, self.base, True)
        (self.base / "bin").mkdir()
        claude = self.base / "bin" / "claude"
        claude.write_text(FAKE_CLAUDE, encoding="utf-8")
        claude.chmod(0o755)
        self.vt_home = self.base / ".vibetracks"
        self.vt_home.mkdir()
        self.env = {**_clean_env(), "HOME": str(self.base), "VT_HOME": str(self.vt_home), "PYTHONPATH": str(REPO),
                    "PATH": f"{self.base / 'bin'}{os.pathsep}/usr/bin{os.pathsep}/bin", "PYTHONDONTWRITEBYTECODE": "1"}

    def run_mode(self, *args: str, stdin: str | None = None, check: bool = True) -> subprocess.CompletedProcess:
        done = subprocess.run([sys.executable, "-m", self.module, *args], capture_output=True, text=True, env=self.env,
                              cwd=str(self.base), input=stdin, timeout=60)
        if check and done.returncode != 0:
            raise AssertionError(f"{args}: exit {done.returncode}\n{done.stdout}\n{done.stderr}")
        return done

    def classified(self, table: dict, text: str) -> list[dict]:
        (self.base / "claude-table.json").write_text(json.dumps(table), encoding="utf-8")
        ask = json.dumps({"messages": [{"n": 3, "text": text}], "tracks": [{"id": "arm", "title": "Arm"}]})
        return json.loads(self.run_mode("classify", stdin=ask).stdout)


class CodexCliTest(AdapterRun):
    module = "vt_adapters.codex"

    def test_said_and_classify_are_modes(self) -> None:
        path = self.base / "codex" / "sessions" / "2026" / "10" / "31" / f"rollout-x-{THREAD}.jsonl"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(meta()) + "\n" + json.dumps(said_line("the sidebar is too wide for me")) + "\n", encoding="utf-8")
        out = self.run_mode("said", "--codex-home", str(self.base / "codex"), "--since", T0, "--limit", "5").stdout
        self.assertEqual([json.loads(line)["text"] for line in out.splitlines()], ["the sidebar is too wide for me"])
        got = self.classified({"the sidebar is too wide for me": [{"observed": "too wide"}]}, "the sidebar is too wide for me")
        self.assertEqual([(g["n"], g["observed"]) for g in got], [(3, "too wide")])

    def test_it_borrows_claude_s_classifier_and_rule_rather_than_a_copy(self) -> None:
        self.assertIs(codex_said.classify, claude_said.classify)
        self.assertIs(notes_said.classify, claude_said.classify)
        self.assertIs(codex_said.person_words, claude_said.person_words)


HIS = "The bins on the home page are too small to read"
NOTE = f"""---
date created: 2026-10-31T08:02:47
familiarity: Created by Me
---

# Morning Thoughts

{HIS}

![[Pasted image 20261031160351.png]]

> [!ai]- Thoughts: your doubt about direction is right
> The model wrote this whole callout for him

> A plain blockquote he pasted from a reply

```python
print("code he pasted into the note")
```

| column | table pasted |
|---|---|

## Status: tonight's | list

- The first bullet on its own line
\t- with a child he added under it
- The second bullet on its own line

%% a comment he left for himself only %%

Hi. ^block-1a

Yes I mean this is the simplest app I can imagine lol! ^vt-12ab34cd

----

[[C - Design as Search]]

https://example.com/a/page/worth/keeping
"""


class WhoseWordsInANoteTest(unittest.TestCase):
    def words(self, text: str) -> list[str]:
        return [p.text for p in notes_said.paragraphs(text)]

    def test_only_what_he_typed_and_each_under_its_heading(self) -> None:
        got = [(p.text, p.heading) for p in notes_said.paragraphs(NOTE)]
        self.assertEqual(got, [(HIS, "Morning Thoughts"),
                               ("- The first bullet on its own line\n\t- with a child he added under it", "Status: tonight's | list"),
                               ("- The second bullet on its own line", "Status: tonight's | list"),
                               ("Yes I mean this is the simplest app I can imagine lol!", "Status: tonight's | list")])

    def test_a_block_id_a_row_added_later_changes_nothing(self) -> None:
        self.assertEqual(self.words("Yes I mean this is the simplest app ^vt-12ab34cd\n"), self.words("Yes I mean this is the simplest app\n"))

    def test_an_image_beside_his_words_goes_and_the_words_stay(self) -> None:
        self.assertEqual(self.words("![[a.png]] look at how this is cut off\n"), ["look at how this is cut off"])

    def test_a_note_an_ai_made_gives_nothing(self) -> None:
        for mark in ("Created by AI", "AI Generated", "AI-generated, needs your review", "Stub (AI-created)", "Created with Claude",
                     "\n  - Created by AI"):
            with self.subTest(mark):
                self.assertTrue(notes_said.made_by_ai(f"---\nfamiliarity: {mark}\n---\n\nThe bins are too small to read\n"))
        for mark in ("Created by Me", "Raw", ""):
            with self.subTest(mark):
                self.assertFalse(notes_said.made_by_ai(f"---\nfamiliarity: {mark}\n---\n\nThe bins are too small to read\n"))
        self.assertFalse(notes_said.made_by_ai("The bins are too small to read\n"))

    def test_a_voice_transcript_only_his_turns(self) -> None:
        text = ("---\nsource: plaud\n---\n\n# Walk\n\n## Summary\nZach: a summary line that quotes him\n\n## Transcript\n"
                "Zach: The arm is too slow on the second pick\nSpeaker 2: I think that sounds right to me\n"
                "Zach: And the gripper drops things\n")
        self.assertEqual([(p.text, p.heading) for p in notes_said.voice_paragraphs(text, ["Zach"])],
                         [("The arm is too slow on the second pick", "Transcript"), ("And the gripper drops things", "Transcript")])

    def test_a_voice_transcript_with_no_name_is_nobody_s(self) -> None:
        self.assertIsNone(notes_said.voice_paragraphs("## Transcript\nSpeaker 1: The arm is too slow\nSpeaker 2: Yes it is\n", ["Zach"]))


class VaultRun(AdapterRun):
    def setUp(self) -> None:
        super().setUp()
        self.vault = self.base / "brain"
        (self.vault / "Sources" / "Daily Notes").mkdir(parents=True)
        (self.vault / PLAUD).mkdir(parents=True)
        self.configure()
        self.write(DAILY, NOTE)

    def configure(self, extra: str = "") -> None:
        (self.vt_home / "config.toml").write_text(f'[feedback.notes]\nvault = "{self.vault}"\n{extra}', encoding="utf-8")

    def write(self, rel: str, text: str) -> Path:
        path = self.vault / rel
        path.write_text(text, encoding="utf-8")
        return path

    def said(self, since: str = T0, limit: str | None = None) -> list[dict]:
        out = self.run_mode("said", "--since", since, "--until", FAR, *(("--limit", limit) if limit else ())).stdout
        return [json.loads(line) for line in out.splitlines()]

    def poll(self, now: str = "2026-10-31T12:00:00Z") -> dict:
        out = self.run_mode("poll", "--now", now).stdout.splitlines()
        self.assertEqual(len(out), 1, "a status line and no events: a note is not a session")
        return json.loads(out[0])

    def everything(self) -> dict[str, tuple[bytes, int]]:
        return {str(p): (p.read_bytes(), p.stat().st_mtime_ns) for root in (self.vault, self.vt_home) for p in root.rglob("*") if p.is_file()}


class NotesSaidTest(VaultRun):
    def test_a_message_says_which_note_where_and_when(self) -> None:
        first = self.said()[0]
        self.assertEqual(first["text"], HIS)
        self.assertEqual(first["session"], "notes:Sources/Daily Notes/Daily Note - Oct 31 2026")
        self.assertEqual(first["ref"], "[[Sources/Daily Notes/Daily Note - Oct 31 2026#Morning Thoughts]]")
        self.assertRegex(first["message"], r"^[0-9a-f]{16}$")
        self.assertEqual(first["message"], self.said()[0]["message"], "stable")
        self.assertEqual(first["images"], [])

    def test_a_heading_is_written_as_obsidian_links_it(self) -> None:
        self.assertEqual(notes_said.link_to("a/Note.md", "Status: tonight's | list #2"), "[[a/Note#Status tonight's list 2]]")
        self.assertEqual(notes_said.link_to("a/Note.md", None), "[[a/Note]]")

    def test_said_reads_and_writes_nothing_anywhere(self) -> None:
        self.poll()
        before = self.everything()
        self.assertTrue(self.said())
        self.assertEqual(self.everything(), before)

    def test_an_edit_gives_only_its_new_paragraph(self) -> None:
        self.poll("2026-10-31T12:00:00Z")
        first = self.said()
        watermark = max(m["at"] for m in first)
        self.assertGreater(len(first), 1)
        self.write(DAILY, NOTE + "\nThe new chart is much too loud for me\n")
        self.poll("2026-10-31T13:00:00Z")
        self.assertEqual([m["text"] for m in self.said(watermark)], ["The new chart is much too loud for me"])

    def test_a_paragraph_edited_is_a_new_one_and_a_block_id_is_not(self) -> None:
        self.poll("2026-10-31T12:00:00Z")
        watermark = max(m["at"] for m in self.said())
        self.write(DAILY, NOTE.replace(HIS, f"{HIS} ^vt-aaaa1111").replace("The first bullet", "The very first bullet"))
        self.poll("2026-10-31T13:00:00Z")
        self.assertEqual([m["text"] for m in self.said(watermark)],
                         ["- The very first bullet on its own line\n\t- with a child he added under it"])

    def test_a_run_that_failed_loses_nothing(self) -> None:
        self.poll("2026-10-31T12:00:00Z")
        self.assertEqual(self.said(), self.said(), "the watermark did not move, so the same messages come again")

    def test_a_note_edited_later_keeps_the_time_a_paragraph_was_first_seen(self) -> None:
        self.poll("2026-10-31T12:00:00Z")
        first = {m["message"]: m["at"] for m in self.said()}
        self.write(DAILY, NOTE + "\nThe new chart is much too loud for me\n")
        self.poll("2026-10-31T13:00:00Z")
        again = {m["message"]: m["at"] for m in self.said()}
        self.assertEqual({k: again[k] for k in first}, first)

    def test_a_paragraph_is_seen_before_any_poll_by_the_file_s_mtime(self) -> None:
        got = self.said()
        self.assertTrue(got, "no poll has run: a dry run on a fresh machine still reads the note")
        self.assertFalse(self.vt_home.joinpath("cursors").exists(), "and leaves no state")

    def test_a_limit_takes_the_oldest_so_the_watermark_never_steps_over_a_paragraph(self) -> None:
        self.poll("2026-10-31T12:00:00Z")
        everything = [m["text"] for m in self.said()]
        seen, since = [], T0
        for _ in range(len(everything) + 1):
            batch = self.said(since, "2")
            if not batch:
                break
            seen += [m["text"] for m in batch]
            since = max(m["at"] for m in batch)
        self.assertEqual(seen, everything)

    def test_nothing_before_the_start_date_and_no_backfill_by_default(self) -> None:
        self.assertEqual(notes_said.Config().start.isoformat(), "2026-10-31")
        old = self.write("Sources/Daily Notes/Daily Note - Oct 30 2026.md", f"Yesterday's note is {HIS}\n")
        self.poll()
        self.assertEqual([m for m in self.said() if "Yesterday" in m["text"]], [], "even touched today")
        self.assertGreater(old.stat().st_mtime, datetime(2026, 10, 31, tzinfo=timezone.utc).timestamp())
        self.configure('start = "2026-10-30"\n')
        self.assertEqual(len([m for m in self.said() if "Yesterday" in m["text"]]), 1)

    def test_the_note_s_date_comes_from_its_name_then_its_frontmatter(self) -> None:
        self.assertEqual(notes_said.note_date("Daily Note - Oct 31 2026.md", "", 0.0).isoformat(), "2026-10-31")
        self.assertEqual(notes_said.note_date("Jun 3 2026.md", "", 0.0).isoformat(), "2026-06-03")
        self.assertEqual(notes_said.note_date("2026-07-01.md", "", 0.0).isoformat(), "2026-07-01")
        self.assertEqual(notes_said.note_date("plaud-2026-10-12-a-walk.md", "", 0.0).isoformat(), "2026-10-12")
        self.assertEqual(notes_said.note_date("Scratch.md", "---\ndate created: 2026-08-02T09:00:00\n---\n", 0.0).isoformat(), "2026-08-02")

    def test_a_note_an_ai_made_gives_nothing_here_too(self) -> None:
        self.write("Sources/Daily Notes/2026-11-01.md", f"---\nfamiliarity: Created by AI\n---\n\n{HIS} and more words\n")
        self.assertEqual([m for m in self.said() if "more words" in m["text"]], [])

    def test_voice_his_named_turns_and_a_file_with_no_name_is_skipped_and_counted(self) -> None:
        self.write(f"{PLAUD}/plaud-2026-11-02-a-walk.md", "---\ndate: 2026-11-02\n---\n\n## Transcript\nZach: The arm is too slow on the second pick\nSpeaker 2: I think that sounds right to me\n")
        self.write(f"{PLAUD}/plaud-2026-11-02-anon.md", "---\ndate: 2026-11-02\n---\n\n## Transcript\nSpeaker 1: The gripper drops things all the time\n")
        self.write(f"{PLAUD}/plaud-2026-09-02-old.md", "## Transcript\nZach: Before the start date so never read\n")
        got = [m for m in self.said() if "Plaud" in m["session"]]
        self.assertEqual([(m["text"], m["ref"]) for m in got], [("The arm is too slow on the second pick", f"[[{PLAUD}/plaud-2026-11-02-a-walk#Transcript]]")])
        report = json.loads(self.run_mode("doctor", "--json").stdout)
        self.assertEqual(report["voice"], {"files": 2, "his": 1, "skipped": 1})

    def test_the_config_names_the_folders_and_the_speakers(self) -> None:
        (self.vault / "Journal").mkdir()
        self.write("Journal/2026-11-01.md", "The journal says the bins are too small\n")
        self.write(f"{PLAUD}/plaud-2026-11-02-b.md", "## Transcript\nAlex: Alex says the arm is too slow\nZach: Zach says the gripper is bad\n")
        self.configure('folders = ["Journal"]\nvoice_folders = ["Sources/Voice Notes/Plaud"]\nspeakers = ["Alex"]\n')
        self.assertEqual([m["text"] for m in self.said()], ["The journal says the bins are too small", "Alex says the arm is too slow"])

    def test_no_vault_named_reads_nothing_and_is_not_a_failure(self) -> None:
        (self.vt_home / "config.toml").write_text("", encoding="utf-8")
        self.assertEqual(self.said(), [])
        self.assertTrue(self.poll()["ok"])
        self.assertIn("no vault", self.run_mode("doctor").stdout)
        self.assertFalse(self.vt_home.joinpath("cursors").exists())

    def test_the_environment_can_name_the_vault_for_one_run(self) -> None:
        (self.vt_home / "config.toml").write_text("", encoding="utf-8")
        self.env["VT_NOTES_VAULT"] = str(self.vault)
        self.assertTrue(self.said())

    def test_a_status_line_the_core_accepts(self) -> None:
        status = self.poll()
        self.assertEqual(schema.validator("vt-adapter-1", "read").errors(status), [])
        self.assertEqual((status["name"], status["ok"], status["open"]), ("notes", True, []))

    def test_session_env_says_this_is_no_session(self) -> None:
        done = self.run_mode("session-env", check=False)
        self.assertEqual(done.returncode, 1)
        self.assertEqual(json.loads(done.stdout)["sid"], None)

    def test_classify_is_claude_s(self) -> None:
        got = self.classified({HIS: [{"observed": "too small to read"}]}, HIS)
        self.assertEqual([(g["n"], g["observed"]) for g in got], [(3, "too small to read")])


class ReadingTheVaultWritesNoNoteTest(unittest.TestCase):
    """tools/transcript_link.py on a note's message: where it was written, and nothing is ever added to the note."""

    def setUp(self) -> None:
        self.vault = Path(tempfile.mkdtemp(prefix="vt-note-link-")).resolve() / "brain"
        self.addCleanup(shutil.rmtree, self.vault.parent, True)
        (self.vault / "Sources" / "Daily Notes").mkdir(parents=True)
        self.note = self.vault / DAILY
        self.note.write_text(NOTE, encoding="utf-8")

    def ask(self, quote: str, dry: bool = False) -> dict:
        ask = {"session": "notes:Sources/Daily Notes/Daily Note - Oct 31 2026", "message": "ab", "at": "x", "quote": quote, "dry_run": dry}
        # WHY --python false: a real run on a chat re-exports it through this interpreter; a note must never get that far
        done = subprocess.run([sys.executable, str(REPO / "tools" / "transcript_link.py"), "--vault", str(self.vault), "--python", "/nonexistent"],
                              input=json.dumps(ask), capture_output=True, text=True, timeout=30, check=True)
        return json.loads(done.stdout)

    def test_a_real_run_links_the_heading_and_leaves_the_note_alone(self) -> None:
        before = self.note.read_bytes()
        got = self.ask(HIS)
        self.assertEqual(got["ref"], "[[Sources/Daily Notes/Daily Note - Oct 31 2026#Morning Thoughts]]")
        self.assertIn("obsidian://open?vault=brain&file=Sources%2FDaily%20Notes%2FDaily%20Note%20-%20Oct%2031%202026%23Morning%20Thoughts", got["url"])
        self.assertEqual(self.note.read_bytes(), before)

    def test_a_later_heading_and_a_heading_full_of_link_syntax(self) -> None:
        self.assertEqual(self.ask("The second bullet")["ref"], "[[Sources/Daily Notes/Daily Note - Oct 31 2026#Status tonight's list]]")

    def test_words_not_in_the_note_still_name_the_note(self) -> None:
        self.assertEqual(self.ask("nobody ever wrote this")["ref"], "[[Sources/Daily Notes/Daily Note - Oct 31 2026]]")


class AcrossSourcesTest(TwoMachines):
    """The same words typed in a daily note and pasted into a chat are one row: mine.py's own rule, run for real across two
    adapters. A stand-in chat adapter, the real notes adapter, ``claude`` a stand-in on PATH."""

    WORDS = "The Cad should be shown as a 3D preview not just a link"
    PASTED = f"Look at what I wrote this morning: {WORDS}"

    def setUp(self) -> None:
        super().setUp()
        self.vault = self.ws.home / "brain"
        (self.vault / "Sources" / "Daily Notes").mkdir(parents=True)
        local = self.ws.home / ".vibetracks" / "config.toml"
        local.write_text(local.read_text(encoding="utf-8") + f'\n[feedback.notes]\nvault = "{self.vault}"\n', encoding="utf-8")
        chat = self.base / "bin" / "vt-adapter-fake"
        chat.write_text(textwrap.dedent(f"""\
            #!{sys.executable}
            import json, os, sys
            mode = sys.argv[1]
            home = os.environ["HOME"]
            if mode == "said":
                sys.stdout.write(open(home + "/messages.jsonl", encoding="utf-8").read())
            elif mode == "classify":
                table = json.load(open(home + "/claude-table.json", encoding="utf-8"))
                print(json.dumps([{{**row, "n": m["n"]}} for m in json.load(sys.stdin)["messages"] for row in table.get(m["text"], [])]))
            elif mode == "poll":
                print(json.dumps({{"schema": "vt-adapter/1", "name": "fake", "ok": True, "sees_all": True, "open": [], "unsure": [], "session_env": "FAKE_SESSION_ID"}}))
            else:
                sys.exit(1)
            """), encoding="utf-8")
        claude = self.base / "bin" / "claude"
        claude.write_text(FAKE_CLAUDE, encoding="utf-8")
        claude.chmod(0o755)
        (self.ws.home / "messages.jsonl").write_text("", encoding="utf-8")
        table = {text: [{"observed": self.WORDS, "polarity": "negative"}] for text in (self.WORDS, self.PASTED)}
        (self.ws.home / "claude-table.json").write_text(json.dumps(table), encoding="utf-8")
        self.at = (datetime.now(timezone.utc) - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")

    def typed(self, text: str) -> None:
        (self.vault / DAILY).write_text(f"# Morning\n\n{text}\n", encoding="utf-8")

    def chat(self, text: str) -> None:
        line = {"session": "fake:chat", "message": "m-1", "at": self.at, "cwd": None, "branch": None, "title": None, "text": text, "images": []}
        (self.ws.home / "messages.jsonl").write_text(json.dumps(line) + "\n", encoding="utf-8")

    def mine(self, *args: str) -> dict:
        # WHY an --until ahead: the default is this whole second, and a paragraph seen in it would wait for the next run
        return json.loads(self.ws.ok("feedback", "mine", "--json", "--since", "2026-10-01T00:00:00Z", "--until", FAR, *args))

    def rows(self) -> list[dict]:
        self.ws.ok("tick")
        return (json.loads(self.ws.ok("state", "--json")).get("issues") or {}).get("items", [])

    def test_the_bundled_adapter_is_found(self) -> None:
        self.assertTrue(ingest.is_bundled(ingest.find_adapters()["notes"]) or shutil.which("vt-adapter-notes"))

    def test_typed_in_a_note_and_pasted_in_a_chat_is_one_row(self) -> None:
        self.typed(self.WORDS)
        self.chat(self.PASTED)
        report = self.mine("--dry-run")
        self.assertEqual((len(report["rows"]), report["duplicates"]), (1, 1), report)
        self.assertEqual(self.rows(), [], "the dry run filed nothing")
        report = self.mine()
        self.assertEqual((len(report["rows"]), report["duplicates"]), (1, 1), report)
        self.assertEqual(len(self.rows()), 1)
        self.assertEqual(report["agents"]["notes"]["messages"], 1, "the notes adapter was really in the loop")

    def test_the_second_source_a_run_later_is_still_the_same_row(self) -> None:
        self.chat(self.PASTED)
        self.assertEqual(len(self.mine()["rows"]), 1)
        (self.ws.home / "messages.jsonl").write_text("", encoding="utf-8")
        self.typed(self.WORDS)
        report = self.mine()
        self.assertEqual((len(report["rows"]), report["duplicates"]), (0, 1), report)
        self.assertEqual(len(self.rows()), 1)

    def test_a_row_from_a_note_files_with_no_track_and_names_its_note(self) -> None:
        self.typed(self.WORDS)
        report = self.mine()
        self.assertEqual(len(report["rows"]), 1, report)
        self.assertEqual(len(self.rows()), 1)
        row = report["rows"][0]
        # PEP 0023: no inbox; a row no track claims is just a row
        self.assertEqual((row["track"], row["link"]["session"]), (None, "notes:Sources/Daily Notes/Daily Note - Oct 31 2026"))
        self.assertEqual(self.mine()["rows"], [], "a re-run files nothing new")

    def test_a_tick_polls_the_adapter_and_a_dry_run_after_it_changes_nothing(self) -> None:
        self.typed(self.WORDS)
        self.ws.ok("tick")
        live = json.loads((self.ws.home / ".vibetracks" / "live.json").read_text(encoding="utf-8"))
        self.assertEqual([a["ok"] for a in live["adapters"] if a["name"] == "notes"], [True], live)
        seen = self.ws.home / ".vibetracks" / "cursors" / "notes" / "seen.json"
        before = seen.read_bytes()
        self.mine("--dry-run")
        self.assertEqual(seen.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
