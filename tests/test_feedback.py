"""Feedback (PEP 0018): a person's rows of Positive/Negative, Observed, Desired, folded into the issue tracker.

    python3 -m pytest -q tests/test_feedback.py          (from the repo root)

Zach, 2026-10-29: "lets please add a tab for Feedback. In there is like a table: Positive/Negative, Observed, Desired."
and "just saying something is bad is not enough. you need to say how it should be different". Every expected row below
was written by hand from the fixture's table (fixtures/feedback/make_feedback.py) or from the records a test writes,
never read back from ``vt state``.

The fold is mutation-tested: :class:`MutationTest` rewrites one line of ``vibetracks/core/issues.py``'s feedback fold at
a time (an edit that replaces instead of merging, the first record winning, a withdraw ignored, an override that sets a
producer's title, a tie decided the wrong way), loads the mutant as a module, and requires :data:`FOLD_CASES` to catch
every one.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from vibetracks.core import issues, rules, schema, state

from .test_core_records import TwoMachines
from .test_issues import mutant
from .test_vt_serve import Server

try:
    from jsonschema import Draft202012Validator as Oracle
except ImportError:  # pragma: no cover - the oracle is a test dependency only
    Oracle = None

REPO = Path(__file__).resolve().parents[1]
FIX = REPO / "fixtures" / "feedback"
CONTEXT = json.loads((FIX / "context.json").read_text(encoding="utf-8"))
NOW = rules.parse_ts(CONTEXT["now"])
STATIC = REPO / "vibetracks" / "home" / "static"
BUNDLE = REPO / "storybook" / "fixtures" / "bundle-feedback"
HOST = CONTEXT["host"]
ME = {"person": "owner@example.com", "via": "page"}
AGENT = {"person": "owner@example.com", "agent": "claude-code", "sid": "claude-code:s-1", "via": "cli"}


def context(space: Path = FIX / "spaces" / "demo") -> state.Context:
    return state.Context(now=NOW, host=HOST, host_name=CONTEXT["host_name"], person=CONTEXT["person"], vt=CONTEXT["vt"],
                         home="demo", spaces=[state.Space("demo", space, HOST)], local_dir=None, hosts=CONTEXT["hosts"])


def rec(n: int, minute: int, kind: str, target: str, by: dict = ME, **fields) -> dict:
    return {"schema": "vt-record/1", "id": f"rec-test-{n:04d}", "ts": f"2026-10-09T12:{minute:02d}:00Z", "host": HOST,
            "type": "feedback", "track": "t", "by": by, "kind": kind, "target": {"kind": "issue", "id": target}, **fields}


# ---------------------------------------------------------------- the fold


PRODUCER = {"id": "p:1", "t": "2026-10-09T10:00:00Z", "kind": "bug", "title": "It breaks", "reported": "2026-10-09T10:00:00Z",
            "source": "s", "_schema": "vt-issue/1"}

#: (case, records, what the fold must give: {id: (polarity, observed, desired, title) or None when off the list},
#:  and the producer row p:1 after its overrides: (polarity, observed, desired, title))
FOLD_CASES = [
    ("a new row", [rec(1, 0, "filed", "fb-00000001", polarity="negative", observed="slow", desired="fast")],
     {"fb-00000001": ("negative", "slow", "fast", "slow")}, None),
    ("an edit sets only what it carries, and wins",
     [rec(1, 0, "filed", "fb-00000001", polarity="negative", observed="slow", desired="fast"),
      rec(2, 5, "filed", "fb-00000001", desired="under a second")],
     {"fb-00000001": ("negative", "slow", "under a second", "slow")}, None),
    ("the later of two edits wins, whatever order they were read in",
     [rec(1, 0, "filed", "fb-00000001", polarity="negative", observed="a", desired="b"),
      rec(3, 9, "filed", "fb-00000001", desired="late"), rec(2, 5, "filed", "fb-00000001", desired="early")],
     {"fb-00000001": ("negative", "a", "late", "a")}, None),
    ("on a tie, the record read later wins",
     [rec(1, 0, "filed", "fb-00000001", polarity="negative", observed="a", desired="b"),
      rec(2, 5, "filed", "fb-00000001", desired="first"), rec(3, 5, "filed", "fb-00000001", desired="second")],
     {"fb-00000001": ("negative", "a", "second", "a")}, None),
    ("a withdrawn row is off the list",
     [rec(1, 0, "filed", "fb-00000001", polarity="positive", observed="nice", desired="keep"),
      rec(2, 5, "filed", "fb-00000001", withdrawn=True)],
     {"fb-00000001": None}, None),
    ("withdrawn false puts it back",
     [rec(1, 0, "filed", "fb-00000001", polarity="positive", observed="nice", desired="keep"),
      rec(2, 5, "filed", "fb-00000001", withdrawn=True), rec(3, 6, "filed", "fb-00000001", withdrawn=False)],
     {"fb-00000001": ("positive", "nice", "keep", "nice")}, None),
    ("no observed: the title is the desired; a title said wins",
     [rec(1, 0, "filed", "fb-00000001", polarity="negative", observed="", desired="be fast"),
      rec(2, 0, "filed", "fb-00000002", polarity="negative", observed="slow", desired="", title="Speed")],
     {"fb-00000001": ("negative", "", "be fast", "be fast"), "fb-00000002": ("negative", "slow", "", "Speed")}, None),
    ("absent polarity is negative",
     [rec(1, 0, "filed", "fb-00000001", observed="slow", desired="fast")],
     {"fb-00000001": ("negative", "slow", "fast", "slow")}, None),
    ("an override folds over the producer's line and keeps its title",
     [rec(1, 0, "override", "p:1", desired="never break", title="A person's title", withdrawn=True),
      rec(2, 5, "override", "p:1", polarity="positive")],
     {}, ("positive", None, "never break", "It breaks")),
    ("an override's later edit wins field by field",
     [rec(1, 0, "override", "p:1", observed="it broke", desired="a"), rec(2, 5, "override", "p:1", desired="b")],
     {}, ("negative", "it broke", "b", "It breaks")),
]


def fold_cases(module) -> list[tuple[str, object, object]]:
    """(case, expected, what ``module``'s fold gave) for every FOLD_CASES row: the person rows, then p:1."""

    out = []
    for name, records, rows, producer in FOLD_CASES:
        mine, overrides = module.fold_feedback(records)
        got = {}
        for (track, rid), row in mine.items():
            line = module.feedback_line(row)
            got[rid] = None if line is None else (line["polarity"], line["observed"], line["desired"], line["title"])
        out.append((f"{name}: rows", rows, got))
        if producer is not None:
            line = module.apply_override(dict(PRODUCER), overrides.get(("t", "p:1")))
            out.append((f"{name}: p:1", producer, (module.polarity_of(line), line.get("observed"), line.get("desired"),
                                                    line["title"])))
    return out


class FoldTest(unittest.TestCase):
    def test_every_case(self) -> None:
        for name, want, got in fold_cases(issues):
            with self.subTest(name):
                self.assertEqual(got, want)

    def test_the_first_record_is_the_creation_and_says_who(self) -> None:
        mine, _ = issues.fold_feedback([rec(1, 0, "filed", "fb-00000001", by=AGENT, polarity="negative", observed="x"),
                                        rec(2, 30, "filed", "fb-00000001", desired="y")])
        line = issues.feedback_line(mine[("t", "fb-00000001")])
        self.assertEqual((line["reported"], line["t"], line["_by"]["agent"], line["_edited"]["ts"]),
                         ("2026-10-09T12:00:00Z", "2026-10-09T12:30:00Z", "claude-code", "2026-10-09T12:30:00Z"))
        self.assertEqual(issues.who_of(AGENT)["name"], "claude-code")

    def test_a_record_of_another_type_or_a_bad_id_is_not_feedback(self) -> None:
        bad = {**rec(2, 0, "filed", "Has Spaces", polarity="negative", observed="x")}
        claim = {**rec(1, 0, "filed", "fb-00000001", observed="x"), "type": "claim"}
        self.assertEqual(issues.fold_feedback([claim, bad]), ({}, {}))

    def test_minted_ids(self) -> None:
        ids = {issues.mint_feedback_id() for _ in range(50)}
        self.assertEqual(len(ids), 50)
        self.assertTrue(all(issues.FEEDBACK_ID.match(i) for i in ids))


#: (name, a line of issues.py's feedback fold, its replacement): each must turn a FOLD_CASES row red
MUTANTS = [
    ("an edit replaces every field", "        entry.fields.update(fields)\n", "        entry.fields = dict(fields)\n"),
    ("the first record wins", "        entry.fields.update(fields)\n", "        entry.fields = {**fields, **entry.fields}\n"),
    ("a withdrawn row stays", "    if f.get(\"withdrawn\") is True:\n        return None\n", "    if False:\n        return None\n"),
    ("an override may set the title", "        allowed = OVERRIDE_FIELDS if override else FEEDBACK_FIELDS\n",
     "        allowed = FEEDBACK_FIELDS\n"),
    ("records folded in the order read", "    ordered = sorted((r for r in records if r.get(\"type\") == \"feedback\"), "
     "key=lambda r: rules.parse_ts(r[\"ts\"]))\n", "    ordered = [r for r in records if r.get(\"type\") == \"feedback\"]\n"),
    ("a tie goes to the first", "key=lambda r: rules.parse_ts(r[\"ts\"]))\n",
     "key=lambda r: rules.parse_ts(r[\"ts\"]), reverse=True)\n"),
    ("an absent polarity is positive", "    return \"positive\" if line.get(\"polarity\") == \"positive\" else \"negative\"\n",
     "    return \"negative\" if line.get(\"polarity\") == \"negative\" else \"positive\"\n"),
    ("the override is ignored", "    if override is None:\n        return line\n", "    if True:\n        return line\n"),
]


class MutationTest(unittest.TestCase):
    def test_every_mutant_is_caught(self) -> None:
        for name, old, new in MUTANTS:
            with self.subTest(name):
                module = mutant(old, new)
                wrong = [case for case, want, got in fold_cases(module) if want != got]
                self.assertTrue(wrong, f"the mutant '{name}' survived every case")

    def test_the_original_survives_its_own_ruler(self) -> None:
        unchanged = mutant("CLEAN_DAYS = 3", "CLEAN_DAYS = 3")
        self.assertEqual([c for c, w, g in fold_cases(unchanged) if w != g], [])


# ---------------------------------------------------------------- vt state over the fixture

#: fixtures/feedback/make_feedback.py's table: id -> (filed_as, polarity or None when the line says none, observed,
#: desired, filed by, edited) for the rows it adds; the issues fixture's other rows keep their PEP 0016 states.
EMBED = "![[../attachments/" + hashlib.sha256(bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000" "1f15c4890000000d49444154789c6360f8cf00000301010018dd8db00000000049454e44ae426082")).hexdigest()[:32] + ".png]]"
ROWS = {
    "checkout:one-click-pay": ("vt-issue/1", "positive", "Paying with a saved card took one tap and under a second.",
                               "Keep it at one tap and under a second.", None, None),
    "onboarding:too-many-steps": ("vt-issue/1", None, "Onboarding asks for seven steps before the first screen.",
                                  "Three steps at most: email, password, done.", None, "owner"),
    "fb-0000a001": ("person", "negative", "The checkout button sits below the fold on a phone.", "", "Owner", None),
    "fb-0000a002": ("person", "positive", "The receipt email arrives within seconds.", f"Keep it that fast.\n\n{EMBED}", "Owner", None),
    "fb-0000a003": ("person", "negative", "Error messages say “Something went wrong”.",
                    "Name what failed, and the one thing to try next.", "Owner", None),
    # PEP 0020: a row found in a transcript, and a row of pictures alone
    "fb-0000a006": ("person", "negative", "The checkout button is below the fold on my phone again", "", "vt feedback mine", None),
    "fb-0000a007": ("person", None, EMBED, "", "Owner", None),
    "fb-0000a005": ("person", "negative", f"Search results jump when their images load.\n\n{EMBED}",
                    "Reserve each image's box so nothing moves.", "claude-code", None),
}


class FixtureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.result = state.compute(context())
        cls.block = cls.result["state"]["issues"]
        cls.rows = {row["id"]: row for row in cls.block["items"]}

    def test_every_feedback_row(self) -> None:
        got = {i: (r["filed_as"], r.get("polarity"), r.get("observed"), r.get("desired"),
                   (r.get("filed_by") or {}).get("name"), (r.get("edited") or {}).get("by"))
               for i, r in self.rows.items() if i in ROWS or r["filed_as"] == "person"}
        self.assertEqual(got, ROWS)

    def test_a_withdrawn_row_is_off_the_list_and_its_note_stays(self) -> None:
        self.assertNotIn("fb-0000a004", self.rows)
        self.assertEqual([x["id"] for x in self.block["withdrawn"]], ["fb-0000a004"])
        self.assertTrue(any("id: fb-0000a004\n" in p.read_text(encoding="utf-8") for p in (FIX / "spaces" / "demo" / "feedback").glob("*.md")))

    def test_a_persons_row_is_an_issue_like_any_other(self) -> None:
        row = self.rows["fb-0000a001"]
        self.assertEqual((row["kind"], row["proof"]["state"], row["work"]["state"], row["reported"], row["title"]),
                         ("feedback", "unguarded", "ready", "2026-10-09T12:00:00Z",
                          "2026-10-09 The checkout button sits below the fold on a phone"))
        counts = self.block["counts"]
        self.assertEqual((counts["total"], counts["solved"], counts["kinds"]["feedback"]), (15, 1, 8))

    def test_the_override_keeps_the_producers_proof(self) -> None:
        row = self.rows["onboarding:too-many-steps"]
        self.assertEqual((row["proof"]["state"], row["work"]["state"], row["title"], row["edited"]["ts"]),
                         ("green", "done", "Onboarding asks for too many steps", "2026-10-09T11:30:00Z"))

    def test_the_documents_validate_with_both_validators(self) -> None:
        docs = [(json.loads(state.dumps_doc(self.result["state"])), "vt-state-1")]
        docs += [(json.loads(state.dumps_doc(d)), "vt-state-track-1") for d in self.result["tracks"].values()]
        for doc, name in docs:
            with self.subTest(name):
                self.assertEqual([str(e) for e in schema.validator(name).errors(doc)], [])
                if Oracle is not None:
                    strict = json.loads((REPO / "schemas" / f"{name}.schema.json").read_text(encoding="utf-8"))
                    self.assertEqual([e.message for e in Oracle(strict).iter_errors(doc)], [])

    def test_vt_check_strict_passes_the_fixture(self) -> None:
        done = subprocess.run(["python3", "-m", "vibetracks", "check", "--strict", str(FIX / "spaces" / "demo")],
                              capture_output=True, text=True, cwd=REPO, timeout=120)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("0 errors · 0 warnings", done.stdout)


