"""``vt serve``: the owner bundle on this machine's loopback, with the page and its local capabilities (PEP 0011 §6).

    python3 -m vibetracks.views serve [--port 4815] [--bundle DIR] [--space NAME=PATH ...] [--person EMAIL]
                                      [--host-id UUID] [--spool DIR] [--clear-env NAME ...] [--tick | --no-tick]
    python3 -m vibetracks.views serve --as <share>    a share's export, exactly as its audience will see it

**It keeps the owner bundle current while it is open** (contract A3; Zach: "runs with the app or headless"). Serving the
owner bundle at ``<vt home>/bundle``, it starts one daemon thread that runs ``core.service.loop`` with the steps ingest,
apply, state and sync: the adapters and the spool every 10 s, then apply and state when the ingest changed anything or a
minute has passed, and the built-in sync (core/sync.py) at most every 30 s. WHY here: without a ``vt service``
installed, nothing ingested or recomputed and every track read 0 sessions. It never exports (that stays the writer's
``vt tick`` or ``vt service``) and never installs a service. A pass
that finds the ingest lock held (a ``vt service`` or ``vt tick`` is running) is skipped and writes nothing. No thread
for ``--as``, nor for a custom ``--bundle`` unless ``--tick`` is given; ``--no-tick`` turns it off. On shutdown it stops
the loop and waits up to 15 s for the pass in flight.

**It pushes, not only polls** (PEP 0017; Zach: "as soon as new data is added it should be able to just like repaint").
While it ticks, a watcher (live.py) looks at the files vt state reads every second and wakes the tick the moment one
changes, so a producer's new point is in the bundle a state pass later, not up to a minute later. Whatever writes the
served bundle, ``GET /api/events`` tells each open page "state changed, version N" as it lands; the page then reads the
bundle as it always did. The page's 10 s poll stays as the fallback while the stream is down.

**It computes for a reader** (2026-11-13, PEP 0017 §7). A reader is a page: an open ``/api/events`` stream, or a bundle
file (bundle.json, state.json, tracks/<id>.json) read over HTTP in the last ``READ_KEEPS_S`` (``Served.reader``). While
there is one, the tick keeps the cadence above; with none, it computes what a person made at once and everything else
at the minute floor, which is what the readers that are not a page need (the online copy, vt brief and the CLI, the raw
files). A page that opens wakes the tick, and that pass computes for it.

``--as <share>`` (``<id>`` or ``<space>/<id>``) is the safeguard before a share goes live (PEP 0011 §4): it builds that
share's export with ``vt export``'s own code (the same allowlist, the same leak scan; a refused export is not served)
into ``<vt home>/preview/<space>-<id>/``, which is local and never synced, and serves that bundle. Its audience is a
share, so every capability is off and the page has no controls that write (``Served.capabilities``).

GET (the page and what it reads; nothing here computes a state word, a headline or a count):

    /  /index.html               the page (vibetracks/home/static/index.html) with this launch's token in a <meta>
    /static/<file>               the page's CSS and JS, and static/vendor/<lib>/<file>
    /vendor/<path>               vendored engines laid out as shipped (Perspective's ES modules and .wasm)
    /font/<name>                 Anthropic Sans when this machine has a local copy, else 404 (the page falls back)
    /bundle.json /state.json     the bundle (the page's only entry point is bundle.json; with none yet, a 404 says why)
    /tracks/<id>.json            one track's file
    /evidence/<path>             an export's copies of evidence (a share bundle)
    /f/<space>/<self|host>/<p>   a ref of the owner bundle, mapped to the file in that space (refs.py)
    /f/local/<key>[/<p>]         a host-local file or folder a note declares ({local}, {repo, path}), owner bundle only
    /shares.json                 which shares cover which track (shares.py), owner bundle only: the Sharing part
    /tree.json                   PEP 0024: Vibe Tracks' own tree file over the boxes, each box with what its own files
                                 say (README title, status.json state, a built site); an ETag, so the page's 1 s ask is
                                 a 304 until something changed; a read reads no box that has not moved (PEP 0028 §10:
                                 a child process looks, boxwatch.py); owner bundle only. On the owner bundle's launch
                                 also ``found``, the boxes on this machine the tree does not list that discovery
                                 offers rather than lists (PEP 0032: the launch that ticks lists a new box itself)
    /rollup/review.json          PEP 0025: every box's open asks, each with its track (Review); owner bundle only
    /rollup/feedback.json        PEP 0025: every box's feedback/*.md, one row each, with its track (Feedback)
    /box/<id>/<path>             a box's built site/ as files (its README, rendered, when it has none); a package box's
                                 blackbox build from Vibe Tracks' cache (PEP 0028; every box of the tree is built in the
                                 background, §9); read-only, never .git or a dotted name, never out of the box; owner
                                 bundle only
    /sync.json                   this machine's sync status (core/sync.py: state, text, spaces; never the token), owner
                                 bundle only: the settings menu's Sync line
    /processes                   the process registry (vt-process/1), local only     (capability processes)
    /spec/log /spec/results /spec/artifact   a running suite's output, local only     (capability processes)
    /health                      {ok, audience, capabilities, cleared_env, tick: {running, last_pass, last},
                                 live: {version, at, clients, reader, watch: {files, roots, changes, person_changes,
                                 last_change} | null}} (not a reader: it reads no bundle)
    /api/events                  Server-Sent Events: ``hello`` with the bundle's version, then ``state`` {version, at,
                                 changed} each time state.json or a track file changes, a comment every 15 s. Needs a
                                 loopback Host, this launch's token in X-VT-Token, and, when the request has an Origin,
                                 this server's own (the same rules as act/*; the page reads it with fetch, since an
                                 EventSource cannot send a header)
    /__sps/*                     the Stable / Preview chip and its API, only while the release-channels runtime runs
                                 this server as Preview or a lane (release_channels.py; a 404 otherwise)

POST /act/tree (PEP 0024) writes Vibe Tracks' own tree file, never a box and never a record: core/boxes.py's apply,
the same as ``vt tree``; the four checks below and the capability edit.
POST /act/boxfeedback (PEP 0025) writes one new note in one box's feedback/, the one write into a box: core/rollups.py's
add_feedback, the same as ``vt box-feedback``; the four checks below and the capability edit.
POST /act/<verb>: rerun, stop, set, answer, accept, reject, ack, feedback, note, spec, iteration, relation, base, release (act.py). Each needs ALL of: a loopback Host (a DNS
rebinding guard), an Origin that is this server's own, this launch's token in ``X-VT-Token``, a JSON body, and the
bundle's capability for that verb. Each writes one spool file or starts or stops a declared suite, nothing else.
POST /act/signin is the one more: the same four checks, the owner bundle only (a share's page signs nobody in), 409
when this machine is signed in already, and 202 ``{user_code, url, expires_in}`` while a background thread waits for the
person to approve the code on vibetracks.dev (core/sync.py). It is not a record verb: it writes no spool file.
POST /act/attach?track=<id> is one more (PEP 0020): the same four checks and the capability edit, its body the raw bytes of
one image or video (up to attachments.MAX_BYTES, not JSON). It stores the file once in the track's space on this machine
and answers {name, kind, ref, size}; the page then names it in act/feedback.
POST /__sps/* is the runtime's (Make Stable, open a channel): after the same Host check it goes to ``sps api``, whose
own Origin and Content-Type guard decide; it never reaches act/*, the spool or the token.

Never served here: /projection, /media/<id>, /kpi/*, /needs, /roadmap, /home/doc, /home/track, /home/project,
/trackfile, /spec/doc, /spec/tracks, POST /tracks/<id>/title, /projects/<id>/name and /spec-run (the old plugin
backend's routes; act/set and act/rerun replace the writes). Their data is in the bundle now, written ahead of time.

WHY loopback only, a token AND an Origin check: the token stops drive-by requests from other local tools and other
sites' pages (they can't read the page to learn it); the Origin check refuses a page of another origin even if it got
the token; the Host check refuses a rebinding name. Honest-actor, not authentication (PEP 0011 §2.5). On Stable the
page is the runtime's Stable server's, which forwards here, so its loopback origin is accepted too
(release_channels.page_origins); nothing else about the checks changes.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import re
import secrets
import signal
import stat
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Iterable, Mapping
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit

from ..core import attachments
from ..safe_open import UnsafePath, open_no_symlinks
from . import act, live, refs, release_channels, stock_dashboard
from .config import ConfigError, ServeConfig, load

STATIC = Path(__file__).resolve().parents[1] / "home" / "static"
INDEX = STATIC / "index.html"
TOKEN_HEADER = "X-VT-Token"
LOOPBACK = ("127.0.0.1", "localhost", "[::1]")
MAX_BODY = 64 * 1024
CHUNK = 1 << 16
DEFAULT_PORT = 4815
#: The one write that is not a record verb or a suite (``Handler._signin``).
SIGNIN = "signin"
#: The one write whose body is not JSON (``Handler._attach``, PEP 0020).
ATTACH = "attach"
#: PEP 0024: the write on Vibe Tracks' own tree file (``Handler._tree_write``): no record, no spool, the file itself.
TREE = "tree"
#: PEP 0025: the one write into a box, a feedback note in its own feedback/ (``Handler._box_feedback``): the file itself.
BOX_FEEDBACK = "boxfeedback"
BOX_WORK = "boxwork"
#: The capabilities this page knows (vt-bundle-1); one the bundle omits is false: its controls are absent.
CAPABILITIES = ("rerun", "stop", "rename", "answer", "edit", "open_links", "processes")
#: The tick's passes (contract A3). WHY "sync": sync is built in, like Obsidian Sync, so it runs while the page is open
#: too, on every machine, and only moves what folder-sync is already set up to move. WHY still no "export": an export
#: is what a share's audience will see, so it stays the writer host's vt tick or vt service; opening the page must never
#: publish anything.
TICK_STEPS = ("files", "ingest", "apply", "state", "sync")
TICK_INTERVAL_S = 10.0
TICK_JOIN_S = 15.0
#: A bundle file read over HTTP keeps its reader this long: a page whose stream is down polls every 10 s, and one whose
#: stream is up reads the bundle on every push; a one-off read (curl) gets today's cadence for a minute.
READ_KEEPS_S = 60.0
#: ``<vt home>/reader``: every vt serve of the owner bundle touches it while a page reads it, so the one that ticks also
#: computes for a page on a launch that does not (a lane's ``--no-tick``, PEP 0017 §2.4). WHY a file outside the bundle:
#: the online copy refuses a bundle folder holding anything but the bundle's own files (core/online.py).
READ_MARK = "reader"
#: At most one touch this often per launch (a polling page reads three files every 10 s)
MARK_EVERY_S = 5.0


class Ticker:
    """The one daemon thread that keeps the owner bundle current while vt serve is open: ``core.service.loop``.

    ``last_pass`` and ``last`` are what /health reports: when the latest pass ended (RFC 3339) and what it said."""

    def __init__(self, interval: float | None = None, steps: tuple[str, ...] = TICK_STEPS, echo: Any = None,
                 after: Any = None, demand: Any = None) -> None:
        self.interval = TICK_INTERVAL_S if interval is None else interval
        self.steps = steps
        self.stop = threading.Event()
        #: set by the watcher (live.py) when a file vt state reads changed: the next pass starts at once
        self.wake = threading.Event()
        #: set with ``wake`` when that file is a person's (a note, a feedback note): computed even with no page open
        self.person = threading.Event()
        #: whether a page reads the bundle now (``Served.reader``); None: always, as vt service
        self._demand = demand
        #: called after each pass (the push hub looks at the bundle then, not a second later)
        self._after = after
        self.last_pass: str | None = None
        self.last = "starting: the first pass is running"
        self._echo = echo
        self._said: str | None = None
        self.thread = threading.Thread(target=self._run, name="vt-serve-tick", daemon=True)

    def start(self) -> "Ticker":
        self.thread.start()
        return self

    @property
    def running(self) -> bool:
        return self.thread.is_alive()

    def _say(self, text: str) -> None:
        from ..core import rules  # noqa: PLC0415

        self.last_pass = rules.fmt_ts(datetime.now(timezone.utc))
        self.last = str(text)
        # WHY only a change is echoed: a pass every 10 s that found nothing new says the same thing each time
        body = self.last.split(" ", 1)[-1]
        if self._echo is not None and body != self._said:
            self._echo(f"[vt serve] tick: {self.last}")
        self._said = body
        if self._after is not None:
            self._after()

    def _run(self) -> None:
        if os.environ.get("VT_TICK_IN_PROCESS") != "1":
            return self._run_child()
        from ..core import service  # noqa: PLC0415 - vt serve itself only reads; the loop is core's

        try:
            code = service.loop(self.stop, interval=self.interval, say=self._say, steps=self.steps, wake=self.wake,
                                person=self.person, demand=self._demand)
        except Exception as exc:  # noqa: BLE001 - the page keeps serving the last bundle; /health says why
            self.last = f"the tick stopped: {type(exc).__name__}: {exc}"
            if self._echo is not None:
                self._echo(f"[vt serve] {self.last}")
            return
        if not self.stop.is_set():
            self.last = f"the tick stopped (exit {code}): {self.last}"
            if self._echo is not None:
                self._echo(f"[vt serve] {self.last}")

    def _run_child(self) -> None:
        """The loop in ``tick_child`` (a process of its own; WHY in its docstring): this thread forwards wakes and the
        page demand to it and hands each pass line to ``_say``, as the in-process loop's ``say`` does."""

        import subprocess  # noqa: PLC0415

        package_root = str(Path(__file__).resolve().parents[2])
        env = dict(os.environ)
        env["PYTHONPATH"] = os.pathsep.join(p for p in (package_root, env.get("PYTHONPATH")) if p)
        env["PYTHONUNBUFFERED"] = "1"
        try:
            child = subprocess.Popen([sys.executable, "-m", "vibetracks.views.tick_child", repr(self.interval),
                                      ",".join(self.steps)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                     bufsize=1, env=env, cwd=package_root)
        except OSError as exc:
            self.last = f"the tick stopped: could not start its process: {exc}"
            if self._echo is not None:
                self._echo(f"[vt serve] {self.last}")
            return
        self._child = child
        writes = threading.Lock()

        def tell(line: str) -> bool:
            with writes:
                try:
                    child.stdin.write(line + "\n")  # type: ignore[union-attr]
                    child.stdin.flush()             # type: ignore[union-attr]
                    return True
                except (OSError, ValueError):
                    return False

        sent: list[bool | None] = [None]

        def demand_now() -> None:
            demand = True if self._demand is None else bool(self._demand())
            if demand != sent[0] and tell(f"read {int(demand)}"):
                sent[0] = demand

        def forward() -> None:
            while not self.stop.is_set() and child.poll() is None:
                demand_now()
                # WHY 1 s: the demand is a page arriving or leaving; a wake is forwarded the moment it is set
                if self.wake.wait(1.0) and not self.stop.is_set():
                    self.wake.clear()
                    person = self.person.is_set()
                    self.person.clear()
                    # WHY the demand first: a page arriving wakes the tick, and the pass it starts must already
                    # know a page reads, or it defers the state that page came for
                    demand_now()
                    tell("person" if person else "wake")
            tell("stop")

        threading.Thread(target=forward, name="vt-serve-tick-forward", daemon=True).start()
        ended = None
        for line in child.stdout:  # type: ignore[union-attr]
            kind, _, rest = line.rstrip("\n").partition(" ")
            try:
                text = json.loads(rest)
            except ValueError:
                continue
            if kind == "say":
                self._say(text)
            elif kind in ("exit", "error"):
                ended = (kind, text)
        child.wait()
        if self.stop.is_set():
            return
        if ended and ended[0] == "error":
            self.last = f"the tick stopped: {ended[1]}"
        else:
            self.last = f"the tick stopped (exit {ended[1] if ended else child.returncode}): {self.last}"
        if self._echo is not None:
            self._echo(f"[vt serve] {self.last}")

    def close(self, timeout: float = TICK_JOIN_S) -> bool:
        """Stop after the pass in flight; True when the thread ended within ``timeout``."""

        self.stop.set()
        self.wake.set()
        child = getattr(self, "_child", None)
        if child is not None and child.stdin is not None:
            try:
                child.stdin.write("stop\n")
                child.stdin.flush()
            except (OSError, ValueError):
                pass
        if self.thread.is_alive() and self.thread is not threading.current_thread():
            self.thread.join(timeout)
        return not self.thread.is_alive()

    def health(self) -> dict[str, Any]:
        return {"running": self.running, "last_pass": self.last_pass, "last": self.last}


class Server(ThreadingHTTPServer):
    """The HTTP server; closing it also stops its tick (contract A3: stop, then join for up to 15 s)."""

    daemon_threads = True
    ticker: Ticker | None = None
    hub: live.Hub | None = None
    watcher: live.Watcher | None = None
    notes_watcher: live.NotesWatch | None = None

    def server_close(self) -> None:
        # the open event streams end first, so their threads are not left waiting on a closed server
        if self.hub is not None:
            self.hub.close()
        if self.watcher is not None:
            self.watcher.close()
        if self.notes_watcher is not None:
            self.notes_watcher.close()
        served = getattr(self, "served", None)
        if served is not None:
            if served.observations is not None:
                served.observations.close()
            if served.tree_view is not None:
                served.tree_view.close()
        try:
            super().server_close()
        finally:
            if self.ticker is not None and not self.ticker.close():
                print(f"[vt serve] the tick's pass in flight did not end within {TICK_JOIN_S:.0f} s; it ends with "
                      "this process", flush=True)


def parse_range(header: str | None, size: int) -> tuple[int, int] | None | str:
    """(start, end) inclusive; None for no or an ignored Range; 'unsatisfiable' for one outside the file."""

    if not header:
        return None
    match = re.fullmatch(r"\s*bytes=(\d*)-(\d*)\s*", header)
    if not match or (not match.group(1) and not match.group(2)):
        return None
    first, last = match.group(1), match.group(2)
    if first:
        start = int(first)
        end = min(int(last), size - 1) if last else size - 1
    else:
        length = int(last)
        if length == 0:
            return "unsatisfiable"
        start, end = max(0, size - length), size - 1
    if start >= size or start > end:
        return "unsatisfiable"
    return start, end


class Served:
    """What one launch serves: its config, its token, the session variables it cleared, the port it answers on."""

    def __init__(self, config: ServeConfig, port: int, session_names: list[tuple[str, str]] | None = None,
                 cleared: list[str] | None = None, token: str | None = None):
        self.config = config
        self.port = port
        self.token = token or secrets.token_urlsafe(32)
        self.session_names = list(session_names or [])
        self.cleared = list(cleared or [])
        self.ticker: Ticker | None = None
        #: the served bundle's version and its event streams (live.py); the watcher only while this launch ticks
        self.hub: live.Hub | None = None
        self.watcher: live.Watcher | None = None
        self.notes_watcher: live.NotesWatch | None = None
        #: why this launch has no tick (/health's ``tick.last`` when it is off)
        self.tick_off = "off"
        #: whether the tick's state step writes the bundle this launch serves (``<vt home>/bundle``)
        self.ticks_this_bundle = False
        #: when a bundle file was last read over HTTP (time.monotonic), for :meth:`reader`
        self.read_at: float | None = None
        #: whether this launch serves the owner bundle (``<vt home>/bundle``), ticking or not: its pages mark READ_MARK
        self.owner_bundle = False
        self._marked_at: float | None = None
        #: bundle.json as last read, with the stat it was read at (``bundle``)
        self._bundle: tuple[Any, dict[str, Any]] | None = None
        #: PEP 0028 §10: /tree.json's view, kept between reads (boxwatch.TreeView), made at the first owner read
        self.tree_view: Any = None
        self.tree_ready_hints = os.environ.get("VT_EXPERIMENT_TREE_READY_HINT", "1") == "1"
        self._tree_lock = threading.Lock()
        self.observations: Any = None

    def tree(self) -> Any:
        """The tree view /tree.json answers with (PEP 0028 §10: a child process looks at the boxes; each new view queues
        the background builds, §9). Made once, at the first ask."""

        with self._tree_lock:
            if self.tree_view is None:
                from ..core import box_sites  # noqa: PLC0415
                from .boxwatch import TreeView  # noqa: PLC0415

                sites = box_sites.root(self.config.vt_home)
                # PEP 0032: the owner bundle's launch looks for boxes the tree does not list; the one that ticks lists
                # them (WHY only it: a lane's --no-tick writes nothing of Zach's, so it only draws them as found)
                discover = ("add" if self.ticker is not None else "list") if self.owner_bundle else None
                options = {"ready": self.hub.tree_ready} if self.tree_ready_hints and self.hub is not None and self.owner() else {}
                self.tree_view = TreeView(self.config.vt_home, after=lambda view: prebuild(view, sites),
                                          discover=discover, **options).start()
            return self.tree_view

    def reader(self) -> bool:
        """Whether a page reads the bundle now: an open ``/api/events`` stream, or a bundle file read over HTTP in the
        last ``READ_KEEPS_S``, here or (for the launch that ticks) on any vt serve of the owner bundle. The tick asks it
        each pass (core/service.loop's ``demand``)."""

        if self.hub is not None and self.hub.clients > 0:
            return True
        if self.read_at is not None and time.monotonic() - self.read_at < READ_KEEPS_S:
            return True
        if self.ticker is None:
            return False
        try:
            return time.time() - os.stat(tick_target().parent / READ_MARK).st_mtime < READ_KEEPS_S
        except OSError:
            return False

    def mark(self) -> None:
        """Tell the launch that ticks that a page reads the owner bundle here (READ_MARK), at most every MARK_EVERY_S."""

        now = time.monotonic()
        if not self.owner_bundle or (self._marked_at is not None and now - self._marked_at < MARK_EVERY_S):
            return
        self._marked_at = now
        try:
            (tick_target().parent / READ_MARK).touch()
        except OSError:
            pass                            # best-effort: the floor still computes for this page

    def arriving(self, read: bool = False, before: bool | None = None) -> None:
        """A page reads now (``read``: a bundle file; else it opened a stream, and ``before`` is whether one read before
        it joined). When nobody read before, the tick is woken: the pass it starts computes for the page, which then
        sees a bundle one pass old, not a minute old."""

        before = self.reader() if before is None else before
        if read:
            self.read_at = time.monotonic()
        self.mark()
        if not before and self.ticker is not None:
            self.ticker.wake.set()

    def tick(self) -> dict[str, Any]:
        if self.ticker is None:
            return {"running": False, "last_pass": None, "last": self.tick_off}
        return self.ticker.health()

    def live(self) -> dict[str, Any]:
        out = self.hub.health() if self.hub is not None else {"version": None, "at": None, "clients": 0}
        return {**out, "reader": self.reader(), "watch": self.watcher.health() if self.watcher is not None else None}

    def no_bundle(self) -> str:
        """What GET /bundle.json answers while the served folder has none (the page shows it in its banner).

        WHY: on a machine's first launch the tick's first pass is a 7-day ingest (30 s on real data) and the page read
        "The bundle could not be read: no such file", which looks broken; the server says what it is doing instead."""

        tick = self.tick()
        if tick["running"] and self.ticks_this_bundle:
            return f"no bundle yet: vt serve's tick writes it when a pass ends (the tick: {tick['last']})"
        if tick["running"]:
            return ("no bundle here yet: the tick writes <vt home>/bundle, not this one; vt state --out <this folder> "
                    "writes one")
        return f"no bundle here yet, and this launch only serves it (the tick is {tick['last']}); vt state writes one"

    # -- the bundle, read on each request (small files; the page polls bundle.json)
    def read_json(self, name: str) -> Any:
        try:
            return json.loads((self.config.bundle / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def bundle(self) -> dict[str, Any]:
        """bundle.json, read again only when its size, time or inode moved (read-only: callers never change it). WHY
        kept: every /box/ and /tree.json answer asks ``owner()``, and a read is four syscalls, each of which waits for
        the tick's GIL (PEP 0028 §12); a stat is one."""

        try:
            info = os.stat(self.config.bundle / "bundle.json")
            stamp: Any = (info.st_size, info.st_mtime_ns, info.st_ino)
        except OSError:
            stamp = None
        kept = self._bundle
        if kept is not None and stamp is not None and kept[0] == stamp:
            return kept[1]
        data = self.read_json("bundle.json")
        data = data if isinstance(data, dict) else {}
        self._bundle = (stamp, data)
        return data

    def capabilities(self) -> dict[str, bool]:
        bundle = self.bundle()
        caps = bundle.get("capabilities") if isinstance(bundle.get("capabilities"), dict) else {}
        # WHY a share bundle grants nothing whatever it says: an export is view-only (PEP 0011 §4, v1)
        owner = (bundle.get("audience") or {}).get("kind") == "owner"
        return {name: bool(owner and caps.get(name) is True) for name in CAPABILITIES}

    def owner(self) -> bool:
        return (self.bundle().get("audience") or {}).get("kind") == "owner"

    def hosts(self) -> set[str]:
        return {f"{name}:{self.port}" for name in LOOPBACK}

    def origins(self) -> set[str]:
        # On Stable also the Stable server's loopback origin, which forwards the page here (release_channels.py)
        return {f"http://{name}:{self.port}" for name in LOOPBACK} | release_channels.page_origins(self.port)

    def index(self) -> bytes:
        html = INDEX.read_text(encoding="utf-8")
        from ..home import vendor  # noqa: PLC0415

        meta = (f'<meta name="vt-token" content="{self.token}">\n'
                '<meta name="vt-serve" content="1">\n')
        # PEP 0023: the builds this page loads: every lazy chunk of a kit comes from the same version, or not at all;
        # PEP 0030: Headless Tree, the sidebar's tree and drag (boxes.js imports it at this version)
        for name, lib in (("vt-kit", "data-ui"), ("vt-viewer", "like-obsidian"), ("vt-bbviewer", "blackbox-viewer"),
                          ("vt-tree", "headless-tree")):
            version = vendor.version_of(lib)
            if version:
                meta += f'<meta name="{name}" content="{version}">\n'
        # WHY right after <meta charset>: the page's first script reads it before anything is fetched
        page = re.sub(r'(<meta charset="utf-8">\n)', lambda m: m.group(1) + meta, html, count=1).encode("utf-8")
        # Preview or an agent's lane: the channel chip (release_channels.py)
        return release_channels.tag_page(page) if release_channels.runtime(self.port) else page


class _Limited:
    """A socket's body as a stream of exactly ``left`` bytes: reading past Content-Length would block forever."""

    def __init__(self, stream: Any, left: int) -> None:
        self.stream, self.left = stream, left

    def read(self, size: int) -> bytes:
        if self.left <= 0:
            return b""
        chunk = self.stream.read(min(size, self.left))
        self.left -= len(chunk)
        return chunk


def _static_files() -> dict[str, Path]:
    """The page's files: static/<file> and static/vendor/<lib>/<file> (the home's own allowlist, unchanged)."""

    allowed = {path.name: path for path in STATIC.iterdir() if path.is_file()} if STATIC.is_dir() else {}
    vendor = STATIC / "vendor"
    if vendor.is_dir():
        allowed.update({f"vendor/{lib.name}/{path.name}": path for lib in vendor.iterdir() if lib.is_dir()
                        for path in lib.iterdir() if path.is_file()})
    return allowed


STATIC_TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
                ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml", ".json": "application/json",
                # PEP 0013: a data-ui view file (YAML, Obsidian Bases' grammar) the page reads
                ".base": "text/yaml; charset=utf-8"}


#: A box's files by extension (a box's site loads its own modules, data and media); anything else is bytes.
BOX_TYPES = {".html": "text/html; charset=utf-8", ".htm": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
             ".js": "text/javascript; charset=utf-8", ".mjs": "text/javascript; charset=utf-8",
             ".json": "application/json", ".jsonl": "application/x-ndjson", ".md": "text/markdown; charset=utf-8",
             ".txt": "text/plain; charset=utf-8", ".csv": "text/csv; charset=utf-8", ".xml": "application/xml",
             ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
             ".gif": "image/gif", ".webp": "image/webp", ".avif": "image/avif", ".ico": "image/x-icon",
             ".mp4": "video/mp4", ".webm": "video/webm", ".mov": "video/quicktime", ".wasm": "application/wasm",
             ".woff": "font/woff", ".woff2": "font/woff2", ".ttf": "font/ttf", ".pdf": "application/pdf",
             ".yaml": "text/yaml; charset=utf-8", ".yml": "text/yaml; charset=utf-8", ".base": "text/yaml; charset=utf-8"}


def _box_type(path: str) -> str:
    return BOX_TYPES.get(os.path.splitext(path)[1].lower(), "application/octet-stream")


def _readme_page(track: str, name: str, text: str, why: str | None = None) -> str:
    """The page a box with no built site shows: its README, parsed by marked and sanitised by DOMPurify (both vendored
    under static/vendor, PEP 0006), plain text until they load. Nothing of Vibe Tracks' own is drawn on it, but for
    ``why`` (PEP 0028: the box's own site did not build), one line above it."""

    from html import escape  # noqa: PLC0415

    note = f'<p class="why" data-box-why>{escape(why)}</p>' if why else ""

    data = json.dumps(text, ensure_ascii=False).replace("</", "<\\/")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(name)}</title><base href="/box/{escape(track)}/">
<style>
:root {{ color-scheme: light dark; --ink: #1f1f1f; --faint: #5f5f5f; --page: #ffffff; --line: #e6e6e6; --code: #f4f4f4; }}
@media (prefers-color-scheme: dark) {{ :root {{ --ink: #ececec; --faint: #a3a3a3; --page: #1f1f1f; --line: #333; --code: #2a2a2a; }} }}
body {{ margin: 0; background: var(--page); color: var(--ink); font: 15px/1.6 "Anthropic Sans", system-ui, -apple-system, "Segoe UI", sans-serif; }}
main {{ max-width: 860px; margin: 0 auto; padding: 32px 28px 64px; }}
h1, h2, h3 {{ line-height: 1.25; }} h1 {{ font-size: 28px; margin: 0 0 16px; }} h2 {{ margin-top: 28px; border-bottom: 1px solid var(--line); padding-bottom: 4px; }}
a {{ color: #2f6fdf; }} img, video {{ max-width: 100%; }} code {{ background: var(--code); padding: 1px 4px; border-radius: 4px; }}
pre {{ background: var(--code); padding: 12px; border-radius: 8px; overflow: auto; }} pre.raw {{ white-space: pre-wrap; background: none; padding: 0; }}
table {{ border-collapse: collapse; }} td, th {{ border: 1px solid var(--line); padding: 4px 8px; }}
p.why {{ max-width: 860px; margin: 16px auto 0; padding: 0 28px; color: var(--faint); font-size: 13px; }}
</style>
<script src="/static/vendor/marked/marked.umd.js"></script>
<script src="/static/vendor/dompurify/purify.min.js"></script>
</head><body>{note}<main id="readme"><pre class="raw">{escape(text)}</pre></main>
<script type="application/json" id="readme-md">{data}</script>
<script>
(function () {{
  try {{
    var md = JSON.parse(document.getElementById('readme-md').textContent);
    if (window.marked && window.DOMPurify) document.getElementById('readme').innerHTML = DOMPurify.sanitize(marked.parse(md));
  }} catch (e) {{ /* the plain text stays */ }}
}})();
</script>
</body></html>
"""


#: A box's cache folder's real path, kept per process: one entry per box (PEP 0028 §12).
_REALS: dict[str, str] = {}


def _open_in(parent: Path, name: str, rel: list[str], keep: bool = False) -> tuple[int, str] | None:
    """An fd on ``<parent>/<name>/<rel...>`` and the path it was opened at, never out of ``<parent>/<name>``, or None.
    ``rel``'s parts are already refused when dotted or holding a separator.

    ``keep`` (a package box's build, in Vibe Tracks' own cache): the parent's real path is kept, and the file is first
    opened under it with no link allowed on any component (``open_no_symlinks``), which, with plain parts, can only be a
    file inside the build, the same one the full check finds. WHY: realpath is a syscall per path component, twice per
    file of the page, and each waits for the tick's GIL (PEP 0028 §12). When that open fails (a link inside the build,
    a build replaced since, no such file), and always for a box's own folder (which a person may move or relink), the
    full check, as before: realpath of the base and of the target, the target inside the base, then opened."""

    if keep:
        key = str(parent)
        real = _REALS.get(key)
        if real is None:
            real = _REALS[key] = os.path.realpath(parent)
        path = os.path.join(real, name, *rel)
        try:
            return open_no_symlinks(path), path
        except (UnsafePath, OSError):
            _REALS.pop(key, None)
    base = Path(parent) / name if name else Path(parent)
    root = os.path.realpath(base)
    target = os.path.realpath(os.path.join(root, *rel))
    if os.path.commonpath([root, target]) != root:
        return None
    try:
        return open_no_symlinks(target), target
    except (UnsafePath, OSError):
        return None


def prebuild(view: dict[str, Any], sites: Path) -> None:
    """PEP 0028 §9: the tree bounds the box-site cache, and every package box in it whose HEAD is not built (not
    building, or a failure already retried by this process) joins the build queue, open boxes before archived ones. Reads
    what ``view`` already says; never waits."""

    from ..core import box_sites  # noqa: PLC0415

    tracks = sorted(view.get("tracks") or [], key=lambda t: bool(t.get("archived")))
    box_sites.listed(sites, [Path(t["folder"]) for t in tracks])
    for track in tracks:
        build = track.get("site_build") or {}
        if build.get("kind") == "package" and build.get("head") and build.get("phase") in ("pending", "failed"):
            box_sites.ensure(Path(track["folder"]), sites)


def prebuild_at_start(config: ServeConfig, served: "Served") -> None:
    """PEP 0028 §9: soon after vt serve starts, every package box of its tree is built in the background, page open or
    not (a thread, so the first request never waits for it)."""

    if not served.owner():
        return
    served.tree().current()             # a new view queues every unbuilt box (TreeView's ``after``)


def make_handler(served: Served):
    config = served.config
    stock = stock_dashboard.installed() if os.environ.get("VT_EXPERIMENT_STOCK_DASHBOARD") == "1" else None
    from ..core import box_overview_stage, box_work, rollups

    observations = served.observations = box_work.Observations(config.vt_home)
    live_tree = None

    def tree_response(view: dict[str, Any], body: bytes) -> tuple[str, bytes]:
        nonlocal live_tree
        counts = observations.working_counts()
        changes = {}
        for track in view["tracks"]:
            known = counts.get(track["id"])
            if known is not None and known[0] == track["folder"] and known[1] != track["agents_working"]:
                changes[track["id"]] = known[1]
        if not changes:
            return view["version"], body
        stamp = (view["version"], changes)
        kept = live_tree
        if kept is not None and kept[0] == stamp:
            return kept[1], kept[2]
        # WHY only at the tree route: changing a count must reach both Home and the sidebar. Dashboard assets use
        # the base view and never start an activity refresh, and a new observation timestamp alone doesn't redraw.
        tracks = [dict(track, agents_working=changes.get(track["id"], track["agents_working"])) for track in view["tracks"]]
        updated = {**view, "tracks": rollups.roll_up(tracks)}
        del updated["version"]
        version = hashlib.sha256(json.dumps(updated, sort_keys=True).encode("utf-8")).hexdigest()[:16]
        updated["version"] = version
        payload = json.dumps(updated, ensure_ascii=False).encode("utf-8")
        live_tree = (stamp, version, payload)
        return version, payload

    class Handler(BaseHTTPRequestHandler):
        server_version = "vt-serve/1"
        protocol_version = "HTTP/1.1"
        # WHY no Nagle (TCP_NODELAY): an answer goes out as two writes, the headers (end_headers) and then the body, and
        # on a kept-alive connection Nagle holds the body until the headers are acknowledged, which the browser delays
        # (Linux: at least 40 ms). Measured 2026-11-25 on a box's dashboard: 43 ms per file before, 1.2-1.9 ms after;
        # its 95 files over 6 connections 700 ms before, 180 ms after (PEP 0028 §11).
        disable_nagle_algorithm = True

        def log_message(self, fmt: str, *args: Any) -> None:
            sys.stdout.write("[vt serve] " + (fmt % args) + "\n")

        # ---------------------------------------------------------------- answers
        def _send(self, status: int, body: bytes, headers: Mapping[str, str], head: bool = False) -> None:
            self.send_response(status)
            sent = {k.lower() for k in headers}
            for key, value in headers.items():
                self.send_header(key, value)
            if "content-length" not in sent:
                self.send_header("Content-Length", str(len(body)))
            if "cache-control" not in sent:
                self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            if not head and self.command != "HEAD" and body:
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        def parse_request(self) -> bool:
            ok = super().parse_request()
            self._body_read = False  # per request: a kept-alive connection carries several
            return ok

        def _drain(self) -> None:
            """Read the body a refused request sent, so closing the connection is a FIN, not a reset.

            WHY: a socket closed with unread data sends a TCP reset, and on Windows a reset discards the answer the
            client has not read yet: a 403 arrived as ConnectionAbortedError (WinError 10053), red on the Windows CI
            2026-12-10 (vibetracks-dev run 48531357732). Only a body within MAX_BODY is read; a bigger one still
            resets, as before, rather than holding a thread on it."""
            if getattr(self, "_body_read", True) or self.headers is None or self.headers.get("Transfer-Encoding"):
                return
            self._body_read = True
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                return
            if not 0 < length <= MAX_BODY:
                return
            try:
                self.connection.settimeout(2.0)
                self.rfile.read(length)
            except OSError:
                pass

        def _json(self, status: int, payload: Any, close: bool = False) -> None:
            if close:
                self.close_connection = True
                self._drain()
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers = {"Content-Type": "application/json; charset=utf-8"}
            if close:
                headers["Connection"] = "close"
            self._send(status, body, headers)

        def _host_ok(self) -> bool:
            host = (self.headers.get("Host") or "").strip().lower()
            if host in served.hosts():
                return True
            self._json(403, {"error": "vt serve answers only to loopback names (127.0.0.1, localhost, [::1]) on its "
                                      "own port"}, close=True)
            return False

        # ---------------------------------------------------------------- GET
        def do_HEAD(self) -> None:
            self._get(head=True)

        def do_GET(self) -> None:
            self._get(head=False)

        def _get(self, head: bool) -> None:
            if not self._host_ok():
                return
            url = urlsplit(self.path)
            path = url.path
            query = parse_qs(url.query, keep_blank_values=path.startswith("/box/"))
            if release_channels.is_sps_path(path):
                return self._sps()
            if path in ("/", "/index.html"):
                body = served.index()
                return self._send(200, body, {"Content-Type": "text/html; charset=utf-8"}, head)
            if path.rstrip("/") in ("/api/plugins/vibetracks/home", "/api/plugins/vibetracks/home/index.html"):
                # WHY: the home's old Clank address lives on in open app windows and launchers; the browser keeps
                # the #/track/… fragment across the redirect, so the window lands on the same track
                return self._send(301, b"", {"Location": "/"}, head)
            if path == "/health":
                return self._json(200, {"ok": True, "audience": (served.bundle().get("audience") or {}).get("kind"),
                                        "capabilities": served.capabilities(), "cleared_env": served.cleared,
                                        "tick": served.tick(), "live": served.live()})
            if path == "/api/events":
                return self._events(head)
            if path.startswith("/static/"):
                return self._static(unquote(path[len("/static/"):]), head)
            if path.startswith(box_overview_stage.RUNTIME):
                digest, _, relative = path[len(box_overview_stage.RUNTIME):].partition("/")
                artifact = box_overview_stage.stock_file(digest, unquote(relative)) if served.owner() else None
                if artifact is None:
                    return self._send(404, b"", {"Cache-Control": "no-store"}, head)
                return self._send(200, artifact, {"Content-Type": _box_type(relative),
                                                "Cache-Control": "public, max-age=31536000, immutable"}, head)
            if path.startswith(stock_dashboard.PREFIX):
                if stock is None or path != stock.path or url.query or not served.owner():
                    return self._json(404, {"error": "no stock dashboard at this URL"})
                headers = {"Content-Type": "text/javascript; charset=utf-8",
                           "Cache-Control": "public, max-age=31536000, immutable",
                           "ETag": f'"{stock.digest}"'}
                if self.headers.get("If-None-Match") == headers["ETag"]:
                    return self._send(304, b"", headers, head)
                return self._send(200, stock.body, headers, head)
            if path.startswith("/vendor/"):
                from ..home import vendor  # noqa: PLC0415
                return self._mount(vendor.handle("GET", path[len("/vendor"):], query, self.headers), head)
            if path in ("/api/vault/resolve", "/api/vault/file", "/api/vault/properties", "/api/vault/property-values", "/api/vault/links"):
                return self._vault(path.rsplit("/", 1)[1], query, head)
            if path == "/api/feedback/trail":
                # PEP 0023: computed as it is asked for, the owner's page only; never in the bundle, never in the note
                trail = act.note_trail(config, served.read_json("state.json") or {}, (query.get("id") or [None])[0]) if served.owner() else None
                return self._json(200, trail) if trail else self._json(404, {"error": "no note for that row here"})
            if path.startswith("/font/"):
                from ..home import api  # noqa: PLC0415 - the font lookup stays where it is (lane D trims FONT_DIRS)
                return self._mount(api._font(path[len("/font/"):]), head)
            if path.startswith("/f/"):
                if not served.owner():
                    # WHY: a share bundle carries its evidence as copies (evidence/…), never a path into a space
                    return self._json(404, {"error": "this bundle is a share: it reads evidence/, never f/"})
                return self._ref(lambda: refs.space_file(config, path[len("/f/"):]), head)
            if path == "/sync.json":
                if not served.owner():
                    # WHY: sync belongs to this machine's person; a share's viewer has nothing to sync
                    return self._json(404, {"error": "a share bundle has no sync status"})
                from ..core import sync  # noqa: PLC0415 - read only when the settings menu asks
                return self._json(200, sync.status())
            if path == "/shares.json":
                if not served.owner():
                    # WHY: sharing is the owner's to see and set up; a share's viewer sees only what it carries (§4)
                    return self._json(404, {"error": "a share bundle lists no shares"})
                from . import shares  # noqa: PLC0415 - YAML is read only when the Sharing part asks
                return self._json(200, shares.index(config))
            if path == "/tree.json":
                return self._tree(head)
            if path in ("/rollup/review.json", "/rollup/feedback.json"):
                return self._rollup(path[len("/rollup/"):-len(".json")], head)
            if path.startswith("/box/"):
                return self._box(path[len("/box/"):], head, query)
            if path in ("/search", "/search/catalog"):
                from ..core import search  # noqa: PLC0415 - PEP 0031: the search palette's read-only answers
                return self._send(*search.route(served, config, path, query, self.headers), head)
            if path.lstrip("/") in refs.BUNDLE_TOP or path.startswith("/tracks/"):
                served.arriving(read=True)      # a page reads the bundle: the tick computes for it (PEP 0017 §7)
            if path == "/bundle.json" and not (config.bundle / "bundle.json").is_file():
                return self._json(404, {"error": served.no_bundle()})
            if path.lstrip("/") in refs.BUNDLE_TOP or path.startswith("/tracks/") or path.startswith("/evidence/"):
                return self._ref(lambda: refs.bundle_file(config.bundle, path.lstrip("/")), head, bundle=True)
            if path in ("/processes", "/processes/"):
                if not served.capabilities()["processes"]:
                    return self._json(404, {"error": "this bundle shows no processes"})
                return self._json(200, _processes(served, query))
            if path in ("/spec/log", "/spec/results", "/spec/artifact"):
                if not served.capabilities()["processes"]:
                    return self._json(404, {"error": "this bundle shows no processes"})
                return self._mount(_spec_live(served, path[len("/spec"):], query, self.headers), head)
            return self._json(404, {"error": f"no route {path!r} (vt serve reads the bundle; the computed routes are "
                                             "retired)"})

        def _events(self, head: bool) -> None:
            """``GET /api/events``: the bundle's version as it changes (live.py, PEP 0017), until the page goes."""

            origin = self.headers.get("Origin")
            # WHY an Origin only when there is one: a same-origin GET carries none, a cross-origin fetch always does
            if origin is not None and origin not in served.origins():
                return self._json(403, {"error": f"api/events is accepted only from this page's own origin, not "
                                                 f"{origin}"}, close=True)
            sent = self.headers.get(TOKEN_HEADER) or ""
            if not hmac.compare_digest(sent.encode("utf-8"), served.token.encode("utf-8")):
                return self._json(403, {"error": f"api/events needs this launch's token ({TOKEN_HEADER}); reload the "
                                                 "page"}, close=True)
            hub = served.hub
            if hub is None:
                return self._json(404, {"error": "this launch pushes nothing"})
            self.close_connection = True
            self.send_response(200)
            # WHY no Content-Length and Connection: close: the stream's end is the connection's end; X-Accel-Buffering
            # asks a proxy in between not to hold the lines back
            for key, value in (("Content-Type", "text/event-stream; charset=utf-8"), ("Cache-Control", "no-store"),
                               ("Connection", "close"), ("X-Accel-Buffering", "no"),
                               ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer")):
                self.send_header(key, value)
            self.end_headers()
            if head:
                return
            before = served.reader()
            hub.join()
            served.arriving(before=before)  # an open stream is a page: the tick computes for it (PEP 0017 §7)
            try:
                seen = hub.version
                tree = 0 if served.tree_ready_hints and served.owner() else None
                self._frame("hello", hub.event())
                while not hub.closed:
                    waiting = hub.wait(seen, live.HEARTBEAT_S) if tree is None else hub.wait(seen, live.HEARTBEAT_S, tree=tree)
                    if waiting:
                        if hub.version != seen:
                            event = hub.event(seen)
                            seen = event["version"]
                            self._frame("state", event)
                        if tree is not None:
                            ready = hub.tree_event()
                            if ready["serial"] != tree:
                                tree = ready["serial"]
                                if ready["ready"] and served.owner():
                                    self._frame("tree-ready", ready)
                    elif not hub.closed:
                        self.wfile.write(b": still here\n\n")
                        self.wfile.flush()
                    served.mark()           # still read: the launch that ticks keeps computing for this page
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass  # the page went away
            finally:
                hub.leave()

        def _vault(self, what: str, query: Mapping[str, list[str]], head: bool) -> None:
            """PEP 0023: a note's links and embeds, against the whole vault (views/vault.py). The owner's page only."""

            from . import properties, vault  # noqa: PLC0415

            if not served.owner():
                return self._json(404, {"error": "a share has no vault"})
            root, folders, where = act.vault_context(config)
            if root is None:
                return self._json(404, {"error": "no feedback folder here"})
            if what in ("properties", "property-values", "links"):
                # WHY a vault and not just a root: these read every note under it, and a folder that is no vault is not ours to walk
                if not where:
                    return self._json(404, {"error": "the feedback folder lies in no Obsidian vault"})
                return self._json(200, properties.answer(root, what, query))
            if what == "resolve":
                return self._json(200, vault.answer(root, folders, query, where))
            found = vault.file_of(root, folders, query)
            if found is None:
                return self._json(404, {"error": "no such file in the vault"})
            self._send(200, found[0].read_bytes(), {"Content-Type": found[1], "Cache-Control": "no-cache"}, head)

        # ---------------------------------------------------------------- boxes (PEP 0024)
        def _tree(self, head: bool) -> None:
            if not served.owner():
                # WHY: the tree is this machine's own list of folders; a share's viewer sees only what it carries
                return self._json(404, {"error": "a share bundle has no tree"})
            # PEP 0028 §10: the kept view when nothing moved (one stat of the tree file); a new view also queues the
            # background builds of every box that joined the tree or has a new HEAD (§9)
            view, body, _changed = served.tree().current()
            version, body = tree_response(view, body)
            etag = f'"{version}"'
            headers = {"Content-Type": "application/json; charset=utf-8", "ETag": etag, "Cache-Control": "no-cache"}
            if (self.headers.get("If-None-Match") or "") == etag:
                return self._send(304, b"", {**headers, "Content-Length": "0"}, True)
            return self._send(200, body, headers, head)

        def _rollup(self, what: str, head: bool) -> None:
            """PEP 0025: Review's waits and Feedback's notes across every box, computed from the boxes' own files on
            each read (an ETag: a 304 until one of them changed)."""

            if not served.owner():
                return self._json(404, {"error": "a share bundle has no boxes"})
            view = served.tree().current()[0]
            answer = rollups.review(view) if what == "review" else rollups.feedback(view)
            etag = f'"{answer["version"]}"'
            headers = {"Content-Type": "application/json; charset=utf-8", "ETag": etag, "Cache-Control": "no-cache"}
            if (self.headers.get("If-None-Match") or "") == etag:
                return self._send(304, b"", {**headers, "Content-Length": "0"}, True)
            return self._send(200, json.dumps(answer, ensure_ascii=False).encode("utf-8"), headers, head)

        def _box_feedback(self, payload: dict) -> None:
            if not served.owner():
                return self._json(403, {"error": "act/boxfeedback is available on the owner's page only"})
            if not served.capabilities().get("edit"):
                return self._json(403, {"error": "this bundle grants no 'edit': act/boxfeedback is not available here"})
            from ..core import boxes, rollups  # noqa: PLC0415

            try:
                said = rollups.add_feedback(config.vt_home, payload)
            except boxes.TreeError as error:
                return self._json(error.status, {"error": str(error)})
            try:
                folder = boxes.find(boxes.read(boxes.tree_path(config.vt_home)), said["track"])
            except boxes.TreeError:
                folder = None
            if folder is not None:
                served.tree().moved(str(folder))    # PEP 0028 §10: the next tree.json counts the new note
            return self._json(202, {"ok": True, **said})

        def _box(self, rest: str, head: bool, query: dict[str, list[str]]) -> None:
            if not served.owner():
                return self._json(404, {"error": "a share bundle has no boxes"})
            from ..core import box_sites  # noqa: PLC0415

            track, _, sub = rest.partition("/")
            track = unquote(track)
            # PEP 0028 §12: the box, how it builds and what is built, from tree.json's kept view (one stat of the tree
            # file), never a read of the tree, the box's git files or the cache folder per file of its page
            entry = served.tree().track(track)
            folder = Path(entry["folder"]) if entry else None
            if folder is None or not folder.is_dir():
                return self._json(404, {"error": f"no box {track!r} in the tree"})
            parts = [unquote(p) for p in sub.split("/")]
            # WHY refuse rather than normalise: a dotted segment is either a climb out or a hidden file (.git, .env)
            if any(p.startswith(".") or "/" in p or "\\" in p or "\x00" in p for p in parts if p):
                return self._json(404, {"error": "no such file"})
            rel = [p for p in parts if p]
            if box_overview_stage.QUERY in query:
                return self._box_early(track, folder, sub, query[box_overview_stage.QUERY], head)
            if rel in (["data", "repo-files.json"], ["data", "repo-file.json"]):
                return self._box_repository(folder, rel[-1] == "repo-files.json", query)
            if rel == ["data", "live-work.json"]:
                from ..core.boxes import TreeError

                served.arriving(read=True)
                try:
                    work = box_work.snapshot(config.vt_home, folder, track, observations.get(track))
                except TreeError as exc:
                    return self._json(exc.status, {"error": str(exc)})
                return self._json(200, work)
            if len(rel) == 4 and rel[:3] == ["data", "local", "transcripts"] and rel[3].endswith(".json"):
                # The track's earlier chats for the box viewer's transcript reader (core/box_chats.py). WHY ahead of the
                # build's files: the build only knows the box's committed manifest; Vibe Tracks knows every chat.
                from ..core import box_chats  # noqa: PLC0415

                ref = query.get("ref", [""])[0]
                if not box_chats.REF.fullmatch(ref):
                    ref = box_sites.head(folder) or ""
                observation = observations.get(track)
                name = rel[3][:-len(".json")]
                answer = (box_chats.index(folder, ref, observation) if name == "index"
                          else box_chats.part(folder, ref, observation, name))
                if answer is None:
                    return self._json(404, {"error": "no such transcript"})
                return self._json(200, answer)
            build = entry.get("site_build") or {}
            how = build.get("kind") or box_sites.kind(folder)
            if not rel or sub.endswith("/"):
                files = rel + ["index.html"]
            else:
                files = rel
            opened = None
            if how == "package":
                sites = box_sites.root(config.vt_home)
                selection = query.get("__vt_default", [""])[0]
                implicit = not rel and selection == "1"
                if sub == box_sites.DASHBOARD and box_sites.CACHE_KEY.fullmatch(selection):
                    # The redirect describes this exact built document. If it retired meanwhile, resolve again.
                    base = box_sites.served_dir(folder, sites)
                    if base is not None and base.name == selection:
                        opened = _open_in(base.parent, base.name, files, keep=True)
                    if opened is None:
                        location = f"/box/{quote(track, safe='')}/?__vt_default=1"
                        return self._send(307, b"", {"Location": location}, head)
                elif not implicit and build.get("phase") == "built" and build.get("cache_key"):
                    # HEAD is what is built, as the view last saw it (a second at most): its build, at once
                    opened = _open_in(box_sites.box_dir(sites, folder), build["cache_key"], files, keep=True)
                if opened is None:
                    # PEP 0028: what blackbox build made of the box's HEAD, from Vibe Tracks' cache (never the box);
                    # the build starts here when HEAD is not built yet (§9: at once), and the older build is served
                    # meanwhile
                    now = box_sites.ensure(folder, sites, opened=True)
                    base = box_sites.served_dir(folder, sites)
                    if base is None:
                        if implicit and (early := box_sites.opening_overview(folder, sites)) is not None:
                            return self._send(307, b"", {**early.headers, "Location":
                                f"/box/{quote(track, safe='')}/{box_sites.DASHBOARD}?{box_overview_stage.QUERY}={early.token}"}, head)
                        if rel and rel != ["index.html"]:
                            return self._json(404, {"error": f"{track}'s site is not built yet"})
                        if now.get("phase") == "failed":
                            return self._readme(track, folder, head, why=f"Its site did not build ({now.get('error')}), "
                                                                           "so this is its README.")
                        return self._building(track, folder, now, head)
                    if implicit and box_sites.default_page_of(base):
                        # WHY ask the built site: publication can beat the sidebar's next catalog read. Only a bare
                        # track open asks for this lookup. A direct or explicitly selected landing still owns `/box/id/`.
                        dashboard = _open_in(base.parent, base.name, ["dashboard", "index.html"], keep=True)
                        if dashboard is not None:
                            os.close(dashboard[0])
                            stamp = urlencode({"__vt_default": base.name})
                            location = f"/box/{quote(track, safe='')}/{box_sites.DASHBOARD}?{stamp}"
                            return self._send(307, b"", {"Location": location}, head)
                    opened = _open_in(base.parent, base.name, files, keep=True)
            else:
                built = how == "files"
                if not rel and not built:
                    return self._readme(track, folder, head)
                opened = _open_in(folder, "site", files) if built else _open_in(folder, "", files)
            if opened is None:
                return self._json(404, {"error": "no such file"})
            fd, target = opened
            with os.fdopen(fd, "rb") as handle:
                info = os.fstat(handle.fileno())
                if not stat.S_ISREG(info.st_mode):
                    return self._json(404, {"error": "not a regular file"})
                body = handle.read()
            etag = f'"{info.st_size:x}-{info.st_mtime_ns:x}"'
            headers = {"Content-Type": _box_type(target), "ETag": etag, "Cache-Control": "no-cache"}
            if (self.headers.get("If-None-Match") or "") == etag:
                return self._send(304, b"", {**headers, "Content-Length": "0"}, True)
            return self._send(200, body, headers, head)

        def _box_repository(self, folder: Path, listing: bool, query: dict[str, list[str]]) -> None:
            from ..core import box_sites
            from ..vendor.blackbox_agent import workspace_files

            if self.headers.get("Sec-Fetch-Site") == "cross-site":
                return self._json(403, {"error": "Open the repository browser in the local workspace."})
            site = box_sites.served_dir(folder, box_sites.root(config.vt_home))
            if site is None:
                return self._json(404, {"error": "No committed dashboard snapshot is available yet."})
            ref = box_sites.build_ref(site)
            # WHY pin to the served revision: a track may be rendering its last good build while HEAD is rebuilding.
            if query.get("ref", [ref] if listing else []) != [ref]:
                return self._json(409, {"error": "The dashboard snapshot changed. Reload the workspace to browse it."})
            paths = query.get("path", [])
            try:
                if listing:
                    result = workspace_files.manifest(folder, ref)
                elif len(paths) == 1:
                    result = workspace_files.preview(folder, ref, paths[0])
                else:
                    return self._json(404, {"error": "Choose one committed file."})
            except workspace_files.WorkspaceFileNotFound:
                return self._json(404, {"error": "That file is unavailable in this commit."})
            except workspace_files.WorkspaceFilesError:
                return self._json(503, {"error": "The repository snapshot could not be read."})
            body = json.dumps(result, ensure_ascii=False).encode("utf-8")
            return self._send(200, body, {"Content-Type": "application/json; charset=utf-8",
                                          "Cross-Origin-Resource-Policy": "same-origin"})

        def _box_early(self, track: str, folder: Path, sub: str, tokens: list[str], head: bool) -> None:
            from ..core import box_sites

            denied = {"Cache-Control": "no-store"}
            page = sub == box_sites.DASHBOARD
            if (len(tokens) != 1 or not box_overview_stage.TOKEN.fullmatch(tokens[0])
                    or not (page or sub in box_overview_stage.FILES) or box_sites.kind(folder) != "package"):
                return self._send(404, b"", denied, head)
            token = tokens[0]
            sites = box_sites.root(config.vt_home)
            attempt = box_sites.opening_overview(folder, sites, token=token)
            if attempt is None:
                if page:
                    return self._send(307, b"", {**denied, "Location": f"/box/{quote(track, safe='')}/?__vt_default=1"}, head)
                return self._send(404, b"", denied, head)
            if page:
                runtime = box_overview_stage.runtime()
                assert runtime is not None
                root = f"/box/{quote(track, safe='')}/"
                stock = f"{box_overview_stage.RUNTIME}{runtime[1]}/"
                query = f"?{box_overview_stage.QUERY}={attempt.token}"
                html = f'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Overview</title>
<style>html,body{{margin:0;background:var(--bb-bg,#fff);color:var(--bb-fg,#18181b)}}
body{{-webkit-font-smoothing:antialiased;font-family:var(--bb-font,system-ui,sans-serif)}}
main[data-view]{{min-width:0;min-height:60vh}}[role=status]{{display:block;padding:8px 16px;font-size:13px}}</style>
<script>window.__dash={{ready:false,page:null,errors:[]}}</script>
</head><body data-vt-early-overview="{attempt.token}" data-vt-early-ref="{attempt.ref}"
data-vt-early-pending="{attempt.pending}" data-vt-early-runtime="{stock}"
data-vt-early-nav="{root}nav.json{query}" data-state="{root}data/state.json{query}">
<div data-vt-early-nav-placeholder></div><span role="status">Preparing other views…</span>
<main data-view></main><script type="module" src="/static/early-overview.js"></script></body></html>'''
                return self._send(200, html.encode(), {**attempt.headers, "Content-Type": _box_type("index.html")}, head)
            artifact = box_overview_stage.content(attempt, sub)
            if artifact is None:
                # WHY invalidate the provisional generation on a read failure. A reload must fall back to the stock build.
                box_overview_stage.retire(attempt)
                return self._send(404, b"", denied, head)
            if box_sites.opening_overview(folder, sites, token=token) != attempt:
                return self._send(404, b"", denied, head)
            return self._send(200, artifact, {**attempt.headers, "Content-Type": _box_type(sub)}, head)

        def _box_work(self, payload: dict) -> None:
            from ..core.boxes import TreeError

            if not served.owner() or not served.capabilities().get("edit"):
                return self._json(403, {"error": "This bundle cannot change idea ownership"})
            track = payload.get("track")
            if not isinstance(track, str):
                return self._json(400, {"error": "Name the track"})
            entry = served.tree().track(track)
            if entry is None:
                return self._json(404, {"error": "The track is no longer in the local tree"})
            try:
                said = box_work.change(config.vt_home, Path(entry["folder"]), track, payload.get("action"),
                                       payload.get("idea"), owner=payload.get("owner"), rev=payload.get("ref"),
                                       observation=observations.get(track))
            except TreeError as exc:
                return self._json(exc.status, {"error": str(exc)})
            except OSError as exc:
                return self._json(503, {"error": f"Could not save idea ownership: {exc}"})
            return self._json(200, said)

        def _readme(self, track: str, folder: Path, head: bool, why: str | None = None) -> None:
            """A box with no built site: its README, rendered by the page's own vendored marked + DOMPurify (PEP 0006),
            with the box's folder as the base so its relative images resolve here. ``why``: a line above it saying why
            the box's own site is not shown (PEP 0028: its build failed)."""

            try:
                text = (folder / "README.md").read_text(encoding="utf-8", errors="replace")
            except OSError:
                text = f"# {folder.name}\n\nThis box has no README.md and no built site/.\n"
            body = _readme_page(track, folder.name, text, why).encode("utf-8")
            return self._send(200, body, {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-cache"}, head)

        def _building(self, track: str, folder: Path, now: dict, head: bool) -> None:
            """PEP 0028: a package box before its first build is in: one line saying so. The page's tree.json read moves
            ``site_version`` when the build lands, and the frame is replaced in place (PEP 0024 §5)."""

            from html import escape  # noqa: PLC0415

            sha = str(now.get("head") or "")[:7]
            body = (f'<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><title>{escape(folder.name)}</title>'
                    '<style>:root{color-scheme:light dark}body{margin:0;font:15px/1.6 "Anthropic Sans",system-ui,'
                    'sans-serif}main{max-width:860px;margin:0 auto;padding:32px 28px}p{opacity:.7}</style></head>'
                    f'<body><main data-box-building="{escape(track)}"><p>Building its site at <code>{escape(sha)}</code> '
                    'with blackbox_agent\'s <code>blackbox build</code>, as its own Pages workflow does.</p></main>'
                    '</body></html>\n').encode("utf-8")
            return self._send(200, body, {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-cache"}, head)

        def _tree_write(self, payload: dict) -> None:
            if not served.owner():
                return self._json(403, {"error": "act/tree is available on the owner's page only"})
            if not served.capabilities().get("edit"):
                return self._json(403, {"error": "this bundle grants no 'edit': act/tree is not available here"})
            from ..core import boxes  # noqa: PLC0415

            try:
                # PEP 0027: a pause or resume is signed by vt serve (the person, via page), as every page record is;
                # the body cannot carry a ``by`` (act/tree refuses the field)
                pausing = isinstance(payload, dict) and payload.get("op") in ("pause", "resume")
                by = act.stamp(config, served.session_names, via="page") if pausing else None
                said = boxes.act(config.vt_home, payload, by=by)
            except act.ActError as error:
                return self._json(error.status, {"error": str(error)})
            except boxes.TreeError as error:
                return self._json(error.status, {"error": str(error)})
            return self._json(202, {"ok": True, **said})

        def _frame(self, name: str, data: Any) -> None:
            self.wfile.write(f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode("utf-8"))
            self.wfile.flush()

        def _static(self, name: str, head: bool) -> None:
            path = _static_files().get(name)
            if path is None or path.suffix not in STATIC_TYPES or name == "index.html":
                return self._json(404, {"error": f"no page file {name!r}"})
            body = path.read_bytes()
            if name == "box-frame.html" and stock is not None and served.owner():
                body = body.replace(b"</head>", stock.advertisement + b"</head>", 1)
            if name == "tokens.css":
                # WHY the home's own filter: a face this machine lacks is not declared, so the page never asks for it
                from ..home import api  # noqa: PLC0415 - the font lookup stays where it is, as for /font/
                body = api._declared_fonts(body.decode("utf-8")).encode("utf-8")
            cache = "max-age=86400" if name.startswith("vendor/") else "no-cache"
            self._send(200, body, {"Content-Type": STATIC_TYPES[path.suffix], "Cache-Control": cache}, head)

        def _mount(self, answer: tuple[int, dict[str, str], Iterable[bytes]], head: bool) -> None:
            status, headers, chunks = answer
            try:
                body = b"".join(chunks)
            finally:
                close = getattr(chunks, "close", None)
                if callable(close):
                    close()
            headers = {k: v for k, v in dict(headers or {}).items() if k.lower() != "content-length"}
            self._send(int(status), body, headers, head)

        def _ref(self, find, head: bool, bundle: bool = False) -> None:
            try:
                found = find()
            except refs.Refused as error:
                return self._json(error.status, {"error": str(error)})
            except Exception as error:  # noqa: BLE001 - f/local reads the notes per request; say why, never drop the line
                return self._json(500, {"error": f"vt serve could not map this ref: {type(error).__name__}: {error}"})
            try:
                fd = open_no_symlinks(str(found.path))
            except UnsafePath:
                return self._json(404, {"error": "no such file"})
            except OSError as error:
                return self._json(404, {"error": f"the file could not be opened: {error.strerror}"})
            with os.fdopen(fd, "rb") as handle:
                info = os.fstat(handle.fileno())
                if not stat.S_ISREG(info.st_mode):
                    return self._json(404, {"error": "not a regular file"})
                etag = f'"{info.st_size:x}-{info.st_mtime_ns:x}"'
                headers = {"Content-Type": found.content_type, "ETag": etag, "Accept-Ranges": "bytes",
                           # WHY no-cache and an ETag: the page polls bundle.json every 10 s; an unchanged state.json
                           # or track file revalidates as a 304 and is never re-read
                           "Cache-Control": "no-cache"}
                if found.active:
                    headers["Content-Security-Policy"] = "sandbox allow-scripts"
                if (self.headers.get("If-None-Match") or "") == etag:
                    return self._send(304, b"", {**headers, "Content-Length": "0"}, True)
                size = info.st_size
                wanted = parse_range(self.headers.get("Range"), size)
                if wanted == "unsatisfiable":
                    return self._send(416, b"", {**headers, "Content-Range": f"bytes */{size}", "Content-Length": "0"})
                start, end = (0, size - 1) if wanted is None else wanted
                length = max(0, end - start + 1)
                status = 200 if wanted is None else 206
                extra = {"Content-Length": str(length)}
                if status == 206:
                    extra["Content-Range"] = f"bytes {start}-{end}/{size}"
                self.send_response(status)
                for key, value in {**headers, **extra}.items():
                    self.send_header(key, value)
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                self.end_headers()
                if head or self.command == "HEAD" or not length:
                    return
                try:
                    handle.seek(start)
                    remaining = length
                    while remaining > 0:
                        chunk = handle.read(min(CHUNK, remaining))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        remaining -= len(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        # ---------------------------------------------------------------- the Stable / Preview chip
        def _sps(self) -> None:
            """``/__sps/*`` while the runtime runs this server as Preview or a lane (release_channels.py), else 404.
            WHY after the Host check and apart from act/*: it is the runtime's API, guarded by the runtime's own Origin
            and Content-Type check (CONTRACT §5); this launch's token and the bundle's capabilities never apply to it."""

            script = release_channels.runtime(served.port)
            if script is None:
                return self._json(404, {"error": "not running under stable-preview-switcher"})
            if urlsplit(self.path).path == release_channels.CHIP_PATH and self.command in ("GET", "HEAD"):
                try:
                    bundle = release_channels.chip_bundle(script).read_bytes()
                except OSError:
                    return self._json(404, {"error": "the runtime has no chip bundle"})
                return self._send(200, bundle, {"Content-Type": "text/javascript", "Cache-Control": "no-cache"})
            if self.headers.get("Transfer-Encoding"):
                return self._json(411, {"error": "send a Content-Length, not a Transfer-Encoding"}, close=True)
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                return self._json(400, {"error": "Content-Length is not a number"}, close=True)
            if length < 0 or length > MAX_BODY:
                return self._json(413, {"error": f"the body must be 0-{MAX_BODY} bytes"}, close=True)
            self._body_read = True
            body = self.rfile.read(length) if length else b""
            status, payload = release_channels.api(script, self.command, self.path, self.headers, body)
            return self._json(status, payload)

        # ---------------------------------------------------------------- POST
        def _refuse_write(self) -> None:
            self._json(405, {"error": f"{self.command} is not supported: vt serve's writes are POST /act/<verb>"},
                       close=True)

        do_PUT = do_PATCH = do_DELETE = _refuse_write

        def do_POST(self) -> None:
            if not self._host_ok():
                return
            path = urlsplit(self.path).path
            if release_channels.is_sps_path(path):
                return self._sps()
            match = re.fullmatch(r"/act/([a-z]+)", path)
            if match is None or match.group(1) not in (*act.VERBS, SIGNIN, ATTACH, TREE, BOX_FEEDBACK, BOX_WORK):
                return self._json(404, {"error": f"no write at {path!r}: the writes are POST /act/<"
                                                 f"{'|'.join((*act.VERBS, SIGNIN, ATTACH, TREE, BOX_FEEDBACK, BOX_WORK))}>"}, close=True)
            verb = match.group(1)
            origin = self.headers.get("Origin")
            if origin not in served.origins():
                return self._json(403, {"error": f"act/{verb} is accepted only from this page's own origin, not "
                                                 f"{origin or 'a request with no Origin'}"}, close=True)
            sent = self.headers.get(TOKEN_HEADER) or ""
            if not hmac.compare_digest(sent.encode("utf-8"), served.token.encode("utf-8")):
                return self._json(403, {"error": f"act/{verb} needs this launch's token ({TOKEN_HEADER}); reload "
                                                 "the page"}, close=True)
            if verb == ATTACH:
                return self._attach()
            payload, failure = self._body()
            if failure is not None:
                return self._json(failure[0], {"error": failure[1]}, close=True)
            if verb == SIGNIN:
                return self._signin()
            if verb == TREE:
                return self._tree_write(payload)
            if verb == BOX_FEEDBACK:
                return self._box_feedback(payload)
            if verb == BOX_WORK:
                return self._box_work(payload)
            cap = act.capability_for(verb, payload)
            if not served.capabilities().get(cap):
                return self._json(403, {"error": f"this bundle grants no {cap!r}: act/{verb} is not available here"})
            state = served.read_json("state.json") or {}
            try:
                if verb == "rerun":
                    return self._json(202, act.rerun(config, payload, state))
                if verb == "stop":
                    return self._json(202, act.stop(payload, state))
                if verb == "base":
                    return self._json(202, act.write_base(config, payload, state))
                if verb == "property":
                    return self._json(202, act.write_property(config, payload))
                if verb == "release":
                    said = act.write_release(config, payload, act.stamp(config, served.session_names, via="page"))
                    if served.hub is not None:      # the served bundle's releases moved: the page reads it now, not at the next pass
                        served.hub.check()
                    return self._json(202, said)
                if verb == "note":
                    return self._json(202, act.write_note(config, payload, state, act.stamp(config, served.session_names, via="page")))
                if verb == "feedback":
                    # PEP 0023: a row is a note, so this write is the file; a producer's row falls through to its override record
                    by = act.stamp(config, served.session_names, via="page")
                    wrote = act.write_feedback(config, payload, state, by)
                    if wrote is not None:
                        return self._json(202, wrote)
                track = payload.get("track") if isinstance(payload.get("track"), str) else ""
                track_doc = served.read_json(f"tracks/{track}.json") if act.TRACK_ID.match(track or "") else None
                by = act.stamp(config, served.session_names, via="page")
                said = act.build_records(config, verb, payload, state, track_doc, by)
                for record in said:
                    act.write_spool(config.spool, record)
            except act.ActError as error:
                return self._json(error.status, {"error": str(error), **error.extra})
            record = said[0]
            # PEP 0018: a feedback record names its row, so the page can show it before the next bundle carries it;
            # PEP 0020: the same for a spec item and a declared candidate
            row = {"issue": record["target"]["id"]} if record["type"] == "feedback" else \
                {"item": record["target"]["id"]} if record["type"] in ("spec", "iteration") else {}
            return self._json(202, {"ok": True, "record": record["id"], "type": record["type"], "track": record["track"],
                                    "by": record["by"], **row})

        def _attach(self) -> None:
            """``act/attach`` (PEP 0020): one image or video, stored once in the track's space. WHY not act/feedback: a
            record is small and JSON, and a screen recording is neither; the record names the file this answers with."""

            cap = "edit"
            if not served.capabilities().get(cap):
                return self._json(403, {"error": f"this bundle grants no {cap!r}: act/attach is not available here"})
            track = (parse_qs(urlsplit(self.path).query).get("track") or [""])[0]
            state = served.read_json("state.json") or {}
            raw = self.headers.get("Content-Length")
            try:
                length = int(raw) if raw is not None else -1
            except ValueError:
                length = -1
            if self.headers.get("Transfer-Encoding") or length < 0:
                return self._json(411, {"error": "send a Content-Length"}, close=True)
            if length > attachments.MAX_BYTES:
                return self._json(413, {"error": f"an attachment is at most {attachments.MAX_BYTES // (1024 * 1024)} MB"},
                                  close=True)
            try:
                # PEP 0023: one attachments folder, beside the notes
                root = act.notes_folder(config, state, track).parent
                self._body_read = True
                name, size = attachments.store(root, _Limited(self.rfile, length))
            except act.ActError as error:
                return self._json(error.status, {"error": str(error)}, close=True)
            except attachments.Refused as error:
                return self._json(415, {"error": str(error)}, close=True)
            view = act.attachment_view(root, name, act.notes_paths(config)[1])
            return self._json(201, {"ok": True, **view, "size": size})

        def _signin(self) -> None:
            """``act/signin``: the device flow, started here and finished by a background thread (core/sync.py)."""

            if not served.owner():
                # WHY not a capability: sign-in is not a record the page writes; it is the owner's page, or nothing
                return self._json(403, {"error": "act/signin is available on the owner's page only"})
            from ..core import sync  # noqa: PLC0415
            try:
                return self._json(202, sync.start_signin())
            except sync.AlreadySignedIn as error:
                return self._json(409, {"error": str(error)})
            except sync.SyncError as error:
                return self._json(502, {"error": str(error)})

        def _body(self) -> tuple[dict, None] | tuple[None, tuple[int, str]]:
            raw = self.headers.get("Content-Length")
            try:
                length = int(raw) if raw is not None else 0
            except ValueError:
                return None, (400, "Content-Length is not a number")
            if length < 0 or length > MAX_BODY:
                return None, (413, f"the body must be 0-{MAX_BODY} bytes")
            self._body_read = True
            body = self.rfile.read(length) if length else b""
            kind = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if kind != "application/json":
                return None, (415, "Content-Type must be application/json")
            try:
                payload = json.loads(body.decode("utf-8"))
            except (UnicodeDecodeError, ValueError) as error:
                return None, (400, f"the body is not JSON: {error}")
            if not isinstance(payload, dict):
                return None, (400, "the body must be a JSON object")
            return payload, None

    return Handler


def _processes(served: Served, query: Mapping[str, list[str]]) -> list[dict[str, Any]]:
    """The registry's records as the panel reads them; ``cancel`` names act/stop (absent without the stop capability)."""

    from ..home.processes import shape  # noqa: PLC0415
    from ..spec import registry  # noqa: PLC0415

    track = ((query.get("track") or [""])[0] or "").strip() or None
    can_stop = served.capabilities()["stop"]
    out = []
    for record in registry.records(track):
        row = shape(record)
        cancel = row.get("cancel")
        row["cancel"] = ({"route": "act/stop", "body": {"track": row.get("track"), "process": row.get("id")}}
                         if can_stop and cancel else None)
        out.append(row)
    return out


def _spec_live(served: Served, subpath: str, query: Mapping[str, list[str]], headers: Mapping[str, str]):
    """A running suite's log, results and artifacts (the panel's Output and Test results), read through the track's
    own vibe-spec found from the bundle's state, never a path from the request.

    WHY here and not spec/api.handle: that one finds notes in the old workspace registry; a 0011 note lives in a
    space. Lane D's spec rework (vibe-spec.repo) replaces ``read_spec`` below and nothing else."""

    from ..spec import api as spec_api  # noqa: PLC0415
    from ..spec.config import SpecError, read_spec  # noqa: PLC0415

    def answer(status: int, payload: Any):
        body = json.dumps(payload).encode("utf-8")
        return status, {"Content-Type": "application/json; charset=utf-8"}, [body]

    track = ((query.get("track") or [""])[0] or "").strip()
    state = served.read_json("state.json") or {}
    summary = next((t for t in state.get("tracks") or [] if isinstance(t, dict) and t.get("id") == track), None)
    if summary is None:
        return answer(404, {"error": f"no track {track!r} in this bundle"})
    note = served.config.note_path(str(summary.get("space")), track)
    try:
        spec = read_spec(note, track) if note is not None and note.is_file() else None
    except SpecError as error:
        return answer(422, {"error": str(error)})
    if spec is None:
        return answer(404, {"error": f"track {track!r} declares no vibe-spec"})
    one = lambda name: ((query.get(name) or [""])[0] or "").strip()  # noqa: E731
    if subpath == "/artifact":
        return spec_api.artifact(spec, one("path"), headers)
    if subpath == "/log" and one("run") and not one("process"):
        # one suite run's log, only a run the track's own results table lists
        from ..spec.tree import read_jsonl  # noqa: PLC0415
        row = next((r for r in read_jsonl(spec.out / "runs_table.jsonl") if r.get("run_id") == one("run")), None)
        if row is None or not isinstance(row.get("log"), str):
            return answer(404, {"error": f"no run {one('run')!r} in track {track!r}"})
        path = (spec.out / row["log"]).resolve()
        if not path.is_relative_to(spec.out.resolve()) or not path.is_file():
            return answer(404, {"error": "the log is missing"})
        return spec_api._log_answer(path, one("offset"))  # noqa: SLF001
    record = spec_api._process_of(spec, one("process"))  # noqa: SLF001 - the one registry lookup, track-checked
    if record is None:
        return answer(404, {"error": f"no process {one('process')!r} of track {track!r}"})
    if subpath == "/results":
        return answer(200, spec_api.results(spec, record))
    relative = record.get("log")
    if not isinstance(relative, str):
        return answer(404, {"error": "that process has no log"})
    path = (spec.out.parent / relative).resolve()
    if not path.is_relative_to(spec.out.resolve()) or not path.is_file():
        return answer(404, {"error": "the log is missing"})
    return spec_api._log_answer(path, one("offset"))  # noqa: SLF001


def tick_target() -> Path:
    """Where the tick's state step writes the bundle: ``<vt home>/bundle``, vt home as core resolves it."""

    from ..core import config as cfg  # noqa: PLC0415

    return cfg.local_dir() / "bundle"


def _same(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def serve(config: ServeConfig, port: int, *, host: str = "127.0.0.1", session_names: list[tuple[str, str]] | None = None,
          cleared: list[str] | None = None, token: str | None = None, tick: bool | None = None,
          echo: Any = None) -> tuple[ThreadingHTTPServer, Served]:
    """The server (not yet serving) and what it serves. ``tick``: True starts the tick thread, False never does, None
    (the default) starts it only when this launch serves the owner bundle the tick writes, ``<vt home>/bundle``."""

    if host not in ("127.0.0.1", "::1", "localhost"):
        raise SystemExit(f"refusing to bind {host}: vt serve is loopback only")
    served = Served(config, port, session_names, cleared, token)
    server = Server((host, port), make_handler(served))
    server.served = served
    served.hub = server.hub = live.Hub(config.bundle).start()
    if port == 0:
        served.port = server.server_address[1]
    target = tick_target()
    owner_bundle = _same(config.bundle, target)
    served.ticks_this_bundle = served.owner_bundle = owner_bundle
    if tick is None:
        tick = owner_bundle
        served.tick_off = "off: this launch serves a bundle the tick does not write (--tick starts it)" \
            if not owner_bundle else "off"
    else:
        served.tick_off = "off (--no-tick)"
    if tick:
        if not owner_bundle and echo is not None:
            echo(f"[vt serve] note: the tick writes {target}; this launch serves {config.bundle}")
        served.ticker = server.ticker = Ticker(echo=echo, after=served.hub.check, demand=served.reader).start()
        served.watcher = server.watcher = live.Watcher(served.ticker.wake, person=served.ticker.person).start()
        served.notes_watcher = server.notes_watcher = _notes_watcher(config, served)
    threading.Thread(target=prebuild_at_start, args=(config, served), name="vt-box-prebuild", daemon=True).start()
    return server, served


def _notes_watcher(config: ServeConfig, served: Served) -> live.NotesWatch:
    """PEP 0023: a saved feedback note reaches the page in about a second: this patches the bundle with the notes that moved, at once, and the
    full pass it wakes computes the rest (a pass takes seconds on a real machine)."""

    from ..core import config as core_config, feedback_notes, service, state  # noqa: PLC0415

    # WHY once, here: building a context stats hundreds of files, and each stat waits on the pass running beside it: seconds per save
    ctx = state.context_of(core_config.read_config(), datetime.now(timezone.utc))
    ref = feedback_notes.ref_maker({s.name: s.path for s in ctx.spaces}, state.local_key)
    zone = state.zone(ctx.tz) or timezone.utc

    def moved(paths: list[str]) -> None:
        service.remember_notes(paths)
        if feedback_notes.patch_bundle(tick_target(), paths, ctx.vault, zone, ref):
            served.hub.check()
        served.ticker.person.set()      # a saved note is a person's: computed even with no page open
        served.ticker.wake.set()
    # WHY noted (2026-10-31): the feedback folder is read once at start, so a change to [feedback] folder needs a restart
    folders = list(feedback_notes.folders(config.feedback_folder, {n: e.path for n, e in config.spaces.items()}))
    return live.NotesWatch(folders, moved).start()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vt serve", description="Serve the owner bundle and its page on loopback.")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--bundle", help="the bundle folder (default: <vt home>/bundle)")
    parser.add_argument("--space", action="append", default=[], metavar="NAME=PATH",
                        help="a space this machine writes (default: config.toml's [spaces])")
    parser.add_argument("--person", help="the person clicks are stamped as (default: config.toml's person)")
    parser.add_argument("--host-id", help="this machine's id (default: ~/.folder-sync/host.json)")
    parser.add_argument("--spool", help="where act/* records go (default: <vt home>/spool)")
    parser.add_argument("--home-space", help="the home space (default: config.toml's home): its shares may name any "
                                             "space's tracks")
    parser.add_argument("--clear-env", action="append", default=[], metavar="NAME",
                        help="another session variable to clear at start (the adapters' own are found as vt ingest "
                             "finds them: on PATH, then the ones bundled with this checkout)")
    parser.add_argument("--as", dest="as_share", metavar="SHARE",
                        help="serve this share's export (<id> or <space>/<id>), built locally and never synced")
    parser.add_argument("--now", help=argparse.SUPPRESS)       # with --as: compute as of this time (tests, replays)
    ticking = parser.add_mutually_exclusive_group()
    ticking.add_argument("--tick", dest="tick", action="store_const", const=True, default=None,
                         help="keep <vt home>/bundle current (ingest, apply, state, sync) even with a custom --bundle")
    ticking.add_argument("--no-tick", dest="tick", action="store_const", const=False,
                         help="only serve: no ingest, apply, state or sync while open (on by default for the owner bundle)")
    return parser


def preview_bundle(config: ServeConfig, name: str, now: str | None = None) -> Path:
    """``--as``: the share's export built into ``<vt home>/preview/<space>-<id>/`` by vt export's own code.

    WHY not ``<space>/exports/<id>/``: writing there is publishing it (folder-sync uploads it); the preview is what you
    look at before that."""

    from ..core import export  # noqa: PLC0415 - only --as computes; vt serve itself reads a bundle

    ctx = export.context(config.vt_home / "config.toml", now, config.host)
    if ctx.host is None:
        raise SystemExit("vt serve --as: no machine id (~/.folder-sync/host.json); run vt init")
    shares, _problems = export.load_shares(ctx)
    try:
        share = export.find_share(shares, name)
    except export.ExportError as error:
        raise SystemExit(f"vt serve --as: {error}") from error
    out = config.vt_home / "preview" / f"{share.space}-{share.id}"
    _share, result = export.preview(ctx, share.key, out)
    if result["status"] != "done":
        lines = [f"vt serve --as {share.key}: the leak scan refused this export, so it is not served:"]
        lines += [f"  {f['file']}: {f['kind']}: {f['what'][:120]}" for f in result["findings"]]
        raise SystemExit("\n".join(lines))
    for note in result.get("notes") or []:
        print(f"[vt serve] note: {note}", flush=True)
    return out


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        config = load(bundle=args.bundle, spool=args.spool, spaces=args.space or None, person=args.person,
                      host=args.host_id, home_space=args.home_space)
    except ConfigError as error:
        raise SystemExit(f"vt serve: {error}") from error
    # WHY first, before anything else runs: a page started from an agent session must stamp clicks as the person
    # (PEP 0011 §2.5), and a suite it starts must not inherit the session's identity either.
    names = act.session_env_names()
    names += [("env", name) for name in args.clear_env if act.ENV_NAME.match(name)]
    cleared = act.clear_session_env(names)
    # WHY leave the folder it was started in (its config is read, every path in it absolute): a process that is (or
    # was) vt serve must not pin a folder someone may delete. Under a Windows venv the caller holds a launcher and vt
    # serve is the real interpreter below it, alive ~0.4 s after the launcher is killed (vibetracks-dev run
    # 45698376148): started in a test's temp folder, it held that folder past the cleanup (WinError 32). What used to
    # default to the working directory reads config.launch_cwd(). tests/test_child_cwd.py
    os.environ.setdefault("VT_LAUNCH_CWD", os.getcwd())
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    tick = args.tick
    if args.as_share:
        if args.bundle:
            raise SystemExit("vt serve: --as builds its own bundle; leave out --bundle")
        if tick:
            raise SystemExit("vt serve: --as shows a share's export as its audience sees it; it never ticks")
        # WHY no tick: the preview is a fixed export built once, and its audience has no capability to change anything
        tick = False
        config.bundle = preview_bundle(config, args.as_share, args.now)
        print(f"[vt serve] as {args.as_share}: its export, built into {config.bundle} (local, never synced)", flush=True)

    def echo(text: str) -> None:
        print(text, flush=True)

    server, served = serve(config, args.port, session_names=names, cleared=cleared, tick=tick, echo=echo)
    if args.as_share:
        served.tick_off = "off: --as serves a share's export"

    def _stop(*_: Any) -> None:
        # WHY the stop first: the pass in flight sees it and the loop returns; server_close then joins it (<= 15 s)
        if served.ticker is not None:
            served.ticker.stop.set()
            served.ticker.wake.set()
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, _stop)
    audience = (served.bundle().get("audience") or {}).get("kind") or "no bundle yet"
    ticking = ("ticking: ingest, apply, state every 10 s and as soon as a file it reads changes, sync every 30 s"
               if served.ticker is not None else f"tick {served.tick_off}")
    print(f"[vt serve] {config.bundle} ({audience}) on http://127.0.0.1:{served.port}/ · {ticking}"
          f"{' · cleared ' + ', '.join(cleared) if cleared else ''}", flush=True)
    try:
        server.serve_forever()
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
