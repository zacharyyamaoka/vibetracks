"""The raw file (PEP 0020): one plain table per track, edited with no tool, the same data the page and the CLI use.

Zach, 2026-10-30: "I do get full control of the file... I like excel how raw bones it is but then also I can be as hands
off as I want." Every expectation here is written by hand from the rule in core/rawfile.py's docstring, never read back.

The compare is mutation-tested: :class:`MutationTest` rewrites one line of ``compare`` at a time and requires
:data:`CASES` to catch each.
"""

from __future__ import annotations

import csv
import io
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path

from vibetracks.core import rawfile
from vibetracks.core.rawfile import FEEDBACK, compare, parse, render, rev_of, stamp_of

from .test_core_records import TwoMachines

CELLS = {"id": "fb-00000001", "polarity": "negative", "observed": "slow", "observed_media": "", "desired": "fast",
         "desired_media": "", "repeat_of": "", "conflicts": "", "became": "", "link": "", "filed": "2026-10-09T12:00:00Z",
         "status": "unguarded · ready"}
SECOND = {**CELLS, "id": "fb-00000002", "observed": "ugly", "desired": "calm"}
THIRD = {**CELLS, "id": "fb-00000003", "observed": "late", "desired": "early"}
FOURTH = {**CELLS, "id": "fb-00000004", "observed": "loud", "desired": "quiet"}
ROWS = {r["id"]: r for r in (CELLS, SECOND, THIRD, FOURTH)}


def text_of(rows, ids=None, rev=True, stamp=None, drop=()):
    """A file by hand: csv writer, header, the rows; ``rev`` False leaves the rev cells empty."""

    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow([*FEEDBACK.columns, f"rev {stamp or stamp_of(ids if ids is not None else ROWS)}"])
    for cells in rows:
        writer.writerow([*(cells.get(c, "") for c in FEEDBACK.columns), rev_of(FEEDBACK, cells) if rev else ""])
    return buffer.getvalue()


def edited(rows_text: str, old: str, new: str) -> bytes:
    assert old in rows_text
    return rows_text.replace(old, new).encode("utf-8")


