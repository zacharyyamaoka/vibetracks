"""``POST act/<verb>``: the only writes ``vt serve`` makes (PEP 0011 §6).

    act/answer  {track, need, choice, option?, text?}       -> an ``answer`` record        (capability answer)
    act/ack     {track, of: {kind: need|record|ask, ...}}   -> an ``ack`` record           (answer; edit for a record)
    act/accept  {track, record}                             -> an ``accept`` record        (edit)
    act/reject  {track, record}                             -> a ``reject`` record         (edit)
    act/set     {track, key, value, base?}                  -> an ``edit`` record          (rename for vibe-title, else edit)
    act/feedback {track?, id?, polarity?, observed?, desired?, why?, link?, tracks?, tags?, from?, words?, withdrawn?, became?, blank?}
                                                            -> a feedback note, written (edit; PEP 0023); a producer's row: a
                                                               ``feedback`` override record
    act/note    {id, text, rev}                             -> a feedback note's whole text (edit; PEP 0023; the side panel)
    act/relation {track, kind: repeat|conflict, a, b, clear?, why?}
                                                            -> a ``relation`` record       (edit; PEP 0020)
    act/spec    {track, action: add|edit|defer|activate|withdraw, id?, verb?, statement?, verify?, feature?, description?,
                 tests?, kpi?, sources?, from_feedback?, deferred?}
                                                            -> a ``spec`` record           (edit; PEP 0019 G-4, 0020)
    act/iteration {track, action: add|edit|withdraw, key?, commits?, branch?, title?, parent?, variant?}
                                                            -> an ``iteration`` record     (edit; PEP 0019 G-4, 0020)
    act/rerun   {track, suite?, mode?, target?}             -> starts suites the note declares (rerun)
    act/stop    {track, process?}                           -> stops the run this server started (stop)

    act/base {track, name, text}                               -> the space's view file, plain text (PEP 0021; no record)

Each record verb writes ONE spool file and nothing else (a spec item made from a feedback row, and a row moved, write
two: one write, two facts): ``vt ingest`` (core lane D) appends it to
``records/<host>/<date>.jsonl`` in the track's space, and the writer host's ``vt apply`` (lane F) decides an edit. A
record is a whole ``vt-record/1`` line, checked against the strict schema before it is written, its id minted here
(PEP 0011 §3: "Every id is minted when the spool file is written").

THE SPOOL FILE (what this lane hands lane D): ``<vt home>/spool/<record id>.jsonl`` holding one line, the record, with
its ``schema`` naming the contract; written to a temp name and renamed, so a reader never sees half of one. WHY
``.jsonl``: ``core/ingest.py``'s drain reads only ``*.jsonl`` spool files (the format its own ``spool()`` writes), so a
``.json`` here would sit in the spool forever.

WHO SAID IT. vt stamps ``by``, never the caller (PEP 0011 §2.5): ``person`` from the host's config; ``agent`` and ``sid``
only when the process runs inside an agent session, which the adapters name (``vt-adapter-<agent> session-env``; the
adapters are found the way ``vt ingest`` finds them, PATH first, then the ones bundled with this checkout).
``vt serve`` clears those variables when it starts (``clear_session_env``), so a page started from an agent session
still stamps a click as the person, ``via: page``, and a suite it starts never runs as the agent. Honest-actor, not
authentication.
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

from ..core import schema, viewfiles
from .config import ServeConfig

VERBS = ("rerun", "stop", "set", "answer", "accept", "reject", "ack", "feedback", "note", "relation", "spec", "base", "iteration", "property",
         "release")
RECORD_VERBS = {"set": "edit", "answer": "answer", "accept": "accept", "reject": "reject", "ack": "ack",
                "feedback": "feedback", "relation": "relation", "spec": "spec", "iteration": "iteration"}
#: What act/feedback takes, and what the CLI's flags must match (tests/test_parity.py holds the two together).
FEEDBACK_KEYS = ("track", "id", "polarity", "observed", "desired", "why", "link", "tracks", "tags", "from", "words", "withdrawn", "became", "blank")
SPEC_KEYS = ("track", "action", "id", "verb", "statement", "verify", "feature", "description", "tests", "kpi", "sources",
             "from_feedback", "deferred", "new_id")
ITERATION_KEYS = ("track", "action", "key", "commits", "branch", "title", "parent", "variant")
RELATION_KEYS = ("track", "kind", "a", "b", "clear", "why")
TRACK_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
NEED_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
RECORD_ID = re.compile(r"^[A-Za-z0-9_-]{8,80}$")
ENV_NAME = re.compile(r"^[A-Z][A-Z0-9_]{1,60}$")
ADAPTER_PREFIX = "vt-adapter-"
#: A title is one line, stored exactly as typed (never trimmed: truthful rendering), and this long at most.
TITLE_MAX = 200
#: Observed and desired on an override of a producer's row, each stored exactly as typed (the record schema's own bound).
FEEDBACK_TEXT_MAX = 2000
#: A note's text, or one of its sections. WHY a bound at all: it is one POST.
NOTE_MAX = 512 * 1024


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
    if verb in ("accept", "reject", "feedback", "note", "relation", "spec", "iteration", "base", "property", "release"):
        return "edit"
    if verb == "ack":
        of = payload.get("of")
        return "edit" if isinstance(of, dict) and of.get("kind") == "record" else "answer"
    return verb  # rerun, stop, answer


# ------------------------------------------------------------------------------------------------ who said it

def _adapters_on_path(environ: Mapping[str, str]) -> list[tuple[str, str]]:
    """(agent name, executable) for every ``vt-adapter-<agent>`` on PATH, first hit per name (git's ``git-<cmd>`` rule)."""

    found: dict[str, str] = {}
    # WHY ingest's default when PATHEXT is unset: the same names are adapters here as for vt ingest (find_adapters)
    pathext = environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD")
    exts = [""] + [e.lower() for e in pathext.split(os.pathsep) if e] if os.name == "nt" else [""]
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


def _parse_session_env(stdout: str) -> list[str]:
    """The env vars an adapter's ``session-env`` names, its own variable first: its last line, one of
    - the line the adapters print, ``{agent, env, sid, ...}``, where Claude Code's adds ``clear`` (every variable that
      marks its session, PEP 0011 §2.5's "vt serve clears the adapters' session env vars");
    - a ``vt-adapter/1`` status line, whose ``session_env`` names it (vt-adapter-1 schema);
    - the bare name.
    WHY all three: the adapters own their output, and core/records.py reads ``env`` from the same line."""

    lines = [line.strip() for line in stdout.splitlines() if line.strip()]
    if not lines:
        return []
    last = lines[-1]
    if not last.startswith("{"):
        return [last] if ENV_NAME.match(last) else []
    try:
        info = json.loads(last)
    except ValueError:
        return []
    if not isinstance(info, dict):
        return []
    clear = info.get("clear") if isinstance(info.get("clear"), list) else []
    names = [info.get("env"), info.get("session_env"), *clear]
    return list(dict.fromkeys(n for n in names if isinstance(n, str) and ENV_NAME.match(n)))


def _adapters(environ: Mapping[str, str]) -> list[tuple[str, Path]]:
    """(agent, executable) for every adapter: those on ``environ``'s PATH, then every one ``ingest.find_adapters`` finds
    that they lack (its PATH, then the adapters bundled beside this package), each run by ``ingest.adapter_command``.

    WHY ingest's own lookup (X-01, round 2): from a checkout no ``vt-adapter-*`` is on PATH, so vt serve asked nobody,
    reported ``cleared_env: []`` with CLAUDE_CODE_SESSION_ID set, and a suite the page started ran as the agent.
    C-14 gave ingest the checkout fallback; calling it here keeps one copy of that rule. ``environ``'s PATH is scanned
    too because find_adapters reads only this process's PATH."""

    from ..core import ingest  # noqa: PLC0415 - only at vt serve's start

    found = {agent: Path(exe) for agent, exe in _adapters_on_path(environ)}
    try:
        for agent, exe in ingest.find_adapters().items():
            found.setdefault(agent, exe)
    except Exception:  # noqa: BLE001 - a broken config.toml never stops vt serve clearing what PATH named
        pass
    return list(found.items())


def _recorded_adapters() -> list[tuple[str, str]]:
    """(agent, env var) from ``<vt home>/adapters.json``, which ``vt ingest`` writes from each adapter's status line:
    the variable is cleared even when its adapter could not be run just now (core/records.py reads it the same way)."""

    from ..core import config as core_config  # noqa: PLC0415

    try:
        data = json.loads((core_config.local_dir() / "adapters.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, dict):
        return []
    return [(str(agent), entry["session_env"]) for agent, entry in data.items()
            if isinstance(entry, dict) and isinstance(entry.get("session_env"), str)
            and ENV_NAME.match(entry["session_env"])]


def session_env_names(environ: Mapping[str, str] = os.environ, timeout: float = 5.0) -> list[tuple[str, str]]:
    """(agent, env var) for every session variable set in ``environ`` that an adapter names: each adapter's own
    variable first (the one :func:`stamp` reads), then the rest of its ``clear``, then any ``vt ingest`` recorded.

    WHY whatever the exit code: ``session-env`` exits 1 when the shell is in no session, which says nothing about
    what its variable is called. WHY only the set ones: a variable that is not set is nothing to clear or stamp."""

    from ..core import ingest  # noqa: PLC0415

    out: list[tuple[str, str]] = []
    for agent, exe in _adapters(environ):
        try:
            done = subprocess.run(ingest.adapter_command(exe, "session-env"), capture_output=True, text=True,
                                  timeout=timeout, stdin=subprocess.DEVNULL, env=ingest.adapter_env(exe, dict(environ)))
        except (OSError, subprocess.SubprocessError):
            continue
        out += [(agent, name) for name in _parse_session_env(done.stdout)]
    out += _recorded_adapters()
    named: dict[str, str] = {}
    for agent, name in out:
        if name in environ:
            named.setdefault(name, agent)
    return [(agent, name) for name, agent in named.items()]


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


def _record(config: ServeConfig, record_type: str, track: str, by: dict[str, Any], **fields: Any) -> dict[str, Any]:
    # WHY record_type, not kind: a claim's and a feedback record's own ``kind`` field comes in through ``fields``
    if not config.host:
        raise ActError(409, "this machine has no host id (~/.folder-sync/host.json; vt init writes it)")
    record = {"schema": "vt-record/1", "id": mint_id(), "ts": now_iso(), "host": config.host, "type": record_type,
              "track": track, "by": by, **fields}
    problems = schema.validator("vt-record-1").errors(record)
    if problems:
        raise ActError(400, "not a valid record: " + "; ".join(str(p) for p in problems[:5]))
    return record


def space_of(payload: Mapping[str, Any], state: Mapping[str, Any]) -> str:
    return str(_track_of(payload, state).get("space"))


def attachment_root(config: ServeConfig, payload: Mapping[str, Any], state: Mapping[str, Any]) -> Path:
    """Where the track's attachments are stored on this machine: its space's own root (PEP 0020; one writer per folder)."""

    entry = config.spaces.get(space_of(payload, state))
    if entry is None:
        raise ActError(404, "the track's space is not configured on this machine")
    return entry.path


def write_base(config: ServeConfig, payload: Mapping[str, Any], state: Mapping[str, Any]) -> dict[str, Any]:
    """``act/base`` (PEP 0021): the page's change to a view file: a column dragged, a view picked. WHY no record: the file is not a
    log of anyone's words, it is how this desk looks at them; a person edits the same text by hand, and the file is the truth."""

    _only(payload, {"track", "space", "name", "text"})
    # PEP 0023: the top-level sheet belongs to no track, so it names the space whose file it reads
    named = config.spaces.get(payload["space"]) if isinstance(payload.get("space"), str) else None
    root = named.path if named else attachment_root(config, payload, state)
    try:
        path = viewfiles.write(root, str(payload.get("name")), payload.get("text"))
    except viewfiles.Refused as error:
        raise ActError(400, str(error)) from error
    return {"ok": True, "path": str(path)}


def _find(track_doc: Mapping[str, Any] | None, test) -> bool:
    return bool(track_doc) and any(test(item) for item in track_doc)  # type: ignore[arg-type]


def build_record(config: ServeConfig, verb: str, payload: Mapping[str, Any], state: Mapping[str, Any],
                 track_doc: Mapping[str, Any] | None, by: dict[str, Any]) -> dict[str, Any]:
    """The record a record verb spools, checked against what the bundle shows (an unknown need or record is 404)."""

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
            raise ActError(400, "record is required: the record id of the track's create")
        # WHY only the track's added_by: no edit waits for an accept since PEP 0011 §16, so the page decides one thing,
        # a track an agent added (a reject archives it, an accept keeps it; §15)
        added = (doc.get("added_by") or {}).get("record")
        if rid != added:
            raise ActError(404, f"no record {rid!r} to decide on {track!r} in this bundle")
        return _record(config, verb, track, by, of={"kind": "record", "id": rid})
    if verb == "ack":
        _only(payload, {"track", "of"})
        of = payload.get("of")
        if not isinstance(of, dict):
            raise ActError(400, "of is required: {kind: need, track, id} | {kind: record, id} | {kind: ask, sid, ask}")
        return _record(config, "ack", track, by, of=dict(of))
    if verb == "set":
        _only(payload, {"track", "key", "value", "base", "why"})
        key, value = payload.get("key"), payload.get("value")
        extra = {}
        if "why" in payload:
            if not isinstance(payload["why"], str) or len(payload["why"]) > 500:
                raise ActError(400, "why is a string of at most 500 characters, stored as typed")
            extra["why"] = payload["why"]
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
        return _record(config, "edit", track, by, key=key, value=value, base=base, **extra)
    if verb == "feedback":
        return _record(config, "feedback", track, by, **feedback_fields(payload, state, track, doc))
    if verb == "relation":
        return _record(config, "relation", track, by, **relation_fields(payload, state, track, doc))
    raise ActError(404, f"no verb {verb!r}")


def build_records(config: ServeConfig, verb: str, payload: Mapping[str, Any], state: Mapping[str, Any],
                  track_doc: Mapping[str, Any] | None, by: dict[str, Any]) -> list[dict[str, Any]]:
    """The record or records one write says, every one checked before any is spooled, so a refusal says nothing."""

    if verb == "spec":
        return spec_records(config, payload, state, track_doc, by)
    if verb == "iteration":
        return [iteration_record(config, payload, state, track_doc, by)]
    return [build_record(config, verb, payload, state, track_doc, by)]


def _fold(config: ServeConfig, kind: str) -> list[dict]:
    """This launch's records of one type, from its spaces and its spool: what ``vt spec`` and ``vt iteration`` start from,
    so two clicks in a row see each other before the next ingest."""

    from ..core import space as spaces_mod  # noqa: PLC0415

    lines: list[dict] = []
    for entry in config.spaces.values():
        lines += [line for line in spaces_mod.read_log(entry.path, "records").lines if line.get("type") == kind]
    for path in sorted(config.spool.glob("*.jsonl")) if config.spool.is_dir() else []:
        try:
            lines += [row for row in map(json.loads, path.read_text(encoding="utf-8").splitlines())
                      if isinstance(row, dict) and row.get("type") == kind]
        except (OSError, ValueError):
            continue
    return lines


def spec_records(config: ServeConfig, payload: Mapping[str, Any], state: Mapping[str, Any],
                 track_doc: Mapping[str, Any] | None, by: dict[str, Any]) -> list[dict[str, Any]]:
    """PEP 0019 G-4: what ``vt spec`` says, by its own rule set (``records.spec_plan``), never a second copy of it."""

    from ..core import records, spec_items  # noqa: PLC0415

    track = _track_of(payload, state)["id"]
    _only(payload, set(SPEC_KEYS))
    action = payload.get("action")
    if action not in ("add", "edit", "defer", "activate", "withdraw"):
        raise ActError(400, "action must be add, edit, defer, activate or withdraw")
    inputs: dict[str, Any] = {k: payload[k] for k in ("verb", "statement", "verify", "feature", "description")
                              if payload.get(k) is not None}
    bad = [k for k, v in inputs.items() if not isinstance(v, str)]
    if bad or (payload.get("tests") is not None and not (
            isinstance(payload["tests"], list) and all(isinstance(t, str) for t in payload["tests"]))):
        raise ActError(400, f"{', '.join(bad) or 'tests'} must be text (tests: a list of ids)")
    if payload.get("tests") is not None:
        inputs["tests"] = payload["tests"]
    row = payload.get("from_feedback")
    try:
        if payload.get("kpi") not in (None, ""):
            inputs["kpi"] = records.parse_kpi(str(payload["kpi"]))
        given = payload.get("sources") or []
        if not isinstance(given, list):
            raise records.VerbError("sources must be a list")
        inputs["sources"] = [records.parse_source(s if isinstance(s, str) else json.dumps(s)) for s in given]
        if row:
            inputs["sources"].append({"kind": "feedback", "ref": row})
        items, _ = spec_items.fold(_fold(config, "spec"))
        known = {sid: item for (t, sid), item in items.items() if t == track}
        plan = records.spec_plan(track, action, inputs, known, by_id=payload.get("id"), new_id=payload.get("new_id"),
                                 deferred=payload.get("deferred") is True)
    except records.VerbError as error:
        raise ActError(400, str(error)) from error
    out = [_record(config, "spec", track, by, kind=plan["kind"], target={"kind": "spec", "id": plan["id"]}, **plan["fields"])]
    if row:
        rows = ((state.get("issues") or {}).get("items") or []) if isinstance(state, Mapping) else []
        found = next((x for x in rows if x.get("id") == row and track in (x.get("track"), *(x.get("tracks") or ()))), None)
        if found is None:
            raise ActError(404, f"no feedback or issue {row!r} on {track!r} in this bundle")
        if found.get("filed_as") == "person":
            # PEP 0023: a note says it itself, as soon as every record of this write is checked
            from ..core import feedback_notes as fn  # noqa: PLC0415

            note = fn.find(*notes_paths(config), row, _file_of(state, row))
            if note is None:
                raise ActError(404, f"no feedback note {row!r} here")
            fn.save(note, fn.edit(note, {"became": plan["id"]}), records.person_name(by), "page", ["became"])
        else:
            out.append(_record(config, "feedback", track, by, kind="override", target={"kind": "issue", "id": row}, became=plan["id"]))
    return out


def iteration_record(config: ServeConfig, payload: Mapping[str, Any], state: Mapping[str, Any],
                     track_doc: Mapping[str, Any] | None, by: dict[str, Any]) -> dict[str, Any]:
    """PEP 0019 G-4: what ``vt iteration`` says, by its own rule set (``records.iteration_plan``)."""

    from ..core import iterations, records  # noqa: PLC0415

    track = _track_of(payload, state)["id"]
    _only(payload, set(ITERATION_KEYS))
    action = payload.get("action")
    if action not in ("add", "edit", "withdraw"):
        raise ActError(400, "action must be add, edit or withdraw")
    commits = payload.get("commits")
    if commits is not None and not (isinstance(commits, list) and all(isinstance(c, str) for c in commits)):
        raise ActError(400, "commits must be a list of shas")
    inputs = {k: payload.get(k) for k in ("commits", "branch", "title", "parent", "variant")}
    items = (((track_doc or {}).get("iterations") or {}).get("items") or [])
    declared = iterations.fold_records(_fold(config, "iteration"))
    try:
        plan = records.iteration_plan(track, action, inputs, items, declared, payload.get("key"))
    except records.VerbError as error:
        raise ActError(400, str(error)) from error
    return _record(config, "iteration", track, by, kind=plan["kind"], target={"kind": "iteration", "id": plan["key"]},
                   **plan["fields"])


def relation_fields(payload: Mapping[str, Any], state: Mapping[str, Any], track: str,
                    track_doc: Mapping[str, Any] | None) -> dict[str, Any]:
    """PEP 0020: two rows or spec items this bundle shows on the track, marked (or, with ``clear``, marked as not) a
    repeat or a conflict."""

    from ..core import records  # noqa: PLC0415

    _only(payload, set(RELATION_KEYS))
    kind = payload.get("kind")
    if kind not in ("repeat", "conflict"):
        raise ActError(400, "kind must be repeat or conflict")
    rows = ((state.get("issues") or {}).get("items") or []) if isinstance(state, Mapping) else []
    shown = {x.get("id") for x in rows if isinstance(x, dict) and x.get("track") == track}
    shown |= {x.get("id") for x in (track_doc or {}).get("spec_items") or [] if isinstance(x, dict)}
    a, b = payload.get("a"), payload.get("b")
    for one in (a, b):
        if one not in shown:
            raise ActError(404, f"no row or spec item {one!r} on {track!r} in this bundle")
    why = payload.get("why")
    if why is not None and not isinstance(why, str):
        raise ActError(400, "why must be text")
    try:
        line = records.relation_line(track, kind, a, b, {}, clear=payload.get("clear") is True, why=why or None)
    except records.VerbError as error:
        raise ActError(400, str(error)) from error
    return {k: v for k, v in line.items() if k not in ("type", "track", "by")}


def notes_paths(config: ServeConfig) -> tuple[Path | None, dict[str, Path]]:
    return config.feedback_folder, {name: entry.path for name, entry in config.spaces.items()}


def notes_folder(config: ServeConfig, state: Mapping[str, Any] | None = None, track: Any = None) -> Path:
    """Where a new note lands: ``[feedback] folder``, else the space of its track, else the home space's own."""

    from ..core import feedback_notes as fn  # noqa: PLC0415

    if config.feedback_folder is not None:
        return Path(config.feedback_folder)
    space = next((t.get("space") for t in (state or {}).get("tracks") or [] if isinstance(t, dict) and t.get("id") == track), None) if track else None
    entry = config.spaces.get(space or config.home_space or "") or next(iter(config.spaces.values()), None)
    if entry is None:
        raise ActError(404, "no space is configured on this machine")
    return entry.path / fn.FOLDER


def vault_context(config: ServeConfig) -> tuple[Path | None, list[Path], dict[str, str] | None]:
    """(the root links resolve in, the note folders, the vault): the vault, or the folder above the notes with no vault."""

    from ..core import feedback_notes as fn  # noqa: PLC0415

    try:
        home = notes_folder(config)
    except ActError:
        return None, [], None
    where = fn.vault_of(home, config)
    root = Path(where["root"]) if where else home.parent
    folders = [f for f in fn.folders(*notes_paths(config)) if root in f.parents]
    return root, folders, where


def attachment_view(root: Path, name: str, spaces: Mapping[str, Path]) -> dict[str, Any]:
    """What the page needs of a file it just stored: where it is, and how a note embeds it."""

    from ..core import attachments, feedback_notes as fn  # noqa: PLC0415
    from ..core.state import local_key  # noqa: PLC0415

    return {"name": name, "kind": attachments.kind_of(name), "ref": fn.ref_maker(spaces, local_key)(Path(root) / attachments.FOLDER / name),
            "embed": fn.embed_of(name)}


def _text_field(payload: Mapping[str, Any], name: str) -> str:
    value = payload[name]
    if not isinstance(value, str) or len(value.encode("utf-8")) > NOTE_MAX:
        raise ActError(400, f"{name} must be text of at most {NOTE_MAX // 1024} KB")
    return value


SECTION_OF = {"observed": "Observed", "desired": "Desired", "why": "Why"}


def _refuse_stale(note: Any, payload: Mapping[str, Any], fields: Mapping[str, Any]) -> None:
    """``was`` (optional, not a CLI flag): the text of each section the page's editor loaded. A section the note now holds differently was
    changed since (Obsidian, an agent, another window), and the edit is refused with what it holds now, so a side panel that autosaves
    never writes over a change it has not seen. WHY: the Sheet in the Feedback table saves as you type (data-ui CONTRACT §46)."""

    was = payload.get("was")
    if was is None or note is None:
        return
    if not isinstance(was, dict) or not all(k in SECTION_OF and isinstance(v, str) for k, v in was.items()):
        raise ActError(400, "was must be {observed|desired|why: the text the editor loaded}")
    for name, loaded in was.items():
        if name not in fields:
            continue
        held = note.sections.get(SECTION_OF[name], "")
        if held.strip() != loaded.strip():
            shown = " ".join(held.split())[:80]
            raise ActError(409, f"{SECTION_OF[name]} changed on disk since this page read it. It now reads: {shown}" + ("..." if len(" ".join(held.split())) > 80 else ""),
                           now=held)


def _spec_known(config: ServeConfig, tracks: list[str], sid: str) -> bool:
    for track in tracks:
        try:
            doc = json.loads((config.bundle / "tracks" / f"{track}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if any(isinstance(x, dict) and x.get("id") == sid for x in doc.get("spec_items") or []):
            return True
    return False


def _file_of(state: Mapping[str, Any], rid: Any) -> str | None:
    """A note's name as the bundle last said it: one read instead of the whole folder, on a server a pass is keeping busy."""

    block = state.get("issues") or {}
    return next((x["note"].get("file") for x in [*(block.get("items") or ()), *(block.get("withdrawn") or ())] if x.get("id") == rid and x.get("note")), None)


def write_feedback(config: ServeConfig, payload: Mapping[str, Any], state: Mapping[str, Any], by: Mapping[str, Any]) -> dict[str, Any] | None:
    """PEP 0023: act/feedback on a note: a new row (no ``id``), or an edit, withdraw or restore of one, written to its file at once.
    None when the id is no note's: a producer's row, whose edit stays an override record. Refused: a new row that says nothing; a
    track or a spec item this machine does not know. Text is stored as typed."""

    from ..core import feedback_notes as fn, issues, records, spec_items  # noqa: PLC0415

    _only(payload, {*FEEDBACK_KEYS, "was"})
    rid = payload.get("id")
    note = None
    if "blank" in payload and (payload["blank"] is not True or rid is not None):
        raise ActError(400, "blank is true, on a new row")
    if rid is not None:
        if not isinstance(rid, str) or not issues.ID.match(rid):
            raise ActError(400, "id must be the row's issue id")
        note = fn.find(*notes_paths(config), rid, _file_of(state, rid))
        if note is None:
            if issues.FEEDBACK_ID.match(rid):
                raise ActError(404, f"no feedback note {rid!r} here")
            return None
    known = {t.get("id") for t in state.get("tracks") or [] if isinstance(t, dict)}
    fields: dict[str, Any] = {}
    if "polarity" in payload:
        if payload["polarity"] not in (*issues.POLARITIES, None):
            raise ActError(400, "polarity must be 'positive' or 'negative'")
        fields["polarity"] = payload["polarity"]
    for name in ("observed", "desired", "why"):
        if name in payload:
            fields[name] = _text_field(payload, name)
    for name in ("tracks", "tags"):
        if name in payload:
            value = payload[name]
            if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
                raise ActError(400, f"{name} must be a list of words")
            fields[name] = list(dict.fromkeys(x.strip() for x in value if x.strip()))
    for name in ("from", "words"):
        if name in payload:
            if not isinstance(payload[name], str):
                raise ActError(400, f"{name} must be text")
            fields[name] = payload[name]
    if "words" in fields and fields["words"] not in fn.WORDS:
        raise ActError(400, "words must be 'exact' or 'ai'")
    for name in fields.get("tracks") or ():
        if name not in known:
            raise ActError(404, f"no track {name!r} in this bundle")
    if "link" in payload:
        if payload["link"] is not None and not isinstance(payload["link"], str):
            raise ActError(400, "link must be text: a URL or a [[note#^block]]; null clears it")
        fields["source"] = (payload["link"] or "").strip() or None
    if "became" in payload:
        became = payload["became"]
        if became is not None and (not isinstance(became, str) or not spec_items.SPEC_ID.match(became)):
            raise ActError(400, "became must be a spec item's id (VT-076.1), or null to clear it")
        where = [t for t in [payload.get("track"), *(note.tracks if note else ())] if isinstance(t, str)]
        if became is not None and not _spec_known(config, where, became):
            raise ActError(404, f"no spec item {became!r} on {', '.join(where) or 'this row'} in this bundle")
        fields["became"] = became
    _refuse_stale(note, payload, fields)
    if "withdrawn" in payload:
        if not isinstance(payload["withdrawn"], bool):
            raise ActError(400, "withdrawn must be true or false")
        if note is None:
            raise ActError(400, "withdrawn is for a row that exists: send its id")
        fields["withdrawn"] = True if payload["withdrawn"] else None
    if note is None:
        track = payload.get("track")
        if track is not None and track not in known:
            raise ActError(404, f"no track {track!r} in this bundle")
        # WHY `blank` and not simply no check: a row that says nothing stays refused by default, for a script as for a stray call. New (Zach: "a New
        # button in the top right") asks for one by name, as a note made in Obsidian is empty until it is written
        if not payload.get("blank") and not fn.says_something(fields.get("observed", ""), fields.get("desired", "")):
            raise ActError(400, "say what was observed or what is desired; both boxes empty says nothing")
        name = records.person_name(by)
        props = {"polarity": fields.get("polarity"), "from": fields.get("from") or name, "filed_by": name,
                 "words": fields.get("words") or "exact", "tracks": fields.get("tracks", [track] if track else []), "tags": fields.get("tags") or None,
                 "source": fields.get("source")}
        made = fn.create(notes_folder(config, state, track), props, {"Observed": fields.get("observed", ""), "Desired": fields.get("desired", ""),
                                                       "Why": fields.get("why", "")}, datetime.now(timezone.utc), via="page")
        return {"ok": True, "issue": made.id, "file": made.path.name, "type": "feedback", "by": dict(by)}
    fn.save(note, fn.edit(note, {**fields, **({"tags": fields["tags"] or None} if "tags" in fields else {})}), records.person_name(by), "page", list(fields))
    return {"ok": True, "issue": note.id, "file": note.path.name, "type": "feedback", "by": dict(by)}


def note_trail(config: ServeConfig, state: Mapping[str, Any], rid: Any) -> dict[str, Any] | None:
    """PEP 0023: who said a row first and what changed it, computed now, for the panel. None for a row with no note."""

    from ..core import feedback_notes as fn  # noqa: PLC0415

    note = fn.find(*notes_paths(config), str(rid), _file_of(state, rid)) if isinstance(rid, str) else None
    return fn.trail_of(note) if note is not None else None


def write_note(config: ServeConfig, payload: Mapping[str, Any], state: Mapping[str, Any], by: Mapping[str, Any]) -> dict[str, Any]:
    """PEP 0023: the side panel's edit, the note's whole text. ``rev`` is the sha256 of the text it started from: a file that changed
    since is never overwritten (409, with what it holds now), so an Obsidian save a moment ago survives."""

    from ..core import feedback_notes as fn, records  # noqa: PLC0415

    _only(payload, {"id", "text", "rev"})
    note = fn.find(*notes_paths(config), str(payload.get("id")), _file_of(state, payload.get("id")))
    if note is None:
        raise ActError(404, f"no feedback note {payload.get('id')!r} here")
    text = _text_field(payload, "text")
    now = hashlib.sha256(note.text.encode("utf-8")).hexdigest()
    if payload.get("rev") != now:
        raise ActError(409, "this note changed on disk since it was opened", text=note.text, rev=now)
    fn.save(note, text, records.person_name(by), "page", ["the note"])
    return {"ok": True, "issue": note.id, "rev": hashlib.sha256(text.encode("utf-8")).hexdigest()}


def write_property(config: ServeConfig, payload: Mapping[str, Any]) -> dict[str, Any]:
    """``act/property`` (PEP 0023): the note panel's "Property type" menu, one key's type in the vault's ``.obsidian/types.json``
    (``vt property-type``, core/properties.py). ``type`` is a type's name, or ``auto`` for Obsidian's Automatic. WHY no record: the file
    is the vault's own and Obsidian's; vt only sets or removes one key in it."""

    from ..core import properties  # noqa: PLC0415

    _only(payload, {"key", "type"})
    root, _folders, where = vault_context(config)
    if root is None or not where:
        raise ActError(404, "the feedback folder lies in no Obsidian vault")
    try:
        types = properties.set_type(Path(where["root"]), payload.get("key"), payload.get("type"))
    except properties.PropertyError as error:
        raise ActError(400, str(error)) from error
    return {"ok": True, "types": types}


def write_release(config: ServeConfig, payload: Mapping[str, Any], by: Mapping[str, Any]) -> dict[str, Any]:
    """``act/release`` (PEP 0034): the Releases page's Add release, one new note in the release register, ``vt release add``'s own write
    (core/release_notes.py's ``add``) with its own refusal: a sub-assembly and version that already has a note is refused (409), because a
    passed release is never edited. Then the served bundle's ``releases`` is rewritten at once (a pass takes seconds)."""

    from ..core import feedback_notes as fn, records, release_notes as rn, state as core_state  # noqa: PLC0415

    spaces = {name: entry.path for name, entry in config.spaces.items()}
    where = rn.folders(config.releases_folder, spaces)
    if config.releases_folder is not None:
        folder = Path(config.releases_folder)
    elif spaces:
        folder = Path(spaces.get(config.home_space or "") or next(iter(spaces.values()))) / rn.FOLDER
    else:
        raise ActError(404, "no [releases] folder in config.toml and no space to hold one")
    try:
        release = rn.add(folder, where, dict(payload), records.person_name(by), datetime.now().date())
    except rn.Refused as error:
        raise ActError(409 if "already" in str(error) else 400, str(error)) from error
    vault = fn.vault_of(folder, config)
    ref = fn.ref_maker(spaces, core_state.local_key)
    rn.patch_bundle(config.bundle, rn.report(where, vault, ref))
    row = rn.rows([release], vault, ref)[0]
    return {"ok": True, "release": row["id"], "file": release.path.name,
            "said": f"released {release.subassembly} {release.version}", "row": row}


def feedback_fields(payload: Mapping[str, Any], state: Mapping[str, Any], track: str,
                    track_doc: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """An override record's fields (PEP 0018): a person's edit of a producer's row, by its id. A note's row never comes here
    (:func:`write_feedback`). Refused: an id the bundle does not show on this track, a withdraw (the producer owns the row), and a
    row that would say nothing. Text is stored as typed. ``became`` changes no words, so it may be sent alone."""

    from ..core import issues, records, spec_items  # noqa: PLC0415

    _only(payload, set(FEEDBACK_KEYS))
    fields: dict[str, Any] = {}
    if "polarity" in payload:
        if payload["polarity"] not in issues.POLARITIES:
            raise ActError(400, "polarity must be 'positive' or 'negative'")
        fields["polarity"] = payload["polarity"]
    for name in ("observed", "desired"):
        if name in payload:
            if not isinstance(payload[name], str) or len(payload[name]) > FEEDBACK_TEXT_MAX:
                raise ActError(400, f"{name} must be text of at most {FEEDBACK_TEXT_MAX} characters")
            fields[name] = payload[name]
    if "link" in payload:
        if payload["link"] is not None and not isinstance(payload["link"], str):
            raise ActError(400, "link must be text: a URL or a [[note#^block]]; null clears it")
        fields["link"] = records.parse_link(payload["link"] or "")
    if "became" in payload:
        became = payload["became"]
        if became is not None and (not isinstance(became, str) or not spec_items.SPEC_ID.match(became)):
            raise ActError(400, "became must be a spec item's id (VT-076.1), or null to clear it")
        if became is not None and not any(isinstance(x, dict) and x.get("id") == became for x in (track_doc or {}).get("spec_items") or []):
            raise ActError(404, f"no spec item {became!r} on {track!r} in this bundle")
        fields["became"] = became
    rid = payload.get("id")
    if not isinstance(rid, str) or not issues.ID.match(rid):
        raise ActError(400, "id must be the row's issue id")
    items = ((state.get("issues") or {}).get("items") or []) if isinstance(state, Mapping) else []
    row = next((x for x in items if isinstance(x, dict) and x.get("track") == track and x.get("id") == rid), None)
    if row is None:
        raise ActError(404, f"no feedback or issue {rid!r} on {track!r} in this bundle")
    if "withdrawn" in payload:
        raise ActError(409, f"{rid!r} is its producer's row: it can be edited here, never withdrawn")
    if not fields:
        raise ActError(400, "say what to change")
    if set(fields) > {"became", "link", "polarity"}:
        words = {"observed": row.get("observed") if isinstance(row.get("observed"), str) else "",
                 "desired": row.get("desired") if isinstance(row.get("desired"), str) else "", **fields}
        if not issues.says_something({**words, **{box: [m["name"] for m in row.get(box) or [] if isinstance(m, dict)] for box in ("observed_media", "desired_media")}}):
            raise ActError(400, "say what was observed or what is desired; both boxes empty says nothing")
    return {"kind": "override", "target": {"kind": "issue", "id": rid}, **fields}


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


__all__ = ["ActError", "FEEDBACK_KEYS", "ITERATION_KEYS", "RELATION_KEYS", "SPEC_KEYS", "VERBS", "attachment_root",
           "build_record", "build_records", "capability_for", "clear_session_env", "edit_keys", "feedback_fields",
           "mint_id", "space_of",
           "rerun", "session_env_names", "stamp", "stop", "write_spool"]
