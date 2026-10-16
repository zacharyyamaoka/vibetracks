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

WHY a marker and never a name: a test name says what it checks; which feature that proves is a separate,
many-to-many fact (Zach, Oct 9: "tests could apply to various features btw").
"""

from __future__ import annotations

import re
from typing import Any, Callable, TypeVar

ATTRIBUTE = "__vibetracks_proves__"
FEATURE_ID = re.compile(r"^[A-Z][A-Z0-9]*-\d+$")

T = TypeVar("T")


def proves(*features: str, purpose: str | None = None) -> Callable[[T], T]:
    """Mark a test function or TestCase class as proving ``features`` (ids such as ``"VT-024"``) for ``purpose``."""

    bad = [feature for feature in features if not isinstance(feature, str) or not FEATURE_ID.match(feature)]
    if not features or bad:
        raise ValueError(f"proves() takes feature ids like 'VT-024', got {list(features)!r}")
    if not isinstance(purpose, str) or not purpose.strip():
        raise ValueError(f"proves({', '.join(map(repr, features))}) needs purpose=: one sentence on the behaviour "
                         "this test's assertions verify")

    def mark(target: T) -> T:
        # vars(), not getattr(): a subclass must not copy (and then extend) its base class's own list
        held = list(vars(target).get(ATTRIBUTE) or [])
        for feature in features:
            if not any(entry[0] == feature for entry in held):
                held.append((feature, purpose.strip()))
        setattr(target, ATTRIBUTE, held)
        return target

    return mark


def marks_of(*holders: Any) -> list[tuple[str, str | None]]:
    """The (feature, purpose) marks on any of ``holders`` (a method, a class and its bases), first mention wins."""

    out: list[tuple[str, str | None]] = []
    seen: set[str] = set()
    for holder in holders:
        chain = holder.__mro__ if isinstance(holder, type) else (holder,)
        for owner in chain:
            for feature, purpose in (vars(owner).get(ATTRIBUTE) if hasattr(owner, "__dict__") else None) or []:
                if feature not in seen:
                    seen.add(feature)
                    out.append((feature, purpose))
    return out


__all__ = ["ATTRIBUTE", "FEATURE_ID", "marks_of", "proves"]