# (case, the file's bytes, what compare must say: edits {id: {column: value}}, new row count, gone ids, problem lines)
CASES = [
    ("an untouched file says nothing", text_of(ROWS.values()).encode(), {}, 0, [], []),
    ("a cell changed is an edit of that cell alone", edited(text_of(ROWS.values()), ",fast,", ",under a second,"),
     {"fb-00000001": {"desired": "under a second"}}, 0, [], []),
    ("a row with no id is a new row", (text_of(ROWS.values()) + ",positive,nice,,keep,,,,,,,,\n").encode(), {}, 1, [], []),
    ("a short new row is fine: a person types only what they mean",
     (text_of(ROWS.values()) + ",,just this\n").encode(), {}, 1, [], []),
    ("a short row with an id changes only the cells it holds", (text_of([SECOND, THIRD, FOURTH]) + "fb-00000001,positive\n").encode(),
     {"fb-00000001": {"polarity": "positive"}}, 0, [], []),
    ("a new row saying nothing is a problem naming its line", (text_of(ROWS.values()) + ",negative,,,,,,,,,,,\n").encode(),
     {}, 0, [], [6]),
    ("a line deleted from a current file is gone", text_of([CELLS, THIRD, FOURTH]).encode(), {}, 0, ["fb-00000002"], []),
    ("a line missing from a stale copy was never seen: it is not gone",
     text_of([CELLS, THIRD, FOURTH], ids=["fb-00000001", "fb-00000003", "fb-00000004"]).encode(), {}, 0, [], []),
    ("three of four rows gone at once is held", text_of([CELLS]).encode(), {}, 0, [], [1]),
    ("an id on two lines is a problem at the second", (text_of(ROWS.values()) + text_of([CELLS]).split("\n", 1)[1]).encode(),
     {}, 0, [], [6]),
    ("an unknown id is a problem", (text_of(ROWS.values()) + "fb-99999999,negative,x,,y,,,,,,,,abcd1234\n").encode(),
     {}, 0, [], [6]),
    ("a comma with no quotes: more cells than the header", edited(text_of(ROWS.values()), ",fast,", ",fast, really,"),
     {}, 0, [], [2]),
    ("a bad polarity names its line", edited(text_of([CELLS, SECOND, THIRD, FOURTH]), "fb-00000002,negative", "fb-00000002,meh"),
     {}, 0, [], [3]),
    ("both boxes emptied: a problem, the row is kept", edited(text_of(ROWS.values()), ",slow,,fast,", ",,,,"),
     {}, 0, [], [2]),
    ("a row changed elsewhere after this copy: held, naming the line",
     edited(text_of([{**CELLS, "desired": "older"}, SECOND, THIRD, FOURTH]), ",older,", ",mine,"), {}, 0, [], [2]),
    ("the same, with its rev cleared: applied", text_of([{**CELLS, "desired": "mine"}, SECOND, THIRD, FOURTH], rev=False).encode(),
     {"fb-00000001": {"desired": "mine"}}, 0, [], []),
    ("an old copy of a row nobody touched here reverts nothing",
     text_of([{**CELLS, "desired": "older"}, SECOND, THIRD, FOURTH]).encode(), {}, 0, [], []),
    ("an unclosed quote stops the whole file, naming where it opened",
     (text_of(ROWS.values()) + ',negative,"never closed,,x,,,,,,,,\n').encode(), {}, 0, [], [6]),
    ("a quote that runs on to the next quote names where it opened, not where it broke",
     edited(text_of([CELLS, {**SECOND, "desired": "with, a comma"}, THIRD, FOURTH]), "fb-00000001,negative,slow", 'fb-00000001,negative,"slow'),
     {}, 0, [], [2]),
    ("no header", b"nothing,here\n1,2\n", {}, 0, [], [1]),
    ("not UTF-8", text_of(ROWS.values()).encode() + b"\xff\xfe,bad\n", {}, 0, [], [6]),
    ("a CRLF file with a BOM reads the same", b"\xef\xbb\xbf" + text_of(ROWS.values()).replace("\n", "\r\n").encode(), {}, 0, [], []),
    ("a semicolon file reads the same", text_of(ROWS.values()).replace(",", ";").encode(), {}, 0, [], []),
]


def run_case(module, raw: bytes):
    table = module.FEEDBACK
    parsed = module.parse(raw, table)
    folder = Path(tempfile.gettempdir())
    check = lambda row, rid: module._check_feedback(row, rid, ROWS, folder)  # noqa: E731
    return module.compare(table, parsed, ROWS, ROWS, check=check)


class CompareTest(unittest.TestCase):
    def test_cases(self) -> None:
        for name, raw, edits, new, gone, problems in CASES:
            with self.subTest(name):
                diff = run_case(rawfile, raw)
                self.assertEqual({e.id: e.changed for e in diff.edits}, edits)
                self.assertEqual(len(diff.new), new)
                self.assertEqual(diff.gone, gone)
                self.assertEqual([line for line, _ in diff.problems], problems, diff.problems)

    def test_a_problem_says_what_to_do(self) -> None:
        held = next(c for c in CASES if c[0].startswith("a row changed elsewhere"))
        said = run_case(rawfile, held[1]).problems[0][1]
        self.assertIn("clear its rev cell", said)
        said = run_case(rawfile, (text_of(ROWS.values()) + ',negative,"never closed\n').encode()).problems[0][1]
        self.assertIn("double quote", said)

    def test_a_multi_line_cell_keeps_the_next_rows_line_numbers(self) -> None:
        rows = [{**CELLS, "observed": "one\ntwo\nthree"}, {**SECOND, "desired": "meh"}]
        current = {r["id"]: r for r in rows}
        raw = render(FEEDBACK, current).decode("utf-8").replace(",meh,", ",better,").encode("utf-8")
        parsed = parse(raw, FEEDBACK)
        self.assertEqual([r.line for r in parsed.rows], [2, 5])
        self.assertEqual({e.id: e.line for e in compare(FEEDBACK, parsed, current).edits}, {"fb-00000002": 5})

    def test_own_last_edit_in_a_copy_held_open_is_no_conflict(self) -> None:
        """A spreadsheet never reloads, so its second save of a row still carries the first rev; that is not a conflict."""

        was = {**CELLS, "desired": "first save"}
        raw = edited(text_of([CELLS]), ",fast,", ",second save,")
        current = {CELLS["id"]: was}
        self.assertTrue(compare(FEEDBACK, parse(raw, FEEDBACK), current).problems)
        diff = compare(FEEDBACK, parse(raw, FEEDBACK), current, own_last=lambda rid: True)
        self.assertEqual(diff.problems, [])
        self.assertEqual(diff.edits[0].changed, {"desired": "second save"})


