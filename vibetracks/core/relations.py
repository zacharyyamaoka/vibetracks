"""Repeats and conflicts (PEP 0020): two rows or spec items marked as the same thing said twice, or as pulling apart.

WHY (Zach, 2026-10-30): "Yes lets track repeats and conflicts as well in spec/and feedback". The objective: saying the
same thing twice goes to zero.

**A mark is a ``vt-record/1`` of type ``relation``**, ``{kind: repeat | conflict, a, b, cleared?, why?}``, by a person or
an agent, for feedback rows and spec items alike (a row can conflict with a spec item). WHY one record and not fields on
the rows: a mark belongs to the pair, so it needs no override on a producer's row, it is cleared from either side, and
one fold serves both tables. The latest record of a pair wins (by ``ts``, then the order read, as every record).
``cleared: true`` says the two are NOT that: it clears a mark and dismisses a suggestion for good.

**The earlier one stays the anchor.** A repeat is undirected in the fold: every row joined by repeat marks is one group,
whatever was marked against what, and its anchor is the group's earliest live member. So A, B repeating A and C repeating
B read as one anchor said three times, a person may mark in either direction, and withdrawing the anchor leaves the next
earliest in its place.

**Suggestions** are computed where it is cheap and honest (:func:`suggest`): word overlap after folding case and dropping
small words. They are shown as suggestions and never asserted: they count in nothing, and a row's words stay its own.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Callable, Iterable, Mapping

from . import rules

KINDS = ("repeat", "conflict")
#: Word overlap (Jaccard) at which two texts are suggested as saying the same thing. High on purpose: a suggestion must not
#: nag. On PEP 0020's real sample nothing fired, and a repeat in other words sat at 0.19: this finds a near-verbatim repeat
#: and no more, and a person or an agent marks the rest.
REPEAT_AT = 0.6
#: Overlap at which two texts are about the same thing, so opposite signs read as a possible conflict.
TOPIC_AT = 0.45
#: Fewer distinct words than this say too little to compare.
MIN_WORDS = 4
#: One text is compared with at most this many others (the newest): a suggestion must stay cheap on a long table.
MAX_COMPARED = 500
#: The most suggestions one row carries.
MAX_SUGGESTED = 3
SMALL_WORDS = frozenset("""a an and are as at be been but by can could did do does for from had has have how i if in into is
it its just like me more my of on or our should so some than that the their them then there these they this to too very
was we were what when where which who why will with would you your""".split())
NEGATIONS = frozenset("""not no never cannot cant dont doesnt wont shouldnt mustnt none neither nor""".split())
WORD = re.compile(r"[^\W_]+(?:'[^\W_]+)?")


@dataclass(frozen=True)
class Mark:
    kind: str
    a: str
    b: str
    cleared: bool
    why: str | None
    by: dict
    ts: str


def pair(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a <= b else (b, a)


def fold(records: Iterable[dict]) -> dict[tuple[str, str, str, str], Mark]:
    """``{(track, kind, x, y): Mark}`` with ``x <= y``: the latest record of each pair, in the order said."""

    out: dict[tuple[str, str, str, str], Mark] = {}
    ordered = sorted((r for r in records if r.get("type") == "relation"), key=lambda r: rules.parse_ts(r["ts"]))
    for record in ordered:
        a, b = record.get("a"), record.get("b")
        if not isinstance(a, str) or not isinstance(b, str) or a == b or record.get("kind") not in KINDS:
            continue
        x, y = pair(a, b)
        out[(record.get("track"), record["kind"], x, y)] = Mark(record["kind"], a, b, record.get("cleared") is True,
                                                                record.get("why"), record.get("by") or {}, record["ts"])
    return out


def of_track(marks: Mapping[tuple, Mark], track: str, kind: str) -> list[tuple[str, str]]:
    """The live pairs of one kind on one track."""

    return [(x, y) for (t, k, x, y), mark in sorted(marks.items()) if t == track and k == kind and not mark.cleared]


def groups(pairs: Iterable[tuple[str, str]], when: Mapping[str, datetime]) -> dict[str, list[str]]:
    """``{anchor: its members, earliest first, the anchor included}`` for every group of two or more live members.

    Members are the ids in ``when`` (the live ones). The pairs join through any id, so a withdrawn row still holds its
    group together; a pair naming an id that was never a row joins only what it names."""

    parent: dict[str, str] = {}

    def find(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in pairs:
        parent[find(a)] = find(b)
    sets: dict[str, list[str]] = {}
    for x in parent:
        if x in when:
            sets.setdefault(find(x), []).append(x)
    out = {}
    for members in sets.values():
        if len(members) < 2:
            continue
        members.sort(key=lambda m: (when[m], m))
        out[members[0]] = members
    return out


def rate(rows: list[tuple[str, datetime]], repeated: set[str]) -> dict[str, Any]:
    """Of the rows said, how many say something already said: ``{rows, repeats, pct}``; pct is null with no rows, never
    0 (nothing measured is not a clean record)."""

    total = len(rows)
    hits = sum(1 for rid, _ in rows if rid in repeated)
    return {"rows": total, "repeats": hits, "pct": round(100.0 * hits / total, 1) if total else None}


def repeat_rate(rows: list[tuple[str, datetime]], repeated: set[str], now: datetime) -> dict[str, Any]:
    """:func:`rate` over all of a track's rows, with the last 30 days beside it: an all-time rate can never reach zero
    once a repeat was marked, and the objective is that it goes to zero."""

    since = now - timedelta(days=30)
    return {**rate(rows, repeated), "last_30d": rate([r for r in rows if r[1] >= since], repeated)}


# ---------------------------------------------------------------- suggestions


def words_of(text: str) -> frozenset[str]:
    """The text's words: case folded, compatibility normalized, small words dropped."""

    folded = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    return frozenset(w.replace("'", "") for w in WORD.findall(folded) if w.replace("'", "") not in SMALL_WORDS)


