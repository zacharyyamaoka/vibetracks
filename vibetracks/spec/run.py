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
  its runs.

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
process group, then SIGKILL after ``STOP_GRACE_S``), its partial log stays and it writes no row (a partial suite run
would hide the tests it never reached), and the record says ``cancelled``.
"""

from __future__ import annotations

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


def channel_of(head: Mapping[str, Any], release_branch: str | None) -> tuple[str, str]:
    """``("release" | "lane", why)`` for a run at ``head`` (PEP 0011 §2.1).

    Only a clean tree on the release branch is a release run, and only release runs count toward the headline. WHY
    (Zach's Oct 20 pick, P8): a lane worktree or a dirty tree is work in progress; its results are shown, never
    counted, so a half-done change can't move the number a track is judged by."""

    if not release_branch:
        return "lane", "lane run (shown, never counted): this repo has no release branch (vibe-spec.branch)"
    if head.get("branch") != release_branch:
        return "lane", (f"lane run (shown, never counted): on {head.get('branch') or 'a detached HEAD'}, "
                        f"not {release_branch}")
    if head.get("dirty"):
        return "lane", f"lane run (shown, never counted): {release_branch} with uncommitted changes"
    return "release", f"release run: a clean checkout of {release_branch}"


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

    with open(log, "a", encoding="utf-8") as sink:
        sink.write("$ " + " ".join(command) + f"\n  (in {cwd})\n")
        sink.flush()
        try:
            process = subprocess.Popen(command, cwd=str(cwd), env=dict(env), stdout=sink, stderr=subprocess.STDOUT,
                                       stdin=subprocess.DEVNULL, start_new_session=True)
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
                    _stop(process)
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


def _stop(process: subprocess.Popen) -> None:
    """SIGTERM to the process group, SIGKILL after ``STOP_GRACE_S``."""

    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        process.wait(timeout=STOP_GRACE_S)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()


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
          kept: Mapping[str, list[dict[str, Any]]] | None = None) -> dict[str, Any]:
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
                   holder=bool(row.get("holder")), kept=_kept(art, artifacts.folder_for(row["id"])))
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


