"""What a test leaves behind in a spec run: files (a screenshot, a video, a Playwright trace, a log) and links to
elsewhere, in Allure's result field names (docs/peps/0007, "Views and debug runs").

Zach, Oct 16: "the results can appear so you can see them when you click on a given test. Those results can be quite
media rich, or even link to external URIs. We have that standard format, and the AI does the work to make sure the
test results are in a way they can be parsed."

The runner (``vibetracks.spec.run``) gives every suite run a folder, ``<results>/artifacts/<run_id>/``, in
``VT_SPEC_ARTIFACTS``, and sets ``VT_SPEC_DEBUG=1`` (``VITE_VT_SPEC_DEBUG=1`` for Storybook) in a debug run. Each test
owns one folder under it:

- a unittest test: ``folder_for(<test id>)``;
- a story: its storyId (already a safe name);
- a browser harness check: ``<harness stem>/folder_for(<check name>[ #n])``, ``#n`` the same as its item id's.

After the suite, the runner collects every file in a test's folder, plus the folder's ``vt-artifacts.json`` (names,
links, and files the test shares with others, such as one context's trace), into the test's item row:

    "attachments": [{"name", "source", "type"}]   # Allure's fields; source is relative to <results>/artifacts
    "links":       [{"name", "url", "type"}]      # Allure's fields
    "media":       [{"kind", "path", "caption"}]  # vt-kpi/1 (docs/peps/0005): images and video, relative to <results>

WHY Allure's field names and not Allure: they are the de-facto result format (allure-pytest, allure-playwright and
allure-vitest all write them), so a later switch to Allure's writers maps one to one; adopting the writers now would
add a runtime dependency per runner and a second result file beside ours.

In a Python test (does nothing outside a spec run):

    from vibetracks.spec.artifacts import attach, link
    attach("server log", text)              # or attach("plot", path=some_png)
    link("Allure result format", "https://allurereport.org/docs/how-it-works-test-result-file/")

In a browser harness (does nothing unless the run is a debug run): ``Harness(stem).wrap(browser)`` records a trace and
a video per browser context, and ``Harness.check(name)`` takes one screenshot per check. The harnesses run under
``uv run --no-project`` without this package's dependencies, so this module imports nothing but the standard library
and nothing relative: a harness loads it by its path.
"""

from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import re
import shutil
from pathlib import Path, PurePosixPath
from typing import Any, Iterable

ROOT_ENV = "VT_SPEC_ARTIFACTS"
DEBUG_ENV = "VT_SPEC_DEBUG"
MANIFEST = "vt-artifacts.json"
#: The modes a run can have; a debug run also records screenshots, video and traces (docs/peps/0007).
MODES = ("headless", "debug")
#: Names for files a writer that cannot keep a manifest leaves (storybook/lib/spec-debug.js).
KNOWN = {"story.png": "Screenshot of the story"}

mimetypes.add_type("video/webm", ".webm")
mimetypes.add_type("text/plain", ".log")

_current: Path | None = None


def root() -> Path | None:
    """This run's artifact folder (``<results>/artifacts/<run_id>``), or None outside a spec run."""

    raw = os.environ.get(ROOT_ENV)
    return Path(raw) if raw else None


def debug() -> bool:
    """Whether this is a debug run (screenshots, video and traces on top of the results)."""

    return os.environ.get(DEBUG_ENV) == "1"


def folder_for(text: str) -> str:
    """A test's folder name from its id or name: safe characters, short, and distinct (a hash of the full text)."""

    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", str(text)).strip("-.")[:72] or "test"
    return f"{safe}-{hashlib.sha1(str(text).encode('utf-8')).hexdigest()[:8]}"


def type_of(path: str | Path) -> str:
    kind = mimetypes.guess_type(str(path))[0]
    if kind is None and str(path).endswith(".zip"):
        return "application/zip"
    return kind or "application/octet-stream"


# ------------------------------------------------------------------------------------------------ the current test

def begin(test_id: str) -> None:
    """The test that ``attach`` and ``link`` write for (``vibetracks.spec.unittest_json`` calls it in startTest)."""

    global _current
    base = root()
    _current = base / folder_for(test_id) if base is not None else None


def end() -> None:
    global _current
    _current = None


