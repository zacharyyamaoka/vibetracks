"""``GET /tree.json`` without the per-box work on every read (PEP 0028 §10): a child process looks at every box's files,
and vt serve recomputes a box's facts only when the child says one of them moved.

Two parts:

- :class:`BoxWatch`, a process of its own (stdlib, ``-S``, no module of ours), given the tree's box folders and their
  cache folders on stdin. Every ``LOOK_S`` it takes each box's signature: the size and time of every file the box's
  facts read (README.md, status.json, the other required files, site/index.html, site/dashboard/index.html,
  site/data/state.json, ideas.md, .git/config), every ``*.md`` in agents/ and feedback/, every workflow in
  .github/workflows/, HEAD and the ref and packed-refs it names (the box's git files, never a process), and the box's
  cache folder and its build.json; and it prints the folders whose signature moved, then ``=<generation>`` once a look
  of the newest list is done. WHY a process (the same reason as live.NotesWatch, measured there): each ``stat`` in vt
  serve's own process gives up the GIL to the tick's pass running beside it, which keeps it for 5 ms, and a read of the
  tree stats ~15 files per box. With 24 boxes a 304 took 0.3-2.6 s under the tick (measured on Zach's Preview,
  2026-11-25), and every other request, the box page's own ~95 files included, waited behind it.
- :class:`TreeView`, the view ``/tree.json`` answers with. A read stats the tree file once; when it, the boxes the child
  reported, and this process's own builds (``box_sites.epochs``) are all as they were, the last view is the answer (a
  304 when the page has it) and nothing is recomputed. Otherwise the boxes that moved are read again and the rest come
  from ``boxes.facts``' cache as the child last saw them. With no child (it could not start, or it died), every read
  computes the view as before: exact, only slower.

A box's change reaches ``/tree.json`` within ``LOOK_S`` of the write (the page asks every second); a tree edit, at
once; a note filed by act/boxfeedback, at once.

PEP 0032: the same thread looks for boxes the tree does not list (``boxes.discover``) every ``boxes.DISCOVER_EVERY_S``,
at start first. A launch that ticks (``discover="add"``) lists, at the top level, every box that appeared since its
first look on this machine, and the new view queues their builds like any other; what was already there, unlisted, at
that first look is drawn as ``found`` (Home's "N boxes found on this machine · Add all"), never listed unasked. A launch
that does not tick (a lane's ``--no-tick``, ``discover="list"``) only draws them; one over another bundle never looks.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

from ..core import box_overview_stage

#: How often the child looks. WHY 1 s: the page's own ask (boxes.js reads tree.json every second), so a box's change shows
#: in at most ~2 s and ~1 s on average (it was at most ~1 s); and it keeps the child cheap: one look of Zach's 47 boxes
#: takes it 5-6 ms (measured 2026-11-25, load average 30+), 0.6 % of one core, outside vt serve's GIL. A look every
#: 0.25 s (the notes' NOTES_S) would cost four times that for a sidebar word that agents change every few minutes.
LOOK_S = 1.0

#: The child reads the full-list generation and exact, owner-registered stage paths on stdin.
LOOK = r"""
import json, os, sys, threading, time
pause = float(sys.argv[1])
FILES = ("README.md", "OBJECTIVES.md", "AGENTS.md", "ledger.jsonl", "status.json", "ideas.md", "site/index.html",
         "site/dashboard/index.html", "site/data/state.json", ".git/config", ".git", "agents", "feedback")
lock = threading.Lock()
wake = threading.Event()
want = {"gen": 0, "boxes": [], "overviews": []}
def listen():
    for line in sys.stdin:
        try:
            got = json.loads(line)
        except ValueError:
            continue
        with lock:
            want.update(got)
            wake.set()
    os._exit(0)
threading.Thread(target=listen, daemon=True).start()
def stamp(path):
    try:
        info = os.stat(path)
        return (info.st_size, info.st_mtime_ns, info.st_ino)
    except OSError:
        return None
def listing(folder, ends):
    try:
        with os.scandir(folder) as entries:
            out = []
            for e in entries:
                if e.name.endswith(ends):
                    try:
                        info = e.stat()
                        out.append((e.name, info.st_size, info.st_mtime_ns))
                    except OSError:
                        pass
            return frozenset(out)
    except OSError:
        return None
