"""The roll-up pages over the boxes (PEP 0025): a parent's roll-up, Review's waits, Feedback's notes, the one write.

What must hold:
- ``GET /tree.json`` gives each track ``rollup``: agents working summed over its subtree, how many below it, their words,
  and ``worse`` only when a descendant waits on someone (a blocked box) or is broken; a busy child is not worse; an
  archived one is out; a child's status.json or agent note changing on disk shows on the next read;
- each box's waits are its own site/data/state.json ``needs`` (what its own Needs-you shows), else its ideas.md
  "Suggestions for" lines and status.json ``blocked_on``; each feedback note is read as the viewer's fold reads it;
- ``vt box-feedback`` / ``POST act/boxfeedback`` writes exactly one new file in that box's feedback/, in the box's format,
  and nothing else anywhere; the same checks as every write; the owner's page only;
- the parity table names the verb, the route and the page control, and the vendored viewer is held to its hashes.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from shutil import copy2
from types import SimpleNamespace
from unittest.mock import Mock, patch

from vibetracks.core import box_work, boxes, parity, rules

from .test_boxes import files_outside, git, make_box, vt
from .test_box_peers import adapter, event, live, start, write_lines
from .test_vt_serve import Server, TickMachine, wait_for

REPO = Path(__file__).resolve().parents[1]
STATIC = REPO / "vibetracks" / "home" / "static"
VIEWER = STATIC / "vendor" / "blackbox-viewer"


def rollups():
    from vibetracks.core import rollups as module  # noqa: PLC0415 - red first: the module is what this lane adds

    return module


def set_status(folder: Path, status: str, blocked_on: str | None = None) -> None:
    path = folder / "status.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["status"] = status
    data["blocked_on"] = blocked_on
    path.write_text(json.dumps(data) + "\n", encoding="utf-8")


def agents(folder: Path, n: int, status: str = "working") -> None:
    (folder / "agents").mkdir(exist_ok=True)
    for k in range(n):
        (folder / "agents" / f"agent-{k + 1}.md").write_text(f"---\nagent: claude-code\nstatus: {status}\n---\n# Agent {k + 1}\n",
                                                             encoding="utf-8")


def hashes(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*"))
            if p.is_file() and ".git" not in p.relative_to(root).parts}


class Family(unittest.TestCase):
    """p (idle) with children b (blocked, 2 agents), w (working, 1 agent), d (done) and an archived x (blocked, 5)."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = boxes.tree_path(self.root / "vthome")
        self.p = make_box(self.root, "p_agent", "P Agent")
        self.b = make_box(self.root, "b_agent", "B Agent", status="blocked")
        self.w = make_box(self.root, "w_agent", "W Agent", status="working")
        self.d = make_box(self.root, "d_agent", "D Agent", status="done")
        self.x = make_box(self.root, "x_agent", "X Agent", status="blocked")
        self.leaf = make_box(self.root, "l_agent", "L Agent")
        agents(self.b, 2)
        agents(self.w, 1)
        agents(self.x, 5)
        tree = boxes.read(self.path)
        for box, parent in ((self.p, None), (self.b, "p_agent"), (self.w, "p_agent"), (self.d, "p_agent"),
                            (self.x, "p_agent"), (self.leaf, None)):
            tree, _ = boxes.apply(tree, "add", {"path": str(box), **({"parent": parent} if parent else {})})
        tree, _ = boxes.apply(tree, "archive", {"id": "x_agent"})
        boxes.write(self.path, tree)

    def view(self) -> dict:
        return {t["id"]: t for t in boxes.view(boxes.read(self.path))["tracks"]}


