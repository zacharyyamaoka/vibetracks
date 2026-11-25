"""A box's own site, as the box builds it (PEP 0028): its committed ``site/``, or what blackbox_agent's ``blackbox build``
makes of its HEAD, built into Vibe Tracks' own cache and never into the box.

How a box builds its site is read from the box itself, first match wins:

    package   a workflow under .github/workflows/ builds with the package (``uses: …/blackbox_agent/.github/workflows/
              site.yml@…``, or a ``blackbox build`` step): ``blackbox build --box <folder> --ref <HEAD> --out <cache>``,
              served from the cache; a new commit is built again. Zach's boxes since blackbox-agent 0.1 (2026-11-24).
    files     its ``site/index.html``, served as files: the pre-package layout, where a box committed its built site
              (the acceptance fixture's boxes).
    readme    neither: its README (PEP 0024 §5).

WHY the workflow decides, and before site/index.html: it is the box's own statement of how its live page is built, so
the local page is the same as the deployed one; and the package never uses a box's site/index.html (``blackbox check``
calls it stray), so a leftover one must not shadow the real landing.

The cache, ``<vt home>/cache/box-sites/`` (this machine only, never synced; delete it at will, it is rebuilt):

    <name>-<hash of the folder>/      one folder per box folder
        <sha>/                        one finished build of that commit, exactly as ``blackbox build`` wrote it
        .tmp-<sha>-<pid>-<n>/          a build in progress (renamed to <sha>/ when it succeeds)
        build.json                    the last attempt: {sha, ok, error, at, seconds, builder, bytes}
        .lock                         one builder per box folder across processes (Stable and Preview share vt home)

Bounded: one finished build per box (the one before is removed when the next lands), at most ``MAX_BOXES`` box
folders and ``MAX_BYTES`` in all (the least recently built go first; the newest build is always kept). A site is 17 MB
for most boxes at blackbox-agent 0.1.8 (the dashboard), but a box that commits its own media is more
(trajectory_tracking_agent: 167 MB), so the bytes are the bound that matters. vt serve holds none of it in memory: a build
runs as its own process, one at a time (one worker thread per vt serve), and each file is read from disk when the page
asks for it.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .. import oslock

KINDS = ("package", "files", "readme")
#: Box folders the cache keeps a build for, and their bytes in all; the least recently built beyond either are removed.
#: WHY 512 MiB: this machine's disk is 97 % full (2026-11-25), and a removed build costs one rebuild (1-16 s) when opened.
MAX_BOXES = 16
MAX_BYTES = 512 * 1024 * 1024
#: A build that has not finished in this long is stopped and recorded as failed (a box's fold reads its whole history).
BUILD_TIMEOUT_S = 600
#: A ``.tmp-*`` build folder older than this is a build that died with its process: removed at the next prune.
STALE_TMP_S = 3600
#: A workflow line that builds with the package: the reusable workflow, or the CLI's build step (README "Deploy").
PACKAGE_BUILD = re.compile(r"blackbox_agent/\.github/workflows/site\.ya?ml@|\bblackbox\s+build\b")
SHA = re.compile(r"^[0-9a-f]{40}$")
WORKFLOW_MAX = 256 * 1024


def root(vt_home: Path | None = None) -> Path:
    """``<vt home>/cache/box-sites``."""

    if vt_home is None:
        from . import config  # noqa: PLC0415

        vt_home = config.local_dir()
    return Path(vt_home) / "cache" / "box-sites"


def box_dir(cache: Path, folder: Path) -> Path:
    """The cache folder of one box folder: its name (readable) and a hash of its full path (two folders may share a
    name, and the tree may point an id at another folder)."""

    folder = Path(folder)
    try:
        full = str(folder.resolve())
    except OSError:
        full = str(folder)
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", folder.name).strip("-.") or "box"
    return Path(cache) / f"{name[:64]}-{hashlib.sha256(full.encode('utf-8')).hexdigest()[:12]}"


# ------------------------------------------------------------------------------------------------ what the box says


_WORKFLOWS: dict[str, tuple[tuple, bool]] = {}


def builds_with_package(folder: Path) -> bool:
    """Whether one of the box's .github/workflows/*.yml (comments aside) builds its site with blackbox_agent. Kept per
    folder until a workflow file changes (the page asks every second)."""

    flows = Path(folder) / ".github" / "workflows"
    try:
        files = sorted(p for p in flows.iterdir() if p.suffix in (".yml", ".yaml") and p.is_file())
    except OSError:
        files = []
    sig = []
    for path in files:
        try:
            info = path.stat()
            sig.append((path.name, info.st_size, info.st_mtime_ns))
        except OSError:
            continue
    key = str(folder)
    hit = _WORKFLOWS.get(key)
    if hit and hit[0] == tuple(sig):
        return hit[1]
    found = False
    for path in files:
        try:
            with open(path, encoding="utf-8", errors="replace") as handle:
                text = handle.read(WORKFLOW_MAX)
        except OSError:
            continue
        if any(PACKAGE_BUILD.search(line.split("#", 1)[0]) for line in text.splitlines()):
            found = True
            break
    _WORKFLOWS[key] = (tuple(sig), found)
    return found


def kind(folder: Path) -> str:
    folder = Path(folder)
    if builds_with_package(folder):
        return "package"
    return "files" if (folder / "site" / "index.html").is_file() else "readme"


def _read(path: Path) -> str | None:
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read(4096).strip()
    except OSError:
        return None


def _git_dirs(folder: Path) -> tuple[Path, Path] | None:
    """(the repo's git dir, its common dir): ``.git`` itself, or where a worktree's ``.git`` file points."""

    dot = Path(folder) / ".git"
    if dot.is_dir():
        return dot, dot
    text = _read(dot) if dot.is_file() else None
    found = re.match(r"gitdir:\s*(.+)", text or "")
    if not found:
        return None
    gitdir = Path(found.group(1).strip())
    gitdir = gitdir if gitdir.is_absolute() else (Path(folder) / gitdir)
    common = _read(gitdir / "commondir")
    return gitdir, ((gitdir / common) if common else gitdir)


def head(folder: Path) -> str | None:
    """The box's HEAD commit, read from its git files (never a process: the page asks every second): a detached sha, a
    loose ref, or a packed one. None when it is no repo or has no commit yet."""

    dirs = _git_dirs(Path(folder))
    if not dirs:
        return None
    gitdir, common = dirs
    text = _read(gitdir / "HEAD") or ""
    if SHA.match(text):
        return text
    if not text.startswith("ref: "):
        return None
    ref = text[5:].strip()
    for base in (gitdir, common):
        value = _read(base / ref)
        if value and SHA.match(value):
            return value
    try:
        with open(common / "packed-refs", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                parts = line.split()
                if len(parts) == 2 and parts[1] == ref and SHA.match(parts[0]):
                    return parts[0]
    except OSError:
        pass
    return None


# ------------------------------------------------------------------------------------------------ the cache


def _builds(where: Path) -> list[Path]:
    """The finished builds in a box's cache folder, newest first."""

    try:
        found = [p for p in where.iterdir() if p.is_dir() and SHA.match(p.name)]
    except OSError:
        return []
    return sorted(found, key=lambda p: p.stat().st_mtime_ns, reverse=True)


def _record(where: Path) -> dict[str, Any]:
    try:
        data = json.loads((where / "build.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


#: (folder, sha) queued or building in this process: never queued twice.
_PENDING: set[tuple[str, str]] = set()
#: folder -> the commit whose build failed in this process: not tried again until HEAD moves (or the next vt serve).
#: WHY one per folder: vt serve runs for weeks, and a set of every commit tried would only grow.
_FAILED: dict[str, str] = {}
_QUEUE: list[tuple[Path, Path, str]] = []
_LOCK = threading.Lock()
_WAKE = threading.Condition(_LOCK)
_WORKER: threading.Thread | None = None


def state(folder: Path, cache: Path) -> dict[str, Any]:
    """What the page needs to know of a box's site: its ``kind``; for ``package``, ``head`` (the commit to show),
    ``built`` (the commit of the build being served, None before the first), and ``phase``: ``built`` (head is what is
    served), ``building`` (queued or running in this process), ``pending`` (head is not built yet; an older build, if
    any, is served meanwhile) or ``failed`` (the last build of head failed: ``error`` says why). Reads files only;
    builds nothing."""

    folder = Path(folder)
    how = kind(folder)
    if how != "package":
        return {"kind": how}
    sha = head(folder)
    where = box_dir(cache, folder)
    builds = _builds(where)
    served = next((p for p in builds if p.name == sha), builds[0] if builds else None)
    out: dict[str, Any] = {"kind": how, "head": sha, "built": served.name if served else None, "error": None}
    record = _record(where)
    with _LOCK:
        busy = (str(folder), sha or "") in _PENDING
    if sha is None:
        out.update(phase="failed", error="it has no commit to build (blackbox build reads a commit, never the files)")
    elif out["built"] == sha:
        out["phase"] = "built"
    elif busy:
        out["phase"] = "building"
    elif record.get("sha") == sha and record.get("ok") is False:
        out.update(phase="failed", error=str(record.get("error") or "the build failed"))
    else:
        out["phase"] = "pending"
    return out


def signature(folder: Path, cache: Path) -> tuple:
    """Changes whenever ``state`` would: the workflows, site/index.html, HEAD, and the box's cache folder."""

    where = box_dir(cache, folder)
    stamps = []
    for path in (where, where / "build.json"):
        try:
            info = path.stat()
            stamps.append((info.st_size, info.st_mtime_ns))
        except OSError:
            stamps.append(None)
    with _LOCK:
        busy = any(f == str(folder) for f, _ in _PENDING)
    return (kind(folder), head(folder), tuple(stamps), busy)


def served_dir(folder: Path, cache: Path) -> Path | None:
    """The build to serve: HEAD's when it is built, else the newest earlier one (shown while HEAD builds)."""

    builds = _builds(box_dir(cache, folder))
    sha = head(folder)
    return next((p for p in builds if p.name == sha), builds[0] if builds else None)


#: The page a track opens on when the box's site has one (PEP 0028 §8), as a path in the site.
DASHBOARD = "dashboard/"


def default_page(folder: Path, cache: Path) -> str:
    """The page of the box's site its track opens on: ``dashboard/`` when the site being served has
    ``dashboard/index.html`` (a package box once built: the stock dashboard; a files box that commits one), else ``""``,
    the landing (a package box before its first build, a files box without a dashboard, a box with only a README).
    WHY the dashboard (Zach, 2026-11-25): "In vibe tracks I like how when you go to the track it opens straight on the
    dashboard page." The landing stays one click away, by the box's own site bar."""

    folder = Path(folder)
    how = kind(folder)
    base = served_dir(folder, cache) if how == "package" else folder / "site" if how == "files" else None
    return DASHBOARD if base is not None and (base / DASHBOARD / "index.html").is_file() else ""


@contextmanager
def _locked(path: Path) -> Iterator[bool]:
    """An OS lock on ``path`` (blocking); yields True when held."""

    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+b") as handle:
        held = False
        try:
            oslock.lock(handle)
            held = True
        except OSError:
            held = False
        yield held


def _write_record(where: Path, record: dict[str, Any]) -> None:
    tmp = where / f".build.json.{os.getpid()}.{threading.get_ident()}"
    tmp.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, where / "build.json")


def build(folder: Path, cache: Path, sha: str | None = None, builder: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build one commit of a box into its cache folder (``blackbox build --box <folder> --ref <sha> --out <tmp>``, then
    a rename), record the attempt in build.json and prune. Synchronous; returns the record. ``builder`` is
    ``boxes.starter()``'s answer (the newest ``blackbox`` here: an installed one newer than the vendored copy)."""

    from . import boxes  # noqa: PLC0415 - boxes imports this module for its facts

    folder = Path(folder)
    sha = sha or head(folder)
    where = box_dir(cache, folder)
    where.mkdir(parents=True, exist_ok=True)
    if not sha:
        record = {"sha": None, "ok": False, "error": "it has no commit to build", "at": time.time()}
        _write_record(where, record)
        return record
    with _locked(where / ".lock"):
        if (where / sha).is_dir():
            return {**_record(where), "sha": sha, "ok": True}
        run = builder or boxes.starter()
        tmp = where / f".tmp-{sha[:12]}-{os.getpid()}-{threading.get_ident()}"
        shutil.rmtree(tmp, ignore_errors=True)
        started = time.monotonic()
        argv = [*run["argv"], "build", "--box", str(folder), "--ref", sha, "--out", str(tmp)]
        try:
            done = subprocess.run(argv, capture_output=True, text=True, timeout=BUILD_TIMEOUT_S, stdin=subprocess.DEVNULL,
                                  cwd=str(where))
            ok, said = done.returncode == 0 and (tmp / "index.html").is_file(), (done.stderr or done.stdout or "").strip()
        except (OSError, subprocess.TimeoutExpired) as error:
            ok, said = False, f"blackbox build did not finish: {error}"
        record = {"sha": sha, "ok": ok, "at": time.time(), "seconds": round(time.monotonic() - started, 2),
                  "builder": f"blackbox-agent {run['version']} ({run['where']})"}
        if ok:
            try:
                record["bytes"] = size(tmp)
                os.replace(tmp, where / sha)
            except OSError as error:
                ok, said = False, f"the build could not be put in place: {error}"
                record["ok"] = False
        if not ok:
            shutil.rmtree(tmp, ignore_errors=True)
            record["error"] = (said.splitlines() or ["blackbox build failed"])[-1][:500]
        _write_record(where, record)
        if ok:
            for older in _builds(where):
                if older.name != sha:
                    shutil.rmtree(older, ignore_errors=True)
    prune(cache)
    return record


def size(folder: Path) -> int:
    """The bytes of every file under ``folder`` (no symlink followed)."""

    total = 0
    for dirpath, _dirs, names in os.walk(folder):
        for name in names:
            try:
                total += os.lstat(os.path.join(dirpath, name)).st_size
            except OSError:
                pass
    return total


def prune(cache: Path, keep: int = MAX_BOXES, budget: int = MAX_BYTES) -> list[str]:
    """Remove dead ``.tmp-*`` builds, then, least recently built first, the box folders beyond ``keep`` or past
    ``budget`` bytes in all (the most recently built one is always kept); a folder another process is building in is
    left for the next prune. Returns the names removed."""

    removed: list[str] = []
    try:
        folders = [p for p in Path(cache).iterdir() if p.is_dir()]
    except OSError:
        return removed
    now = time.time()
    for where in folders:
        for tmp in where.glob(".tmp-*"):
            try:
                if now - tmp.stat().st_mtime > STALE_TMP_S:
                    shutil.rmtree(tmp, ignore_errors=True)
            except OSError:
                pass

    def when(where: Path) -> float:
        try:
            return (where / "build.json").stat().st_mtime
        except OSError:
            return 0.0

    def held(where: Path) -> int:
        record = _record(where)
        if isinstance(record.get("bytes"), int) and record.get("ok"):
            return record["bytes"] if (where / str(record.get("sha"))).is_dir() else size(where)
        return size(where)

    ranked, total, drop = sorted(folders, key=when, reverse=True), 0, []
    for n, where in enumerate(ranked):
        total += held(where)
        if n and (n >= keep or total > budget):
            drop.append(where)
    for where in drop:
        try:
            with open(where / ".lock", "a+b") as handle:
                if not oslock.try_lock(handle):
                    continue                # another process is building here: left for the next prune
                shutil.rmtree(where, ignore_errors=True)
        except OSError:
            continue
        if os.name == "nt":
            # WHY again, once the lock file is closed: Windows cannot delete an open file, so the held .lock (and the
            # folder holding it) outlive the rmtree above
            shutil.rmtree(where, ignore_errors=True)
        removed.append(where.name)
    return removed


# ------------------------------------------------------------------------------------------------ building in vt serve


def ensure(folder: Path, cache: Path) -> dict[str, Any]:
    """vt serve: queue a build of the box's HEAD when it is a package box whose HEAD is not built, not queued, and not
    already tried by this process. Never waits; one worker thread builds the queue in order. Returns ``state``."""

    global _WORKER
    folder = Path(folder)
    now = state(folder, cache)
    if now.get("kind") != "package" or not now.get("head") or now.get("phase") in ("built", "building"):
        return now
    key = (str(folder), now["head"])
    with _WAKE:
        if _FAILED.get(key[0]) == key[1] or key in _PENDING:
            return now
        _PENDING.add(key)
        _QUEUE.append((folder, Path(cache), now["head"]))
        if _WORKER is None or not _WORKER.is_alive():
            _WORKER = threading.Thread(target=_work, name="vt-box-sites", daemon=True)
            _WORKER.start()
        _WAKE.notify()
    return {**now, "phase": "building"}


def _work() -> None:
    global _WORKER
    while True:
        with _WAKE:
            while not _QUEUE:
                if not _WAKE.wait(timeout=60) and not _QUEUE:
                    _WORKER = None      # idle a minute: the thread ends; the next ensure() starts another
                    return
            folder, cache, sha = _QUEUE.pop(0)
        ok = False
        try:
            ok = bool(build(folder, cache, sha).get("ok"))
        except Exception:  # noqa: BLE001 - a broken box must never stop the others' builds
            ok = False
        finally:
            with _WAKE:
                _PENDING.discard((str(folder), sha))
                if ok:
                    _FAILED.pop(str(folder), None)
                else:
                    _FAILED[str(folder)] = sha


def wait(timeout: float = 60.0) -> bool:
    """Until nothing is queued or building (the tests'). True when idle."""

    end = time.monotonic() + timeout
    while time.monotonic() < end:
        with _LOCK:
            if not _PENDING:
                return True
        time.sleep(0.05)
    return False
