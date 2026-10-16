"""The ``proves`` markers (docs/peps/0007): every link carries its purpose in words, and a marker never changes a test.

Zach, Oct 16: "A test without the purpose of the test is meaningless as well." So ``@proves`` without ``purpose=``
is refused when the test module is imported, and the Storybook and harness forms are read with their purposes.
"""

from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path

from vibetracks.spec.collect import harness_features, harness_marks, story_marks, story_name
from vibetracks.spec.marks import ATTRIBUTE, marks_of, proves

REPO = Path(__file__).resolve().parents[1]


class ProvesTest(unittest.TestCase):
    def test_a_marker_without_a_purpose_is_refused(self) -> None:
        with self.assertRaisesRegex(ValueError, "needs purpose="):
            proves("VT-024")
        with self.assertRaisesRegex(ValueError, "needs purpose="):
            proves("VT-024", purpose="   ")
        with self.assertRaisesRegex(ValueError, "feature ids"):
            proves("nested tracks", purpose="a sentence")
        with self.assertRaisesRegex(ValueError, "feature ids"):
            proves(purpose="a sentence")

    def test_it_marks_and_returns_the_same_object(self) -> None:
        def check() -> None:
            pass

        marked = proves("VT-024", "VT-018", purpose="A parent rolls up its child's state")(check)
        self.assertIs(marked, check)
        self.assertEqual(getattr(check, ATTRIBUTE), [("VT-024", "A parent rolls up its child's state"),
                                                     ("VT-018", "A parent rolls up its child's state")])

    def test_class_and_method_marks_union_without_touching_the_base(self) -> None:
        @proves("VT-001", purpose="Every test of the base proves loading")
        class Base(unittest.TestCase):
            pass

        @proves("VT-002", purpose="The child adds the CLI")
        class Child(Base):
            @proves("VT-006", purpose="Bytes survive")
            def test_x(self) -> None:
                pass

        self.assertEqual([f for f, _ in marks_of(Child.test_x, Child)], ["VT-006", "VT-002", "VT-001"])
        self.assertEqual(marks_of(Base), [("VT-001", "Every test of the base proves loading")])

    def test_a_marker_never_changes_an_outcome(self) -> None:
        def suite(mark: bool) -> unittest.TestResult:
            wrap = proves("VT-001", purpose="p") if mark else (lambda f: f)

            class Case(unittest.TestCase):
                @wrap
                def test_pass(self) -> None:
                    self.assertTrue(True)

                @wrap
                def test_fail(self) -> None:
                    self.assertEqual(1, 2)

                @unittest.skip("skipped")
                @wrap
                def test_skip(self) -> None:
                    pass

            result = unittest.TestResult()
            unittest.defaultTestLoader.loadTestsFromTestCase(Case).run(result)
            return result

        plain, marked = suite(False), suite(True)
        self.assertEqual((marked.testsRun, len(marked.failures), len(marked.errors), len(marked.skipped)),
                         (plain.testsRun, len(plain.failures), len(plain.errors), len(plain.skipped)))
        self.assertEqual((marked.testsRun, len(marked.failures), len(marked.skipped)), (3, 1, 1))


STORY = """import { expect } from 'storybook/test';
export default {
  title: 'Patterns/Demo',
  tags: ['autodocs', 'proves:VT-001'],
  parameters: { proves: { 'VT-001': 'Every story renders the demo part' } },
};

export const Default = {
  play: async () => {},
};
export const Problems = {
  tags: ['proves:VT-024'],
  parameters: { proves: { 'VT-024': 'A refused vibe-parent\\'s banner names the note', 'VT-001': "The part says why" } },
  args: { name: 'not the story name' },
};
export const TagOnly = { tags: ['proves:VT-018'] };
"""


class CollectTest(unittest.TestCase):
    def test_story_parameters_carry_each_purpose(self) -> None:
        marks = story_marks(STORY)
        self.assertEqual(marks["file"], [["VT-001", "Every story renders the demo part"]])
        self.assertEqual(marks["stories"]["Default"]["features"], [["VT-001", "Every story renders the demo part"]])
        self.assertEqual(dict(marks["stories"]["Problems"]["features"]),
                         {"VT-001": "The part says why", "VT-024": "A refused vibe-parent's banner names the note"})
        self.assertEqual(marks["stories"]["Problems"]["line"], 11)
        self.assertEqual(marks["stories"]["Problems"]["name"], "Problems")

    def test_a_tag_without_parameters_links_with_no_purpose(self) -> None:
        self.assertIn(["VT-018", None], story_marks(STORY)["stories"]["TagOnly"]["features"])

    def test_story_names_follow_storybook(self) -> None:
        self.assertEqual(story_name("NotMeasured"), "Not Measured")
        self.assertEqual(story_name("Phone"), "Phone")
        self.assertEqual(story_name("KpiToggle"), "Kpi Toggle")

    def test_the_backfilled_stories_parse(self) -> None:
        text = (REPO / "storybook/stories/patterns/TrackHeader.stories.js").read_text(encoding="utf-8")
        stories = story_marks(text)["stories"]
        self.assertEqual(dict(stories["Problems"]["features"]),
                         {"VT-024": "A refused vibe-parent is said in a banner that names the note to fix"})
        self.assertEqual(stories["Working"]["features"], [])

    def test_a_harness_check_name_is_its_purpose(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            path = Path(raw) / "home_x.py"
            path.write_text('PROVES = {"VT-018": ["keys 1-4"], "VT-009": []}\n', encoding="utf-8")
            marks = harness_marks(path)
            self.assertEqual(harness_features(marks, "[dark 1440] keys 1-4 switch the four views"),
                             [["VT-018", "[dark 1440] keys 1-4 switch the four views"],
                              ["VT-009", "[dark 1440] keys 1-4 switch the four views"]])
            self.assertEqual(harness_features(marks, "[dark 1440] no page errors"),
                             [["VT-009", "[dark 1440] no page errors"]])
            path.write_text('PROVES = ["VT-009"]\n', encoding="utf-8")
            self.assertEqual(harness_marks(path), [("VT-009", ())])
            path.write_text("PROVES = make()\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "literal"):
                harness_marks(path)
            path.write_text('PROVES = ["sidebar"]\n', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "not a feature id"):
                harness_marks(path)

    def test_the_backfilled_harnesses_parse(self) -> None:
        for name in ("home_b2.py", "home_r3.py"):
            marks = harness_marks(REPO / "tests" / "browser" / name)
            self.assertTrue(marks, name)
            self.assertTrue(all(match for _, match in marks), f"{name}: every link names the checks it means")


if __name__ == "__main__":
    unittest.main()
