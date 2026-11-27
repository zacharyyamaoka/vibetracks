"""Read the two stock Overview files from a running, locally owned publication."""

from __future__ import annotations

from dataclasses import dataclass, replace
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
from threading import Lock

from ..safe_open import open_no_symlinks

QUERY = "__vt_early"
TOKEN = re.compile(r"[0-9a-f]{40}")
HASH = re.compile(r"[0-9a-f]{64}")
SCHEMA = "bb-native-overview-stage/1"
COMPLETED_SCHEMA = "bb-native-overview-stage/2"
COMPLETED_FLAG = "VT_EXPERIMENT_COMPLETED_OVERVIEW"
FILES = frozenset(("data/state.json", "nav.json"))
RUNTIME = "/__vt_early_runtime/"
VENDOR = Path(__file__).resolve().parents[1] / "vendor" / "blackbox_agent"
VIEWER = "dashboard/viewer/"
PUBLISHER = {
    "overview_stage.py": "9676a82fbe7d0be3dadf53d3fd9f66601afb763897115311b3c93cd3024b2e60",
    "site.py": "98f5bbebe985e7623032c0bde0f0d7ff232ac729feec594015748bfec79dca4b",
    "cli.py": "fff4b55c2f5f3638d8ce42903937f45908c4fa1208a67065a5c814b9e2de7e7d",
    "fold/fold_state.py": "3fdf8d19e50193290e58690336c3cf88a26aea5380f85b7703e4c810fd22f9b0",
    "fold/folds/ablation_study.py": "16304d9cd600fb8fe03227503943c40f7e97ee256644b465944ff1884004629e",
}


def _read(path: Path) -> bytes:
    with os.fdopen(open_no_symlinks(str(path)), "rb") as body:
        return body.read()


@lru_cache(maxsize=1)
def _vendor(root: Path) -> tuple[dict, str] | None:
    try:
        raw = _read(root / "VENDOR.json")
        manifest = json.loads(raw)
        if all(manifest["files"][name] == digest == sha256(_read(root / name)).hexdigest()
               for name, digest in PUBLISHER.items()):
            return manifest, sha256(raw).hexdigest()
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return None


def runtime() -> tuple[dict, str] | None:
    # WHY: the exact bundled publisher supports early stock Overview. Keep the ordinary full build available for comparison.
    if os.environ.get("VT_EXPERIMENT_EARLY_OVERVIEW", "1") == "1":
        return _vendor(VENDOR)
    return None


def exact_builder(builder: dict, manifest: dict) -> bool:
    return (builder["version"] == manifest["version"]
            and builder["where"] == f"vendored @ {manifest['commit'][:7]}")


def supports(builder: dict, folder: Path, ref: str) -> bool:
    known = runtime()
    if known is None or not exact_builder(builder, known[0]):
        return False
    # WHY the stock document is provisional: a component override belongs to the eventual authored page.
    try:
        tracked = subprocess.run(["git", "-C", str(folder), "ls-tree", "-rz", "--name-only", ref, "--", "site/overrides/"],
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True, timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return not any(name.endswith(b".js") and not name.rsplit(b"/", 1)[-1].startswith(b"_")
                   for name in tracked.split(b"\0") if name.count(b"/") == 2)


@dataclass(frozen=True)
class Attempt:
    where: Path
    ref: str
    package: str
    token: str
    completed: bool = False

    @property
    def output(self) -> Path:
        return self.where / (".tmp-overview-" + self.token)

    @property
    def stage(self) -> Path:
        return self.output.with_name(self.output.name + ".overview")

    @property
    def headers(self) -> dict[str, str]:
        return {"Cache-Control": "no-store", "X-VT-Overview-Ref": self.ref,
                "X-VT-Overview-Package": self.package, "X-VT-Overview-Generation": self.token}

    @property
    def pending(self) -> str:
        return "canonical_site" if self.completed else "ablation_study"

    def identity(self) -> Attempt:
        # The owner registers the attempt before it knows which stock handoff the builder can publish.
        return replace(self, completed=False) if self.completed else self


_LOCK = Lock()
_ACTIVE: dict[Path, Attempt] = {}


def wake_catalog() -> bool:
    return os.environ.get("VT_EXPERIMENT_OVERVIEW_WAKE", "1") == "1"


def active_in(cache: Path) -> dict[str, Attempt]:
    """Only this process's pending first publications in the given cache."""
    with _LOCK:
        return {where.name: attempt for where, attempt in _ACTIVE.items() if where.parent == cache}


def begin(where: Path, ref: str, package: str) -> Attempt:
    """The caller holds this box cache's existing interprocess build lock."""
    attempt = Attempt(where.resolve(), ref, package, secrets.token_hex(20))
    with _LOCK:
        _ACTIVE[attempt.where] = attempt
    return attempt


def retire(attempt: Attempt | None) -> None:
    if attempt is None:
        return
    with _LOCK:
        if _ACTIVE.get(attempt.where) == attempt.identity():
            del _ACTIVE[attempt.where]
    shutil.rmtree(attempt.stage, ignore_errors=True)


def _active(where: Path) -> Attempt | None:
    with _LOCK:
        return _ACTIVE.get(where.resolve())


def ready(where: Path, ref: str | None, package: str, *, token: str | None = None) -> Attempt | None:
    attempt = _active(where)
    if attempt is None or (attempt.ref, attempt.package) != (ref, package) or (token is not None and attempt.token != token):
        return None
    record = _record(attempt)
    if record is None or _active(attempt.where) != attempt:
        return None
    return replace(attempt, completed=True) if record[0] else attempt


def _record(attempt: Attempt) -> tuple[bool, dict[str, str]] | None:
    try:
        record = json.loads(_read(attempt.stage / "overview.json"))
        files = record["files"]
        completed = record["schema"] == COMPLETED_SCHEMA
        if completed and os.environ.get(COMPLETED_FLAG, "1") != "1":
            return None
        pending = "canonical_site" if completed else "ablation_study"
        if (record == {"schema": COMPLETED_SCHEMA if completed else SCHEMA, "ref": attempt.ref,
                       "package": attempt.package, "generation": attempt.output.name, "pending": [pending], "files": files}
                and isinstance(files, dict) and files.keys() == FILES
                and all(isinstance(value, str) and HASH.fullmatch(value) for value in files.values())):
            return completed, files
    except (OSError, TypeError, ValueError, KeyError):
        pass
    return None


def content(attempt: Attempt, name: str) -> bytes | None:
    identity = attempt.identity()
    if name not in FILES or _active(attempt.where) != identity or (record := _record(attempt)) is None:
        return None
    completed, files = record
    if completed != attempt.completed:
        return None
    try:
        raw = _read(attempt.stage / name)
        data = json.loads(raw)
        if name == "data/state.json":
            valid = data["schema"] == "bb-state/1" and data["source"]["ref"] == attempt.ref and "ablation_study" not in data
        else:
            valid = data["schema"] == "bb-site-nav/1"
        if valid and sha256(raw).hexdigest() == files[name] and _active(attempt.where) == identity:
            return raw
    except (OSError, TypeError, ValueError, KeyError):
        pass
    return None


def stock_file(digest: str, relative: str) -> bytes | None:
    known = runtime()
    if known is None or known[1] != digest:
        return None
    path = VIEWER + relative
    expected = known[0]["files"].get(path)
    if expected is None:
        return None
    try:
        raw = _read(VENDOR / path)
    except OSError:
        return None
    return raw if sha256(raw).hexdigest() == expected else None
