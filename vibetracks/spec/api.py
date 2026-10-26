"""The feature tree's routes (docs/peps/0007) and its one write. vt serve answers ``/spec/log``, ``/spec/results``
and ``/spec/artifact`` from them (vibetracks/views/serve.py); ``handle``'s own ``/spec`` mount went with the plugin
backend.

    GET /spec/tracks                 -> {tracks: [id, ...]}: the tracks whose note declares vibe-spec (the Spec tab)
    GET /spec/doc?track=<id>         -> vt-spec-tree/1 (vibetracks/spec/tree.py) plus ``run``, the re-run's status
    GET /spec/run?track=<id>         -> the re-run's status alone: {busy, current, last}
    GET /spec/log?track=<id>&run=<run_id> -> one suite run's log (text/plain), only a run the track's table lists
    GET /spec/log?track=<id>&process=<id> -> a re-run's combined log (every suite's output as it is written), from the
                                        process registry (vibetracks/spec/registry.py). Either form takes
                                        ``&offset=<bytes>`` and then answers only what the file gained after that
                                        offset. Every answer says where its bytes start and how big the file is now
                                        (``X-Log-Start``, ``X-Log-Size``), so a page follows a live log by asking
                                        again from ``start + len(body)``; at most ``LOG_MAX`` bytes per answer, the
                                        newest (an ``X-Log-Start`` past the offset says some were skipped).
    GET /spec/results?track=<id>&process=<id> -> one re-run's results so far: its record, each finished suite's row and
                                        tests (failing first), and the suite running now (the bottom panel's Test
                                        results; docs/peps/0007, "Processes")
    GET /spec/artifact?track=<id>&path=<run_id>/<test folder>/<file>
                                     -> a file a test left behind (vibetracks/spec/artifacts.py), with Range (206) so
                                        a video seeks; images, video and text inline, anything else (a Playwright
                                        trace) as a download. ``path`` is relative to ``<results>/artifacts``.

The page fetches them relative to itself (``../spec/doc?...``), like ``../kpi/...``. 404 for an unknown track or one
that declares no ``vibe-spec``; 422 for a ``vibe-spec`` that cannot be used (the reason is in ``error``).

The write is not here: vt serve's ``POST /act/rerun`` (vibetracks/views/act.py) calls ``start_run`` below, which
starts ``python3 -m vibetracks spec run`` in the track's checkout and returns at once, ``--mode headless`` or
``--mode debug`` (the page's "Re-run with debug": screenshots, video and traces as well). One run at a time per server
and per results directory (the runner's own lock also stops a run started from a terminal); the page polls
``/spec/doc`` while ``run.busy``. ``POST /act/stop`` calls ``cancel_run``: SIGTERM to the runner's process group,
which stops its suite's whole process tree and only then says ``cancelled`` (run.py ``end_tree``).

Each re-run is a process in the registry (docs/peps/0007, "Processes"): ``start_run`` writes its record before the
runner starts (so the page sees it at once), the runner keeps it up to date, and ``_wait`` closes it when the runner
exits without having done so.
"""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any, Iterable, Mapping

from ..notes import parse_frontmatter
from . import registry
from .artifacts import MODES, type_of
from .config import KEY, SpecConfig, SpecError, read_spec
from .run import STOP_GRACE_S, end_tree, is_busy, python_path
from .tree import build_tree, read_jsonl, run_items
from ..core.config import legacy_workspace

LOG_MAX = 512 * 1024
PROCESS_ENV = registry.ENV
#: A test's failure message in /spec/results is cut to its tail (the peek has the whole of it).
MESSAGE_TAIL = 600

Response = tuple[int, dict[str, str], Iterable[bytes]]


def workspace() -> Path:
    return legacy_workspace()   # $VIBETRACKS_WORKSPACE, else workspace/ (vibetracks/core/config.py)


def _json(status: int, payload: Any) -> Response:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return status, {"Content-Type": "application/json; charset=utf-8", "Content-Length": str(len(body)),
                    "Cache-Control": "no-store"}, [body]


def _one(query: Mapping[str, list[str]], name: str) -> str:
    return ((query.get(name) or [""])[0] or "").strip()


# ------------------------------------------------------------------------------------------------ track -> spec

