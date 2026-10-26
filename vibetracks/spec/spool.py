"""Ad-hoc pytest runs, filed under the track whose suite they ran (docs/peps/0012 §2.4, "every pytest run", piece 1).

    drain(config, now)   -> notes     (``vt ingest``, once per pass, under the ingest lock)
    unmatched_files()    -> [Path]    (``vt check`` counts them)

The pytest plugin in spool mode (vibetracks/spec/pytest_plugin/vt_pytest_json.py, loaded without ``--vt-json``) writes
one ``vt-pytest-spool/1`` file per session to ``~/.vibetracks/spool/pytest/<utc>-<pid>.json``. Each pass of ``vt ingest``
maps every such file to a track: the note (in this host's spaces) whose ``vibe-spec.repo`` is the file's repo and one
of whose ``pytest`` suites' ``start`` covers every test file it ran (the longest start wins). It appends one ``vt-run/1``
row and its items to that track's ``producers/spec-<slug>/`` under the results directory's busy lock, its channel by
the release rule (vibetracks/spec/run.py ``channel_of``: almost always ``lane``), then deletes the spool file.

A file no track takes moves to ``spool/pytest/unmatched/`` and is deleted after 7 days; ``vt check`` counts what is
there. A file whose track is busy (a ``spec run`` holds its lock) stays for the next pass.

WHY item ids are the repo's nodeids: ``spec run`` runs pytest with ``--rootdir`` at the checkout, so its ids are
relative to the repo top; an ad-hoc run's nodeids are relative to its own rootdir, which the spool file names
(relative to the repo top), so the two runs of one test share one id and one row of the history grid.
"""

from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

from ..core import config as cfg
from .config import SpecConfig, SpecError, read_spec
from .files import write_atomic
from .paths import portable

SPOOL_SCHEMA = "vt-pytest-spool/1"
UNMATCHED = "unmatched"
KEEP_S = 7 * 24 * 3600
STAMP = re.compile(r"^(\d{8}T\d{6})\d*Z-")


def spool_dir() -> Path:
    """``$VT_HOME/spool/pytest`` (default ``~/.vibetracks/spool/pytest``): where the plugin writes."""

    return cfg.local_dir() / "spool" / "pytest"


def unmatched_files() -> list[Path]:
    """The spool files no track took, kept 7 days (``vt check`` counts them)."""

    try:
        return sorted(p for p in (spool_dir() / UNMATCHED).iterdir() if p.is_file() and p.suffix == ".json"
                      and not p.name.startswith("."))
    except OSError:
        return []