class RenderTest(unittest.TestCase):
    def test_round_trip_with_commas_quotes_newlines(self) -> None:
        hard = {**CELLS, "observed": 'a, "b"\nline two — é', "desired": "=SUM(A1)"}
        raw = render(FEEDBACK, {hard["id"]: hard})
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"), "a BOM, so Excel reads it as UTF-8")
        parsed = parse(raw, FEEDBACK)
        self.assertEqual(parsed.rows[0].cells["observed"], hard["observed"])
        self.assertEqual(parsed.rows[0].cells["desired"], "=SUM(A1)", "text is stored as typed")
        self.assertTrue(compare(FEEDBACK, parsed, {hard["id"]: hard}).quiet)

    def test_a_persons_order_and_own_columns_survive(self) -> None:
        raw = render(FEEDBACK, ROWS).decode("utf-8-sig")
        lines = raw.strip().split("\n")
        table = list(csv.reader(io.StringIO(raw)))
        table[0].append("my notes")
        for row in table[1:]:
            row.append(f"note {row[0]}")
        table[1:] = list(reversed(table[1:]))
        buffer = io.StringIO()
        csv.writer(buffer, lineterminator="\n").writerows(table)
        parsed = parse(buffer.getvalue().encode("utf-8"), FEEDBACK)
        self.assertEqual(parsed.extra_columns, ["my notes"])
        new = {**ROWS, "fb-00000005": {**CELLS, "id": "fb-00000005"}}
        again = list(csv.reader(io.StringIO(render(FEEDBACK, new, parsed).decode("utf-8-sig"))))
        self.assertEqual([r[0] for r in again[1:]], ["fb-00000004", "fb-00000003", "fb-00000002", "fb-00000001", "fb-00000005"])
        self.assertIn("my notes", again[0])
        self.assertEqual(again[1][again[0].index("my notes")], "note fb-00000004")
        self.assertEqual(len(lines), 5)

    def test_a_file_written_is_quiet_against_its_rows(self) -> None:
        self.assertTrue(compare(FEEDBACK, parse(render(FEEDBACK, ROWS), FEEDBACK), ROWS).quiet)

    def test_spec_cells_read_back_as_the_cli_takes_them(self) -> None:
        item = {"id": "VT-1.1", "verb": "shall", "statement": "It shall.", "verify": "kpi", "status": "active",
                "kpi": {"id": "lag", "op": "between", "low": 1, "high": 2}, "tests": [],
                "sources": [{"kind": "quote", "text": "said it"}, {"kind": "feedback", "ref": "fb-1", "auto": True},
                            {"kind": "url", "ref": "https://x.dev"}]}
        cells = rawfile.spec_cells(item)
        self.assertEqual(cells["kpi"], "lag between 1 2")
        self.assertEqual(cells["sources"], "quote:said it\nurl:https://x.dev", "an automatic source is vt state's, not typed")