def spec_notes(space: Path | None = None) -> dict[str, str]:
    """``{track id: note path}`` for every note under the workspace's track folder that declares ``vibe-spec``."""

    from ..dashboard.registry import find_registry  # noqa: PLC0415 - yaml only when a route runs
    from ..descriptor import load_descriptor  # noqa: PLC0415

    space = space or workspace()
    descriptor = find_registry(space)
    if descriptor is None:
        return {}
    out: dict[str, str] = {}
    for path in sorted(load_descriptor(descriptor).source.rglob("*.md")):
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if KEY not in text:
            continue
        try:
            frontmatter, _ = parse_frontmatter(text)
        except Exception:  # noqa: BLE001 - one unreadable note never takes the route down
            continue
        track_id = frontmatter.get("vibe-id")
        if KEY in frontmatter and isinstance(track_id, str) and track_id not in out:
            out[track_id] = str(path.resolve())
    return out


def config_of(track: str, space: Path | None = None) -> SpecConfig:
    """The track's ``vibe-spec``. LookupError when the track has none; SpecError when it is unusable."""

    note = spec_notes(space).get(track)
    if note is None:
        raise LookupError(f"track {track!r} declares no vibe-spec")
    config = read_spec(note, track)
    if config is None:  # the key went away between the scan and the read
        raise LookupError(f"track {track!r} declares no vibe-spec")
    return config


# ------------------------------------------------------------------------------------------------ the re-run

_RUN_LOCK = threading.Lock()
_CURRENT: dict[str, Any] | None = None
_LAST: dict[str, dict[str, Any]] = {}


class Busy(RuntimeError):
    def __init__(self, message: str, status: Mapping[str, Any]):
        super().__init__(message)
        self.status = dict(status)


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def run_status(track: str | None = None, config: SpecConfig | None = None) -> dict[str, Any]:
    with _RUN_LOCK:
        current = dict(_CURRENT) if _CURRENT else None
        last = dict(_LAST.get(track or "", {})) or None
    if current is not None:
        current["elapsed_s"] = round(time.time() - current.pop("_started"), 1)
        current["cancelling"] = current.pop("_cancel", None) is not None
        current.pop("_process", None)
    holder = is_busy(config.out) if config is not None and current is None else None
    return {"busy": current is not None or holder is not None, "current": current, "elsewhere": holder, "last": last}


def label(config: SpecConfig, suites: list[str], mode: str) -> str:
    """A process's name in the panel: track · suites · mode."""

    every = list(suites) == list(config.suites)
    return f"{config.title or config.track} · {'every suite' if every else ', '.join(suites)} · {mode}"


def log_url(track: str, process_id: str) -> str:
    return f"spec/log?track={track}&process={process_id}"


def results_url(track: str, process_id: str) -> str:
    return f"spec/results?track={track}&process={process_id}"


def start_run(config: SpecConfig, suites: list[str], target: str, mode: str = "headless") -> dict[str, Any]:
    """Start ``spec run`` for ``suites`` in the background; Busy when a run is going (here or from a terminal)."""

    global _CURRENT
    if target not in ("lane", "preview"):
        raise SpecError("target must be lane or preview")
    if mode not in MODES:
        raise SpecError(f"mode must be one of {', '.join(MODES)}")
    with _RUN_LOCK:
        if _CURRENT is not None:
            raise Busy(f"a spec run is already going: {', '.join(_CURRENT['suites'])} on {_CURRENT['track']}",
                       {k: v for k, v in _CURRENT.items() if not k.startswith("_")})
        holder = is_busy(config.out)
        if holder is not None:
            raise Busy(f"a spec run started elsewhere holds the results: {holder}", {"elsewhere": holder})
        logs = config.out / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%dT%H%M%S")
        log = logs / f"rerun-{stamp}.txt"
        command = [sys.executable, "-m", "vibetracks", "spec", "run", "--note", str(config.note), "--suite", *suites,
                   "--target", target, "--mode", mode]
        process_id = registry.new_id()
        env = dict(os.environ)
        env["PYTHONPATH"] = python_path(config.root)
        env.pop("VIBETRACKS_WORKSPACE", None)
        env[PROCESS_ENV] = process_id
        # WHY the record before the process: the page reads /processes as soon as the POST answers
        registry.create({
            "id": process_id, "kind": "spec-run", "label": label(config, suites, mode), "track": config.track,
            "state": "queued", "started_at": _now(), "ended_at": None, "pid": None, "origin": "page",
            "suites": list(suites), "target": target, "mode": mode,
            "log": str(log.relative_to(config.out.parent)), "log_url": log_url(config.track, process_id),
            "results_url": results_url(config.track, process_id),
            "cancel": {"route": "spec-run", "body": {"track": config.track, "action": "cancel", "process": process_id}}})
        with open(log, "w", encoding="utf-8") as sink:
            sink.write("$ " + " ".join(command) + f"\n  (in {config.root})\n")
            sink.flush()
            process = subprocess.Popen(command, cwd=str(config.root), env=env, stdout=sink, stderr=subprocess.STDOUT,
                                       stdin=subprocess.DEVNULL, start_new_session=True)
        registry.update(process_id, state="running", pid=process.pid)
        _CURRENT = {"track": config.track, "suites": list(suites), "target": target, "mode": mode, "started_at": _now(),
                    "pid": process.pid, "log": str(log), "process": process_id, "_started": time.time(),
                    "_process": process, "_cancel": None}
        status = {k: v for k, v in _CURRENT.items() if not k.startswith("_")}
    threading.Thread(target=_wait, args=(config, process, log, process_id), daemon=True,
                     name=f"spec-run-{config.track}").start()
    return status


