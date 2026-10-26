"""Test history: the release branch's first-parent line by each test, and the health KPIs over it (docs/peps/0012).

    build_grid(commits, runs, items_by_run, window=30) -> vt-spec-history-grid/1     (pure: no I/O)
    health_points(grid, t)                             -> [vt-kpi-point/1, ...]     (pure)
    first_parent(root, branch, limit)                  -> [{sha, title, t, author}, ...], oldest first (git, read only)
    first_parent_shas(root, branch)                    -> every full sha on the line (git rev-list --first-parent)

Semantics (PEP 0012 §1, pinned by tests/test_history_grid_acceptance.py):

- The x-axis is ``git log --first-parent <branch>``, oldest to newest, the newest ``window`` commits (default 30). In a
  repo that lands by merge commits each column is one landing.
- Only release runs count (``facets.channel == "release"``, PEP 0011); every other run is listed in ``lane_runs`` and
  never enters a cell, a commit's state, a KPI or a first red.
- A cell is one test at one commit over every counted run there: ``pass`` (every result passed), ``fail`` (it failed
  or errored in every one), ``flaky`` (a pass and a failure at the same sha, across runs or attempts), ``skip`` (only
  skips), ``infra`` (it ran only in runs that never ran a test: every check errored with no pass, the run's problem
  says no test could import, or the run has no checks). No counted run, no cell.
- Time to signal is a commit's time to its first LIVE counted run (``first_run_t``); a replay (``facets.run_t``) is
  history and never a signal, so a commit with only replays has none and the KPI is null with no live run at all.
- A commit is ``broken`` when any test is ``fail``, else ``flaky_only`` when any is ``flaky``, else ``green`` when
  every declared suite has a counted run that is not infra, else ``undecided``.
- A test's ``first_red`` is the oldest commit of its newest run of consecutive ``fail`` cells (a commit with no cell,
  or an infra or skip cell, does not end the run; a pass or a flake does); ``last_green`` is the newest ``pass``
  before it; ``gap`` the commits between them with no pass, fail or flaky cell (the ones a bisect would still test).

WHY commits on the x-axis (Zach, 2026-10-25): "easy to identify if there was an exact point where things started to
go badly". WHY flaky is its own state and infra is not red: a flake or a broken environment is not a regression, and
calling it one would make main read red most days.
"""

from __future__ import annotations

import os
import posixpath
import statistics
import subprocess
from collections.abc import Iterable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA = "vt-spec-history-grid/1"
GRID_FILE = "history_grid.json"
WINDOW = 30
SHA_LEN = 12
MESSAGE_MAX = 6000
#: Lane runs listed under the grid, newest kept. WHY a cap: the strip is "not counted" context, never history.
LANE_MAX = 50
DECIDED = ("green", "broken", "flaky_only")
#: The words vibetracks/spec/run.py ``import_problem`` puts in a run's problem when no test could import.
IMPORT_FAILED = "no test could import"
#: The health KPIs (PEP 0012 §2.2), in catalog order.
HEALTH = ("main_green", "red_broken", "red_flaky_only", "time_to_signal_min", "flaky_tests")


def _short(sha: Any) -> str | None:
    return str(sha)[:SHA_LEN] if sha else None


def _epoch(text: Any) -> float | None:
    if not isinstance(text, str):
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)).timestamp()


def run_start(run: Mapping[str, Any]) -> str | None:
    """When a run started: ``facets.run_t`` for a historical run (whose ``t`` is its commit's time, §6.1), else ``t``."""

    facets = run.get("facets") or {}
    return facets.get("run_t") or run.get("t")


def _is_infra(run: Mapping[str, Any], items: list[Mapping[str, Any]]) -> bool:
    """A run that never ran a test: no checks, the runner said no test could import, or every check errored."""

    if not items or IMPORT_FAILED in str(run.get("problem") or ""):
        return True
    return all(item.get("status") == "error" for item in items)


def _cell(outcomes: set[str]) -> str:
    if "pass" in outcomes and "fail" in outcomes:
        return "flaky"
    for state in ("fail", "pass", "skip"):
        if state in outcomes:
            return state
    return "infra"


