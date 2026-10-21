"""``POST act/<verb>``: the only writes ``vt serve`` makes (PEP 0011 §6).

    act/answer  {track, need, choice, option?, text?}       -> an ``answer`` record        (capability answer)
    act/ack     {track, of: {kind: need|record|ask, ...}}   -> an ``ack`` record           (answer; edit for a record)
    act/accept  {track, record}                             -> an ``accept`` record        (edit)
    act/reject  {track, record}                             -> a ``reject`` record         (edit)
    act/set     {track, key, value, base?}                  -> an ``edit`` record          (rename for vibe-title, else edit)
    act/rerun   {track, suite?, mode?, target?}             -> starts suites the note declares (rerun)
    act/stop    {track, process?}                           -> stops the run this server started (stop)

Each record verb writes ONE spool file and nothing else: ``vt ingest`` (core lane D) appends it to
``records/<host>/<date>.jsonl`` in the track's space, and the writer host's ``vt apply`` (lane F) decides an edit. A
record is a whole ``vt-record/1`` line, checked against the strict schema before it is written, its id minted here
(PEP 0011 §3: "Every id is minted when the spool file is written").

THE SPOOL FILE (what this lane hands lane D): ``<vt home>/spool/<record id>.jsonl`` holding one line, the record, with
its ``schema`` naming the contract; written to a temp name and renamed, so a reader never sees half of one. WHY
``.jsonl``: ``core/ingest.py``'s drain reads only ``*.jsonl`` spool files (the format its own ``spool()`` writes), so a
``.json`` here would sit in the spool forever.

WHO SAID IT. vt stamps ``by``, never the caller (PEP 0011 §2.5): ``person`` from the host's config; ``agent`` and ``sid``
only when the process runs inside an agent session, which the adapters name (``vt-adapter-<agent> session-env``).
``vt serve`` clears those variables when it starts (``clear_session_env``), so a page started from an agent session
still stamps a click as the person, ``via: page``. Honest-actor, not authentication.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from ..core import schema
from .config import ServeConfig

VERBS = ("rerun", "stop", "set", "answer", "accept", "reject", "ack")
RECORD_VERBS = {"set": "edit", "answer": "answer", "accept": "accept", "reject": "reject", "ack": "ack"}
TRACK_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
NEED_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
RECORD_ID = re.compile(r"^[A-Za-z0-9_-]{8,80}$")
ENV_NAME = re.compile(r"^[A-Z][A-Z0-9_]{1,60}$")
ADAPTER_PREFIX = "vt-adapter-"
#: A title is one line, stored exactly as typed (never trimmed: truthful rendering), and this long at most.
TITLE_MAX = 200


class ActError(Exception):
    def __init__(self, status: int, why: str, **extra: Any):
        super().__init__(why)
        self.status, self.extra = status, extra


def edit_keys() -> tuple[str, ...]:
    """The keys an edit may set: the record schema's own enum (PEP 0011 §2.5), never a second list kept here."""

    return tuple(schema.load("vt-record-1")["properties"]["key"]["enum"])


def capability_for(verb: str, payload: Mapping[str, Any]) -> str:
    """The bundle capability a verb needs. WHY server-side too: a control absent from the page is no guarantee that
    nobody sends its POST; the bundle's capabilities are the rule, the page only mirrors them."""

    if verb == "set":
        return "rename" if payload.get("key") == "vibe-title" else "edit"
    if verb in ("accept", "reject"):
        return "edit"
    if verb == "ack":
        of = payload.get("of")
        return "edit" if isinstance(of, dict) and of.get("kind") == "record" else "answer"
    return verb  # rerun, stop, answer


# ------------------------------------------------------------------------------------------------ who said it

