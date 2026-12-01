"""A box's own site, as the box builds it (PEP 0028): its committed ``site/``, or what blackbox_agent's ``blackbox build``
makes of its HEAD, built into Vibe Tracks' own cache and never into the box.

How a box builds its site is read from the box itself, first match wins:

    package   a workflow under .github/workflows/ builds with the package (``uses: …/blackbox_agent/.github/workflows/
              site.yml@…``, or a ``blackbox build`` step): ``blackbox build --box <folder> --ref <HEAD> --out <cache>``,
              served from the cache; a new commit or a newer builder triggers a build.
    files     its ``site/index.html``, served as files: the pre-package layout, where a box committed its built site
              (the acceptance fixture's boxes).
    readme    neither: its README (PEP 0024 §5).

WHY the workflow decides, and before site/index.html: it is the box's own statement of how its live page is built, so
the local page is the same as the deployed one; and the package never uses a box's site/index.html (``blackbox check``
calls it stray), so a leftover one must not shadow the real landing.

The cache, ``<vt home>/cache/box-sites/`` (this machine only, never synced; delete it at will, it is rebuilt):

    <name>-<hash of the folder>/      one folder per box folder
        <sha>/                        one finished build of that commit, exactly as ``blackbox build`` wrote it
        <sha>+<version>/              a replacement build of the same commit, published without removing the live site
        .tmp-<sha>-<pid>-<n>/          a build in progress (renamed into place when it succeeds)
        build.json                    the last attempt (failed copies that ran out of space also set disk_full)
        .lock                         one builder per box folder across processes (Stable and Preview share vt home)

Bounded: one finished build per box (the one before is removed when the next lands). In vt serve the tree is the bound
(PEP 0028 §9): every box in the tree keeps its build, and a box that left the tree loses its folder at the next build.
A build with no tree known (a test, a script) keeps at most ``MAX_BOXES`` box folders and ``MAX_BYTES`` in all (the
least recently built go first; the newest build is always kept). A site is 17-24 MB for most boxes at blackbox-agent
0.1.8 (the dashboard), but a box that commits its own media is more (trajectory_tracking_agent: 171 MB). vt serve holds
none of it in memory: a build runs as its own process, and each file is read from disk when the page asks for it.

When (PEP 0028 §9): vt serve builds every package box of its tree in the background (``prebuild``), soon after it
starts and whenever a box joins the tree or its HEAD moves, ``PREBUILD_AT_ONCE`` at a time, so a click finds its box
built. A box being opened whose HEAD is not built yet jumps the queue: its build starts at once on a thread of its own
(``ensure(..., opened=True)``).
"""

from __future__ import annotations

import errno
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
from typing import Any, Callable, Iterator, NamedTuple

from .. import oslock
from . import box_overview_stage
from . import filecache