def _red(cells: Mapping[str, str], order: list[str]) -> tuple[str | None, str | None, list[str]]:
    """``(first_red, last_green, gap)`` of one test over the window (oldest first)."""

    fails = [i for i, sha in enumerate(order) if cells.get(sha) == "fail"]
    if not fails:
        return None, None, []
    first = fails[-1]
    for i in range(fails[-1] - 1, -1, -1):
        state = cells.get(order[i])
        if state == "fail":
            first = i
        elif state in ("pass", "flaky"):
            break
    last = next((i for i in range(first - 1, -1, -1) if cells.get(order[i]) == "pass"), None)
    low = last + 1 if last is not None else 0
    gap = [order[i] for i in range(low, first) if cells.get(order[i]) not in ("pass", "fail", "flaky")]
    return order[first], (order[last] if last is not None else None), gap


def _count(run: Mapping[str, Any], items: list[Mapping[str, Any]], metric: str) -> int:
    value = (run.get("metrics") or {}).get(metric)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return int(value)
    if metric == "passed":
        return sum(1 for item in items if item.get("status") == "pass")
    return sum(1 for item in items if item.get("status") in ("fail", "error"))


def build_grid(commits: Iterable[Mapping[str, Any]], runs: Iterable[Mapping[str, Any]],
               items_by_run: Mapping[str, list[Mapping[str, Any]]], window: int = WINDOW, *,
               suites: Iterable[str] | None = None, branch: str | None = None,
               generated_at: str | None = None) -> dict[str, Any]:
    """vt-spec-history-grid/1 over ``commits`` (the first-parent line, oldest first), ``runs`` (vt-run/1 rows) and
    their items by run id. ``suites`` are the declared suites (default: every suite a counted run names)."""

    window = max(1, int(window or WINDOW))
    line = list(commits)[-window:]
    order = [_short(commit.get("sha")) for commit in line]
    index = {sha: i for i, sha in enumerate(order)}
    declared = list(suites) if suites is not None else []
    counted: dict[str, list[Mapping[str, Any]]] = {}
    lane: list[Mapping[str, Any]] = []
    for run in runs:
        facets = run.get("facets") or {}
        if facets.get("channel") != "release":
            lane.append(run)
            continue
        if suites is None and facets.get("suite") and facets["suite"] not in declared:
            declared.append(facets["suite"])
        sha = _short(facets.get("sha"))
        if sha in index:
            counted.setdefault(sha, []).append(run)

    tests: dict[str, dict[str, Any]] = {}
    per_commit: list[dict[str, Any]] = []
    for sha in order:
        here = sorted(counted.get(sha, []), key=lambda r: _epoch(run_start(r)) or 0.0)
        outcomes: dict[str, set[str]] = {}
        suite_runs: dict[str, dict[str, Any]] = {}
        for run in here:
            facets = run.get("facets") or {}
            items = list(items_by_run.get(run.get("run_id")) or [])
            infra = _is_infra(run, items)
            entry = suite_runs.setdefault(facets.get("suite"), {"run_ids": [], "signal": False})
            entry["run_ids"].append(run.get("run_id"))
            entry["signal"] = entry["signal"] or not infra
            for item in items:
                test_id = item.get("item_id") or item.get("id")
                if not isinstance(test_id, str):
                    continue
                test = tests.setdefault(test_id, {"cells": {}, "message": None, "suite": facets.get("suite")})
                test["item"] = item            # the newest row seen: commits and runs are walked oldest first
                seen = outcomes.setdefault(test_id, set())
                status = item.get("status")
                if infra:
                    seen.add("infra")
                elif status == "pass":
                    seen.add("pass")
                elif status in ("fail", "error"):
                    seen.add("fail")
                    if item.get("message"):
                        test["message"] = str(item["message"])[-MESSAGE_MAX:]
                elif status == "skip":
                    seen.add("skip")
        for test_id, seen in outcomes.items():
            tests[test_id]["cells"][sha] = _cell(seen)
        per_commit.append({"runs": here, "suite_runs": suite_runs,
                           "cells": {test_id: tests[test_id]["cells"][sha] for test_id in outcomes}})

    rows: list[dict[str, Any]] = []
    for commit, sha, data in zip(line, order, per_commit):
        by_suite: dict[str, dict[str, Any]] = {}
        for suite in declared:
            states = [state for test_id, state in data["cells"].items() if tests[test_id]["suite"] == suite]
            entry = data["suite_runs"].get(suite) or {"run_ids": [], "signal": False}
            state = ("broken" if "fail" in states else "flaky_only" if "flaky" in states
                     else "green" if entry["signal"] else "undecided")
            by_suite[suite] = {"state": state, "passed": states.count("pass"), "failed": states.count("fail"),
                               "flaky": states.count("flaky"), "run_ids": entry["run_ids"]}
        cells = set(data["cells"].values())
        state = ("broken" if "fail" in cells else "flaky_only" if "flaky" in cells
                 else "green" if declared and all(data["suite_runs"].get(s, {}).get("signal") for s in declared)
                 else "undecided")
        rows.append({"sha": sha, "title": commit.get("title"), "t": commit.get("t"), "author": commit.get("author"),
                     "state": state, "suites": by_suite,
                     # WHY: time to signal (PEP 0012 §2.2) is the first LIVE counted run's start minus the commit's
                     # time; a replay (facets.run_t, written by ``vt spec backfill``) is history, not signal
                     "first_run_t": next((run_start(run) for run in data["runs"]
                                          if not (run.get("facets") or {}).get("run_t")), None)})

    newest = next((data["cells"] for data in reversed(per_commit) if data["cells"]), {})
    listed: list[dict[str, Any]] = []
    for test_id, test in tests.items():
        if test_id not in newest and all(state == "pass" for state in test["cells"].values()):
            continue
        item = test["item"]
        first_red, last_green, gap = _red(test["cells"], order)
        file = item.get("file")
        listed.append({"id": test_id, "title": item.get("title") or test_id.rsplit("::", 1)[-1], "file": file,
                       "suite": item.get("suite") or test["suite"],
                       "area": item.get("area") or (posixpath.dirname(file) if isinstance(file, str) else None)
                       or item.get("suite") or test["suite"],
                       "cells": test["cells"], "first_red": first_red, "last_green": last_green, "gap": gap,
                       "message": test["message"]})
    listed.sort(key=lambda t: (str(t["area"] or ""), str(t["file"] or ""), t["id"]))

    since = _epoch(line[0].get("t")) if line else None
    strip = [run for run in lane if since is None or (_epoch(run_start(run)) or 0.0) >= since]
    strip.sort(key=lambda r: _epoch(run_start(r)) or 0.0)
    lane_runs = []
    for run in strip[-LANE_MAX:]:
        facets = run.get("facets") or {}
        items = list(items_by_run.get(run.get("run_id")) or [])
        lane_runs.append({"run_id": run.get("run_id"), "sha": _short(facets.get("sha")), "branch": facets.get("branch"),
                          "dirty": facets.get("dirty"), "t": run_start(run), "passed": _count(run, items, "passed"),
                          "failed": _count(run, items, "failed")})
    return {"schema": SCHEMA, "branch": branch, "window": window,
            "generated_at": generated_at or datetime.now().astimezone().isoformat(timespec="seconds"),
            "commits": rows, "tests": listed, "lane_runs": lane_runs}


