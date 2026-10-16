"""Nested tracks (docs/peps/0005, "Nested tracks"; VT-024): ``vibe-parent: <track id>`` at any depth.

    python3 -m unittest tests/test_home_nested_tracks.py      (from the repo root)

What is pinned here:
- ``vibe-parent`` is read as one track id (registry.parent_id; a work track's note and an activity note alike);
- a chain P -> A -> B -> C (P the project) builds that tree: parent, children, ancestors, depth;
- a parent id no track has is refused: the problem names the note, the track sits at top level;
- a cycle A -> B -> A refuses both (and a track naming itself), never loops, both sit at top level;
- the roll-up: the worst state among a track and its descendants (derive.WORDS order) reaches every ancestor, and the
  counts sum; a group (a parent with nothing of its own) is drawn as a folder and its own state is left out;
- a deployment (``vibe-children``, rig's can12 and can16) is unchanged: never a home track, still the track's child.

Fixtures: B1's frozen fixtures (tests/fixtures/home/) copied to a temp dir; ``make_workspace`` swaps the fixture's
track notes for a synthetic nested set over the same sessions (this repo is public: synthetic data only).
tests/browser/home_nested.py serves the same workspace.
"""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from vibetracks.dashboard import registry
from vibetracks.home import detail
from vibetracks.home.compose import LAST, build_home, read_tracks_uncached

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "home"
NOW = datetime.fromisoformat("2026-10-09T12:00:00-07:00").timestamp()
PROJECT = "Nest Lab"
#: 120 characters, so the sidebar must ellipsize it (and keep the full text in title)
LONG_TITLE = ("A very long sub-track title that keeps going past every sidebar width so the row must ellipsize it "
              "and keep all the rest")
assert len(LONG_TITLE) == 120


def note(track_id: str, title: str, *, marker: str = "activity", priority: int = 1, parent: str | None = None,
         branches: list[str] | None = None, project: str | None = PROJECT, extra: str = "") -> str:
    lines = ["---", f"vibe-track: {marker}", f"vibe-id: {track_id}", f"vibe-title: {json.dumps(title)}",
             "vibe-status: running", f"vibe-priority: {priority}", "vibe-owner: fixture"]
    if project:
        lines.append(f"vibe-project: {project}")
    if parent is not None:
        lines.append(f"vibe-parent: {parent}")
    if branches is not None:
        lines += ["vibe-sessions:", f"  branches: [{', '.join(branches)}]"]
    lines.append(extra.rstrip("\n")) if extra else None
    return "\n".join(lines) + f"\n---\n\n# {title}\n\nSynthetic nested-track fixture.\n"


#: id -> (title, kwargs). C needs you (an unanswered AskUserQuestion), G1 errors (a rate-limit entry), A and D have
#: session rules of their own, G has none (a group), E is a work track (adapter) under D, R carries deployments.
NOTES = {
    "nest-a": ("Alpha", dict(priority=1, branches=["claude/t-busy-*"])),
    "nest-b": ("Bravo", dict(priority=2, parent="nest-a", branches=["claude/t-stale-*"])),
    "nest-c": ("Charlie", dict(priority=3, parent="nest-b", branches=["claude/t-openask-*"])),
    "nest-d": ("Delta", dict(priority=4, branches=["claude/t-subagent-*"])),
    "nest-e": ("Echo", dict(marker="worktrack", priority=5, parent="nest-d", project=None,
                            extra="vibe-adapter: fixture\nvibe-sources: []\n")),
    "nest-g": ("Golf", dict(priority=6)),
    "nest-g1": ("Golf one", dict(priority=7, parent="nest-g", branches=["claude/t-ratelimit-*"])),
    "nest-g2": (LONG_TITLE, dict(priority=8, parent="nest-g")),
    # H > I: both stale (H has a KPI of its own, so it is no group), so I's state is no worse than H's own and H wears no roll-up pip
    "nest-h": ("Hotel", dict(priority=15, extra="vibe-kpi: {}")),
    "nest-i": ("India", dict(priority=16, parent="nest-h")),
    "nest-orphan": ("Orphan", dict(priority=9, parent="nest-nowhere")),
    "nest-x": ("X-ray", dict(priority=10, parent="nest-y")),
    "nest-y": ("Yankee", dict(priority=11, parent="nest-x")),
    "nest-self": ("Selfie", dict(priority=12, parent="nest-self")),
    "nest-r": ("Romeo", dict(marker="worktrack", priority=13,
                             extra="vibe-adapter: fixture\nvibe-sources: []\nvibe-children: [nest-dep]\n")),
}