KINDS = ("package", "files", "readme")
#: With no tree known (``prune`` without ``listed``): the box folders the cache keeps a build for, and their bytes in all;
#: the least recently built beyond either are removed. WHY 512 MiB: this machine's disk is 97 % full (2026-11-25), and a
#: removed build costs one rebuild (1-16 s) when opened. vt serve knows its tree and bounds the cache by it instead
#: (``prebuild``): a count or byte cap below the tree would evict what the background build just made, and the next
#: pass would build it again, forever.
MAX_BOXES = 16
MAX_BYTES = 512 * 1024 * 1024
#: With a tree known: a box folder the tree does not list is removed only once nothing has built in it for this long.
#: WHY: Stable and Preview (and a lane's vt serve) share this cache with trees that can differ for a moment or for good;
#: pruning another process's fresh build at once made them delete each other's builds in a loop (2026-11-30).
UNLISTED_KEEP_S = 24 * 3600
#: Background builds at once in one vt serve. WHY 4, measured 2026-11-25 by building all 24 of Zach's boxes from nothing
#: (load average 32 on 24 threads): one at a time 82 s, two 42 s, three 30 s, four 23 s, six 25 s, eight 24 s. Past four
#: the longest single build (trajectory_tracking_agent, ~20 s) is the floor and each build only gets slower (the sum of
#: the build times grows from 73 s to 97 s). Never more than the machine's cores. A box being opened never waits for
#: these: its build gets a thread of its own.
PREBUILD_AT_ONCE = max(1, min(4, os.cpu_count() or 1))
#: A background build or an opened box's disk-full retry waits until the cache's disk has this much free. WHY
#: 1 GiB: GNOME's own low-disk line on this machine (gsd-housekeeping ``free-size-gb-no-notify`` = 1, with
#: ``free-percent-notify`` = 0.05 already crossed at 96 % full): below it the desktop warns the disk is full, and a build
#: nobody asked for must not be what takes it there.
DISK_FLOOR = 1 << 30
#: An idle background worker thread ends after this long; the next build starts another.
IDLE_S = 60
#: A build that has not finished in this long is stopped and recorded as failed (a box's fold reads its whole history).
BUILD_TIMEOUT_S = 600
#: A ``.tmp-*`` build folder older than this is a build that died with its process: removed at the next prune.
STALE_TMP_S = 3600
#: A workflow line that builds with the package: the reusable workflow, or the CLI's build step (README "Deploy").
PACKAGE_BUILD = re.compile(r"blackbox_agent/\.github/workflows/site\.ya?ml@|\bblackbox\s+build\b")
SHA = re.compile(r"^[0-9a-f]{40}$")
CACHE_KEY = re.compile(r"[0-9a-f]{40}(?:\+[0-9]+(?:\.[0-9]+)+)?")
WORKFLOW_MAX = 256 * 1024
BUILDER_CHECK_S = 30.0
_BUILDER: dict[str, Any] | None = None


def site_builder(*, refresh: bool = False) -> dict[str, Any]:
    """Select the newest locally available package. Recheck on the tree's background thread, not per asset."""

    from . import boxes  # noqa: PLC0415 - boxes imports this module for its facts

    global _BUILDER
    if refresh or _BUILDER is None:
        _BUILDER = boxes.starter()
    return _BUILDER


def root(vt_home: Path | None = None) -> Path:
    """``<vt home>/cache/box-sites``."""

    if vt_home is None:
        from . import config  # noqa: PLC0415

        vt_home = config.local_dir()
    return Path(vt_home) / "cache" / "box-sites"


_BOX_DIRS: dict[tuple[str, str], Path] = {}


def box_dir(cache: Path, folder: Path) -> Path:
    """The cache folder of one box folder: its name (readable) and a hash of its absolute path as the tree names it
    (two folders may share a name, and the tree may point an id at another folder). Kept per (cache, folder).

    WHY the path as named, never the resolved one (2026-11-30): Stable and Preview share this cache and each prunes what
    its tree does not list. When ``~/x_agent`` became a symlink into ``bam_ws/src/dev``, the long-running Stable kept
    its memo of the old name while a restarted Preview resolved the link to a new one, and each deleted the other's
    builds every few seconds, so every box opened to "Building its site". A name every process derives the same way
    from the tree, with no filesystem read, cannot drift apart. Builds still read the folder through the link."""

    key = (str(cache), str(folder))
    hit = _BOX_DIRS.get(key)
    if hit is not None:
        return hit
    folder = Path(folder)
    full = os.path.abspath(folder)
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", folder.name).strip("-.") or "box"
    out = _BOX_DIRS[key] = Path(cache) / f"{name[:64]}-{hashlib.sha256(full.encode('utf-8')).hexdigest()[:12]}"
    return out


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
        found = []
        with os.scandir(where) as entries:
            for entry in entries:
                if CACHE_KEY.fullmatch(entry.name) and entry.is_dir():
                    try:
                        found.append((entry.stat().st_mtime_ns, entry.name))
                    except FileNotFoundError:
                        continue
    except OSError:
        return []
    return [where / name for _, name in sorted(found, reverse=True)]


def build_ref(site: Path) -> str:
    return site.name.partition("+")[0]


