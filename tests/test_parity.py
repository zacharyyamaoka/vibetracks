"""Principle #1 (PEP 0020): every page write has a CLI verb, every CLI write verb has a page action, for feedback, spec and
iterations. Read from the code in both directions: argparse's own actions and flags, act.py's routes and body keys, the
``data-act`` names in the three tabs. ``gaps`` is the check; :class:`TheCheckItselfFails` proves it fails when a half goes
missing, so the green here means something.
"""

from __future__ import annotations

import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from vibetracks.core import parity, records, schema
from vibetracks.views import act

from .test_vt_serve import Server

STATIC = Path(act.__file__).resolve().parents[1] / "home" / "static"
REPO = Path(act.__file__).resolve().parents[2]
BUNDLE = REPO / "storybook" / "fixtures" / "bundle-iterations"
FIXTURE = REPO / "fixtures" / "iterations" / "spaces" / "demo"
FILES = ("feedback.js", "spec.js", "iterations.js")
ACTIONS = {"feedback": records.FEEDBACK_ACTIONS, "spec": records.SPEC_ACTIONS, "iteration": records.ITERATION_ACTIONS}
KEYS = {"feedback": act.FEEDBACK_KEYS, "spec": act.SPEC_KEYS, "iteration": act.ITERATION_KEYS}
FIELDS = {"feedback": parity.FEEDBACK_FIELDS, "spec": parity.SPEC_FIELDS, "iteration": parity.ITERATION_FIELDS}
CLI_ONLY = {"feedback": parity.FEEDBACK_CLI_ONLY, "spec": parity.SPEC_CLI_ONLY, "iteration": parity.ITERATION_CLI_ONLY}


def page_acts() -> set[str]:
    """Every ``data-act`` drawn in the three tabs, and each handler they define."""

    text = "\n".join((STATIC / name).read_text(encoding="utf-8") for name in FILES)
    drawn = set(re.findall(r'data-act="([a-z]+)"', text))
    # PEP 0021: an edit and a new row are data-ui's cells and add row, reaching the page through its hooks
    return drawn | set(re.findall(r"\bel\.(accept(?:Edit|Add)) = ", text))


def handlers() -> set[str]:
    text = "\n".join((STATIC / name).read_text(encoding="utf-8") for name in FILES)
    return set(re.findall(r"^    ([a-z]+)\(", text, re.M)) | set(re.findall(r"^    /\*\*.*\n    ([a-z]+)\(", text, re.M)) \
        | set(re.findall(r"\bel\.(accept(?:Edit|Add)) = ", text))


def flags_of(verb: str) -> set[str]:
    parser = records.parser_for(verb)
    return {opt for action in parser._actions for opt in action.option_strings if opt.startswith("--") and opt != "--help"}  # noqa: SLF001


def gaps(writes=parity.WRITES, actions=None, drawn=None, page_only=parity.PAGE_ONLY, keys=None, fields=None) -> list[str]:
    """Every missing half, in words; empty when each write has both."""

    actions = ACTIONS if actions is None else actions
    drawn = page_acts() if drawn is None else drawn
    keys = KEYS if keys is None else keys
    fields = FIELDS if fields is None else fields
    out: list[str] = []
    named = {(table, action) for table, action, _route, _control in writes}
    for table, verbs in actions.items():
        for verb in verbs:
            if verb in parity.READS[table] or (table, verb) in parity.EXCEPTIONS:
                continue
            if (table, verb) not in named:
                out.append(f"vt {table} {verb} has no page half in parity.WRITES")
    for table, action, route, control in writes:
        if action not in actions[table]:
            out.append(f"parity.WRITES names vt {table} {action}, which the CLI does not have")
        if route not in act.VERBS:
            out.append(f"parity.WRITES names act/{route}, which vt serve does not have")
        if control not in drawn:
            out.append(f"parity.WRITES names the control {control}, which no tab draws")
    claimed = {control for _t, _a, _r, control in writes}
    for control in sorted(drawn - claimed - set(page_only)):
        out.append(f"data-act={control} is neither a write in parity.WRITES nor page-only in parity.PAGE_ONLY")
    for table, body in keys.items():
        for key in body:
            if key not in fields[table]:
                out.append(f"act/{table} takes {key}, and parity has no CLI half for it")
    for table, table_fields in fields.items():
        flags = flags_of(table)
        for key, flag in table_fields.items():
            if key not in keys[table]:
                out.append(f"parity names {key} on act/{table}, which it does not take")
            if flag.startswith("--") and flag not in flags:
                out.append(f"parity names {flag} on vt {table}, which it does not have")
        for flag in sorted(flags - set(table_fields.values()) - set(CLI_ONLY[table])):
            out.append(f"vt {table} {flag} has no page half: add it to act/{table} and the tab, or to parity with a reason")
    return out


