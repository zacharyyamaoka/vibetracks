"""``vt tick`` and ``vt service run``: the passes that keep a machine's spaces and bundle current (PEP 0011 §7, §8).

    vt tick [--json]                       one pass: ingest (flushed), apply, state, export
    vt service run [--interval S] [--passes N]
    vt service install [--dry-run] [--no-start]   (vibetracks/install/service.py: systemd user, launchd, Task Scheduler)

``vt service run`` is the long-lived process the installed service starts. Every 10 s it runs an ingest pass; it
applies the writer's note edits and recomputes state (in that order) when that pass changed anything, and at least
once a minute, so a producer's new points are picked up; on a writer host it exports at most once a minute. It takes
the ingest lock per pass, never for its life, so a ``vt ingest --once`` or ``vt tick`` from a terminal still runs
between passes. SIGTERM or SIGINT ends it after the pass in flight. The passes themselves are :func:`loop`, which
``vt serve`` also runs, in a thread, for the owner bundle it shows.

**The steps other lanes own** are called through one seam: a module ``vibetracks.core.<step>`` with a function
``tick(*, config, now) -> dict | None``. ``apply`` is core lane F, ``state`` lane A, ``export`` lane G. A step whose
module isn't there yet is reported as "not built yet", never as a failure, so this command works today and picks
each step up the day its lane lands.
"""

from __future__ import annotations

import argparse
import importlib
import json
import signal
import sys
import threading
import time
from datetime import datetime, timezone
from typing import Any

from . import config as cfg
from . import ingest

#: (step, module, the core lane that builds it)
STEPS = (("apply", "vibetracks.core.apply", "F"), ("state", "vibetracks.core.state", "A"),
         ("export", "vibetracks.core.export", "G"))
INTERVAL_S = ingest.POLL_S
STATE_EVERY_S = 60
EXPORT_EVERY_S = 60


def _now() -> datetime:
    return datetime.now(timezone.utc)


def run_step(step: str, module: str, lane: str, config: cfg.Config, now: datetime) -> dict[str, Any]:
    """One step through the ``tick(*, config, now)`` seam: ``{step, status: done|not built|failed, ...}``."""

    try:
        loaded = importlib.import_module(module)
    except ModuleNotFoundError as exc:
        if exc.name == module:
            return {"step": step, "status": "not built", "text": f"not built yet (core lane {lane})"}
        return {"step": step, "status": "failed", "text": f"{type(exc).__name__}: {exc}"}
    hook = getattr(loaded, "tick", None)
    if not callable(hook):
        return {"step": step, "status": "not built", "text": f"{module} has no tick(*, config, now) yet (core lane {lane})"}
    try:
        detail = hook(config=config, now=now)
    except Exception as exc:  # noqa: BLE001 - one failing step never stops the others
        return {"step": step, "status": "failed", "text": f"{type(exc).__name__}: {exc}"}
    return {"step": step, "status": "done", "detail": detail}


def _ingest_step(config: cfg.Config, now: datetime, flush: bool) -> tuple[dict[str, Any], bool]:
    try:
        result = ingest.run_once(config=config, now=now, flush=flush)
    except ingest.Busy as exc:
        return {"step": "ingest", "status": "skipped", "text": str(exc)}, False
    except (cfg.ConfigError, OSError) as exc:
        return {"step": "ingest", "status": "failed", "text": str(exc)}, False
    status = "failed" if result.failures else "done"
    return {"step": "ingest", "status": status, "detail": result.as_dict()}, result.changed


def tick(config: cfg.Config | None = None, now: datetime | None = None) -> list[dict[str, Any]]:
    """One pass of ingest (flushed, so the synced log is complete), apply, state and export."""

    config = config or cfg.read_config()
    now = now or _now()
    rows = [_ingest_step(config, now, flush=True)[0]]
    rows += [run_step(step, module, lane, config, now) for step, module, lane in STEPS]
    return rows


def _say(rows: list[dict[str, Any]]) -> str:
    parts = []
    for row in rows:
        if row["status"] == "done" and row["step"] == "ingest":
            detail = row["detail"]
            parts.append(f"ingest +{detail['pending_added']} pending, {detail['flushed']} flushed, "
                         f"{detail['records_written']} record(s)")
        elif row["status"] == "done":
            parts.append(f"{row['step']} done")
        else:
            parts.append(f"{row['step']} {row['status']}" + (f" ({row['text']})" if row.get("text") else ""))
    return " · ".join(parts)


