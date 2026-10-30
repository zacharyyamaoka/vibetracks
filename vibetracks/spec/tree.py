"""The feature tree, derived: track -> area -> feature -> check, every state computed from the latest runs.

    build_tree(config)   -> vt-spec-tree/1     (``python3 -m vibetracks spec tree``: the checkout as it stands)
    release_tree(config) -> vt-spec-tree/1     (the release branch's spec, with each suite's latest run)
    write_tree(config)   -> <results>/tree.json  (every ``spec run``; ``vt spec tree --write``; the bundle's spec.tree)
    gaps(tree)           -> what is unproven     (``python3 -m vibetracks spec gaps``)

**Whose spec ``tree.json`` is** (fix round Q-03): the release's. The feature notes, HEAD and stale marks are read from
the [repos] checkout of ``vibe-spec.repo`` (vibetracks/spec/config.py ``release_root``) at ``vibe-spec.branch``'s tip,
as committed, whichever checkout ran: never a lane's unmerged notes, nor the main checkout's uncommitted edits or
another branch it has checked out. The runs are each suite's latest, a lane run too, labelled with its channel (shown,
never counted). A host with no [repos] checkout of the repo writes no tree and says so. WHY: the tree came from
whichever checkout wrote last, so a lane run published its own feature list as the track's spec, and the next write
from the main checkout flipped it back (753 differences measured on one real track).

Intent beside tests, joined by computed results (docs/peps/0007). Intent is the feature notes the track's
``vibe-spec.features`` descriptor reads (``features/VT-*.md``: their ``vibe-description`` and first paragraph),
placed under every one of their ``vibe-areas`` values or, when a note says ``vibe-parent: VT-0yy``, once under that
feature. A node placed under more than one parent says where else it is (``also``), and every count is over distinct
tests, so a test or a feature that appears twice is never counted twice (Zach, Oct 16: "if you allow multiple
entries, you can get double counting").
The tests are each suite's latest run (``runs_table.jsonl`` and its item file, written by ``vibetracks.spec.run``),
each under every feature its marker names, with the purpose its marker gives for that feature. Nothing here is stored
or typed, and a feature's ``vibe-status`` is shown as it is, never reinterpreted. A test no marker links sits under
"Unlinked checks · <suite>", so a coverage gap is shown, never hidden.

States (Zach, Oct 16: "For now let's just say pass or fail the tests"):

- A test: ``pass`` or ``fail`` (failed or errored) on its last run; ``notrun`` when it was skipped.
- A node: ``fail`` when any test under it failed, else ``pass`` when any passed, else ``notrun`` (its tests have
  not run yet), else ``notests`` (nothing links to it). Counts are passed / total over the distinct tests under it (a
  test that proves two features counts once in their area).
- Stale is a note, not a state: a test whose file changed since its run (the run's commit is not HEAD, or the file
  was written after the run started) says "ran on <sha>, before the latest change" on its last-run line. In the
  release tree, "changed" is a difference between the run's commit and the release branch's tip: a lane run's test
  whose file the release has not got ran on code that is not the track's yet.

``spec gaps`` lists features with no tests and tests without a purpose (linked with no purpose in words, or not
linked at all), and bugs reported in a feature note (a ``> [!quote] 🐞 Bug — YYYY-MM-DD`` callout) that no regression
check carries yet.

Bugs (docs/peps/0007, "Bugs"): a check linked with ``bug=`` is a *regression check*. Its link carries the report; a
feature node counts the distinct reports under it (``bugs: {total, failing}``, a report failing while any of its
checks fails). No new state, no tracker: the test is the record.
"""

from __future__ import annotations

import dataclasses
import io
import json
import os
import re
import subprocess
import tarfile
import tempfile
import threading
from collections.abc import Iterable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..descriptor import load_descriptor
from ..edits import read_note_exact
from ..errors import VibeTracksError
from ..notes import first_paragraph, parse_frontmatter
from ..project import TrackProject, load_project
from .axes import AxesError, roadmap_axes
from .config import SpecConfig, SpecError, release_root
from .history import load as load_history, verdict
from .marks import SPEC_ITEM_ID

SCHEMA = "vt-spec-tree/1"
RANK = {"fail": 0, "pass": 1, "notrun": 2, "notests": 3}
#: The words the page says for each state.
STATE_WORDS = {"pass": "Pass", "fail": "Fail", "notrun": "Not run yet", "notests": "No tests"}
OTHER_AREA = "other"
MESSAGE_MAX = 6000
INTENT_MAX = 900


# ------------------------------------------------------------------------------------------------ bug reports

BUG_HEAD = re.compile(r"^>[ \t]*\[!quote\][+-]?[ \t]*🐞[ \t]*Bug[ \t]*[—–-][ \t]*(\d{4}-\d{2}-\d{2})[ \t]*$", re.M)
BUG_SOURCE = re.compile(r"^source\s*:\s*(.+)$", re.I)
QUOTE_MARKS = "\"'“”‘’ \t"


def bug_key(text: Any) -> str:
    """A bug's words compared across a callout and a check's ``bug=``: case, spacing and quote marks do not matter."""

    return " ".join(str(text or "").strip(QUOTE_MARKS).split()).casefold().rstrip(".")


def bug_reports(body: str) -> list[dict[str, str]]:
    """The ``> [!quote] 🐞 Bug — YYYY-MM-DD`` callouts in a feature note's body: ``{reported, bug, source}`` each.

    The callout holds Zach's words (in quotes) and, on a ``Source:`` line, where he said it (a wikilink or a path)."""

    reports: list[dict[str, str]] = []
    lines = body.splitlines()
    for head in BUG_HEAD.finditer(body):
        start = body.count("\n", 0, head.start()) + 1
        words: list[str] = []
        source = ""
        for line in lines[start:]:
            if not line.startswith(">"):
                break
            text = line[1:].strip()
            found = BUG_SOURCE.match(text)
            if found:
                source = found.group(1).strip()
            elif text:
                words.append(text)
        reports.append({"reported": head.group(1), "bug": " ".join(words).strip(QUOTE_MARKS), "source": source})
    return reports


