"""Red first: each regression check's first failing run and the first passing run after it, kept across runs.

    history.json   {"schema": "vt-spec-history/1",
                    "checks": {<item id>: {"first_red", "first_green", "first_seen_green"}}}

Each stamp is ``{run_id, t, sha, dirty, file_hash}``: the run, its commit, and a hash of the test file's content as it
ran. Only checks linked with ``bug=`` (docs/peps/0007, "Bugs") are kept. ``first_green`` is the first pass after the
first red; ``first_seen_green`` the first pass at all, which is all a check that never failed has.

Two verdicts come out of it (the tree's check rows, its peek, ``spec gaps`` and ``spec brief``):

- **never seen red**: a bug test that no run has seen fail. It may still guard the bug, but nothing has shown that it
  can fail for the reported reason, so it is open work.
- **changed with the fix**: the test file's content differed between the first red and the first green, so the
  fix may have weakened the test that proved the bug. A note to check, never a state.

WHY a content hash and not ``git diff``: the red may have run on a dirty tree or a scratch commit that is gone, and the
hash records exactly what ran. The research behind it: the Oct 16 process proposals, Proposal E, step 1.

When the file does not exist yet it is seeded from the runs the results directory already holds (oldest first), with
no file hash, so a red seen before this file existed still counts and "changed with the fix" is left undecided.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any, Iterable, Mapping

SCHEMA = "vt-spec-history/1"
FILE = "history.json"


def file_hash(root: Path, file: str | None) -> str | None:
    if not file:
        return None
    try:
        return hashlib.sha256((root / file).read_bytes()).hexdigest()[:16]
    except OSError:
        return None


def load(out: Path) -> dict[str, Any]:
    try:
        held = json.loads((out / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"schema": SCHEMA, "checks": {}}
    if not isinstance(held, dict) or not isinstance(held.get("checks"), dict):
        return {"schema": SCHEMA, "checks": {}}
    return held


def _save(out: Path, held: Mapping[str, Any]) -> None:
    fd, tmp = tempfile.mkstemp(dir=str(out), prefix=f".{FILE}.")
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(held, handle, ensure_ascii=False, indent=1)
    os.replace(tmp, out / FILE)


def _stamp(run: Mapping[str, Any], digest: str | None) -> dict[str, Any]:
    facets = run.get("facets") or {}
    return {"run_id": run.get("run_id"), "t": run.get("t"), "sha": facets.get("sha"), "dirty": facets.get("dirty"),
            "file_hash": digest}


def record(held: dict[str, Any], run: Mapping[str, Any], items: Iterable[Mapping[str, Any]],
           digest_of=lambda item: None) -> None:
    """Fold one suite run's items into ``held``: a failing bug test's first red, a passing one's first green."""

    checks = held.setdefault("checks", {})
    for item in items:
        if not item.get("bugs") or item.get("item_id") is None:
            continue
        status = item.get("status")
        if status not in ("pass", "fail", "error"):
            continue
        entry = checks.setdefault(str(item["item_id"]), {"first_red": None, "first_green": None,
                                                         "first_seen_green": None})
        if status in ("fail", "error"):
            if entry.get("first_red") is None:
                entry["first_red"] = _stamp(run, digest_of(item))
        else:
            if entry.get("first_seen_green") is None:
                entry["first_seen_green"] = _stamp(run, digest_of(item))
            if entry.get("first_red") is not None and entry.get("first_green") is None:
                entry["first_green"] = _stamp(run, digest_of(item))


def seed(out: Path, runs: Iterable[Mapping[str, Any]], items_of) -> dict[str, Any]:
    """A history built from the runs already in the results directory (no file hashes: the files have moved on)."""

    held: dict[str, Any] = {"schema": SCHEMA, "checks": {}, "seeded_from_runs": True}
    for run in runs:
        record(held, run, items_of(run))
    return held


def update(out: Path, root: Path, run: Mapping[str, Any], items: Iterable[Mapping[str, Any]], runs_before,
           items_of) -> dict[str, Any]:
    """Load (or seed from ``runs_before``), fold this run in, save. Called under the run's lock."""

    if (out / FILE).exists():
        held = load(out)
    else:
        held = seed(out, runs_before, items_of)
    record(held, run, items, lambda item: file_hash(root, item.get("file")))
    _save(out, held)
    return held


def verdict(entry: Mapping[str, Any] | None) -> dict[str, Any]:
    """``{first_red, first_green, never_red, changed_with_fix}`` of one bug test (``changed_with_fix`` None: unknown)."""

    entry = entry or {}
    red, green = entry.get("first_red"), entry.get("first_green")
    changed = None
    if red and green and red.get("file_hash") and green.get("file_hash"):
        changed = red["file_hash"] != green["file_hash"]
    return {"first_red": red, "first_green": green or (None if red else entry.get("first_seen_green")),
            "never_red": red is None, "changed_with_fix": changed}


__all__ = ["FILE", "SCHEMA", "file_hash", "load", "record", "seed", "update", "verdict"]
