"""``spec run``: run a track's suites headless, one result row per check, written as a vt-kpi/1 producer.

    python3 -m vibetracks spec run [--suite python|storybook|browser|all ...] [--target lane|preview|<url>]
                                   [--mode headless|debug]

Each suite of the track's ``vibe-spec`` (vibetracks/spec/config.py) runs with a machine-readable reporter:

- ``unittest``: ``python3 -m vibetracks.spec.unittest_json`` (the stock loader and text runner, plus one JSON row per
  test; the same tests ``python3 -m unittest discover -s START`` runs);
- ``vitest``: the package's own ``node_modules/.bin/vitest run --reporter=default --reporter=json`` (Storybook's
  play tests through ``@storybook/addon-vitest``); a story's ``tags: ['proves:VT-024']`` are read from its file;
- ``harness``: each browser harness file. A ``.py`` one runs under ``uv run --no-project --with playwright==1.55.0``
  with the target page and ``--json``; its module-level ``PROVES`` is read with ``ast``. A ``.mjs`` one runs as
  ``node <file> --json <out>`` with ``VT_PORT`` a free lane port (the bundle-page harnesses in tests/browser start
  their own ``vt serve`` there); when it writes no JSON, its own ``ok  <check>`` / ``FAIL <check>`` lines are its checks.

``--target lane`` (the default) starts ``vt serve`` from this checkout's code over the fixture bundle
(fixtures/expected/bundle) on a free port (4494 first) for the Python browser harnesses, waits on ``/health``, and
stops it after; ``preview`` points them at the Preview channel's home; a URL is used as given (loopback only). The
headless suites, and a harness suite with only ``.mjs`` files, ignore the target.

Every suite run is stamped: its log's first line is ``HEAD <sha>;`` or ``HEAD <sha> + dirty;`` (the line
vibetracks/roadmap/projector/evaluate.py reads), and its row carries the sha, so a green is proven at a commit,
never claimed. The results directory (``SpecConfig.out``) is a vt-kpi/1 producer (docs/peps/0005):

- ``kpi_catalog.json``: L0 ``checks_passing`` (Σ passed / Σ run over each suite's latest run; a skipped check is not
  run), one L1 per suite and L1 ``checks_with_purpose``; facets ``suite``, ``area``, ``feature``;
- ``kpi_series.jsonl``: per ``spec run``, the L0 point, the L1 points of the suites it ran and of tests with a
  purpose, and L0 points sliced by ``feature`` and ``area``;
- ``runs_table.jsonl``: one row per suite run, facets suite / target / sha / dirty, additive metrics run / passed /
  failed / skipped / checks / linked / with_purpose / duration_s;
- ``items/<run_id>.jsonl``: one row per check (id, title, suite, file:line, features, each link's purpose and, for a regression
  check, the bug it guards, status, duration, message);
- ``logs/<run_id>.txt``: the suite's own console output under its HEAD line;
- ``artifacts/<run_id>/``: what each test left behind, one folder per test (vibetracks/spec/artifacts.py), listed in
  its item row as ``attachments`` and ``links`` (Allure's field names) and ``media`` (vt-kpi/1's, so the KPI
  drill-down shows a test's screenshots and video too);
- ``history.json``: each regression check's first red and first green (vibetracks/spec/history.py);
- ``tree.json``: the feature tree (vt-spec-tree/1, vibetracks/spec/tree.py ``write_tree``), rewritten at the end of
  every run when its bytes change: the file the bundle's ``spec.tree`` refs (PEP 0011 contract C(3)). Its spec is the
  release checkout's at the release branch's tip, whichever checkout ran (``release_tree``, Q-03); this run is one of
  its runs;
- ``history_grid.json``: the test history (vt-spec-history-grid/1, vibetracks/spec/grid.py), each test at each of the
  release branch's newest 30 first-parent commits over the release runs, rewritten at the end of every run when its
  content changes (``generated_at`` aside), and the health KPIs over it (L0 ``main_green``, docs/peps/0012 §2.2) as one
  point each per run.

Which runs count (docs/peps/0012 §6.1): a clean tree whose commit is on the release branch's first-parent line
(``git rev-list --first-parent``: membership, not ancestry) and whose HEAD is that branch or detached, so a detached
clean checkout of a landed commit is a release run and a lane branch never is. A release run of a commit that is not the branch's tip is *historical*: its row and points carry ``t`` =
the commit's committer time and the run's own start in ``facets.run_t`` (``source.run_t`` on a point), so an old commit
run today never becomes the KPI's latest. ``vt spec backfill`` (``run_backfill``) runs the suites at each first-parent
commit of the window that has no release run, each in a throwaway ``git worktree add --detach`` under
``~/.cache/vibetracks/backfill/<repo id>/``, and writes the grid, the health points and the tree once, at the end of
the batch. "Each suite's latest run" is by recency on the release line, never file order (tree.py ``latest_runs``).

Item rows, the tree and a run's problem name paths relative to the checkout, never a host's absolute path
(vibetracks/spec/paths.py); every file written whole takes the umask's mode (vibetracks/spec/files.py).

``--mode debug`` (the page's "Re-run with debug") also records what a person needs to see a test run: the browser
harnesses keep a Playwright trace and a video per context and a screenshot per check, and a story wrapped in
``debugShot`` (storybook/lib/spec-debug.js) keeps a screenshot. Vitest keeps a screenshot of every failing story in
either mode (``--attachmentsDir``). ``headless`` is the default.

One run at a time per results directory: ``.lock`` is held (``fcntl.flock``) for the whole run; a second run exits
75 and says who holds it.

Every run is a process in the registry (vibetracks/spec/registry.py; docs/peps/0007, "Processes"): the runner keeps its
record's ``progress`` (the suite running, the suites done with their counts) and writes its final state. Its combined
log is every suite's output as it is written, under the runner's own lines: stdout when the backend started it (the
backend's ``rerun-*.txt``), else ``logs/<process id>.txt``. SIGTERM stops a run: the suite running is stopped (its
whole process tree, a step in a session of its own included, then SIGKILL after ``STOP_GRACE_S``: ``end_tree``), its
partial log stays and it writes no row (a partial suite run would hide the tests it never reached), and only then does
the record say ``cancelled``.
"""

from __future__ import annotations

import dataclasses
import fcntl
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from collections.abc import Iterable, Mapping
from contextlib import ExitStack, contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from . import artifacts, history, registry
from . import grid as grid_mod
from .collect import harness_features, harness_marks, story_marks, story_name
from .config import SpecConfig, SpecError, Suite
from .files import write_atomic
from .paths import portable, portable_text
from .tree import OTHER_AREA, feature_index, head_of, latest_runs, read_jsonl, run_channel, run_items, write_tree

LANE_PORT = 4494
# WHY the root: Preview is vt serve itself on 4396 now (stable-preview.json), and its page is at /.
PREVIEW_URL = "http://127.0.0.1:4396/"
#: Ports other services own on this machine: an ephemeral lane never takes one (vibetracks/CLAUDE.md lanes).
RESERVED_PORTS = set(range(4390, 4398)) | {4487, 4491, 4492, 6126, 6140, 6141, 6142, 8775}
BUSY_EXIT = 75
PACKAGE_ROOT = Path(__file__).resolve().parents[2]
PLAYWRIGHT = "playwright==1.55.0"
MESSAGE_MAX = 6000
ITEM_SCHEMA = "vt-spec-check/1"
#: How long a stopped suite gets to exit after SIGTERM before its process group is killed.
STOP_GRACE_S = 8
#: How long a stop waits for the tree to be gone after SIGKILL (a kill is final; this only waits for the kernel).
KILL_WAIT_S = 3
#: The variable that marks a suite's whole process tree: every process the suite starts inherits it, a step started
#: in a session of its own included, so a stop finds them all. Its value is the run's process id (or this runner's
#: own mark), which the backend knows too. Prior art: Jenkins' ProcessTreeKiller marks a build's tree the same way.
TREE_ENV = "VT_SPEC_TREE"
CANCEL_EXIT = 130


class Busy(RuntimeError):
    """Another run holds the results directory."""


class Cancelled(RuntimeError):
    """The run was stopped (SIGTERM) before it finished."""


class Control:
    """This process's run: whether it was asked to stop, and where each suite's output is mirrored as it is written.

    WHY a flag and not an exception from the signal handler: the handler runs between any two bytecodes; a flag is read
    only where waiting happens (``_execute``, the lane's boot), so no file is left half written."""

    def __init__(self) -> None:
        self.stop = threading.Event()
        self.mirror = None                 # a binary stream: the combined log
        self.process_id: str | None = None
        self._offsets: dict[str, int] = {}

    @property
    def cancelled(self) -> bool:
        return self.stop.is_set()

    def pump(self, log: Path) -> None:
        """Copy what ``log`` gained since the last pump to the combined log."""

        if self.mirror is None:
            return
        key = str(log)
        start = self._offsets.get(key, 0)
        try:
            with open(log, "rb") as handle:
                handle.seek(start)
                chunk = handle.read()
        except OSError:
            return
        if chunk:
            self._offsets[key] = start + len(chunk)
            try:
                self.mirror.write(chunk)
                self.mirror.flush()
            except (OSError, ValueError):
                self.mirror = None

    def note(self, **fields: Any) -> None:
        """Merge ``fields`` into this run's registry record (nothing without one)."""

        if self.process_id:
            try:
                registry.update(self.process_id, **fields)
            except (OSError, ValueError):
                pass