# ------------------------------------------------------------------------------------------------ the features

_FEATURES: dict[str, tuple[tuple, dict[str, Any]]] = {}
_LOCK = threading.Lock()


def _stamp(folder: Path, descriptor: Path) -> tuple:
    out = []
    for path in [descriptor, *sorted(folder.glob("*.md"))] if folder.is_dir() else [descriptor]:
        try:
            out.append((str(path), path.stat().st_mtime_ns))
        except OSError:
            continue
    return tuple(out)


def feature_index(config: SpecConfig) -> dict[str, Any]:
    """``{"areas": [{id, title, description}], "features": {id: {...}}, "problems": [...]}`` from the descriptor.

    Cached on the notes' mtimes: the page polls the tree every 10 s. A note that names no descriptor has no
    features and no problem (fix round Q-01): its checks are all "Unlinked checks"."""

    descriptor = config.features
    if descriptor is None:
        return {"areas": [], "features": {}, "problems": [], "title": None}
    try:
        project = load_project(descriptor)
    except VibeTracksError as error:
        return {"areas": [], "features": {}, "problems": [f"cannot read {descriptor}: {error}"]}
    stamp = _stamp(project.source, descriptor)
    with _LOCK:
        cached = _FEATURES.get(str(descriptor))
    if cached and cached[0] == stamp:
        return cached[1]
    index = _index_of(project, descriptor)
    with _LOCK:
        _FEATURES[str(descriptor)] = (stamp, index)
    return index


def _index_of(project: TrackProject, descriptor: Path) -> dict[str, Any]:
    """The feature index of a loaded project (``feature_index``'s, uncached)."""

    declared = dict(project.config.areas)
    axes = {}
    try:
        axes = roadmap_axes(descriptor)   # the axis titles, when declared (spec/axes.py; never the roadmap package)
    except AxesError:  # titles are a nicety; the area id stands in
        axes = {}
    features: dict[str, Any] = {}
    problems: list[str] = [f"{p.get('path')}: {p.get('error')}" for p in project.problems]
    for item in project.items:
        try:
            frontmatter = parse_frontmatter(read_note_exact(Path(item.absolute_path)))[0]
        except (OSError, UnicodeDecodeError, VibeTracksError):
            frontmatter = {}
        parent = frontmatter.get("vibe-parent")
        body = first_paragraph(item.body, limit=INTENT_MAX) if item.body else ""
        features[item.id] = {
            "id": item.id, "title": item.title, "status": item.status, "path": item.path,
            "area": item.areas[0] if item.areas else OTHER_AREA, "areas": list(item.areas),
            "parent": str(parent).strip() if isinstance(parent, str) and parent.strip() else None,
            "description": item.description, "intent": body if body and body != item.description else "",
            "review_packet": item.review_packet, "archived": item.status == "archived" or item.archived,
            "priority": item.priority, "bug_reports": bug_reports(item.body or ""),
        }
    for feature in features.values():
        if feature["parent"] and feature["parent"] not in features:
            problems.append(f"{feature['path']}: vibe-parent {feature['parent']} is not a feature; shown under its area")
            feature["parent"] = None
    # WHY a cycle check: a vibe-parent loop would make a feature its own ancestor and the tree infinite
    for feature in features.values():
        seen, at = {feature["id"]}, feature["parent"]
        while at:
            if at in seen:
                problems.append(f"{feature['path']}: vibe-parent cycle through {at}; shown under its area")
                feature["parent"] = None
                break
            seen.add(at)
            at = features[at]["parent"]
    used = []
    for feature in sorted(features.values(), key=lambda f: f["id"]):
        for area in feature["areas"] or [feature["area"]]:
            if area not in used:
                used.append(area)
    order = [area for area in declared if area in used] + sorted(area for area in used if area not in declared)
    areas = [{"id": area, "title": axes.get(area) or area.replace("-", " ").capitalize(),
              "description": declared.get(area) or ""} for area in order]
    return {"areas": areas, "features": features, "problems": problems, "title": project.title}


#: index_at's cache: a commit's notes never change, so (checkout, commit, descriptor) is the whole key.
_AT: dict[tuple[str, str, str], dict[str, Any]] = {}
_AT_MAX = 32


def index_at(config: SpecConfig, sha: str) -> dict[str, Any]:
    """``feature_index`` as commit ``sha`` holds the descriptor and its notes, never the working tree (the release
    tree, Q-03). The descriptor and the ``.md`` notes of its feature folder are read with ``git show`` and
    ``git archive`` into a scratch folder that is removed after; git's index and working tree are never touched."""

    if config.features is None:
        return {"areas": [], "features": {}, "problems": [], "title": None}
    rel = config.features.relative_to(config.root).as_posix()
    key = (str(config.root), sha, rel)
    with _LOCK:
        cached = _AT.get(key)
    if cached is not None:
        return cached
    with tempfile.TemporaryDirectory(prefix="vt-spec-tree-") as folder:
        index = _snapshot_index(config.root, sha, rel, Path(folder).resolve())
    with _LOCK:
        while len(_AT) >= _AT_MAX:
            _AT.pop(next(iter(_AT)))
        _AT[key] = index
    return index


