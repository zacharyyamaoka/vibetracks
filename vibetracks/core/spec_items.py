"""Spec items (PEP 0019): one requirement record whose verb carries its importance, crossed with how it is verified.

WHY (Zach, 2026-10-29): "Vibe tracks is really like about doing black box design. Its all about Descibring what you
want... Feedback is way to do that iternatively. KPI's are a very powerful way to do that. Specs basically like lay out
the design space from a top down level..." and "All Feedback basically ends up becoming a Specification, and that
specficiaton should then get a test so we have it..." The verb is the importance (the sharpened callout he accepted):

- ``shall`` is a constraint: pass or fail, the feasible set (in Vibe Tracks, a gate generalised);
- ``should`` is an objective or a nice-to-have: a direction to push, or a pass/fail that is not counted in the shall %;
- ``status: deferred`` is Future scope: out of this iteration's set, neither.

How it is verified is a field (NASA's four methods plus the KPI Vibe Tracks already reads): ``test`` (its tests' results
on main), ``kpi`` (a KPI's latest counted value against a bound, or a direction to push), ``analysis``, ``inspection``
and ``demonstration`` (verified through a test or a KPI that carries the evidence, else unverified). Vibe Tracks reads
results; it never has to run them ("A test that needs hardware or other compute is still a test").

What is read, never written here: ``vt-record/1`` lines of type ``spec`` (``kind: added`` makes an item, its id minted
by the verb; ``kind: edited`` sets only the fields it carries, the latest wins field by field, as feedback does). The
results come from :class:`Evidence`, which vt state builds from counted runs and KPI points; this module only folds and
judges, so every rule below is one pure function with a case table (``tests/test_spec_items.py``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable

from . import rules

VERBS = ("shall", "should")
VERIFY = ("test", "kpi", "analysis", "inspection", "demonstration")
#: The NASA methods that are not a test or a KPI themselves: they are verified through whichever one carries the evidence.
INDIRECT = ("analysis", "inspection", "demonstration")
STATUSES = ("active", "deferred")
RESULTS = ("pass", "fail", "unverified", "measured", "deferred")
SOURCE_KINDS = ("feedback", "note", "quote", "paper", "url")
BOUNDS = ("<", "<=", ">", ">=")
DIRECTIONS = ("minimize", "maximize")
OPS = (*BOUNDS, "between", *DIRECTIONS)
#: The fields a spec record may carry; an ``edited`` record carries only the ones it sets.
FIELDS = ("statement", "description", "verb", "verify", "status", "feature", "sources", "tests", "kpi", "withdrawn")
#: ``VT-076.1``, a derived requirement on a child track ``VT-076.1.2``, a track's own ``robotdx.3``.
SPEC_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}(\.[0-9]{1,4}){1,4}$")
#: The order a Spec list leads with when it sorts failing first: what is broken, then what is unknown, then the rest.
RANK = {"fail": 0, "unverified": 1, "measured": 2, "pass": 3, "deferred": 4}


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def fmt(value: Any) -> str:
    return f"{value:g}" if _number(value) else str(value)


# ---------------------------------------------------------------- the fold


@dataclass
class Item:
    """One spec item as folded from its records: the first (``added``), the latest, and the fields set so far."""

    track: str
    id: str
    first: dict
    last: dict
    fields: dict = field(default_factory=dict)
    edits: int = 0


def fold(records: Iterable[dict]) -> tuple[dict[tuple[str, str], Item], list[dict[str, str]]]:
    """``({(track, id): Item}, problems)`` from the ``spec`` records in the order they were said (``ts``; on a tie the
    order read, PEP 0011 §2.5).

    - ``kind: added`` makes the item; its record is the creation (``added``, who added it).
    - ``kind: edited`` sets only the fields it carries; the latest wins, field by field. ``withdrawn: true`` takes the
      item off the list (the records stay; ``withdrawn: false`` puts it back).
    - A second ``added`` of an id already made is refused, never merged: two machines that minted the same id between
      syncs said two different requirements, and one silently overwriting the other would lose one. It is a problem
      the track shows; the person adds it again under a new id.
    - An ``edited`` record of an id no record added is ignored and said."""

    items: dict[tuple[str, str], Item] = {}
    problems: list[dict[str, str]] = []
    ordered = sorted((r for r in records if r.get("type") == "spec"), key=lambda r: rules.parse_ts(r["ts"]))
    for record in ordered:
        target = record.get("target") or {}
        sid = target.get("id")
        if target.get("kind") != "spec" or not isinstance(sid, str) or not SPEC_ID.match(sid):
            continue
        key = (record.get("track"), sid)
        fields = {name: record[name] for name in FIELDS if name in record}
        entry = items.get(key)
        if record.get("kind") == "added":
            if entry is not None:
                problems.append({"track": str(key[0]), "what": f"spec item {sid} was added twice (records "
                                 f"{entry.first.get('id')} and {record.get('id')}): the later add is not merged; edit "
                                 f"{sid}, or add the second one again under a new id"})
                continue
            items[key] = Item(str(key[0]), sid, record, record, fields)
        elif record.get("kind") == "edited":
            if entry is None:
                problems.append({"track": str(key[0]), "what": f"record {record.get('id')} edits spec item {sid}, "
                                 "which no record added: ignored"})
                continue
            entry.fields.update(fields)
            entry.edits += 1
            entry.last = record
    return items, problems


def view(item: Item) -> dict | None:
    """The item's declared fields as the bundle carries them, or None when it is withdrawn. Text is as typed."""

    f = item.fields
    if f.get("withdrawn") is True:
        return None
    out: dict[str, Any] = {"id": item.id, "statement": f.get("statement") if isinstance(f.get("statement"), str) else "",
                           "verb": f.get("verb") if f.get("verb") in VERBS else "shall",
                           "verify": f.get("verify") if f.get("verify") in VERIFY else "test",
                           "status": f.get("status") if f.get("status") in STATUSES else "active"}
    if isinstance(f.get("description"), str) and f["description"]:
        out["description"] = f["description"]
    if isinstance(f.get("feature"), str) and f["feature"]:
        out["feature"] = f["feature"]
    out["sources"] = [dict(s) for s in f.get("sources") or [] if isinstance(s, dict) and s.get("kind") in SOURCE_KINDS]
    out["tests"] = [t for t in dict.fromkeys(f.get("tests") or []) if isinstance(t, str) and t]
    if isinstance(f.get("kpi"), dict) and isinstance(f["kpi"].get("id"), str):
        out["kpi"] = {k: f["kpi"][k] for k in ("id", "op", "value", "low", "high") if k in f["kpi"]}
    out["added"] = rules.as_written(item.first["ts"])
    return out


