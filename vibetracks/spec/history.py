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

**"First" is in code order, not arrival order** (docs/peps/0012 §6.1): runs are ranked as tree.py ``latest_runs`` ranks
them, a release run by its commit's position on the release branch's first-parent line and every other run by ``t``
(a historical run's ``t`` is its commit's time), merged by ``t``. ``first_red`` is the earliest red, ``first_green``
the earliest pass ranked after it, ``first_seen_green`` the earliest pass. WHY: ``vt spec backfill`` records old
commits after newer ones; in arrival order an old red could land after a recorded green and read "green before red",
and the fix's commit would no longer be compared with the commit that first showed the bug. A pass found again when an
earlier red moves ``first_green`` (``rescan``) carries no file hash unless it is already a stamp, so "changed with the
fix" stays undecided rather than guessed.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Iterable, Mapping

from .files import write_atomic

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
    # WHY not mkstemp: its 0600 made history.json unreadable to anyone but its writer (P-03); the umask decides
    write_atomic(out / FILE, json.dumps(held, ensure_ascii=False, indent=1))


def _stamp(run: Mapping[str, Any], digest: str | None) -> dict[str, Any]:
    facets = run.get("facets") or {}
    return {"run_id": run.get("run_id"), "t": run.get("t"), "sha": facets.get("sha"), "dirty": facets.get("dirty"),
            "file_hash": digest}


def ranks(runs: Iterable[Mapping[str, Any]], release_branch: str | None = None,
          root: Path | None = None) -> dict[str, int]:
    """``{run_id: rank}``, oldest 0, in code order (the module docstring): release runs on the first-parent line by
    position (then ``t``), every other run by ``t``, the two sequences merged by ``t``; the row appended last wins a tie.
    Without ``root`` or a release branch, by ``t`` alone."""

    from .grid import SHA_LEN, _epoch, line_positions  # noqa: PLC0415
    from .tree import run_channel  # noqa: PLC0415 - tree imports this module

    positions = line_positions(root, release_branch)
    on_line: list[tuple[tuple, tuple, str]] = []
    others: list[tuple[tuple, tuple, str]] = []
    for index, run in enumerate(runs):
        run_id = run.get("run_id")
        if not isinstance(run_id, str):
            continue
        stamp = _epoch(run.get("t"))
        recency = (stamp if stamp is not None else float("-inf"), index)
        position = (positions.get(str((run.get("facets") or {}).get("sha") or "")[:SHA_LEN])
                    if run_channel(run, release_branch) == "release" else None)
        if position is not None:
            on_line.append(((position, *recency), recency, run_id))
        else:
            others.append((recency, recency, run_id))
    on_line.sort()
    others.sort()
    order: list[str] = []
    i = j = 0
    while i < len(on_line) or j < len(others):
        if j >= len(others) or (i < len(on_line) and on_line[i][1] <= others[j][1]):
            order.append(on_line[i][2])
            i += 1
        else:
            order.append(others[j][2])
            j += 1
    return {run_id: rank for rank, run_id in enumerate(order)}