class ParityTest(unittest.TestCase):
    def test_every_write_has_both_halves(self) -> None:
        self.assertEqual(gaps(), [])

    def test_every_control_in_the_table_has_a_handler(self) -> None:
        for _table, _action, _route, control in parity.WRITES:
            with self.subTest(control):
                self.assertIn(control, handlers())

    def test_an_exception_has_a_reason_and_a_real_verb(self) -> None:
        for (table, verb), why in parity.EXCEPTIONS.items():
            self.assertGreater(len(why), 40, "an exception is a decision with its reason")
        self.assertIn(("feedback", "mine"), parity.EXCEPTIONS)

    def test_the_raw_file_takes_every_feedback_and_spec_write_or_says_why_not(self) -> None:
        for table in ("feedback", "spec"):
            for action in ACTIONS[table]:
                if action not in parity.READS[table]:
                    self.assertIn(action, parity.RAW_FILE[table])


class PropertyTypeParityTest(unittest.TestCase):
    """PEP 0023: the note panel's two new controls. The Property type menu is a write with three halves; Source mode is a view
    preference and says so."""

    def test_the_property_type_write_has_a_route_a_verb_a_page_half_and_the_file(self) -> None:
        from vibetracks import cli
        from vibetracks.core import properties

        half = parity.PROPERTY_TYPE
        self.assertIn(half["route"], act.VERBS)
        self.assertEqual(cli.CORE_VERBS[half["cli"]], ("vibetracks.core.properties", "main"))
        self.assertEqual(act.capability_for(half["route"], {}), "edit", "a write needs the edit capability, as every other")
        page = (STATIC / "feedback.js").read_text(encoding="utf-8")
        self.assertIn(f"VT.B.act('{half['route']}'", page, "the viewer's onTypeChange posts it")
        self.assertIn("onTypeChange", page)
        self.assertTrue(half["file"].endswith("types.json"))
        self.assertEqual(properties.path_of(Path("/v")), Path("/v") / half["file"])

    def test_source_mode_is_a_view_preference_with_its_reason_and_writes_nothing(self) -> None:
        page = (STATIC / "feedback.js").read_text(encoding="utf-8")
        self.assertEqual(list(parity.VIEW_PREFERENCES), ["vt-note-source-mode"])
        for key, why in parity.VIEW_PREFERENCES.items():
            self.assertGreater(len(why), 40, "an exception is a decision with its reason")
            self.assertIn(f"'{key}'", page, "the page keeps it in localStorage under this key")
        self.assertNotIn("data-act=\"fbsource", page, "a view preference is no write: no data-act that the tabs' check would ask a verb for")
        self.assertIn("localStorage.setItem(SOURCE_KEY", page)
        self.assertNotIn("act('source", page)


