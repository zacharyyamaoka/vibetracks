"""A track's ``vibe-spec``: the suites that prove its features, and the only commands a re-run may start.

A track note declares it in its frontmatter (docs/peps/0007):

    vibe-spec:
      features: Project.vibetrack          # the descriptor whose feature notes are the tree's interior nodes
      suites:
        python:    {runner: unittest, start: tests, title: Python tests}
        clank:     {runner: unittest, start: clank/backend, title: Backend tests}
        storybook: {runner: vitest, dir: storybook, project: storybook, env: {VITE_VT_SB_DATA: synthetic}}
        browser:   {runner: harness, files: [tests/browser/home_b2.py, tests/browser/home_r3.py]}

Every path is relative to the checkout the note lives in (its git top level) and may not leave it. A suite names a
``runner``, one of ``RUNNERS``; the command each runner starts is fixed in ``vibetracks.spec.run``, and a suite only
fills in its parameters. WHY no ``command:`` key: the note is the allowlist a page's one-click re-run is checked
against (clank/backend/server.py, ``POST /spec-run``), so the most a request can do is name a suite the note already
declares; it can never carry a command, a path or an argument.

Results go to ``$VIBETRACKS_SPEC_HOME/<slug>`` (default ``~/.local/share/vibetracks/spec/<slug>``); the slug is
``vibe-spec.slug``, else the name of the main checkout (git's common directory's parent), so a lane worktree and the
main clone write one history, each run stamped with its commit and target.
"""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Mapping

from ..edits import read_note_exact
from ..notes import parse_frontmatter

KEY = "vibe-spec"
RUNNERS = ("unittest", "vitest", "harness")
SUITE_ID = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
ENV_NAME = re.compile(r"^VITE_[A-Z0-9_]{1,60}$")
DEFAULT_TIMEOUT_S = 1800


class SpecError(ValueError):
    """A ``vibe-spec`` that cannot be used, with the reason."""


@dataclass(frozen=True)
class Suite:
    id: str
    runner: str
    title: str
    start: str | None = None                 # unittest: the discover start directory
    dir: str | None = None                   # vitest: the package directory (its node_modules/.bin/vitest)
    project: str | None = None               # vitest: --project
    env: tuple[tuple[str, str], ...] = ()    # vitest: VITE_* variables only
    files: tuple[str, ...] = ()              # harness: the browser harness files, run in this order
    timeout_s: int = DEFAULT_TIMEOUT_S

    @property
    def needs_target(self) -> bool:
        """A browser suite runs against a page; the others are headless and ignore ``--target``."""
        return self.runner == "harness"

    def paths(self) -> list[str]:
        """The files and folders this suite reads its checks from (relative to the root)."""
        return [p for p in (self.start, self.dir) if p] + list(self.files)


@dataclass
class SpecConfig:
    track: str
    note: Path
    root: Path
    slug: str
    features: Path
    suites: dict[str, Suite] = field(default_factory=dict)
    title: str = ""

    @property
    def out(self) -> Path:
        return results_home() / self.slug


def results_home() -> Path:
    return Path(os.environ.get("VIBETRACKS_SPEC_HOME") or Path.home() / ".local/share/vibetracks/spec").expanduser()


def _git(root: Path, *args: str) -> str | None:
    try:
        done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def checkout_of(folder: Path) -> tuple[Path, str]:
    """(the git top level of ``folder``, the main checkout's name)."""

    top = _git(folder, "rev-parse", "--show-toplevel")
    if not top:
        raise SpecError(f"{folder} is not inside a git checkout")
    common = _git(folder, "rev-parse", "--path-format=absolute", "--git-common-dir")
    main = Path(common).parent.name if common else Path(top).name
    return Path(top).resolve(), main


def _inside(root: Path, raw: Any, what: str) -> str:
    if not isinstance(raw, str) or not raw.strip():
        raise SpecError(f"{what} must be a relative path")
    text = raw.strip()
    pure = PurePosixPath(text)
    if pure.is_absolute() or ".." in pure.parts or "\\" in text:
        raise SpecError(f"{what} {text!r} must stay inside the checkout (relative, no '..')")
    if not (root / text).resolve().is_relative_to(root):
        raise SpecError(f"{what} {text!r} leaves the checkout")
    return pure.as_posix()