def make_workspace(root: Path) -> Path:
    """The fixture account, /proc and workspace under ``root``, with the nested notes in place of the fixture's."""

    for name in ("claude-fixa", "proc", "workspace"):
        shutil.copytree(FIXTURES / name, root / name)
    tracks = root / "workspace" / "tracks"
    for old in tracks.glob("*.md"):
        old.unlink()
    for track_id, (title, kwargs) in NOTES.items():
        (tracks / f"{track_id}.md").write_text(note(track_id, title, **kwargs), encoding="utf-8")
    projects = root / "workspace" / "projects"
    projects.mkdir(exist_ok=True)
    (projects / "nest-lab.vibetrack").write_text(
        f'vibetracks:\n  version: 1\n  kind: project\n  name: "{PROJECT}"\n  roots: ["/home/fix/nest"]\n', encoding="utf-8")
    return root / "workspace"


class NestedTracksTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.workspace = make_workspace(self.root)
        self.projection = {"schema": "vibetracks-dashboard/1", "tracks": [
            {"id": "nest-r", "parent": None, "reporting": True, "kpis": [], "north_star": None},
            # a deployment drawn inside nest-r (vibe-children): the projection marks it with its parent
            {"id": "nest-dep", "parent": "nest-r", "reporting": True, "kpis": [], "north_star": None},
        ]}

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def build(self) -> dict:
        return build_home(self.workspace, claude_homes=[self.root / "claude-fixa"], proc_root=self.root / "proc",
                          now=NOW, projection=self.projection, needs={})

    def tracks(self, doc: dict) -> dict[str, dict]:
        return {t["id"]: t for p in doc["projects"] for t in p["tracks"]}

    # -------------------------------------------------------------------------------------------- parsing

    def test_parent_is_parsed_as_one_track_id(self) -> None:
        self.assertEqual(registry.parent_id("nest-a"), ("nest-a", None))
        self.assertEqual(registry.parent_id("  nest-a "), ("nest-a", None))
        self.assertEqual(registry.parent_id(None), (None, None))
        self.assertEqual(registry.parent_id(""), (None, None))
        for bad in (["nest-a"], "Nest A", 7, {"id": "nest-a"}):
            parent, problem = registry.parent_id(bad)
            self.assertIsNone(parent)
            self.assertIn("vibe-parent", problem)

    def test_a_work_track_note_carries_its_parent(self) -> None:
        echo = registry.read_registry(self.workspace).by_id("nest-e")
        self.assertEqual(echo.parent, "nest-d")
        self.assertIsNone(registry.read_registry(self.workspace).by_id("nest-r").parent)

    def test_a_malformed_parent_is_a_problem_and_top_level(self) -> None:
        path = self.workspace / "tracks" / "nest-d.md"
        path.write_text(path.read_text(encoding="utf-8").replace("vibe-owner: fixture",
                                                                 "vibe-owner: fixture\nvibe-parent: [nest-a]"), encoding="utf-8")
        tracks, problems, _ = read_tracks_uncached(self.workspace)
        self.assertIsNone(next(t for t in tracks if t.id == "nest-d").parent)
        self.assertTrue(any(p["path"] == "nest-d.md" and "vibe-parent" in p["error"] for p in problems), problems)

    # -------------------------------------------------------------------------------------------- the tree

    def test_a_depth_three_chain_builds_the_tree(self) -> None:
        doc = self.build()
        tracks = self.tracks(doc)
        project = next(p for p in doc["projects"] if p["name"] == PROJECT)
        ids = {t["id"] for t in project["tracks"]}
        self.assertLessEqual({"nest-a", "nest-b", "nest-c", "nest-d", "nest-g", "nest-g1", "nest-g2"}, ids,
                             "every nested track stays in its project's flat list (the tree is a field, not a move)")
        a, b, c = tracks["nest-a"], tracks["nest-b"], tracks["nest-c"]
        self.assertEqual((a["tree"]["parent"], a["tree"]["depth"], a["tree"]["ancestors"]), (None, 0, []))
        self.assertEqual(a["tree"]["children"], ["nest-b"])
        self.assertEqual((b["tree"]["parent"], b["tree"]["depth"], b["tree"]["children"]), ("nest-a", 1, ["nest-c"]))
        self.assertEqual((c["tree"]["parent"], c["tree"]["depth"], c["tree"]["ancestors"]), ("nest-b", 2, ["nest-a", "nest-b"]))
        self.assertEqual(c["tree"]["children"], [])
        self.assertEqual(a["tree"]["descendants"], 2)
        self.assertEqual(tracks["nest-g"]["tree"]["children"], ["nest-g1", "nest-g2"], "siblings in row (priority) order")

    def test_a_child_with_no_project_takes_its_parents(self) -> None:
        tracks = self.tracks(self.build())
        self.assertEqual(tracks["nest-e"]["project"], PROJECT)
        self.assertEqual(tracks["nest-e"]["tree"]["parent"], "nest-d")
        self.assertEqual(tracks["nest-e"]["kind"], "adapter", "a work track nests like an activity note")

    def test_a_child_in_another_project_is_refused(self) -> None:
        path = self.workspace / "tracks" / "nest-b.md"
        path.write_text(path.read_text(encoding="utf-8").replace(f"vibe-project: {PROJECT}", "vibe-project: Elsewhere"),
                        encoding="utf-8")
        doc = self.build()
        b = self.tracks(doc)["nest-b"]
        self.assertIsNone(b["tree"]["parent"])
        self.assertEqual(b["project"], "Elsewhere")
        self.assertNotIn("nest-b", self.tracks(doc)["nest-a"]["tree"]["children"])
        self.assertTrue(any(p["path"] == "nest-b.md" and "project" in p["error"] for p in doc["problems"]))

    def test_an_unknown_parent_is_refused_and_named(self) -> None:
        doc = self.build()
        orphan = self.tracks(doc)["nest-orphan"]
        self.assertIsNone(orphan["tree"]["parent"])
        self.assertEqual(orphan["tree"]["depth"], 0)
        wrong = [p for p in doc["problems"] if p["path"] == "nest-orphan.md"]
        self.assertEqual(len(wrong), 1, doc["problems"])
        self.assertIn("'nest-nowhere'", wrong[0]["error"])
        self.assertIn("top level", wrong[0]["error"])
        self.assertTrue(any("nest-nowhere" in text for text in orphan["problems"]), "the track itself says so too")

    def test_a_cycle_is_refused_for_every_track_on_it(self) -> None:
        doc = self.build()       # returning at all is the no-infinite-loop half
        tracks = self.tracks(doc)
        for track_id in ("nest-x", "nest-y", "nest-self"):
            self.assertIsNone(tracks[track_id]["tree"]["parent"], track_id)
            self.assertEqual(tracks[track_id]["tree"]["ancestors"], [])
            wrong = [p for p in doc["problems"] if p["path"] == f"{track_id}.md"]
            self.assertEqual(len(wrong), 1, (track_id, doc["problems"]))
            self.assertIn("cycle", wrong[0]["error"])
        self.assertIn("nest-x -> nest-y -> nest-x", next(p["error"] for p in doc["problems"] if p["path"] == "nest-x.md"))
        self.assertEqual(tracks["nest-x"]["tree"]["children"], [])

    def test_a_track_hanging_under_a_cycle_keeps_its_parent(self) -> None:
        (self.workspace / "tracks" / "nest-z.md").write_text(note("nest-z", "Zulu", priority=14, parent="nest-x"),
                                                              encoding="utf-8")
        tracks = self.tracks(self.build())
        self.assertEqual(tracks["nest-z"]["tree"]["parent"], "nest-x")
        self.assertEqual(tracks["nest-x"]["tree"]["children"], ["nest-z"])
        self.assertFalse(any("nest-z" in text for text in tracks["nest-z"]["problems"]))

    # -------------------------------------------------------------------------------------------- roll-up

    def test_the_worst_descendant_state_reaches_every_ancestor(self) -> None:
        tracks = self.tracks(self.build())
        a, b, c = tracks["nest-a"], tracks["nest-b"], tracks["nest-c"]
        self.assertEqual(c["state"]["word"], "needs_you", "the fixture: t-openask's unanswered question")
        self.assertNotEqual(a["state"]["word"], "needs_you")
        self.assertNotEqual(b["state"]["word"], "needs_you")
        for ancestor in (a, b):
            self.assertEqual(ancestor["rollup"]["word"], "needs_you", ancestor["id"])
            self.assertEqual(ancestor["rollup"]["from"], "nest-c", ancestor["id"])
        # health rolls up by its own order (red first): B is stale (red), so A's and B's subtrees read red
        self.assertEqual(b["state"]["word"], "stale")
        self.assertEqual((a["rollup"]["health"], b["rollup"]["health"], c["rollup"]["health"]), ("red", "red", "yellow"))
        self.assertEqual(c["rollup"]["word"], "needs_you")
        self.assertEqual(c["rollup"]["from"], "nest-c")
        # a leaf rolls up only itself
        self.assertEqual(tracks["nest-g1"]["rollup"]["word"], tracks["nest-g1"]["state"]["word"])

    def test_counts_sum_over_the_subtree(self) -> None:
        tracks = self.tracks(self.build())
        a, b, c = tracks["nest-a"], tracks["nest-b"], tracks["nest-c"]
        subtree = (a, b, c)
        for word in ("needs_you", "error", "stale", "working", "idle"):
            self.assertEqual(a["rollup"]["words"][word], sum(1 for t in subtree if t["state"]["word"] == word), word)
        self.assertEqual(sum(a["rollup"]["words"].values()), 3)
        self.assertEqual(a["rollup"]["sessions_live"], sum(1 for t in subtree for s in t["sessions"] if s["live"]))
        self.assertEqual(a["rollup"]["worked"]["d7_s"], sum(t["worked"]["d7_s"] for t in subtree))
        self.assertEqual(b["rollup"]["sessions_live"], sum(1 for t in (b, c) for s in t["sessions"] if s["live"]))

    def test_a_parent_with_nothing_of_its_own_is_a_group(self) -> None:
        doc = self.build()
        tracks = self.tracks(doc)
        g = tracks["nest-g"]
        self.assertTrue(g["tree"]["group"])
        self.assertFalse(tracks["nest-a"]["tree"]["group"], "A has session rules of its own")
        self.assertFalse(tracks["nest-d"]["tree"]["group"])
        self.assertFalse(tracks["nest-g1"]["tree"]["group"], "a leaf is never a group")
        # its own derived state (stale: nothing observed) is left out; its children's worst is its state
        children = [tracks["nest-g1"], tracks["nest-g2"]]
        worst = min(children, key=lambda t: ["needs_you", "error", "stale", "working", "idle", "done", "archived"].index(t["state"]["word"]))
        self.assertEqual(g["rollup"]["word"], worst["state"]["word"])
        self.assertEqual(sum(g["rollup"]["words"].values()), 2, "the two children, never the group itself")
        project = next(p for p in doc["projects"] if p["name"] == PROJECT)
        self.assertEqual(sum(project["rollup"].values()),
                         sum(1 for t in project["tracks"] if not t["tree"]["group"] and t["state"]["word"] not in ("done", "archived")),
                         "the project's health roll-up counts tracks, not folders")

    def test_a_parent_declaring_its_own_kpi_is_not_a_group(self) -> None:
        path = self.workspace / "tracks" / "nest-g.md"
        path.write_text(path.read_text(encoding="utf-8").replace("vibe-owner: fixture", "vibe-owner: fixture\nvibe-kpi: {}"),
                        encoding="utf-8")
        self.assertFalse(self.tracks(self.build())["nest-g"]["tree"]["group"])

    # -------------------------------------------------------------------------------------------- deployments

    def test_deployments_are_unchanged(self) -> None:
        self.assertEqual(registry.read_registry(self.workspace).by_id("nest-r").children, ["nest-dep"])
        doc = self.build()
        tracks = self.tracks(doc)
        self.assertNotIn("nest-dep", tracks, "a deployment is not a track: never a home row")
        self.assertEqual(tracks["nest-r"]["tree"]["children"], [], "and never a sub-track")
        self.assertEqual(tracks["nest-r"]["tree"]["parent"], None)

    # -------------------------------------------------------------------------------------------- the track page

    def test_the_track_page_carries_ancestry_and_direct_subtracks(self) -> None:
        doc = self.build()
        last = LAST[str(self.workspace.resolve())]
        c = detail.build_track(doc, last, "nest-c")
        self.assertEqual([x["title"] for x in c["tree"]["ancestors"]], ["Alpha", "Bravo"])
        self.assertEqual(c["tree"]["subtracks"], [])
        a = detail.build_track(doc, last, "nest-a")
        self.assertEqual([x["track"] for x in a["tree"]["subtracks"]], ["nest-b"], "direct children only")
        row = a["tree"]["subtracks"][0]
        self.assertEqual(row["rollup"]["word"], "needs_you", "the child's row carries its subtree's worst state")
        self.assertIsNone(row["kpi"])
        self.assertEqual(row["unknown"], "no KPI adapter yet")
        orphan = detail.build_track(doc, last, "nest-orphan")
        self.assertEqual(len(orphan["tree"]["problems"]), 1)


if __name__ == "__main__":
    unittest.main()