def _snapshot_index(root: Path, sha: str, rel: str, into: Path) -> dict[str, Any]:
    def problem(text: str) -> dict[str, Any]:
        return {"areas": [], "features": {}, "problems": [text], "title": None}

    short = sha[:12]
    blob = _git_bytes(root, "show", f"{sha}:{rel}")
    if blob is None:
        return problem(f"cannot read {rel}: it is not in the release commit {short}")
    descriptor = into / rel
    descriptor.parent.mkdir(parents=True, exist_ok=True)
    descriptor.write_bytes(blob)
    try:
        source = load_descriptor(descriptor).source
        notes = source.resolve().relative_to(into).as_posix()
    except VibeTracksError as error:
        return problem(f"cannot read {rel}: {error}")
    except ValueError:
        return problem(f"cannot read {rel}: its feature folder is outside the repo")
    if notes == "." or (_git(root, "cat-file", "-t", f"{sha}:{notes}") or "").strip() == "tree":
        source.mkdir(parents=True, exist_ok=True)
        # None when the folder holds no note at that commit: an empty feature list, as an empty folder gives
        tar = _git_bytes(root, "archive", "--format=tar", sha, "--",
                         ":(glob)**/*.md" if notes == "." else f":(glob){notes}/**/*.md")
        if tar:
            with tarfile.open(fileobj=io.BytesIO(tar)) as archive:
                _extract(archive, into)
    try:
        project = load_project(descriptor)
    except VibeTracksError as error:
        return problem(f"cannot read {rel} at {short}: {str(error).replace(str(into) + os.sep, '')}")
    return _index_of(project, descriptor)


def _extract(archive: tarfile.TarFile, into: Path) -> None:
    if hasattr(tarfile, "data_filter"):
        archive.extractall(into, filter="data")
        return
    for member in archive.getmembers():          # an older Python: regular files and folders inside ``into`` only
        target = (into / member.name).resolve()
        if (member.isfile() or member.isdir()) and target.is_relative_to(into):
            archive.extract(member, into)


# ------------------------------------------------------------------------------------------------ the runs

def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    try:
        handle = path.open(encoding="utf-8")
    except OSError:
        return rows
    with handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                rows.append(row)
    return rows


def run_channel(row: Mapping[str, Any], release_branch: str | None = None) -> str:
    """``release`` or ``lane`` for one run row (PEP 0011 §2.1): its ``channel`` facet, or, for a row written before
    runs carried one, a clean tree on ``release_branch``."""

    facets = row.get("facets") or {}
    if facets.get("channel") in ("release", "lane"):
        return facets["channel"]
    clean = facets.get("dirty") is False
    return "release" if clean and release_branch and facets.get("branch") == release_branch else "lane"


def latest_runs(out: Path, suites: Iterable[str], channel: str | None = None,
                release_branch: str | None = None, root: Path | None = None) -> dict[str, dict[str, Any]]:
    """Each suite's latest row of ``runs_table.jsonl``; with ``channel``, of that channel only (``release``: the runs
    that count).

    Latest is by recency on the release line, never by file order (PEP 0012 §6.1): among the suite's release rows whose
    commit is on ``release_branch``'s first-parent line (read in ``root``), the one at the newest commit (then the newest
    ``t``); that one against every other row by ``t``, where a historical run's ``t`` is its commit's time; on a tie the
    row appended last. WHY: ``vt spec backfill`` appends old commits' runs after the live one, and file order made the
    oldest commit backfilled last the suite's latest run. Without ``root`` or a release branch, by ``t`` alone."""

    from .grid import SHA_LEN, line_positions  # noqa: PLC0415

    order = list(dict.fromkeys(suites))
    wanted = set(order)
    positions = line_positions(root, release_branch)
    on_line: dict[str, tuple[tuple, dict[str, Any]]] = {}
    others: dict[str, tuple[tuple, dict[str, Any]]] = {}
    for index, row in enumerate(read_jsonl(out / "runs_table.jsonl")):
        facets = row.get("facets") or {}
        suite = facets.get("suite")
        if suite not in wanted:
            continue
        kind = run_channel(row, release_branch)
        if channel is not None and kind != channel:
            continue
        stamp = _epoch(row.get("t"))
        recency = (stamp if stamp is not None else float("-inf"), index)
        position = positions.get(str(facets.get("sha") or "")[:SHA_LEN]) if kind == "release" else None
        if position is not None:
            key = (position, *recency)
            if suite not in on_line or key > on_line[suite][0]:
                on_line[suite] = (key, row)
        elif suite not in others or recency > others[suite][0]:
            others[suite] = (recency, row)
    latest: dict[str, dict[str, Any]] = {}
    for suite in order:
        candidates = ([(on_line[suite][0][1:], on_line[suite][1])] if suite in on_line else []) + \
            ([others[suite]] if suite in others else [])
        if candidates:
            latest[suite] = max(candidates, key=lambda pair: pair[0])[1]
    return latest


def run_items(out: Path, run: Mapping[str, Any]) -> list[dict[str, Any]]:
    spec = run.get("items") if isinstance(run.get("items"), Mapping) else {}
    path = spec.get("path")
    if not isinstance(path, str):
        return []
    resolved = (out / path).resolve()
    if not resolved.is_relative_to(out.resolve()):
        return []
    return read_jsonl(resolved)


# ------------------------------------------------------------------------------------------------ git