def _suite(root: Path, suite_id: str, raw: Any) -> Suite:
    if not SUITE_ID.match(suite_id):
        raise SpecError(f"suite id {suite_id!r}: lowercase letters, digits, '-' and '_' only")
    if suite_id == "all":
        raise SpecError("'all' is reserved: it means every suite")
    if not isinstance(raw, Mapping):
        raise SpecError(f"suite {suite_id}: expected a mapping with a runner")
    runner = raw.get("runner")
    if runner not in RUNNERS:
        raise SpecError(f"suite {suite_id}: runner must be one of {', '.join(RUNNERS)}, not {runner!r}")
    unknown = set(raw) - {"runner", "title", "start", "dir", "project", "env", "files", "timeout_s"}
    if unknown:
        raise SpecError(f"suite {suite_id}: unknown key(s) {', '.join(sorted(unknown))} (a suite never carries a command)")
    title = str(raw.get("title") or suite_id)
    timeout = raw.get("timeout_s", DEFAULT_TIMEOUT_S)
    if not isinstance(timeout, int) or isinstance(timeout, bool) or not 10 <= timeout <= 4 * 3600:
        raise SpecError(f"suite {suite_id}: timeout_s must be 10-14400 seconds")
    if runner == "unittest":
        return Suite(suite_id, runner, title, start=_inside(root, raw.get("start"), f"suite {suite_id} start"),
                     timeout_s=timeout)
    if runner == "vitest":
        env = raw.get("env") or {}
        if not isinstance(env, Mapping) or any(not ENV_NAME.match(str(k)) or not isinstance(v, (str, int)) for k, v in env.items()):
            raise SpecError(f"suite {suite_id}: env takes VITE_* names with string values only")
        project = raw.get("project")
        if project is not None and not SUITE_ID.match(str(project)):
            raise SpecError(f"suite {suite_id}: project must be a plain name")
        return Suite(suite_id, runner, title, dir=_inside(root, raw.get("dir"), f"suite {suite_id} dir"),
                     project=str(project) if project else None,
                     env=tuple(sorted((str(k), str(v)) for k, v in env.items())), timeout_s=timeout)
    files = raw.get("files")
    if not isinstance(files, list) or not files:
        raise SpecError(f"suite {suite_id}: a harness suite lists its files")
    checked = tuple(_inside(root, f, f"suite {suite_id} file") for f in files)
    if any(not f.endswith(".py") for f in checked):
        raise SpecError(f"suite {suite_id}: harness files are Python files")
    return Suite(suite_id, runner, title, files=checked, timeout_s=timeout)


def parse_spec(track: str, note: Path, raw: Any, title: str = "") -> SpecConfig:
    """The ``vibe-spec`` value ``raw`` of ``note`` (track ``track``) checked against its checkout."""

    if not isinstance(raw, Mapping):
        raise SpecError(f"{note.name}: vibe-spec must be a mapping with suites")
    root, main = checkout_of(note.parent)
    slug = str(raw.get("slug") or main)
    if not SUITE_ID.match(slug.lower()):
        raise SpecError(f"{note.name}: vibe-spec slug {slug!r} is not a plain name")
    features = root / _inside(root, raw.get("features") or "Project.vibetrack", "vibe-spec features")
    suites_raw = raw.get("suites")
    if not isinstance(suites_raw, Mapping) or not suites_raw:
        raise SpecError(f"{note.name}: vibe-spec declares no suites")
    suites = {str(suite_id): _suite(root, str(suite_id), body) for suite_id, body in suites_raw.items()}
    return SpecConfig(track=track, note=note, root=root, slug=slug, features=features, suites=suites,
                      title=title or track)


def read_spec(note: str | os.PathLike[str], track: str | None = None) -> SpecConfig | None:
    """The note's ``vibe-spec`` (None when it declares none). Raises SpecError when it declares a bad one."""

    path = Path(note).resolve()
    frontmatter, _ = parse_frontmatter(read_note_exact(path))
    raw = frontmatter.get(KEY)
    if raw is None:
        return None
    return parse_spec(track or str(frontmatter.get("vibe-id") or path.stem), path, raw,
                      str(frontmatter.get("vibe-title") or ""))


def select(config: SpecConfig, wanted: str | list[str] | tuple[str, ...]) -> list[str]:
    """The suite ids a request names: one id, a list of ids, or ``all``. Unknown ids raise SpecError."""

    names = [wanted] if isinstance(wanted, str) else list(wanted)
    if not names or any(not isinstance(name, str) for name in names):
        raise SpecError("suite must be a suite id, a list of suite ids, or 'all'")
    if "all" in names:
        return list(config.suites)
    unknown = [name for name in names if name not in config.suites]
    if unknown:
        raise SpecError(f"unknown suite(s) {', '.join(map(repr, unknown))}; this track declares "
                        f"{', '.join(config.suites)}")
    return [suite for suite in config.suites if suite in names]   # the note's order


__all__ = ["KEY", "RUNNERS", "SpecConfig", "SpecError", "Suite", "checkout_of", "parse_spec", "read_spec",
           "results_home", "select"]