def overlap(a: frozenset[str], b: frozenset[str]) -> float:
    """Jaccard: the words in both over the words in either."""

    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def negated(text: str) -> bool:
    folded = unicodedata.normalize("NFKC", text).casefold().replace("’", "").replace("'", "")
    return any(w in NEGATIONS for w in WORD.findall(folded))


@dataclass(frozen=True)
class Said:
    """One row or spec item as the suggestions read it."""

    id: str
    kind: str                   # feedback | spec
    text: str
    at: datetime
    sign: str | None = None     # a row's polarity; a spec item's reads from its words


def suggest(items: list[Said], marked: Callable[[str, str, str], bool]) -> dict[str, dict[str, list[dict]]]:
    """``{id: {repeat_of: [...], conflicts: [...]}}``: for each item, the earlier ones that seem to say the same thing, and
    the ones that seem to pull against it. ``marked(kind, a, b)`` is true for a pair already decided (marked, or cleared
    for good): it is never suggested again.

    A repeat: word overlap of at least :data:`REPEAT_AT`, with the same sign. A conflict: overlap of at least
    :data:`TOPIC_AT` with opposite signs (a row's polarity, or one of two spec statements negated). Deterministic: the
    newest :data:`MAX_COMPARED` items, ordered by time and then id."""

    chosen = sorted(items, key=lambda s: (s.at, s.id))[-MAX_COMPARED:]
    bags = [(s, words_of(s.text)) for s in chosen]
    bags = [(s, w) for s, w in bags if len(w) >= MIN_WORDS]
    out: dict[str, dict[str, list[dict]]] = {}
    for index, (later, later_words) in enumerate(bags):
        repeats: list[dict] = []
        conflicts: list[dict] = []
        for earlier, earlier_words in bags[:index]:
            score = round(overlap(later_words, earlier_words), 2)
            if score < TOPIC_AT:
                continue
            same_sign = _same_sign(later, earlier)
            if same_sign and score >= REPEAT_AT and not marked("repeat", later.id, earlier.id):
                repeats.append({"id": earlier.id, "score": score, "text": earlier.text})
            elif not same_sign and not marked("conflict", later.id, earlier.id):
                conflicts.append({"id": earlier.id, "score": score, "text": earlier.text, "kind": earlier.kind})
        entry: dict[str, list[dict]] = {}
        if repeats:
            entry["repeat_of"] = sorted(repeats, key=lambda c: (-c["score"], c["id"]))[:MAX_SUGGESTED]
        if conflicts:
            entry["conflicts"] = sorted(conflicts, key=lambda c: (-c["score"], c["id"]))[:MAX_SUGGESTED]
        if entry:
            out[later.id] = entry
    return out


def _same_sign(a: Said, b: Said) -> bool:
    if a.kind == "feedback" and b.kind == "feedback":
        return a.sign == b.sign
    return negated(a.text) == negated(b.text)


__all__ = ["KINDS", "MAX_COMPARED", "MIN_WORDS", "Mark", "REPEAT_AT", "Said", "TOPIC_AT", "fold", "groups", "negated",
           "of_track", "overlap", "pair", "rate", "repeat_rate", "suggest", "words_of"]
