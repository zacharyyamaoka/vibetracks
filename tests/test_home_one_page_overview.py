"""Home opens on a one-page overview, not every track and every column (Zach's feedback fb-274c88ad).

Zach, Daily Note Dec 7 2026, "# Agents working": "I mean with Vibe tracks I had so much information but its funny that I
almost completly kinda miss the one page overview. all of the extra information is just like way to much doesn't even
matter in that sense."

What Home showed then: the Active preset, 134 rows (every box and every sub-track, every parent unfolded) by eight
columns (Track, State, Sub-tracks, Agents, Waits, Objective, Value, Last activity). What this spec holds:

- Home's first preset (the one it opens on) is **Overview**: the open top-level tracks only, one row each, so the page is
  one screen; a sub-track is one click away on its parent's page (and in the Active preset), never on the overview.
- It has five columns at most: the track, its state, the agents working across it, what waits on Zach, and its headline
  number. The detail columns (Sub-tracks, Objective name, Last activity) stay on Active / Done / All tracks.
- Each Home row says whether it is top-level (``top``), box rows and note rows alike, so the preset can filter on it.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

import yaml

STATIC = Path(__file__).resolve().parents[1] / "vibetracks" / "home" / "static"
BASE = STATIC / "rollups-home.base"
ROLLUPS_JS = STATIC / "rollups.js"

OVERVIEW_COLUMNS = {"title", "state", "agents", "waits", "value"}


def views() -> list[dict]:
    return yaml.safe_load(BASE.read_text(encoding="utf-8"))["views"]


class OnePageOverviewTest(unittest.TestCase):
    def test_home_opens_on_the_overview(self) -> None:
        self.assertEqual(views()[0]["name"], "Overview")

    def test_the_overview_is_the_open_top_level_tracks_only(self) -> None:
        overview = views()[0]
        filters = str(overview.get("filters", ""))
        self.assertIn('phase == "open"', filters)
        self.assertIn("top == true", filters)
        # WHY no tree: a tree unfolds every parent (data-ui CONTRACT §10), which is the 134-row page he was reacting to
        self.assertNotIn("tree", overview)

    def test_the_overview_has_five_columns_at_most(self) -> None:
        order = views()[0]["order"]
        self.assertLessEqual(len(order), 5)
        self.assertEqual(order[0], "title")
        self.assertLessEqual(set(order), OVERVIEW_COLUMNS)
        for detail in ("below", "objective", "updated"):
            self.assertNotIn(detail, order)

    def test_the_detail_presets_are_still_there(self) -> None:
        names = [v["name"] for v in views()]
        self.assertEqual(names[1:], ["Active", "Done", "All tracks"])
        self.assertIn("updated", views()[1]["order"])

    def test_every_home_row_says_whether_it_is_top_level(self) -> None:
        js = ROLLUPS_JS.read_text(encoding="utf-8")
        for builder in ("boxRow", "noteRow"):
            body = js.split(f"function {builder}(", 1)[1].split("\n  }\n", 1)[0]
            self.assertRegex(body, re.compile(r"\btop:\s*!"), f"{builder} carries no top field")


if __name__ == "__main__":
    unittest.main()