def tick_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vt tick", description="One pass: ingest, apply, state, export.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        rows = tick()
    except cfg.ConfigError as exc:
        print(f"vt tick: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(rows, indent=1, default=str) if args.json else f"vt tick: {_say(rows)}")
    return 1 if any(row["status"] == "failed" for row in rows) else 0


def run_service(interval: float = INTERVAL_S, passes: int | None = None, say=print) -> int:
    """The long-lived process: :func:`loop` with SIGTERM and SIGINT ending it after the pass in flight. ``passes``
    stops it after that many passes (tests)."""

    stop = threading.Event()

    def _stop(_signum: int, _frame: Any) -> None:
        stop.set()

    previous = {sig: signal.signal(sig, _stop) for sig in (signal.SIGTERM, signal.SIGINT)}
    try:
        return loop(stop, interval=interval, say=say, passes=passes)
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)


#: Each step's module, from STEPS (a test may patch STEPS; the loop reads it per pass).
def _module(step: str) -> tuple[str, str] | None:
    return next(((module, lane) for name, module, lane in STEPS if name == step), None)


def loop(stop: threading.Event, *, interval: float = float(INTERVAL_S), say=print,
         steps: tuple[str, ...] = ("ingest", "apply", "state", "export"), passes: int | None = None) -> int:
    """Passes until ``stop`` is set (PEP 0011 contract A). Public, installs no signal handler and is safe in a
    non-main thread, so ``vt serve`` runs it as a daemon thread with ``steps=("ingest", "apply", "state")``.

    Each pass ingests (unflushed: ingest flushes the synced log at most once a minute on its own). When that changed
    anything, or 60 s have passed since the last state, it runs apply, then state. WHY apply first: an owner's edit
    applied in this pass reaches this pass's bundle, not the next one (fix round C-01). Export runs on a writer host
    at most once a minute, and only when ``"export"`` is in ``steps``. A pass that finds the ingest lock held says
    ``skipped`` and writes nothing: whoever holds it (``vt ingest``, another service) is mid-pass. Returns 0 after the
    pass in flight once ``stop`` is set, 1 when config.toml can't be read. ``passes`` stops it early (tests)."""

    last_state: float | None = None
    last_export: float | None = None
    done = 0
    while not stop.is_set():
        started = time.monotonic()
        now = _now()
        try:
            config = cfg.read_config()
        except cfg.ConfigError as exc:
            say(f"vt service: {exc}")
            return 1
        rows: list[dict[str, Any]] = []
        changed = False
        if "ingest" in steps:
            row, changed = _ingest_step(config, now, flush=False)
            rows.append(row)
        if not (rows and rows[0]["status"] == "skipped"):
            if changed or last_state is None or started - last_state >= STATE_EVERY_S:
                for step in ("apply", "state"):                 # apply BEFORE state
                    found = _module(step)
                    if step in steps and found:
                        rows.append(run_step(step, found[0], found[1], config, now))
                last_state = started
            found = _module("export")
            if "export" in steps and found and (last_export is None or started - last_export >= EXPORT_EVERY_S):
                me = cfg.this_host_or_none()
                if any(space.writer == me for space in config.spaces.values()):
                    rows.append(run_step("export", found[0], found[1], config, now))
                    last_export = started
        say(f"{now.strftime('%H:%M:%S')} {_say(rows)}")
        done += 1
        if passes is not None and done >= passes:
            break
        stop.wait(max(0.0, interval - (time.monotonic() - started)))
    return 0


def service_main(argv: list[str] | None = None) -> int:
    if list(argv or [])[:1] == ["install"]:
        from ..install.service import install_main  # noqa: PLC0415 - core lane H: the logon service, per OS

        return install_main(list(argv or [])[1:])
    parser = argparse.ArgumentParser(prog="vt service", description="The long-lived Vibe Tracks process.")
    verbs = parser.add_subparsers(dest="verb", required=True)
    run = verbs.add_parser("run", help="ingest every 10 s, state on change, export once a minute on a writer host")
    run.add_argument("--interval", type=float, default=INTERVAL_S, help=argparse.SUPPRESS)
    run.add_argument("--passes", type=int, default=None, help=argparse.SUPPRESS)
    verbs.add_parser("install", help="run `vt service run` at every login (systemd user unit, launchd agent, Task "
                                     "Scheduler task); `vt service install --help` for its options")
    args = parser.parse_args(argv)
    return run_service(args.interval, args.passes, say=lambda text: print(text, flush=True))


__all__ = ["STEPS", "loop", "run_service", "run_step", "service_main", "tick", "tick_main"]