def health_points(grid: Mapping[str, Any], t: str) -> list[dict[str, Any]]:
    """One vt-kpi-point/1 per health KPI over ``grid``'s window (PEP 0012 §2.2), all labelled ``role: release``.

    Missing is null, never 0: no decided commit leaves the shares and the time to signal null, and no counted run in
    the window leaves ``flaky_tests`` null too."""

    commits = list(grid.get("commits") or [])
    decided = [c for c in commits if c.get("state") in DECIDED]
    total = len(decided)
    count = {state: sum(1 for c in decided if c["state"] == state) for state in DECIDED}
    delays = []
    for commit in decided:
        ran, made = _epoch(commit.get("first_run_t")), _epoch(commit.get("t"))
        if ran is not None and made is not None:
            delays.append((ran - made) / 60.0)
    # WHY run_ids, not first_run_t: first_run_t is the first live run, and a window of replays is still tested
    tested = any(suite.get("run_ids") for commit in commits for suite in (commit.get("suites") or {}).values())
    tests = list(grid.get("tests") or [])
    flaky = sum(1 for test in tests if "flaky" in (test.get("cells") or {}).values()) if tested else None
    newest = decided[-1] if decided else None
    source = {"code_sha": newest["sha"] if newest else None,
              "run_ids": [rid for suite in ((newest or {}).get("suites") or {}).values()
                          for rid in suite.get("run_ids") or []]}
    share = (lambda n: n / total if total else None)
    values = {"main_green": (share(count["green"]), total), "red_broken": (share(count["broken"]), total),
              "red_flaky_only": (share(count["flaky_only"]), total),
              "time_to_signal_min": (round(statistics.median(delays), 3) if delays else None, len(delays)),
              "flaky_tests": (flaky, len(tests) if tested else 0)}
    return [{"schema": "vt-kpi-point/1", "kpi": kpi, "t": t, "value": values[kpi][0], "n": values[kpi][1],
             "status": "measured" if values[kpi][0] is not None else "not_measured",
             "labels": {"lane": "spec", "role": "release"}, "source": source} for kpi in HEALTH]


