"""``python3 -m unittest discover -s START`` with one machine-readable result per test (docs/peps/0007).

    python3 -m vibetracks.spec.unittest_json --start tests --root . --out /tmp/result.json

Runs exactly what ``python3 -m unittest discover -s START`` runs (the stock loader, pattern ``test*.py``, the start
directory as the top level), prints the stock text report to stdout, and writes ``--out``:

    {"summary": {"tests_run", "failures", "errors", "skipped", "expected_failures", "unexpected_successes", "ok"},
     "checks": [{"id", "title", "class", "file", "line", "features": [[id, why], ...], "status", "duration_s",
                 "message"}, ...]}

``status`` is ``pass``, ``fail``, ``error`` or ``skip``. A failing subtest fails its test (unittest counts the test
once, so does this). A ``setUpClass`` / ``setUpModule`` failure, which unittest reports as an error but does not
count as a test run, is a check with ``"holder": true``; it is red, and the suite's count still matches ``Ran N``.

One addition: a start folder that is a package (``START/__init__.py``) is imported first, so its setup runs before
its tests, as it does under pytest (``set_up_package``).

WHY the stock ``TextTestResult`` underneath: the log a person reads is unittest's own, byte for byte, and the JSON
is the same run's account of it, never a second run. ``features`` come from ``@proves`` (``vibetracks.spec.marks``)
on the test method and its class; the marker has no runtime effect, so marking a test never changes its outcome.
"""

from __future__ import annotations

import argparse
import importlib
import inspect
import json
import os
import sys
import time
import unittest
from pathlib import Path
from typing import Any

from . import artifacts
from .marks import marks_of

MESSAGE_MAX = 6000


def _relative(path: str | None, root: Path) -> str | None:
    if not path:
        return None
    try:
        return Path(path).resolve().relative_to(root).as_posix()
    except ValueError:
        return str(path)


class JsonResult(unittest.TextTestResult):
    """The stock text result that also keeps one row per test."""

    root = Path.cwd()

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.rows: dict[str, dict[str, Any]] = {}
        self._started: dict[str, float] = {}

    # ------------------------------------------------------------ rows
    @staticmethod
    def _id(test: Any) -> str:
        """The test's id, from TestCase itself. WHY: a test that assigns ``self.id`` (a dict of fixture ids,
        tests/test_overview_datasets.py until 2026-10-29) shadowed the method, and the reporter's TypeError ended the
        whole suite with no result: every python spec run on main from Oct 27 recorded nothing."""
        if isinstance(test, unittest.TestCase):
            return JsonResult._local(unittest.TestCase.id(test))
        return JsonResult._local(test.id())

    #: "tests." when the start folder is a package discovered from the root (run()), else ""
    package_prefix = ""

    @staticmethod
    def _local(name: str) -> str:
        """A dotted name as ``discover -s START`` would give it: ``test_x.Case.test``, never ``tests.test_x…``, so check
        ids and the red-first history keyed on them do not move when the package is discovered from the root."""
        prefix = JsonResult.package_prefix
        return name[len(prefix):] if prefix and name.startswith(prefix) else name

    def _row(self, test: unittest.TestCase, holder: bool = False) -> dict[str, Any]:
        key = self._id(test)
        row = self.rows.get(key)
        if row is not None:
            return row
        name = getattr(test, "_testMethodName", None)
        cls = type(test)
        method = getattr(cls, name, None) if name else None
        file = line = None
        if cls.__name__ == "_FailedTest":
            # an import error: unittest names the module as the "method"; its file is <start>/<module>.py
            name = self._local(name) if name else name
            file = f"{getattr(self, 'start_dir', 'tests')}/{name}.py" if name else None
        else:
            try:
                file = _relative(inspect.getsourcefile(cls), self.root)
                if method is not None:
                    line = inspect.getsourcelines(inspect.unwrap(method))[1]
            except (OSError, TypeError):
                pass
        features = marks_of(method, cls) if method is not None and not holder else []
        row = {"id": key, "title": name or str(test), "class": self._local(f"{cls.__module__}.{cls.__qualname__}"),
               "file": file, "line": line, "features": [list(entry) for entry in features], "status": None,
               "duration_s": None, "message": None}
        if holder:
            row.update(title=str(test), holder=True, file=None, line=None, **{"class": None})
        self.rows[key] = row
        return row

    def _set(self, test: unittest.TestCase, status: str, err: Any = None, reason: str | None = None) -> None:
        holder = not hasattr(test, "_testMethodName")
        row = self._row(test, holder=holder)
        if status in ("fail", "error") or row["status"] is None:
            # a failure always wins over an earlier pass (a subtest, then the test's own outcome)
            if not (row["status"] in ("fail", "error") and status == "pass"):
                row["status"] = status
        if err is not None:
            text = self._exc_info_to_string(err, test)
            row["message"] = ((row["message"] + "\n") if row["message"] else "") + text[-MESSAGE_MAX:]
        elif reason:
            row["message"] = reason

    # ------------------------------------------------------------ the result protocol
    def startTest(self, test: unittest.TestCase) -> None:
        super().startTest(test)
        self._started[self._id(test)] = time.perf_counter()
        self._row(test)
        artifacts.begin(self._id(test))      # what attach() and link() write for (vibetracks/spec/artifacts.py)

    def stopTest(self, test: unittest.TestCase) -> None:
        super().stopTest(test)
        artifacts.end()
        row = self._row(test)
        started = self._started.pop(self._id(test), None)
        if started is not None:
            row["duration_s"] = round(time.perf_counter() - started, 4)

    def addSuccess(self, test: unittest.TestCase) -> None:
        super().addSuccess(test)
        self._set(test, "pass")

    def addFailure(self, test: unittest.TestCase, err: Any) -> None:
        super().addFailure(test, err)
        self._set(test, "fail", err)

    def addError(self, test: unittest.TestCase, err: Any) -> None:
        super().addError(test, err)
        self._set(test, "error", err)

    def addSkip(self, test: unittest.TestCase, reason: str) -> None:
        super().addSkip(test, reason)
        self._set(test, "skip", reason=reason)

    def addExpectedFailure(self, test: unittest.TestCase, err: Any) -> None:
        super().addExpectedFailure(test, err)
        self._set(test, "pass", reason="expected failure")

    def addUnexpectedSuccess(self, test: unittest.TestCase) -> None:
        super().addUnexpectedSuccess(test)
        self._set(test, "fail", reason="unexpected success")

    def addSubTest(self, test: unittest.TestCase, subtest: unittest.TestCase, err: Any) -> None:
        super().addSubTest(test, subtest, err)
        if err is not None:
            failed = issubclass(err[0], test.failureException)
            row = self._row(test)
            row["status"] = "fail" if failed else "error"
            text = f"{subtest.id()}\n{self._exc_info_to_string(err, test)}"
            row["message"] = ((row["message"] + "\n") if row["message"] else "") + text[-MESSAGE_MAX:]


