"""A session's portable repo id from its cwd, read from git's own files (no git subprocess, PEP 0011 §8: "no git
calls at import time", and a poll may resolve hundreds of cwds).

The id is the normalised origin (``github.com/<owner>/<name>``), or ``local/<name>`` for a repo with no remote, where
``<name>`` is the folder name of the main checkout found from the realpath of git's common dir (PEP 0011 §2.1). WHY
the common dir: a linked worktree or a symlinked folder must give the same id as the main checkout.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ID = re.compile(r"^([a-z0-9-]+([.][a-z0-9-]+)+/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+|local/[A-Za-z0-9_.-]+)$")
_SCP = re.compile(r"^(?:[^@/]+@)?(?P<host>[^:/]+):(?P<path>[^/].*)$")
_URL = re.compile(r"^[a-z+]+://(?:[^@/]+@)?(?P<host>[^/:]+)(?::\d+)?/(?P<path>.+)$")


def normalise_remote(url: str) -> str | None:
    """``git@github.com:Owner/Name.git`` or ``https://github.com/Owner/Name`` -> ``github.com/Owner/Name``."""

    url = url.strip()
    match = _URL.match(url) or _SCP.match(url)
    if not match:
        return None
    path = match.group("path").strip("/")
    path = path[:-4] if path.endswith(".git") else path
    parts = [p for p in path.split("/") if p]
    if len(parts) < 2:
        return None
    candidate = f"{match.group('host').lower()}/{parts[-2]}/{parts[-1]}"
    return candidate if REPO_ID.match(candidate) else None


def _origin(config: Path) -> str | None:
    section = None
    try:
        lines = config.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    for raw in lines:
        line = raw.strip()
        if line.startswith("["):
            section = line.strip("[]").strip()
            continue
        if section in ('remote "origin"',) and line.split("=", 1)[0].strip() == "url" and "=" in line:
            return line.split("=", 1)[1].strip()
    return None


def _git_dirs(start: Path) -> tuple[Path, Path, Path] | None:
    """(top of the working tree, its git dir, the common dir) for the repo holding ``start``, or None."""

    for folder in [start, *start.parents]:
        dot = folder / ".git"
        try:
            if dot.is_dir():
                return folder, dot, dot
            if dot.is_file():
                text = dot.read_text(encoding="utf-8", errors="replace").strip()
                if not text.startswith("gitdir:"):
                    return None
                git_dir = Path(text[len("gitdir:"):].strip())
                git_dir = git_dir if git_dir.is_absolute() else (folder / git_dir)
                common = git_dir
                common_file = git_dir / "commondir"
                if common_file.is_file():
                    pointer = Path(common_file.read_text(encoding="utf-8").strip())
                    common = pointer if pointer.is_absolute() else (git_dir / pointer)
                return folder, git_dir, common
        except OSError:
            return None
    return None


def repo_of(cwd: str | None) -> dict | None:
    """``{"id": ..., "worktree": <linked worktree's top folder> | None}`` for a cwd inside a git checkout, else None
    (no checkout there, or the folder is gone)."""

    if not cwd:
        return None
    try:
        start = Path(cwd)
        if not start.is_dir():
            return None
        found = _git_dirs(start)
    except OSError:
        return None
    if found is None:
        return None
    top, git_dir, common = found
    try:
        common = common.resolve()
    except OSError:
        return None
    remote = _origin(common / "config")
    repo_id = normalise_remote(remote) if remote else None
    if repo_id is None:
        main = common.parent if common.name == ".git" else common
        name = main.name[:-4] if main.name.endswith(".git") and main.name != ".git" else main.name
        repo_id = f"local/{name}"
        if not REPO_ID.match(repo_id):
            return None
    linked = git_dir.resolve() != common
    return {"id": repo_id, "worktree": str(top) if linked else None}
