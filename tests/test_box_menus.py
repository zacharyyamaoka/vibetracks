"""Claude's menus over the boxes (PEP 0027): Pause / Resume, and what the ··· menu's Open in reads.

What must hold:
- ``pause`` / ``resume`` append one record to the track's ``status`` list in ``<vt home>/tree.json`` (append-only, the
  latest wins, none is active): ``{at, status: paused | active, by[, why]}`` (vibetracks_agent PEP 0002);
- ``by`` is vt's stamp, never the caller's: the page's ``act/tree`` refuses a ``by`` and vt serve stamps the person with
  ``via: page``; ``vt pause`` stamps ``via: cli``, and inside an agent's session that agent and its session id;
- ``why`` only from ``--why`` (act/tree's ``why``), byte for byte; without it the record has no ``why`` key;
- a pause of a paused track (a resume of an active one) changes nothing and says so;
- every other verb keeps the list as written, and nothing writes a box;
- ``GET /tree.json`` says per track ``paused`` (the latest record when paused, else null), names a hand edit's bad
  ``status`` in ``problems`` and draws it as active, and says what Open in can offer: ``created``, ``repo_url`` per box
  and the editors found on this machine (``openers``).
"""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from vibetracks.core import boxes, parity

from .test_boxes import Root, git, make_box, vt
from .test_vt_serve import PERSON, Server

WHY = '  back on: "the belt is fixed" (été)\t'
PERSON_BY = {"person": PERSON, "via": "cli"}


def statuses(path, track):
    tree = json.loads(path.read_text(encoding="utf-8"))
    entry = next(t for t in tree["tracks"] if t["id"] == track)
    return entry.get("status")