def text(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read(4096).strip()
    except OSError:
        return None
heads = {}
def git(folder, paths):
    dot = paths["dot"]
    if os.path.isdir(dot):
        gitdir = common = dot
    else:
        said = text(dot) or ""
        if not said.startswith("gitdir:"):
            return None
        gitdir = said[7:].strip()
        gitdir = gitdir if os.path.isabs(gitdir) else os.path.join(folder, gitdir)
        rel = text(os.path.join(gitdir, "commondir"))
        common = os.path.join(gitdir, rel) if rel else gitdir
    where = os.path.join(gitdir, "HEAD")
    at = stamp(where)
    hit = heads.get(where)
    if hit is None or hit[0] != at:
        hit = heads[where] = (at, text(where) or "")      # HEAD is read again only when it moved
    head, refs = hit[1], ()
    if head.startswith("ref: "):
        ref = head[5:].strip()
        refs = (stamp(os.path.join(gitdir, ref)), stamp(os.path.join(common, ref)) if common != gitdir else None)
    return (head, refs, stamp(os.path.join(common, "packed-refs")))
known = {}
def signature(folder, cache):
    paths = known.get((folder, cache))
    if paths is None:
        paths = known[(folder, cache)] = {
            "files": [os.path.join(folder, rel) for rel in FILES], "agents": os.path.join(folder, "agents"),
            "feedback": os.path.join(folder, "feedback"), "flows": os.path.join(folder, ".github", "workflows"),
            "dot": os.path.join(folder, ".git"), "build": os.path.join(cache, "build.json")}
    return (stamp(folder), tuple(stamp(p) for p in paths["files"]), listing(paths["agents"], ".md"),
            listing(paths["feedback"], ".md"), listing(paths["flows"], (".yml", ".yaml")), git(folder, paths),
            stamp(cache), stamp(paths["build"]))
seen = {}
def look(boxes, gen, now_gen):
    moved = []
    for folder, cache in boxes:
        sig = signature(folder, cache)
        if seen.get(folder) != sig:
            moved.append(folder)
        seen[folder] = sig
    listed = {f for f, _ in boxes}
    for gone in set(seen) - listed:
        del seen[gone]
    for gone in [k for k in known if k[0] not in listed]:
        del known[gone]
    if moved or now_gen != gen:
        sys.stdout.write("".join(f + "\n" for f in moved) + f"={now_gen}\n")
        sys.stdout.flush()
    return now_gen

gen, next_look = -1, 0.0
reported = set()
while True:
    with lock:
        wake.clear()
        now_gen, boxes, overviews = want["gen"], want["boxes"], want["overviews"]
    if time.monotonic() >= next_look:
        gen = look(boxes, gen, now_gen)
        next_look = time.monotonic() + pause
    reported.intersection_update((folder, token) for folder, token, _ in overviews)
    pending = False
    for folder, token, record in overviews:
        if (folder, token) in reported:
            continue
        if os.path.isfile(record):
            reported.add((folder, token))
            sys.stdout.write("@" + json.dumps([folder, token]) + "\n")
            sys.stdout.flush()
        else:
            pending = True
    wait = max(0.0, next_look - time.monotonic())
    # WHY one exact record at the builder's existing handoff cadence: the rest of the tree still needs only one look/s.
    wake.wait(min(wait, .025) if pending else wait)
"""


class BoxWatch:
    """The box-looking child and what it has said: the folders whose files moved since they were last taken, and the
    newest list generation it has looked at in full. ``changed()`` runs on this object's reader thread after each
    report."""

    def __init__(self, changed: Callable[[], None] | None = None, interval: float = LOOK_S) -> None:
        self.changed = changed
        self.lock = threading.Lock()
        self.dirty: set[str] = set()
        #: the list the child was last sent, its generation, and the generation each folder joined at
        self.boxes: list[tuple[str, str]] = []
        self.gen = 0
        self.joined: dict[str, int] = {}
        #: the newest generation the child has looked at in full (-1: none yet)
        self.looked = -1
        self.overviews: dict[str, box_overview_stage.Attempt] = {}
        self.publications: dict[str, box_overview_stage.Attempt] = {}
        # WHY cwd: Windows refuses to delete a folder that is a process's working directory, and this child can outlive vt
        # serve for a moment (a killed parent): it must not pin the caller's folder (a checkout, a scratch HOME, a test's
        # temp dir). vibetracks-dev CI run 45693736250 (windows, 2026-11-25); tests/test_child_cwd.py
        self.proc = subprocess.Popen([sys.executable, "-S", "-c", LOOK, str(interval)], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                                     cwd=os.path.dirname(os.path.abspath(__file__)))
        self.thread = threading.Thread(target=self._run, name="vt-serve-boxes", daemon=True)

    def start(self) -> "BoxWatch":
        self.thread.start()
        return self

    @property
    def alive(self) -> bool:
        return self.proc.poll() is None

    def watch(self, boxes: list[tuple[str, str]], overviews: dict[str, box_overview_stage.Attempt] | None = None) -> None:
        """Look at these folders and any exact pending publication records."""

        with self.lock:
            overviews = overviews or {}
            if boxes == self.boxes and overviews == self.overviews:
                return
            if boxes != self.boxes:
                self.gen += 1
            self.boxes = list(boxes)
            self.overviews = overviews
            for folder, _cache in boxes:
                if folder not in self.joined:
                    self.joined[folder] = self.gen
            for gone in set(self.joined) - {f for f, _ in boxes}:
                del self.joined[gone]
            line = json.dumps({"gen": self.gen, "boxes": self.boxes, "overviews": [
                (folder, attempt.token, str(attempt.stage / "overview.json")) for folder, attempt in overviews.items()
            ]}) + "\n"
        try:
            self.proc.stdin.write(line)
            self.proc.stdin.flush()
        except (OSError, ValueError):
            pass                            # the child is gone: ``trusted`` is empty from now on

    def trusted(self) -> set[str]:
        """The folders whose facts may be taken from the cache without a look: the child has looked at them since they
        joined the list, and has reported no change since they were last taken. Empty while the child is not running."""

        if not self.alive:
            return set()
        with self.lock:
            return {f for f, g in self.joined.items() if g <= self.looked} - self.dirty

    def give_back(self, folders: set[str]) -> None:
        with self.lock:
            self.dirty |= folders

    def take(self) -> set[str]:
        """The folders reported moved since the last ``take`` (they are recomputed now)."""

        with self.lock:
            out, self.dirty = self.dirty, set()
            return out

    def _note_overview(self, folder: str, token: str) -> bool:
        with self.lock:
            attempt = self.overviews.get(folder)
            if attempt is None or attempt.token != token:
                return False
            self.publications[folder] = attempt
            return True

    def take_publications(self) -> dict[str, box_overview_stage.Attempt]:
        with self.lock:
            publications, self.publications = self.publications, {}
            return publications

    def _run(self) -> None:
        for line in self.proc.stdout:
            line = line.rstrip("\n")
            if not line:
                continue
            if line.startswith("@"):
                try:
                    folder, token = json.loads(line[1:])
                    if not isinstance(folder, str) or not isinstance(token, str) or not self._note_overview(folder, token):
                        continue
                except (TypeError, ValueError):
                    continue
            elif line.startswith("="):
                try:
                    with self.lock:
                        self.looked = int(line[1:])
                except ValueError:
                    continue
            else:
                with self.lock:
                    self.dirty.add(line)
                continue
            if self.changed is not None:
                try:
                    self.changed()
                except Exception:  # noqa: BLE001 - the next read computes the same view and says what is wrong
                    pass

    def close(self) -> None:
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=2)
        except (OSError, subprocess.TimeoutExpired, ValueError):
            self.proc.kill()


def _stamp(path: Path) -> tuple | None:
    try:
        info = os.stat(path)
        return (info.st_size, info.st_mtime_ns, info.st_ino)
    except OSError:
        return None


class TreeView:
    """``GET /tree.json``'s view, kept between reads (see the module's docstring).

    ``current()`` (a read) answers ``(view, body, changed)``. It computes only when there is no view yet, the tree file
    moved (a tree edit is on the next read), a box was written here (``moved``), or the child is not running; then it
    waits for the lock. Otherwise it answers the kept view at once: the boxes the child reported and this process's own
    builds are read again by a thread of its own (``refresh``), woken by each report, page open or not, and the page's
    next read gets that view. WHY the read never waits for that thread: under the tick a box's facts cost up to ~5 ms per
    file it stats, and a read stuck behind 47 boxes read again (the child's first look reports every box) took 4.3 s.
    ``after(view)`` runs, outside the lock, each time a view is computed from a tree that parsed: vt serve's background
    builds (PEP 0028 §9)."""

    def __init__(self, vt_home: Path, after: Callable[[dict[str, Any]], None] | None = None,
                 watch: bool = True, discover: str | None = None, discover_every: float | None = None,
                 ready: Callable[[tuple[tuple[str, str, str], ...]], None] | None = None) -> None:
        from ..core import box_sites, boxes  # noqa: PLC0415

        if discover not in (None, "list", "add"):
            raise ValueError(f"discover is None, 'list' or 'add', not {discover!r}")
        self.vt_home = Path(vt_home)
        self.path = boxes.tree_path(vt_home)
        self.sites = box_sites.root(vt_home)
        self._publication_cache = self.sites.resolve() if box_overview_stage.wake_catalog() else None
        self.after = after
        self.ready = ready
        #: PEP 0032: None (never look), "list" (draw what is found), "add" (list it in the tree)
        self.discover = discover
        self.discover_every = boxes.DISCOVER_EVERY_S if discover_every is None else discover_every
        self.next_look = time.monotonic()           # the first look at once: a box made while vt serve was down
        #: what the last look found that the tree did not list (the view drops what is listed or removed since)
        self.found: list[dict[str, Any]] = []
        self._refound = False
        self.lock = threading.Lock()
        self.view: dict[str, Any] | None = None
        self.body: bytes | None = None
        self.tree_stamp: tuple | None = None
        self.epochs: dict[str, int] = {}
        self.builder_version: str | None = None
        #: the current view's tracks by id (``track``), with the view they index
        self._index: tuple[dict[str, Any], dict[str, dict[str, Any]]] | None = None
        #: a box this process wrote into: the next read computes (read-your-writes for act/boxfeedback)
        self.forced = False
        #: the last view whose tree file parsed: shown while a hand edit of the file does not
        self.last_good: dict[str, Any] | None = None
        self.wake = threading.Event()
        self.stop = threading.Event()
        self.watch: BoxWatch | None = None
        if watch:
            try:
                self.watch = BoxWatch(self.wake.set).start()
            except OSError:
                self.watch = None           # no child: every read computes the view, as before
        box_sites.listen(self.wake.set)
        self.thread = threading.Thread(target=self._run, name="vt-serve-tree", daemon=True)

    def start(self) -> "TreeView":
        self.thread.start()
        return self

    def close(self) -> None:
        from ..core import box_sites  # noqa: PLC0415

        self.stop.set()
        self.wake.set()
        box_sites.unlisten(self.wake.set)
        if self.watch is not None:
            self.watch.close()

    def track(self, track_id: str) -> dict[str, Any] | None:
        """One track of the current view (``current``: one stat of the tree file), by id; None when the tree has none."""

        view = self.current()[0]
        index = self._index
        if index is None or index[0] is not view:
            index = self._index = (view, {t["id"]: t for t in view.get("tracks") or []})
        return index[1].get(track_id)

    def moved(self, folder: str) -> None:
        """A box this process wrote into (act/boxfeedback): read again at the next read, without waiting for the look."""

        if self.watch is not None:
            self.watch.give_back({folder})
        self.forced = True

    def current(self) -> tuple[dict[str, Any], bytes, bool]:
        """A read: the kept view when the tree file has not moved (one stat), else a view computed now."""

        watching = self.watch is not None and self.watch.alive
        if watching and self.view is not None and not self.forced and _stamp(self.path) == self.tree_stamp:
            return self.view, self.body, False
        return self.refresh()

    def refresh(self) -> tuple[dict[str, Any], bytes, bool]:
        """Compute the view now, reading again only the boxes that moved (all of them while the child is not running)."""

        from ..core import box_sites, boxes  # noqa: PLC0415

        done = False
        with self.lock:
            self.forced = False
            refound, self._refound = self._refound, False
            stamp = _stamp(self.path)
            epochs = box_sites.epochs()
            builder_version = box_sites.site_builder()["version"] if self.after is not None else None
            builder_changed = self.builder_version != builder_version
            watch = self.watch if self.watch is not None and self.watch.alive else None
            moved = watch.take() if watch is not None else set()
            if watch is not None and self._publication_cache is not None:
                for folder, attempt in watch.take_publications().items():
                    # WHY the same gate as HTTP: the child saw a path, but HEAD, builder or canonical publication can move.
                    published = box_sites.opening_overview(Path(folder), self.sites, token=attempt.token)
                    if published is not None and published.identity() == attempt:
                        boxes.invalidate_facts(folder)
                        moved.add(folder)
            builds = {f for f in set(epochs) | set(self.epochs) if epochs.get(f) != self.epochs.get(f)}
            if (self.view is not None and watch is not None and stamp is not None and stamp == self.tree_stamp
                    and not moved and not builds and not refound and not builder_changed):
                if self._publication_cache is not None:
                    self._watch(watch, watch.boxes)
                return self.view, self.body, False
            trusted = (watch.trusted() - moved - builds) if watch is not None and not builder_changed else set()
            try:
                try:
                    tree = boxes.read(self.path)
                    view = boxes.view(tree, self.sites, trusted=trusted,
                                      found=list(self.found) if self.discover else None)
                    self.last_good = view
                    if watch is not None:
                        self._watch(watch, self._boxes(tree))
                    done = True
                except boxes.TreeError as error:
                    # WHY the last good tree: a hand edit half-typed in an editor must not empty the sidebar
                    good = self.last_good or {**boxes.empty(), "problems": []}
                    view = {**good, "problems": [str(error)] + list(good.get("problems") or [])}
                    view["version"] = hashlib.sha256(json.dumps(view, sort_keys=True).encode("utf-8")).hexdigest()[:16]
            finally:
                if not done and watch is not None:
                    watch.give_back(moved)      # not read this time: still moved for the next read
            body = json.dumps(view, ensure_ascii=False).encode("utf-8")
            changed = self.view is None or view["version"] != self.view["version"]
            self.view, self.body, self.tree_stamp = view, body, stamp
            if done:
                self.epochs = epochs
                self.builder_version = builder_version
            if changed and self.ready is not None:
                # WHY publish with the cached bytes: an older concurrent refresh cannot advertise a superseded token.
                overviews = tuple(sorted((row["id"], row["site_build"]["head"], row["site_overview"])
                                         for row in view["tracks"] if row.get("site_overview")))
                self.ready(overviews)
        if done and self.after is not None:
            self.after(view)
        return view, body, changed

    def _watch(self, watch: BoxWatch, boxes: list[tuple[str, str]]) -> None:
        if self._publication_cache is None:
            watch.watch(boxes)
            return
        active = box_overview_stage.active_in(self._publication_cache)
        watch.watch(boxes, {folder: active[Path(cache).name] for folder, cache in boxes if Path(cache).name in active})

    def _boxes(self, tree: dict[str, Any]) -> list[tuple[str, str]]:
        from ..core import box_sites, boxes  # noqa: PLC0415

        folders = [boxes.full_path(t["path"]) for t in tree["tracks"] if isinstance(t.get("path"), str) and t["path"]]
        return [(str(f), str(box_sites.box_dir(self.sites, f))) for f in folders]

    def look(self) -> list[dict[str, Any]]:
        """PEP 0032: look for boxes the tree does not list, now; with ``discover="add"`` list them at the top level
        (one write under the tree's lock; the next view queues their builds). A tree file that does not parse gets no
        write over it. Returns what was found."""

        from ..core import boxes  # noqa: PLC0415

        if self.discover is None:
            return []
        try:
            if self.discover == "add":
                # PEP 0032 §4: what appeared since the first look is listed; what was there before it is offered
                found = boxes.adopt(self.vt_home, new_only=True)["found"]
            else:
                found = boxes.discover(boxes.read(self.path), vt_home=self.vt_home)
        except (boxes.TreeError, OSError):
            return list(self.found)
        if found != self.found:
            self.found = found
            self._refound = True
            self.forced = True              # the next read draws it, whoever looked (this thread or a caller)
        return found

    def _run(self) -> None:
        from ..core import box_sites  # noqa: PLC0415

        next_builder_check = time.monotonic() + box_sites.BUILDER_CHECK_S
        while not self.stop.is_set():
            # PEP 0032: the box watch's reports wake this thread as before; a look for new boxes is due every
            # ``discover_every`` (WHY here, not a loop of its own: one thread owns the tree's view and its writes)
            deadlines = []
            if self.discover:
                deadlines.append(self.next_look)
            if self.after is not None:
                deadlines.append(next_builder_check)
            wait = max(0.0, min(deadlines) - time.monotonic()) if deadlines else None
            self.wake.wait(wait)
            self.wake.clear()
            if self.stop.is_set():
                return
            if self.discover and time.monotonic() >= self.next_look:
                self.next_look = time.monotonic() + self.discover_every
                try:
                    self.look()
                except Exception:  # noqa: BLE001 - the next look tries again; a read answers the tree as it is
                    pass
            try:
                # WHY on this thread: probing the installed CLI must stay off the HTTP asset path.
                if self.after is not None and time.monotonic() >= next_builder_check:
                    next_builder_check = time.monotonic() + box_sites.BUILDER_CHECK_S
                    box_sites.site_builder(refresh=True)
                self.refresh()
            except Exception:  # noqa: BLE001 - a read computes the same view and answers what is wrong
                pass