def set_up_package(start: str, root: Path) -> str | None:
    """Import the start folder first when it is a package (it has an ``__init__.py``); its dotted name, else None.

    WHY (fix round Q-02): ``discover -s START`` makes START the top level, so its ``__init__`` never runs, and a
    package's own setup was skipped under this runner while pytest ran it: Vibe Tracks' tests/__init__.py gives the
    gate a temp dir of its own (C-16), and ``vt spec run vibetracks`` (runner: unittest) ran without it. Importing the
    package once, before discovery, runs that setup before any test. The test modules are still discovered as
    ``discover -s START`` names them (``test_x``, not ``tests.test_x``), so check ids, and the red-first history keyed
    on them, never move. A folder whose name is not importable (``my-tests``) is left as discovery treats it."""

    if not (root / start / "__init__.py").is_file():
        return None
    parts = Path(start).parts
    if not parts or not all(part.isidentifier() for part in parts):
        return None
    name = ".".join(parts)
    importlib.import_module(name)
    return name


def run(start: str, root: Path, out: Path, verbosity: int = 1) -> int:
    root = root.resolve()
    os.chdir(root)
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    JsonResult.root = root
    JsonResult.start_dir = start
    package = set_up_package(start, root)
    # WHY the root as top level for a package (2026-10-29): with START as the top level a test module's relative
    # import (`from .test_state import Scratch`) has no parent package, so 12 of Vibe Tracks' modules failed to import
    # under this runner while pytest ran them. Discovered from the root they import as `tests.test_x`; _local() gives
    # the ids back the names `discover -s START` used.
    JsonResult.package_prefix = f"{package}." if package else ""
    suite = unittest.TestLoader().discover(start_dir=start, pattern="test*.py",
                                           top_level_dir=str(root) if package else None)
    runner = unittest.TextTestRunner(stream=sys.stdout, verbosity=verbosity, resultclass=JsonResult)
    result = runner.run(suite)
    checks = list(result.rows.values())  # type: ignore[attr-defined]
    for row in checks:
        if row["status"] is None:  # started, never finished (an interrupted run): not a pass
            row["status"] = "error"
            row["message"] = row["message"] or "the test started and never reported an outcome"
    summary = {"tests_run": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
               "skipped": len(result.skipped), "expected_failures": len(result.expectedFailures),
               "unexpected_successes": len(result.unexpectedSuccesses), "ok": result.wasSuccessful()}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"summary": summary, "checks": checks}, ensure_ascii=False), encoding="utf-8")
    return 0 if result.wasSuccessful() else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--start", required=True, help="the discover start directory, relative to --root")
    parser.add_argument("--root", default=".", help="the checkout (cwd and import root)")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    return run(args.start, Path(args.root), Path(args.out).resolve())


if __name__ == "__main__":
    raise SystemExit(main())