class RollUpTest(Family):
    def test_a_parent_sums_its_subtrees_agents_and_names_a_blocked_child_as_worse(self) -> None:
        v = self.view()
        self.assertEqual(v["p_agent"]["rollup"], {"agents": 3, "below": 3, "worse": "needs_you", "blocked": 1,
                                                  "counts": {"blocked": 1, "working": 1, "done": 1}})
        self.assertEqual(v["b_agent"]["rollup"], {"agents": 2, "below": 0, "worse": None, "blocked": 0, "counts": {}})
        self.assertEqual(v["l_agent"]["rollup"]["agents"], 0)

    def test_a_busy_child_is_not_worse_and_the_change_is_read_from_disk(self) -> None:
        set_status(self.b, "idle")
        v = self.view()
        self.assertIsNone(v["p_agent"]["rollup"]["worse"], "a working child under an idle parent is busy, not worse")
        self.assertEqual(v["p_agent"]["rollup"]["counts"], {"idle": 1, "working": 1, "done": 1})
        # an agent note changing status (same file count, same folder mtime) is read too
        (self.w / "agents" / "agent-1.md").write_text("---\nagent: claude-code\nstatus: done\n---\n# Agent 1\n", encoding="utf-8")
        self.assertEqual(self.view()["p_agent"]["rollup"]["agents"], 2)

    def test_a_parent_that_needs_you_itself_has_no_pip_and_a_gone_child_is_worse(self) -> None:
        set_status(self.p, "blocked")
        self.assertIsNone(self.view()["p_agent"]["rollup"]["worse"])
        set_status(self.p, "idle")
        set_status(self.b, "idle")
        (self.d / "status.json").unlink()
        (self.d / "README.md").unlink()
        self.assertEqual(self.view()["p_agent"]["rollup"]["worse"], "error", "a child that is no box any more is broken")

    def test_the_roll_up_is_pure_over_the_views_tracks(self) -> None:
        tracks = [{"id": "a", "parent": None, "state": {"word": "idle"}, "agents_working": 1, "archived": False, "problem": None},
                  {"id": "b", "parent": "a", "state": {"word": "needs_you"}, "agents_working": 2, "archived": False,
                   "problem": None, "raw_state": "blocked"},
                  {"id": "c", "parent": "b", "state": {"word": "working"}, "agents_working": 4, "archived": False, "problem": None}]
        rollups().roll_up(tracks)
        self.assertEqual([t["rollup"]["agents"] for t in tracks], [7, 6, 4])
        self.assertEqual([t["rollup"]["worse"] for t in tracks], ["needs_you", None, None])

    def test_the_view_counts_the_open_feedback_notes_of_every_box(self) -> None:
        (self.w / "feedback").mkdir()
        (self.w / "feedback" / "2026-11-20-a.md").write_text("---\nid: fb-1\n---\n# A\n\nslow.\n", encoding="utf-8")
        (self.w / "feedback" / "2026-11-21-b.md").write_text("---\nid: fb-2\nstatus: done\n---\n# B\n", encoding="utf-8")
        (self.leaf / "feedback").mkdir()
        (self.leaf / "feedback" / "2026-11-22-c.md").write_text("# C\n", encoding="utf-8")
        view = boxes.view(boxes.read(self.path))
        self.assertEqual(view["feedback_open"], 2)
        self.assertEqual({t["id"]: t["feedback_open"] for t in view["tracks"]}["w_agent"], 1)

    def test_a_box_says_its_objective_from_status_json(self) -> None:
        data = json.loads((self.w / "status.json").read_text(encoding="utf-8"))
        data["kpi"] = {"name": "pick_rate", "value": 0.82, "unit": "/s", "direction": "up", "target": 1.0}
        (self.w / "status.json").write_text(json.dumps(data) + "\n", encoding="utf-8")
        self.assertEqual(self.view()["w_agent"]["objective"],
                         {"name": "pick_rate", "value": 0.82, "unit": "/s", "direction": "up", "target": 1.0})
        self.assertIsNone(self.view()["p_agent"]["objective"])