def _record(folder: Path, kind: str, entry: dict[str, Any]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / MANIFEST
    try:
        held = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        held = {}
    held.setdefault(kind, []).append(entry)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(held, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _name_file(name: str, suffix: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-.")[:60] or "attachment"
    return stem if stem.endswith(suffix) else stem + suffix


def attach(name: str, body: str | bytes | None = None, *, path: str | os.PathLike[str] | None = None,
           type: str | None = None) -> Path | None:
    """Keep ``body`` (text or bytes) or a copy of the file at ``path`` with the current test, under ``name``.

    Returns the kept file, or None outside a spec run (the test runs the same either way)."""

    folder = _current
    if folder is None or (body is None and path is None):
        return None
    folder.mkdir(parents=True, exist_ok=True)
    if path is not None:
        source = Path(path)
        target = folder / _name_file(name, source.suffix)
        shutil.copyfile(source, target)
    else:
        suffix = ".txt" if isinstance(body, str) else ".bin"
        target = folder / _name_file(name, suffix)
        if isinstance(body, str):
            target.write_text(body, encoding="utf-8")
        else:
            target.write_bytes(body)  # type: ignore[arg-type]
    _record(folder, "attachments", {"name": name, "source": target.name, "type": type or type_of(target)})
    return target


def link(name: str, url: str, type: str = "link") -> None:
    """Say where to read more about the current test (an issue, a doc, a dashboard). Nothing outside a spec run."""

    if _current is None or not isinstance(url, str) or not re.match(r"^https?://", url):
        return
    _record(_current, "links", {"name": name, "url": url, "type": type})


# ------------------------------------------------------------------------------------------------ collecting

def _inside(base: Path, path: Path) -> bool:
    try:
        return path.resolve().is_relative_to(base.resolve())
    except OSError:
        return False


def collect(run_dir: Path, folder: str, extra: Iterable[Path] = ()) -> dict[str, list[dict[str, Any]]]:
    """A test's ``attachments``, ``links`` and ``media`` from its folder under ``run_dir`` (plus ``extra`` files, such as
    a failure screenshot Vitest wrote elsewhere in the run's folder). Paths never leave ``run_dir``."""

    out: dict[str, list[dict[str, Any]]] = {"attachments": [], "links": [], "media": []}
    here = run_dir / folder
    if not _inside(run_dir, here):
        return out
    named: dict[str, dict[str, Any]] = {}
    manifest: dict[str, Any] = {}
    if (here / MANIFEST).is_file():
        try:
            manifest = json.loads((here / MANIFEST).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            manifest = {}
    files: list[Path] = []
    if here.is_dir():
        files = sorted(p for p in here.rglob("*") if p.is_file() and p.name != MANIFEST and not p.name.endswith(".tmp"))
    for entry in manifest.get("attachments") or []:
        if not isinstance(entry, dict) or not isinstance(entry.get("source"), str):
            continue
        target = here / entry["source"]
        if _inside(run_dir, target) and target.is_file():
            named[str(target.resolve())] = {"name": str(entry.get("name") or target.name),
                                            "type": str(entry.get("type") or type_of(target)), "path": target}
    for path in [*files, *extra]:
        key = str(path.resolve())
        if key not in named and _inside(run_dir, path) and path.is_file():
            name = "Screenshot at the failure" if path.parent.parent.name == "failure-screenshots" \
                else KNOWN.get(path.name, path.name)
            named[key] = {"name": name, "type": type_of(path), "path": path}
    base = run_dir.parent                     # <results>/artifacts
    for entry in named.values():
        source = PurePosixPath(entry["path"].resolve().relative_to(base.resolve()).as_posix())
        out["attachments"].append({"name": entry["name"], "source": str(source), "type": entry["type"]})
        kind = entry["type"].split("/", 1)[0]
        if kind in ("image", "video"):
            out["media"].append({"kind": kind, "path": f"artifacts/{source}", "caption": entry["name"]})
    for entry in manifest.get("links") or []:
        if isinstance(entry, dict) and isinstance(entry.get("url"), str) and re.match(r"^https?://", entry["url"]):
            out["links"].append({"name": str(entry.get("name") or entry["url"]), "url": entry["url"],
                                 "type": str(entry.get("type") or "link")})
    return out


def prune(artifacts: Path, keep: Iterable[str], newest: int = 6) -> list[str]:
    """Delete run folders under ``artifacts`` except ``keep`` (each suite's latest run) and the ``newest`` others.

    A debug run's video and traces are megabytes; the results history (runs table, items, logs) is never pruned."""

    if not artifacts.is_dir():
        return []
    kept = set(keep)
    runs = sorted((p for p in artifacts.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime, reverse=True)
    gone = []
    for index, path in enumerate(runs):
        if path.name in kept or index < newest:
            continue
        shutil.rmtree(path, ignore_errors=True)
        gone.append(path.name)
    return gone


# ------------------------------------------------------------------------------------------------ browser harnesses

class Harness:
    """A browser harness's debug hooks: a trace and a video per context, one screenshot per check.

        DEBUG = Harness("home_tabs")       # inactive (every call does nothing) unless the run is a debug run
        browser = DEBUG.wrap(pw.chromium.launch(...))
        ...
        def check(ok, name, detail=""):
            ...
            DEBUG.check(name)

    Each check's folder lists the trace and video of the context it ran in, so the test's peek shows them."""

    def __init__(self, stem: str) -> None:
        base = root()
        self.dir = base / stem if base is not None and debug() else None
        self.page: Any = None
        self.context: _Context | None = None
        self.contexts = 0
        self.seen: dict[str, int] = {}

    @property
    def active(self) -> bool:
        return self.dir is not None

    def wrap(self, browser: Any) -> Any:
        return _Browser(browser, self) if self.active else browser

    def check(self, name: str) -> None:
        if self.dir is None:
            return
        self.seen[name] = self.seen.get(name, 0) + 1
        label = name + (f" #{self.seen[name]}" if self.seen[name] > 1 else "")
        folder = self.dir / folder_for(label)
        folder.mkdir(parents=True, exist_ok=True)
        page = self.page
        if page is not None:
            try:
                if not page.is_closed():
                    page.screenshot(path=str(folder / "screenshot.png"))
                    _record(folder, "attachments", {"name": "Screenshot at the check", "source": "screenshot.png",
                                                    "type": "image/png"})
            except Exception:  # noqa: BLE001 - a debug screenshot never fails a check
                pass
        context = self.context
        if context is not None:
            relative = os.path.relpath(context.dir, folder)
            _record(folder, "attachments", {"name": "Playwright trace", "source": f"{relative}/trace.zip",
                                            "type": "application/zip"})
            for video in context.videos:
                _record(folder, "attachments", {"name": "Video of the context", "source": os.path.relpath(video, folder),
                                                "type": "video/webm"})


class _Browser:
    def __init__(self, browser: Any, hooks: Harness) -> None:
        self._browser = browser
        self._hooks = hooks

    def new_context(self, **options: Any) -> "_Context":
        hooks = self._hooks
        hooks.contexts += 1
        assert hooks.dir is not None
        folder = hooks.dir / "_contexts" / str(hooks.contexts)
        folder.mkdir(parents=True, exist_ok=True)
        options.setdefault("record_video_dir", str(folder))
        if "viewport" in options and "record_video_size" not in options:
            options["record_video_size"] = options["viewport"]
        context = self._browser.new_context(**options)
        try:
            context.tracing.start(screenshots=True, snapshots=True)
        except Exception:  # noqa: BLE001 - no trace is still a run
            pass
        wrapped = _Context(context, hooks, folder)
        hooks.context = wrapped
        return wrapped

    def __getattr__(self, name: str) -> Any:
        return getattr(self._browser, name)


class _Context:
    def __init__(self, context: Any, hooks: Harness, folder: Path) -> None:
        self._context = context
        self._hooks = hooks
        self.dir = folder
        self.videos: list[str] = []

    def new_page(self, *args: Any, **kwargs: Any) -> Any:
        page = self._context.new_page(*args, **kwargs)
        self._hooks.page = page
        self._hooks.context = self
        try:
            if page.video is not None:
                self.videos.append(page.video.path())
        except Exception:  # noqa: BLE001
            pass
        return page

    def close(self, *args: Any, **kwargs: Any) -> Any:
        try:
            self._context.tracing.stop(path=str(self.dir / "trace.zip"))
        except Exception:  # noqa: BLE001
            pass
        if self._hooks.context is self:
            self._hooks.page = None
        return self._context.close(*args, **kwargs)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._context, name)


__all__ = ["DEBUG_ENV", "Harness", "MANIFEST", "MODES", "ROOT_ENV", "attach", "begin", "collect", "debug", "end",
           "folder_for", "link", "prune", "root", "type_of"]
