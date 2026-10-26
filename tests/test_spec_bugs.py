"""Bugs in the feature tree (docs/peps/0007, "Bugs"): a reported bug becomes a regression check, tied to the feature it
breaks, and the tree counts it without a new state or a tracker.

Zach, Oct 16: "bugs, through what they define doesn't work, end up defining what we DO want it to look like." The mark
(``@proves(..., bug=, reported=, source=)`` and a story's object-form ``parameters.proves``), the run row it becomes, the
roll-up on a feature, the callout for a bug that is reported but not reproduced yet, and ``spec gaps``, all measured on
the synthetic checkout of tests/test_spec_tree.py (this repo is public: no real figures).
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from vibetracks.spec.collect import story_marks
from vibetracks.spec.marks import bug_record, marks_of, proves
from vibetracks.spec.tree import bug_key, bug_reports, build_tree, format_gaps, gaps

from test_spec_tree import SpecRepo, git, node

CHECKS = '''import unittest

from vibetracks.spec.marks import proves

SAY = dict(reported="2026-10-16", source="chat")


class Regressions(unittest.TestCase):
    @proves("DM-2", purpose="A renamed title stays on its own row",
            bug="Renaming of project is glitching out", **SAY)
    def test_red_first(self):
        self.assertEqual("laid out inside the row", "own row")

    @proves("DM-2", purpose="A renamed title is saved",
            bug="The title I typed was lost", **SAY)
    def test_a_second_bug_that_passes(self):
        self.assertTrue(True)

    @proves("DM-1", purpose="Rows stay on the grid in every variant", bug='"Rows jump in v2"', **SAY)
    def test_one_report_two_checks_a(self):
        self.assertTrue(True)

    @proves("DM-1", purpose="Rows stay on the grid at 390 px", bug="Rows jump in v2.", **SAY)
    def test_one_report_two_checks_b(self):
        self.assertTrue(True)

    @proves("DM-4", purpose="The order survives a reload")
    def test_plain(self):
        self.assertTrue(True)
'''

REPORTED = """