class UnchangedTest(unittest.TestCase):
    """A space without feedback: its bundle is byte for byte what it was before PEP 0018."""

    def test_the_issues_bundle_is_byte_identical(self) -> None:
        from tests.test_issues import context as issues_context  # noqa: PLC0415

        fresh = state.bundle_files(state.compute(issues_context()))
        committed = REPO / "storybook" / "fixtures" / "bundle-issues"
        for rel in ("state.json", "tracks/t-app.json", "bundle.json"):
            with self.subTest(rel):
                self.assertEqual(fresh[rel], (committed / rel).read_text(encoding="utf-8"))
        items = json.loads(fresh["state.json"])["issues"]["items"]
        self.assertFalse([k for x in items for k in ("polarity", "observed", "desired", "filed_by", "edited") if k in x])

    def test_the_golden_bundle_has_no_issues(self) -> None:
        golden = json.loads((REPO / "fixtures" / "expected" / "bundle" / "state.json").read_text(encoding="utf-8"))
        self.assertNotIn("issues", golden)


# ---------------------------------------------------------------- the contracts


ISSUE = {"schema": "vt-issue/1", "id": "checkout:one-click-pay", "t": "2026-10-09T10:00:00Z", "kind": "feedback",
         "title": "One-click pay feels instant", "reported": "2026-10-09T10:00:00Z", "source": "feedback/1.md"}
