"""A track's ``vibe-spec``: the suites that prove its features, and the only commands a re-run may start.

A track note declares it in its frontmatter (docs/peps/0007):

    vibe-spec:
      features: Project.vibetrack          # optional: the descriptor whose feature notes are the tree's interior nodes
      suites:
        python:    {runner: unittest, start: tests, title: Python tests}
        clank:     {runner: unittest, start: clank/backend, title: Backend tests}
        storybook: {runner: vitest, dir: storybook, project: storybook, env: {VITE_VT_SB_DATA: synthetic}}
        browser:   {runner: harness, files: [tests/browser/views_capabilities.mjs, tests/browser/one_view_per_pick.mjs]}

A note in a space (PEP 0011 §2.1) also names the repo its suites live in, and the branch whose clean runs count:

    vibe-spec:
      repo: github.com/example/robot       # resolved per host through config.toml's [repos], never from the note
      branch: main                         # default: the repo's default branch
      suites: {unit: {runner: pytest, start: tests}}

**Which checkout.** ``repo`` is resolved on each host through ``~/.vibetracks/config.toml``'s ``[repos]`` (``vt init``
fills it from git remotes), or ``--checkout <path>`` names one checkout of that repo (a lane worktree); a checkout of
another repo is refused. WHY never from where the note sits: a note lives in a space, and its suites can live in any
repo. A note without ``repo`` is a pre-0011 note inside this repo's ``workspace/``, and runs in its own checkout.

Every path is relative to that checkout and may not leave it. A suite names a ``runner``, one of ``RUNNERS``; the
command each runner starts is fixed in ``vibetracks.spec.run``, and a suite only fills in its parameters. WHY no
``command:`` key: the note is the allowlist a page's one-click re-run is checked against (``POST /spec-run``), so the
most a request can do is name a suite the note already declares; it can never carry a command, a path or an argument.
A repo whose tests use another tool wraps them in a harness file in that repo, so a new tool never needs an app commit.

**Where results go.** A note in a space writes ``<space>/producers/spec-<slug>/`` (this host's own folder, even when
the note is read from the writer's copy under ``hosts/``); the slug is ``vibe-spec.slug``, else the track id. A
pre-0011 note writes ``$VIBETRACKS_SPEC_HOME/<slug>`` (default ``~/.local/share/vibetracks/spec/<slug>``), the slug
``vibe-spec.slug``, else the name of the main checkout. Either way a lane worktree and the main clone write one
history, each run stamped with its commit, branch and whether the tree was dirty; only clean runs on ``branch`` are
``release`` runs (vibetracks/spec/run.py).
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
RUNNERS = ("unittest", "pytest", "vitest", "harness")
SUITE_ID = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
TOP_KEYS = {"repo", "branch", "features", "slug", "suites"}
ENV_NAME = re.compile(r"^VITE_[A-Z0-9_]{1,60}$")
DEFAULT_TIMEOUT_S = 1800


class SpecError(ValueError):
    """A ``vibe-spec`` that cannot be used, with the reason."""


@dataclass(frozen=True)
class Suite:
    id: str
    runner: str
    title: str
    start: str | None = None                 # unittest: the discover start directory; pytest: a folder or a file
    dir: str | None = None                   # vitest: the package directory (its node_modules/.bin/vitest)
    project: str | None = None               # vitest: --project
    env: tuple[tuple[str, str], ...] = ()    # vitest: VITE_* variables only
    files: tuple[str, ...] = ()              # harness: the browser harness files (.py or .mjs), run in this order
    timeout_s: int = DEFAULT_TIMEOUT_S

    @property
    def needs_target(self) -> bool:
        """A Python browser harness runs against a page (``--target``); the other suites are headless and ignore it.

        WHY not an ``.mjs`` harness: the bundle-page harnesses (tests/browser/*.mjs) start their own ``vt serve`` on
        ``VT_PORT`` over the fixtures they need, so a lane page started for them would be unused (P-05)."""
        return self.runner == "harness" and any(f.endswith(".py") for f in self.files)

    def paths(self) -> list[str]:
        """The files and folders this suite reads its checks from (relative to the root)."""
        return [p for p in (self.start, self.dir) if p] + list(self.files)


@dataclass
class SpecConfig:
    track: str
    note: Path
    root: Path
    slug: str
    features: Path | None                    # vibe-spec.features: the descriptor; None when the note names none
    suites: dict[str, Suite] = field(default_factory=dict)
    title: str = ""
    repo: str | None = None                  # vibe-spec.repo (None: a pre-0011 note in its own checkout)
    branch: str | None = None                # the release branch: vibe-spec.branch, else the repo's default branch
    results: Path | None = None              # <space>/producers/spec-<slug> for a note in a space

    @property
    def out(self) -> Path:
        return self.results if self.results is not None else results_home() / self.slug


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
    if runner in ("unittest", "pytest"):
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
    if any(not f.endswith((".py", ".mjs")) for f in checked):
        raise SpecError(f"suite {suite_id}: harness files are Python (.py) or Node (.mjs) files")
    return Suite(suite_id, runner, title, files=checked, timeout_s=timeout)


def default_branch(root: Path) -> str | None:
    """The repo's default branch: origin's HEAD, else ``main`` or ``master`` when one exists, else None."""

    head = _git(root, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
    if head and "/" in head:
        return head.split("/", 1)[1]
    for name in ("main", "master"):
        if _git(root, "rev-parse", "--verify", "--quiet", f"refs/heads/{name}"):
            return name
    return None


def _repo_root(note: Path, repo: Any, checkout: str | os.PathLike[str] | None) -> Path:
    """The checkout ``vibe-spec.repo`` runs in on this host: ``--checkout``, else config.toml's ``[repos]``."""

    from ..core import config as core_config  # noqa: PLC0415 - stdlib only; read when a spec is parsed

    if not isinstance(repo, str) or not core_config.REPO_ID.match(repo):
        raise SpecError(f"{note.name}: vibe-spec repo {repo!r} is not a repo id (github.com/<owner>/<name> or "
                        "local/<name>)")
    if checkout is not None:
        path = Path(checkout).expanduser().resolve()
        identity = core_config.repo_identity(path)
        if identity is None:
            raise SpecError(f"--checkout {path} is not a git checkout")
        if identity[0] != repo:
            raise SpecError(f"--checkout {path} is a checkout of {identity[0]}, not {repo}")
        top = _git(path, "rev-parse", "--show-toplevel")
        return Path(top).resolve() if top else path
    try:
        mapped = core_config.repo_checkout(repo)
    except core_config.ConfigError as error:
        raise SpecError(str(error)) from error
    if mapped is None:
        raise SpecError(f"{note.name}: repo {repo} has no checkout on this host: add it to [repos] in "
                        f"{core_config.config_path()} (`vt init` scans your checkouts), or pass --checkout <path>")
    path = mapped.expanduser().resolve()
    if not path.is_dir():
        raise SpecError(f"[repos] maps {repo} to {path}, which is not here")
    return path


def release_root(config: SpecConfig) -> Path:
    """The checkout this host reads the track's spec from: ``vibe-spec.repo`` through ``[repos]``, never the run's
    ``--checkout`` (a lane worktree); a pre-0011 note's own checkout. Raises SpecError when this host has none.

    WHY (fix round Q-03): the feature tree file is the track's spec, so it must not depend on which checkout ran last;
    a lane's results are runs, never the spec (vibetracks/spec/tree.py ``release_tree``)."""

    if config.repo is not None:
        return _repo_root(config.note, config.repo, None)
    return checkout_of(config.note.parent)[0]


def parse_spec(track: str, note: Path, raw: Any, title: str = "",
               checkout: str | os.PathLike[str] | None = None) -> SpecConfig:
    """The ``vibe-spec`` value ``raw`` of ``note`` (track ``track``), checked against the checkout its suites run in."""

    from ..core.space import space_root_of  # noqa: PLC0415

    if not isinstance(raw, Mapping):
        raise SpecError(f"{note.name}: vibe-spec must be a mapping with suites")
    unknown = set(raw) - TOP_KEYS
    if unknown:
        raise SpecError(f"{note.name}: vibe-spec has unknown key(s) {', '.join(sorted(map(str, unknown)))} "
                        f"(it takes {', '.join(sorted(TOP_KEYS))})")
    space = space_root_of(note)
    repo = raw.get("repo")
    if repo is not None:
        root = _repo_root(note, repo, checkout)
        main = root.name
    elif space is not None:
        raise SpecError(f"{note.name}: a note in a space names the repo its suites live in: vibe-spec repo: "
                        "github.com/<owner>/<name> (or local/<name>)")
    else:
        root, main = checkout_of(Path(checkout).expanduser() if checkout is not None else note.parent)
    slug = str(raw.get("slug") or (track if space is not None else main))
    if not (SLUG.match(slug.lower()) if space is not None else SUITE_ID.match(slug.lower())):
        raise SpecError(f"{note.name}: vibe-spec slug {slug!r} is not a plain name")
    # WHY no default (fix round Q-01): vt-track-1 makes `features` optional, and the old default named the Aug 25
    # descriptor model's file (Project.vibetrack), which most repos do not have, so every note without the key showed
    # "cannot read Project.vibetrack" on its Spec tab. No key is no feature list, and that is not a problem; a key that
    # names a missing descriptor still is one (spec/tree.py feature_index).
    named = raw.get("features")
    features = root / _inside(root, named, "vibe-spec features") if named is not None else None
    suites_raw = raw.get("suites")
    if not isinstance(suites_raw, Mapping) or not suites_raw:
        raise SpecError(f"{note.name}: vibe-spec declares no suites")
    suites = {str(suite_id): _suite(root, str(suite_id), body) for suite_id, body in suites_raw.items()}
    branch = raw.get("branch")
    if branch is not None and (not isinstance(branch, str) or not branch.strip()):
        raise SpecError(f"{note.name}: vibe-spec branch must be a branch name")
    results = space / "producers" / f"spec-{slug.lower()}" if space is not None else None
    return SpecConfig(track=track, note=note, root=root, slug=slug, features=features, suites=suites,
                      title=title or track, repo=repo, branch=branch or default_branch(root), results=results)


def read_spec(note: str | os.PathLike[str], track: str | None = None,
              checkout: str | os.PathLike[str] | None = None) -> SpecConfig | None:
    """The note's ``vibe-spec`` (None when it declares none). Raises SpecError when it declares a bad one."""

    path = Path(note).resolve()
    frontmatter, _ = parse_frontmatter(read_note_exact(path))
    raw = frontmatter.get(KEY)
    if raw is None:
        return None
    return parse_spec(track or str(frontmatter.get("vibe-id") or path.stem), path, raw,
                      str(frontmatter.get("vibe-title") or ""), checkout=checkout)


def find_note(track: str, space: str | os.PathLike[str] | None = None) -> Path | None:
    """The track's note in this host's spaces (``--space`` names one), read from each space's writer copy."""

    from ..core import config as core_config  # noqa: PLC0415
    from ..core import space as core_space  # noqa: PLC0415

    try:
        config = core_config.read_config()
        only = [core_space.space_named(space, config)] if space else None
        found = core_space.find_track(track, config, only=only)
    except core_config.ConfigError:
        return None
    return found[1] if found else None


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


__all__ = ["KEY", "RUNNERS", "SpecConfig", "SpecError", "Suite", "checkout_of", "default_branch", "find_note",
           "parse_spec", "read_spec", "release_root", "results_home", "select"]