def _adapters_on_path(environ: Mapping[str, str]) -> list[tuple[str, str]]:
    """(agent name, executable) for every ``vt-adapter-<agent>`` on PATH, first hit per name (git's ``git-<cmd>`` rule)."""

    found: dict[str, str] = {}
    exts = [""] + [e.lower() for e in environ.get("PATHEXT", "").split(os.pathsep) if e] if os.name == "nt" else [""]
    for folder in environ.get("PATH", "").split(os.pathsep):
        try:
            names = sorted(os.listdir(folder or "."))
        except OSError:
            continue
        for name in names:
            if not name.startswith(ADAPTER_PREFIX):
                continue
            stem, ext = os.path.splitext(name)
            agent = (stem if ext.lower() in exts and ext else name)[len(ADAPTER_PREFIX):]
            full = os.path.join(folder, name)
            if agent and re.match(r"^[a-z0-9][a-z0-9-]*$", agent) and agent not in found and os.access(full, os.X_OK):
                found[agent] = full
    return sorted(found.items())


def _parse_session_env(stdout: str) -> str | None:
    """The env var an adapter names: its last line, either a ``vt-adapter/1`` status with ``session_env`` or the bare
    name. WHY both: lane B owns the adapter's output; the status line carries ``session_env`` (vt-adapter-1 schema)."""

    lines = [line.strip() for line in stdout.splitlines() if line.strip()]
    if not lines:
        return None
    last = lines[-1]
    if last.startswith("{"):
        try:
            value = json.loads(last).get("session_env")
        except (ValueError, AttributeError):
            return None
        return value if isinstance(value, str) and ENV_NAME.match(value) else None
    return last if ENV_NAME.match(last) else None


def session_env_names(environ: Mapping[str, str] = os.environ, timeout: float = 5.0) -> list[tuple[str, str]]:
    """(agent, env var) for every adapter on PATH that names its session variable (``vt-adapter-<agent> session-env``)."""

    out = []
    for agent, exe in _adapters_on_path(environ):
        try:
            done = subprocess.run([exe, "session-env"], capture_output=True, text=True, timeout=timeout,
                                  stdin=subprocess.DEVNULL, env=dict(environ))
        except (OSError, subprocess.SubprocessError):
            continue
        name = _parse_session_env(done.stdout) if done.returncode == 0 else None
        if name:
            out.append((agent, name))
    return out


def clear_session_env(names: list[tuple[str, str]], environ: os._Environ | dict = os.environ) -> list[str]:
    """Remove the adapters' session variables from ``environ`` (vt serve's own, at start); the names removed."""

    cleared = []
    for _agent, var in names:
        if var in environ:
            environ.pop(var, None)
            cleared.append(var)
    return cleared


def stamp(config: ServeConfig, names: list[tuple[str, str]], via: str = "page",
          environ: Mapping[str, str] = os.environ) -> dict[str, Any]:
    """``by`` for a record this process writes: the person, plus the agent and sid when an agent's session variable is
    set in ``environ``. In vt serve the variables were cleared at start, so a click is the person's."""

    if not config.person:
        raise ActError(409, "no person in ~/.vibetracks/config.toml (vt init writes one); a record needs a person")
    by: dict[str, Any] = {"person": config.person}
    for agent, var in names:
        value = environ.get(var)
        if value:
            by["agent"] = agent
            by["sid"] = f"{agent}:{value}"[:200]
            break
    by["via"] = via
    return by


# ------------------------------------------------------------------------------------------------ records

def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def mint_id() -> str:
    """A record id (``^[A-Za-z0-9_-]{8,80}$``): 22 url-safe characters, minted when the spool file is written."""

    return "page-" + secrets.token_urlsafe(16)