RECORD = {"schema": "vt-record/1", "id": "rec-000001", "ts": "2026-10-09T10:00:00Z", "host": HOST, "type": "feedback",
          "track": "arm", "by": {"person": "owner@example.com", "via": "page"}, "kind": "filed",
          "target": {"kind": "issue", "id": "fb-0000abcd"}, "polarity": "negative", "observed": "slow", "desired": ""}


class SchemaTest(unittest.TestCase):
    def check(self, name: str, doc: dict, valid: bool) -> None:
        self.assertEqual(schema.validator(name).errors(doc) == [], valid, schema.validator(name).errors(doc))
        if Oracle is not None:
            strict = json.loads((REPO / "schemas" / f"{name}.schema.json").read_text(encoding="utf-8"))
            self.assertEqual(not list(Oracle(strict).iter_errors(doc)), valid)

    def test_vt_issue_1_gains_polarity_observed_desired(self) -> None:
        self.check("vt-issue-1", ISSUE, True)
        self.check("vt-issue-1", {**ISSUE, "polarity": "positive", "observed": "fast", "desired": "keep it"}, True)
        for broken in ({"polarity": "meh"}, {"observed": 3}, {"desired": "x" * 2001}):
            with self.subTest(broken=broken):
                self.check("vt-issue-1", {**ISSUE, **broken}, False)

    def test_a_feedback_record(self) -> None:
        self.check("vt-record-1", RECORD, True)
        self.check("vt-record-1", {**RECORD, "observed": "", "desired": "be fast", "title": "Speed"}, True)
        self.check("vt-record-1", {k: v for k, v in RECORD.items() if k not in ("polarity", "observed", "desired")}
                   | {"withdrawn": True}, True)
        self.check("vt-record-1", {**RECORD, "kind": "override", "target": {"kind": "issue", "id": "login:timeout"}}, True)
        for broken in ({"kind": "lease"}, {"kind": None}, {"target": {"kind": "test", "id": "x"}}, {"polarity": "meh"},
                       {"withdrawn": "yes"}, {"observed": "x" * 2001}):
            with self.subTest(broken=broken):
                self.check("vt-record-1", {k: v for k, v in {**RECORD, **broken}.items() if v is not None}, False)
        self.check("vt-record-1", {k: v for k, v in RECORD.items() if k != "target"}, False)
        self.check("vt-record-1", {**RECORD, "kind": "override", "title": "x"}, False)
        self.check("vt-record-1", {**RECORD, "kind": "override", "withdrawn": True}, False)