def record(held: dict[str, Any], run: Mapping[str, Any], items: Iterable[Mapping[str, Any]],
           digest_of=lambda item: None, rank_of=None, rescan=None) -> None:
    """Fold one suite run's items into ``held``: a bug test's earliest red, the earliest pass after it, and its
    earliest pass, in code order.

    ``rank_of(run_id)`` is a run's rank (``ranks``; default: every new run is the newest, the arrival order).
    ``rescan(check_id, after, before)`` is the earliest pass of that check in the runs ranked strictly between the two
    ranks (``before`` None: no upper bound), as a stamp, or None; it is asked only when a red lands before the recorded
    first red, so the first green after the new red is found among passes recorded before it."""

    checks = held.setdefault("checks", {})
    new = (rank_of or (lambda _run_id: float("inf")))(run.get("run_id"))

    def rank(stamp: Mapping[str, Any] | None) -> float:
        if stamp is None:
            return float("inf")
        found = rank_of(stamp.get("run_id")) if rank_of else None
        return found if found is not None else float("-inf")   # an unknown run: as old as can be, never moved

    for item in items:
        if not item.get("bugs") or item.get("item_id") is None:
            continue
        status = item.get("status")
        if status not in ("pass", "fail", "error"):
            continue
        check_id = str(item["item_id"])
        entry = checks.setdefault(check_id, {"first_red": None, "first_green": None, "first_seen_green": None})
        red, green, seen = entry.get("first_red"), entry.get("first_green"), entry.get("first_seen_green")
        if status in ("fail", "error"):
            if red is None or new < rank(red):
                entry["first_red"] = _stamp(run, digest_of(item))
                # the first green is the earliest pass after the new first red: a pass recorded before it, the old
                # first green, or the first seen green
                candidates = [s for s in (green, seen) if s is not None and rank(s) > new]
                if rescan is not None:
                    found = rescan(check_id, new, rank(red) if red is not None else None)
                    if found is not None:
                        candidates.append(found)
                entry["first_green"] = min(candidates, key=rank) if candidates else None
        else:
            if seen is None or new < rank(seen):
                entry["first_seen_green"] = _stamp(run, digest_of(item))
            if red is not None and new > rank(red) and (green is None or new < rank(green)):
                entry["first_green"] = _stamp(run, digest_of(item))


def seed(out: Path, runs: Iterable[Mapping[str, Any]], items_of, release_branch: str | None = None,
         root: Path | None = None) -> dict[str, Any]:
    """A history built from the runs already in the results directory, in code order (no file hashes: the files have
    moved on)."""

    runs = list(runs)
    order = ranks(runs, release_branch, root)
    held: dict[str, Any] = {"schema": SCHEMA, "checks": {}, "seeded_from_runs": True}
    for run in sorted(runs, key=lambda r: order.get(r.get("run_id"), -1)):
        record(held, run, items_of(run), rank_of=order.get)
    return held


def update(out: Path, root: Path, run: Mapping[str, Any], items: Iterable[Mapping[str, Any]], runs_before,
           items_of, release_branch: str | None = None) -> dict[str, Any]:
    """Load (or seed from ``runs_before``), fold this run in, in code order (``release_branch``'s first-parent line,
    read in ``root``), save. Called under the run's lock, before the run's row is appended."""

    runs_before = list(runs_before)
    if (out / FILE).exists():
        held = load(out)
    else:
        held = seed(out, runs_before, items_of, release_branch, root)
    everything = [*runs_before, run]
    order = ranks(everything, release_branch, root)
    by_rank = sorted((r for r in runs_before if r.get("run_id") in order), key=lambda r: order[r["run_id"]])
    cache: dict[str, list[Mapping[str, Any]]] = {}

    def rescan(check_id: str, after: float, before: float | None) -> dict[str, Any] | None:
        for earlier in by_rank:
            place = order[earlier["run_id"]]
            if place <= after:
                continue
            if before is not None and place >= before:
                break
            if earlier["run_id"] not in cache:
                cache[earlier["run_id"]] = list(items_of(earlier))
            if any(str(i.get("item_id")) == check_id and i.get("status") == "pass" for i in cache[earlier["run_id"]]):
                # this check's own stamp of that run keeps its file hash; any other pass has none (undecided)
                mine = (held.get("checks") or {}).get(check_id) or {}
                return next((dict(s) for s in mine.values() if isinstance(s, dict)
                             and s.get("run_id") == earlier["run_id"]), None) or _stamp(earlier, None)
        return None

    record(held, run, items, lambda item: file_hash(root, item.get("file")), rank_of=order.get, rescan=rescan)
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


__all__ = ["FILE", "SCHEMA", "file_hash", "load", "ranks", "record", "seed", "update", "verdict"]
