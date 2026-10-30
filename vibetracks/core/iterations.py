"""Iterations (PEP 0019): a candidate plus its evaluation under a frozen ruler, numbered ``G<gen>-<variant>``.

WHY (Zach, 2026-10-29): "I want this concept of Iteration... what if you have like parralel branches? thats fine you
can show multilpe results per like iteration step if you are doing a parralel search algorithim. Iterations can be
linked to a commit, or multiple commits, etc... Iterations should have like a id that always increments GEN1-1 and the
secondary Id can be like the version of it." And: "So this idea of an Iteration is the generalization of the idea of
like a 'run'". The sharpened callout he accepted: an iteration is not a run and not a commit, it is a candidate (a point
in design space: one commit, several, a branch, a config) plus its evaluation (the shall % and the objective).

The three verdicts are the Evo chart's colours, read as shalls and shoulds, and they are computed, never claimed:

- ``failed``: the candidate breaks an active shall. It is infeasible, whatever its score.
- ``kept``: feasible, and its objective is strictly better than the best kept so far (the first feasible one with a
  score is kept). The step line through the kept ones is the best so far.
- ``discarded``: feasible, but not better (or not scored: its objective was not measured).

WHY lexicographic, never a weighted sum with the shalls in it: "a weighted sum lets a big gain on one objective buy back
a broken constraint". Feasibility first, then the objective; the weights are few and visible in the ruler.

Numbering (:func:`assign`): every candidate in time order. A candidate with no parent is serial: the next generation,
variant 1. A candidate with a parent is the parent's generation plus one; a sibling shares its sibling's generation and
parent. The variant is the order within a generation. Ids are names by position, so they are deterministic for the
same inputs; references between candidates are stable keys (``main:<sha>``, ``it-<8 hex>``, ``<folder>#<id>``), so a
lineage never breaks when an older commit is backfilled and the names after it move up by one.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Iterable

from . import rules, spec_items

VERDICTS = ("kept", "discarded", "failed")
KINDS = ("shall_pct", "kpi", "weighted", "spec")
DIRECTIONS = ("maximize", "minimize")
#: On the same instant, the main line first, then what was declared, then what a producer measured.
SOURCE_RANK = {"main": 0, "record": 1}
ITERATIONS_FILE = "iterations.jsonl"
#: A declared candidate's key (``vt iteration <track> add``), minted once: ``it-<8 hex>``.
RECORD_KEY = re.compile(r"^it-[0-9a-f]{8}$")
#: A producer's own id for a candidate it measured (``iterations.jsonl``), stable within its folder.
LINE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,79}$")
DISPLAY_ID = re.compile(r"^G([0-9]+)-([0-9]+)$")
SHA = re.compile(r"^[0-9a-f]{7,40}$")
SHA_LEN = 12
RECORD_FIELDS = ("commits", "branch", "title", "parent", "sibling_of", "withdrawn")


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def iteration_id(gen: int, variant: int) -> str:
    return f"G{gen}-{variant}"


def mint_key() -> str:
    return f"it-{secrets.token_hex(4)}"


def main_key(sha: str) -> str:
    return f"main:{sha[:SHA_LEN]}"


def same_commit(a: Any, b: Any) -> bool:
    """Two commit names for one commit: one is a prefix of the other, both at least 7 hex digits (a run writes 12, a
    person types 7, git prints 40)."""

    if not (isinstance(a, str) and isinstance(b, str)) or len(a) < 7 or len(b) < 7:
        return False
    a, b = a.lower(), b.lower()
    return a.startswith(b) or b.startswith(a)


# ---------------------------------------------------------------- what was declared and what a producer measured


@dataclass
class Declared:
    """One candidate a person or an agent declared (``vt-record/1`` type ``iteration``), folded latest-wins."""

    track: str
    key: str
    first: dict
    last: dict
    fields: dict = field(default_factory=dict)


def fold_records(records: Iterable[dict]) -> dict[tuple[str, str], Declared]:
    """``{(track, key): Declared}`` from the ``iteration`` records in the order said: ``kind: added`` declares the
    candidate (its first record; a second ``added`` of a key is ignored), ``kind: edited`` sets the fields it carries,
    ``withdrawn: true`` takes it off the list. WHY no measured value in a record: what was said never becomes what was
    measured (PEP 0011 §2.5); a declared candidate is evaluated by the runs at its commits and the KPI points stamped
    with them."""

    out: dict[tuple[str, str], Declared] = {}
    ordered = sorted((r for r in records if r.get("type") == "iteration"), key=lambda r: rules.parse_ts(r["ts"]))
    for record in ordered:
        target = record.get("target") or {}
        key = target.get("id")
        if target.get("kind") != "iteration" or not isinstance(key, str) or not RECORD_KEY.match(key):
            continue
        entry = out.get((record.get("track"), key))
        fields = {name: record[name] for name in RECORD_FIELDS if name in record}
        if record.get("kind") == "added":
            if entry is None:
                out[(record.get("track"), key)] = Declared(str(record.get("track")), key, record, record, fields)
        elif record.get("kind") == "edited" and entry is not None:
            entry.fields.update(fields)
            entry.last = record
    return out


def latest_lines(lines: Iterable[dict]) -> list[dict]:
    """A producer's ``iterations.jsonl`` in read mode: the latest line per ``id`` (by ``t``; on a tie the later line),
    each with ``_first_t``, the time of its first line: a candidate stands where it was first evaluated, so measuring it
    again never moves it (or renumbers the ones after it). A line without a usable id or time is skipped."""

    usable = []
    for line in lines:
        if not isinstance(line, dict) or not isinstance(line.get("id"), str) or not LINE_ID.match(line["id"]):
            continue
        if not isinstance(line.get("t"), str):
            continue
        try:
            rules.parse_ts(line["t"])
        except ValueError:
            continue
        usable.append(line)
    first: dict[str, str] = {}
    written: dict[str, int] = {}
    for index, line in enumerate(usable):
        written.setdefault(line["id"], index)
        if line["id"] not in first or rules.parse_ts(line["t"]) < rules.parse_ts(first[line["id"]]):
            first[line["id"]] = line["t"]
    return [{**line, "_first_t": first[line["id"]], "_order": written[line["id"]]} for line in rules.latest_needs(usable)]


# ---------------------------------------------------------------- the candidates and their numbering


@dataclass
class Candidate:
    """One candidate: where it came from, what it is, and (after :func:`assign`) its generation and variant."""

    key: str
    t: datetime
    t_text: str
    source: str                       # "main" | "record" | the producer folder that measured it
    commits: list[str] = field(default_factory=list)
    branch: str | None = None
    title: str | None = None
    parent: str | None = None         # the key of the candidate it was derived from
    sibling_of: str | None = None     # the key of a candidate of the same generation
    by: dict | None = None
    kpis: dict[str, Any] = field(default_factory=dict)    # what its producer measured (a producer line only)
    tests: dict[str, str] = field(default_factory=dict)   # test id -> pass | fail, as its producer measured them
    #: the order it was said or written in, for two candidates of one instant (vt writes whole seconds)
    order: int = 0
    gen: int = 0
    variant: int = 0
    parent_key: str | None = None
    problems: list[str] = field(default_factory=list)

    @property
    def id(self) -> str:
        return iteration_id(self.gen, self.variant)


def assign(candidates: Iterable[Candidate]) -> list[Candidate]:
    """The candidates in order, each numbered. Time order (then the main line first, then the order said, then the
    key); a parent or sibling must come earlier, else the candidate is read as serial and the problem said.

    - serial (no parent): ``gen`` = the highest generation so far + 1, ``variant`` 1; its parent is the previous
      candidate of the main line for a main commit, else the previous candidate;
    - a parent: ``gen`` = the parent's + 1;
    - a sibling: the sibling's ``gen`` and parent;
    - ``variant`` = how many candidates that generation already has, + 1."""

    ordered = sorted(candidates, key=lambda c: (c.t, SOURCE_RANK.get(c.source, 2), c.order, c.key))
    seen: dict[str, Candidate] = {}
    per_gen: dict[int, int] = {}
    top = 0
    previous: Candidate | None = None
    previous_main: Candidate | None = None
    for cand in ordered:
        parent = seen.get(cand.parent) if cand.parent else None
        sibling = seen.get(cand.sibling_of) if cand.sibling_of else None
        if cand.parent and parent is None:
            cand.problems.append(f"its parent {cand.parent} is not an earlier iteration of this track: read as serial")
        if cand.sibling_of and sibling is None:
            cand.problems.append(f"its sibling {cand.sibling_of} is not an earlier iteration of this track: read as serial")
        if sibling is not None:
            gen, cand.parent_key = sibling.gen, sibling.parent_key
        elif parent is not None:
            gen, cand.parent_key = parent.gen + 1, parent.key
        else:
            gen = top + 1
            before = previous_main if cand.source == "main" else previous
            cand.parent_key = before.key if before is not None else None
        per_gen[gen] = per_gen.get(gen, 0) + 1
        cand.gen, cand.variant = gen, per_gen[gen]
        top = max(top, gen)
        seen[cand.key] = cand
        previous = cand
        if cand.source == "main":
            previous_main = cand
    return ordered


# ---------------------------------------------------------------- the ruler


def ruler_of(declared: Any, items: list[dict], kpi_directions: dict[str, str | None],
             kpi_titles: dict[str, str | None] | None = None) -> dict[str, Any]:
    """The frozen ruler: the active shalls and shoulds as they are verified now, and the objective, with its terms and
    weights visible. ``declared`` is the note's ``vibe-objective`` (absent: the shall % alone); ``items`` the spec items
    (their :func:`spec_items.view`); ``kpi_directions`` each KPI's catalog direction (``higher`` | ``lower``), for a
    term that names none. ``hash`` changes whenever anything that scores an iteration does."""

    problems: list[str] = []
    active = [i for i in items if i["status"] == "active"]
    shall = [i for i in active if i["verb"] == "shall"]
    should = [i for i in active if i["verb"] == "should"]
    pct = {"kind": "shall_pct", "title": "Shalls passing", "unit": "%", "direction": "maximize", "terms": []}
    objective = pct
    if isinstance(declared, str):
        item = next((i for i in active if i["id"] == declared), None)
        kpi = (item or {}).get("kpi") or {}
        if item is None:
            problems.append(f"vibe-objective names {declared}, which is no active spec item of this track: scored on "
                            "the shall % alone")
        elif item["verb"] != "should" or kpi.get("op") not in spec_items.DIRECTIONS:
            problems.append(f"vibe-objective names {declared}, which is not a should with a KPI to minimize or maximize: "
                            "scored on the shall % alone")
        else:
            objective = {"kind": "spec", "spec": declared, "title": item["statement"], "unit": None,
                         "direction": kpi["op"], "terms": [{"id": kpi["id"], "weight": 1, "direction": kpi["op"]}]}
    elif isinstance(declared, dict) and isinstance(declared.get("kpis"), list):
        terms = []
        for entry in declared["kpis"]:
            if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
                problems.append(f"vibe-objective term {entry!r} names no KPI: left out")
                continue
            direction = entry.get("direction")
            if direction not in spec_items.DIRECTIONS:
                catalog = kpi_directions.get(entry["id"])
                direction = {"higher": "maximize", "lower": "minimize"}.get(catalog or "")
                if direction is None:
                    problems.append(f"vibe-objective term {entry['id']} says no direction and its catalog none: left "
                                    "out (say minimize or maximize)")
                    continue
            weight = entry.get("weight", 1)
            terms.append({"id": entry["id"], "weight": weight if _number(weight) and weight > 0 else 1,
                          "direction": direction})
        titles = kpi_titles or {}
        if len(terms) == 1:
            objective = {"kind": "kpi", "title": titles.get(terms[0]["id"]) or terms[0]["id"], "unit": None,
                         "direction": terms[0]["direction"], "terms": terms}
        elif terms:
            objective = {"kind": "weighted", "title": " + ".join(f"{t['weight']:g}×{t['id']}" for t in terms),
                         "unit": None, "direction": "maximize", "terms": terms}
        else:
            problems.append("vibe-objective has no usable term: scored on the shall % alone")
    elif declared is not None:
        problems.append("vibe-objective is neither a spec item id nor {kpis: [...]}: scored on the shall % alone")

    def ruler_part(item: dict) -> dict:
        return {k: item.get(k) for k in ("id", "verb", "verify", "tests", "kpi")}

    # WHY no title or unit in the hash: renaming a KPI scores every candidate the same
    scoring = {k: objective.get(k) for k in ("kind", "direction", "terms", "spec")}
    body = {"objective": scoring, "shall": [ruler_part(i) for i in shall], "should": [ruler_part(i) for i in should]}
    digest = hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]
    return {"objective": objective, "shall": [i["id"] for i in shall], "should": [i["id"] for i in should],
            "hash": digest, "problems": problems}


def objective_of(objective: dict, shall_pct: float | None, kpis: dict[str, Any]) -> float | None:
    """The candidate's objective value under the ruler: the shall %; one KPI's value as measured (its own direction);
    or Σ weight × value, a minimized term counted negative, maximized. Null when a term was not measured: WHY never a
    partial sum, a missing term would read as a better score."""

    kind = objective.get("kind")
    if kind == "shall_pct":
        return shall_pct
    terms = objective.get("terms") or []
    if kind in ("kpi", "spec"):
        value = kpis.get(terms[0]["id"]) if terms else None
        return value if _number(value) else None
    values = [kpis.get(term["id"]) for term in terms]
    if not terms or not all(_number(v) for v in values):
        return None
    total = sum(term["weight"] * (1 if term["direction"] == "maximize" else -1) * value
                for term, value in zip(terms, values))
    return round(total, 9)


# ---------------------------------------------------------------- the verdicts


@dataclass
class Scored:
    """What one candidate's evaluation came to: the active shalls failing there, its shall %, its objective."""

    failing: list[str]
    shall_pct: float | None
    objective: float | None