def mint(prefix: str, taken: Iterable[str]) -> str:
    """The next id under ``prefix`` (a feature id such as ``VT-076``, or the track's id): one more than the highest
    ``<prefix>.<n>`` already used on the track, withdrawn ones included, so an id is never reused."""

    used = [int(t.rsplit(".", 1)[1]) for t in taken if t.rsplit(".", 1)[0] == prefix and t.rsplit(".", 1)[1].isdigit()]
    return f"{prefix}.{max(used, default=0) + 1}"


# ---------------------------------------------------------------- the evidence and the result


@dataclass
class Evidence:
    """What was measured, as one place (now, on main) or one candidate (an iteration) saw it.

    ``tests``: test id -> ``pass`` | ``fail`` | ``not_run`` (an id is the spec producer's item id, with or without its
    ``<suite>:`` prefix); ``marked``: spec id -> the test ids whose ``@proves`` marker names it; ``kpis``: KPI id -> its
    counted value here (absent or null: not measured); ``where``: words for the why ("on main at e5f6a7b")."""

    tests: dict[str, str] = field(default_factory=dict)
    marked: dict[str, list[str]] = field(default_factory=dict)
    kpis: dict[str, Any] = field(default_factory=dict)
    where: str = ""
    #: another name of a test -> its item id (``tests/x.py::T::t`` -> ``unit:tests/x.py::T::t``)
    alias: dict[str, str] = field(default_factory=dict)
    #: words for a KPI's why ("at a11ce00" for a candidate); empty for now, a KPI's latest counted value
    kpi_where: str = ""