def _git(root: Path, *args: str) -> str | None:
    # WHY GIT_OPTIONAL_LOCKS=0: `git status` otherwise refreshes the index under index.lock; the tree is now written
    # after every run and by `vt spec tree --write`, and reading a checkout must never make a person's own git command
    # (or a peer's) fail on "index.lock exists"
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0")
    try:
        done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=30, env=env)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def _git_bytes(root: Path, *args: str) -> bytes | None:
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0")
    try:
        done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, timeout=60, env=env)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def head_of(root: Path) -> dict[str, Any]:
    """``{sha, short, dirty, branch}`` of the checkout now. ``dirty``: any tracked change or untracked file."""

    sha = (_git(root, "rev-parse", "HEAD") or "").strip() or None
    status = _git(root, "status", "--porcelain")
    branch = (_git(root, "rev-parse", "--abbrev-ref", "HEAD") or "").strip() or None
    return {"sha": sha, "short": sha[:12] if sha else None, "dirty": bool(status and status.strip()),
            "branch": branch}


def changed_since(root: Path, sha: str | None) -> set[str] | None:
    """Files that differ between ``sha`` and the working tree, plus untracked files; None when ``sha`` is unknown."""

    if not sha or _git(root, "cat-file", "-e", f"{sha}^{{commit}}") is None:
        return None
    diff = _git(root, "diff", "--name-only", sha)
    others = _git(root, "ls-files", "--others", "--exclude-standard")
    if diff is None:
        return None
    return {line for line in (diff + "\n" + (others or "")).splitlines() if line}


def changed_between(root: Path, sha: str | None, tip: str) -> set[str] | None:
    """Files that differ between commits ``sha`` and ``tip``; None when ``sha`` is unknown."""

    if not sha or _git(root, "cat-file", "-e", f"{sha}^{{commit}}") is None:
        return None
    diff = _git(root, "diff", "--name-only", sha, tip)
    return None if diff is None else {line for line in diff.splitlines() if line}


def _epoch(text: Any) -> float | None:
    if not isinstance(text, str):
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)).timestamp()


# ------------------------------------------------------------------------------------------------ the tree

def _check_state(item: Mapping[str, Any]) -> str:
    status = item.get("status")
    if status in ("fail", "error"):
        return "fail"
    return "pass" if status == "pass" else "notrun"


def worst(states: Iterable[str]) -> str:
    """A parent's state from its children's: fail > pass > not run yet > no tests."""

    return min(states, key=lambda s: RANK.get(s, len(RANK)), default="notests")


def _node(node_id: str, kind: str, title: str, **extra: Any) -> dict[str, Any]:
    return {"id": node_id, "kind": kind, "title": title, "state": "notests", "passed": 0, "total": 0, "suites": [],
            "children": [], **extra}


def _roll(node: dict[str, Any], checks: dict[str, dict[str, Any]]) -> set[str]:
    """Fill ``node``'s state, counts, suites and last-run line from the distinct checks under it; returns their ids."""

    if node["kind"] == "check":
        return {node["id"]}
    ids: set[str] = set()
    for child in node["children"]:
        ids |= _roll(child, checks)
    mine = [checks[i] for i in ids]
    node["state"] = worst(c["state"] for c in mine)
    node["total"] = len(mine)
    node["passed"] = sum(1 for c in mine if c["state"] == "pass")
    node["failed"] = sum(1 for c in mine if c["state"] == "fail")
    node["skipped"] = sum(1 for c in mine if c["state"] == "notrun")
    node["stale"] = sum(1 for c in mine if c["stale"])
    node["suites"] = sorted({c["suite"] for c in mine})
    ran = sorted({(c["run_t"] or "", c["sha"] or "") for c in mine})
    node["last_run"] = {"t": ran[-1][0] or None, "sha": ran[-1][1] or None} if ran else None
    return ids


def _bug_states(node: dict[str, Any]) -> dict[tuple[str, str], bool]:
    """``{(bug words, reported): still failing}`` for the distinct reports guarded by the checks under ``node``."""

    if node["kind"] == "check":
        bug = node.get("bug")
        return {(bug_key(bug["bug"]), bug["reported"]): node["state"] == "fail"} if bug else {}
    found: dict[tuple[str, str], bool] = {}
    for child in node["children"]:
        for key, failing in _bug_states(child).items():
            found[key] = found.get(key, False) or failing
    return found


def _roll_bugs(node: dict[str, Any]) -> None:
    """Fill ``bugs: {total, failing}`` on every non-check node: one report guarded by three checks counts once."""

    if node["kind"] == "check":
        return
    for child in node["children"]:
        _roll_bugs(child)
    states = _bug_states(node)
    node["bugs"] = {"total": len(states), "failing": sum(1 for failing in states.values() if failing)}


def _stale(config: SpecConfig, file: str | None, changed: set[str] | None, same_head: bool,
           started: float | None) -> bool:
    if not file:
        return False
    if changed is None:
        return True                    # the run's commit is not in this history
    if file not in changed:
        return False
    if not same_head:
        return True
    try:
        return started is not None and (config.root / file).stat().st_mtime > started
    except OSError:
        return True