class MutationTest(unittest.TestCase):
    """One-line mutants of ``compare``, each loaded as a module; :data:`CASES` must catch every one."""

    MUTANTS = [
        ("an untouched row counts as edited", "        if mine == row.rev or mine == now:\n            continue",
         "        if False:\n            continue"),
        ("a stale edit is applied, never held", "        if row.rev and row.rev != now and not own_last(rid):",
         "        if False:"),
        ("a stale copy's missing rows are gone", "    if parsed.has_rev_column and parsed.stamp == stamp_of(current):",
         "    if parsed.has_rev_column:"),
        ("a mass delete is taken", "        if len(missing) >= GONE_HELD and len(missing) * 2 > len(current):",
         "        if False:"),
        ("an unknown id is taken for a new row", "        if have is None:\n            if rid in set(withdrawn)",
         "        if False:\n            if rid in set(withdrawn)"),
        ("a duplicate id passes", "        if rid in seen:\n            out.problems.append((row.line, f\"id {rid}",
         "        if False:\n            out.problems.append((row.line, f\"id {rid}"),
        ("a new row is not checked", "            why = check(row, None) if check else None",
         "            why = None"),
    ]

    def test_every_mutant_is_caught(self) -> None:
        source = Path(rawfile.__file__).read_text(encoding="utf-8")
        for name, old, new in self.MUTANTS:
            with self.subTest(name):
                self.assertEqual(source.count(old), 1, f"the mutation's line is not in rawfile.py once: {old!r}")
                module = types.ModuleType("rawfile_mutant")
                module.__package__ = "vibetracks.core"
                sys.modules["rawfile_mutant"] = module      # dataclasses read their module back
                self.addCleanup(sys.modules.pop, "rawfile_mutant", None)
                exec(compile(source.replace(old, new), "rawfile_mutant.py", "exec"), module.__dict__)  # noqa: S102
                failed = []
                for case, raw, edits, count, gone, problems in CASES:
                    try:
                        diff = run_case(module, raw)
                    except TypeError:
                        failed.append(case)                 # it fell over: caught as surely as a wrong answer
                        continue
                    got = ({e.id: e.changed for e in diff.edits}, len(diff.new), diff.gone, [line for line, _ in diff.problems])
                    if got != (edits, count, gone, problems):
                        failed.append(case)
                self.assertTrue(failed, f"no case caught: {name}")