def better(value: float, best: float, direction: str) -> bool:
    return value > best if direction == "maximize" else value < best


def verdicts(scores: list[Scored], direction: str) -> list[dict[str, Any]]:
    """Each candidate's verdict in order, with its why, the best so far after it and which candidate holds it.

    Feasibility first (any active shall failing: ``failed``), then the objective: ``kept`` when it is strictly better
    than the best kept so far (or it is the first scored feasible one), else ``discarded``. A failed or discarded
    candidate never moves the best so far."""

    best: tuple[int, float] | None = None
    out: list[dict[str, Any]] = []
    for index, score in enumerate(scores):
        if score.failing:
            shown = ", ".join(score.failing[:3]) + (f" and {len(score.failing) - 3} more" if len(score.failing) > 3 else "")
            row = {"verdict": "failed", "why": f"breaks {len(score.failing)} shall{'s' if len(score.failing) > 1 else ''}: "
                   f"{shown}"}
        elif score.objective is None:
            row = {"verdict": "discarded", "why": "not scored: its objective was not measured"}
        elif best is None or better(score.objective, best[1], direction):
            row = {"verdict": "kept", "why": (f"the first feasible candidate, at {spec_items.fmt(score.objective)}"
                                              if best is None else
                                              f"{spec_items.fmt(score.objective)} beats the best so far, "
                                              f"{spec_items.fmt(best[1])}")}
            best = (index, score.objective)
        else:
            row = {"verdict": "discarded", "why": f"{spec_items.fmt(score.objective)} is not better than the best so far, "
                   f"{spec_items.fmt(best[1])}"}
        row["best_so_far"] = best[1] if best is not None else None
        row["best_index"] = best[0] if best is not None else None
        out.append(row)
    return out


__all__ = ["Candidate", "DIRECTIONS", "KINDS", "RECORD_KEY_PREFIX", "SOURCE_RANK", "Scored", "VERDICTS", "assign",
           "better", "iteration_id", "objective_of", "ruler_of", "verdicts"]