def _manifest(site: Path) -> dict:
    try:
        data = filecache.parsed(site / "blackbox-build.json", json.loads)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _package_version(manifest: dict) -> str | None:
    package = manifest.get("package")
    if isinstance(package, str) and re.fullmatch(r"blackbox-agent \d+(?:\.\d+)+", package):
        return package.split()[1]
    return None


def _revision(version: str | None) -> tuple[int, ...]:
    return tuple(map(int, version.split("."))) if version else ()


def _served(builds: list[Path], sha: str | None) -> Path | None:
    # WHY prefer the higher version at the same ref: Stable and Preview share the cache, including older app builds
    # which still write unsuffixed directories.
    at_head = [site for site in builds if build_ref(site) == sha]
    if len(at_head) > 1:
        return max(at_head, key=lambda site: _revision(_package_version(_manifest(site))))
    return at_head[0] if at_head else builds[0] if builds else None


def _record(where: Path) -> dict[str, Any]:
    try:
        data = json.loads((where / "build.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


class _Failure(NamedTuple):
    ref: tuple[str, str]
    disk_full: bool
    retry_used: bool = False


#: Deduplicated (folder, sha, builder version) mapped to the queue entry or writer's output cache.
_PENDING: dict[tuple[str, str, str], Path] = {}
#: Of those, the ones building now (the rest wait in ``_QUEUE``).
_RUNNING: set[tuple[str, str, str]] = set()
#: folder -> failed (commit, builder version) and whether the disk ran out during that attempt.
#: WHY one per folder: vt serve runs for weeks, and a set of every commit tried would only grow.
_FAILED: dict[str, _Failure] = {}
#: The background builds waiting, in the order they were asked for (the tree's order).
_QUEUE: list[tuple[Path, Path, str, dict[str, Any]]] = []
#: cache -> the cache folder names of the boxes in vt serve's tree (``prebuild``): what ``prune`` keeps.
_LISTED: dict[str, frozenset[str]] = {}
#: folder -> a count that moves whenever this process's own build state of the box moves (queued, done, failed, dropped):
#: what vt serve's tree view compares, since its box watch sees only files (PEP 0028 §10). One entry per box folder.
_EPOCHS: dict[str, int] = {}
#: Called (no arguments, outside the lock) after any of those moves: vt serve's tree view wakes and reads again.
_LISTENERS: list[Callable[[], None]] = []
_LOCK = threading.Lock()
_WAKE = threading.Condition(_LOCK)
#: Background worker threads alive, and the background builds running now (never more than PREBUILD_AT_ONCE).
_WORKERS = 0
_BACKGROUND = 0


def state(folder: Path, cache: Path, *, target_version: str | None = None) -> dict[str, Any]:
    """The site's kind and, for package sites, its desired ref and package version, the build being served, and the
    phase of the desired build (built, building, pending, or failed with an error). A stale build remains readable."""

    folder = Path(folder)
    how = kind(folder)
    if how != "package":
        return {"kind": how}
    sha = head(folder)
    where = box_dir(cache, folder)
    builds = _builds(where)
    served = _served(builds, sha)
    target_version = target_version or site_builder()["version"]
    version = _package_version(_manifest(served)) if served else None
    out: dict[str, Any] = {"kind": how, "head": sha, "built": build_ref(served) if served else None,
                           "cache_key": served.name if served else None, "built_version": version,
                           "target_version": target_version, "error": None}
    record = _record(where)
    with _LOCK:
        busy = (str(folder), sha or "", target_version) in _PENDING
        failure = _FAILED.get(str(folder))
    if sha is None:
        out.update(phase="failed", error="it has no commit to build (blackbox build reads a commit, never the files)")
    elif out["built"] == sha and _revision(version) >= _revision(target_version):
        out["phase"] = "built"
    elif busy:
        out["phase"] = "building"
    elif record.get("sha") == sha and record.get("version") == target_version and record.get("ok") is False:
        out.update(phase="failed", error=str(record.get("error") or "the build failed"))
    elif failure is not None and failure.ref == (sha, target_version):
        out.update(phase="failed", error="the build did not finish")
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
    how = kind(folder)
    target = site_builder()["version"] if how == "package" else None
    with _LOCK:
        busy = tuple(sorted((sha, version) for f, sha, version in _PENDING if f == str(folder)))
    return (how, head(folder), tuple(stamps), busy, target)


def served_dir(folder: Path, cache: Path) -> Path | None:
    """The build to serve: HEAD's when it is built, else the newest earlier one (shown while HEAD builds)."""

    return _served(_builds(box_dir(cache, folder)), head(folder))


def opening_overview(folder: Path, cache: Path, *, token: str | None = None) -> box_overview_stage.Attempt | None:
    """A provisional exact-head Overview is offered only before the first final artifact."""

    known = box_overview_stage.runtime()
    if known is None:
        return None
    builder = site_builder()
    if not box_overview_stage.exact_builder(builder, known[0]):
        return None
    ref = head(folder)
    where = box_dir(cache, folder)
    candidate = box_overview_stage.ready(where, ref, builder["version"], token=token)
    if candidate is not None and not _builds(where) and head(folder) == ref:
        return candidate
    return None


#: The page a track opens on when the box's site has one (PEP 0028 §8), as a path in the site.
DASHBOARD = "dashboard/"


def default_page_of(site: Path | None) -> str:
    return DASHBOARD if site is not None and (site / DASHBOARD / "index.html").is_file() else ""


def default_page(folder: Path, cache: Path) -> str:
    """The page of the box's site its track opens on: ``dashboard/`` when the site being served has
    ``dashboard/index.html`` (a package box once built: the stock dashboard; a files box that commits one), else ``""``,
    the landing (a package box before its first build, a files box without a dashboard, a box with only a README).
    WHY the dashboard (Zach, 2026-11-25): "In vibe tracks I like how when you go to the track it opens straight on the
    dashboard page." The landing stays one click away, by the box's own site bar."""

    folder = Path(folder)
    how = kind(folder)
    base = served_dir(folder, cache) if how == "package" else folder / "site" if how == "files" else None
    return default_page_of(base)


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


def _run_build(argv: list[str], tmp: Path) -> tuple[bool, str]:
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=BUILD_TIMEOUT_S, stdin=subprocess.DEVNULL,
                              cwd=str(tmp.parent))
    except (OSError, subprocess.TimeoutExpired) as error:
        return False, f"blackbox build did not finish: {error}"
    ok = done.returncode == 0 and (tmp / "index.html").is_file()
    said = (done.stderr or done.stdout or "").strip()
    if not ok and not said:
        said = (f"blackbox build exited with status {done.returncode}" if done.returncode
                else "blackbox build did not produce index.html")
    return ok, said


def build(folder: Path, cache: Path, sha: str | None = None, builder: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build one commit of a box into its cache folder (``blackbox build --box <folder> --ref <sha> --out <tmp>``, then
    a rename), record the attempt in build.json and prune. Synchronous; returns the record. ``builder`` is
    ``boxes.starter()``'s answer (the newest ``blackbox`` here: an installed one newer than the vendored copy)."""

    folder = Path(folder)
    sha = sha or head(folder)
    where = box_dir(cache, folder)
    where.mkdir(parents=True, exist_ok=True)
    if not sha:
        record = {"sha": None, "ok": False, "error": "it has no commit to build", "at": time.time()}
        _write_record(where, record)
        return record
    run = builder or site_builder()
    version = run["version"]
    with _locked(where / ".lock") as held:
        if not held:
            return {"sha": sha, "version": version, "ok": False, "error": "could not lock the box's site cache"}
        served = _served(_builds(where), sha)
        if served is not None and build_ref(served) == sha:
            cached_version = _package_version(_manifest(served))
            if _revision(cached_version) >= _revision(version):
                return {**_record(where), "sha": sha, "ok": True, "version": cached_version,
                        "cache_key": served.name, "error": None}
            # WHY another directory: the last good site stays readable until the completed upgrade is published.
            destination = where / f"{sha}+{version}"
        else:
            destination = where / sha
        early = (box_overview_stage.begin(where, sha, version)
                 if served is None and box_overview_stage.supports(run, folder, sha) else None)
        if early is not None and box_overview_stage.wake_catalog():
            _tell()                     # arm the exact stage path before the publisher starts
        tmp = early.output if early is not None else where / f".tmp-{sha[:12]}-{os.getpid()}-{threading.get_ident()}"
        try:
            shutil.rmtree(tmp, ignore_errors=True)
            started = time.monotonic()
            argv = [*run["argv"], "build", "--box", str(folder), "--ref", sha, "--out", str(tmp)]
            # WHY this is safe here: vt serve is loopback-only. GitHub Pages builds keep the repo-only handoff.
            local_handoff = _revision(version) >= (0, 1, 20)
            first = [*argv, "--early-overview"] if early is not None else argv
            ok, said = _run_build([*first, "--handoff-local"] if local_handoff else first, tmp)
            if (not ok and local_handoff and "refusing to write a public build" in said
                    and "data/agent-handoff.md:" in said):
                # WHY retry with the stock handoff: the gate still checks the whole output and the agent gets the
                # repo, exact chat name, and working instructions. It can read the checkout for the omitted excerpts.
                local_handoff = False
                box_overview_stage.retire(early)
                early = None
                ok, said = _run_build(argv, tmp)
            if ok:
                manifest = _manifest(tmp)
                actual = _package_version(manifest)
                if manifest.get("ref") != sha or actual != version:
                    ok, said = False, f"blackbox build returned {manifest.get('ref')} at package {actual}; expected {sha} at {version}"
            record = {"sha": sha, "version": version, "ok": ok, "at": time.time(),
                      "seconds": round(time.monotonic() - started, 2),
                      "builder": f"blackbox-agent {run['version']} ({run['where']})"}
            if ok:
                try:
                    record["bytes"] = size(tmp)
                    os.replace(tmp, destination)
                    record["cache_key"] = destination.name
                    record["handoff_context"] = "committed" if local_handoff else "repo-only"
                except OSError as error:
                    ok, said = False, f"the build could not be put in place: {error}"
                    record["ok"] = False
            if not ok:
                shutil.rmtree(tmp, ignore_errors=True)
                error = (said.splitlines() or ["blackbox build failed"])[-1]
                # shutil.copytree reports a list of file errors on one line. Check before shortening it for the UI.
                if f"[Errno {errno.ENOSPC}] {os.strerror(errno.ENOSPC)}" in error:
                    record["disk_full"] = True
                record["error"] = error[:500]
            _write_record(where, record)
            if ok:
                for older in _builds(where):
                    if older != destination:
                        shutil.rmtree(older, ignore_errors=True)
        finally:
            box_overview_stage.retire(early)
    with _LOCK:
        listed = _LISTED.get(str(Path(cache)))
    prune(cache, listed=listed)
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


def prune(cache: Path, keep: int = MAX_BOXES, budget: int = MAX_BYTES, listed: frozenset[str] | None = None) -> list[str]:
    """Remove dead ``.tmp-*`` builds, then the box folders the cache no longer keeps: with ``listed`` (the cache folder
    names of the boxes in vt serve's tree, PEP 0028 §9), every folder not in it that nothing has built in for
    ``UNLISTED_KEEP_S``, and none in it; without, least recently built first, the box folders beyond ``keep`` or past
    ``budget`` bytes in all (the most recently built one is always kept). A folder another process is building in is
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

    def touched(where: Path) -> float:
        # the folder's own mtime moves when a build starts or lands in it (a .tmp, a rename); build.json when one ends
        stamps = []
        for path in (where, where / "build.json"):
            try:
                stamps.append(path.stat().st_mtime)
            except OSError:
                pass
        return max(stamps, default=0.0)

    def held(where: Path) -> int:
        record = _record(where)
        if isinstance(record.get("bytes"), int) and record.get("ok"):
            key = record.get("cache_key") or record.get("sha")
            return record["bytes"] if (where / str(key)).is_dir() else size(where)
        return size(where)

    ranked, total, drop = sorted(folders, key=when, reverse=True), 0, []
    if listed is not None:
        # WHY the tree and not a cap (PEP 0028 §9): vt serve builds every box in its tree in the background, so a cap
        # below the tree would remove a build the next pass makes again
        drop = [where for where in ranked if where.name not in listed and now - touched(where) > UNLISTED_KEEP_S]
    else:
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


def ensure(folder: Path, cache: Path, opened: bool = False) -> dict[str, Any]:
    """vt serve: build the box's HEAD when it is a package box whose HEAD is not built, not already building, and not
    already tried by this process, or retry a disk-full failure on open once the cache has room. Never waits; returns
    ``state``.

    ``opened`` (a page asks for the box, ``GET /box/<id>/``): the build starts at once on a thread of its own, and one
    already waiting in the background queue is taken out of it, so a click never waits behind the boxes queued before
    it. Else (``prebuild``, a new HEAD seen by tree.json) it joins the background queue, built ``PREBUILD_AT_ONCE`` at a
    time in order, and only while the cache's disk has ``DISK_FLOOR`` free."""

    global _WORKERS
    folder = Path(folder)
    selected = site_builder()
    now = state(folder, cache, target_version=selected["version"])
    if now.get("kind") != "package" or not now.get("head") or now.get("phase") == "built":
        return now
    key = (str(folder), now["head"], selected["version"])
    # WHY asked before queueing, not only by the worker: a build the worker drops at the floor moves the box's state,
    # which reads the tree again, which would queue it again, at once, for as long as the disk stays full
    if not opened and key not in _PENDING and not _room(cache):
        return now
    with _WAKE:
        if key in _RUNNING:
            return {**now, "phase": "building"}
        queued = key in _PENDING
        failure = _FAILED.get(key[0])
        disk_retry = False
        if not queued and failure is not None and failure.ref == key[1:]:
            # WHY on open: failure wakes tree discovery. Retrying from that callback could loop on a full volume.
            if not opened or not failure.disk_full:
                return now
            # WHY one retry between signs of pressure: stale-page files can ask to open the box too, and a quota
            # or the builder's temporary filesystem can stay full while the cache volume always reports room.
            room = _room(cache, assume_room=None)
            if room is False and failure.retry_used:
                _FAILED[key[0]] = failure._replace(retry_used=False)
            if room is not True or failure.retry_used:
                return now
            disk_retry = True
        if opened:
            if queued:
                _QUEUE[:] = [item for item in _QUEUE if (str(item[0]), item[2], item[3]["version"]) != key]
            _PENDING[key] = Path(cache)
            _RUNNING.add(key)
            _moved(key[0])
            # WHY a thread per opened box and not the front of the queue: every background worker may be inside a
            # build of its own (trajectory_tracking_agent takes ~20 s), and a click must not wait for one to finish
            threading.Thread(target=_build_one, args=(folder, Path(cache), key[1], selected),
                             kwargs={"disk_retry": disk_retry}, name="vt-box-sites-open", daemon=True).start()
        elif not queued:
            _PENDING[key] = Path(cache)
            _moved(key[0])
            _QUEUE.append((folder, Path(cache), key[1], selected))
            if _WORKERS < PREBUILD_AT_ONCE:
                _WORKERS += 1
                threading.Thread(target=_work, name="vt-box-sites", daemon=True).start()
            else:
                _WAKE.notify()
        else:
            return {**now, "phase": "building"}
    _tell()
    return {**now, "phase": "building"}


def prebuild(folders: list[Path], cache: Path) -> int:
    """vt serve (PEP 0028 §9): every package box in ``folders`` (the tree's, in its order) whose HEAD is not built joins
    the background queue, and the cache is bounded by them (a box that left the tree loses its build at the next
    prune). Never waits; returns how many are queued or building."""

    folders = [Path(f) for f in folders]
    listed(cache, folders)
    return sum(ensure(f, cache).get("phase") == "building" for f in folders)


def listed(cache: Path, folders: list[Path]) -> None:
    """The boxes in vt serve's tree: the cache keeps a build of each of them and of nothing else (PEP 0028 §9)."""

    names = frozenset(box_dir(cache, Path(f)).name for f in folders)
    with _LOCK:
        _LISTED[str(Path(cache))] = names


def _room(cache: Path, *, assume_room: bool | None = True) -> bool | None:
    """Whether the cache's disk has ``DISK_FLOOR`` free (the nearest folder that exists, before the cache does)."""

    try:
        where = Path(cache)
        while not where.exists() and where.parent != where:
            where = where.parent
        return shutil.disk_usage(where).free >= DISK_FLOOR
    except OSError:
        return assume_room


def _build_one(folder: Path, cache: Path, sha: str, builder: dict[str, Any], *, disk_retry: bool = False) -> None:
    key = (str(folder), sha, builder["version"])
    ok = False
    disk_full = False
    try:
        if sha != head(folder):
            ok = True
        else:
            record = build(folder, cache, sha, builder)
            ok = bool(record.get("ok"))
            disk_full = record.get("disk_full") is True
    except Exception as error:  # noqa: BLE001 - a broken box must never stop the others' builds
        disk_full = isinstance(error, OSError) and error.errno == errno.ENOSPC
    finally:
        retry_used = not ok and disk_retry and disk_full and _room(cache, assume_room=None) is not False
        with _WAKE:
            _PENDING.pop(key, None)
            _RUNNING.discard(key)
            if ok:
                _FAILED.pop(str(folder), None)
            else:
                _FAILED[str(folder)] = _Failure(key[1:], disk_full, retry_used)
            _moved(str(folder))
        _tell()


def _work() -> None:
    """One background worker: takes the queue's next build while fewer than ``PREBUILD_AT_ONCE`` background builds run,
    until the queue has been empty for ``IDLE_S``."""

    global _WORKERS, _BACKGROUND
    while True:
        with _WAKE:
            while not _QUEUE or _BACKGROUND >= PREBUILD_AT_ONCE:
                if _WORKERS > PREBUILD_AT_ONCE:
                    _WORKERS -= 1       # more workers than the bound allows now: this one ends
                    return
                if not _WAKE.wait(timeout=IDLE_S) and not _QUEUE:
                    _WORKERS -= 1       # idle: the thread ends; the next background build starts another
                    return
            folder, cache, sha, builder = _QUEUE.pop(0)
            key = (str(folder), sha, builder["version"])
            _RUNNING.add(key)
            _BACKGROUND += 1
        try:
            if _room(cache):
                _build_one(folder, cache, sha, builder)
            else:
                # the disk is at the floor: not built and not failed, so the next pass asks again
                with _WAKE:
                    _PENDING.pop(key, None)
                    _RUNNING.discard(key)
                    _moved(key[0])
                _tell()
        finally:
            with _WAKE:
                _BACKGROUND -= 1
                _WAKE.notify()


def _moved(folder: str) -> None:
    """Under ``_LOCK``: the box's build state in this process moved."""

    _EPOCHS[folder] = _EPOCHS.get(folder, 0) + 1


def _tell() -> None:
    for listener in list(_LISTENERS):
        try:
            listener()
        except Exception:  # noqa: BLE001 - a listener's trouble is never a build's
            pass


def epochs() -> dict[str, int]:
    """folder -> how many times this process's build state of the box has moved (PEP 0028 §10)."""

    with _LOCK:
        return dict(_EPOCHS)


def listen(listener: Callable[[], None]) -> None:
    with _LOCK:
        _LISTENERS.append(listener)


def unlisten(listener: Callable[[], None]) -> None:
    with _LOCK:
        if listener in _LISTENERS:
            _LISTENERS.remove(listener)


def wait(timeout: float = 60.0, *, cache: Path | None = None) -> bool:
    """Wait for queued and running builds (for tests), optionally for one fixture's output cache."""

    target = Path(cache) if cache is not None else None
    changed = threading.Event()
    listen(changed.set)
    try:
        end = time.monotonic() + timeout
        while (remaining := end - time.monotonic()) > 0:
            changed.clear()
            with _LOCK:
                busy = target in _PENDING.values() if target is not None else bool(_PENDING)
            if not busy:
                return True
            if not changed.wait(remaining):
                return False
        return False
    finally:
        unlisten(changed.set)