class WaitsTest(Family):
    def test_the_boxs_own_state_json_needs_come_first(self) -> None:
        (self.w / "site" / "data" / "state.json").write_text(json.dumps({"needs": [
            {"ask": "Pick the gripper", "text": "Pick the gripper", "kind": "decision", "source": "ideas.md",
             "section": "Suggestions for Zach"}]}) + "\n", encoding="utf-8")
        (self.w / "ideas.md").write_text("# Ideas\n\n## Suggestions for Zach\n\n- [ ] **Something else**\n", encoding="utf-8")
        needs = rollups().needs_of(self.w)
        self.assertEqual([(n["ask"], n["kind"]) for n in needs], [("Pick the gripper", "decision")])

    def test_with_no_state_json_the_ideas_lines_and_blocked_on(self) -> None:
        nosite = make_box(self.root, "n_agent", "N Agent", site=False, status="blocked")
        set_status(nosite, "blocked", blocked_on="a torque limit")
        (nosite / "ideas.md").write_text("# Ideas\n\n## I'll try\n\n- [ ] **Not an ask**\n\n## Suggestions for Zach\n\n"
                                         "- [ ] **Decide the limits** for the wrist\n- [x] **Done already**\n", encoding="utf-8")
        needs = rollups().needs_of(nosite)
        self.assertEqual([(n["kind"], n["ask"]) for n in needs],
                         [("blocked", "a torque limit"), ("decision", "Decide the limits")])
        self.assertEqual(needs[1]["text"], "**Decide the limits** for the wrist", "the item whole, as written")
        self.assertEqual(needs[1]["source"], "ideas.md:9")

    def test_the_union_carries_each_track_in_the_trees_order_and_skips_archived(self) -> None:
        for box, ask in ((self.b, "Ask of B"), (self.x, "Ask of X"), (self.leaf, "Ask of L")):
            (box / "ideas.md").write_text(f"# Ideas\n\n## Suggestions for Zach\n\n- [ ] {ask}\n", encoding="utf-8")
        out = rollups().review(boxes.view(boxes.read(self.path)))
        self.assertEqual([(n["track"], n["track_title"], n["ask"]) for n in out["needs"]],
                         [("b_agent", "B Agent", "Ask of B"), ("l_agent", "L Agent", "Ask of L")])
        self.assertTrue(out["version"])
        self.assertEqual(self.view()["b_agent"]["waits"], 1, "tree.json's count is the same list's length")


class FeedbackRowsTest(Family):
    def test_a_note_is_read_as_the_viewers_fold_reads_it(self) -> None:
        (self.w / "feedback").mkdir()
        text = ("---\nid: fb-1a2b\npolarity: negative\nadded: 2026-11-20\nfrom: Zach\nspecs: [O1.1, O2.3]\n---\n\n"
                "# Too slow to pick\n\n## Observed\n\nIt took 9 s.\n\n## Desired\n\nUnder 3 s.\n\n## Why\n\nThroughput.\n")
        (self.w / "feedback" / "2026-11-20-too-slow.md").write_text(text, encoding="utf-8")
        (self.w / "feedback" / "README.md").write_text("# feedback/\n\nOne note per piece of feedback.\n", encoding="utf-8")
        rows = rollups().notes_of(self.w)
        self.assertEqual(len(rows), 1, "the folder's README is no note")
        row = rows[0]
        self.assertEqual((row["path"], row["title"], row["id"], row["polarity"], row["date"], row["from"]),
                         ("feedback/2026-11-20-too-slow.md", "Too slow to pick", "fb-1a2b", "negative", "2026-11-20", "Zach"))
        self.assertEqual((row["spec"], row["spec_first"]), (["O1.1", "O2.3"], "O1.1"))
        self.assertEqual((row["observed"], row["desired"], row["why"]), ("It took 9 s.", "Under 3 s.", "Throughput."))
        self.assertEqual(row["note"], text)
        self.assertTrue(row["open"])

    def test_the_union_names_each_notes_track(self) -> None:
        for box, name in ((self.w, "W"), (self.leaf, "L")):
            (box / "feedback").mkdir()
            (box / "feedback" / f"2026-11-2{len(name)}-{name.lower()}.md").write_text(f"# {name} note\n\nBody (note {name}).\n",
                                                                                     encoding="utf-8")
        rows = rollups().feedback(boxes.view(boxes.read(self.path)))["rows"]
        self.assertEqual([(r["track_id"], r["track"], r["title"], r["description"]) for r in rows],
                         [("w_agent", "W Agent", "W note", "Body (note W)."), ("l_agent", "L Agent", "L note", "Body (note L).")])
        self.assertEqual(len({r["id"] for r in rows}), 2)


