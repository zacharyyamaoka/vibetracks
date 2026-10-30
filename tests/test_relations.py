"""Repeats and conflicts (PEP 0020): the fold, the anchor, the rate and the suggestions, in feedback and in spec.

Zach, 2026-10-30: "Yes lets track repeats and conflicts as well in spec/and feedback". The objective: saying the same thing
twice goes to zero. Every expectation is written by hand. :class:`MutationTest` rewrites one line of relations.py at a time
and requires :data:`GROUP_CASES` / the rate and fold cases to catch it.
"""

from __future__ import annotations

import json
import time
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from vibetracks.core import relations

from .test_core_records import TwoMachines

T0 = datetime(2026, 10, 1, tzinfo=timezone.utc)


def at(n: int) -> datetime:
    return T0 + timedelta(days=n)


WHEN = {"a": at(1), "b": at(2), "c": at(3), "d": at(4)}


def rec(n: int, a: str, b: str, kind: str = "repeat", **fields) -> dict:
    return {"type": "relation", "ts": f"2026-10-09T12:{n:02d}:00Z", "track": "t", "by": {"person": "p@x.dev"}, "kind": kind,
            "a": a, "b": b, **fields}


#: (case, the live pairs, the live rows, {anchor: members})
GROUP_CASES = [
    ("a later row repeats an earlier one", [("b", "a")], WHEN, {"a": ["a", "b"]}),
    ("marked the other way round, the earlier one is still the anchor", [("a", "b")], WHEN, {"a": ["a", "b"]}),
    ("a chain is one group with one anchor", [("b", "a"), ("c", "b")], WHEN, {"a": ["a", "b", "c"]}),
    ("two groups stay two", [("b", "a"), ("d", "c")], WHEN, {"a": ["a", "b"], "c": ["c", "d"]}),
    ("a cycle is one group", [("a", "b"), ("b", "c"), ("c", "a")], WHEN, {"a": ["a", "b", "c"]}),
    ("the anchor withdrawn: the next earliest takes over, and they stay joined through it",
     [("b", "a"), ("c", "a")], {k: v for k, v in WHEN.items() if k != "a"}, {"b": ["b", "c"]}),
    ("a pair with one live end is no group", [("b", "a")], {"a": at(1)}, {}),
    ("no pairs, no groups", [], WHEN, {}),
    ("on a tie of time the id decides", [("y", "x")], {"x": at(1), "y": at(1)}, {"x": ["x", "y"]}),
]

FOLD_CASES = [
    ("the latest of a pair wins", [rec(1, "a", "b"), rec(2, "b", "a", cleared=True)], []),
    ("whichever way round, one pair", [rec(1, "a", "b", cleared=True), rec(2, "b", "a")], [("a", "b")]),
    ("whatever order it was read in", [rec(2, "b", "a"), rec(1, "a", "b", cleared=True)], [("a", "b")]),
    ("a repeat and a conflict of one pair are two marks", [rec(1, "a", "b"), rec(2, "a", "b", "conflict", cleared=True)], [("a", "b")]),
    ("a row is no pair with itself", [rec(1, "a", "a")], []),
]


class FoldTest(unittest.TestCase):
    def test_groups(self) -> None:
        for name, pairs, when, want in GROUP_CASES:
            with self.subTest(name):
                self.assertEqual(relations.groups(pairs, when), want)

    def test_fold(self) -> None:
        for name, records, want in FOLD_CASES:
            with self.subTest(name):
                self.assertEqual(relations.of_track(relations.fold(records), "t", "repeat"), want)

    def test_rate(self) -> None:
        rows = [("a", at(1)), ("b", at(2)), ("c", at(25))]
        self.assertEqual(relations.rate(rows, {"b"}), {"rows": 3, "repeats": 1, "pct": 33.3})
        self.assertEqual(relations.rate([], set()), {"rows": 0, "repeats": 0, "pct": None})
        block = relations.repeat_rate(rows, {"b"}, at(45))
        self.assertEqual(block["pct"], 33.3)
        self.assertEqual(block["last_30d"], {"rows": 1, "repeats": 0, "pct": 0.0}, "zero is the objective, and it can be reached")


