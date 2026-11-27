"""The private, opt-in handoff from a running stock build to its local cache manager."""

from __future__ import annotations

from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

FOLD_SCHEMA = "bb-overview-projection/1"
PUBLICATION_SCHEMA = "bb-native-overview-stage/1"
COMPLETED_SCHEMA = "bb-native-overview-stage/2"
STUDY = "ablation_study"
CANONICAL_SITE = "canonical_site"
COMPLETED_FLAG = "VT_EXPERIMENT_COMPLETED_OVERVIEW"
RECORD = "overview.json"


def output_for(build_out: Path) -> Path:
    return build_out.with_name(build_out.name + ".overview")


def wire(value: dict) -> bytes:
    return (json.dumps(value, indent=1, ensure_ascii=False) + "\n").encode("utf-8")


def validate_signal(signal: dict, ref: str) -> dict:
    if not isinstance(signal, dict):
        raise ValueError("invalid Overview signal for this build")
    state = signal.get("state")
    source = state.get("source") if isinstance(state, dict) else None
    if (signal.get("schema") != FOLD_SCHEMA or signal.get("pending") != [STUDY]
            or not isinstance(source, dict) or source.get("ref") != ref
            or state.get("schema") != "bb-state/1" or STUDY in state):
        raise ValueError("invalid Overview signal for this build")
    return state


@contextmanager
def retire_if_failed(output: Path | None):
    owned = []
    try:
        yield owned
    except BaseException:
        if owned:
            try:
                stat = output.lstat()
                if (stat.st_dev, stat.st_ino) == owned[0]:
                    shutil.rmtree(output)
            except OSError:
                pass
        raise


def publish(output: Path, state: dict, nav: bytes, ref: str, package: str, check, *, completed=False) -> tuple[int, int]:
    source = state.get("source")
    if (state.get("schema") != "bb-state/1" or not isinstance(source, dict) or source.get("ref") != ref
            or STUDY in state):
        raise ValueError("invalid Overview state for this build")
    parsed = json.loads(nav)
    if not isinstance(parsed, dict) or parsed.get("schema") != "bb-site-nav/1":
        raise ValueError("invalid Overview navigation for this build")
    files = {"data/state.json": wire(state), "nav.json": nav}
    with TemporaryDirectory(prefix=".tmp-overview-", dir=output.parent) as private:
        ready = Path(private) / "snapshot"
        (ready / "data").mkdir(parents=True)
        for path, body in files.items():
            (ready / path).write_bytes(body)
        # WHY these are the two paths a consumer can expose. The canonical scanner recognizes data/state.json.
        check(ready, state.get("links"))
        record = {"schema": COMPLETED_SCHEMA if completed else PUBLICATION_SCHEMA, "ref": ref, "package": package,
                  "generation": output.name.removesuffix(".overview"), "pending": [CANONICAL_SITE if completed else STUDY],
                  "files": {path: sha256(body).hexdigest() for path, body in files.items()}}
        (ready / RECORD).write_bytes(wire(record))
        stat = ready.stat()
        os.replace(ready, output)
        return stat.st_dev, stat.st_ino