class Idle(RuntimeError):
    """Nothing to stop: no run of this track is going from this backend."""


def cancel_run(track: str, process_id: str | None = None) -> dict[str, Any]:
    """Stop the run this backend started for ``track``: SIGTERM to the runner's process group (it stops its suite, keeps
    the partial log and records ``cancelled``); SIGKILL to it and to its suite when it is still there
    ``STOP_GRACE_S`` + 7 s later. Idle when there is none (or ``process_id`` names another)."""

    with _RUN_LOCK:
        current = _CURRENT
        if current is None or current["track"] != track or (process_id and current.get("process") != process_id):
            raise Idle(f"no run of {track!r} is going from here" + (f" as {process_id}" if process_id else ""))
        process: subprocess.Popen = current["_process"]
        first = current["_cancel"] is None
        if first:
            current["_cancel"] = time.time()
        status = {k: v for k, v in current.items() if not k.startswith("_")}
    if first:
        _signal(process.pid, signal.SIGTERM)
        threading.Thread(target=_escalate, args=(process, status.get("process")), daemon=True,
                         name=f"spec-cancel-{track}").start()
    return {**status, "cancelling": True}


def _signal(pgid: int | None, sig: int) -> None:
    if not pgid:
        return
    try:
        os.killpg(pgid, sig)
    except (ProcessLookupError, PermissionError):
        pass


def _escalate(process: subprocess.Popen, process_id: str | None) -> None:
    """A runner that has not stopped is killed, and so is the suite it started: first the suite's whole tree (its
    processes carry the run's process id in ``run.TREE_ENV``, a step in a session of its own included), then the
    runner, so the record closes as cancelled only once nothing of the run is left (round 3, bernini3d)."""

    try:
        process.wait(timeout=STOP_GRACE_S + 7)
        return
    except subprocess.TimeoutExpired:
        pass
    record = registry.read(process_id) if process_id else None
    child = record.get("child_pid") if record and isinstance(record.get("child_pid"), int) else None
    if process_id:
        end_tree(child, process_id)
    _signal(process.pid, signal.SIGKILL)
    if record and isinstance(record.get("child_pid"), int):
        _signal(record["child_pid"], signal.SIGKILL)


def _wait(config: SpecConfig, process: subprocess.Popen, log: Path, process_id: str) -> None:
    global _CURRENT
    track = config.track
    code = process.wait()
    try:
        tail = log.read_text(encoding="utf-8", errors="replace")[-4000:]
    except OSError:
        tail = ""
    with _RUN_LOCK:
        current = dict(_CURRENT or {})
    cancelled = current.get("_cancel") is not None
    record = registry.read(process_id) or {}
    if record.get("state") not in registry.FINAL:
        # the runner did not close its record (killed, or it failed before it could): closed here
        record = registry.update(process_id, state="cancelled" if cancelled else "failed", ended_at=_now(),
                                 exit_code=code, cancel=None, child_pid=None,
                                 note=record.get("note") or f"the runner exited {code} without a result") or record
    elif record.get("exit_code") != code:
        record = registry.update(process_id, exit_code=code) or record
    run_ids = list(record.get("run_ids") or [])
    rows = [r for r in read_jsonl(config.out / "runs_table.jsonl") if r.get("run_id") in run_ids]
    counts = {key: sum(int((r.get("metrics") or {}).get(key) or 0) for r in rows)
              for key in ("run", "passed", "failed", "skipped", "checks")}
    with _RUN_LOCK:
        _LAST[track] = {"suites": current.get("suites"), "target": current.get("target"), "mode": current.get("mode"),
                        "started_at": current.get("started_at"), "finished_at": _now(), "exit_code": code,
                        "duration_s": round(time.time() - current.get("_started", time.time()), 1),
                        "log": str(log), "tail": tail, "process": process_id, "state": record.get("state"),
                        "run_ids": run_ids, "counts": counts}
        _CURRENT = None


