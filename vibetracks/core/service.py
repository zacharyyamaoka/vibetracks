"""``vt tick`` and ``vt service run``: the passes that keep a machine's spaces and bundle current (PEP 0011 §7, §8).

    vt tick [--json]                       one pass: ingest (flushed), apply, state, export, sync
    vt service run [--interval S] [--passes N]
    vt service install [--dry-run] [--no-start]   (vibetracks/install/service.py: systemd user, launchd, Task Scheduler)

``vt service run`` is the long-lived process the installed service starts. Every 10 s it runs an ingest pass; it
applies the writer's note edits and recomputes state (in that order) when that pass changed anything (when its only
news is agent events, at most every 30 s: :func:`_stream_only`), and at least once a minute, so a producer's new points
are picked up. ``vt serve`` runs the same passes and also knows whether anyone reads the bundle: with no page open it
computes only what a person made and the minute floor (:func:`loop`'s ``demand``, PEP 0017 §7). On a writer host it
exports at most once a minute, and on every
machine it syncs at most every 30 s (``core/sync.py``: sign-in, then folder-sync follows). It takes
the ingest lock per pass, never for its life, so a ``vt ingest --once`` or ``vt tick`` from a terminal still runs
between passes. SIGTERM or SIGINT ends it after the pass in flight. The passes themselves are :func:`loop`, which
``vt serve`` also runs, in a thread, for the owner bundle it shows.

**The raw files (PEP 0020)** go around that: a hand edit becomes records before ingest (``rawfile.absorb``), so this pass
drains and computes it, and each file is written from the new bundle after state (``rawfile.project``). They run wherever
vt keeps the bundle current; a lane's ``--no-tick`` never touches them.

**The steps other lanes own** are called through one seam: a module ``vibetracks.core.<step>`` with a function
``tick(*, config, now) -> dict | None``. ``apply`` is core lane F, ``state`` lane A, ``export`` lane G. A step whose
module isn't there yet is reported as "not built yet", never as a failure, so this command works today and picks
each step up the day its lane lands.

**Sync is built in, like Obsidian Sync**, so it runs wherever vt keeps the bundle current: after export, on every machine
(a machine that is not a space's writer still has to pull the writer's files), whether ``vt service run``, ``vt tick``
or ``vt serve``'s tick is what is running. A machine that is not signed in answers ``signed_out`` and does nothing.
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
from typing import Any, Callable

from . import config as cfg
from . import ingest

#: (step, module, the core lane that builds it)
STEPS = (("apply", "vibetracks.core.apply", "F"), ("state", "vibetracks.core.state", "A"),
         ("export", "vibetracks.core.export", "G"), ("sync", "vibetracks.core.sync", "S"))
INTERVAL_S = ingest.POLL_S
STATE_EVERY_S = 60
#: A pass whose only news is the agent-event stream recomputes at most this often (see :func:`_stream_only`).
INGEST_STATE_EVERY_S = 30.0
EXPORT_EVERY_S = 60
SYNC_EVERY_S = 30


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


def _stream_only(row: dict[str, Any]) -> bool:
    """Whether an ingest pass's news is only the agent-event stream: new events (and their flush or live copy), none of
    them urgent, and no record.

    WHY (2026-11-11): with an agent fleet writing events nonstop, every 10 s pass found a few new ones and ran the whole
    apply + state (~15 s on the real machine), so the Stable vt serve burned a core all day on a desktop that froze the
    same morning. Such a pass waits for :data:`INGEST_STATE_EVERY_S`; what a person makes still computes in the pass that
    finds it: a record (a CLI verb, a click on the page, a claim), an urgent event (an ask is a person waited on, a
    session's end), a hand edit (``absorb``) and anything the watcher wakes the tick for."""

    detail = row.get("detail") or {}
    return not detail.get("records_written") and not detail.get("urgent_added")


def _raw(work: str, config: cfg.Config, now: datetime) -> dict[str, Any] | None:
    """One raw-file step (PEP 0020), a row only when it did something or failed. WHY it never stops a pass: a person's
    file must not hold back everything else vt keeps current."""

    from . import feedback_notes, rawfile  # noqa: PLC0415

    try:
        detail = getattr(feedback_notes if work == "adopt" else rawfile, work)(config, now)
    except Exception as exc:  # noqa: BLE001 - the file stays as it is; the next pass looks again
        return {"step": work, "status": "failed", "text": f"{type(exc).__name__}: {exc}"}
    if detail.get("failed"):
        return {"step": work, "status": "failed", "text": "; ".join(detail["failed"])[:300]}
    return {"step": work, "status": "done", "detail": detail} if detail.get("said") or detail.get("written") else None


#: The notes that moved lately, path -> when: a pass read them before they moved, so what it wrote must not stand over them.
_moved_notes: dict[str, float] = {}
MOVED_KEEP_S = 180.0


def remember_notes(paths: list[str]) -> None:
    now = time.monotonic()
    for path in paths:
        _moved_notes[path] = now
    for path, at in list(_moved_notes.items()):
        if now - at > MOVED_KEEP_S:
            del _moved_notes[path]


def quick_notes(config: cfg.Config) -> bool:
    """After a pass: the feedback notes that moved lately, over what it read before they moved (``feedback_notes.patch_bundle``). Never stops a pass."""

    from . import feedback_notes as fn, state  # noqa: PLC0415

    remember_notes([])
    if not _moved_notes:
        return False
    try:
        ctx = state.context_of(config, _now())
        ref = fn.ref_maker({s.name: s.path for s in ctx.spaces}, state.local_key)
        return fn.patch_bundle(cfg.local_dir() / "bundle", list(_moved_notes), ctx.vault, state.zone(ctx.tz) or timezone.utc, ref)
    except Exception:  # noqa: BLE001 - the next full pass says what is wrong
        return False


def tick(config: cfg.Config | None = None, now: datetime | None = None) -> list[dict[str, Any]]:
    """One pass of ingest (flushed, so the synced log is complete), apply, state, export and sync, with the raw files
    around them (PEP 0020)."""

    config = config or cfg.read_config()
    now = now or _now()
    rows = [row for row in [_raw("adopt", config, now), _raw("absorb", config, now)] if row]
    rows.append(_ingest_step(config, now, flush=True)[0])
    for step, module, lane in STEPS:
        rows.append(run_step(step, module, lane, config, now))
        if step == "state":
            rows += [row for row in [_raw("project", config, now)] if row]
            # PEP 0023: a pass takes seconds; a note saved meanwhile must not read as undone
            quick_notes(config)
    return rows


def _say(rows: list[dict[str, Any]]) -> str:
    parts = []
    for row in rows:
        if row["status"] == "done" and row["step"] == "adopt":
            parts.append(f"feedback notes: {row['detail']['written']} given an id")
        elif row["status"] == "done" and row["step"] == "absorb":
            parts.append(f"raw files: {row['detail']['said']} record(s)")
        elif row["status"] == "done" and row["step"] == "project":
            parts.append(f"raw files: {row['detail']['written']} written")
        elif row["status"] == "done" and row["step"] == "ingest":
            detail = row["detail"]
            parts.append(f"ingest +{detail['pending_added']} pending, {detail['flushed']} flushed, "
                         f"{detail['records_written']} record(s)")
        elif row["status"] == "done":
            parts.append(f"{row['step']} done")
        else:
            parts.append(f"{row['step']} {row['status']}" + (f" ({row['text']})" if row.get("text") else ""))
    return " · ".join(parts)


def tick_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vt tick", description="One pass: ingest, apply, state, export, sync.")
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


class _Background:
    """One step running beside the loop (sync), its finished row handed to the next pass to report.

    WHY a thread: a first sync, or a slow uplink, can take minutes; run inline it would hold the 10 s ingest cadence
    back for as long, and a live file older than its ten-minute ttl reads every running session as unknown."""

    def __init__(self) -> None:
        self.thread: threading.Thread | None = None
        self.finished: dict[str, Any] | None = None
        self.lock = threading.Lock()

    def busy(self) -> bool:
        return self.thread is not None and self.thread.is_alive()

    def start(self, work: Any) -> None:
        def run() -> None:
            row = work()
            with self.lock:
                self.finished = row

        self.thread = threading.Thread(target=run, name="vt-sync", daemon=True)
        self.thread.start()

    def take(self) -> dict[str, Any] | None:
        with self.lock:
            row, self.finished = self.finished, None
        return row


#: How long the loop waits, when it ends, for a sync pass still running (then it says so and leaves it).
SYNC_JOIN_S = 15.0


def loop(stop: threading.Event, *, interval: float = float(INTERVAL_S), say=print,
         steps: tuple[str, ...] = ("files", "ingest", "apply", "state", "export", "sync"), passes: int | None = None,
         sync_inline: bool = False, wake: threading.Event | None = None, person: threading.Event | None = None,
         demand: Callable[[], bool] | None = None) -> int:
    """Passes until ``stop`` is set (PEP 0011 contract A). Public, installs no signal handler and is safe in a
    non-main thread, so ``vt serve`` runs it as a daemon thread with ``steps=("ingest", "apply", "state", "sync")``.

    Each pass ingests (unflushed: ingest flushes the synced log at most once a minute on its own). When that changed
    anything, or 60 s have passed since the last state, it runs apply, then state; a change that is only the agent-event
    stream waits until ``INGEST_STATE_EVERY_S`` have passed since the last state (:func:`_stream_only`). WHY apply first: an owner's edit
    applied in this pass reaches this pass's bundle, not the next one (fix round C-01). Export runs on a writer host
    at most once a minute, and only when ``"export"`` is in ``steps``. Sync runs on every machine at most every
    ``SYNC_EVERY_S`` seconds, only when ``"sync"`` is in ``steps``, in a thread of its own (``_Background``; one at a
    time; its row is reported by the pass after it ends), unless ``sync_inline`` (tests). A pass that finds the ingest
    lock held says ``skipped`` and writes nothing: whoever holds it (``vt ingest``, another service) is mid-pass.
    Returns 0 after the pass in flight once ``stop`` is set, 1 when config.toml can't be read. ``passes`` stops it early
    (tests).

    ``wake`` (vt serve's file watcher, PEP 0017): setting it ends the wait at once, and the pass it starts runs apply and
    state even when its ingest changed nothing, because what changed was a file vt state reads (a producer's point, a
    note, a peer's synced copy). It is the same pass under the same lock rules, only sooner; whoever stops the loop sets
    ``wake`` too, so the wait ends.

    ``demand`` (vt serve, PEP 0017 §7): asked at the start of each pass, true while someone reads the bundle (a page's
    open stream, or a bundle file read over HTTP lately). While it is false, state is computed only for what a person
    made (a record, an urgent event, a hand edit, a wake with ``person`` set: a note, a peer's records) and at the floor
    (``STATE_EVERY_S`` since the last state); the agent-event stream and a producer's files (a wake without ``person``)
    wait for the floor, and a floor pass starts sync too, so the online copy is built from its bundle. The pass after it
    turns true computes at once. ``None`` (vt service, vt tick): always read, today's cadence. ``person`` None: every
    wake is a person's."""

    background = _Background()
    try:
        return _passes(stop, interval, say, steps, passes, sync_inline, background, wake, person, demand)
    finally:
        if background.busy():
            background.thread.join(SYNC_JOIN_S)  # type: ignore[union-attr]
        finished = background.take()
        if finished is not None:
            say(f"{_now().strftime('%H:%M:%S')} {_say([finished])}")
        elif background.busy():
            say(f"{_now().strftime('%H:%M:%S')} sync still running; it ends with this process")


def _passes(stop: threading.Event, interval: float, say: Any, steps: tuple[str, ...], passes: int | None,
            sync_inline: bool, background: _Background, wake: threading.Event | None = None,
            person: threading.Event | None = None, demand: Callable[[], bool] | None = None) -> int:
    last_state: float | None = None
    last_export: float | None = None
    last_sync: float | None = None
    woken = False
    woken_by_person = False   # the wake was a person's file (a note, a peer's records), not a producer's (``person``)
    owed = False          # the stream brought news that no state has computed yet
    read_before = True    # WHY True: the first pass computes anyway, so a reader is not "arriving" at start
    arrived = False       # a reader came and no state has been computed for it yet
    done = 0
    while not stop.is_set():
        started = time.monotonic()
        now = _now()
        try:
            config = cfg.read_config()
        except cfg.ConfigError as exc:
            say(f"vt service: {exc}")
            return 1
        # WHY asked here, not trusted from the last pass: a page opens or closes between passes, and its arrival is what
        # the next state is for
        read = demand is None or bool(demand())
        arrived = arrived or (read and not read_before)
        read_before = read
        rows: list[dict[str, Any]] = []
        changed = False
        made = False          # a hand edit taken this pass (PEP 0020): computed in this pass, never deferred
        streamed = False      # this pass's ingest brought only the agent-event stream
        if "files" in steps:
            # WHY before ingest: what a hand edit says is drained, applied and computed in this same pass
            rows += [row for row in [_raw("adopt", config, now), _raw("absorb", config, now)] if row]
            made = any(row["status"] == "done" for row in rows)
        if "ingest" in steps:
            row, changed = _ingest_step(config, now, flush=False)
            rows.append(row)
            if changed and _stream_only(row):
                changed, streamed = False, True
                owed = owed or read
        force_sync = False
        if not (rows and rows[-1]["status"] == "skipped"):
            floor = last_state is None or started - last_state >= STATE_EVERY_S
            # What a person made is computed in the pass that finds it, read or not: a record (a CLI verb, a click), an
            # urgent event (someone waits), a hand edit, a wake for a file a person writes
            personal = changed or made or (woken and (person is None or woken_by_person))
            if read:
                due = personal or woken or floor or arrived or (
                    owed and last_state is not None and started - last_state >= INGEST_STATE_EVERY_S)
            else:
                # WHY (2026-11-13): the dashboard is closed most of the time (a page read the Stable bundle in 26 of 217
                # logged hours), and with no page open nobody reads what the stream or a producer changed before the
                # floor; the readers that are not a page (the online copy, vt brief, the raw files) get the minute PEP
                # 0011 contract A3 promises. PEP 0017 §7 lists every reader; a full pass is 4.8 s of CPU.
                due = personal or floor
            if due:
                for step in ("apply", "state"):                 # apply BEFORE state
                    found = _module(step)
                    if step in steps and found:
                        rows.append(run_step(step, found[0], found[1], config, now))
                if "files" in steps:
                    rows += [row for row in [_raw("project", config, now)] if row]
                    quick_notes(config)   # PEP 0023: a pass takes seconds; a note saved meanwhile must not read as undone
                # WHY sync now: the online copy (core/online.py, at most once a minute) is then this pass's bundle, not
                # one a minute older that waited for the next sync pass
                force_sync = not read and floor and last_state is not None
                last_state, owed, arrived = started, False, False
            elif not read and (streamed or woken or owed):
                rows.append({"step": "state", "status": "deferred",
                             "text": f"no page open: agent events and producer data are computed within "
                                     f"{STATE_EVERY_S:.0f} s"})
            elif owed:
                rows.append({"step": "state", "status": "deferred",
                             "text": f"agent events only; computed within {INGEST_STATE_EVERY_S:.0f} s"})
            found = _module("export")
            if "export" in steps and found and (last_export is None or started - last_export >= EXPORT_EVERY_S):
                me = cfg.this_host_or_none()
                if any(space.writer == me for space in config.spaces.values()):
                    rows.append(run_step("export", found[0], found[1], config, now))
                    last_export = started
        # WHY outside the ingest check and after export: sync is built in, like Obsidian Sync, so it runs wherever vt
        # keeps the bundle current; a machine that is not the writer still syncs (it pulls the writer's files). Another
        # process holding the ingest lock says nothing about the network, and folder-sync takes its own folder lock.
        found = _module("sync")
        finished = background.take()
        if finished is not None:
            rows.append(finished)
        # A floor pass pulls sync forward, never closer than half its interval to the last one: its pace stays the same
        sync_due = last_sync is None or started - last_sync >= SYNC_EVERY_S or (
            force_sync and started - last_sync >= SYNC_EVERY_S / 2)
        if "sync" in steps and found and not background.busy() and sync_due:
            if sync_inline:
                rows.append(run_step("sync", found[0], found[1], config, now))
            else:
                background.start(lambda module=found[0], lane=found[1], config=config, now=now:
                                 run_step("sync", module, lane, config, now))
            last_sync = started
        say(f"{now.strftime('%H:%M:%S')} {_say(rows)}")
        done += 1
        if passes is not None and done >= passes:
            break
        if wake is None:
            stop.wait(max(0.0, interval - (time.monotonic() - started)))
            continue
        # A wake set while this pass ran (a producer wrote mid-state) starts the next pass at once: nothing is dropped
        wake.wait(max(0.0, interval - (time.monotonic() - started)))
        woken = wake.is_set()
        woken_by_person = False
        if woken:
            wake.clear()
            # WHY after the clear: a person's change landing now sets wake again, so it is seen by the next pass
            if person is not None and person.is_set():
                person.clear()
                woken_by_person = True
    return 0


def service_main(argv: list[str] | None = None) -> int:
    if list(argv or [])[:1] == ["install"]:
        from ..install.service import install_main  # noqa: PLC0415 - core lane H: the logon service, per OS

        return install_main(list(argv or [])[1:])
    parser = argparse.ArgumentParser(prog="vt service", description="The long-lived Vibe Tracks process.")
    verbs = parser.add_subparsers(dest="verb", required=True)
    run = verbs.add_parser("run", help="ingest every 10 s, state on change, export once a minute on a writer host, "
                                       "sync every 30 s")
    run.add_argument("--interval", type=float, default=INTERVAL_S, help=argparse.SUPPRESS)
    run.add_argument("--passes", type=int, default=None, help=argparse.SUPPRESS)
    verbs.add_parser("install", help="run `vt service run` at every login (systemd user unit, launchd agent, Task "
                                     "Scheduler task); `vt service install --help` for its options")
    args = parser.parse_args(argv)
    return run_service(args.interval, args.passes, say=lambda text: print(text, flush=True))


__all__ = ["STEPS", "loop", "run_service", "run_step", "service_main", "tick", "tick_main"]
