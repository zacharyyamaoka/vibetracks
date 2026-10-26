"""Test history in ``vt export`` (docs/peps/0012 §6.2; lane V): a share carries the history grid and the commit
ledger without who made a commit, a test's failure message or the lane runs, unless it includes run details.

    python3 -m pytest -q tests/test_history_views_export.py          (from the repo root)

Levels (export.py's table): evidence ``summary`` carries no history grid; ``runs`` carries it with ``author``,
``message`` and ``lane_runs`` dropped (``lane_runs`` written empty, the schema requires the key); ``media``, the level
that carries a run's item files, carries it whole. The ledger travels with the shared tracks' columns only, and a commit's
author only at ``media``. The fixture grid names the author "agent", the messages and a lane run on ``claude/lane``.
"""

from __future__ import annotations

import json

from vibetracks.core import export

from .test_export import Scratch

GRID = "evidence/work/producers/spec-t-history/history_grid.json"
SHARE = ("schema: vt-share/1\nid: hist\ntitle: History\naudience:\n  emails: [owner@example.com]\n"
         "tracks: [{tracks}]\nsubtree: {subtree}\ninclude:\n  evidence: {evidence}\n")


class HistoryExportTest(Scratch):
    def build(self, evidence: str, tracks: str = "t-history-parent", subtree: str = "true") -> export.Built:
        self.write_share("work", "hist", SHARE.format(tracks=tracks, subtree=subtree, evidence=evidence))
        ctx = self.ctx()
        built = self.built(ctx, "hist")
        self.assertEqual(built.findings, [], "the clean projection was refused")
        return built

    def test_runs_drops_author_message_and_lane_runs_from_the_grid(self) -> None:
        files = self.build("runs").files
        spec = json.loads(files["tracks/t-history.json"])["spec"]
        self.assertEqual(spec["history"], GRID, "the grid travels at evidence runs")
        grid = json.loads(files[GRID])
        self.assertEqual(len(grid["commits"]), 12)
        self.assertTrue(all("author" not in c for c in grid["commits"]))
        self.assertTrue(all("message" not in t for t in grid["tests"]))
        self.assertEqual(grid["lane_runs"], [])
        self.assertEqual(grid["tests"][1]["first_red"], "09aaaaaaaaaa", "what the History view draws still travels")
        text = files[GRID].decode("utf-8")
        for dropped in ("AssertionError", "TimeoutError", "claude/lane", "lane06", '"agent"'):
            self.assertNotIn(dropped, text)

    def test_media_carries_the_grid_and_the_authors_whole(self) -> None:
        files = self.build("media").files
        grid = json.loads(files[GRID])
        self.assertEqual(grid["commits"][0]["author"], "agent")
        self.assertIn("joint 3 exceeds limit", grid["tests"][1]["message"])
        self.assertEqual(grid["lane_runs"][0]["run_id"], "lane06")
        ledger = json.loads(files["tracks/t-history-parent.json"])["ledger"]
        self.assertEqual(ledger[0]["commits"][0]["author"], "agent")

    def test_summary_carries_no_grid(self) -> None:
        files = self.build("summary").files
        self.assertNotIn(GRID, files)
        self.assertNotIn("history", json.loads(files["tracks/t-history.json"])["spec"])

    def test_the_ledger_drops_authors_below_media(self) -> None:
        ledger = json.loads(self.build("runs").files["tracks/t-history-parent.json"])["ledger"]
        self.assertEqual(len(ledger), 1)
        self.assertEqual([set(c) for c in ledger[0]["commits"]], [{"sha", "title", "t"}] * 12)
        self.assertEqual(ledger[0]["first_bad"], {"t-history/tests": "09aaaaaaaaaa"})
        self.assertEqual((ledger[0]["broke_at"], ledger[0]["fixed_at"]), ({}, {}))
        self.assertEqual(ledger[0]["first_bad_bounded"], {"t-history/tests": True})
        self.assertEqual(ledger[0]["cells"]["12aaaaaaaaaa"], {"t-history/tests": "broken"})

    def test_a_ledger_whose_child_is_not_shared_is_left_out(self) -> None:
        files = self.build("media", tracks="t-history-parent", subtree="false").files
        self.assertNotIn("tracks/t-history.json", files)
        self.assertNotIn("ledger", json.loads(files["tracks/t-history-parent.json"]),
                         "every column is a child the share leaves out, so nothing of it travels")

    def test_the_scan_refuses_a_grid_copy_that_kept_run_details(self) -> None:
        built = self.build("runs")
        grid = json.loads(built.files[GRID])
        grid["commits"][0]["author"] = "agent"
        grid["tests"][1]["message"] = "kept"
        grid["lane_runs"] = [{"run_id": "lane06"}]
        built.files[GRID] = (json.dumps(grid) + "\n").encode("utf-8")
        found = {f["what"].split(" ")[0] for f in export.scan(built, built.secrets) if f["file"] == GRID}
        self.assertEqual(found, {"author", "message", "lane_runs"})
        doc = json.loads(built.files["tracks/t-history-parent.json"])
        doc["ledger"][0]["commits"][0]["author"] = "agent"
        built.files["tracks/t-history-parent.json"] = (json.dumps(doc) + "\n").encode("utf-8")
        self.assertIn("ledger[0].commits[0].author", [f["what"] for f in export.scan(built, built.secrets)])