# ------------------------------------------------------------------------------------------------ a live log, results

def _log_answer(path: Path, offset: str) -> Response:
    """``path``'s bytes from ``offset`` (the newest ``LOG_MAX`` when there are more), or its tail without one."""

    size = path.stat().st_size
    if offset:
        try:
            start = int(offset)
        except ValueError:
            return _json(400, {"error": "offset must be a whole number of bytes"})
        if start < 0:
            return _json(400, {"error": "offset must be a whole number of bytes"})
        # a file shorter than the offset was replaced: start again from its beginning
        start = 0 if start > size else max(start, size - LOG_MAX)
    else:
        start = max(0, size - LOG_MAX)
    with open(path, "rb") as handle_:
        handle_.seek(start)
        body = handle_.read(min(LOG_MAX, size - start))
    return 200, {"Content-Type": "text/plain; charset=utf-8", "Content-Length": str(len(body)),
                 "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "X-Log-Start": str(start),
                 "X-Log-Size": str(start + len(body))}, [body]


def _process_of(config: SpecConfig, process_id: str) -> dict[str, Any] | None:
    """The registry record ``process_id``, only when it is this track's."""

    try:
        record = registry.read(process_id)
    except ValueError:
        return None
    return registry.seen(record) if record and record.get("track") == config.track else None


def results(config: SpecConfig, record: Mapping[str, Any]) -> dict[str, Any]:
    """One re-run's results so far: each finished suite (its row's numbers and its tests, failing first) and the suite
    running now. A test is ``{id, title, status, duration_s, file, line, message}``; ``id`` is the tree's check id."""

    titles = {sid: s.title for sid, s in config.suites.items()}
    wanted = list(record.get("run_ids") or [])
    rows = {r.get("run_id"): r for r in read_jsonl(config.out / "runs_table.jsonl") if r.get("run_id") in wanted}
    suites = []
    for run_id in wanted:
        row = rows.get(run_id)
        if row is None:
            continue
        facets = row.get("facets") or {}
        tests = [{"id": item.get("item_id"), "title": item.get("title") or item.get("item_id"),
                  "status": item.get("status"), "duration_s": item.get("duration_s"), "file": item.get("file"),
                  "line": item.get("line"),
                  "message": (item.get("message") or "")[-MESSAGE_TAIL:] or None}
                 for item in run_items(config.out, row)]
        rank = {"fail": 0, "error": 0, "skip": 1, "pass": 2}
        tests.sort(key=lambda t: rank.get(t["status"], 1))
        suites.append({"suite": facets.get("suite"), "title": titles.get(facets.get("suite"), facets.get("suite")),
                       "run_id": run_id, "t": row.get("t"), "head_line": row.get("head_line"), "sha": facets.get("sha"),
                       "dirty": facets.get("dirty"), "metrics": row.get("metrics") or {}, "problem": row.get("problem"),
                       "exit_code": row.get("exit_code"), "tests": tests})
    progress = dict(record.get("progress") or {})
    running = progress.get("suite")
    totals = {key: sum(int((s["metrics"] or {}).get(key) or 0) for s in suites)
              for key in ("run", "passed", "failed", "skipped", "checks")}
    return {"schema": "vt-process-results/1", "process": dict(record), "head_line": record.get("head_line"),
            "suites": suites, "totals": totals,
            "running": {"suite": running, "title": titles.get(running, running),
                        "started_at": progress.get("suite_started_at")} if running else None,
            "pending": [s for s in (record.get("suites") or []) if s not in {x["suite"] for x in suites} and s != running]}


# ------------------------------------------------------------------------------------------------ an artifact

#: Shown in the page (an <img>, a <video>, a log in a <pre>); anything else is a download.
INLINE = ("image/", "video/", "text/")