# ---------------------------------------------------------------- act/feedback


class ActTest(unittest.TestCase):
    """POST act/feedback over the feedback fixture's bundle: the guards act/set has, and the feedback rules."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.server = self.start()

    def start(self, capabilities: dict | None = None) -> Server:
        # WHY a copy: a write lands in the row's note (PEP 0023)
        self.space = self.root / f"space-{len(list(self.root.iterdir()))}"
        shutil.copytree(FIX / "spaces" / "demo", self.space)
        server = Server(self.root / f"server-{len(list(self.root.iterdir()))}", capabilities, spaces=[f"demo={self.space}"])
        self.addCleanup(server.close)
        shutil.rmtree(server.bundle)
        shutil.copytree(BUNDLE, server.bundle)
        if capabilities is not None:
            data = json.loads((server.bundle / "bundle.json").read_text(encoding="utf-8"))
            data["capabilities"] = capabilities
            (server.bundle / "bundle.json").write_text(json.dumps(data), encoding="utf-8")
        return server

    def note(self, rid: str) -> Path:
        return next(p for p in (self.space / "feedback").glob("*.md") if f"id: {rid}\n" in p.read_text(encoding="utf-8"))

    def test_a_new_row_is_a_new_note_with_a_minted_id(self) -> None:
        status, body = self.server.act("feedback", {"track": "t-shop", "polarity": "negative", "observed": "  slow ", "desired": "fast"})
        self.assertEqual(status, 202, body)
        self.assertEqual(self.server.spooled(), [], "the file is the write: no record")
        self.assertTrue(issues.FEEDBACK_ID.match(body["issue"]))
        text = self.note(body["issue"]).read_text(encoding="utf-8")
        self.assertIn("polarity: negative\n", text)
        self.assertIn("from: Owner\nfiled_by: Owner\nwords: exact\ntracks:\n  - t-shop\n", text)
        self.assertIn("# Observed\n\n  slow\n\n# Desired\n\nfast\n\n# Why\n", text)

    def test_an_edit_lands_in_the_note_and_touches_nothing_else(self) -> None:
        path = self.note("fb-0000a001")
        before = path.read_text(encoding="utf-8")
        status, body = self.server.act("feedback", {"track": "t-shop", "id": "fb-0000a001", "desired": "Keep it in view"})
        self.assertEqual(status, 202, body)
        self.assertEqual(path.read_text(encoding="utf-8"), before.replace("# Desired\n", "# Desired\n\nKeep it in view\n", 1))
        status, body = self.server.act("feedback", {"track": "t-shop", "id": "fb-0000a002", "polarity": "negative"})
        self.assertEqual(status, 202, body)
        self.assertIn("polarity: negative", self.note("fb-0000a002").read_text(encoding="utf-8"))
        self.assertEqual(self.server.act("feedback", {"track": "t-shop", "id": "fb-0000a002", "withdrawn": True})[0], 202)
        self.assertIn("withdrawn: true", self.note("fb-0000a002").read_text(encoding="utf-8"))
        self.assertEqual(self.server.spooled(), [])

    def test_an_edit_that_names_what_it_read_is_refused_when_the_note_moved(self) -> None:
        # the Sheet saves as you type: `was` is the section as the editor loaded it, and a note that holds anything else now is not written over
        path = self.note("fb-0000a001")
        status, body = self.server.act("feedback", {"track": "t-shop", "id": "fb-0000a001", "desired": "Mine", "was": {"desired": ""}})
        self.assertEqual(status, 202, body)
        after_first = path.read_text(encoding="utf-8")
        self.assertIn("# Desired\n\nMine\n", after_first)
        path.write_text(after_first.replace("Mine", "Theirs"), encoding="utf-8")
        moved = path.read_text(encoding="utf-8")
        status, body = self.server.act("feedback", {"track": "t-shop", "id": "fb-0000a001", "desired": "Mine again", "was": {"desired": "Mine"}})
        self.assertEqual(status, 409, body)
        self.assertIn("Desired changed on disk", body["error"])
        self.assertIn("Theirs", body["error"], "it says what the note holds now")
        self.assertEqual(path.read_text(encoding="utf-8"), moved, "nothing was written")
        status, body = self.server.act("feedback", {"track": "t-shop", "id": "fb-0000a001", "desired": "Theirs and more", "was": {"desired": "Theirs\n"}})
        self.assertEqual(status, 202, "a section read as it is now, blank lines aside, is not stale")
        for bad in ({"desired": 3}, {"polarity": "x"}, "text"):
            self.assertEqual(self.server.act("feedback", {"track": "t-shop", "id": "fb-0000a001", "desired": "x", "was": bad})[0], 400)

    def test_a_producers_row_stays_its_producers_an_override_is_a_record(self) -> None:
        status, body = self.server.act("feedback", {"track": "t-shop", "id": "checkout:one-click-pay", "desired": "Keep it"})
        self.assertEqual(status, 202, body)
        record = next(r for r in self.server.spooled() if r["id"] == body["record"])
        self.assertEqual((record["kind"], record["target"]["id"], record["desired"]), ("override", "checkout:one-click-pay", "Keep it"))
        self.assertEqual(schema.validator("vt-record-1").errors(record), [])

    def test_the_panel_saves_a_whole_note_only_over_what_it_read(self) -> None:
        path = self.note("fb-0000a001")
        text = path.read_text(encoding="utf-8")
        rev = hashlib.sha256(text.encode("utf-8")).hexdigest()
        status, body = self.server.act("note", {"id": "fb-0000a001", "text": text + "\nMore.\n", "rev": rev})
        self.assertEqual(status, 202, body)
        self.assertEqual(body["rev"], hashlib.sha256((text + "\nMore.\n").encode("utf-8")).hexdigest())
        status, body = self.server.act("note", {"id": "fb-0000a001", "text": "an old copy", "rev": rev})
        self.assertEqual(status, 409, "a save over a file that moved is refused")
        self.assertIn("More.", body["text"], "and it hands back what the file holds")
        self.assertIn("More.", path.read_text(encoding="utf-8"))
        self.assertEqual(self.server.act("note", {"id": "fb-0000ffff", "text": "x", "rev": rev})[0], 404)

    def test_new_asks_for_a_blank_row_by_name(self) -> None:
        status, body = self.server.act("feedback", {"track": "t-shop", "blank": True})
        self.assertEqual(status, 202, body)
        self.assertTrue(body["issue"].startswith("fb-"))

    def test_refused(self) -> None:
        cases = [({"track": "t-shop", "polarity": "negative", "observed": "", "desired": "  "}, 400, "both boxes empty"),
                 ({"track": "t-shop", "blank": False}, 400, "blank is true"),
                 ({"track": "t-shop", "id": "fb-0000a001", "blank": True}, 400, "blank is true"),
                 ({"track": "t-shop", "polarity": "meh", "observed": "x"}, 400, "polarity"),
                 ({"track": "t-shop", "polarity": "negative", "observed": "x", "cmd": "rm"}, 400, "unknown"),
                 ({"track": "t-shop", "id": "fb-0000ffff", "desired": "x"}, 404, "no feedback"),
                 ({"track": "nope", "polarity": "negative", "observed": "x"}, 404, "no track"),
                 ({"track": "t-shop", "id": "checkout:one-click-pay", "withdrawn": True}, 409, "never withdrawn"),
                 ({"track": "t-shop", "polarity": "negative", "observed": "x", "withdrawn": True}, 400, "withdrawn")]
        for payload, want, words in cases:
            with self.subTest(payload=payload):
                status, body = self.server.act("feedback", payload)
                self.assertEqual(status, want, body)
                self.assertIn(words, body["error"])
        self.assertEqual(self.server.spooled(), [])

    def test_the_token_the_origin_and_the_capability(self) -> None:
        payload = {"track": "t-shop", "polarity": "positive", "observed": "fast", "desired": "keep it"}
        for kwargs in ({"token": None}, {"token": "not-the-token"}, {"origin": "https://evil.example"}, {"origin": None}):
            with self.subTest(**kwargs):
                status, body = self.server.act("feedback", payload, **kwargs)
                self.assertEqual(status, 403, body)
        self.assertEqual(self.server.spooled(), [])
        read_only = self.start({"rename": True, "answer": True})
        status, body = read_only.act("feedback", payload)
        self.assertEqual(status, 403, body)
        self.assertIn("'edit'", body["error"])
        self.assertEqual(read_only.spooled(), [])


# ---------------------------------------------------------------- vt feedback, end to end


class CliTest(TwoMachines):
    def test_add_edit_withdraw_and_vt_state_shows_it(self) -> None:
        added = self.ws.json("feedback", "arm", "add", "--negative", "--observed", "The arm overshoots", "--desired", "Stop within 2 mm", agent="s-1")
        rid = added["id"]
        self.assertTrue(issues.FEEDBACK_ID.match(rid))
        note = Path(added["path"])
        self.assertEqual(note.parent, self.work / "feedback")
        text = note.read_text(encoding="utf-8")
        self.assertIn("polarity: negative\n", text)
        self.assertIn("from: AI\nfiled_by: fake\nwords: ai\ntracks:\n  - arm\n", text, "an agent's own words are marked so")
        self.assertIn("reacting_to: \"fake:s-1\"\n", text)
        positive = self.ws.json("feedback", "arm", "add", "--positive", "--observed", "Homing is quick", "--desired", "")
        self.assertIn("from: ", Path(positive["path"]).read_text(encoding="utf-8"))
        loose = self.ws.json("feedback", "add", "--observed", "No track at all")
        self.assertIn("tracks: []\n", Path(loose["path"]).read_text(encoding="utf-8"), "an untagged row is just a row")
        self.ws.json("feedback", "edit", rid, "--desired", "Stop within 1 mm")
        self.assertIn("# Desired\n\nStop within 1 mm\n", note.read_text(encoding="utf-8"))
        override = self.ws.json("feedback", "arm", "edit", "grasp:slip", "--desired", "Never slip")
        self.assertEqual(override["kind"], "override")
        self.ws.json("feedback", "withdraw", positive["id"])
        self.assertIn("withdrawn: true", Path(positive["path"]).read_text(encoding="utf-8"))
        for bad in (("feedback", "arm", "add", "--negative", "--observed", "", "--desired", " "),
                    ("feedback", "edit", "fb-0000ffff", "--desired", "x"),          # not a row of mine
                    ("feedback", "edit", rid),                                      # nothing to set
                    ("feedback", "arm", "withdraw", "grasp:slip"),                  # a producer's row
                    ("feedback", "nope", "add", "--negative", "--observed", "x")):
            with self.subTest(bad=bad):
                self.assertEqual(self.ws.vt(*bad).returncode, 1, self.ws.vt(*bad).stderr)
        self.drain(self.ws)
        check = self.ws.vt("check", "--strict", str(self.work))
        self.assertEqual(check.returncode, 0, check.stdout)
        doc = json.loads(self.ws.ok("state", "--json"))
        rows = {r["id"]: r for r in (doc.get("issues") or {}).get("items", [])}
        self.assertEqual(sorted(rows), sorted([rid, loose["id"]]), "the withdrawn row is off the list; an override of no row adds none")
        row = rows[rid]
        self.assertEqual((row["filed_as"], row["polarity"], row["observed"], row["desired"], row["filed_by"]["name"], row["track"], row["tracks"]),
                         ("person", "negative", "The arm overshoots", "Stop within 1 mm", "fake", "arm", ["arm"]))
        self.assertIsNone(rows[loose["id"]]["track"])
        self.assertEqual([x["id"] for x in doc["issues"]["withdrawn"]], [positive["id"]])

    def test_an_agent_comments_beside_his_words_and_never_rewrites_them(self) -> None:
        added = self.ws.json("feedback", "arm", "add", "--observed", "His exact words", "--words", "exact", agent="s-1")
        note = Path(added["path"])
        self.assertEqual(self.ws.vt("feedback", "edit", added["id"], "--observed", "Tidier words", agent="s-1").returncode, 1)
        self.assertIn("His exact words", note.read_text(encoding="utf-8"))
        self.ws.json("feedback", "edit", added["id"], "--comment", "Looks like a repeat.", agent="s-1")
        text = note.read_text(encoding="utf-8")
        self.assertRegex(text, r"# Why\n\n> \[!ai\] fake, \d{4}-\d\d-\d\d\n> Looks like a repeat\.\n$")
        self.assertIn("His exact words", text)


# ---------------------------------------------------------------- the page's seam


def node(script: str, doc: dict, module: str) -> object:
    code = ("const m = require(process.argv[1]); let s = ''; process.stdin.on('data', (b) => { s += b });"
            f"process.stdin.on('end', () => {{ const doc = JSON.parse(s); process.stdout.write(JSON.stringify({script})); }})")
    out = subprocess.run(["node", "-e", code, str(STATIC / module)], input=json.dumps(doc), capture_output=True,
                         text=True, check=True)
    return json.loads(out.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class PageSeamTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.state = state.compute(context())["state"]

    def test_the_name_column_reads_and_a_row_counts_once_per_track(self) -> None:
        doc = {"issues": {"items": [dict(item, title=title, tracks=tracks, observed=observed, desired="") for item, (title, tracks, observed) in zip(self.state["issues"]["items"], [
            ("2026-10-31 even just the way you like drag", ["data-ui"], "words"),
            ("2026-10-31 fb-6ecca8a", ["a", "b"], "![[../attachments/x.png]]\n\n# Heading\nthe first words"),
            ("2026-10-31 why do it look so bad now in vibetracks？", [], "words"),
            ("2026-10-31 fb-00000001", [], ""),
            ("A producer's own title", ["data-ui"], "words"),
        ])]}}
        rows = {r["title"]: r for r in node("m.dataset(doc, null).rows", doc, "feedback.js")}
        self.assertEqual(rows["even just the way you like drag"]["byTrack"], "data-ui", "the date is the Added column's")
        self.assertEqual(rows["Heading the first words"]["byTrack"], "mixed", "a filename that says nothing gives way to the row's first words, no embed in them")
        self.assertEqual(rows["why do it look so bad now in vibetracks?"]["byTrack"], "none")
        self.assertEqual(rows["Untitled"]["byTrack"], "none")
        self.assertIn("A producer's own title", rows)

    def test_the_tabs_rows_newest_first_and_the_open_negatives(self) -> None:
        rows = node("m.rowsOf(doc, 't-shop')", self.state, "feedback.js")
        reported = [r["reported"] for r in rows]
        self.assertEqual(reported, sorted(reported, reverse=True))
        self.assertEqual(rows[0]["id"], "fb-0000a007")
        self.assertEqual(node("m.openNegatives(m.rowsOf(doc, 't-shop'))", self.state, "feedback.js"), 11, "a note that says no polarity is not called negative")
        by = {r["id"]: r for r in rows}
        self.assertEqual(by["fb-0000a001"]["status"], "unguarded · ready")
        self.assertEqual(by["cart:total-rounds-down"]["status"], "closed · done")
        self.assertEqual((by["cart:total-rounds-down"]["observed"], by["cart:total-rounds-down"]["observedIsTitle"]),
                         ("The cart total drops the cents", True), "a producer's line with no observed shows its title")
        self.assertEqual(by["fb-0000a005"]["source"], "claude-code")
        self.assertEqual(by["stale-producers-nightly"]["source"], "vt state")
        self.assertEqual(node("m.rowsOf(doc, 't-shop').filter((r) => r.polarity === 'positive').map((r) => r.id)", self.state, "feedback.js"),
                         ["fb-0000a002", "checkout:one-click-pay"])
        self.assertEqual(node("m.rowsOf(doc, 'nope')", self.state, "feedback.js"), [])
        self.assertEqual(node("m.rowsOf(doc, 't-shop')", {"tracks": []}, "feedback.js"), [])

    def test_the_global_tables_polarity_observed_desired(self) -> None:
        data = node("m.issuesDataset(doc)", self.state, "issues.js")
        rows = {r["issue"]: r for r in data["rows"]}
        self.assertEqual((rows["fb-0000a002"]["polarity"], rows["fb-0000a001"]["polarity"], rows["cart:total-rounds-down"]["polarity"]),
                         ("+", "−", "−"))
        self.assertEqual(rows["fb-0000a001"]["desired"], "")
        self.assertIsNone(rows["cart:total-rounds-down"]["observed"])
        self.assertLessEqual({"polarity", "observed", "desired"}, set(data["properties"]))


if __name__ == "__main__":
    unittest.main()