class AddFeedbackTest(Family):
    def test_it_writes_one_note_in_the_boxs_format_and_nothing_else(self) -> None:
        before = {b.name: hashes(b) for b in (self.p, self.b, self.w, self.d, self.x, self.leaf)}
        tree_before = self.path.read_bytes()
        said = rollups().add_feedback(self.root / "vthome", {"track": "l_agent",
                                                             "observed": "The sort run felt slow\nand the bin overflowed."})
        after = {b.name: hashes(b) for b in (self.p, self.b, self.w, self.d, self.x, self.leaf)}
        changed = {(name, f) for name in before for f in set(before[name]) | set(after[name])
                   if before[name].get(f) != after[name].get(f)}
        self.assertEqual(len(changed), 1, changed)
        (name, rel), = changed
        self.assertEqual(name, "l_agent")
        self.assertRegex(rel, r"^feedback/\d{4}-\d{2}-\d{2}-the-sort-run-felt-slow\.md$")
        self.assertEqual(said["path"], rel)
        self.assertEqual(self.path.read_bytes(), tree_before, "the tree file is untouched")
        text = (self.leaf / rel).read_text(encoding="utf-8")
        self.assertRegex(text, r"^---\nid: fb-[0-9a-f]{8}\npolarity: negative\nadded: \d{4}-\d{2}-\d{2}\n")
        self.assertIn("\n# The sort run felt slow\n\n## Observed\n\nThe sort run felt slow\nand the bin overflowed.\n\n"
                      "## Desired\n\n## Why\n", text)
        self.assertEqual(rollups().notes_of(self.leaf)[0]["title"], "The sort run felt slow")
        self.assertEqual(git(self.leaf, "status", "--porcelain", "--untracked-files=all"), f"?? {rel}", "no stage, no commit: the box's agent files it")

    def test_a_second_note_of_the_same_title_gets_its_own_file_and_the_words_are_kept(self) -> None:
        one = rollups().add_feedback(self.root / "vthome", {"track": "l_agent", "observed": "Slow"})
        two = rollups().add_feedback(self.root / "vthome", {"track": "l_agent", "observed": "Slow", "polarity": "positive",
                                                            "title": "Slow", "from": "Zach", "desired": "Fast", "why": "It matters"})
        self.assertNotEqual(one["path"], two["path"])
        self.assertTrue(two["path"].endswith("-slow-2.md"))
        text = (self.leaf / two["path"]).read_text(encoding="utf-8")
        self.assertIn("polarity: positive\n", text)
        self.assertIn("from: Zach\n", text)
        self.assertIn("## Desired\n\nFast\n\n## Why\n\nIt matters\n", text)

    def test_it_refuses_no_words_an_unknown_track_and_a_long_title_is_cut_at_a_word(self) -> None:
        for body in ({"track": "l_agent", "observed": "   "}, {"track": "nobody", "observed": "x"}, {"observed": "x"},
                     {"track": "l_agent", "observed": "x", "polarity": "meh"}):
            with self.subTest(body), self.assertRaises(boxes.TreeError):
                rollups().add_feedback(self.root / "vthome", body)
        self.assertFalse((self.leaf / "feedback").exists(), "a refused write makes no folder")
        long = "word " * 40
        said = rollups().add_feedback(self.root / "vthome", {"track": "l_agent", "observed": long})
        title = rollups().notes_of(self.leaf)[0]["title"]
        self.assertLessEqual(len(title), 80)
        self.assertTrue(title.endswith("word"))
        self.assertIn("\n\n" + long.rstrip() + "\n", (self.leaf / said["path"]).read_text(encoding="utf-8"),
                      "the words are kept as typed")


class CliTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        (self.home / ".gitconfig").write_text("[user]\n\tname = Box Person\n\temail = owner@example.com\n", encoding="utf-8")
        self.a = make_box(self.home, "a_agent", "A Agent")

    def test_vt_box_feedback_writes_one_note_from_the_shell(self) -> None:
        out = vt(self.home, "box-feedback", "--help")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("--positive", out.stdout)
        self.assertEqual(vt(self.home, "add", str(self.a)).returncode, 0)
        before = files_outside(self.home, ("a_agent",))
        out = vt(self.home, "box-feedback", "a_agent", "The", "wrist", "slips", "--json")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        said = json.loads(out.stdout)
        self.assertRegex(said["path"], r"^feedback/\d{4}-\d{2}-\d{2}-the-wrist-slips\.md$")
        note = (self.a / said["path"]).read_text(encoding="utf-8")
        self.assertIn("from: Box Person\n", note, "the person is git's user.name")
        self.assertIn("# The wrist slips\n", note)
        self.assertEqual(files_outside(self.home, ("a_agent",)), before, "nothing outside the box is written")
        out = vt(self.home, "box-feedback", "nobody", "x")
        self.assertNotEqual(out.returncode, 0)


class ServeRollupsTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.server = Server(self.root, {"edit": True, "rename": True})
        self.addCleanup(self.server.close)
        self.a = make_box(self.root, "a_agent", "A Agent", status="working")
        self.b = make_box(self.root, "b_agent", "B Agent", site=False, status="blocked")
        agents(self.b, 2)
        (self.b / "ideas.md").write_text("# Ideas\n\n## Suggestions for Zach\n\n- [ ] Decide the wrist\n", encoding="utf-8")
        (self.a / "feedback").mkdir()
        (self.a / "feedback" / "2026-11-20-x.md").write_text("# X note\n\nBody (note x).\n", encoding="utf-8")
        self.path = boxes.tree_path(self.server.config.vt_home)
        tree = boxes.read(self.path)
        tree, _ = boxes.apply(tree, "add", {"path": str(self.a)})
        tree, _ = boxes.apply(tree, "add", {"path": str(self.b), "parent": "a_agent"})
        boxes.write(self.path, tree)

    def test_tree_json_carries_the_roll_up_and_the_feedback_count(self) -> None:
        view = json.loads(self.server.request("GET", "/tree.json")[2])
        self.assertEqual(view["tracks"][0]["rollup"], {"agents": 2, "below": 1, "worse": "needs_you", "blocked": 1,
                                                       "counts": {"blocked": 1}})
        self.assertEqual(view["feedback_open"], 1)

    def test_tree_projects_fresh_live_agents_and_keeps_legacy_counts_as_fallback(self) -> None:
        now = rules.parse_ts("2026-11-25T21:00:00Z")
        monotonic = 0
        refreshing = threading.Event()
        allow_refresh = threading.Event()
        self.addCleanup(allow_refresh.set)
        agents_in_box = [
            {"sid": "codex:one", "status": "working"},
            {"sid": "codex:one", "status": "working"},
            {"sid": "claude-code:two", "status": "idle"},
            {"sid": "claude-code:unobserved", "status": "unknown"},
        ]

        def observe(_preview, publish):
            refreshing.set()
            allow_refresh.wait(5)
            publish({"b_agent": {"status": "current", "fresh_until": "2026-11-25T21:01:00Z",
                                 "agents": list(agents_in_box)}}, {"b_agent": str(self.b)})

        def tree(etag=""):
            return self.server.request("GET", "/tree.json", headers={"If-None-Match": etag})

        def counts(body):
            return [(row["agents_working"], row["rollup"]["agents"]) for row in json.loads(body)["tracks"]]

        def changed(etag, expected):
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                status, headers, body = tree(etag)
                if status == 200 and counts(body) == expected:
                    return headers["etag"]
                time.sleep(0.02)
            self.fail(f"never saw {expected} after {etag}")

        with (
            patch.object(box_work, "_now", side_effect=lambda: now),
            patch.object(box_work, "time", SimpleNamespace(monotonic=lambda: monotonic)),
            patch.object(self.server.served.observations.worker, "refresh", side_effect=observe) as observe_calls,
        ):
            self.assertEqual(self.server.request("GET", "/box/a_agent/")[0], 200)
            observe_calls.assert_not_called()
            status, headers, body = tree()
            self.assertEqual(status, 200)
            self.assertTrue(refreshing.wait(2), "the tree requests observations in the background")
            self.assertEqual(counts(body), [(0, 2), (2, 2)], "the tree answers while the fold is pending")
            self.assertEqual(tree(headers["etag"])[0], 304)

            allow_refresh.set()
            working = changed(headers["etag"], [(0, 1), (1, 1)])
            self.assertEqual(tree(working)[0], 304)
            agents_in_box[:] = [{"sid": "codex:one", "status": "idle"}]
            monotonic = 11
            idle = changed(working, [(0, 0), (0, 0)])
            self.assertEqual(tree(idle)[0], 304)

            now += timedelta(minutes=2)
            expired = changed(idle, [(0, 2), (2, 2)])
            self.assertEqual(expired, headers["etag"])
            self.assertEqual(tree(expired)[0], 304)

    def test_rollups_reuse_a_child_and_recover_when_it_exits(self) -> None:
        machine = TickMachine(self.root / "process-fixture")
        local = self.server.config.vt_home
        copy2(machine.vt_home / "config.toml", local / "config.toml")
        observation = self.server.served.observations
        worker = observation.worker
        sid = "codex:work-fixture"
        now = datetime.now(timezone.utc)
        began = event(sid, "turn.start", when=now - timedelta(seconds=2), turn="fixture")
        started = start(sid, self.b, when=now - timedelta(seconds=3))
        pending = local / "pending.jsonl"
        write_lines(pending, started, began)
        live(local / "live.json", now, adapter("codex", sid))

        def refresh(expected):
            with observation.lock:
                observation.finished = -float("inf")
            self.server.request("GET", "/tree.json")
            self.assertTrue(wait_for(lambda: not observation.running, 8, step=0.02), "activity reader did not finish")
            status, _, raw = self.server.request("GET", "/tree.json")
            self.assertEqual(status, 200)
            self.assertEqual([track["rollup"]["agents"] for track in json.loads(raw)["tracks"]], [expected, expected])

        with patch.dict(os.environ, {**machine.env, "VT_HOME": str(local), "VT_SPOOL": str(self.server.spool)}):
            self.assertEqual(self.server.request("GET", "/box/a_agent/")[0], 200)
            self.assertIsNone(worker.process, "an asset must not start the activity reader")
            with patch.object(observation, "_publish", wraps=observation._publish) as publish:
                refresh(1)
            self.assertEqual([call.args[0]["b_agent"].get("history_pending", False)
                              for call in publish.call_args_list], [True, False])
            first = worker.process
            self.assertNotEqual(first.pid, os.getpid())
            # An actual second request reuses the Python process and its parsed-file cache.
            ended = event(sid, "turn.end", when=now - timedelta(seconds=1), turn="fixture", outcome="done")
            write_lines(pending, started, began, ended)
            refresh(0)
            self.assertIs(worker.process, first)

            # A config read failure exposes stale activity and falls back to the two published notes.
            config_path = local / "config.toml"
            previous = config_path.read_text(encoding="utf-8")
            config_path.write_text("invalid = [", encoding="utf-8")
            refresh(2)
            status, _, raw = self.server.request("GET", "/box/b_agent/data/live-work.json")
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(raw)["freshness"]["activity"], "stale")
            config_path.write_text(previous, encoding="utf-8")
            refresh(0)
            self.assertIs(worker.process, first)

            first.terminate()
            first.wait(timeout=5)
            write_lines(pending, started, began)
            refresh(1)
            recovered = worker.process
            self.assertNotEqual(recovered.pid, first.pid)
            self.assertIsNone(recovered.poll())
            observation.close()
            self.assertIsNotNone(recovered.poll())
            self.server.request("GET", "/tree.json")
            self.assertIsNone(worker.process, "a closed server cannot restart the reader")

    def test_review_and_feedback_json(self) -> None:
        status, headers, body = self.server.request("GET", "/rollup/review.json")
        self.assertEqual(status, 200, body)
        needs = json.loads(body)["needs"]
        self.assertEqual([(n["track"], n["track_title"], n["ask"]) for n in needs], [("b_agent", "B Agent", "Decide the wrist")])
        self.assertEqual(self.server.request("GET", "/rollup/review.json", headers={"If-None-Match": headers["etag"]})[0], 304)
        status, _, body = self.server.request("GET", "/rollup/feedback.json")
        self.assertEqual(status, 200, body)
        self.assertEqual([(r["track_id"], r["title"]) for r in json.loads(body)["rows"]], [("a_agent", "X note")])
        self.assertEqual(self.server.request("GET", "/rollup/nothing.json")[0], 404)

    def test_act_boxfeedback_writes_one_note_with_every_check(self) -> None:
        for kwargs in ({"token": "wrong"}, {"origin": "http://evil.example"}, {"token": None}):
            with self.subTest(kwargs):
                self.assertEqual(self.server.act("boxfeedback", {"track": "b_agent", "observed": "x"}, **kwargs)[0], 403)
        self.assertFalse((self.b / "feedback").exists())
        status, body = self.server.act("boxfeedback", {"track": "b_agent", "observed": "The wrist slips"})
        self.assertEqual(status, 202, body)
        self.assertEqual([p.name for p in (self.b / "feedback").iterdir()], [Path(body["path"]).name])
        self.assertEqual(self.server.spooled(), [], "a box's note is the file, never a record")
        status, body = self.server.act("boxfeedback", {"track": "b_agent", "observed": ""})
        self.assertEqual(status, 400)
        status, body = self.server.act("boxfeedback", {"track": "b_agent", "observed": "x", "extra": 1})
        self.assertEqual(status, 400, "a key the write does not take is refused, never ignored")

    def test_no_edit_capability_no_write(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        server = Server(root, {})
        self.addCleanup(server.close)
        a = make_box(root, "a_agent", "A Agent")
        path = boxes.tree_path(server.config.vt_home)
        boxes.write(path, boxes.apply(boxes.read(path), "add", {"path": str(a)})[0])
        self.assertEqual(server.act("boxfeedback", {"track": "a_agent", "observed": "x"})[0], 403)
        self.assertFalse((a / "feedback").exists())

    def test_a_share_has_no_roll_ups(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        server = Server(root, {"edit": True}, audience="share")
        self.addCleanup(server.close)
        for route in ("/rollup/review.json", "/rollup/feedback.json"):
            self.assertEqual(server.request("GET", route)[0], 404)


class ObservationTransportTest(unittest.TestCase):
    def test_cleanup_timeout_keeps_the_handle_and_the_original_refresh_error(self) -> None:
        process = Mock(spec=subprocess.Popen)
        process.stdin = Mock()
        process.stdout = Mock()
        process.stdout.readline.return_value = ""
        process.poll.return_value = None
        process.wait.side_effect = subprocess.TimeoutExpired("activity fixture", 2)
        worker = box_work.ObservationProcess(Path("unused"))
        worker.process = process

        with self.assertRaisesRegex(OSError, "exited before reporting"):
            worker.refresh(False, Mock())
        process.terminate.assert_called_once_with()
        process.kill.assert_called_once_with()
        self.assertIs(worker.process, process)

        # A second close can reap the child after the OS reports exit. A timed-out close itself remains safe.
        worker.close()
        self.assertIs(worker.process, process)
        process.poll.return_value = 0
        worker.close()
        self.assertIsNone(worker.process)
        process.stdin.close.assert_called_once_with()
        process.stdout.close.assert_called_once_with()


class ParityTest(unittest.TestCase):
    def test_the_box_write_has_its_three_halves(self) -> None:
        from vibetracks.views import serve  # noqa: PLC0415

        mod = rollups()
        self.assertEqual(len(parity.BOX_WRITES), 1)
        (route, verb, control), = parity.BOX_WRITES
        self.assertEqual(route, serve.BOX_FEEDBACK)
        self.assertEqual(verb, mod.CLI_VERB)
        text = (STATIC / "rollups.js").read_text(encoding="utf-8")
        self.assertIn(f'data-act="{control}"', text)
        flags = {o for a in mod.parser()._actions for o in a.option_strings if o.startswith("--") and o != "--help"}  # noqa: SLF001
        for key in mod.ACT_KEYS:
            self.assertIn(parity.BOX_FEEDBACK_FIELDS[key], flags | {"track", "words"}, key)
        for flag in flags - set(parity.BOX_FEEDBACK_FIELDS.values()):
            self.assertIn(flag, parity.BOX_FEEDBACK_CLI_ONLY, flag)
        drawn = set(re.findall(r'data-act="([a-z]+)"', text))
        self.assertEqual(drawn - {control} - set(parity.ROLLUP_PAGE_ONLY), set(),
                         "every other control on the roll-up pages changes only this viewer's page")


class VendoredViewerTest(unittest.TestCase):
    def test_every_file_is_the_commits_and_the_closure_is_complete(self) -> None:
        meta = json.loads((VIEWER / "VENDOR.json").read_text(encoding="utf-8"))
        manifest = (VIEWER / "manifest.json").read_text(encoding="utf-8")
        self.assertEqual(hashlib.sha256(manifest.encode("utf-8")).hexdigest(), meta["manifest_sha256"])
        files = json.loads(manifest)["files"]
        for name, sha in files.items():
            with self.subTest(name):
                self.assertEqual(hashlib.sha256((VIEWER / name).read_bytes()).hexdigest(), sha)
        for name in files:
            if not name.endswith(".js"):
                continue
            for target in re.findall(r"^import .* from '([^']+)';", (VIEWER / name).read_text(encoding="utf-8"), re.M):
                resolved = (VIEWER / name).parent.joinpath(target).resolve().relative_to(VIEWER.resolve()).as_posix()
                self.assertIn(resolved, files, f"{name} imports {target}, which is not vendored")
        self.assertIn("customElements.define(schema.tag", (VIEWER / "src/core/registry.js").read_text(encoding="utf-8"))
        self.assertIn("tag: 'bb-needs-you'", (VIEWER / "src/components/bb-needs-you.schema.js").read_text(encoding="utf-8"))

    def test_the_vendor_mount_serves_the_feedback_views(self) -> None:
        from vibetracks.home import vendor  # noqa: PLC0415

        status, headers, chunks = vendor.handle("GET", "/blackbox-viewer/pages/site/feedback.base", {}, {})
        self.assertEqual(status, 200)
        self.assertTrue(headers["Content-Type"].startswith("text/yaml"))
        self.assertIn(b"views:", b"".join(chunks))


if __name__ == "__main__":
    unittest.main()