SAID = relations.Said
A = SAID("fb-a", "feedback", "the export button is hidden below the fold on mobile", at(1), "negative")
B = SAID("fb-b", "feedback", "Export button hidden below the fold on mobile!", at(2), "negative")
C = SAID("fb-c", "feedback", "the export button below the fold on mobile is perfect", at(3), "positive")
D = SAID("fb-d", "feedback", "colours are too loud", at(4), "negative")
S1 = SAID("VT-1.1", "spec", "The page shall show the export button without scrolling.", at(5))
S2 = SAID("VT-1.2", "spec", "The page shall not show the export button without scrolling.", at(6))


class SuggestTest(unittest.TestCase):
    def test_the_same_words_are_a_suggested_repeat_and_the_score_is_said(self) -> None:
        got = relations.suggest([A, B, D], lambda *_: False)
        self.assertEqual([c["id"] for c in got["fb-b"]["repeat_of"]], ["fb-a"])
        self.assertGreaterEqual(got["fb-b"]["repeat_of"][0]["score"], relations.REPEAT_AT)
        self.assertNotIn("fb-d", got)

    def test_opposite_signs_on_the_same_words_are_a_suggested_conflict(self) -> None:
        got = relations.suggest([A, C], lambda *_: False)
        self.assertEqual([c["id"] for c in got["fb-c"]["conflicts"]], ["fb-a"])
        self.assertNotIn("repeat_of", got["fb-c"])

    def test_a_negated_spec_statement_is_a_suggested_conflict(self) -> None:
        got = relations.suggest([S1, S2], lambda *_: False)
        self.assertEqual([c["id"] for c in got["VT-1.2"]["conflicts"]], ["VT-1.1"])

    def test_a_pair_already_decided_is_never_suggested(self) -> None:
        self.assertEqual(relations.suggest([A, B], lambda kind, a, b: kind == "repeat"), {})

    def test_too_few_words_compare_nothing(self) -> None:
        one = SAID("fb-1", "feedback", "too slow", at(1), "negative")
        two = SAID("fb-2", "feedback", "too slow", at(2), "negative")
        self.assertEqual(relations.suggest([one, two], lambda *_: False), {})


class MutationTest(unittest.TestCase):
    MUTANTS = [
        ("the anchor is the latest", "        members.sort(key=lambda m: (when[m], m))\n", "        members.sort(key=lambda m: (when[m], m), reverse=True)\n"),
        ("a group of one counts", "        if len(members) < 2:\n            continue\n", "        if len(members) < 1:\n            continue\n"),
        ("a withdrawn row stays a member", "        if x in when:\n            sets.setdefault(find(x), []).append(x)\n",
         "        if True:\n            sets.setdefault(find(x), []).append(x)\n"),
        ("a pair does not join", "        parent[find(a)] = find(b)\n", "        pass\n"),
        ("the first mark of a pair wins", "        out[(record.get(\"track\"), record[\"kind\"], x, y)] = Mark(",
         "        out[(record.get(\"track\"), record[\"kind\"], x, y)] = out.get((record.get(\"track\"), record[\"kind\"], x, y)) or Mark("),
        ("a cleared mark stays live", "if t == track and k == kind and not mark.cleared]", "if t == track and k == kind]"),
        ("direction splits a pair", "        x, y = pair(a, b)\n", "        x, y = a, b\n"),
        ("no rows reads as 0 %", "\"pct\": round(100.0 * hits / total, 1) if total else None}", "\"pct\": round(100.0 * hits / total, 1) if total else 0.0}"),
        ("records folded in the order read", "    ordered = sorted((r for r in records if r.get(\"type\") == \"relation\"), key=lambda r: rules.parse_ts(r[\"ts\"]))\n",
         "    ordered = [r for r in records if r.get(\"type\") == \"relation\"]\n"),
    ]

    def test_every_mutant_is_caught(self) -> None:
        import sys
        source = Path(relations.__file__).read_text(encoding="utf-8")
        for name, old, new in self.MUTANTS:
            with self.subTest(name):
                self.assertEqual(source.count(old), 1, f"not in relations.py once: {old!r}")
                module = types.ModuleType("relations_mutant")
                module.__package__ = "vibetracks.core"
                sys.modules["relations_mutant"] = module
                self.addCleanup(sys.modules.pop, "relations_mutant", None)
                exec(compile(source.replace(old, new), "relations_mutant.py", "exec"), module.__dict__)  # noqa: S102
                try:
                    caught = any(module.groups(p, w) != want for _, p, w, want in GROUP_CASES)
                    caught = caught or any(module.of_track(module.fold(r), "t", "repeat") != want for _, r, want in FOLD_CASES)
                    caught = caught or module.rate([], set()) != {"rows": 0, "repeats": 0, "pct": None}
                except KeyError:
                    caught = True                           # it fell over: caught as surely as a wrong answer
                self.assertTrue(caught, f"no case caught: {name}")