CONTROL = Control()


def python_path(root: Path) -> str:
    """PYTHONPATH for a suite of ``root``: the checkout first (its own code is what runs), then the checkout this runner
    lives in (so a checkout that is not Vibe Tracks itself can still import ``vibetracks.spec``), then the caller's."""

    parts = [str(root), str(PACKAGE_ROOT)] + [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p]
    return os.pathsep.join(dict.fromkeys(parts))


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def head_line(sha: str | None, dirty: bool) -> str:
    return f"HEAD {sha or 'unknown'}{' + dirty' if dirty else ''};"


def channel_of(head: Mapping[str, Any], release_branch: str | None, root: Path | None = None) -> tuple[str, str]:
    """``("release" | "lane", why)`` for a run at ``head`` (PEP 0011 §2.1, PEP 0012 §6.1).

    A release run is a clean tree whose commit is on the release branch's first-parent line (with ``root``, read there:
    ``git rev-list --first-parent``, membership, not ancestry; without it, only the branch itself counts) AND whose HEAD
    is the release branch itself or detached. Only release runs count toward the headline."""

    # WHY a named branch other than the release branch is always lane (Zach's Oct 20 pick, P8): a lane worktree is work
    # in progress, never counted, even a fresh one cut at main's tip with nothing changed yet.
    # WHY a clean detached checkout of a first-parent sha is release (PEP 0012 §1 delta, §6.1): it is exactly what a
    # backfill (vt spec backfill) or a post-merge run of a landed commit is; a commit only reachable through a merge's
    # second parent was never a landing, so it stays lane.
    if not release_branch:
        return "lane", "lane run (shown, never counted): this repo has no release branch (vibe-spec.branch)"
    branch = head.get("branch")
    on_branch = branch == release_branch
    detached = branch in (None, "HEAD")
    sha = head.get("sha")
    if not on_branch and not detached:
        return "lane", f"lane run (shown, never counted): on {branch}, not {release_branch}"
    member = on_branch or bool(root is not None and sha and sha in grid_mod.first_parent_shas(root, release_branch))
    where = f"at {str(sha or 'an unknown commit')[:12]} (detached)"
    if not member:
        return "lane", f"lane run (shown, never counted): {where}, not on {release_branch}'s first-parent line"
    if head.get("dirty"):
        if on_branch:
            return "lane", f"lane run (shown, never counted): {release_branch} with uncommitted changes"
        return "lane", f"lane run (shown, never counted): {where} with uncommitted changes"
    if on_branch:
        return "release", f"release run: a clean checkout of {release_branch}"
    return "release", f"release run: a clean checkout of {str(sha)[:12]} (detached), on {release_branch}'s first-parent line"


def historical_t(root: Path, head: Mapping[str, Any], release_branch: str | None) -> str | None:
    """The committer time of a release run's commit when that commit is not the release branch's tip, else None.

    WHY (PEP 0012 §6.1): a run of an old commit is a point at that commit's time, so it never becomes the KPI's latest;
    a live run of the tip keeps its own time."""

    if head.get("channel") != "release" or not head.get("sha"):
        return None
    tip = grid_mod.branch_tip(root, release_branch)
    if not tip or tip == head["sha"]:
        return None
    return grid_mod.commit_time(root, head["sha"])


# ------------------------------------------------------------------------------------------------ the lock

@contextmanager
def held(out: Path, what: str) -> Iterator[None]:
    out.mkdir(parents=True, exist_ok=True)
    handle = open(out / ".lock", "a+", encoding="utf-8")
    try:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            handle.seek(0)
            raise Busy(f"another spec run holds {out / '.lock'}: {handle.read().strip() or 'unknown'}") from None
        handle.seek(0)
        handle.truncate()
        handle.write(f"pid {os.getpid()} since {now_iso()}: {what}\n")
        handle.flush()
        yield
    finally:
        try:
            fcntl.flock(handle, fcntl.LOCK_UN)
        finally:
            handle.close()


def is_busy(out: Path) -> str | None:
    """Who holds the results directory's lock right now (None when free). Takes and drops the lock to find out."""

    path = out / ".lock"
    if not path.exists():
        return None
    with open(path, "a+", encoding="utf-8") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            handle.seek(0)
            return handle.read().strip() or "a spec run"
        fcntl.flock(handle, fcntl.LOCK_UN)
    return None


# ------------------------------------------------------------------------------------------------ the target

def _free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def lane_port(first: int | None = None) -> int:
    first = first or LANE_PORT              # read now: a caller (a test, a lane with its own port) may move it
    for port in range(first, first + 40):
        if port not in RESERVED_PORTS and _free(port):
            return port
    raise RuntimeError(f"no free port in {first}-{first + 39} for the ephemeral lane")


def _get(url: str, timeout: float) -> int:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as answer:
            answer.read()
            return answer.status
    except Exception:  # noqa: BLE001 - not up yet
        return 0


#: The synthetic bundle and spaces a lane page shows (fixtures/README.md): the checkout's own, else this package's.
FIXTURES = Path("fixtures")
LANE_READY_S = 60


def lane_fixture(root: Path) -> tuple[Path, dict[str, Any], Path]:
    """``(bundle, context, fixtures folder)``: ``fixtures/expected/bundle`` and its ``context.json`` (host, person,
    spaces) from the checkout under test, else from the checkout this runner lives in."""

    for base in (root / FIXTURES, PACKAGE_ROOT / FIXTURES):
        bundle, context = base / "expected" / "bundle", base / "expected" / "context.json"
        if (bundle / "bundle.json").is_file() and context.is_file():
            try:
                return bundle, json.loads(context.read_text(encoding="utf-8")), base
            except (OSError, ValueError):
                continue
    raise RuntimeError(f"no fixture bundle for the lane page: {root / FIXTURES / 'expected/bundle'} and "
                       f"{PACKAGE_ROOT / FIXTURES / 'expected/bundle'} are missing")


@contextmanager
def lane_server(root: Path, log: Path, port: int | None = None, scratch: Path | None = None) -> Iterator[str]:
    """``vt serve`` from ``root``'s code over the fixture bundle on a free port, ready when ``/health`` answers; stopped
    by pid on exit. Yields the page's URL.

    WHY vt serve and the fixture bundle: the page is the bundle page now (PEP 0011 §6), and the old computed
    ``/home/doc`` is retired (P-05). WHY its own VT_HOME and spool under ``scratch``: a lane page never reads
    this machine's config.toml or bundle, and a click on it never reaches this machine's spool."""

    port = port or lane_port()
    bundle, context, fixtures = lane_fixture(root)
    with ExitStack() as cleanup:
        if scratch is None:
            scratch = Path(cleanup.enter_context(tempfile.TemporaryDirectory(prefix="vt-lane-")))
        command = [sys.executable, "-m", "vibetracks.views", "serve", "--bundle", str(bundle), "--port", str(port),
                   "--spool", str(scratch / "lane-spool")]
        if context.get("host"):
            command += ["--host-id", str(context["host"])]
        if context.get("person"):
            command += ["--person", str(context["person"])]
        for name, space in sorted((context.get("spaces") or {}).items()):
            if isinstance(space, dict) and isinstance(space.get("path"), str):
                command += ["--space", f"{name}={fixtures / space['path']}"]
        env = dict(os.environ, PYTHONPATH=python_path(root), VT_HOME=str(scratch / "lane-vthome"),
                   VIBETRACKS_SPEC_HOME=str(scratch / "lane-spec"))
        env.pop("VIBETRACKS_WORKSPACE", None)
        env.pop(registry.ENV, None)
        with open(log, "a", encoding="utf-8") as sink:
            sink.write("$ " + " ".join(["python3", *command[1:]]) + "\n")
            sink.flush()
            process = subprocess.Popen(command, cwd=str(root), env=env, stdout=sink, stderr=subprocess.STDOUT,
                                       stdin=subprocess.DEVNULL, start_new_session=True)
        base = f"http://127.0.0.1:{port}"
        try:
            deadline = time.monotonic() + LANE_READY_S
            while _get(base + "/health", 2) != 200:
                if process.poll() is not None:
                    raise RuntimeError(f"the lane page (vt serve) exited ({process.returncode}); see {log}")
                if CONTROL.cancelled:
                    raise Cancelled("stopped while the lane page was starting")
                if time.monotonic() >= deadline:
                    raise RuntimeError(f"the lane page (vt serve) on {port} did not answer /health within "
                                       f"{LANE_READY_S} s")
                time.sleep(0.3)
            yield f"{base}/"
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


def check_url(target: str) -> str:
    """A ``--target`` URL from the command line: http(s) on a loopback host only."""

    from urllib.parse import urlsplit  # noqa: PLC0415

    parts = urlsplit(target)
    if parts.scheme not in ("http", "https") or parts.hostname not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError(f"--target {target!r}: lane, preview, or an http URL on 127.0.0.1 / localhost")
    return target


# ------------------------------------------------------------------------------------------------ one suite

def _env(root: Path, extra: Iterable[tuple[str, str]] = ()) -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = python_path(root)
    env.pop("VIBETRACKS_WORKSPACE", None)   # a test that reads it must see its own fixtures, not the server's
    for name in (artifacts.ROOT_ENV, artifacts.DEBUG_ENV, "VITE_VT_SPEC_DEBUG", "VITE_VT_SPEC_ARTIFACTS", registry.ENV):
        env.pop(name, None)                 # only this run's own, set by the caller (and never this run's record)
    env.update(dict(extra))
    return env


