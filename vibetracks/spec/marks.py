"""``@proves``: the marker that links a Python check to the features it proves, with the check's purpose in words.

    from vibetracks.spec.marks import proves

    @proves("VT-024", purpose="A refused vibe-parent names the note to fix, and the track stands at top level")
    def test_unknown_parent(self): ...

    @proves("VT-012", purpose="...")       # on a TestCase: every test in it proves VT-012, for that one purpose
    class RenameTest(unittest.TestCase): ...

It sets one attribute and returns the same object: no wrapper, no import of anything, no runtime effect on the test.
The runner (``vibetracks.spec.unittest_json``) reads the attribute from the test method and its class (and the
class's bases) and writes the union into the check's result row (docs/peps/0007).

``purpose`` is required: one plain sentence about the user-visible behaviour the test's assertions verify, written
from what they check, never a paraphrase of the feature's title. WHY (Zach, Oct 16): "A FR without a test is
meaningless ... A test without the purpose of the test is meaningless as well. You don't even know why you are doing
the test." The words live here, beside the test, never in a separate requirements document; the feature tree reads
them from the run.

A test may also prove one requirement of a track's spec (docs/peps/0019): name the spec item's id, the feature's id with
its number (``@proves("VT-076.1", purpose=…)``), and the item's result reads this test on main. The feature tree places
it under VT-076.

A check that guards a reported bug is a *regression check*: it also carries the report, in Zach's words, and where he
said it (docs/peps/0007, "Bugs"):

    @proves("VT-012", purpose="A project header in rename mode keeps the tree out of its 26 px row",
            bug="Renaming of project is glitching out", reported="2026-10-16", source="chat")

``bug`` requires ``reported`` (YYYY-MM-DD) and ``source`` (a note path#heading, or ``"chat"``). WHY the report lives
on the test and nowhere else: a bug defines what we DO want, so the test that fails first becomes the requirement and
stays forever; a separate tracker would drift from it.

WHY a marker and never a name: a test name says what it checks; which feature that proves is a separate,
many-to-many fact (Zach, Oct 9: "tests could apply to various features btw").
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any, Callable, TypeVar

ATTRIBUTE = "__vibetracks_proves__"
FEATURE_ID = re.compile(r"^[A-Z][A-Z0-9]*-\d+$")
#: A spec item's id (docs/peps/0019): ``VT-076.1``, ``VT-076.1.2``, a track's own ``robotdx.3``. The same form as
#: ``vibetracks.core.spec_items.SPEC_ID`` (a test holds the two equal); written out here so a test module that imports
#: this marker imports nothing else.
SPEC_ITEM_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}(\.[0-9]{1,4}){1,4}$")


def is_mark_id(value: object) -> bool:
    """A feature id (``VT-024``) or a spec item id (``VT-076.1``): what a marker may name."""

    return isinstance(value, str) and bool(FEATURE_ID.match(value) or SPEC_ITEM_ID.match(value))

DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

T = TypeVar("T")


def bug_record(bug: Any = None, reported: Any = None, source: Any = None, where: str = "proves()") -> dict[str, str] | None:
    """The validated ``{bug, reported, source}`` of a regression check, or None when it names no bug.

    ``bug`` needs ``reported`` and ``source``; ``reported`` / ``source`` without ``bug`` is a mistake, not a note."""

    if bug is None and reported is None and source is None:
        return None
    if not isinstance(bug, str) or not bug.strip():
        raise ValueError(f"{where}: reported= and source= belong to bug=, the report in Zach's words")
    if not isinstance(reported, str) or not DATE.match(reported):
        raise ValueError(f"{where}: bug= needs reported='YYYY-MM-DD', the day it was reported")
    try:
        date.fromisoformat(reported)
    except ValueError as error:
        raise ValueError(f"{where}: reported={reported!r} is not a date") from error
    if not isinstance(source, str) or not source.strip():
        raise ValueError(f"{where}: bug= needs source=, where it was said (a note path#heading, or 'chat')")
    # the words only: a page and a peek put the quote marks around them, so a pasted pair of quotes is dropped, not doubled
    return {"bug": " ".join(bug.split()).strip("\"'“”‘’ "), "reported": reported, "source": source.strip()}


def proves(*features: str, purpose: str | None = None, bug: str | None = None, reported: str | None = None,
           source: str | None = None) -> Callable[[T], T]:
    """Mark a test function or TestCase class as proving ``features`` (ids such as ``"VT-024"``) for ``purpose``.

    ``bug`` / ``reported`` / ``source`` make it a regression check for that report."""

    bad = [feature for feature in features if not is_mark_id(feature)]
    if not features or bad:
        raise ValueError(f"proves() takes feature ids like 'VT-024' (or spec item ids like 'VT-024.1'), got "
                         f"{list(features)!r}")
    if not isinstance(purpose, str) or not purpose.strip():
        raise ValueError(f"proves({', '.join(map(repr, features))}) needs purpose=: one sentence on the behaviour "
                         "this test's assertions verify")

    record = bug_record(bug, reported, source, f"proves({', '.join(map(repr, features))})")

    def mark(target: T) -> T:
        # vars(), not getattr(): a subclass must not copy (and then extend) its base class's own list
        held = list(vars(target).get(ATTRIBUTE) or [])
        for feature in features:
            if not any(entry[0] == feature for entry in held):
                held.append((feature, purpose.strip()) + ((record,) if record else ()))
        setattr(target, ATTRIBUTE, held)
        return target

    return mark


def marks_of(*holders: Any) -> list[tuple]:
    """The marks on any of ``holders`` (a method, a class and its bases), first mention wins: ``(feature, purpose)``,
    or ``(feature, purpose, {bug, reported, source})`` for a regression check."""

    out: list[tuple] = []
    seen: set[str] = set()
    for holder in holders:
        chain = holder.__mro__ if isinstance(holder, type) else (holder,)
        for owner in chain:
            for entry in (vars(owner).get(ATTRIBUTE) if hasattr(owner, "__dict__") else None) or []:
                if entry[0] not in seen:
                    seen.add(entry[0])
                    out.append(tuple(entry))
    return out


__all__ = ["ATTRIBUTE", "FEATURE_ID", "SPEC_ITEM_ID", "bug_record", "is_mark_id", "marks_of", "proves"]
