"""The feature tree's routes, mounted at ``/spec`` (clank/backend/mounts.py; docs/peps/0007), and its one write.

    GET /spec/tracks                 -> {tracks: [id, ...]}: the tracks whose note declares vibe-spec (the Spec tab)
    GET /spec/doc?track=<id>         -> vt-spec-tree/1 (vibetracks/spec/tree.py) plus ``run``, the re-run's status
    GET /spec/run?track=<id>         -> the re-run's status alone: {busy, current, last}
    GET /spec/log?track=<id>&run=<run_id> -> one suite run's log (text/plain), only a run the track's table lists

The page fetches them relative to itself (``../spec/doc?...``), like ``../kpi/...``. 404 for an unknown track or one
that declares no ``vibe-spec``; 422 for a ``vibe-spec`` that cannot be used (the reason is in ``error``).

The write is not here: ``POST /spec-run`` lives in clank/backend/server.py (mounts are GET only) and calls
``start_run`` below, which starts ``python3 -m vibetracks spec run`` in the track's checkout and returns at once.
One run at a time per server and per results directory (the runner's own lock also stops a run started from a
terminal); the page polls ``/spec/doc`` while ``run.busy``.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Mapping

from ..notes import parse_frontmatter
from .config import KEY, SpecConfig, SpecError, read_spec
from .run import is_busy, python_path
from .tree import build_tree, read_jsonl

DEFAULT_WORKSPACE = Path(__file__).resolve().parents[2] / "workspace"
LOG_MAX = 512 * 1024

Response = tuple[int, dict[str, str], Iterable[bytes]]


def workspace() -> Path:
    return Path(os.environ.get("VIBETRACKS_WORKSPACE") or DEFAULT_WORKSPACE)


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
        current.pop("_process", None)
    holder = is_busy(config.out) if config is not None and current is None else None
    return {"busy": current is not None or holder is not None, "current": current, "elsewhere": holder, "last": last}


def start_run(config: SpecConfig, suites: list[str], target: str) -> dict[str, Any]:
    """Start ``spec run`` for ``suites`` in the background; Busy when a run is going (here or from a terminal)."""

    global _CURRENT
    if target not in ("lane", "preview"):
        raise SpecError("target must be lane or preview")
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
                   "--target", target]
        env = dict(os.environ)
        env["PYTHONPATH"] = python_path(config.root)
        env.pop("VIBETRACKS_WORKSPACE", None)
        with open(log, "w", encoding="utf-8") as sink:
            sink.write("$ " + " ".join(command) + f"\n  (in {config.root})\n")
            sink.flush()
            process = subprocess.Popen(command, cwd=str(config.root), env=env, stdout=sink, stderr=subprocess.STDOUT,
                                       stdin=subprocess.DEVNULL, start_new_session=True)
        _CURRENT = {"track": config.track, "suites": list(suites), "target": target, "started_at": _now(),
                    "pid": process.pid, "log": str(log), "_started": time.time(), "_process": process}
        status = {k: v for k, v in _CURRENT.items() if not k.startswith("_")}
    threading.Thread(target=_wait, args=(config.track, process, log), daemon=True,
                     name=f"spec-run-{config.track}").start()
    return status


def _wait(track: str, process: subprocess.Popen, log: Path) -> None:
    global _CURRENT
    code = process.wait()
    try:
        tail = log.read_text(encoding="utf-8", errors="replace")[-4000:]
    except OSError:
        tail = ""
    with _RUN_LOCK:
        current = _CURRENT or {}
        _LAST[track] = {"suites": current.get("suites"), "target": current.get("target"),
                        "started_at": current.get("started_at"), "finished_at": _now(), "exit_code": code,
                        "duration_s": round(time.time() - current.get("_started", time.time()), 1),
                        "log": str(log), "tail": tail}
        _CURRENT = None


# ------------------------------------------------------------------------------------------------ the routes

def handle(method: str, subpath: str, query: Mapping[str, list[str]], headers: Mapping[str, str],
           space: Path | None = None) -> Response:
    if method != "GET":
        return _json(501, {"error": "the /spec routes are read-only; a re-run is POST /spec-run"})
    if subpath in ("/tracks", "/tracks/"):
        return _json(200, {"tracks": sorted(spec_notes(space))})
    if subpath not in ("/doc", "/run", "/log"):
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
    if subpath == "/log":
        run_id = _one(query, "run")
        row = next((r for r in read_jsonl(config.out / "runs_table.jsonl") if r.get("run_id") == run_id), None)
        if row is None or not isinstance(row.get("log"), str):
            return _json(404, {"error": f"no run {run_id!r} in track {track!r}"})
        path = (config.out / row["log"]).resolve()
        if not path.is_relative_to(config.out.resolve()) or not path.is_file():
            return _json(404, {"error": f"the log of {run_id} is missing"})
        with open(path, "rb") as handle_:
            handle_.seek(max(0, path.stat().st_size - LOG_MAX))
            body = handle_.read(LOG_MAX)
        return 200, {"Content-Type": "text/plain; charset=utf-8", "Content-Length": str(len(body)),
                     "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}, [body]
    tree = build_tree(config)
    tree["run"] = run_status(track, config)
    return _json(200, tree)


__all__ = ["Busy", "config_of", "handle", "run_status", "spec_notes", "start_run"]