def catalog(config: SpecConfig) -> dict[str, Any]:
    """The producer's catalog: L0 ``checks_passing``; L1 each suite's passing share, and ``checks_with_purpose``."""

    kpis = [{
        "id": "checks_passing", "title": "Checks passing", "unit": "", "direction": "higher", "level": 0,
        "parent": None, "target": 1.0, "computed_from": "runs", "scale": "linear", "format": "percent",
        "description": f"Of the tests that ran in each suite's latest run, the share that passed. Every test is "
                       f"{config.track}'s own; a test proves the features its marker names, for the purpose it says "
                       "(docs/peps/0007).",
        "formula": "Σ passed / Σ run over the latest run of each suite (a skipped test is not run)",
        "facets": ["suite", "area", "feature"],
        "aggregate": {"op": "ratio", "num": "passed", "den": "run", "times": 1, "stratify_by": None},
    }]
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
                  fresh: Iterable[str] | None = None, channel: str = "lane") -> list[dict[str, Any]]:
    """The L0 point, the L1 points (tests with a purpose, and each suite run in this invocation: ``fresh`` run ids,
    default all) and the L0 sliced by feature and area, all over each suite's latest run.

    Every point carries ``labels.role``: the invocation's channel. A ``release`` invocation's points are computed over
    each suite's latest *release* run only, so a lane run never leaks into a number that counts; a lane invocation's
    are over the latest runs of either kind, and the catalog's ``headline_role: release`` keeps them out of the
    headline (PEP 0011 §2.2, "Which points count")."""

    latest = latest_runs(out, config.suites, channel="release" if channel == "release" else None,
                         release_branch=config.branch)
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
                                 "source": {"code_sha": facets.get("sha"), "run_ids": [run.get("run_id")]}})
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
             mode: str = "headless") -> dict[str, Any]:
    """Run ``suites`` of ``config`` and write the producer files; returns ``{run_ids, rows, head, cancelled}``."""

    if mode not in artifacts.MODES:
        raise ValueError(f"mode must be one of {', '.join(artifacts.MODES)}, not {mode!r}")
    out = config.out
    for sub in ("items", "logs", "artifacts"):
        (out / sub).mkdir(parents=True, exist_ok=True)
    with held(out, f"spec run {' '.join(suites)} --target {target} --mode {mode} in {config.root}"):
        head = head_of(config.root)
        head["channel"], why = channel_of(head, config.branch)
        say(why)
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
                                     head, progress, say)
                    if row is None:
                        break
                    rows.append(row)
                    CONTROL.note(progress=progress, run_ids=[r["run_id"] for r in rows])
        except Cancelled as error:
            say(f"cancelled: {error}")
        if CONTROL.cancelled:
            say(f"cancelled: {len(rows)} of {len(suites)} suite run(s) finished and were kept")
        _write_atomic(out / "kpi_catalog.json", json.dumps(catalog(config), ensure_ascii=False, indent=1))
        artifacts.prune(out / "artifacts", keep=[run.get("run_id") for run in latest_runs(out, config.suites).values()])
        if rows or not CONTROL.cancelled:
            _append(out / "kpi_series.jsonl", series_points(config, out, now_iso(), target_name,
                                                            fresh=[row["run_id"] for row in rows],
                                                            channel=head["channel"]))
        # WHY here, after every run: the bundle's spec.tree is a ref to this file, and vt serve never computes a tree
        # (PEP 0011 §6, contract C(3)); without it the Spec tab has nothing to show (P-01)
        # WHY the release's spec even after a lane run (Q-03): the tree is the track's spec, and a lane's results are
        # runs (each suite's latest, labelled lane), never the spec
        try:
            tree_path, written, source = write_tree(config)
            say(f"feature tree {'written' if written else 'unchanged'}: {tree_path.name}, {source} (the release "
                "checkout's), with each suite's latest run")
        except SpecError as error:
            say(f"feature tree not written: {error}; tree.json is the release checkout's spec only, and this run is "
                "kept as a run")
        except Exception as error:  # noqa: BLE001 - a tree that cannot be built never costs the run its results
            say(f"feature tree not written: {type(error).__name__}: {error}")
    return {"invocation": invocation, "head": head, "head_line": line, "rows": rows, "out": str(out), "mode": mode,
            "cancelled": CONTROL.cancelled}


def _run_suite(config: SpecConfig, suite_id: str, mode: str, scratch: Path, url: str | None, line: str,
               invocation: str, target_name: str, head: Mapping[str, Any], progress: dict[str, Any],
               say) -> dict[str, Any] | None:
    """One suite run: its log, items and row (appended to the table). None when it was cancelled part way."""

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
    row = {"schema": "vt-run/1", "run_id": run_id, "t": t,
           "facets": {"suite": suite_id, "channel": head["channel"],
                      "target": target_name if suite.needs_target else "headless",
                      "sha": (head["sha"] or "")[:12] or None, "dirty": head["dirty"],
                      "branch": head["branch"], "lane": suite_id, "mode": mode},
           "metrics": metrics,
           "items": {"path": f"items/{run_id}.jsonl", "schema": ITEM_SCHEMA, "n": len(items)},
           "head": head["sha"], "head_line": line, "log": f"logs/{run_id}.txt",
           "exit_code": code, "reported": reported, "problem": problem,
           "url": url if suite.needs_target else None, "invocation": invocation, "mode": mode,
           "artifacts": f"artifacts/{run_id}" if art.is_dir() else None}
    # red first (docs/peps/0007): a bug test's first red and first green, before the row joins the table
    history.update(out, config.root, row, ordered, read_jsonl(out / "runs_table.jsonl"),
                   lambda run: run_items(out, run))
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


__all__ = ["BUSY_EXIT", "Busy", "CANCEL_EXIT", "CONTROL", "Cancelled", "LANE_PORT", "PREVIEW_URL", "catalog",
           "head_line", "held", "is_busy", "lane_server", "read_jsonl", "run_spec", "series_points"]