class HandEditEndToEnd(TwoMachines):
    """A real machine: ``vt tick`` is the pass; nothing here calls absorb by hand."""

    def setUp(self) -> None:
        super().setUp()
        self.ws.ok("feedback", "arm", "add", "--negative", "--observed", "It is slow.", "--desired", "Fast.")
        self.ws.ok("tick")
        self.file = self.work / "feedback" / "arm.csv"

    def state(self, machine=None):
        machine = machine or self.ws
        return json.loads((machine.home / ".vibetracks" / "bundle" / "state.json").read_text(encoding="utf-8"))

    def doc(self, machine=None):
        machine = machine or self.ws
        return json.loads((machine.home / ".vibetracks" / "bundle" / "tracks" / "arm.json").read_text(encoding="utf-8"))

    def rows(self, machine=None):
        return {x["id"]: x for x in self.state(machine).get("issues", {}).get("items", []) if x["track"] == "arm"}

    def replace(self, old: str, new: str) -> None:
        text = self.file.read_text(encoding="utf-8-sig")
        self.assertIn(old, text)
        self.file.write_text(text.replace(old, new), encoding="utf-8")

    def test_the_file_exists_with_the_row_and_the_page_shows_a_hand_edit(self) -> None:
        self.assertIn("It is slow.", self.file.read_text(encoding="utf-8"))
        self.assertEqual(self.ws.ok("feedback", "arm", "file").strip(), str(self.file))
        self.ws.ok("tick")                                  # the file is written after state: the next pass reports it
        self.assertEqual(self.doc()["raw_files"]["feedback"]["path"], str(self.file))
        self.replace("Fast.", "Under one second.")
        self.ws.ok("tick")
        row = next(iter(self.rows().values()))
        self.assertEqual(row["desired"], "Under one second.")
        self.assertEqual(row["observed"], "It is slow.")
        said = [r for r in self.ws.records(self.work) if r["type"] == "feedback"][-1]
        self.assertEqual(said["by"]["via"], "file")
        self.assertEqual(said["desired"], "Under one second.")
        self.assertNotIn("observed", said, "only the cell that changed")
        self.assertNotIn("problems", self.doc()["raw_files"]["feedback"])
        before = self.file.read_bytes()
        self.ws.ok("tick")
        self.assertEqual(self.file.read_bytes(), before, "a second pass changes nothing")
        self.assertEqual(len([r for r in self.ws.records(self.work) if r["type"] == "feedback"]), 2, "one edit, one record")

    def test_a_new_row_typed_by_hand_is_filed_once_and_gets_its_id(self) -> None:
        with self.file.open("a", encoding="utf-8") as handle:
            handle.write(",positive,I like the new header,,,,,,,,,,\n")
        self.ws.ok("tick")
        self.ws.ok("tick")
        rows = [x for x in self.rows().values() if x.get("observed") == "I like the new header"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["polarity"], "positive")
        self.assertIn(rows[0]["id"], self.file.read_text(encoding="utf-8"))

    def test_a_deleted_line_is_withdrawn_and_a_restore_brings_it_back(self) -> None:
        rid = next(iter(self.rows()))
        lines = self.file.read_text(encoding="utf-8-sig").splitlines(keepends=True)
        self.file.write_text("".join(line for line in lines if rid not in line), encoding="utf-8")
        self.ws.ok("tick")
        self.assertEqual(self.rows(), {})
        self.assertNotIn(rid, self.file.read_text(encoding="utf-8"))
        self.assertEqual([r for r in self.ws.records(self.work) if r.get("withdrawn") is True][0]["target"]["id"], rid)
        self.ws.ok("feedback", "arm", "restore", rid)
        self.ws.ok("tick")
        self.assertIn(rid, self.rows())
        self.assertIn(rid, self.file.read_text(encoding="utf-8"))

    def test_a_bad_edit_names_the_line_and_loses_nothing(self) -> None:
        rid = next(iter(self.rows()))
        self.replace("It is slow.", '"never closed')
        broken = self.file.read_bytes()
        self.ws.ok("tick")
        doc = self.doc()
        problem = doc["raw_files"]["feedback"]["problems"][0]
        self.assertEqual(problem["line"], 2)
        self.assertIn("double quote", problem["what"])
        self.assertTrue(any(p["where"] == "feedback/arm.csv:2" for p in doc["problems"]))
        self.assertTrue(any(p.get("where") == "feedback/arm.csv:2" for p in self.state()["problems"]))
        self.assertEqual(self.file.read_bytes(), broken, "the person's file stays as they left it")
        self.assertEqual(self.rows()[rid]["observed"], "It is slow.", "the last good row stands")
        self.replace('"never closed', "Now fine")
        self.ws.ok("tick")
        self.assertEqual(self.rows()[rid]["observed"], "Now fine")
        self.assertNotIn("problems", self.doc()["raw_files"]["feedback"])

    def test_the_file_deleted_is_written_again_nothing_withdrawn(self) -> None:
        rid = next(iter(self.rows()))
        self.file.unlink()
        self.ws.ok("tick")
        self.assertIn(rid, self.file.read_text(encoding="utf-8"))
        self.assertEqual([r for r in self.ws.records(self.work) if r.get("withdrawn") is True], [])

    def test_a_repeat_typed_against_a_row_that_does_not_exist_is_named(self) -> None:
        rid = next(iter(self.rows()))
        lines = self.file.read_text(encoding="utf-8-sig").split("\n")
        cells = next(csv.reader([lines[1]]))
        cells[FEEDBACK.columns.index("repeat_of")] = "fb-99999999"
        buffer = io.StringIO()
        csv.writer(buffer, lineterminator="").writerow(cells)
        lines[1] = buffer.getvalue()
        self.file.write_text("\n".join(lines), encoding="utf-8")
        typed = self.file.read_bytes()
        self.ws.ok("tick")
        problem = self.doc()["raw_files"]["feedback"]["problems"][0]
        self.assertEqual(problem["line"], 2)
        self.assertIn("fb-99999999", problem["what"])
        self.assertEqual(self.file.read_bytes(), typed, "the typing stays until it is fixed")
        self.assertNotIn("repeat_of", self.rows()[rid])

    def test_a_cell_only_tidied_does_not_hold_the_file_back(self) -> None:
        """A cell that says what the rows already say, in another form, makes no record, and the next write tidies it."""

        self.ws.ok("feedback", "arm", "add", "--observed", "Slow again.")
        self.ws.ok("tick")
        first, second = sorted(self.rows().values(), key=lambda x: (x["reported"], x["id"]))
        self.ws.ok("feedback", "arm", "repeat", second["id"], "--of", first["id"])
        self.ws.ok("tick")
        anchor = next(x for x in self.rows().values() if "repeats" in x)
        later = next(x for x in self.rows().values() if "repeat_of" in x)
        table = list(csv.reader(io.StringIO(self.file.read_text(encoding="utf-8-sig"))))
        at = FEEDBACK.columns.index("repeat_of")
        for row in table[1:]:
            if row[0] == anchor["id"]:
                row[at] = later["id"]               # the group said from the other end: true, and nothing new
        buffer = io.StringIO()
        csv.writer(buffer, lineterminator="\n").writerows(table)
        self.file.write_text(buffer.getvalue(), encoding="utf-8")
        said = len(self.ws.records(self.work))
        self.ws.ok("feedback", "arm", "add", "--observed", "A third row.")
        self.ws.ok("tick")
        text = self.file.read_text(encoding="utf-8")
        self.assertIn("A third row.", text, "the file was not held back by a cell that needed no record")
        again = list(csv.reader(io.StringIO(text.removeprefix("\ufeff"))))
        self.assertEqual(next(r for r in again[1:] if r[0] == anchor["id"])[at], "")
        self.assertEqual(len(self.ws.records(self.work)), said + 1, "the one record is the new row")

    def test_a_cell_can_attach_a_file_by_its_path(self) -> None:
        image = self.base / "shot.png"
        image.write_bytes(b"\x89PNG\r\n\x1a\n" + b"pixels")
        rid = next(iter(self.rows()))
        self.replace("It is slow.,,", f"It is slow.,{image},")
        self.ws.ok("tick")
        media = self.rows()[rid]["observed_media"]
        self.assertEqual(media[0]["kind"], "image")
        self.assertTrue(media[0]["ref"].startswith("f/work/self/attachments/"))
        self.assertEqual(len(list((self.work / "attachments").glob("*.png"))), 1)
        self.assertNotIn(str(image), self.file.read_text(encoding="utf-8"), "the cell now names the stored file")
        self.assertIn(media[0]["name"], self.file.read_text(encoding="utf-8"))

    def test_both_machines_converge_on_their_own_files(self) -> None:
        """The laptop has its own file; an edit there is records, and the desktop's file shows it after sync."""

        rid = next(iter(self.rows()))
        self.sync()
        self.laptop.ok("tick")
        theirs = self.lap_work / "feedback" / "arm.csv"
        self.assertIn("It is slow.", theirs.read_text(encoding="utf-8"))
        theirs.write_text(theirs.read_text(encoding="utf-8-sig").replace("Fast.", "From the laptop."), encoding="utf-8")
        self.laptop.ok("tick")
        self.sync()
        self.ws.ok("tick")
        self.assertEqual(self.rows()[rid]["desired"], "From the laptop.")
        self.assertIn("From the laptop.", self.file.read_text(encoding="utf-8"))

    def test_a_spec_item_by_hand(self) -> None:
        self.ws.ok("spec", "arm", "add", "--shall", "The arm shall pick.", "--verify", "test", "--source", "quote:pick it")
        self.ws.ok("tick")
        spec = self.work / "spec" / "arm.csv"
        text = spec.read_text(encoding="utf-8-sig")
        self.assertIn("The arm shall pick.", text)
        spec.write_text(text.replace("The arm shall pick.", "The arm shall pick one object."), encoding="utf-8")
        self.ws.ok("tick")
        items = self.doc()["spec_items"]
        self.assertEqual(items[0]["statement"], "The arm shall pick one object.")
        with spec.open("a", encoding="utf-8") as handle:
            handle.write(",should,The arm should be quiet.,test,,,,,,quote:noise,,,,,\n")
        self.ws.ok("tick")
        self.ws.ok("tick")
        items = self.doc()["spec_items"]
        self.assertEqual([x["statement"] for x in items], ["The arm shall pick one object.", "The arm should be quiet."])
        text = spec.read_text(encoding="utf-8-sig")
        spec.write_text(text.replace(",test,active", ",nonsense,active", 1), encoding="utf-8")
        self.ws.ok("tick")
        problem = self.doc()["raw_files"]["spec"]["problems"][0]
        self.assertEqual(problem["line"], 2)
        self.assertIn("nonsense", problem["what"])

    def test_a_spec_line_deleted_is_withdrawn(self) -> None:
        self.ws.ok("spec", "arm", "add", "--shall", "The arm shall pick.", "--verify", "test", "--source", "quote:x")
        self.ws.ok("spec", "arm", "add", "--should", "The arm should sing.", "--verify", "test", "--source", "quote:y")
        self.ws.ok("tick")
        spec = self.work / "spec" / "arm.csv"
        lines = spec.read_text(encoding="utf-8-sig").splitlines(keepends=True)
        spec.write_text("".join(line for line in lines if "sing" not in line), encoding="utf-8")
        self.ws.ok("tick")
        self.assertEqual([x["statement"] for x in self.doc()["spec_items"]], ["The arm shall pick."])
        self.assertEqual([x["id"] for x in self.doc()["spec_withdrawn"]], ["arm.2"])
        self.ws.ok("spec", "arm", "activate", "arm.2")
        self.ws.ok("tick")
        self.assertIn("The arm should sing.", spec.read_text(encoding="utf-8"))

    def test_a_spreadsheet_holding_the_file_open(self) -> None:
        """Its edits are read at each save; a new row waits for it to close (it would never see the id); nothing is
        rewritten under it."""

        lock = self.file.parent / f".~lock.{self.file.name}#"
        lock.write_text("someone", encoding="utf-8")
        self.replace("Fast.", "Saved once.")
        with self.file.open("a", encoding="utf-8") as handle:
            handle.write(",,A new row in the open sheet\n")
        self.ws.ok("tick")
        rows = self.rows()
        self.assertEqual([x["desired"] for x in rows.values()], ["Saved once."], "the edit is taken, the new row waits")
        held = self.file.read_bytes()
        self.ws.ok("tick")
        self.assertEqual(self.file.read_bytes(), held)
        lock.unlink()
        self.ws.ok("tick")
        self.assertEqual(sorted(x["observed"] for x in self.rows().values()), ["A new row in the open sheet", "It is slow."])

    def test_a_repeat_and_a_conflict_typed_in_cells(self) -> None:
        self.ws.ok("feedback", "arm", "add", "--observed", "Slow again.")
        self.ws.ok("tick")
        first, second = sorted(self.rows().values(), key=lambda x: x["reported"])
        text = self.file.read_text(encoding="utf-8-sig")
        lines = text.split("\n")
        index = next(i for i, line in enumerate(lines) if second["id"] in line)
        cells = next(csv.reader([lines[index]]))
        at = FEEDBACK.columns.index("repeat_of")
        cells[at] = first["id"]
        buffer = io.StringIO()
        csv.writer(buffer, lineterminator="").writerow(cells)
        lines[index] = buffer.getvalue()
        self.file.write_text("\n".join(lines), encoding="utf-8")
        self.ws.ok("tick")
        rows = self.rows()
        self.assertEqual(rows[second["id"]]["repeat_of"], first["id"])
        self.assertEqual(rows[first["id"]]["repeats"]["count"], 2)
        self.assertEqual(self.state()["issues"]["repeat_rate"]["arm"]["repeats"], 1)


if __name__ == "__main__":
    unittest.main()