def _artifact_env(art: Path, debug: bool, vite: bool = False) -> list[tuple[str, str]]:
    """Where a suite's tests keep their artifacts, and whether this is a debug run (vibetracks/spec/artifacts.py)."""

    env = [(artifacts.ROOT_ENV, str(art))] + ([(artifacts.DEBUG_ENV, "1")] if debug else [])
    if vite:   # a story reads import.meta.env, which Vite fills from VITE_* names only
        env += [("VITE_VT_SPEC_ARTIFACTS", str(art))] + ([("VITE_VT_SPEC_DEBUG", "1")] if debug else [])
    return env


def _execute(command: list[str], cwd: Path, env: Mapping[str, str], log: Path, timeout: int) -> tuple[int, str | None]:
    """Run ``command`` with its output appended to ``log``; (exit code, problem or None)."""

    mark = tree_mark()
    with open(log, "a", encoding="utf-8") as sink:
        sink.write("$ " + " ".join(command) + f"\n  (in {cwd})\n")
        sink.flush()
        try:
            process = subprocess.Popen(command, cwd=str(cwd), env={**env, TREE_ENV: mark}, stdout=sink,
                                       stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
        except OSError as error:
            sink.write(f"could not start: {error}\n")
            return 127, f"could not start {command[0]}: {error.strerror or error}"
        CONTROL.note(child_pid=process.pid)
        deadline = time.monotonic() + timeout
        try:
            # WHY a short poll and not one wait(timeout): the combined log follows the suite as it writes (the
            # panel's Output), and a stop is seen within a quarter second
            while True:
                try:
                    code = process.wait(timeout=0.25)
                    break
                except subprocess.TimeoutExpired:
                    CONTROL.pump(log)
                if CONTROL.cancelled or time.monotonic() > deadline:
                    _stop(process, mark)
                    if CONTROL.cancelled:
                        sink.write("\nCANCELLED: stopped from the page\n")
                        return CANCEL_EXIT, "cancelled"
                    sink.write(f"\nTIMEOUT after {timeout} s\n")
                    return 124, f"timed out after {timeout} s"
            sink.write(f"\nexit {code}\n")
            return code, None
        finally:
            sink.flush()
            CONTROL.note(child_pid=None)
            CONTROL.pump(log)


def _stop(process: subprocess.Popen, mark: str | None = None) -> None:
    """End the suite's whole process tree, and only then return (the caller then says "cancelled"): SIGTERM to every
    process of it, SIGKILL to whatever is left after ``STOP_GRACE_S``.

    WHY the whole tree and not the leader's group (round 3, bernini3d): stopping a spec run left its work running while
    the page said "cancelled in 31 s". bernini's harness starts each step with start_new_session=True, so the ruler and
    its browser driver were in sessions of their own, outside the group the stop signalled."""

    end_tree(process.pid, mark, leader=process)


def tree_mark() -> str:
    """This run's :data:`TREE_ENV` value: its registry process id, or this runner's own when it has none."""

    return CONTROL.process_id or f"pid-{os.getpid()}-{time.time_ns()}"


def _processes() -> dict[int, tuple[int, str]]:
    """Every live process: pid -> (parent pid, start). Linux reads /proc (start: its start time in clock ticks, so a
    reused pid is never taken for one seen before); elsewhere ``ps`` (no start). An exited process waiting to be
    reaped (a zombie) is left out: it has stopped."""

    out: dict[int, tuple[int, str]] = {}
    if sys.platform.startswith("linux"):
        for entry in os.scandir("/proc"):
            if not entry.name.isdigit():
                continue
            try:
                fields = Path(f"/proc/{entry.name}/stat").read_text().rsplit(")", 1)[1].split()
            except (OSError, IndexError):
                continue
            if len(fields) > 19 and fields[0] != "Z":
                out[int(entry.name)] = (int(fields[1]), fields[19])
        return out
    try:
        listed = subprocess.run(["ps", "-axo", "pid=,ppid=,stat="], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return out
    for row in listed.splitlines():
        parts = row.split()
        if len(parts) >= 3 and parts[0].isdigit() and parts[1].isdigit() and not parts[2].startswith("Z"):
            out[int(parts[0])] = (int(parts[1]), "")
    return out


def _marked(mark: str | None) -> set[int]:
    """The processes whose environment carries ``TREE_ENV=<mark>`` (Linux, this user's own processes; elsewhere none:
    the tree is then the leader's descendants)."""

    if not mark or not sys.platform.startswith("linux"):
        return set()
    needle = f"{TREE_ENV}={mark}".encode()
    found = set()
    for entry in os.scandir("/proc"):
        if not entry.name.isdigit():
            continue
        try:
            environ = Path(f"/proc/{entry.name}/environ").read_bytes()
        except OSError:
            continue
        if needle + b"\0" in environ or environ.endswith(needle) or environ.startswith(needle + b"\0"):
            found.add(int(entry.name))
    return found


def _members(known: dict[int, str], roots: Iterable[int], mark: str | None) -> dict[int, str]:
    """The tree now: the processes in ``known`` still running as the same process, every descendant of them and of
    ``roots`` (by parent pid), and every process carrying the mark. pid -> start. This process is never a member."""

    table = _processes()
    kids: dict[int, list[int]] = {}
    for pid, (ppid, _start) in table.items():
        kids.setdefault(ppid, []).append(pid)
    found: dict[int, str] = {pid: start for pid, start in known.items() if pid in table and table[pid][1] == start}
    todo = list(found) + [pid for pid in roots if pid in table]
    while todo:
        pid = todo.pop()
        if pid in table:
            found.setdefault(pid, table[pid][1])
        todo.extend(kid for kid in kids.get(pid, []) if kid not in found)
    for pid in _marked(mark) & set(table):
        found.setdefault(pid, table[pid][1])
    found.pop(os.getpid(), None)
    return found


def _signal_tree(members: dict[int, str], sig: int) -> None:
    """``sig`` to every member, and to every process group a member leads (a step's own session)."""

    mine = os.getpgrp()
    for pid in members:
        try:
            if os.getpgid(pid) == pid and pid != mine:
                os.killpg(pid, sig)
            os.kill(pid, sig)
        except (ProcessLookupError, PermissionError):
            pass


def end_tree(root: int | None, mark: str | None, leader: subprocess.Popen | None = None) -> list[int]:
    """Stop a process tree: ``root`` (a leader this process started, reaped here when given as ``leader``), its
    descendants and every process carrying ``mark``. SIGTERM first; SIGKILL to what is left after ``STOP_GRACE_S``;
    then wait up to ``KILL_WAIT_S`` until none is left. The tree is read before the first signal, while the leader
    still links its children, and again on every round (a child forked meanwhile, an orphan the leader left).
    Returns the pids still running at the end (none, unless the kernel would not let them go)."""

    roots = [root] if root else []
    members = _members({}, roots, mark)
    if root:
        try:
            os.killpg(root, signal.SIGTERM)          # the leader's own group first, as before (start_new_session)
        except (ProcessLookupError, PermissionError):
            pass
    _signal_tree(members, signal.SIGTERM)
    for sig, wait_s in ((None, STOP_GRACE_S), (signal.SIGKILL, KILL_WAIT_S)):
        if sig is not None and members:
            _signal_tree(members, sig)
        until = time.monotonic() + wait_s
        while True:
            if leader is not None:
                leader.poll()                        # reap it, so its zombie is not counted as running
            members = _members(members, roots if leader is None or leader.returncode is None else [], mark)
            if not members or time.monotonic() >= until:
                break
            if sig is not None:
                _signal_tree(members, sig)
            time.sleep(0.1)
        if not members:
            break
    if leader is not None:
        try:
            leader.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass
    return sorted(members)


def _features(pairs: Iterable[Any]) -> tuple[list[str], dict[str, str], dict[str, dict[str, str]]]:
    """``[[feature, purpose, bug?], ...]`` -> (the features in order, ``{feature: purpose}`` for those that have one,
    ``{feature: {bug, reported, source}}`` for those a reported bug links the check to)."""

    features: list[str] = []
    purposes: dict[str, str] = {}
    bugs: dict[str, dict[str, str]] = {}
    for pair in pairs or []:
        feature, purpose, bug = (tuple(pair) + (None, None))[:3] if isinstance(pair, (list, tuple)) else (pair, None, None)
        if feature not in features:
            features.append(feature)
        if isinstance(purpose, str) and purpose.strip() and feature not in purposes:
            purposes[feature] = purpose.strip()
        if isinstance(bug, dict) and bug.get("bug") and feature not in bugs:
            bugs[feature] = {key: str(bug.get(key) or "") for key in ("bug", "reported", "source")}
    return features, purposes, bugs


def _item(suite: Suite, native: str, title: str, file: str | None, line: int | None, pairs: Iterable[Any],
          status: str, duration: float | None, message: str | None, holder: bool = False,
          kept: Mapping[str, list[dict[str, Any]]] | None = None,
          retry: Mapping[str, Any] | None = None) -> dict[str, Any]:
    features, purposes, bugs = _features(pairs)
    kept = kept or {}
    row = {"schema": ITEM_SCHEMA, "item_id": f"{suite.id}:{native}", "title": title, "suite": suite.id,
           "file": file, "line": line, "features": features, "purposes": purposes,
           # a regression check carries the report it guards, per feature (docs/peps/0007, "Bugs")
           "bugs": bugs,
           # a check "has its purpose" when it is linked and every link says, in words, what it verifies
           "linked": bool(features), "with_purpose": bool(features) and all(f in purposes for f in features),
           "status": status,
           "success": True if status == "pass" else False if status in ("fail", "error") else None,
           "ran": status != "skip", "failed": status in ("fail", "error"), "skipped": status == "skip",
           "duration_s": duration, "message": (message or None) and message[-MESSAGE_MAX:],
           "failure_mode": status if status in ("fail", "error") else None, "facets": {"suite": suite.id},
           # what the test left behind (vibetracks/spec/artifacts.py): Allure's attachments and links, vt-kpi/1's media
           "attachments": list(kept.get("attachments") or []), "links": list(kept.get("links") or []),
           "media": list(kept.get("media") or [])}
    if holder:
        row["holder"] = True
    # the pytest plugin's attempt (pytest-rerunfailures) and failure hash, additive fields (docs/peps/0012 §6.4)
    for key in ("attempt", "failure_hash"):
        if retry and retry.get(key) is not None:
            row[key] = retry[key]
    return row


def _kept(art: Path, folder: str, extra: Iterable[Path] = ()) -> dict[str, list[dict[str, Any]]] | None:
    return artifacts.collect(art, folder, extra) if art.is_dir() else None


def run_unittest(suite: Suite, root: Path, log: Path, scratch: Path, art: Path,
                 debug: bool = False) -> tuple[list[dict[str, Any]], int | None, int, str | None]:
    out = scratch / f"{suite.id}.json"
    command = [sys.executable, "-m", "vibetracks.spec.unittest_json", "--start", suite.start or "tests",
               "--root", str(root), "--out", str(out)]
    code, problem = _execute(command, root, _env(root, _artifact_env(art, debug)), log, suite.timeout_s)
    try:
        result = json.loads(out.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return [], None, code, problem or "the runner wrote no result (see the log)"
    items = [_item(suite, row["id"], row.get("title") or row["id"], row.get("file"), row.get("line"),
                   row.get("features") or [], row.get("status") or "error", row.get("duration_s"), row.get("message"),
                   holder=bool(row.get("holder")), kept=_kept(art, artifacts.folder_for(row["id"])))
             for row in result.get("checks") or []]
    return items, (result.get("summary") or {}).get("tests_run"), code, problem


#: The pytest plugin's folder, put first on PYTHONPATH (it imports nothing from Vibe Tracks: spec/pytest_plugin).
PYTEST_PLUGIN_DIR = Path(__file__).resolve().parent / "pytest_plugin"


def _upward(top: Path, start: str | None) -> list[Path]:
    """The folders from the suite's start (a folder, or a file's folder) up to ``top``, nearest first."""

    here = top / start if start else top
    if here.suffix == ".py" or here.is_file():
        here = here.parent
    folders: list[Path] = []
    while True:
        folders.append(here)
        if here == top or not here.is_relative_to(top) or here == here.parent:
            break
        here = here.parent
    return folders if folders[-1] == top else folders + [top]


def suite_python(root: Path, start: str | None = None) -> str:
    """The interpreter a pytest suite runs under: the nearest ``.venv`` walking up from the suite's start folder to the
    checkout, then the same walk in the main checkout, else this Python.

    WHY the repo's own: its tests import its dependencies, which live in its environment, not in Vibe Tracks'. WHY the
    nearest, from the start folder: a monorepo may keep one uv env per package (``src/<package>/.venv``), and a root
    only lookup ran such a suite under the system Python, where none of its checks could import (P-02). WHY the main
    checkout too: a ``.venv`` is gitignored, so a lane worktree has none and shares its main checkout's."""

    tops = [root]
    try:
        common = subprocess.run(["git", "-C", str(root), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                capture_output=True, text=True, timeout=20).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        common = ""
    if common:
        real = Path(os.path.realpath(common))
        main = real.parent if real.name == ".git" else real
        if main != root:
            tops.append(main)
    for top in tops:
        for folder in _upward(top, start):
            for candidate in (folder / ".venv" / "bin" / "python", folder / ".venv" / "Scripts" / "python.exe"):
                if candidate.is_file():
                    return str(candidate)
    return sys.executable


IMPORT_ERROR = re.compile(r"\b(?:ModuleNotFoundError|ImportError): ([^\n]+)")
#: What the pytest plugin says of a test it collected that never ran (vibetracks/spec/pytest_plugin/vt_pytest_json.py,
#: ``pytest_sessionfinish``); tests/test_spec_runner_env.py runs a real pytest, so a change of words there goes red.
NEVER_RAN = "the test was collected and never reported an outcome"


def import_problem(items: Iterable[Mapping[str, Any]]) -> str | None:
    """``no test could import (…)`` when a suite run never ran a test because of an import, else None: every check
    failed at an import, or some did and pytest ran none of the others (it stops at a collection error).

    WHY: such a run is not "0 of N passed" about the code; the suite never ran (P-02: the wrong interpreter, a missing
    dependency), and the run's problem line says so where a person looks first. WHY the second form: it is how the
    real case looks (a monorepo package's suite under the system Python: a few test files failed at import, and every
    other test "never reported an outcome"), so the first form alone never fired on the run that motivated it.
    """

    reasons: list[str] = []
    never_ran = 0
    for item in items:
        message = item.get("message") or ""
        found = IMPORT_ERROR.findall(message) if item.get("failed") else []
        if found:
            reasons.append(found[-1].strip())
        elif item.get("failed") and message.strip() == NEVER_RAN:
            never_ran += 1
        else:
            return None
    if not reasons:
        return None
    unique = list(dict.fromkeys(reasons))
    text = f"no test could import ({'; '.join(unique[:3])}{f'; {len(unique) - 3} more' if len(unique) > 3 else ''})"
    if never_ran:
        text += (f": {len(reasons)} of {len(reasons) + never_ran} checks failed at import and pytest ran none of the "
                 f"other {never_ran}")
    return text


def run_pytest(suite: Suite, root: Path, log: Path, scratch: Path, art: Path,
               debug: bool = False) -> tuple[list[dict[str, Any]], int | None, int, str | None]:
    out = scratch / f"{suite.id}.json"
    env = _env(root, _artifact_env(art, debug))
    env["PYTHONPATH"] = os.pathsep.join([str(PYTEST_PLUGIN_DIR), env["PYTHONPATH"]])
    command = [suite_python(root, suite.start), "-m", "pytest", "-p", "vt_pytest_json", f"--vt-json={out}", "-p",
               "no:cacheprovider", "-q", "--rootdir", str(root), suite.start or "tests"]
    code, problem = _execute(command, root, env, log, suite.timeout_s)
    try:
        result = json.loads(out.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return [], None, code, problem or "pytest wrote no result (is pytest installed in the repo's environment? see the log)"
    if code == 5 and not result.get("checks"):
        problem = problem or f"pytest collected no tests under {suite.start}"
    items = [_item(suite, row["id"], row.get("title") or row["id"], row.get("file"), row.get("line"),
                   row.get("features") or [], row.get("status") or "error", row.get("duration_s"), row.get("message"),
                   holder=bool(row.get("holder")), kept=_kept(art, artifacts.folder_for(row["id"])), retry=row)
             for row in result.get("checks") or []]
    return items, (result.get("summary") or {}).get("tests_run"), code, problem


VITEST_STATUS = {"passed": "pass", "failed": "fail", "skipped": "skip", "pending": "skip", "todo": "skip"}


def _sanitize(text: str) -> str:
    """Storybook's id sanitizer: lowercase, every run of other characters one '-'."""

    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]", "-", text.lower())).strip("-")


def _failure_shots(art: Path) -> dict[tuple[str, str], Path]:
    """Vitest's failure screenshots: ``<attachmentsDir>/failure-screenshots/<file name>/<full test name>.png``, every
    non-word character of the name a '-' (@vitest/browser's tester)."""

    found: dict[tuple[str, str], Path] = {}
    base = art / "failure-screenshots"
    if base.is_dir():
        for path in base.glob("*/*.png"):
            found[(path.parent.name, path.stem)] = path
    return found


def run_vitest(suite: Suite, root: Path, log: Path, scratch: Path, art: Path,
               debug: bool = False) -> tuple[list[dict[str, Any]], int | None, int, str | None]:
    package = root / (suite.dir or ".")
    binary = package / "node_modules/.bin/vitest"
    if not binary.exists():
        with open(log, "a", encoding="utf-8") as sink:
            sink.write(f"{binary} is missing: run `npm ci` in {package} first\n")
        return [], None, 127, f"{suite.dir}/node_modules is not installed (npm ci)"
    out = scratch / f"{suite.id}.json"
    # WHY --attachmentsDir: Vitest's browser mode screenshots every failing test there (screenshotFailures is on by
    # default in headless), so a red story shows what it looked like; a story's debug screenshot goes beside it.
    # WHY inside the package first: Vite's server.fs boundary refuses a browser-mode write outside the package
    # ("Access denied to …", measured Oct 16), so Vitest writes under node_modules/.cache and the files move after.
    near = package / "node_modules" / ".cache" / "vt-spec" / art.name
    command = [str(binary), "run", *([f"--project={suite.project}"] if suite.project else []),
               "--reporter=default", "--reporter=json", f"--outputFile.json={out}", f"--attachmentsDir={near}"]
    try:
        code, problem = _execute(command, package, _env(root, [*suite.env, *_artifact_env(near, debug, vite=True)]),
                                 log, suite.timeout_s)
    finally:
        if near.is_dir():
            for entry in near.iterdir():
                shutil.move(str(entry), str(art / entry.name))
            shutil.rmtree(near, ignore_errors=True)
    try:
        report = json.loads(out.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return [], None, code, problem or "vitest wrote no JSON report (see the log)"
    items: list[dict[str, Any]] = []
    marks_cache: dict[str, dict[str, Any]] = {}
    marks_problems: list[str] = []
    shots = _failure_shots(art)
    for result in report.get("testResults") or []:
        path = Path(result.get("name") or "")
        try:
            relative = path.resolve().relative_to(root).as_posix()
        except ValueError:
            relative = str(path)
        if relative not in marks_cache:
            try:
                marks_cache[relative] = story_marks(path.read_text(encoding="utf-8"))
            except OSError:
                marks_cache[relative] = {"file": [], "stories": {}}
            except ValueError as error:   # a bug= mark missing its reported/source: said, never silently dropped
                marks_cache[relative] = {"file": [], "stories": {}}
                marks_problems.append(f"{relative}: {error}")
        marks = marks_cache[relative]
        by_id = {_sanitize(story_name(export)): (export, entry) for export, entry in marks["stories"].items()}
        assertions = result.get("assertionResults") or []
        if not assertions and result.get("status") == "failed":
            items.append(_item(suite, f"{relative}::(file)", f"{path.name} did not load", relative, None, [],
                               "error", None, result.get("message"), holder=True))
        for assertion in assertions:
            story_id = ((assertion.get("meta") or {}).get("storyId") or "")
            export, entry = by_id.get(story_id.split("--", 1)[-1], (None, None))
            title = assertion.get("title") or assertion.get("fullName") or story_id
            native = f"{relative}::{story_id or assertion.get('fullName')}"
            features = (entry or {}).get("features") if entry else marks["file"]
            duration = assertion.get("duration")
            names = [*(assertion.get("ancestorTitles") or []), assertion.get("title") or ""]
            extra = [shots[key] for key in {(path.name, re.sub(r"\W", "-", joined, flags=re.ASCII))
                                            for joined in (" > ".join(names), assertion.get("fullName") or "")}
                     if key in shots]
            items.append(_item(suite, native, title, relative, (entry or {}).get("line"), features,
                               VITEST_STATUS.get(assertion.get("status"), "error"),
                               round(duration / 1000.0, 4) if isinstance(duration, (int, float)) else None,
                               "\n".join(assertion.get("failureMessages") or []) or None,
                               kept=_kept(art, story_id or artifacts.folder_for(native), extra)))
    return items, report.get("numTotalTests"), code, "; ".join(filter(None, [problem, *marks_problems])) or None


def _uv() -> str | None:
    found = shutil.which("uv")
    if found:
        return found
    fallback = Path.home() / ".local/bin/uv"
    return str(fallback) if fallback.exists() else None


def _node() -> str | None:
    return shutil.which("node")


#: An ``.mjs`` harness's own report line (tests/browser/*.mjs: ``console.log(`${ok ? 'ok  ' : 'FAIL'} ${message}`)``).
CONSOLE_CHECK = re.compile(r"^(ok  |FAIL) (.*)$")


def console_results(text: str) -> list[dict[str, Any]]:
    """The ``ok  <check>`` / ``FAIL <check>`` lines of a harness's output as ``--json``'s ``results``.

    WHY: the bundle-page harnesses report on the console, the way a person runs them (``node tests/browser/x.mjs``);
    reading that report is what lets the runner use them as they are (P-05). A harness that writes ``--json`` wins."""

    found = []
    for line in text.splitlines():
        match = CONSOLE_CHECK.match(line)
        if match and match.group(2).strip():
            found.append({"name": match.group(2).strip(), "ok": match.group(1) == "ok  "})
    return found


def _since(log: Path, offset: int) -> str:
    """What ``log`` gained after ``offset``: one harness's own output (every harness of a suite shares the log)."""

    try:
        with open(log, "rb") as handle:
            handle.seek(offset)
            return handle.read().decode("utf-8", errors="replace")
    except OSError:
        return ""


def run_harness(suite: Suite, root: Path, log: Path, scratch: Path, url: str, art: Path,
                debug: bool = False) -> tuple[list[dict[str, Any]], int | None, int, str | None]:
    uv = _uv()
    if uv is None and all(f.endswith(".py") for f in suite.files):
        return [], None, 127, "uv is not installed (the browser harnesses run under uv with Playwright)"
    items: list[dict[str, Any]] = []
    reported = 0
    worst_code = 0
    problems: list[str] = []
    for relative in suite.files:
        if CONTROL.cancelled:
            break
        path = root / relative
        stem = Path(relative).stem
        out = scratch / f"{suite.id}-{stem}.json"
        node_harness = relative.endswith(".mjs")
        tool = _node() if node_harness else uv
        if tool is None:
            why = ("node is not installed (an .mjs harness runs under node)" if node_harness
                   else "uv is not installed (a .py harness runs under uv with Playwright)")
            problems.append(why)
            worst_code = worst_code or 127
            items.append(_item(suite, f"{stem}::(harness)", f"{stem} did not run", relative, None, [], "error", None,
                               why, holder=True))
            continue
        if node_harness:
            # WHY a free lane port in VT_PORT: the bundle-page harnesses start their own vt serve there and refuse a
            # port that already answers; VT_URL is the lane page when one is up, for a harness that wants it
            marks: list = []
            command = [tool, str(path), "--json", str(out)]
            extra = [("VT_PORT", str(lane_port()))] + ([("VT_URL", url)] if url else [])
        else:
            try:
                marks = harness_marks(path)
            except ValueError as error:
                marks, problems = [], problems + [str(error)]
            command = [tool, "run", "--no-project", "--with", PLAYWRIGHT, "python", str(path), url, "--json", str(out)]
            extra = []
        try:
            offset = log.stat().st_size
        except OSError:
            offset = 0
        code, problem = _execute(command, root, _env(root, [*_artifact_env(art, debug), *extra]), log,
                                 suite.timeout_s)
        worst_code = worst_code or code
        output = _since(log, offset)
        try:
            report = json.loads(out.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            found = console_results(output) if node_harness else []
            if not found:
                skipped = next((line for line in reversed(output.splitlines()) if line.startswith("SKIP")), None)
                status = "skip" if skipped and code == 0 else "error"
                items.append(_item(suite, f"{stem}::(harness)", f"{stem} did not report", relative, None, [], status,
                                   None, skipped or problem or f"exit {code}: no --json report (see the log)",
                                   holder=True))
                continue
            report = {"results": found}
        seen: dict[str, int] = {}
        results = [r for r in report.get("results") or [] if isinstance(r, dict)]
        for result in results:
            name = str(result.get("name") or "")
            seen[name] = seen.get(name, 0) + 1
            label = name + (f" #{seen[name]}" if seen[name] > 1 else "")
            native = f"{stem}::{label}"
            ok = bool(result.get("ok"))
            items.append(_item(suite, native, name, relative, None, harness_features(marks, name),
                               "pass" if ok else "fail", None, None if ok else (result.get("detail") or "failed"),
                               kept=_kept(art, f"{stem}/{artifacts.folder_for(label)}")))
            reported += 1
        if node_harness and code not in (0, CANCEL_EXIT) and all(r.get("ok") for r in results):
            # a crash after its checks is never hidden behind their greens
            items.append(_item(suite, f"{stem}::(exit)", f"{stem} exited {code} after its checks", relative, None,
                               [], "error", None, problem or f"exit {code} (see the log)", holder=True))
    return items, reported, worst_code, "; ".join(problems) or None


# ------------------------------------------------------------------------------------------------ the producer files

def _append(path: Path, rows: Iterable[Mapping[str, Any]]) -> None:
    with open(path, "a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")


def _write_atomic(path: Path, text: str) -> None:
    # WHY files.write_atomic and not mkstemp: mkstemp's 0600 made the producer folder unreadable to anyone but its
    # writer (P-03); the mode follows the umask, like the files this runner appends to
    write_atomic(path, text)


def health_kpis(config: SpecConfig) -> list[dict[str, Any]]:
    """The health KPIs over the test history (docs/peps/0012 §2.2): L0 ``main_green``, four L1s beside the old L0.

    WHY ``aggregate: null``: each is a share of commits, a median or a count of tests over the history grid, never a
    sum over runs, so no slice can recompute it (PEP 0005: shown only on the points the producer writes). WHY a target
    line and no gate on ``main_green`` (Zach, Oct 25: "working towards like 100% green at all times"): a gate would be
    red most days; the line shows the way."""

    branch = config.branch or "the release branch"
    window = f"the newest {grid_mod.WINDOW} first-parent commits of {branch}"
    decided = "a decided commit is green, broken or red only because of a flake (docs/peps/0012 §1)"
    rows = [
        ("main_green", "Main commits green", 0, None, "higher", 1.0, "percent",
         f"Of the decided commits among {window}, the share that is green: every declared suite ran there on a clean "
         "checkout and no test failed or flaked. Only release runs count; a lane run never moves it.",
         f"green / (green + broken + flaky_only) over {window}"),
        ("red_broken", "Red because broken", 1, "main_green", "lower", 0, "percent",
         f"Of the decided commits among {window}, the share where a test failed in every release run at that commit.",
         f"broken / decided over {window}; {decided}"),
        ("red_flaky_only", "Red only because of a flake", 1, "main_green", "lower", 0, "percent",
         f"Of the decided commits among {window}, the share red only because a test both passed and failed there.",
         f"flaky_only / decided over {window}"),
        ("time_to_signal_min", "Time to signal, median", 1, "main_green", "lower", None, None,
         f"Minutes from a commit to the start of its first release run, the median over the decided commits among "
         f"{window}.", "median over decided commits of (first release run's start − commit time), minutes"),
        ("flaky_tests", "Flaky tests", 1, "main_green", "lower", 0, None,
         f"Tests that both passed and failed at one commit, among {window}.",
         f"tests with at least one flaky cell over {window}"),
    ]
    out = []
    for kpi_id, title, level, parent, direction, target, fmt, description, formula in rows:
        entry = {"id": kpi_id, "title": title, "unit": "min" if kpi_id == "time_to_signal_min" else "",
                 "direction": direction, "level": level, "parent": parent, "target": target, "computed_from": "runs",
                 "scale": "linear", "description": description, "formula": formula, "facets": [], "aggregate": None}
        if fmt:
            entry["format"] = fmt
        out.append(entry)
    return out


def catalog(config: SpecConfig) -> dict[str, Any]:
    """The producer's catalog: L0 ``main_green`` and the health KPIs (docs/peps/0012 §2.2); L1 ``checks_passing``,
    each suite's passing share and ``checks_with_purpose``.

    WHY ``checks_passing`` is L1 now (PEP 0012 §6.3): the headline is whether main's commits are green, a target line
    at 100%; the share of the latest run's checks that pass is one of the reasons beneath it."""

    health = health_kpis(config)
    kpis = [health[0], {
        "id": "checks_passing", "title": "Checks passing", "unit": "", "direction": "higher", "level": 1,
        "parent": "main_green", "target": 1.0, "computed_from": "runs", "scale": "linear", "format": "percent",
        "description": f"Of the tests that ran in each suite's latest run, the share that passed. Every test is "
                       f"{config.track}'s own; a test proves the features its marker names, for the purpose it says "
                       "(docs/peps/0007).",
        "formula": "Σ passed / Σ run over the latest run of each suite (a skipped test is not run)",
        "facets": ["suite", "area", "feature"],
        "aggregate": {"op": "ratio", "num": "passed", "den": "run", "times": 1, "stratify_by": None},
    }, *health[1:]]
    for suite in config.suites.values():
        kpis.append({
            "id": f"passing_{suite.id}", "title": f"{suite.title} passing", "unit": "", "direction": "higher",
            "level": 1, "parent": "checks_passing", "target": 1.0, "computed_from": "runs", "scale": "linear",
            "format": "percent", "description": f"Passed / run in the latest run of the {suite.id} suite ({suite.runner}).",
            "formula": f"passed / run, suite {suite.id}", "facets": ["suite"],
        })
    kpis.append({
        "id": "checks_with_purpose", "title": "Tests with a purpose", "unit": "", "direction": "higher", "level": 1,
        "parent": "checks_passing", "target": None, "computed_from": "runs", "scale": "linear", "format": "percent",
        "description": "The share of tests linked to a feature with the test's purpose in words beside it "
                       "(@proves(..., purpose=), a story's parameters.proves, a harness check's own name). An unlinked "
                       "test, or a link with no purpose, does not count.",
        "formula": "Σ with_purpose / Σ checks over the latest run of each suite",
        "facets": ["suite"],
        "aggregate": {"op": "ratio", "num": "with_purpose", "den": "checks", "times": 1, "stratify_by": None},
    })
    for kpi in kpis:
        # WHY: only release runs (a clean checkout of the release branch) count; a lane run's points carry role
        # "lane" and are shown, never read as the track's number (PEP 0011 §2.1, §2.2)
        kpi["headline_role"] = "release"
    return {"schema": "vt-kpi-catalog/1", "unit_of_iteration": "run", "title": f"{config.track} tests (spec run)",
            "kpis": kpis, "gates": [],
            "item_metrics": {"run": "ran", "passed": "success", "failed": "failed", "skipped": "skipped",
                             "checks": "1", "with_purpose": "with_purpose"},
            "marks": {"shape_by": "lane", "legend": {"filled": "clean tree", "hollow": "dirty tree (a claim)"}}}


def _ratio(good: int, total: int) -> float | None:
    return good / total if total else None


def series_points(config: SpecConfig, out: Path, t: str, target: str,
                  fresh: Iterable[str] | None = None, channel: str = "lane",
                  runs: Mapping[str, dict[str, Any]] | None = None, run_t: str | None = None) -> list[dict[str, Any]]:
    """The L0 point, the L1 points (tests with a purpose, and each suite run in this invocation: ``fresh`` run ids,
    default all) and the L0 sliced by feature and area, all over each suite's latest run.

    Every point carries ``labels.role``: the invocation's channel. A ``release`` invocation's points are computed over
    each suite's latest *release* run only, so a lane run never leaks into a number that counts; a lane invocation's
    are over the latest runs of either kind, and the catalog's ``headline_role: release`` keeps them out of the
    headline (PEP 0011 §2.2, "Which points count").

    A historical invocation (PEP 0012 §6.1) passes ``runs``, its own rows by suite, so its points are about its commit
    alone, and ``run_t``, the run's own time, kept in each point's ``source`` beside ``t`` = the commit's time."""

    latest = dict(runs) if runs is not None else latest_runs(out, config.suites,
                                                             channel="release" if channel == "release" else None,
                                                             release_branch=config.branch, root=config.root)
    if not latest:
        return []
    index = feature_index(config)
    live = {fid: f for fid, f in index["features"].items() if not f["archived"]}
    passed = ran = checks = with_purpose = 0
    dirty = False
    shas = set()
    suite_points: list[dict[str, Any]] = []
    by_feature: dict[str, list[int]] = {}
    by_area: dict[str, list[int]] = {}
    for suite_id, run in latest.items():
        metrics = run.get("metrics") or {}
        facets = run.get("facets") or {}
        passed += int(metrics.get("passed") or 0)
        ran += int(metrics.get("run") or 0)
        checks += int(metrics.get("checks") or 0)
        with_purpose += int(metrics.get("with_purpose") or 0)
        dirty = dirty or bool(facets.get("dirty"))
        shas.add(facets.get("sha"))
        # WHY only the suites run now: the series is append-only, and a suite not re-run already has its point
        if fresh is None or run.get("run_id") in set(fresh):
            suite_points.append({"schema": "vt-kpi-point/1", "kpi": f"passing_{suite_id}", "t": run.get("t"),
                                 "value": _ratio(int(metrics.get("passed") or 0), int(metrics.get("run") or 0)),
                                 "n": int(metrics.get("run") or 0),
                                 "status": "estimate" if facets.get("dirty") else "measured",
                                 "labels": {"lane": suite_id, "target": facets.get("target"),
                                            "role": run_channel(run, config.branch)},
                                 "source": {"code_sha": facets.get("sha"), "run_ids": [run.get("run_id")],
                                            **({"run_t": facets["run_t"]} if facets.get("run_t") else {})}})
        for item in run_items(out, run):
            if not item.get("ran"):
                continue
            linked = [fid for fid in item.get("features") or [] if fid in live]
            # every area of every feature it proves, as a set: a test counts once per area, never twice in one
            areas = {area for fid in linked for area in (live[fid]["areas"] or [OTHER_AREA])}
            for key, table in [(fid, by_feature) for fid in linked] + [(a, by_area) for a in areas]:
                cell = table.setdefault(key, [0, 0])
                cell[0] += 1 if item.get("success") else 0
                cell[1] += 1
    source = {"code_sha": ",".join(sorted(s for s in shas if s)) or None,
              "run_ids": [run.get("run_id") for run in latest.values()], "dirty": dirty}
    if run_t:
        source["run_t"] = run_t
    labels = {"lane": "spec", "target": target, "role": channel}
    status = "estimate" if dirty else "measured"

    def point(kpi: str, value: float | None, n: int, slice_: dict[str, str] | None = None) -> dict[str, Any]:
        row = {"schema": "vt-kpi-point/1", "kpi": kpi, "t": t, "value": value, "n": n, "status": status,
               "labels": labels, "source": source}
        if slice_:
            row["slice"] = slice_
        return row

    points = [point("checks_passing", _ratio(passed, ran), ran), *suite_points,
              point("checks_with_purpose", _ratio(with_purpose, checks), checks)]
    for facet, table in (("feature", by_feature), ("area", by_area)):
        for key, (good, total) in sorted(table.items()):
            points.append(point("checks_passing", _ratio(good, total), total, {facet: key}))
    return points


# ------------------------------------------------------------------------------------------------ the run

def run_spec(config: SpecConfig, suites: list[str], target: str = "lane", say=print,
             mode: str = "headless", history: bool = True) -> dict[str, Any]:
    """Run ``suites`` of ``config`` and write the producer files; returns ``{run_ids, rows, head, cancelled}``.

    ``history=False`` (``run_backfill``, per commit) leaves the history grid, its health points and the feature tree to
    the caller, which writes them once for the whole batch (PEP 0012 §6.1)."""

    if mode not in artifacts.MODES:
        raise ValueError(f"mode must be one of {', '.join(artifacts.MODES)}, not {mode!r}")
    out = config.out
    for sub in ("items", "logs", "artifacts"):
        (out / sub).mkdir(parents=True, exist_ok=True)
    with held(out, f"spec run {' '.join(suites)} --target {target} --mode {mode} in {config.root}"):
        head = head_of(config.root)
        head["channel"], why = channel_of(head, config.branch, config.root)
        say(why)
        commit_t = historical_t(config.root, head, config.branch)
        if commit_t:
            say(f"historical run: {head['sha'][:12]} is not {config.branch}'s tip, so its rows and points carry the "
                f"commit's time ({commit_t}) and the run's own time as run_t")
        stamp = datetime.now().astimezone().strftime("%Y%m%dT%H%M%S")
        invocation = f"spec-{stamp}-{(head['sha'] or 'nohead')[:8]}"
        line = head_line(head["sha"], head["dirty"])
        rows: list[dict[str, Any]] = []
        needs_page = any(config.suites[s].needs_target for s in suites)
        target_name = target if target in ("lane", "preview") else "url"
        server_log = out / "logs" / f"{invocation}-lane.txt"
        # the registry record's live view of the run (docs/peps/0007, "Processes"): what runs now, what is done
        progress: dict[str, Any] = {"suite": None, "suite_started_at": None, "done": [], "passed": 0, "failed": 0,
                                    "skipped": 0, "run": 0}
        CONTROL.note(head_line=line, invocation=invocation, progress=progress)
        try:
            with tempfile.TemporaryDirectory(prefix="vt-spec-") as scratch_dir, ExitStack() as stack:
                url = None
                if needs_page:
                    if target == "lane":
                        server_log.write_text(line + "\n", encoding="utf-8")
                        stack.callback(say, "lane page stopped")
                        url = stack.enter_context(lane_server(config.root, server_log, scratch=Path(scratch_dir)))
                        say(f"lane page up (vt serve over the fixture bundle): {url}")
                    else:
                        url = PREVIEW_URL if target == "preview" else check_url(target)
                for suite_id in suites:
                    if CONTROL.cancelled:
                        break
                    row = _run_suite(config, suite_id, mode, Path(scratch_dir), url, line, invocation, target_name,
                                     head, progress, say, commit_t=commit_t)
                    if row is None:
                        break
                    rows.append(row)
                    CONTROL.note(progress=progress, run_ids=[r["run_id"] for r in rows])
        except Cancelled as error:
            say(f"cancelled: {error}")
        if CONTROL.cancelled:
            say(f"cancelled: {len(rows)} of {len(suites)} suite run(s) finished and were kept")
        _write_atomic(out / "kpi_catalog.json", json.dumps(catalog(config), ensure_ascii=False, indent=1))
        artifacts.prune(out / "artifacts", keep=[run.get("run_id") for run in
                                                 latest_runs(out, config.suites, release_branch=config.branch,
                                                             root=config.root).values()])
        if rows or not CONTROL.cancelled:
            own = {row["facets"]["suite"]: row for row in rows} if commit_t else None
            _append(out / "kpi_series.jsonl", series_points(config, out, commit_t or now_iso(), target_name,
                                                            fresh=[row["run_id"] for row in rows],
                                                            channel=head["channel"], runs=own,
                                                            run_t=rows[0]["facets"].get("run_t") if own else None))
        if history:
            write_health(config, say)
            # WHY here, after every run: the bundle's spec.tree is a ref to this file, and vt serve never computes a
            # tree (PEP 0011 §6, contract C(3)); without it the Spec tab has nothing to show (P-01)
            write_spec_tree(config, say)
    return {"invocation": invocation, "head": head, "head_line": line, "rows": rows, "out": str(out), "mode": mode,
            "cancelled": CONTROL.cancelled}


def write_spec_tree(config: SpecConfig, say=print) -> None:
    """``tree.json``, the release's spec with each suite's latest run; a tree that cannot be built is said, never fatal.

    WHY the release's spec even after a lane run (Q-03): the tree is the track's spec, and a lane's results are runs
    (each suite's latest, labelled lane), never the spec."""

    try:
        tree_path, written, source = write_tree(config)
        say(f"feature tree {'written' if written else 'unchanged'}: {tree_path.name}, {source} (the release "
            "checkout's), with each suite's latest run")
    except SpecError as error:
        say(f"feature tree not written: {error}; tree.json is the release checkout's spec only, and this run is "
            "kept as a run")
    except Exception as error:  # noqa: BLE001 - a tree that cannot be built never costs the run its results
        say(f"feature tree not written: {type(error).__name__}: {error}")


def _run_suite(config: SpecConfig, suite_id: str, mode: str, scratch: Path, url: str | None, line: str,
               invocation: str, target_name: str, head: Mapping[str, Any], progress: dict[str, Any],
               say, commit_t: str | None = None) -> dict[str, Any] | None:
    """One suite run: its log, items and row (appended to the table). None when it was cancelled part way.

    ``commit_t``: a historical run's commit time, the row's ``t``; the run's own start goes in ``facets.run_t``."""

    debug = mode == "debug"
    out = config.out
    suite = config.suites[suite_id]
    run_id = f"{invocation}-{suite_id}"
    log = out / "logs" / f"{run_id}.txt"
    log.write_text(f"{line}\nsuite {suite_id} ({suite.runner}) · target "
                   f"{(url or 'headless') if suite.needs_target else 'headless'} · mode {mode} · "
                   f"{config.root}\n", encoding="utf-8")
    art = out / "artifacts" / run_id
    art.mkdir(parents=True, exist_ok=True)
    t = now_iso()
    say(f"{suite_id}: running ({suite.runner}{', debug' if debug else ''})…")
    progress.update(suite=suite_id, suite_started_at=t)
    CONTROL.note(progress=progress)
    started = time.monotonic()
    if suite.runner == "unittest":
        items, reported, code, problem = run_unittest(suite, config.root, log, scratch, art, debug)
    elif suite.runner == "pytest":
        items, reported, code, problem = run_pytest(suite, config.root, log, scratch, art, debug)
    elif suite.runner == "vitest":
        items, reported, code, problem = run_vitest(suite, config.root, log, scratch, art, debug)
    else:
        items, reported, code, problem = run_harness(suite, config.root, log, scratch, url or "", art, debug)
    # WHY portable: item rows travel to every machine of the space and into exports, and a /home/<user>/ path names a
    # machine and a person (the export's leak scan refuses a share for one). The checkout's paths become relative,
    # any other its basename "(outside the repo)", in a traceback too (P-04). The suite's log keeps its raw output.
    items = [portable(item, config.root) for item in items]
    problem = portable_text(problem, config.root) if problem else problem
    unimportable = import_problem(items)
    if unimportable:
        problem = f"{problem}; {unimportable}" if problem else unimportable
    if not any(art.iterdir()):
        art.rmdir()                  # nothing kept: no empty folder per headless run
    progress.update(suite=None, suite_started_at=None)
    if CONTROL.cancelled:
        # WHY no row: a suite's latest run defines its set of tests (docs/peps/0007), so a partial run would hide the
        # tests it never reached; its log stays
        say(f"{suite_id}: cancelled after {round(time.monotonic() - started, 1)} s; its partial log stays "
            f"({log.name}), no result row")
        CONTROL.note(progress=progress)
        return None
    duration = round(time.monotonic() - started, 2)
    item_path = out / "items" / f"{run_id}.jsonl"
    # WHY failing first: the KPI drill-down (docs/peps/0005) lists a run's items in file order, so the tests that
    # failed lead it; otherwise the suite's own order
    ordered = sorted(items, key=lambda i: 0 if i["failed"] else 1)
    _write_atomic(item_path, "".join(json.dumps(i, ensure_ascii=False, separators=(",", ":")) + "\n" for i in ordered))
    metrics = {"run": sum(1 for i in items if i["ran"]),
               "passed": sum(1 for i in items if i["status"] == "pass"),
               "failed": sum(1 for i in items if i["failed"]),
               "skipped": sum(1 for i in items if i["skipped"]), "checks": len(items),
               "linked": sum(1 for i in items if i["linked"]),
               "with_purpose": sum(1 for i in items if i["with_purpose"]), "duration_s": duration}
    row = {"schema": "vt-run/1", "run_id": run_id, "t": commit_t or t,
           "facets": {"suite": suite_id, "channel": head["channel"],
                      "target": target_name if suite.needs_target else "headless",
                      "sha": (head["sha"] or "")[:12] or None, "dirty": head["dirty"],
                      "branch": head["branch"], "lane": suite_id, "mode": mode,
                      **({"run_t": t} if commit_t else {})},
           "metrics": metrics,
           "items": {"path": f"items/{run_id}.jsonl", "schema": ITEM_SCHEMA, "n": len(items)},
           "head": head["sha"], "head_line": line, "log": f"logs/{run_id}.txt",
           "exit_code": code, "reported": reported, "problem": problem,
           "url": url if suite.needs_target else None, "invocation": invocation, "mode": mode,
           "artifacts": f"artifacts/{run_id}" if art.is_dir() else None}
    # red first (docs/peps/0007): a bug test's first red and first green, before the row joins the table
    history.update(out, config.root, row, ordered, read_jsonl(out / "runs_table.jsonl"),
                   lambda run: run_items(out, run), release_branch=config.branch)
    _append(out / "runs_table.jsonl", [row])
    for key in ("passed", "failed", "skipped", "run"):
        progress[key] += int(metrics[key])
    progress["done"].append({"suite": suite_id, "run_id": run_id, "passed": metrics["passed"],
                             "failed": metrics["failed"], "skipped": metrics["skipped"], "run": metrics["run"],
                             "duration_s": duration, "problem": problem})
    say(f"{suite_id}: {metrics['passed']}/{metrics['run']} passed, {metrics['skipped']} skipped, "
        f"{len(items)} checks (the suite reported {reported}) in {duration} s"
        + (f" · {problem}" if problem else ""))
    return row


# ------------------------------------------------------------------------------------------------ the test history

def history_grid(config: SpecConfig, generated_at: str | None = None) -> dict[str, Any] | None:
    """vt-spec-history-grid/1 for ``config``: its runs table and the release runs' items over the release branch's
    newest first-parent commits (read in ``config.root``: a lane worktree shares its refs). None without a release
    branch: then no run counts."""

    if not config.branch:
        return None
    out = config.out
    commits = grid_mod.first_parent(config.root, config.branch, grid_mod.WINDOW)
    shas = {commit["sha"][:grid_mod.SHA_LEN] for commit in commits}
    runs = read_jsonl(out / "runs_table.jsonl")
    items = {run["run_id"]: run_items(out, run) for run in runs
             if isinstance(run.get("run_id"), str) and run_channel(run, config.branch) == "release"
             and str((run.get("facets") or {}).get("sha") or "")[:grid_mod.SHA_LEN] in shas}
    # WHY each row's own channel facet: a row written before runs carried one is read as tree.py run_channel reads it
    rows = [{**run, "facets": {**(run.get("facets") or {}), "channel": run_channel(run, config.branch)}} for run in runs]
    return grid_mod.build_grid(commits, rows, items, grid_mod.WINDOW, suites=list(config.suites),
                               branch=config.branch, generated_at=generated_at)


def write_history(config: SpecConfig, generated_at: str | None = None) -> tuple[Path, bool, dict[str, Any]] | None:
    """Write ``<results>/history_grid.json`` atomically, only when its content changes (``generated_at`` aside: PEP
    0012 §6.2, so folder-sync uploads only real changes); ``(path, written, grid)``, None without a release branch."""

    grid = history_grid(config, generated_at)
    if grid is None:
        return None
    path = config.out / grid_mod.GRID_FILE
    text = json.dumps(grid, ensure_ascii=False, separators=(",", ":")) + "\n"
    try:
        before = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        before = None
    content = (lambda doc: {k: v for k, v in doc.items() if k != "generated_at"} if isinstance(doc, dict) else doc)
    if before is not None and content(before) == content(json.loads(text)):
        return path, False, grid
    config.out.mkdir(parents=True, exist_ok=True)
    _write_atomic(path, text)
    return path, True, grid


def write_health(config: SpecConfig, say=print) -> list[dict[str, Any]]:
    """Rewrite the history grid when it changed and append one batch of health points (PEP 0012 §2.2); the points."""

    try:
        written = write_history(config)
    except Exception as error:  # noqa: BLE001 - history that cannot be built never costs a run its results
        say(f"test history not written: {type(error).__name__}: {error}")
        return []
    if written is None:
        say("test history not written: this repo has no release branch (vibe-spec.branch), so no run counts")
        return []
    path, changed, grid = written
    points = grid_mod.health_points(grid, now_iso())
    _append(config.out / "kpi_series.jsonl", points)
    green = next(p for p in points if p["kpi"] == "main_green")
    share = "not measured" if green["value"] is None else format(green["value"], ".0%")
    say(f"test history {'written' if changed else 'unchanged'}: {path.name}, {len(grid['commits'])} commits of "
        f"{config.branch}; main green {share} over {green['n']} decided")
    return points


# ------------------------------------------------------------------------------------------------ backfill

#: The GPU lock the machine's GPU jobs share (bam_ws grasp_bench, ``GPU_LOCK_PATH``).
GPU_LOCK = Path(".local") / "state" / "bam-gpu.lock"


def backfill_home() -> Path:
    """Where backfill worktrees live: ``~/.cache/vibetracks/backfill`` (PEP 0012 §6.7), never inside the repo."""

    return Path.home() / ".cache" / "vibetracks" / "backfill"


@contextmanager
def gpu_held(say=print) -> Iterator[None]:
    """``~/.local/state/bam-gpu.lock`` held (``flock``, waiting) for a suite that uses the GPU."""

    path = Path.home() / GPU_LOCK
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+", encoding="utf-8") as handle:
        say(f"waiting for {path}…")
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def _git_run(root: Path, *args: str) -> subprocess.CompletedProcess:
    # WHY GIT_OPTIONAL_LOCKS=0 and no hooks: a backfill must never take the main checkout's index.lock, and a
    # post-checkout hook must never run in a throwaway worktree (PEP 0012 §6.7)
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0")
    return subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "-C", str(root), *args], capture_output=True,
                          text=True, timeout=600, env=env)


def backfill_plan(config: SpecConfig, commits: int | None = None) -> list[tuple[dict[str, Any], list[str]]]:
    """``[(commit, suites with no release run there), ...]``, oldest first, over the newest ``commits`` first-parent
    commits (default the history window). A commit every suite already has a release run at is left out (idempotent)."""

    line = grid_mod.first_parent(config.root, config.branch, commits or grid_mod.WINDOW)
    have = {(str((row.get("facets") or {}).get("sha") or "")[:grid_mod.SHA_LEN], (row.get("facets") or {}).get("suite"))
            for row in read_jsonl(config.out / "runs_table.jsonl") if run_channel(row, config.branch) == "release"}
    plan = []
    for commit in line:
        missing = [suite for suite in config.suites if (commit["sha"][:grid_mod.SHA_LEN], suite) not in have]
        if missing:
            plan.append((commit, missing))
    return plan


def _repo_id(config: SpecConfig) -> str:
    from ..core import config as core_config  # noqa: PLC0415

    if config.repo:
        return config.repo
    identity = core_config.repo_identity(config.root)
    return identity[0] if identity else f"local/{config.root.name}"


def run_backfill(config: SpecConfig, commits: int | None = None, target: str = "lane", say=print) -> dict[str, Any]:
    """``vt spec backfill``: each declared suite at each first-parent commit of the window that has no release run,
    oldest first, each in a throwaway detached worktree, then the history grid and ONE batch of health points.

    Every worktree is ``~/.cache/vibetracks/backfill/<repo id>/<sha>``, removed in ``finally`` and followed by ``git
    worktree prune``; the main checkout's HEAD and index are never touched (stock git, ``GIT_OPTIONAL_LOCKS=0``). Each
    run is an ordinary ``run_spec`` under the results directory's busy lock, so a live run is never interleaved; a
    busy lock stops the batch (the commits done stay done). A suite marked ``gpu`` holds ``bam-gpu.lock``."""

    if not config.branch:
        raise SpecError(f"{config.track}: no release branch (vibe-spec.branch), so no run would count")
    plan = backfill_plan(config, commits)
    base = backfill_home() / _repo_id(config)
    rows: list[dict[str, Any]] = []
    stopped = None
    say(f"backfill {config.track}: {len(plan)} commit(s) of {config.branch} to run "
        f"({sum(len(s) for _c, s in plan)} suite run(s)); worktrees under {base}")
    for commit, suites in plan:
        if CONTROL.cancelled:
            break
        sha = commit["sha"]
        path = base / sha[:grid_mod.SHA_LEN]
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():                       # a crashed earlier backfill's leftover
            _git_run(config.root, "worktree", "remove", "--force", str(path))
            shutil.rmtree(path, ignore_errors=True)
            _git_run(config.root, "worktree", "prune")
        say(f"{sha[:12]} {commit.get('title') or ''}: {', '.join(suites)}")
        try:
            added = _git_run(config.root, "worktree", "add", "--detach", "--quiet", str(path), sha)
            if added.returncode != 0:
                say(f"{sha[:12]}: git worktree add failed: {added.stderr.strip() or added.returncode}; skipped")
                continue
            features = (path / config.features.relative_to(config.root)) if config.features is not None else None
            at = dataclasses.replace(config, root=path, features=features)
            with ExitStack() as stack:
                # WHY getattr: vibe-spec has no gpu mark yet; when a suite carries one, its runs share the GPU lock
                if any(getattr(config.suites[s], "gpu", False) for s in suites):
                    stack.enter_context(gpu_held(say))
                done = run_spec(at, suites, target, say=say, history=False)
            rows.extend(done["rows"])
        except Busy as error:
            stopped = str(error)
            say(f"backfill stopped: {error}")
            break
        finally:
            _git_run(config.root, "worktree", "remove", "--force", str(path))
            shutil.rmtree(path, ignore_errors=True)
            _git_run(config.root, "worktree", "prune")
    # WHY once, at the end (PEP 0012 §6.1): a batch of old commits is one change to the history, not N
    points = write_health(config, say) if rows else []
    if rows:
        write_spec_tree(config, say)
    return {"rows": rows, "plan": [(c["sha"], s) for c, s in plan], "points": points, "stopped": stopped,
            "cancelled": CONTROL.cancelled}


__all__ = ["BUSY_EXIT", "Busy", "CANCEL_EXIT", "CONTROL", "Cancelled", "LANE_PORT", "PREVIEW_URL", "catalog",
           "channel_of", "head_line", "held", "history_grid", "is_busy", "lane_server", "read_jsonl", "run_backfill",
           "run_spec", "series_points", "write_health", "write_history"]
