"""Every process Vibe Tracks started or knows about, as vt serve's ``/processes`` lists them (``shape``; serve.py).

    GET /processes[?track=<id>]  -> [{id, kind, label, track, state, started_at, ended_at, log_url, results_url,
                                      cancel: {route, body} | null, ...}], newest first

The home's bottom panel (static/panel.js) lists them, follows a running one's log and stops it. The records are the
files of the process registry (vibetracks/spec/registry.py; docs/peps/0007, "Processes"), each written by the runner
that owns the process, so a new kind of runner appears here, and in the panel, without a change to either: its record
names its own log, results and stop. ``log_url``, ``results_url`` and ``cancel.route`` are relative to the backend's
root; the page prefixes ``../``. GET only. Stdlib only.

``handle`` is the old ``/processes`` mount: its HTTP mount went with the plugin backend, and it is kept for the
PEP 0011 §9 deletions.
"""

from __future__ import annotations

import json
from typing import Any, Iterable, Mapping

from vibetracks.spec import registry

#: The fields every record carries, in this order (a runner's own fields follow).
FIELDS = ("id", "kind", "label", "track", "state", "started_at", "ended_at", "log_url", "results_url", "cancel")


def _json(status: int, payload: Any) -> tuple[int, dict[str, str], Iterable[bytes]]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return status, {"Content-Type": "application/json; charset=utf-8", "Content-Length": str(len(body)),
                    "Cache-Control": "no-store"}, [body]


def shape(record: Mapping[str, Any]) -> dict[str, Any]:
    """A record as the panel reads it: the contract's fields first (missing ones null), then the runner's own."""

    out = {key: record.get(key) for key in FIELDS}
    if out["state"] not in registry.STATES:
        out["state"] = "failed"
    out.update({key: value for key, value in record.items() if key not in out and key != "schema"})
    return out


def handle(method: str, subpath: str, query: Mapping[str, list[str]], headers: Mapping[str, str]):
    if method != "GET":
        return _json(501, {"error": "/processes is read-only; a process is stopped through its own cancel route"})
    if subpath not in ("", "/"):
        return _json(404, {"error": f"no processes route {subpath!r}"})
    track = ((query.get("track") or [""])[0] or "").strip() or None
    return _json(200, [shape(record) for record in registry.records(track)])


__all__ = ["FIELDS", "handle", "shape"]
