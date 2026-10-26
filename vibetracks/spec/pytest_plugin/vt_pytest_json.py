"""A pytest plugin: one machine-readable result per test, in ``vibetracks.spec.unittest_json``'s shape (docs/peps/0007).

    <repo python> -m pytest -p vt_pytest_json --vt-json=/tmp/result.json -p no:cacheprovider -q <start>

The spec runner (vibetracks/spec/run.py, the ``pytest`` runner of PEP 0011 §2.1) puts this folder first on
PYTHONPATH and runs pytest with the repo's own interpreter, so pytest's console report is the log a person reads and
the JSON is the same run's account of it:

    {"summary": {"tests_run", "failures", "errors", "skipped", "ok"},
     "checks": [{"id", "title", "class", "file", "line", "features": [[id, why], ...], "status", "duration_s",
                 "message", "attempt", "failure_hash"}, ...]}

``status`` is ``pass``, ``fail``, ``error`` (setup or teardown failed) or ``skip``; an expected failure is a pass and a
strict unexpected pass a fail, as unittest counts them. ``features`` come from ``@proves`` (``vibetracks.spec.marks``)
on the test function and its class, read from the attribute it sets. ``attempt`` is pytest-rerunfailures'
``execution_count`` (1 without it) and ``failure_hash`` the first 16 hex of the sha256 of a failure's message (after
the 6000-character cap) with its digits and hex blanked as LUCI's ``failurereason`` does, so one cause reads as one
hash across runs (docs/peps/0012 §2.4).

**Spool mode** (docs/peps/0012 §2.4): loaded *without* ``--vt-json`` (``PYTEST_PLUGINS=vt_pytest_json``, off unless the
person turns it on), it writes the same checks, stamped, to ``~/.vibetracks/spool/pytest/<utc>-<pid>.json`` (``$VT_HOME``
when set) through a temp file and a rename; ``vt ingest`` files it under the track whose suite it ran
(vibetracks/spec/spool.py). The stamps: ``sha``, ``branch``, ``dirty``, ``host`` (the folder-sync id, or null),
``attempt``, ``t_start``, ``t_end``, ``repo_top``, and ``rootdir`` and ``invocation`` relative to the repo top (an
absolute path outside it keeps its file name only). Its file paths are relative to the repo top too. WHY fail-safe:
every hook body is in try/except, and on any error it writes nothing, so a recorder can never change a test's
outcome, the exit code, or print an INTERNALERROR.

WHY a top-level module beside nothing else, and stdlib only: it is imported inside another repo's environment, which
may not have PyYAML or Vibe Tracks' other imports; importing ``vibetracks.spec`` would import the whole package.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ATTRIBUTE = "__vibetracks_proves__"   # vibetracks.spec.marks.ATTRIBUTE
MESSAGE_MAX = 6000
#: LUCI's failurereason normalisation: long base64, hex runs, hex words and every number become one '%'.
VOLATILE = re.compile(r"[/+0-9a-zA-Z]{10,}=+|[\-0-9a-fA-F \t]{16,}|[0-9a-fA-Fx]{8,}|[0-9]+")
SPOOL_SCHEMA = "vt-pytest-spool/1"
OUTSIDE = " (outside the repo)"


def pytest_addoption(parser: Any) -> None:
    parser.addoption("--vt-json", action="store", default=None, help="write one JSON row per test here (Vibe Tracks)")


def failure_hash(message: Any) -> str | None:
    """sha256[:16] of ``message`` after the 6000-character cap, digits and hex blanked; None without a message."""

    if not message:
        return None
    text = VOLATILE.sub("%", str(message)[-MESSAGE_MAX:])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _marks(*holders: Any) -> list[list[Any]]:
    """``vibetracks.spec.marks.marks_of``, inline: the marks on a function and a class (and its bases)."""

    out: list[list[Any]] = []
    seen: set[str] = set()
    for holder in holders:
        if holder is None:
            continue
        chain = holder.__mro__ if isinstance(holder, type) else (holder,)
        for owner in chain:
            for entry in (vars(owner).get(ATTRIBUTE) if hasattr(owner, "__dict__") else None) or []:
                if entry[0] not in seen:
                    seen.add(entry[0])
                    out.append(list(entry))
    return out


class _Recorder:
    def __init__(self, out: Path, root: Path) -> None:
        self.out = out
        self.root = root
        self.rows: dict[str, dict[str, Any]] = {}

    def _relative(self, path: Any) -> str | None:
        if not path:
            return None
        try:
            return Path(str(path)).resolve().relative_to(self.root).as_posix()
        except ValueError:
            return str(path)

    def row(self, item: Any) -> dict[str, Any]:
        key = item.nodeid
        found = self.rows.get(key)
        if found is not None:
            return found
        function = getattr(item, "function", None)
        cls = getattr(item, "cls", None)
        location = getattr(item, "location", None) or (None, None, None)
        line = location[1] + 1 if isinstance(location[1], int) else None
        found = {"id": key, "title": getattr(item, "name", key),
                 "class": f"{cls.__module__}.{cls.__qualname__}" if cls is not None else None,
                 "file": self._relative(getattr(item, "path", None) or location[0]), "line": line,
                 "features": _marks(getattr(function, "__func__", function), cls), "status": None,
                 "duration_s": None, "message": None, "attempt": 1, "failure_hash": None}
        self.rows[key] = found
        return found

    # -- hooks
    def pytest_collection_modifyitems(self, items: list[Any]) -> None:
        for item in items:
            self.row(item)

    def pytest_runtest_logreport(self, report: Any) -> None:
        row = self.rows.get(report.nodeid)
        if row is None:
            row = self.rows.setdefault(report.nodeid, {"id": report.nodeid, "title": report.nodeid.rsplit("::", 1)[-1],
                                                        "class": None, "file": None, "line": None, "features": [],
                                                        "status": None, "duration_s": None, "message": None,
                                                        "attempt": 1, "failure_hash": None})
        rerun = getattr(report, "rerun", None)   # pytest-rerunfailures: execution_count - 1 on every report
        if isinstance(rerun, int) and not isinstance(rerun, bool):
            row["attempt"] = max(int(row.get("attempt") or 1), rerun + 1)
        if report.when == "call":
            row["duration_s"] = round(float(getattr(report, "duration", 0.0) or 0.0), 4)
        text = str(getattr(report, "longreprtext", "") or "")
        wasxfail = hasattr(report, "wasxfail")
        if report.skipped:
            status = "pass" if wasxfail else "skip"
            if wasxfail:
                text = "expected failure"
            elif isinstance(report.longrepr, tuple) and len(report.longrepr) == 3:
                text = str(report.longrepr[2])
        elif report.failed:
            status = "fail" if report.when == "call" else "error"
        else:
            status = "fail" if (wasxfail and report.when == "call") else "pass"
            if wasxfail and report.when == "call":
                text = "unexpected success"
        if report.when != "call" and status == "pass":
            return   # a passing setup or teardown says nothing about the test
        current = row["status"]
        if current in ("fail", "error") and status not in ("fail", "error"):
            return   # a failure always wins
        if current == "skip" and status == "pass":
            return
        row["status"] = status
        if text and status != "pass":
            row["message"] = ((row["message"] + "\n") if row["message"] else "") + text[-MESSAGE_MAX:]

    def pytest_collectreport(self, report: Any) -> None:
        if report.failed:   # an import error: a check that holds the file's place, red
            key = f"{report.nodeid}::(collect)"
            self.rows[key] = {"id": key, "title": f"{report.nodeid} did not load", "class": None,
                              "file": self._relative(report.nodeid.split("::", 1)[0]), "line": None, "features": [],
                              "status": "error", "duration_s": None,
                              "message": str(getattr(report, "longreprtext", "") or "")[-MESSAGE_MAX:],
                              "holder": True, "attempt": 1, "failure_hash": None}

    def pytest_runtest_teardown(self, item: Any, nextitem: Any) -> None:
        count = getattr(item, "execution_count", None)   # pytest-rerunfailures sets it on the item
        if isinstance(count, int) and not isinstance(count, bool):
            row = self.row(item)
            row["attempt"] = max(int(row.get("attempt") or 1), count)

    def document(self) -> dict[str, Any]:
        checks = list(self.rows.values())
        for row in checks:
            if row["status"] is None:
                row["status"] = "error"
                row["message"] = row["message"] or "the test was collected and never reported an outcome"
            row["failure_hash"] = failure_hash(row["message"]) if row["status"] in ("fail", "error") else None
        summary = {"tests_run": sum(1 for r in checks if not r.get("holder")),
                   "failures": sum(1 for r in checks if r["status"] == "fail"),
                   "errors": sum(1 for r in checks if r["status"] == "error"),
                   "skipped": sum(1 for r in checks if r["status"] == "skip"),
                   "ok": all(r["status"] in ("pass", "skip") for r in checks)}
        return {"summary": summary, "checks": checks}

    def pytest_sessionfinish(self, session: Any, exitstatus: Any) -> None:
        doc = self.document()
        self.out.parent.mkdir(parents=True, exist_ok=True)
        self.out.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")


# ------------------------------------------------------------------------------------------------ spool mode

def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _git(cwd: Path, *args: str) -> str | None:
    # WHY GIT_OPTIONAL_LOCKS=0: a stamp read must never take the checkout's index.lock from the person's own git
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0")
    done = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, timeout=20, env=env,
                          stdin=subprocess.DEVNULL)
    return done.stdout.strip() if done.returncode == 0 else None


def _host() -> str | None:
    try:
        data = json.loads((Path.home() / ".folder-sync" / "host.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    host = data.get("id") if isinstance(data, dict) else None
    return host if isinstance(host, str) and host else None


def _spool_dir() -> Path:
    home = os.environ.get("VT_HOME")
    return (Path(home).expanduser() if home else Path.home() / ".vibetracks") / "spool" / "pytest"


def _portable(arg: str, cwd: Path, top: Path) -> str:
    """One invocation argument: a path (``x.py::test`` too) made relative to ``top``; an outside one, its name only."""

    head, sep, rest = arg.partition("::")
    if not head or head.startswith("-"):
        return arg
    path = Path(head)
    full = path if path.is_absolute() else cwd / path
    if not path.is_absolute() and not full.exists():
        return arg
    resolved = Path(os.path.realpath(full))
    try:
        relative = resolved.relative_to(top).as_posix()
    except ValueError:
        return resolved.name + OUTSIDE + sep + rest
    return (relative or ".") + sep + rest


class _Spool(_Recorder):
    """Spool mode: the checks and their stamps, written once at the session's end; any error and nothing is written."""

    def __init__(self, config: Any) -> None:
        self.broken = False
        self.t_start = _now()
        rootdir = Path(os.path.realpath(str(config.rootpath)))
        found = _git(rootdir, "rev-parse", "--show-toplevel")
        self.top = Path(os.path.realpath(found)) if found else None
        super().__init__(_spool_dir(), self.top or rootdir)
        if self.top is not None:
            self.sha = _git(self.top, "rev-parse", "HEAD")
            self.branch = _git(self.top, "rev-parse", "--abbrev-ref", "HEAD")
            status = _git(self.top, "status", "--porcelain")
            self.dirty = bool(status) if status is not None else None
        else:
            self.sha = self.branch = self.dirty = None
        params = config.invocation_params
        cwd = Path(os.path.realpath(str(params.dir)))
        base = self.top or rootdir
        self.rootdir = Path(os.path.relpath(rootdir, base)).as_posix()
        self.invocation = [_portable(str(arg), cwd, base) for arg in params.args]

    def _safe(self, hook: Any, *args: Any) -> None:
        if self.broken:
            return
        try:
            hook(*args)
        except Exception:  # noqa: BLE001 - a recorder never changes a run (fail-safe, docs/peps/0012 §2.4)
            self.broken = True

    def pytest_collection_modifyitems(self, items: list[Any]) -> None:
        self._safe(super().pytest_collection_modifyitems, items)

    def pytest_runtest_logreport(self, report: Any) -> None:
        self._safe(super().pytest_runtest_logreport, report)

    def pytest_collectreport(self, report: Any) -> None:
        self._safe(super().pytest_collectreport, report)

    def pytest_runtest_teardown(self, item: Any, nextitem: Any) -> None:
        self._safe(super().pytest_runtest_teardown, item, nextitem)

    def pytest_sessionfinish(self, session: Any, exitstatus: Any) -> None:
        self._safe(self._write)

    def _write(self) -> None:
        doc = self.document()
        if not doc["checks"]:
            return
        doc = {"schema": SPOOL_SCHEMA, **doc, "sha": self.sha, "branch": self.branch, "dirty": self.dirty,
               "host": _host(), "attempt": max(int(r.get("attempt") or 1) for r in doc["checks"]),
               "t_start": self.t_start, "t_end": _now(), "repo_top": str(self.top) if self.top else None,
               "rootdir": self.rootdir, "invocation": self.invocation}
        folder = self.out
        folder.mkdir(parents=True, exist_ok=True)
        name = f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}-{os.getpid()}.json"
        tmp = folder / f".{name}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as handle:
                handle.write(json.dumps(doc, ensure_ascii=False))
            os.replace(tmp, folder / name)   # a reader (vt ingest) never sees half a file
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise


def pytest_configure(config: Any) -> None:
    target = config.getoption("--vt-json")
    if target:
        config.pluginmanager.register(_Recorder(Path(target).resolve(), Path(str(config.rootpath)).resolve()),
                                      "vt-pytest-json-recorder")
        return
    try:
        # WHY not on an xdist worker or a collect-only run: the controller sees every report, and --co runs nothing
        if hasattr(config, "workerinput") or getattr(config.option, "collectonly", False):
            return
        config.pluginmanager.register(_Spool(config), "vt-pytest-json-spool")
    except Exception:  # noqa: BLE001 - fail-safe: no spool, the run itself unchanged
        pass
