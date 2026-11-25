"""A box's status word as the page's state word: one table (PEP 0028 §4, vibetracks/core/box_states.py).

What must hold: every word the boxes and ai-team-status/1's readers use maps to the page's word (robot_viz_agent's
``watching`` and agent_activity_agent's ``running`` were read as Unknown); spelling is forgiven; a word no source uses
is ``unknown``; the box's own word is kept beside it; a parent's roll-up counts a child that waits on Zach as blocked
below, whatever word the child wrote.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from vibetracks.core import box_states, boxes, rollups

from .test_boxes import make_box


class WordTest(unittest.TestCase):
    def test_every_source_word_reads_as_the_pages_word(self) -> None:
        expected = {
            "working": "working", "on_track": "working", "running": "working",
            "idle": "idle", "watching": "idle",
            "blocked": "needs_you", "waiting_on_zach": "needs_you", "needs_you": "needs_you",
            "done": "done", "paused": "paused", "error": "error",
        }
        self.assertEqual({raw: box_states.word(raw) for raw in expected}, expected)

    def test_spelling_is_forgiven_and_the_rest_is_unknown(self) -> None:
        self.assertEqual(box_states.word("Waiting on Zach"), "needs_you")
        self.assertEqual(box_states.word(" WATCHING "), "idle")
        self.assertEqual(box_states.word("on-track"), "working")
        for raw in (None, "", "   ", 3, "sleeping-ish", {"status": "idle"}):
            with self.subTest(raw):
                self.assertEqual(box_states.word(raw), "unknown")

    def test_every_word_is_one_the_page_draws(self) -> None:
        core = (Path(__file__).resolve().parents[1] / "vibetracks" / "home" / "static" / "core.js").read_text("utf-8")
        line = next(l for l in core.splitlines() if l.strip().startswith("VT.WORD = {"))
        for page_word in set(box_states.WORDS.values()) | {box_states.UNKNOWN}:
            with self.subTest(page_word):
                self.assertIn(f"{page_word}:", line)


class FactsTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_the_real_boxes_words_read_right_and_keep_their_own(self) -> None:
        for raw, page in (("watching", "idle"), ("running", "working"), ("waiting_on_zach", "needs_you")):
            with self.subTest(raw):
                box = make_box(self.root, f"{raw}_agent", f"{raw.title()} Agent", status=raw, commit=False)
                facts = boxes.facts(box)
                self.assertEqual(facts["state"]["word"], page)
                self.assertEqual(facts["raw_state"], raw)
                self.assertIn(raw, facts["state"]["why"])

    def test_a_parent_counts_a_child_waiting_on_zach_as_blocked_below(self) -> None:
        def row(track: str, raw: str, parent: str | None) -> dict:
            return {"id": track, "parent": parent, "archived": False, "problem": None, "agents_working": 0,
                    "raw_state": raw, "state": {"word": box_states.word(raw)}}

        tracks = rollups.roll_up([row("top", "idle", None), row("a", "waiting_on_zach", "top"),
                                  row("b", "blocked", "top"), row("c", "watching", "top")])
        top = tracks[0]["rollup"]
        self.assertEqual(top["worse"], "needs_you")
        self.assertEqual(top["blocked"], 2, "both children wait on Zach, whatever word each wrote")
        self.assertEqual(top["counts"], {"waiting_on_zach": 1, "blocked": 1, "watching": 1},
                         "counts stay the boxes' own words (PEP 0025)")


if __name__ == "__main__":
    unittest.main()
