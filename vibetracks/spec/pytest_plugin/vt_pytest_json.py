"""A pytest plugin: one machine-readable result per test, in ``vibetracks.spec.unittest_json``'s shape (docs/peps/0007).

    <repo python> -m pytest -p vt_pytest_json --vt-json=/tmp/result.json -p no:cacheprovider -q <start>

The spec runner (vibetracks/spec/run.py, the ``pytest`` runner of PEP 0011 §2.1) puts this folder first on
PYTHONPATH and runs pytest with the repo's own interpreter, so pytest's console report is the log a person reads and
the JSON is the same run's account of it:

    {"summary": {"tests_run", "failures", "errors", "skipped", "ok"},
     "checks": [{"id", "title", "class", "file", "line", "features": [[id, why], ...], "status", "duration_s",
                 "message"}, ...]}

``status`` is ``pass``, ``fail``, ``error`` (setup or teardown failed) or ``skip``; an expected failure is a pass and a
strict unexpected pass a fail, as unittest counts them. ``features`` come from ``@proves`` (``vibetracks.spec.marks``)
on the test function and its class, read from the attribute it sets.

WHY a top-level module beside nothing else, and stdlib only: it is imported inside another repo's environment, which
may not have PyYAML or Vibe Tracks' other imports; importing ``vibetracks.spec`` would import the whole package.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ATTRIBUTE = "__vibetracks_proves__"   # vibetracks.spec.marks.ATTRIBUTE
MESSAGE_MAX = 6000


def pytest_addoption(parser: Any) -> None:
    parser.addoption("--vt-json", action="store", default=None, help="write one JSON row per test here (Vibe Tracks)")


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
                 "duration_s": None, "message": None}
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
                                                        "status": None, "duration_s": None, "message": None})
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
                              "holder": True}

    def pytest_sessionfinish(self, session: Any, exitstatus: Any) -> None:
        checks = list(self.rows.values())
        for row in checks:
            if row["status"] is None:
                row["status"] = "error"
                row["message"] = row["message"] or "the test was collected and never reported an outcome"
        summary = {"tests_run": sum(1 for r in checks if not r.get("holder")),
                   "failures": sum(1 for r in checks if r["status"] == "fail"),
                   "errors": sum(1 for r in checks if r["status"] == "error"),
                   "skipped": sum(1 for r in checks if r["status"] == "skip"),
                   "ok": all(r["status"] in ("pass", "skip") for r in checks)}
        self.out.parent.mkdir(parents=True, exist_ok=True)
        self.out.write_text(json.dumps({"summary": summary, "checks": checks}, ensure_ascii=False), encoding="utf-8")


def pytest_configure(config: Any) -> None:
    target = config.getoption("--vt-json")
    if target:
        config.pluginmanager.register(_Recorder(Path(target).resolve(), Path(str(config.rootpath)).resolve()),
                                      "vt-pytest-json-recorder")