class PauseOpsTest(Root):
    def setUp(self) -> None:
        super().setUp()
        self.p = make_box(self.root, "p_agent", "P Agent")
        self.c = make_box(self.root, "c_agent", "C Agent")
        tree = boxes.apply(boxes.empty(), "add", {"path": str(self.p)})[0]
        self.tree = boxes.apply(tree, "add", {"path": str(self.c), "parent": "p_agent"})[0]

    def test_pause_then_resume_appends_one_record_each(self) -> None:
        tree, said = boxes.apply(self.tree, "pause", {"id": "c_agent", "by": dict(PERSON_BY)})
        entry = tree["tracks"][1]
        self.assertEqual(len(entry["status"]), 1)
        rec = entry["status"][0]
        self.assertEqual((rec["status"], rec["by"]), ("paused", PERSON_BY))
        self.assertNotIn("why", rec, "no why without --why")
        at = datetime.strptime(rec["at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        self.assertLess(abs((datetime.now(timezone.utc) - at).total_seconds()), 60)
        self.assertIn("paused", said["said"])
        tree2, _ = boxes.apply(tree, "resume", {"id": "c_agent", "by": dict(PERSON_BY), "why": WHY})
        rec2 = tree2["tracks"][1]["status"]
        self.assertEqual(len(rec2), 2)
        self.assertEqual(rec2[0], rec, "append-only: the first record is kept as it was")
        self.assertEqual((rec2[1]["status"], rec2[1]["why"]), ("active", WHY), "why is stored byte for byte")
        self.assertNotIn("status", self.tree["tracks"][1], "apply works on a copy")

    def test_a_pause_needs_vts_stamp(self) -> None:
        for args in ({"id": "c_agent"}, {"id": "c_agent", "by": "zach"}, {"id": "c_agent", "by": {"via": "page"}}):
            with self.subTest(args):
                with self.assertRaises(boxes.TreeError):
                    boxes.apply(self.tree, "pause", args)
        with self.assertRaises(boxes.TreeError):
            boxes.apply(self.tree, "pause", {"id": "c_agent", "by": dict(PERSON_BY), "why": 7})

    def test_pausing_a_paused_track_or_resuming_an_active_one_changes_nothing(self) -> None:
        same, said = boxes.apply(self.tree, "resume", {"id": "c_agent", "by": dict(PERSON_BY)})
        self.assertEqual(same, self.tree)
        self.assertTrue(said.get("already"))
        paused = boxes.apply(self.tree, "pause", {"id": "c_agent", "by": dict(PERSON_BY)})[0]
        agent_by = {"person": PERSON, "agent": "claude-code", "sid": "claude-code:x", "via": "cli"}
        again, said = boxes.apply(paused, "pause", {"id": "c_agent", "by": agent_by, "why": "agent"})
        self.assertEqual(again, paused, "an agent's second pause never buries a person's")
        self.assertTrue(said.get("already"))

    def test_every_other_verb_keeps_the_list_and_it_sits_after_the_known_keys(self) -> None:
        tree = boxes.apply(self.tree, "pause", {"id": "c_agent", "by": dict(PERSON_BY)})[0]
        kept = tree["tracks"][1]["status"]
        for op, args in (("rename", {"id": "c_agent", "label": "C"}), ("pin", {"id": "c_agent"}),
                         ("move", {"id": "c_agent", "parent": None}), ("archive", {"id": "c_agent"}),
                         ("unarchive", {"id": "c_agent"})):
            tree = boxes.apply(tree, op, args)[0]
        entry = next(t for t in tree["tracks"] if t["id"] == "c_agent")
        self.assertEqual(entry["status"], kept)
        self.assertEqual(list(entry)[-1], "status")

    def test_the_view_says_paused_and_names_a_bad_hand_edit(self) -> None:
        tree = boxes.apply(self.tree, "pause", {"id": "c_agent", "by": dict(PERSON_BY)})[0]
        view = {t["id"]: t for t in boxes.view(tree)["tracks"]}
        self.assertIsNone(view["p_agent"]["paused"])
        self.assertEqual(view["c_agent"]["paused"], tree["tracks"][1]["status"][-1])
        resumed = boxes.apply(tree, "resume", {"id": "c_agent", "by": dict(PERSON_BY)})[0]
        self.assertIsNone({t["id"]: t for t in boxes.view(resumed)["tracks"]}["c_agent"]["paused"])
        for bad in ("paused", [{"status": "sleeping"}], ["x"], {"status": "paused"}):
            with self.subTest(bad):
                hand = json.loads(json.dumps(self.tree))
                hand["tracks"][1]["status"] = bad
                out = boxes.view(hand)
                self.assertIsNone({t["id"]: t for t in out["tracks"]}["c_agent"]["paused"])
                self.assertTrue(any("c_agent" in p and "status" in p for p in out["problems"]), out["problems"])
        self.assertIn("pause", boxes.OPS)
        self.assertIn("resume", boxes.OPS)


class PauseCliTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        (self.home / ".gitconfig").write_text("[user]\n\tname = Box Person\n\temail = owner@example.com\n", encoding="utf-8")
        self.p = make_box(self.home, "p_agent", "P Agent")
        self.c = make_box(self.home, "c_agent", "C Agent")
        vt(self.home, "add", str(self.p))
        vt(self.home, "add", str(self.c), "--parent", "p_agent")
        self.path = self.home / ".vibetracks" / "tree.json"

    def test_help_exits_zero(self) -> None:
        for verb in ("pause", "resume"):
            out = vt(self.home, verb, "--help")
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertIn("--why", out.stdout)

    def test_vt_pause_and_resume_write_a_persons_records(self) -> None:
        heads = {b: git(b, "rev-parse", "HEAD") for b in (self.p, self.c)}
        out = vt(self.home, "pause", "c_agent")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        recs = statuses(self.path, "c_agent")
        self.assertEqual(len(recs), 1)
        self.assertEqual((recs[0]["status"], recs[0]["by"]), ("paused", {"person": "owner@example.com", "via": "cli"}))
        self.assertNotIn("why", recs[0])
        out = vt(self.home, "resume", "c_agent", "--why", WHY)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        recs = statuses(self.path, "c_agent")
        self.assertEqual([r["status"] for r in recs], ["paused", "active"])
        self.assertEqual(recs[1]["why"], WHY)
        listed = json.loads(vt(self.home, "tree", "list", "--json").stdout)
        self.assertIsNone(next(t for t in listed["tracks"] if t["id"] == "c_agent")["paused"])
        for box in (self.p, self.c):
            self.assertEqual(git(box, "status", "--porcelain"), "")
            self.assertEqual(git(box, "rev-parse", "HEAD"), heads[box])

    def test_vt_pause_inside_an_agents_session_is_that_agents_record(self) -> None:
        out = vt(self.home, "pause", "p_agent", "--why", 'answer a1: "Pause it"',
                 env={"CLAUDE_CODE_SESSION_ID": "5e55a210-0000-4000-8000-00000000a210"})
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        rec = statuses(self.path, "p_agent")[-1]
        self.assertEqual(rec["status"], "paused")
        self.assertEqual(rec["by"]["person"], "owner@example.com")
        self.assertEqual(rec["by"]["agent"], "claude-code")
        self.assertIn("5e55a210-0000-4000-8000-00000000a210", rec["by"]["sid"])
        self.assertEqual(rec["by"]["via"], "cli")
        self.assertEqual(rec["why"], 'answer a1: "Pause it"')

    def test_an_unknown_track_or_a_repeat_writes_nothing(self) -> None:
        before = self.path.read_bytes()
        out = vt(self.home, "pause", "nobody")
        self.assertEqual(out.returncode, 2)
        self.assertIn("nobody", out.stderr)
        self.assertEqual(self.path.read_bytes(), before)
        out = vt(self.home, "resume", "c_agent")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("not paused", out.stdout)
        self.assertEqual(self.path.read_bytes(), before)


class PauseServeTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.server = Server(self.root, {"edit": True, "rename": True})
        self.addCleanup(self.server.close)
        self.a = make_box(self.root, "a_agent", "A Agent", status="working")
        self.path = boxes.tree_path(self.server.config.vt_home)
        boxes.write(self.path, boxes.apply(boxes.read(self.path), "add", {"path": str(self.a)})[0])

    def test_the_page_pause_is_the_persons_stamped_by_vt_serve(self) -> None:
        status, body = self.server.act("tree", {"op": "pause", "id": "a_agent"})
        self.assertEqual(status, 202, body)
        rec = statuses(self.path, "a_agent")[-1]
        self.assertEqual((rec["status"], rec["by"]), ("paused", {"person": PERSON, "via": "page"}))
        self.assertNotIn("why", rec)
        view = json.loads(self.server.request("GET", "/tree.json")[2])
        self.assertEqual(view["tracks"][0]["paused"], rec)
        self.assertEqual(self.server.spooled(), [], "a pause is the tree file, never a record in the log")
        self.assertEqual(git(self.a, "status", "--porcelain"), "")

    def test_the_caller_cannot_sign_and_why_is_kept(self) -> None:
        forged = {"op": "pause", "id": "a_agent", "by": {"person": "someone@else.example", "via": "page"}}
        status, body = self.server.act("tree", forged)
        self.assertEqual(status, 400, body)
        self.assertIn("by", body["error"])
        self.assertIsNone(statuses(self.path, "a_agent"))
        self.assertEqual(self.server.act("tree", {"op": "pause", "id": "a_agent"})[0], 202)
        status, body = self.server.act("tree", {"op": "resume", "id": "a_agent", "why": WHY})
        self.assertEqual(status, 202, body)
        self.assertEqual(statuses(self.path, "a_agent")[-1]["why"], WHY)


class OpenInFactsTest(Root):
    def test_created_is_the_ledgers_first_row_and_repo_url_the_github_origin(self) -> None:
        a = make_box(self.root, "a_agent", "A Agent")
        b = make_box(self.root, "b_agent", "B Agent")
        c = make_box(self.root, "c_agent", "C Agent", commit=False)
        (c / "ledger.jsonl").write_text("", encoding="utf-8")
        git(a, "remote", "add", "origin", "git@github.com:someone/a_agent.git")
        git(b, "remote", "add", "origin", "/srv/git/b_agent.git")
        tree = boxes.empty()
        for box in (a, b, c):
            tree = boxes.apply(tree, "add", {"path": str(box)})[0]
        view = {t["id"]: t for t in boxes.view(tree)["tracks"]}
        self.assertEqual(view["a_agent"]["created"], "2026-11-20T10:00:00Z")
        self.assertEqual(view["a_agent"]["repo_url"], "https://github.com/someone/a_agent")
        self.assertIsNone(view["b_agent"]["repo_url"], "only a GitHub origin is Open in › GitHub")
        self.assertIsNone(view["c_agent"]["created"], "no ledger row and no commit: unknown, never a guess")
        git(b, "remote", "set-url", "origin", "https://github.com/someone/b_agent.git")
        self.assertEqual({t["id"]: t for t in boxes.view(tree)["tracks"]}["b_agent"]["repo_url"],
                         "https://github.com/someone/b_agent")

    def test_openers_are_the_editors_this_machine_has(self) -> None:
        self.assertEqual(boxes.openers(lambda name: "/snap/bin/code" if name == "code" else None), ["vscode"])
        self.assertEqual(boxes.openers(lambda name: None), [])
        self.assertIsInstance(boxes.view(boxes.empty())["openers"], list)


class PauseParityTest(unittest.TestCase):
    def test_pause_and_resume_have_their_three_halves(self) -> None:
        self.assertIn(("pause", "pause", "boxpause"), parity.TREE_WRITES)
        self.assertIn(("resume", "resume", "boxresume"), parity.TREE_WRITES)
        self.assertIn("pause", boxes.CLI_VERBS)
        self.assertNotIn("tree pause", boxes.CLI_VERBS, "one verb: vt pause")


if __name__ == "__main__":
    unittest.main()
