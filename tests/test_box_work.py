"""Idea ownership is one transaction shared by page and CLI."""

import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from vibetracks.core import box_work, boxes


class WorkClaims(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.box = self.home / "box"
        self.ref = "a" * 40
        self.rows = {"I-001": {"title": "One change"}, "I-002": {"title": "Another"}}
        self.queue = patch.object(box_work, "queue", side_effect=lambda *_: (self.ref, self.rows))
        self.addCleanup(self.queue.stop)
        self.queue.start()
        self.head = patch.object(box_work.box_sites, "head", side_effect=lambda *_: self.ref)
        self.addCleanup(self.head.stop)
        self.head.start()

    def change(self, action, idea="I-001", **kwargs):
        return box_work.change(self.home, self.box, "box", action, idea, **kwargs)

    def snapshot(self, **observation):
        return box_work.snapshot(self.home, self.box, "box", observation)

    def test_two_agents_cannot_claim_the_same_idea(self):
        actors = ["codex:one", "claude-code:two"]
        observation = {"agents": [{"sid": actor, "agent": actor.split(":")[0], "status": "working", "registered": True}
                                  for actor in actors]}

        def attempt(actor):
            try:
                return self.change("claim", actor=actor, observation=observation)["owner"]
            except boxes.TreeError as exc:
                return exc.status

        with ThreadPoolExecutor() as pool:
            winner, loser = sorted(pool.map(attempt, actors), key=lambda result: isinstance(result, int))
        self.assertIn(winner, actors)
        self.assertEqual(loser, 409)
        with self.assertRaisesRegex(boxes.TreeError, "Only the claim owner"):
            self.change("done", actor=next(actor for actor in actors if actor != winner))

    def test_reordering_renumbers_the_idea_without_moving_its_claim(self):
        self.change("claim")
        self.rows["I-001"], self.rows["I-002"] = self.rows["I-002"], self.rows["I-001"]
        self.assertEqual(self.snapshot()["ideas"][0]["idea"], "I-002")
        self.change("done", "I-002")
        self.assertEqual(self.snapshot()["ideas"][0]["status"], "done")
        self.change("release", "I-002")
        self.assertEqual(self.snapshot()["ideas"], [])

    def test_old_browser_cannot_write_and_expired_observation_is_unknown(self):
        with self.assertRaisesRegex(boxes.TreeError, "board is updating"):
            self.change("claim", rev="b" * 40)
        work = self.snapshot(status="current", observed_at="2000-01-01T00:00:00Z", fresh_until="2000-01-01T00:10:00Z",
                             agents=[{"sid": "codex:a", "status": "working"}])
        self.assertEqual(work["freshness"]["activity"], "stale")
        self.assertEqual(work["agents"][0]["status"], "unknown")
        self.assertEqual(work["observed_at"], "2000-01-01T00:00:00Z")
        self.assertEqual(json.loads(json.dumps(work))["schema"], "bb-live-work/1")

    def test_archived_owner_is_flagged_without_releasing_the_claim(self):
        owner = {"sid": "codex:a", "agent": "codex", "status": "working", "registered": True}
        self.change("claim", actor=owner["sid"], observation={"agents": [owner]})
        work = self.snapshot(status="current", agents=[{**owner, "status": "archived"}])
        self.assertEqual(work["ideas"][0]["status"], "in_progress")
        self.assertEqual(work["freshness"]["issues"][0]["source"], "Idea I-001")