class EndToEnd(TwoMachines):
    """The verbs through vt state, on both tables, shown on both sides."""

    def state(self):
        return json.loads((self.ws.home / ".vibetracks" / "bundle" / "state.json").read_text(encoding="utf-8"))

    def doc(self):
        return json.loads((self.ws.home / ".vibetracks" / "bundle" / "tracks" / "arm.json").read_text(encoding="utf-8"))

    def row(self, observed: str) -> str:
        out = self.ws.json("feedback", "arm", "add", "--observed", observed)
        return out["target"]["id"]

    def test_marks_show_on_both_sides_and_clear(self) -> None:
        first = self.row("The first time.")
        time.sleep(1.1)                                     # a record's time is to the second; these are said in order
        second = self.row("The second time.")
        time.sleep(1.1)
        third = self.row("The third time.")
        self.ws.ok("spec", "arm", "add", "--shall", "The arm shall stop.", "--verify", "test", "--source", "quote:stop")
        self.ws.ok("spec", "arm", "add", "--shall", "The arm shall go.", "--verify", "test", "--source", "quote:go")
        self.ws.ok("feedback", "arm", "repeat", second, "--of", first)
        self.ws.ok("feedback", "arm", "repeat", third, "--of", second)
        self.ws.ok("feedback", "arm", "conflict", third, "--with", "arm.1", "--why", "stop or not")
        self.ws.ok("spec", "arm", "conflict", "arm.1", "--with", "arm.2")
        self.ws.ok("spec", "arm", "repeat", "arm.2", "--of", "arm.1")
        self.ws.ok("tick")
        items = {x["id"]: x for x in self.state()["issues"]["items"]}
        self.assertEqual(items[first]["repeats"]["count"], 3)
        self.assertEqual(len(items[first]["repeats"]["dates"]), 3)
        self.assertEqual((items[second]["repeat_of"], items[third]["repeat_of"]), (first, first))
        self.assertEqual(self.state()["issues"]["repeat_rate"]["arm"]["pct"], 66.7)
        self.assertEqual([c["id"] for c in items[third]["conflicts"]], ["arm.1"])
        self.assertEqual(items[third]["conflicts"][0]["why"], "stop or not")
        spec = {x["id"]: x for x in self.doc()["spec_items"]}
        self.assertEqual(sorted(c["id"] for c in spec["arm.1"]["conflicts"]), sorted(["arm.2", third]))
        self.assertEqual(spec["arm.2"]["repeat_of"], "arm.1")
        self.assertEqual(spec["arm.1"]["repeats"]["count"], 2)
        self.ws.ok("feedback", "arm", "conflict", "arm.1", "--with", third, "--clear")
        self.ws.ok("tick")
        items = {x["id"]: x for x in self.state()["issues"]["items"]}
        self.assertNotIn("conflicts", items[third], "cleared from the other side")


if __name__ == "__main__":
    unittest.main()