def _written_at(path: Path) -> float:
    """When a spool file was written: the UTC stamp in its name, else its modification time."""

    match = STAMP.match(path.name)
    if match:
        try:
            return datetime.strptime(match.group(1), "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc).timestamp()
        except ValueError:
            pass
    try:
        return path.stat().st_mtime
    except OSError:
        return time.time()


def spec_tracks(config: cfg.Config) -> list[SpecConfig]:
    """Every track note in this host's spaces (writer copies, home first) whose ``vibe-spec`` names a repo that
    ``[repos]`` maps here."""

    from ..core import space as spaces_mod  # noqa: PLC0415

    host = cfg.this_host_or_none()
    found: list[SpecConfig] = []
    for space in spaces_mod.spaces(config):
        try:
            notes = sorted((space.writer_root(host) / "tracks").glob("*.md"))
        except OSError:
            continue
        for note in notes:
            try:
                if "vibe-spec" not in note.read_text(encoding="utf-8", errors="replace"):
                    continue
                spec = read_spec(note)
            except (SpecError, OSError, ValueError):
                continue                       # a bad or unmapped note never stops the drain
            if spec is not None and spec.repo:
                found.append(spec)
    return found


def _tested_paths(doc: Mapping[str, Any]) -> list[str]:
    """The repo-relative files the session ran: its checks' files, else its holders', else its invocation's paths."""

    checks = [c for c in doc.get("checks") or [] if isinstance(c, dict)]
    for rows in ([c for c in checks if not c.get("holder")], checks):
        files = [c["file"] for c in rows if isinstance(c.get("file"), str) and c["file"]]
        if files:
            return files
    return [str(a).split("::", 1)[0] for a in doc.get("invocation") or []
            if isinstance(a, str) and a and not a.startswith("-") and "(outside the repo)" not in a]


def _covers(start: str, path: str) -> bool:
    start = start.rstrip("/")
    return start in ("", ".") or path == start or path.startswith(start + "/")


def match(doc: Mapping[str, Any], tracks: Iterable[SpecConfig]) -> tuple[SpecConfig, Any] | None:
    """``(track, suite)`` for a spool file: the repo's tracks' pytest suites whose start covers every file it ran."""

    top = doc.get("repo_top")
    if not isinstance(top, str) or not top or not Path(top).is_dir():
        return None
    identity = cfg.repo_identity(top)
    paths = _tested_paths(doc)
    if identity is None or not paths:
        return None
    best: tuple[int, SpecConfig, Any] | None = None
    for spec in tracks:
        if spec.repo != identity[0]:
            continue
        for suite in spec.suites.values():
            if suite.runner != "pytest" or not suite.start:
                continue
            if all(_covers(suite.start, path) for path in paths):
                if best is None or len(suite.start) > best[0]:
                    best = (len(suite.start), spec, suite)
    return (best[1], best[2]) if best else None


def _epoch(text: Any) -> float | None:
    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def file_run(path: Path, doc: Mapping[str, Any], spec: SpecConfig, suite: Any) -> dict[str, Any]:
    """Append one vt-run/1 row and its items for ``doc`` to ``spec``'s results, under its busy lock; the row.

    Raises run.Busy when a spec run holds the lock (the file stays for the next pass)."""

    from . import run as run_mod  # noqa: PLC0415 - run imports this package's heavier parts

    top = Path(str(doc["repo_top"]))
    sha = doc.get("sha") if isinstance(doc.get("sha"), str) else None
    # WHY unknown dirt is dirt: a stamp that could not be read must never make a run count
    dirty = doc.get("dirty") if isinstance(doc.get("dirty"), bool) else True
    head = {"sha": sha, "dirty": dirty, "branch": doc.get("branch")}
    channel, _why = run_mod.channel_of(head, spec.branch, top)
    head["channel"] = channel
    commit_t = run_mod.historical_t(top, head, spec.branch)
    t_start = doc.get("t_start") if isinstance(doc.get("t_start"), str) else run_mod.now_iso()
    prefix = str(doc.get("rootdir") or ".").strip("/")
    items = []
    for check in doc.get("checks") or []:
        if not isinstance(check, dict) or not isinstance(check.get("id"), str):
            continue
        native = check["id"] if prefix in ("", ".") else f"{prefix}/{check['id']}"
        items.append(portable(run_mod._item(
            suite, native, check.get("title") or check["id"], check.get("file"), check.get("line"),
            check.get("features") or [], check.get("status") or "error", check.get("duration_s"), check.get("message"),
            holder=bool(check.get("holder")), retry=check), top))
    run_id = f"pytest-{path.stem}-{suite.id}"
    started, ended = _epoch(doc.get("t_start")), _epoch(doc.get("t_end"))
    metrics = {"run": sum(1 for i in items if i["ran"]), "passed": sum(1 for i in items if i["status"] == "pass"),
               "failed": sum(1 for i in items if i["failed"]), "skipped": sum(1 for i in items if i["skipped"]),
               "checks": len(items), "linked": sum(1 for i in items if i["linked"]),
               "with_purpose": sum(1 for i in items if i["with_purpose"]),
               "duration_s": round(ended - started, 2) if started is not None and ended is not None else None}
    invocation = " ".join(str(a) for a in doc.get("invocation") or [])
    row = {"schema": "vt-run/1", "run_id": run_id, "t": commit_t or t_start,
           "facets": {"suite": suite.id, "channel": channel, "target": "headless", "sha": (sha or "")[:12] or None,
                      "dirty": dirty, "branch": doc.get("branch"), "lane": suite.id, "mode": "headless",
                      "origin": "pytest-spool", "host": doc.get("host"), **({"run_t": t_start} if commit_t else {})},
           "metrics": metrics,
           "items": {"path": f"items/{run_id}.jsonl", "schema": run_mod.ITEM_SCHEMA, "n": len(items)},
           "head": sha, "head_line": run_mod.head_line(sha, dirty), "log": None, "exit_code": None,
           "reported": (doc.get("summary") or {}).get("tests_run") if isinstance(doc.get("summary"), dict) else None,
           "problem": run_mod.import_problem(items), "url": None,
           "invocation": portable(f"pytest {invocation}".strip(), top), "mode": "headless", "artifacts": None}
    out = spec.out
    with run_mod.held(out, f"pytest spool {path.name}"):
        (out / "items").mkdir(parents=True, exist_ok=True)
        ordered = sorted(items, key=lambda i: 0 if i["failed"] else 1)
        write_atomic(out / "items" / f"{run_id}.jsonl",
                     "".join(json.dumps(i, ensure_ascii=False, separators=(",", ":")) + "\n" for i in ordered))
        run_mod._append(out / "runs_table.jsonl", [row])
        try:
            run_mod.write_history(spec)
        except Exception:  # noqa: BLE001 - the run is filed; the grid catches up on the next spec run
            pass
    return row


def drain(config: cfg.Config | None = None, now: datetime | None = None) -> list[str]:
    """File every pytest spool file (see the module docstring); the notes for ``vt ingest``'s pass. Never raises."""

    try:
        return _drain(config, now)
    except Exception as error:  # noqa: BLE001 - the spool is best-effort; ingest's own work goes on
        return [f"pytest spool: {type(error).__name__}: {error}"]


def _drain(config: cfg.Config | None, now: datetime | None) -> list[str]:
    from .run import Busy  # noqa: PLC0415

    folder = spool_dir()
    stamp = (now or datetime.now(timezone.utc)).timestamp()
    notes: list[str] = []
    for old in unmatched_files():
        if stamp - _written_at(old) > KEEP_S:
            try:
                old.unlink()
            except OSError:
                pass
    try:
        waiting = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix == ".json" and not p.name.startswith("."))
    except OSError:
        return notes
    if not waiting:
        return notes
    tracks = spec_tracks(config or cfg.read_config())
    filed: dict[str, int] = {}
    unmatched = busy = 0
    for path in waiting:
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            doc = None
        found = match(doc, tracks) if isinstance(doc, dict) and doc.get("schema") == SPOOL_SCHEMA else None
        if found is None:
            target = folder / UNMATCHED / path.name
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(path, target)
            unmatched += 1
            continue
        spec, suite = found
        try:
            file_run(path, doc, spec, suite)
        except Busy:
            busy += 1
            continue
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        key = f"{spec.track}/{suite.id}"
        filed[key] = filed.get(key, 0) + 1
    parts = [f"{n} → {key}" for key, n in sorted(filed.items())]
    if unmatched:
        parts.append(f"{unmatched} matched no track (kept 7 days in {folder / UNMATCHED})")
    if busy:
        parts.append(f"{busy} wait for a spec run to finish")
    if parts:
        notes.append("pytest spool: " + "; ".join(parts))
    return notes


__all__ = ["KEEP_S", "SPOOL_SCHEMA", "drain", "file_run", "match", "spec_tracks", "spool_dir", "unmatched_files"]
