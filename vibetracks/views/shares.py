"""Which shares cover which track: the data of the page's Sharing part (docs/VIEWS.md, "Sharing (new)"; PEP 0011 §4).

    GET /shares.json   (vt serve, owner bundle only; a share bundle answers 404, so the part is absent there)

    {"shares": [{space, id, title, audience {public | emails | domains}, tracks, subtree, include {…every level, the
                 schema's default filled in}, expires, ref (f/ ref of the share file), export (f/ ref of its exported
                 bundle.json, or null), covers [track ids], command ("vt serve --as <id>")}],
     "problems": [plain sentences]}

WHAT IT READS: each space's ``shares/<id>.yaml`` from the pinned writer host's folder only (PEP 0011 §1, "Reading": a
copy under any other host is ignored), and the owner bundle's ``state.json`` for the tracks, their spaces and parents.

WHY covers is answered here and not in the browser (P6, Zach Oct 20: display only in the browser, never recompute):
which tracks a share carries is a rule (listed one by one; ``subtree`` only for an emails audience; an archived
descendant left out unless named; a share outside the home space names only its own space's tracks), and the page
must only show it. This is the same rule ``vt export`` applies (core lane G); when it lands, ``covers`` should come from
its resolver so the page and the export can never disagree.

View-only in v1 (PEP 0011 §4, N5): nothing here writes, and "View as…" is ``vt serve --as <share>`` (lane G), shown as
a command to copy, plus the share's export when the writer host has written one.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import yaml

from ..core import schema
from .config import ServeConfig

#: The include levels a share leaves out, as vt-share-1 states its defaults (PEP 0011 §4).
INCLUDE_DEFAULTS = {"sessions": "counts", "needs": "counts", "memory": False, "claims": False, "evidence": "runs",
                    "readme": True, "tabs": False, "reports": False}


def _plain(value: Any) -> Any:
    """YAML to JSON values: dates become ISO strings (a person may write ``expires: 2026-11-01`` unquoted)."""

    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    if isinstance(value, (dt.datetime, dt.date)):
        return value.isoformat()
    return value


def _writer_root(config: ServeConfig, space: str) -> tuple[Path, str] | None:
    """(folder, ref host segment) of the pinned writer's copy of a space: this host's own folder, or hosts/<writer>/."""

    entry = config.spaces.get(space)
    if entry is None:
        return None
    if entry.writer and config.host and entry.writer != config.host:
        return entry.path / "hosts" / entry.writer, entry.writer
    return entry.path, "self"


def _read_state(config: ServeConfig) -> dict:
    try:
        data = json.loads((config.bundle / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def index(config: ServeConfig, state: dict | None = None) -> dict:
    """Every share of every configured space, with the tracks of the owner bundle it covers."""

    state = _read_state(config) if state is None else state
    tracks = {t["id"]: t for t in state.get("tracks") or [] if isinstance(t, dict) and isinstance(t.get("id"), str)}
    children: dict[str, list[str]] = {}
    for t in tracks.values():
        if t.get("parent") in tracks:
            children.setdefault(t["parent"], []).append(t["id"])
    home = config.home_space
    shares: list[dict] = []
    problems: list[str] = []
    for space in sorted(config.spaces):
        found = _writer_root(config, space)
        if found is None:
            continue
        root, host_seg = found
        folder = root / "shares"
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.yaml")):
            where = f"{space}/shares/{path.name}"
            try:
                data = _plain(yaml.safe_load(path.read_text(encoding="utf-8")))
            except (OSError, UnicodeDecodeError, yaml.YAMLError) as error:
                problems.append(f"{where}: not readable YAML ({str(error).splitlines()[0]})")
                continue
            if not isinstance(data, dict) or data.get("schema") != "vt-share/1":
                problems.append(f"{where}: not a vt-share/1 file")
                continue
            # read mode (PEP 0011 §2: a newer peer's field is ignored, never fatal); vt check is the strict ruler
            errors = schema.validator("vt-share-1", "read").errors(data)
            if errors:
                problems.append(f"{where}: {errors[0]} (vt check names every error)")
                continue
            share_id = data.get("id") if isinstance(data.get("id"), str) else path.stem
            audience = data.get("audience") if isinstance(data.get("audience"), dict) else {}
            listed = [x for x in data.get("tracks") or [] if isinstance(x, str)]
            covers: list[str] = []
            for track_id in listed:
                t = tracks.get(track_id)
                if t is None:
                    problems.append(f"{where}: names {track_id!r}, which is not a track in this bundle")
                    continue
                # WHY: a share outside the home space may name only its own space's tracks (PEP 0011 §4)
                if space != home and t.get("space") != space:
                    problems.append(f"{where}: names {track_id!r} of space {t.get('space')!r}; a share in {space!r} "
                                    f"names only {space!r}'s tracks")
                    continue
                if track_id not in covers:
                    covers.append(track_id)
            emails_only = set(audience) == {"emails"}
            subtree = data.get("subtree") is True
            if subtree and not emails_only:
                # WHY: re-parenting a track must never publish it on a public or company page (PEP 0011 §4)
                problems.append(f"{where}: subtree is allowed only for an emails audience; read as false")
                subtree = False
            if subtree:
                todo = list(covers)
                while todo:
                    for kid in children.get(todo.pop(0), []):
                        k = tracks[kid]
                        archived = k.get("status") == "archived" or (k.get("state") or {}).get("word") == "archived"
                        if kid in covers or (archived and kid not in listed):
                            continue
                        covers.append(kid)
                        todo.append(kid)
            include = dict(INCLUDE_DEFAULTS)
            include.update({k: v for k, v in (data.get("include") or {}).items() if k in INCLUDE_DEFAULTS})
            export = root / "exports" / share_id / "bundle.json"
            shares.append({
                "space": space, "id": share_id, "title": data.get("title") if isinstance(data.get("title"), str) else None,
                "audience": {k: audience[k] for k in ("public", "emails", "domains") if k in audience},
                "tracks": listed, "subtree": subtree, "include": include,
                "expires": data.get("expires") if isinstance(data.get("expires"), str) else None,
                "ref": f"f/{space}/{host_seg}/shares/{path.name}",
                "export": f"f/{space}/{host_seg}/exports/{share_id}/bundle.json" if export.is_file() else None,
                "covers": covers,
                "command": f"vt serve --as {share_id}",
            })
    return {"shares": shares, "problems": problems}