def linked(item: dict, ev: Evidence) -> list[str]:
    """The item's tests: the ones it names, then the ones whose ``@proves`` marker names it (PEP 0007's marker, so a
    test carries its purpose and the requirement it verifies), each once, by its item id when a run knows it."""

    named = [ev.alias.get(test, test) for test in item.get("tests") or []]
    return list(dict.fromkeys([*named, *ev.marked.get(item["id"], [])]))


def holds(value: Any, op: str | None, kpi: dict) -> bool | None:
    """Whether ``value`` meets the item's bound; None when the bound is missing or the value is not a number."""

    if not _number(value):
        return None
    if op == "between":
        low, high = kpi.get("low"), kpi.get("high")
        if not (_number(low) and _number(high)):
            return None
        return low <= value <= high
    bound = kpi.get("value")
    if not _number(bound):
        return None
    return {"<": value < bound, "<=": value <= bound, ">": value > bound, ">=": value >= bound}.get(op or "")


def bound_words(op: str | None, kpi: dict) -> str:
    if op == "between":
        return f"{fmt(kpi.get('low'))} to {fmt(kpi.get('high'))}"
    return f"{op} {fmt(kpi.get('value'))}"


def _unverified(why: str, **extra: Any) -> dict:
    return {"result": "unverified", "why": why, **extra}


def by_tests(tests: list[str], ev: Evidence) -> dict:
    """pass when every linked test passes; fail when any fails; unverified when none is linked or one has not run."""

    if not tests:
        return _unverified("no test is linked yet: name one (--test) or mark a test @proves(\"<id>\", purpose=…)")
    marks = [(test, ev.tests.get(test, "not_run")) for test in tests]
    failing = [test for test, result in marks if result == "fail"]
    where = f" {ev.where}" if ev.where else ""
    if failing:
        return {"result": "fail", "why": f"{len(failing)} of {len(marks)} linked test{'s' if len(marks) > 1 else ''} "
                f"fail{'s' if len(failing) == 1 else ''}{where}: {', '.join(failing[:3])}"}
    waiting = [test for test, result in marks if result != "pass"]
    if waiting:
        return _unverified(f"{len(waiting)} of {len(marks)} linked test{'s' if len(marks) > 1 else ''} not run{where} "
                           f"yet: {', '.join(waiting[:3])}")
    return {"result": "pass", "why": (f"its test passes{where}" if len(marks) == 1
                                      else f"all {len(marks)} linked tests pass{where}")}


def by_kpi(item: dict, ev: Evidence) -> dict:
    """A bound (``<`` ``<=`` ``>`` ``>=`` ``between``) is a gate: pass or fail on the KPI's counted value. A direction
    (``minimize``, ``maximize``) is a should's objective: measured, with its value and direction, never pass or fail."""

    kpi = item.get("kpi")
    if not isinstance(kpi, dict) or not isinstance(kpi.get("id"), str):
        return _unverified("verified by a KPI, but it names none (--kpi \"<id> <op> <value>\")")
    op = kpi.get("op")
    value = ev.kpis.get(kpi["id"])
    if op in DIRECTIONS:
        if item.get("verb") == "shall":
            return _unverified(f"a shall needs a bound (<, <=, >, >=, between): {op} is a should's direction")
        if not _number(value):
            return _unverified(f"{kpi['id']} not measured yet")
        return {"result": "measured", "why": f"{kpi['id']} is {fmt(value)}{' ' + ev.kpi_where if ev.kpi_where else ''} "
                f"({op})", "value": value, "direction": op}
    if not _number(value):
        return _unverified(f"{kpi['id']} not measured yet")
    ok = holds(value, op, kpi)
    if ok is None:
        return _unverified(f"{kpi['id']} is {fmt(value)}, but {op!r} names no bound to check it against", value=value)
    return {"result": "pass" if ok else "fail", "value": value,
            "why": f"{kpi['id']} is {fmt(value)}{' ' + ev.kpi_where if ev.kpi_where else ''}, "
                   f"{'within' if ok else 'outside'} its bound ({bound_words(op, kpi)})"}