def build_tree(config: SpecConfig, now: str | None = None, at: tuple[str, str] | None = None) -> dict[str, Any]:
    """vt-spec-tree/1 for ``config``'s track: the tree, its suites' latest runs and the checkout's HEAD.

    ``at`` = ``(commit, branch)`` reads the spec as that commit holds it instead of the working tree: its feature
    notes, a clean HEAD at it, and stale marks against it (``release_tree``)."""

    out = config.out
    if at is None:
        index = feature_index(config)
        head = head_of(config.root)

        def changes(sha: str | None) -> set[str] | None:
            return changed_since(config.root, sha)
    else:
        tip, branch = at
        index = index_at(config, tip)
        head = {"sha": tip, "short": tip[:12], "dirty": False, "branch": branch}

        def changes(sha: str | None) -> set[str] | None:
            return changed_between(config.root, sha, tip)
    features = index["features"]
    runs = latest_runs(out, config.suites, release_branch=config.branch, root=config.root)
    red_first = load_history(out)["checks"]
    checks: dict[str, dict[str, Any]] = {}
    suites = []
    for suite_id, suite in config.suites.items():
        run = runs.get(suite_id)
        if run is None:
            suites.append({"id": suite_id, "title": suite.title, "runner": suite.runner, "state": "notrun", "run": None})
            continue
        facets = run.get("facets") or {}
        sha = run.get("head") or facets.get("sha")
        changed = changes(sha)
        started = _epoch(run.get("t"))
        same_head = bool(sha and head["sha"] and head["sha"].startswith(sha))
        items = run_items(out, run)
        for item in items:
            status = item.get("status")
            purposes = item.get("purposes") if isinstance(item.get("purposes"), dict) else {}
            features_of = list(item.get("features") or [])
            check = {
                "id": item.get("item_id"), "kind": "check", "title": item.get("title") or item.get("item_id"),
                "suite": suite_id, "file": item.get("file"), "line": item.get("line"), "status": status,
                "state": _check_state(item),
                "stale": _stale(config, item.get("file"), changed, same_head, started),
                "features": features_of, "purposes": purposes,
                "bugs": item.get("bugs") if isinstance(item.get("bugs"), dict) else {},
                "with_purpose": bool(features_of) and all(f in purposes for f in features_of),
                "duration_s": item.get("duration_s"),
                "message": (item.get("message") or "")[-MESSAGE_MAX:] if status != "pass" else None,
                "run_id": run.get("run_id"), "sha": facets.get("sha"), "dirty": facets.get("dirty"),
                "run_t": run.get("t"), "holder": bool(item.get("holder")), "mode": facets.get("mode") or "headless",
                # what the test left behind (vibetracks/spec/artifacts.py); sources are relative to <results>/artifacts
                "attachments": [a for a in item.get("attachments") or [] if isinstance(a, dict)],
                "links": [link for link in item.get("links") or [] if isinstance(link, dict)],
            }
            if check["bugs"]:
                # red first (vibetracks/spec/history.py): a bug test no run has seen fail is open work
                check["red_first"] = verdict(red_first.get(str(check["id"])))
            if check["id"] is not None:
                checks[check["id"]] = check
        metrics = run.get("metrics") or {}
        suites.append({"id": suite_id, "title": suite.title, "runner": suite.runner,
                       "state": worst(c["state"] for c in checks.values() if c["suite"] == suite_id), "run": {
            "run_id": run.get("run_id"), "t": run.get("t"), "sha": facets.get("sha"), "dirty": facets.get("dirty"),
            "target": facets.get("target"), "branch": facets.get("branch"), "head_line": run.get("head_line"),
            "mode": facets.get("mode") or "headless",
            # WHY: the tree shows each suite's latest run, lane runs too; its channel lets a view style a lane run
            # (shown, never counted) apart from a release run (PEP 0011 §2.1, Zach's P8; P6: claimed vs proposed)
            "channel": run_channel(run, config.branch),
            "exit_code": run.get("exit_code"), "problem": run.get("problem"), "reported": run.get("reported"),
            "items": len(items), "metrics": metrics, "log": run.get("log"), "at_head": same_head,
            "stale": sum(1 for c in checks.values() if c["suite"] == suite_id and c["stale"]),
        }})

    track = _node("track", "track", config.title or config.track)
    area_nodes = {area["id"]: _node(f"area:{area['id']}", "area", area["title"], area=area["id"],
                                    description=area["description"]) for area in index["areas"]}
    feature_nodes: dict[str, dict[str, Any]] = {}
    for feature in sorted(features.values(), key=lambda f: f["id"]):
        if feature["archived"]:
            continue
        feature_nodes[feature["id"]] = _node(
            f"feature:{feature['id']}", "feature", feature["title"],
            feature={**{k: feature[k] for k in ("id", "status", "path", "area", "parent", "description", "intent",
                                                "review_packet", "priority")},
                     # copies: ``guarded`` is this tree's fact, and the feature index is cached across trees
                     "bug_reports": [dict(report) for report in feature["bug_reports"]]})
    unknown_features: dict[str, list[str]] = {}
    unlinked: dict[str, dict[str, Any]] = {}

    def home_of(mark: str) -> str:
        """The feature a mark places a check under: the feature itself, or, for a spec item's id (VT-076.1, PEP 0019),
        the feature its id starts with."""

        if mark not in feature_nodes and SPEC_ITEM_ID.match(mark) and mark.split(".", 1)[0] in feature_nodes:
            return mark.split(".", 1)[0]
        return mark

    for check in checks.values():
        placed = False
        homes = list(dict.fromkeys(home_of(fid) for fid in check["features"] if home_of(fid) in feature_nodes))
        done: set[str] = set()
        for mark in check["features"]:
            feature_id = home_of(mark)
            node = feature_nodes.get(feature_id)
            if node is None:
                # WHY not a problem for a spec item's id: it names a requirement of the track, not a feature note
                if not SPEC_ITEM_ID.match(mark):
                    unknown_features.setdefault(feature_id, []).append(check["id"])
                continue
            if feature_id in done:
                continue
            done.add(feature_id)
            # under a feature, a check carries its purpose for THAT feature (one check can serve two purposes), and
            # says which other features it is also under
            node["children"].append(dict(check, feature=feature_id,
                                         purpose=check["purposes"].get(feature_id) or check["purposes"].get(mark),
                                         bug=check["bugs"].get(feature_id),
                                         also=[{"id": f"feature:{other}", "title": feature_nodes[other]["title"],
                                                "label": other} for other in homes if other != feature_id]))
            placed = True
        if not placed:
            suite_id = check["suite"]
            group = unlinked.get(suite_id)
            if group is None:
                group = unlinked[suite_id] = _node(f"unlinked:{suite_id}", "unlinked",
                                                   f"Unlinked checks · {suite_id}", suite=suite_id)
            group["children"].append(dict(check, purpose=None, bug=None))
    for node in feature_nodes.values():
        # a reported bug is guarded once a regression check on this feature carries its words
        guarded = {bug_key(c["bug"]["bug"]) for c in node["children"] if c["kind"] == "check" and c.get("bug")}
        for report in node["feature"]["bug_reports"]:
            report["guarded"] = bug_key(report["bug"]) in guarded
    for feature_id, node in feature_nodes.items():
        node["children"].sort(key=lambda c: (RANK.get(c["state"], 9), c["suite"], str(c["file"]), c.get("line") or 0))
        parent = features[feature_id]["parent"]
        if parent and parent in feature_nodes:
            feature_nodes[parent]["children"].append(node)   # vibe-parent: one placement, under that feature
            continue
        # under every one of its areas; each placement is its own node (its `also` names the others) sharing one
        # list of children, and the roll-up counts distinct tests, so a second placement adds nothing to a total
        node["purposeless"] = sum(1 for c in node["children"] if c["kind"] == "check" and not c.get("purpose"))
        homes = list(dict.fromkeys(features[feature_id]["areas"] or [features[feature_id]["area"]]))
        for nth, area in enumerate(homes):
            placement = node if nth == 0 else dict(node)
            placement["also"] = [{"id": f"area:{a}", "title": area_nodes[a]["title"], "label": area_nodes[a]["title"]}
                                 for a in homes if a != area]
            area_nodes[area]["children"].append(placement)
    for area in area_nodes.values():
        if area["children"]:
            track["children"].append(area)
    for suite_id in config.suites:
        if suite_id in unlinked:
            unlinked[suite_id]["children"].sort(key=lambda c: (RANK.get(c["state"], 9), str(c["file"]), c.get("line") or 0))
            track["children"].append(unlinked[suite_id])
    _roll(track, checks)
    _roll_bugs(track)
    for node in feature_nodes.values():
        node["purposeless"] = sum(1 for c in node["children"] if c["kind"] == "check" and not c.get("purpose"))
    problems = list(index["problems"]) + [
        f"{len(ids)} check(s) name {feature_id}, which is not a feature note: "
        + ", ".join(sorted(ids)[:3]) + ("…" if len(ids) > 3 else "")
        for feature_id, ids in sorted(unknown_features.items())]
    return {
        "schema": SCHEMA, "track": config.track, "generated_at": now or datetime.now().astimezone().isoformat(timespec="seconds"),
        "head": head, "root": track, "suites": suites, "problems": problems, "words": STATE_WORDS,
        "counts": {"checks": len(checks), "passed": track["passed"], "failed": track["failed"],
                   "skipped": track["skipped"], "stale": track["stale"], "features": len(feature_nodes),
                   "features_with_checks": sum(1 for n in feature_nodes.values() if n["total"]),
                   "linked": sum(1 for c in checks.values() if c["features"]),
                   "with_purpose": sum(1 for c in checks.values() if c["with_purpose"]),
                   "unlinked": sum(len(g["children"]) for g in unlinked.values()),
                   "bugs": track["bugs"]["total"], "bugs_failing": track["bugs"]["failing"],
                   "bug_tests_never_red": sum(1 for c in checks.values() if (c.get("red_first") or {}).get("never_red")),
                   "bug_tests_changed_with_fix": sum(1 for c in checks.values()
                                                     if (c.get("red_first") or {}).get("changed_with_fix"))},
        "results": str(out),
    }