def artifact(config: SpecConfig, raw: str, headers: Mapping[str, str]) -> Response:
    """One file under ``<results>/artifacts``: refused when the path is absolute, has a ``..`` part, or resolves (a
    symlink) outside that folder."""

    from ..kpi.api import _stream, parse_range  # noqa: PLC0415 - the same Range reading as /media

    pure = PurePosixPath(raw)
    if not raw or pure.is_absolute() or ".." in pure.parts or "\\" in raw:
        return _json(403, {"error": "path must be relative to the run's artifacts, without '..'"})
    base = os.path.realpath(config.out / "artifacts")
    real = os.path.realpath(os.path.join(base, *pure.parts))
    if not real.startswith(base.rstrip(os.sep) + os.sep):
        return _json(403, {"error": "path leaves the run's artifacts"})
    if not os.path.isfile(real):
        return _json(404, {"error": f"no artifact {raw!r}"})
    kind = type_of(real)
    inline = kind.startswith(INLINE)
    out_headers = {"Accept-Ranges": "bytes", "Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"}
    if kind.startswith("text/"):
        kind = "text/plain; charset=utf-8"           # a log is read, never rendered (no html from a test's folder)
    if not inline:
        name = re.sub(r'[^A-Za-z0-9._-]+', "-", os.path.basename(real))
        out_headers["Content-Disposition"] = f'attachment; filename="{name}"'
    out_headers["Content-Type"] = kind
    size = os.path.getsize(real)
    wanted = parse_range(next((v for k, v in (headers or {}).items() if k.lower() == "range"), None), size)
    if wanted == "unsatisfiable":
        return 416, {**out_headers, "Content-Range": f"bytes */{size}", "Content-Length": "0"}, [b""]
    if wanted is None or size == 0:
        return 200, {**out_headers, "Content-Length": str(size)}, _stream(real, 0, size - 1) if size else [b""]
    start, end = wanted
    return 206, {**out_headers, "Content-Range": f"bytes {start}-{end}/{size}", "Content-Length": str(end - start + 1)}, \
        _stream(real, start, end)


# ------------------------------------------------------------------------------------------------ the routes

def handle(method: str, subpath: str, query: Mapping[str, list[str]], headers: Mapping[str, str],
           space: Path | None = None) -> Response:
    if method != "GET":
        return _json(501, {"error": "the /spec routes are read-only; a re-run is POST /spec-run"})
    if subpath in ("/tracks", "/tracks/"):
        return _json(200, {"tracks": sorted(spec_notes(space))})
    if subpath not in ("/doc", "/run", "/log", "/artifact", "/results"):
        return _json(404, {"error": f"no spec route {subpath!r}"})
    track = _one(query, "track")
    if not track:
        return _json(400, {"error": "track is required"})
    try:
        config = config_of(track, space)
    except LookupError as error:
        return _json(404, {"error": str(error)})
    except SpecError as error:
        return _json(422, {"error": str(error)})
    if subpath == "/run":
        return _json(200, run_status(track, config))
    if subpath == "/artifact":
        return artifact(config, _one(query, "path"), headers)
    if subpath == "/results":
        record = _process_of(config, _one(query, "process"))
        if record is None:
            return _json(404, {"error": f"no process {_one(query, 'process')!r} of track {track!r}"})
        return _json(200, results(config, record))
    if subpath == "/log":
        process_id = _one(query, "process")
        if process_id:
            record = _process_of(config, process_id)
            relative = record.get("log") if record else None
            if not isinstance(relative, str):
                return _json(404, {"error": f"no process {process_id!r} with a log in track {track!r}"})
            # WHY under the track's own results: a record names its log relative to the results home
            path = (config.out.parent / relative).resolve()
        else:
            run_id = _one(query, "run")
            row = next((r for r in read_jsonl(config.out / "runs_table.jsonl") if r.get("run_id") == run_id), None)
            if row is None or not isinstance(row.get("log"), str):
                return _json(404, {"error": f"no run {run_id!r} in track {track!r}"})
            path = (config.out / row["log"]).resolve()
        if not path.is_relative_to(config.out.resolve()) or not path.is_file():
            return _json(404, {"error": f"the log of {process_id or _one(query, 'run')} is missing"})
        return _log_answer(path, _one(query, "offset"))
    tree = build_tree(config)
    tree["run"] = run_status(track, config)
    return _json(200, tree)


__all__ = ["Busy", "Idle", "artifact", "cancel_run", "config_of", "handle", "label", "log_url", "results",
           "results_url", "run_status", "spec_notes", "start_run"]