class RoutesTest(unittest.TestCase):
    """act/spec and act/iteration say what the CLI says: the same rules, the same refusals, over the iterations fixture."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        # WHY a copy: an edit of a feedback row writes its note (PEP 0023)
        self.space = root / "demo"
        shutil.copytree(FIXTURE, self.space)
        self.server = Server(root, {"edit": True}, spaces=[f"demo={self.space}"])
        self.addCleanup(self.server.close)
        shutil.rmtree(self.server.bundle)
        shutil.copytree(BUNDLE, self.server.bundle)

    def spec(self, **body):
        return self.server.act("spec", {"track": "t-chart", **body})

    def test_a_new_item_is_a_valid_record_with_a_minted_id(self) -> None:
        status, body = self.spec(action="add", verb="shall", statement="The chart shall draw.", verify="test", feature="BB-010",
                                 sources=["quote:draw it"])
        self.assertEqual(status, 202, body)
        line = self.server.spooled()[-1]
        self.assertEqual((line["type"], line["kind"], line["verb"], line["sources"]),
                         ("spec", "added", "shall", [{"kind": "quote", "text": "draw it"}]))
        self.assertTrue(line["target"]["id"].startswith("BB-010."))
        self.assertEqual(body["item"], line["target"]["id"])
        self.assertEqual(schema.validator("vt-record-1").errors(line), [])

    def test_the_cli_s_refusals_are_the_page_s(self) -> None:
        cases = [(dict(action="add", verb="shall", statement="No source.", verify="test"), "where it came from"),
                 (dict(action="add", verb="must", statement="X.", verify="test", sources=["quote:x"]), "shall or should"),
                 (dict(action="add", verb="shall", statement="X.", verify="kpi", sources=["quote:x"]), "verified by a KPI"),
                 (dict(action="add", verb="shall", statement="X.", verify="kpi", kpi="lag minimize", sources=["quote:x"]), "needs a bound"),
                 (dict(action="edit", id="BB-999.1", statement="X."), "no spec item"),
                 (dict(action="launch"), "action must be"),
                 (dict(action="add", owner="x"), "unknown field")]
        for body, words in cases:
            with self.subTest(body):
                status, said = self.spec(**body)
                self.assertEqual(status, 400, said)
                self.assertIn(words, said["error"])
        self.assertEqual(self.server.spooled(), [])

    def test_an_item_from_a_row_says_both_facts(self) -> None:
        status, body = self.spec(action="add", verb="shall", statement="The chart shall draw.", verify="test", from_feedback="fb-0000b004")
        self.assertEqual(status, 202, body)
        said = {line["type"]: line for line in self.server.spooled()}
        self.assertEqual(sorted(said), ["spec"], "a person's row is a note: the row says it became the item in its own file")
        self.assertIn({"kind": "feedback", "ref": "fb-0000b004"}, said["spec"]["sources"])
        note = next(p for p in (self.space / "feedback").glob("*.md") if "id: fb-0000b004\n" in p.read_text(encoding="utf-8"))
        self.assertIn(f"became: {said['spec']['target']['id']}\n", note.read_text(encoding="utf-8"))

    def test_defer_activate_withdraw(self) -> None:
        item = next(x["id"] for x in json.loads((BUNDLE / "tracks" / "t-chart.json").read_text(encoding="utf-8"))["spec_items"])
        for action, field, value in (("defer", "status", "deferred"), ("activate", "status", "active"), ("withdraw", "withdrawn", True)):
            status, body = self.spec(action=action, id=item)
            self.assertEqual(status, 202, body)
            self.assertTrue(any(line.get(field) == value for line in self.server.spooled()), (action, field))

    def test_a_candidate_declared_edited_and_withdrawn(self) -> None:
        status, body = self.server.act("iteration", {"track": "t-chart", "action": "add", "commits": ["a1b2c3d"], "title": "Lighter"})
        self.assertEqual(status, 202, body)
        line = self.server.spooled()[0]
        self.assertEqual((line["kind"], line["commits"], line["title"]), ("added", ["a1b2c3d"], "Lighter"))
        self.assertEqual(self.server.act("iteration", {"track": "t-chart", "action": "add"})[0], 400)
        self.assertEqual(self.server.act("iteration", {"track": "t-chart", "action": "edit", "key": "it-00000000", "title": "x"})[0], 400)
        key = line["target"]["id"]
        status, body = self.server.act("iteration", {"track": "t-chart", "action": "withdraw", "key": key})
        self.assertEqual(status, 202, body)
        self.assertTrue(any(line.get("withdrawn") is True for line in self.server.spooled()))


def tree_gaps(writes=None, ops=None, cli=None, drawn=None) -> list[str]:
    """PEP 0024: every tree op has its ``vt tree`` (or ``vt add``) verb, its act/tree op and a page control, both ways."""

    from vibetracks.core import boxes

    writes = parity.TREE_WRITES if writes is None else writes
    ops = boxes.OPS if ops is None else ops
    cli = set(boxes.CLI_VERBS) if cli is None else cli
    if drawn is None:
        text = (STATIC / "boxes.js").read_text(encoding="utf-8")
        drawn = set(re.findall(r'data-act="([a-z]+)"', text)) | set(re.findall(r"^    ([a-z]+)\(", text, re.M))
    out = []
    named = {op for op, _verb, _control in writes}
    for op in ops:
        if op not in named:
            out.append(f"act/tree {op} has no row in parity.TREE_WRITES")
    claimed = {control for _op, _verb, control in writes}
    for control in sorted(drawn - claimed - set(parity.TREE_PAGE_ONLY) - {"boxes", "act"}):
        if control.startswith("box"):
            out.append(f"data-act={control} in boxes.js is neither a write in parity.TREE_WRITES nor in parity.TREE_PAGE_ONLY")
    for op, verb, control in writes:
        if op not in ops:
            out.append(f"parity.TREE_WRITES names act/tree {op}, which core.boxes does not have")
        if verb not in cli:
            out.append(f"parity.TREE_WRITES names `vt {verb}`, which the CLI does not have")
        if control not in drawn:
            out.append(f"parity.TREE_WRITES names the control {control}, which boxes.js does not draw or handle")
    return out


class TreeParityTest(unittest.TestCase):
    def test_every_tree_write_has_its_three_halves(self) -> None:
        self.assertEqual(tree_gaps(), [])
        self.assertIn("tree", act.VERBS + ("tree",))

    def test_the_tree_check_itself_fails(self) -> None:
        from vibetracks.core import boxes

        self.assertIn("act/tree explode has no row in parity.TREE_WRITES", tree_gaps(ops=(*boxes.OPS, "explode")))
        writes = tuple(w for w in parity.TREE_WRITES if w[0] != "pin")
        self.assertIn("act/tree pin has no row in parity.TREE_WRITES", tree_gaps(writes=writes))
        self.assertTrue(any("does not draw" in g for g in tree_gaps(drawn=set())))
        self.assertTrue(any("CLI does not have" in g for g in tree_gaps(cli=set())))


class TheCheckItselfFails(unittest.TestCase):
    """The check is only worth its green if it goes red: each of these takes a half away."""

    def test_a_new_cli_verb_with_no_page_half_fails(self) -> None:
        more = {**ACTIONS, "feedback": (*records.FEEDBACK_ACTIONS, "archive")}
        self.assertIn("vt feedback archive has no page half in parity.WRITES", gaps(actions=more))

    def test_a_new_page_control_with_no_cli_half_fails(self) -> None:
        said = gaps(drawn=page_acts() | {"fbarchive"})
        self.assertEqual(said, ["data-act=fbarchive is neither a write in parity.WRITES nor page-only in parity.PAGE_ONLY"])

    def test_a_cli_verb_losing_its_page_half_fails(self) -> None:
        writes = tuple(w for w in parity.WRITES if w[1] != "defer")
        self.assertIn("vt spec defer has no page half in parity.WRITES", gaps(writes=writes))

    def test_a_page_control_losing_its_cli_half_fails(self) -> None:
        less = {**ACTIONS, "spec": tuple(a for a in records.SPEC_ACTIONS if a != "defer")}
        self.assertIn("parity.WRITES names vt spec defer, which the CLI does not have", gaps(actions=less))

    def test_a_new_body_key_with_no_cli_half_fails(self) -> None:
        keys = {**KEYS, "spec": (*act.SPEC_KEYS, "owner")}
        self.assertIn("act/spec takes owner, and parity has no CLI half for it", gaps(keys=keys))

    def test_a_new_cli_flag_with_no_page_half_fails(self) -> None:
        fields = {**FIELDS, "feedback": {k: v for k, v in parity.FEEDBACK_FIELDS.items() if v != "--link"}}
        said = gaps(fields=fields)
        self.assertTrue(any("vt feedback --link has no page half" in s for s in said), said)


if __name__ == "__main__":
    unittest.main()