def result_of(item: dict, ev: Evidence) -> dict:
    """``{result, why, value?, direction?}`` for one item (its :func:`view`) against ``ev``.

    Deferred items are ``deferred``. ``test`` reads the linked tests, ``kpi`` the KPI; an analysis, inspection or
    demonstration reads whichever of the two carries its evidence (its tests first), and is unverified with neither:
    WHY never a person's say-so (PEP 0011 §2.5): what was said never becomes what was measured."""

    if item.get("status") == "deferred":
        return {"result": "deferred", "why": "deferred (Future): out of this iteration's set"}
    verify = item.get("verify")
    tests = linked(item, ev)
    if verify == "test" or (verify in INDIRECT and tests):
        return by_tests(tests, ev)
    if verify == "kpi" or (verify in INDIRECT and isinstance(item.get("kpi"), dict)):
        return by_kpi(item, ev)
    return _unverified(f"verified by {verify}: no test or KPI carries its evidence yet")


def pct(passing: int, total: int) -> float | None:
    return round(100.0 * passing / total, 1) if total else None


def score_of(rows: Iterable[dict]) -> dict[str, Any]:
    """``spec_score`` over the items with their results: the shall % (passing / active shalls; null with none), each
    verb's counts, the objectives (a should with a direction) and the deferred count. WHY shoulds never enter the shall
    %: a nice-to-have that fails must not make the design infeasible (Zach's slide: Must vs Nice to have)."""

    rows = list(rows)
    shall = [r for r in rows if r["verb"] == "shall" and r["status"] == "active"]
    should = [r for r in rows if r["verb"] == "should" and r["status"] == "active"]

    def count(group: list[dict], word: str) -> int:
        return sum(1 for r in group if r["result"] == word)

    passing, failing = count(shall, "pass"), count(shall, "fail")
    return {"shall_total": len(shall), "shall_passing": passing, "shall_failing": failing,
            "shall_unverified": len(shall) - passing - failing, "shall_pct": pct(passing, len(shall)),
            "should_total": len(should), "should_passing": count(should, "pass"), "should_failing": count(should, "fail"),
            "should_objectives": sum(1 for r in should if (r.get("kpi") or {}).get("op") in DIRECTIONS),
            "deferred": sum(1 for r in rows if r["status"] == "deferred")}


def lint_of(item: dict) -> list[str]:
    """The NASA attributes a statement can be checked for by machine (Zach's slide, "Attributes of Acceptable
    Requirements"): Singular (one shall or should), the verb as written matching the verb declared, and traceable (a
    source). Notes, never states: an item that fails one still counts."""

    out = []
    words = re.findall(r"[a-z]+", str(item.get("statement") or "").lower())
    shalls, shoulds = words.count("shall"), words.count("should")
    if shalls + shoulds > 1:
        out.append("not singular: one shall or should per statement")
    if item.get("verb") == "shall" and not shalls and shoulds:
        out.append("says should, but its verb is shall")
    if item.get("verb") == "should" and not shoulds and shalls:
        out.append("says shall, but its verb is should")
    if not item.get("sources"):
        out.append("no source: name where it came from (feedback, a note, a quote, a paper or a URL)")
    return out


__all__ = ["BOUNDS", "DIRECTIONS", "Evidence", "FIELDS", "INDIRECT", "Item", "OPS", "RANK", "RESULTS", "SOURCE_KINDS",
           "SPEC_ID", "STATUSES", "VERBS", "VERIFY", "by_kpi", "by_tests", "fold", "holds", "linked", "lint_of", "mint",
           "pct", "result_of", "score_of", "view"]