# ------------------------------------------------------------------------------------------------ the tree file

TREE_FILE = "tree.json"
KINDS = ("track", "area", "feature", "check", "unlinked")


def results_ref(config: SpecConfig) -> str:
    """The results folder as the space names it: ``producers/spec-<slug>`` (a pre-0011 one: its own name)."""

    out = config.out
    return f"{out.parent.name}/{out.name}" if out.parent.name == "producers" else out.name


def release_config(config: SpecConfig) -> SpecConfig:
    """``config`` read from the release checkout (config.py ``release_root``) instead of the run's ``--checkout``."""

    root = release_root(config)
    if root == config.root:
        return config
    features = root / config.features.relative_to(config.root) if config.features is not None else None
    return dataclasses.replace(config, root=root, features=features)


def release_tree(config: SpecConfig, now: str | None = None) -> tuple[SpecConfig, dict[str, Any], str]:
    """``(the release config, its tree, where the spec came from in words)``: the release checkout's spec at the tip of
    ``vibe-spec.branch``, with each suite's latest run, whichever checkout ran (fix round Q-03; the module docstring).

    Raises SpecError when this host has no [repos] checkout of the repo, or the branch is not in it. WHY the working
    tree when there is no release branch: then no run ever counts, and the checkout as it stands is the only spec."""

    release = release_config(config)
    branch = release.branch
    if not branch:
        tree = build_tree(release, now)
        head = tree["head"]
        return release, tree, (f"the spec at HEAD {head['short']}{' + dirty' if head['dirty'] else ''} "
                               "(no release branch)")
    tip = (_git(release.root, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}^{{commit}}") or "").strip()
    if not tip:
        raise SpecError(f"the release branch {branch} is not in the checkout this host reads "
                        f"{release.repo or release.track} from")
    return release, build_tree(release, now, at=(tip, branch)), f"the spec on {branch} at {tip[:12]}"


def tree_document(config: SpecConfig, tree: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """vt-spec-tree/1 as ``<results>/tree.json`` holds it (PEP 0011 contract C(3)): ``release_tree`` (or ``tree``, a
    tree of ``config``) exactly, except

    - ``results`` is ``producers/spec-<slug>``, and no string holds the checkout's or any other absolute path (a
      path inside the checkout is relative, any other its basename "(outside the repo)": vibetracks/spec/paths.py);
    - there is no ``run`` block: whether a run is going is vt serve's ``/processes``, never a file;
    - ``generated_at`` is the newest suite run's time, the data's own time. WHY: a compute time would change the bytes
      on every write, and the file is rewritten only when its content changes (PEP 0011 §2.6, "No compute time in
      state files"), so folder-sync uploads, and trashes, only real changes."""

    from .paths import portable  # noqa: PLC0415

    if tree is None:
        config, tree, _source = release_tree(config)
    doc = portable({key: value for key, value in tree.items() if key != "run"}, config.root)
    doc["results"] = results_ref(config)
    times = [(stamp, run["t"]) for run in (s.get("run") for s in doc.get("suites") or []) if run
             for stamp in [_epoch(run.get("t"))] if stamp is not None]
    doc["generated_at"] = max(times)[1] if times else None
    return doc


def write_tree(config: SpecConfig, tree: Mapping[str, Any] | None = None) -> tuple[Path, bool, str]:
    """Write ``<results>/tree.json`` atomically, only when its bytes change; ``(path, written, where the spec came
    from in words)``. Without ``tree``, the file is the release tree (``release_tree``; SpecError when this host has
    no release checkout, and then nothing is written). The mode is the umask's (vibetracks/spec/files.py)."""

    from .files import write_atomic  # noqa: PLC0415

    if tree is None:
        config, tree, source = release_tree(config)
    else:
        source = "the tree given"
    doc = tree_document(config, tree)
    config.out.mkdir(parents=True, exist_ok=True)
    path = config.out / TREE_FILE
    text = json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n"
    return path, write_atomic(path, text, if_changed=True), source


def check_tree(doc: Any) -> list[str]:
    """What is wrong with ``doc`` as a ``tree.json`` (vt-spec-tree/1, contract C(3)); [] when nothing is.

    vt-spec-tree/1 is a contract kept as it is (PEP 0011 §2, "Versioning"), checked by its own code: this."""

    from .paths import TOKEN, is_host_path  # noqa: PLC0415

    found: list[str] = []
    if not isinstance(doc, dict):
        return ["not a JSON object"]
    if doc.get("schema") != SCHEMA:
        found.append(f"schema is {doc.get('schema')!r}, not {SCHEMA!r}")
    for key, kind in (("track", str), ("head", dict), ("root", dict), ("suites", list), ("problems", list),
                      ("words", dict), ("counts", dict), ("results", str)):
        if not isinstance(doc.get(key), kind):
            found.append(f"{key} is missing or not a {kind.__name__}")
    if doc.get("generated_at") is not None and _epoch(doc.get("generated_at")) is None:
        found.append("generated_at is not a time")
    if "run" in doc:
        found.append("a run block: live run status comes from vt serve /processes, never the file")
    results = doc.get("results")
    if isinstance(results, str) and (results.startswith(("/", "~")) or re.match(r"^[A-Za-z]:", results)
                                     or ".." in results.split("/")):
        found.append(f"results {results!r} is not relative to the space")
    head = doc.get("head") if isinstance(doc.get("head"), dict) else {}
    if head and not {"sha", "short", "dirty", "branch"} <= set(head):
        found.append("head lacks sha, short, dirty or branch")
    for key, value in (doc.get("counts") or {}).items() if isinstance(doc.get("counts"), dict) else ():
        if not isinstance(value, int) or isinstance(value, bool):
            found.append(f"counts.{key} is not a whole number")

    def node(item: Any, where: str) -> None:
        if not isinstance(item, dict):
            found.append(f"{where}: not an object")
            return
        if not isinstance(item.get("id"), str) or item.get("kind") not in KINDS or not isinstance(item.get("title"), str):
            found.append(f"{where}: needs an id, a kind ({', '.join(KINDS)}) and a title")
        if item.get("state") not in RANK:
            found.append(f"{where}: state {item.get('state')!r} is not one of {', '.join(RANK)}")
        if item.get("kind") == "check":
            return
        passed, total = item.get("passed"), item.get("total")
        if not (isinstance(passed, int) and isinstance(total, int) and 0 <= passed <= total):
            found.append(f"{where}: passed / total are not counts")
        if not isinstance(item.get("children"), list):
            found.append(f"{where}: children is not a list")
            return
        for nth, child in enumerate(item["children"]):
            node(child, f"{where}.children[{nth}]")

    if isinstance(doc.get("root"), dict):
        node(doc["root"], "root")
    for nth, suite in enumerate(doc.get("suites") or [] if isinstance(doc.get("suites"), list) else []):
        if not isinstance(suite, dict) or not isinstance(suite.get("id"), str) or suite.get("state") not in RANK \
                or not (suite.get("run") is None or isinstance(suite.get("run"), dict)):
            found.append(f"suites[{nth}]: needs an id, a state and a run (or null)")
        elif isinstance(suite.get("run"), dict) and suite["run"].get("channel", "lane") not in ("release", "lane"):
            # optional (a tree written before runs said it has none), and then release or lane only
            found.append(f"suites[{nth}]: channel {suite['run'].get('channel')!r} is neither release nor lane")
    text = json.dumps(doc, ensure_ascii=False)
    for match in TOKEN.finditer(text.replace("\\n", "\n").replace('\\"', '"')):
        if match.group("scheme") or is_host_path(match.group("path")):
            found.append(f"an absolute path: {match.group(0)[:80]}")
            break
    return found


def walk(node: Mapping[str, Any]) -> Iterable[Mapping[str, Any]]:
    yield node
    for child in node.get("children") or []:
        yield from walk(child)


def gaps(tree: Mapping[str, Any]) -> dict[str, Any]:
    """The tree's gaps: features with no tests, and tests without a purpose (linked with none, or not linked)."""

    # a feature placed under two areas appears twice in the tree: each is listed once
    features = list({n["id"]: n for n in walk(tree["root"]) if n["kind"] == "feature"}.values())
    no_tests = [{"id": n["feature"]["id"], "title": n["title"], "status": n["feature"]["status"],
                 "area": n["feature"]["area"]} for n in features if n["total"] == 0]
    bug_checks = list({c["id"]: c for c in walk(tree["root"]) if c["kind"] == "check" and c.get("red_first")}.values())
    never_red = [{"check": c["id"], "features": sorted(c.get("bugs") or {}), "state": c["state"],
                  "bug": next(iter((c.get("bugs") or {}).values()), {}).get("bug")}
                 for c in bug_checks if c["red_first"]["never_red"]]
    changed = [{"check": c["id"], "features": sorted(c.get("bugs") or {}), "file": c.get("file"),
                "red": (c["red_first"]["first_red"] or {}).get("sha"),
                "green": (c["red_first"]["first_green"] or {}).get("sha")}
               for c in bug_checks if c["red_first"]["changed_with_fix"]]
    linked_no_purpose = sorted({(c["feature"], c["id"]) for n in features for c in n["children"]
                                if c["kind"] == "check" and not c.get("purpose")})
    unlinked = {n["suite"]: n["total"] for n in tree["root"]["children"] if n["kind"] == "unlinked"}
    reported = [{"feature": n["feature"]["id"], **report} for n in features
                for report in n["feature"].get("bug_reports") or [] if not report.get("guarded")]
    return {"features_without_tests": no_tests, "bugs_without_test": reported,
            "tests_without_purpose": {"linked": [{"feature": f, "check": c} for f, c in linked_no_purpose],
                                      "unlinked": unlinked},
            "bug_tests_never_red": never_red, "bug_tests_changed_with_fix": changed,
            "counts": {"features": len(features), "features_without_tests": len(no_tests),
                       "linked_without_purpose": len(linked_no_purpose), "unlinked": sum(unlinked.values()),
                       "bugs_without_test": len(reported), "bug_tests_never_red": len(never_red),
                       "bug_tests_changed_with_fix": len(changed)}}


def format_gaps(tree: Mapping[str, Any], verbose: bool = False) -> str:
    found = gaps(tree)
    counts = found["counts"]
    head = tree["head"]
    totals = tree["counts"]
    lines = [f"{tree['track']} · HEAD {head['short']}{' + dirty' if head['dirty'] else ''} · {totals['checks']} tests, "
             f"{totals['passed']} passed, {totals['failed']} failed · {totals['features_with_checks']} of "
             f"{totals['features']} features have tests"]
    lines.append(f"\nFeatures with no tests ({counts['features_without_tests']}):")
    by_area: dict[str, list[str]] = {}
    for row in found["features_without_tests"]:
        by_area.setdefault(row["area"], []).append(row["id"] + (" (done)" if row["status"] == "done" else ""))
    lines += [f"  {area}: {', '.join(ids)}" for area, ids in by_area.items()]
    unlinked = found["tests_without_purpose"]["unlinked"]
    lines.append(f"\nTests without a purpose ({counts['linked_without_purpose'] + counts['unlinked']}): "
                 f"{counts['linked_without_purpose']} linked with no purpose in words, {counts['unlinked']} not linked"
                 + (f" ({', '.join(f'{suite} {n}' for suite, n in unlinked.items())})" if unlinked else ""))
    for row in found["tests_without_purpose"]["linked"]:
        lines.append(f"  {row['feature']} · {row['check']}")
    lines.append(f"\nBugs reported, no failing test yet ({counts['bugs_without_test']}):")
    for row in found["bugs_without_test"]:
        lines.append(f"  {row['feature']} · {row['reported']} · \"{row['bug']}\"" + (f" ({row['source']})" if row["source"] else ""))
    lines.append(f"\nBug tests never seen red ({counts['bug_tests_never_red']}): no run has seen them fail, so nothing "
                 "shows they catch the bug")
    for row in found["bug_tests_never_red"]:
        lines.append(f"  {', '.join(row['features'])} · {row['check']} · \"{row['bug']}\"")
    lines.append(f"\nBug tests changed with the fix ({counts['bug_tests_changed_with_fix']}): the test file differs "
                 "between its first red and its first green; check it wasn't weakened")
    for row in found["bug_tests_changed_with_fix"]:
        lines.append(f"  {', '.join(row['features'])} · {row['check']} · {row['file']} · red {row['red']} → green {row['green']}")
    if verbose:
        for group in tree["root"]["children"]:
            if group["kind"] == "unlinked":
                lines += [f"  unlinked · {check['id']}  {check['file']}:{check['line']}" for check in group["children"]]
    if tree.get("problems"):
        lines.append("\nProblems:")
        lines += [f"  {p}" for p in tree["problems"]]
    return "\n".join(lines)


__all__ = ["RANK", "SCHEMA", "STATE_WORDS", "TREE_FILE", "bug_key", "bug_reports", "build_tree", "changed_between",
           "changed_since", "check_tree", "feature_index", "format_gaps", "gaps", "head_of", "index_at", "latest_runs",
           "read_jsonl", "release_config", "release_tree", "results_ref", "run_items", "tree_document", "walk", "worst",
           "write_tree"]