> [!quote] 🐞 Bug — 2026-10-16
> "Rows jump in v2"
> Source: [[Daily Note - Oct 16 2026#Bottom Up]]

> [!quote] 🐞 Bug — 2026-10-15
> "The order resets when I scroll"
> Source: chat
"""


class BugRepo(SpecRepo):
    """The tree fixture with regression checks, and two callouts in DM-1's note: one guarded, one not yet."""

    def __init__(self) -> None:
        super().__init__()
        self.checks.write_text(CHECKS, encoding="utf-8")
        note = next((self.root / "features").glob("DM-1 - *.md"))
        note.write_text(note.read_text(encoding="utf-8") + REPORTED, encoding="utf-8")
        git(self.root, "add", "checks/test_demo.py", str(note.relative_to(self.root)))
        git(self.root, "commit", "-q", "-m", "regression fixture")


class MarkTest(unittest.TestCase):
    def test_bug_needs_its_date_and_its_source(self) -> None:
        with self.assertRaisesRegex(ValueError, "needs reported="):
            proves("VT-012", purpose="p", bug="It glitches", source="chat")
        with self.assertRaisesRegex(ValueError, "needs reported="):
            proves("VT-012", purpose="p", bug="It glitches", reported="Oct 16", source="chat")
        with self.assertRaisesRegex(ValueError, "not a date"):
            proves("VT-012", purpose="p", bug="It glitches", reported="2026-13-40", source="chat")
        with self.assertRaisesRegex(ValueError, "needs source="):
            proves("VT-012", purpose="p", bug="It glitches", reported="2026-10-16")
        with self.assertRaisesRegex(ValueError, "belong to bug="):
            proves("VT-012", purpose="p", reported="2026-10-16", source="chat")

    def test_a_regression_mark_carries_the_report_and_nothing_else_changes(self) -> None:
        def check() -> None:
            pass

        said = {"bug": "It glitches", "reported": "2026-10-16", "source": "chat"}
        proves("VT-012", "VT-018", purpose="p", bug=" It   glitches ", reported="2026-10-16", source="chat")(check)
        self.assertEqual(marks_of(check), [("VT-012", "p", said), ("VT-018", "p", said)])

        def plain() -> None:
            pass

        self.assertEqual(marks_of(proves("VT-012", purpose="p")(plain)), [("VT-012", "p")], "no bug: the old two-part shape")
        self.assertIsNone(bug_record())
        self.assertEqual(bug_record("“It glitches”", "2026-10-16", "chat")["bug"], "It glitches", "pasted quote marks are not doubled")

    def test_a_story_gives_its_report_as_an_object(self) -> None:
        text = """export default { title: 'X', parameters: { proves: { 'VT-001': 'Every story renders' } } };
export const Rename = {
  parameters: { proves: { 'VT-012': { purpose: 'The row stays 26 px', bug: "Renaming isn't right {sic}",
                                      reported: '2026-10-16', source: 'Daily Note.md#Bottom Up' } } },
};
export const Plain = {};
"""
        marks = story_marks(text)["stories"]
        said = {"bug": "Renaming isn't right {sic}", "reported": "2026-10-16", "source": "Daily Note.md#Bottom Up"}
        self.assertEqual(marks["Rename"]["features"], [["VT-001", "Every story renders"], ["VT-012", "The row stays 26 px", said]])
        self.assertEqual(marks["Plain"]["features"], [["VT-001", "Every story renders"]])
        with self.assertRaisesRegex(ValueError, "needs reported="):
            story_marks("export const A = { parameters: { proves: { 'VT-012': { purpose: 'p', bug: 'b', source: 's' } } } };")


    def test_the_rename_stories_are_regression_checks_for_vt_012(self) -> None:
        text = (Path(__file__).resolve().parents[1] / "storybook/stories/patterns/SidebarTree.stories.js").read_text(encoding="utf-8")
        stories = story_marks(text)["stories"]
        # WHY two and no longer three: RenameProjectHeader renamed a V2 section header, and the V2 sidebar was cut at the
        # bar (PEP 0011 §10.4; Zach picked V1). The top-level row's rename (Zach's Oct 16 report, on the row once called a
        # project's) is RenameTopLevel since Oct 25: one concept, a track (PEP 0011 §14).
        for export in ("RenameTopLevel", "RenameTrack"):
            (feature, purpose, said), = stories[export]["features"]
            self.assertEqual(feature, "VT-012")
            self.assertTrue(purpose)
            self.assertEqual((said["bug"], said["reported"]), ("Renaming of project is glitching out", "2026-10-16"))
            self.assertTrue(said["source"].endswith("Daily Note - Oct 16 2026.md#Bottom Up"))
        self.assertEqual(stories["Flat"]["features"], [], "only the rename stories guard the report")


class CalloutTest(unittest.TestCase):
    def test_the_callout_is_parsed_with_his_words_and_source(self) -> None:
        found = bug_reports("# VT-012\n\nbody\n" + REPORTED + "\n> [!quote] 👦 Feedback\n> not a bug\n")
        self.assertEqual(found, [
            {"reported": "2026-10-16", "bug": "Rows jump in v2", "source": "[[Daily Note - Oct 16 2026#Bottom Up]]"},
            {"reported": "2026-10-15", "bug": "The order resets when I scroll", "source": "chat"}])

    def test_the_same_words_compare_equal_across_quotes_case_and_a_full_stop(self) -> None:
        self.assertEqual(bug_key('"Rows jump in v2"'), bug_key("rows  jump in V2."))


class BugTreeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.repo = BugRepo()
        cls.done = cls.repo.run()
        cls.tree = build_tree(cls.repo.config())

    @classmethod
    def tearDownClass(cls) -> None:
        cls.repo.close()

    def test_the_run_row_carries_the_report_per_feature(self) -> None:
        row = self.done["rows"][0]
        items = [json.loads(line) for line in (Path(self.done["out"]) / row["items"]["path"]).read_text().splitlines()]
        by = {item["title"]: item for item in items}
        self.assertEqual(by["test_red_first"]["bugs"], {"DM-2": {"bug": "Renaming of project is glitching out",
                                                               "reported": "2026-10-16", "source": "chat"}})
        self.assertEqual(by["test_red_first"]["status"], "fail", "red first: the reproduction fails on the broken code")
        self.assertEqual(by["test_plain"]["bugs"], {})

    def test_a_regression_check_shows_its_report_under_the_feature_it_breaks(self) -> None:
        red = next(c for c in node(self.tree, "feature:DM-2")["children"] if c["title"] == "test_red_first")
        self.assertEqual(red["bug"]["bug"], "Renaming of project is glitching out")
        self.assertEqual(red["purpose"], "A renamed title stays on its own row")
        self.assertEqual(red["state"], "fail", "a bug adds no state: it is pass or fail like any check")
        plain = next(c for c in node(self.tree, "feature:DM-4")["children"] if c["title"] == "test_plain")
        self.assertIsNone(plain["bug"])

    def test_a_feature_counts_its_bugs_and_the_ones_still_failing(self) -> None:
        self.assertEqual(node(self.tree, "feature:DM-2")["bugs"], {"total": 2, "failing": 1})
        self.assertEqual(node(self.tree, "feature:DM-1")["bugs"], {"total": 1, "failing": 0},
                         "one report guarded by two checks counts once")
        self.assertEqual(node(self.tree, "feature:DM-4")["bugs"], {"total": 0, "failing": 0})
        self.assertEqual(node(self.tree, "area:home")["bugs"], {"total": 3, "failing": 1})
        self.assertEqual((self.tree["counts"]["bugs"], self.tree["counts"]["bugs_failing"]), (3, 1))

    def test_a_bug_reported_but_not_reproduced_is_a_gap_until_a_check_carries_the_words(self) -> None:
        found = gaps(self.tree)["bugs_without_test"]
        self.assertEqual([(r["feature"], r["bug"]) for r in found], [("DM-1", "The order resets when I scroll")],
                         "'Rows jump in v2' has a regression check with the same words; the other has none")
        text = format_gaps(self.tree)
        self.assertIn("Bugs reported, no failing test yet (1):", text)
        self.assertIn('DM-1 · 2026-10-15 · "The order resets when I scroll" (chat)', text)
        self.assertEqual(node(self.tree, "feature:DM-1")["feature"]["bug_reports"][1]["bug"], "The order resets when I scroll")


if __name__ == "__main__":
    unittest.main()