def write_spool(spool: Path, record: Mapping[str, Any]) -> Path:
    """One spool file, written whole: a temp file in the spool folder (a dot name ingest skips), then renamed to
    ``<id>.jsonl``, the one suffix ``vt ingest`` drains."""

    spool.mkdir(parents=True, exist_ok=True)
    final = spool / f"{record['id']}.jsonl"
    fd, tmp = tempfile.mkstemp(dir=str(spool), prefix=f".{record['id']}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, final)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return final


def _track_of(payload: Mapping[str, Any], state: Mapping[str, Any]) -> dict[str, Any]:
    track = payload.get("track")
    if not isinstance(track, str) or not TRACK_ID.match(track):
        raise ActError(400, "track is required: a track id")
    for summary in (state.get("tracks") or []) if isinstance(state, Mapping) else []:
        if isinstance(summary, dict) and summary.get("id") == track:
            return summary
    raise ActError(404, f"no track {track!r} in this bundle")


def _only(payload: Mapping[str, Any], allowed: set[str]) -> None:
    extra = sorted(set(payload) - allowed)
    if extra:
        raise ActError(400, f"unknown field(s) {', '.join(extra)}: this verb takes {', '.join(sorted(allowed))}")


def _note_bytes(config: ServeConfig, summary: Mapping[str, Any]) -> bytes:
    path = config.note_path(str(summary.get("space")), str(summary.get("id")))
    if path is None:
        raise ActError(404, f"the track's space {summary.get('space')!r} is not configured on this machine")
    try:
        return path.read_bytes()
    except OSError:
        raise ActError(404, f"the writer's note for {summary.get('id')!r} is not on this machine") from None


def _record(config: ServeConfig, kind: str, track: str, by: dict[str, Any], **fields: Any) -> dict[str, Any]:
    if not config.host:
        raise ActError(409, "this machine has no host id (~/.folder-sync/host.json; vt init writes it)")
    record = {"schema": "vt-record/1", "id": mint_id(), "ts": now_iso(), "host": config.host, "type": kind,
              "track": track, "by": by, **fields}
    problems = schema.validator("vt-record-1").errors(record)
    if problems:
        raise ActError(400, "not a valid record: " + "; ".join(str(p) for p in problems[:5]))
    return record


def _find(track_doc: Mapping[str, Any] | None, test) -> bool:
    return bool(track_doc) and any(test(item) for item in track_doc)  # type: ignore[arg-type]


def build_record(config: ServeConfig, verb: str, payload: Mapping[str, Any], state: Mapping[str, Any],
                 track_doc: Mapping[str, Any] | None, by: dict[str, Any]) -> dict[str, Any]:
    """The record a record verb spools, checked against what the bundle shows (an unknown need or proposal is 404)."""

    summary = _track_of(payload, state)
    track = summary["id"]
    doc = track_doc or {}
    if verb == "answer":
        _only(payload, {"track", "need", "choice", "option", "text"})
        need, choice = payload.get("need"), payload.get("choice")
        if not isinstance(need, str) or not NEED_ID.match(need):
            raise ActError(400, "need is required: the need's id")
        if not _find(doc.get("needs"), lambda n: isinstance(n, dict) and n.get("target") == f"need:{track}/{need}"):
            raise ActError(404, f"no need {need!r} on {track!r} in this bundle")
        fields: dict[str, Any] = {"of": {"kind": "need", "track": track, "id": need}, "choice": choice}
        if payload.get("option") is not None:
            fields["option"] = payload["option"]
        if payload.get("text") is not None:
            fields["text"] = payload["text"]
        return _record(config, "answer", track, by, **fields)
    if verb in ("accept", "reject"):
        _only(payload, {"track", "record"})
        rid = payload.get("record")
        if not isinstance(rid, str) or not RECORD_ID.match(rid):
            raise ActError(400, "record is required: the proposal's record id")
        proposals = ((doc.get("destination") or {}).get("proposals")) or []
        if not _find(proposals, lambda p: isinstance(p, dict) and p.get("record") == rid):
            raise ActError(404, f"no open proposal {rid!r} on {track!r} in this bundle")
        return _record(config, verb, track, by, of={"kind": "record", "id": rid})
    if verb == "ack":
        _only(payload, {"track", "of"})
        of = payload.get("of")
        if not isinstance(of, dict):
            raise ActError(400, "of is required: {kind: need, track, id} | {kind: record, id} | {kind: ask, sid, ask}")
        return _record(config, "ack", track, by, of=dict(of))
    if verb == "set":
        _only(payload, {"track", "key", "value", "base"})
        key, value = payload.get("key"), payload.get("value")
        if key not in edit_keys():
            raise ActError(400, f"key must be one of {', '.join(edit_keys())}: a key that points at a file is edited "
                                "on the writer host only")
        if key == "vibe-title":
            if not isinstance(value, str) or not value or not value.strip() or "\n" in value or "\r" in value \
                    or len(value) > TITLE_MAX:
                raise ActError(400, f"a title is one non-empty line of at most {TITLE_MAX} characters, stored as typed")
        base = payload.get("base")
        if base is None:
            # WHY the note as it is now when the page sent none: the edit is fenced from this click to the writer's
            # apply; a page that fetched the note first sends the bytes it saw (rename.js), the stronger fence.
            base = hashlib.sha256(_note_bytes(config, summary)).hexdigest()
        elif not isinstance(base, str) or not re.fullmatch(r"[0-9a-f]{64}", base):
            raise ActError(400, "base must be the sha256 (hex) of the note bytes the edit was made against")
        return _record(config, "edit", track, by, key=key, value=value, base=base)
    raise ActError(404, f"no verb {verb!r}")


# ------------------------------------------------------------------------------------------------ runs

def rerun(config: ServeConfig, payload: Mapping[str, Any], state: Mapping[str, Any]) -> dict[str, Any]:
    """Start suites the track's note declares (PEP 0007's allowlist: ids only, never a command)."""

    _only(payload, {"track", "suite", "mode", "target"})
    summary = _track_of(payload, state)
    suite, mode, target = payload.get("suite", "all"), payload.get("mode", "headless"), payload.get("target", "lane")
    if mode not in ("headless", "debug"):
        raise ActError(400, "mode must be 'headless' or 'debug'")
    if target not in ("lane", "preview"):
        raise ActError(400, "target must be 'lane' or 'preview'")
    if not (isinstance(suite, str) or (isinstance(suite, list) and suite and all(isinstance(s, str) for s in suite))):
        raise ActError(400, "suite must be a suite id, a list of suite ids, or 'all'")
    note = config.note_path(str(summary.get("space")), summary["id"])
    if note is None or not note.is_file():
        raise ActError(404, f"the writer's note for {summary['id']!r} is not on this machine")
    from ..spec import api as spec_api  # noqa: PLC0415 - the runner only when a run is asked for
    from ..spec.config import SpecError, read_spec, select  # noqa: PLC0415
    try:
        spec = read_spec(note, summary["id"])
    except SpecError as error:
        raise ActError(422, str(error)) from error
    if spec is None:
        raise ActError(404, f"track {summary['id']!r} declares no vibe-spec")
    try:
        suites = select(spec, suite)
    except SpecError as error:
        raise ActError(400, str(error), suites=list(spec.suites)) from error
    try:
        status = spec_api.start_run(spec, suites, target, mode)
    except spec_api.Busy as error:
        raise ActError(409, str(error), run=error.status) from error
    except SpecError as error:
        raise ActError(422, str(error)) from error
    return {"ok": True, "track": summary["id"], "suites": suites, "mode": mode, "run": status}


def stop(payload: Mapping[str, Any], state: Mapping[str, Any]) -> dict[str, Any]:
    _only(payload, {"track", "process"})
    summary = _track_of(payload, state)
    process = payload.get("process")
    if process is not None and not isinstance(process, str):
        raise ActError(400, "process must be a process id")
    from ..spec import api as spec_api  # noqa: PLC0415
    try:
        status = spec_api.cancel_run(summary["id"], process or None)
    except spec_api.Idle as error:
        raise ActError(409, str(error)) from error
    return {"ok": True, "track": summary["id"], "cancelling": True, "run": status}


__all__ = ["ActError", "VERBS", "build_record", "capability_for", "clear_session_env", "edit_keys", "mint_id",
           "rerun", "session_env_names", "stamp", "stop", "write_spool"]