# ------------------------------------------------------------------------------------------------ git (read only)

def _git(root: Path, *args: str, timeout: int = 60) -> str | None:
    # WHY GIT_OPTIONAL_LOCKS=0: reading a checkout must never take its index.lock (vibetracks/spec/tree.py ``_git``)
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0")
    try:
        done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=timeout, env=env)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def branch_ref(root: Path, branch: str) -> str:
    """``refs/heads/<branch>`` when the checkout has it, else the name as given (a remote-tracking ref, a sha)."""

    local = f"refs/heads/{branch}"
    return local if _git(root, "rev-parse", "--verify", "--quiet", f"{local}^{{commit}}") else branch


def branch_tip(root: Path, branch: str | None) -> str | None:
    if not branch:
        return None
    return (_git(root, "rev-parse", "--verify", "--quiet", f"{branch_ref(root, branch)}^{{commit}}") or "").strip() or None


def first_parent(root: Path, branch: str | None, limit: int | None = WINDOW) -> list[dict[str, Any]]:
    """The newest ``limit`` commits of ``branch``'s first-parent line, oldest first: full sha, subject, committer time
    (RFC 3339) and author name. [] when the branch is not there."""

    if not branch:
        return []
    args = ["log", "--first-parent", "--format=%H%x1f%cI%x1f%an%x1f%s"]
    if limit:
        args.append(f"-n{int(limit)}")
    text = _git(root, *args, branch_ref(root, branch), "--")
    out = []
    for line in (text or "").splitlines():
        parts = line.split("\x1f", 3)
        if len(parts) == 4:
            out.append({"sha": parts[0], "t": parts[1], "author": parts[2], "title": parts[3]})
    out.reverse()
    return out


def first_parent_shas(root: Path, branch: str | None) -> set[str]:
    """Every full sha on ``branch``'s first-parent line (membership, not ancestry: PEP 0012 §6.1)."""

    if not branch:
        return set()
    text = _git(root, "rev-list", "--first-parent", branch_ref(root, branch), "--", timeout=120)
    return {line.strip() for line in (text or "").splitlines() if line.strip()}


#: ``(root, tip) -> {short sha: position}``: a line is read once per branch tip (a few kept).
_POSITIONS: dict[tuple[str, str], dict[str, int]] = {}


def line_positions(root: Path | None, branch: str | None) -> dict[str, int]:
    """``{short sha: position}`` on ``branch``'s first-parent line, oldest 0; {} without the branch. Cached per tip."""

    if root is None or not branch:
        return {}
    tip = branch_tip(root, branch)
    if not tip:
        return {}
    key = (str(root), tip)
    if key not in _POSITIONS:
        text = _git(root, "rev-list", "--first-parent", "--reverse", tip, "--", timeout=120)
        if text is None:
            return {}
        if len(_POSITIONS) >= 8:
            _POSITIONS.clear()
        _POSITIONS[key] = {line.strip()[:SHA_LEN]: i for i, line in enumerate(text.splitlines()) if line.strip()}
    return _POSITIONS[key]


def commit_time(root: Path, sha: str) -> str | None:
    """The committer time of ``sha`` (RFC 3339), or None."""

    return (_git(root, "show", "-s", "--format=%cI", sha) or "").strip() or None


__all__ = ["GRID_FILE", "HEALTH", "SCHEMA", "WINDOW", "branch_tip", "build_grid", "commit_time", "first_parent",
           "first_parent_shas", "health_points", "line_positions", "run_start"]
