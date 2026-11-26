"""What people and agents *say* (PEP 0011 §2.5): the record verbs, who said it, and reading it back.

    vt remember <track> <decision|dead_end|gotcha|convention> "<text>" [--why …] [--evidence gate:x …]
                [--supersedes ID] [--builds-on ID …] [--top]
    vt claim <track> done "<text>" --target gate:<id> | "kpi:<id> >= 3" | test:<id> | feature:<id> | need:<id>
    vt claim <track> audit ["<text>"] --verdict pass|fail|mixed|blocked [--file <ref>] [--effort xhigh]
    vt claim <track> note "<text>"
    vt feedback [<track>] add [--positive|--negative] [--observed "…"] [--desired "…"] [--why "…"] [--blank] [--tracks a,b] [--tags x,y]
                [--observed-media <file> …] [--desired-media <file> …] [--link <where it came from>]
    vt feedback edit <id> [the same; --comment "…" adds an agent's words in an [!ai] callout]
    vt feedback withdraw <id> | restore <id>               the note says so; a producer's row is edited, never withdrawn
    vt feedback edit <id> --became VT-076.1                the spec item the row became (PEP 0019; '' clears it)
    vt feedback file [<id>]                                prints the folder, or the note's path (PEP 0023)
    vt feedback history <id>                               who said it first and what changed it (PEP 0023)
    vt feedback mine [--since …] [--dry-run]               finds feedback in what the person said (core/mine.py)
    vt feedback migrate --to <folder> [--dry-run]          the rows records hold, as notes (core/feedback_migrate.py)
    vt spec <track> add --shall|--should "<statement>" --verify test|kpi|analysis|inspection|demonstration
                [--feature VT-076] [--id VT-076.3] [--test <id> …] [--kpi "<id> <op> <value>"] [--description …]
                --source feedback:<id> | note:<ref> | quote:<words> | paper:<ref> | url:<url> … [--from-feedback <id>]
    vt spec <track> edit <id> [--statement …] [--shall|--should [<statement>]] [--verify …] [--test …] [--kpi …] …
    vt spec <track> defer <id> | activate <id> | withdraw <id> | list [--json] | file
    vt spec <track> repeat <id> --of <id> [--clear] | conflict <id> --with <id> [--clear]     (PEP 0020)
    vt iteration <track> add --commits <sha>[,<sha>…] [--parent G4-1|<sha>|<key>] [--variant] [--title …]
    vt iteration <track> edit <key> [--title …] [--commits …] [--parent …] | withdraw <key> | list [--json]
    vt answer <track> <need> recommended | default | option <name> | other "<text>"
    vt answers <track> [--json]                                                           what a loop reads
    vt set <track> <key> <value…> | --unset
    vt accept <record> | vt reject <record> [--why …]                     rejecting a new track archives it
    vt ack need <track> <need> | ask <sid> <ask> --track <t> | record <id>
    vt new <space> <id> --title … [--parent …] [--goal …] [--done-when …] [--target …] [--priority N]
    vt bind <track> | --clear [--sid <sid>]

**What was said never becomes what was measured** (PEP 0011 §3). A record feeds the waiting count (answers), the
brief and memory, the "claimed" column (claims are checked, never trusted) and note changes, which only the writer
host applies (``vt apply``). Nothing here writes a log: every verb drops one spool file (``ingest.spool``), the id
minted here, and ``vt ingest`` on this host appends it to ``records/<host>/<UTC day>.jsonl`` in the track's space.

**vt stamps ``by``, never the caller** (§2.5): ``person`` from config.toml; ``agent``, ``model`` and ``sid`` when the
command runs inside an agent session, detected by the env var the adapter names (``vt-adapter-<agent> session-env``,
or ``session_env`` in ``~/.vibetracks/adapters.json``, which ``vt ingest`` writes). The core never names an agent.
**Every verb works the same for an agent as for a person** (PEP 0011 §16, amended 2026-10-26: "Agents should be able
to do everything a human can do"): the stamp is provenance, never a permission. An agent's edit is applied as a
person's is, its answer and its accept count, and the record and the page say it was an agent's.

Exit status: 0 done, 1 an error (the message says what to run), 2 a usage error, 3 refused (a key that points at
files, from a machine that is not the space's writer host).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import yaml

from . import config as cfg
from . import filecache, ingest, rules, schema
from . import space as spaces_mod
from .check import DEPRECATED_KEYS, RETIRED_KEYS, front_matter

RECORD = "vt-record/1"
MEMORY_KINDS = ("decision", "dead_end", "gotcha", "convention")
#: lease / release (PEP 0016): an agent takes or gives back one issue; the lease lapses unless its activity renews it
CLAIM_KINDS = ("done", "audit", "note", "lease", "release")
VERDICTS = ("pass", "fail", "mixed", "blocked")
CHOICES = ("recommended", "default", "option", "other")
TARGET_KINDS = ("test", "feature", "gate", "kpi", "need", "issue")
#: Keys that point at files, or steer the join: edited on the writer host only. WHY (§2.5): a remote edit could
#: otherwise point an export at any local file.
WRITER_ONLY_KEYS = ("vibe-kpi", "vibe-readme", "vibe-tabs", "vibe-reports", "vibe-spec", "vibe-sessions", "vibe-history")
EXIT_ERROR, EXIT_USAGE, EXIT_REFUSED = 1, 2, 3
SESSION_ENV_TIMEOUT_S = 5
TRACK_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
SID = re.compile(r"^[a-z0-9][a-z0-9-]*:.+$")
AGENT = re.compile(r"^[a-z0-9][a-z0-9-]*$")
ENV_VAR = re.compile(r"^[A-Z][A-Z0-9_]{1,60}$")
EMAIL = re.compile(r"^[^@ ]+@[^@ ]+[.][^@ ]+$")
RECORD_ID = re.compile(r"^[A-Za-z0-9_-]{8,80}$")


class VerbError(Exception):
    """A verb can't run; the message says what to run instead."""

    code = EXIT_ERROR


class Refused(VerbError):
    """A key only the writer host edits, from another machine."""

    code = EXIT_REFUSED


def edit_keys() -> tuple[str, ...]:
    """The keys an edit record may set: the schema's list, never a second copy of it."""

    return tuple(schema.load("vt-record-1")["properties"]["key"]["enum"])


def _now() -> datetime:
    return datetime.now(timezone.utc)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ------------------------------------------------------------------------------------------------ who is speaking


@dataclass(frozen=True)
class AgentSession:
    """The agent session this process runs inside, as its adapter names it."""

    agent: str
    sid: str
    model: str | None = None
    account: str | None = None
    env: str | None = None
    #: the adapter says this process is a subagent whose env names its parent's session (``child: true``)
    child: bool = False


def _known_adapters() -> dict[str, dict]:
    """``~/.vibetracks/adapters.json``: ``{agent: {path, session_env}}``, written by ``vt ingest`` from each adapter's
    status line (PEP 0011 §2.7's ``session_env``)."""

    try:
        data = json.loads((cfg.local_dir() / "adapters.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): v for k, v in data.items() if isinstance(v, dict)} if isinstance(data, dict) else {}


def _ask_adapter(exe: Path, environ: dict[str, str]) -> dict | None:
    """``<exe> session-env``: one JSON line naming the session this shell is inside (its ``sid`` null when none)."""

    try:
        done = subprocess.run(ingest.adapter_command(exe, "session-env"), capture_output=True, text=True,
                              timeout=SESSION_ENV_TIMEOUT_S, env=ingest.adapter_env(exe, environ),
                              stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    for body in reversed(done.stdout.splitlines()):
        try:
            value = json.loads(body)
        except ValueError:
            continue
        return value if isinstance(value, dict) else None
    return None


def agent_session(environ: dict[str, str] | None = None) -> AgentSession | None:
    """The agent session this process is inside, or None (PEP 0011 §2.5, "How authorship is stamped").

    Each adapter on PATH (and each one ``vt ingest`` recorded in ``adapters.json``) is asked. When ``adapters.json``
    names the adapter's env var and that var is unset, the adapter is not run: this shell is not inside its agent."""

    environ = dict(os.environ if environ is None else environ)
    known = _known_adapters()
    try:
        on_path = ingest.find_adapters()
    except Exception:  # noqa: BLE001 - a broken PATH entry never blocks a verb
        on_path = {}
    for name in dict.fromkeys([*known, *on_path]):
        entry = known.get(name) or {}
        var = entry.get("session_env") if isinstance(entry.get("session_env"), str) else None
        native = environ.get(var) if var and ENV_VAR.match(var) else None
        if var and not native:
            continue
        exe = on_path.get(name) or (Path(entry["path"]) if isinstance(entry.get("path"), str) else None)
        info = _ask_adapter(exe, environ) if exe is not None and exe.exists() else None
        sid = info.get("sid") if isinstance(info, dict) and isinstance(info.get("sid"), str) else None
        if sid is None and native:
            sid = f"{name}:{native}"
        if sid is None or not SID.match(sid) or len(sid) > 200:
            continue
        agent = info.get("agent") if isinstance(info, dict) and isinstance(info.get("agent"), str) \
            and AGENT.match(info["agent"]) else sid.split(":", 1)[0]
        model = info.get("model") if isinstance(info, dict) and isinstance(info.get("model"), str) else None
        account = info.get("account") if isinstance(info, dict) and isinstance(info.get("account"), str) else None
        if account is not None and ("@" in account or len(account) > 40):
            account = None                         # a label such as "work", never an email (vt-record/1 by.account)
        child = isinstance(info, dict) and info.get("child") is True
        return AgentSession(agent, sid, model or None, account or None, var or (info or {}).get("env"), child)
    return None


def person_of(config: cfg.Config) -> str:
    person = config.person
    if not person or not EMAIL.match(person):
        raise VerbError(f"no person in {config.path}: run `vt init --person you@example.com` (records name who said "
                        "them by email; vt keeps no accounts)")
    return person


def stamp(config: cfg.Config, session: AgentSession | None, via: str = "cli") -> dict[str, Any]:
    """``by`` for a record this host writes. WHY vt stamps it, never the caller: the record and the page say who did
    it, an agent or the person, whatever the caller passes (PEP 0011 §2.5, §16). Provenance only: no verb reads it to
    refuse."""

    by: dict[str, Any] = {"person": person_of(config)}
    if session is not None:
        by["agent"] = session.agent
        if session.model:
            by["model"] = session.model
        by["sid"] = session.sid
        if session.account:
            by["account"] = session.account
    by["via"] = via
    return by


# ------------------------------------------------------------------------------------------------ notes


@dataclass
class Note:
    """A track's note as this host reads it: from the space's writer copy (PEP 0011 §1, "Reading")."""

    track: str
    space: spaces_mod.Space
    path: Path
    raw: bytes
    data: dict

    @property
    def sha(self) -> str:
        return sha256(self.raw)

    @property
    def text(self) -> str:
        return self.raw.decode("utf-8")


def find_note(track: str, config: cfg.Config, host: str | None = None) -> Note | None:
    if not TRACK_ID.match(track or ""):
        return None
    host = host if host is not None else cfg.this_host_or_none()
    found = spaces_mod.find_track(track, config, host)
    if found is None:
        return None
    space, path = found
    raw = path.read_bytes()
    data, _why = front_matter(raw.decode("utf-8", errors="replace"))
    return Note(track, space, path, raw, data or {})


def require_note(track: str, config: cfg.Config) -> Note:
    note = find_note(track, config)
    if note is None:
        known = sorted({p.stem for s in spaces_mod.spaces(config)
                        for p in (s.writer_root(cfg.this_host_or_none()) / "tracks").glob("*.md")})
        hint = f" (tracks here: {', '.join(known[:12])}{' …' if len(known) > 12 else ''})" if known else \
            " (no tracks in this host's spaces: run `vt init`, or `vt space join`)"
        raise VerbError(f"no track {track!r} in this host's spaces{hint}")
    return note


def all_notes(config: cfg.Config, host: str | None = None) -> dict[str, Note]:
    """Every note this host reads, by id (the first space wins on a duplicate; ``vt check`` names the duplicate)."""

    host = host if host is not None else cfg.this_host_or_none()
    out: dict[str, Note] = {}
    for space in spaces_mod.spaces(config):
        folder = space.writer_root(host) / "tracks"
        for path in sorted(folder.glob("*.md")) if folder.is_dir() else []:
            if path.stem in out or not TRACK_ID.match(path.stem):
                continue
            raw = path.read_bytes()
            data, _ = front_matter(raw.decode("utf-8", errors="replace"))
            if isinstance(data, dict) and data.get("vibe-track") == 1:
                out[path.stem] = Note(path.stem, space, path, raw, data)
    return out


def top_of(track: str, notes: dict[str, Note]) -> str:
    """The top-level track above ``track`` in its own space (itself when it has no parent)."""

    seen = [track]
    cursor = notes[track].data.get("vibe-parent") if track in notes else None
    while isinstance(cursor, str) and cursor in notes and cursor not in seen \
            and notes[cursor].space.name == notes[track].space.name:
        seen.append(cursor)
        cursor = notes[cursor].data.get("vibe-parent")
    return seen[-1]


# ------------------------------------------------------------------------------------------------ saying it


def say(line: dict[str, Any], *, space: str | None = None, now: datetime | None = None) -> tuple[dict, Path]:
    """Spool one ``vt-record/1`` line this host wrote and return ``(line, spool file)``.

    The id is minted here, once (a re-drain never makes a second one), and the line is checked against the strict
    schema first, because ``vt check --strict`` holds this host's own files to it."""

    now = now or _now()
    host = cfg.this_host()
    full = {"schema": RECORD, "id": ingest.mint_id(), "ts": rules.fmt_ts(now), "host": host, **line}
    errors = schema.validator("vt-record-1", "strict").errors(full)
    if errors:
        raise VerbError(f"not a vt-record/1 line: {errors[0]}")
    try:
        path = ingest.spool([full], space=space, now=now)
    except OSError as exc:
        raise VerbError(f"could not spool the record ({exc}); nothing was said") from exc
    return full, path


def say_event(line: dict[str, Any], *, now: datetime | None = None) -> tuple[dict, Path]:
    """Spool one ``vt-event/1`` line (a ``bind``), checked against the strict schema."""

    now = now or _now()
    full = {"schema": "vt-event/1", "id": ingest.mint_id(), "ts": rules.fmt_ts(now), "host": cfg.this_host(),
            "src": "vt/cli", **line}
    errors = schema.validator("vt-event-1", "strict").errors(full)
    if errors:
        raise VerbError(f"not a vt-event/1 line: {errors[0]}")
    try:
        path = ingest.spool([full], now=now)
    except OSError as exc:
        raise VerbError(f"could not spool the event ({exc})") from exc
    return full, path


# ------------------------------------------------------------------------------------------------ reading it back


@dataclass
class Said:
    """One record as read: the line, the space whose ``records/`` held it (None: still in this host's spool), and
    whether the schema refused it only for its ``key`` (an edit of a key no record may set)."""

    line: dict
    space: str | None
    bad_key: bool = False

    @property
    def pending(self) -> bool:
        return self.space is None


@dataclass
class SaidRead:
    records: list[Said] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    def of_type(self, *types: str) -> list[Said]:
        return [s for s in self.records if s.line.get("type") in types]

    def by_id(self) -> dict[str, Said]:
        return {s.line["id"]: s for s in self.records}


def _classify(line: Any, host: str | None) -> tuple[str, bool]:
    """``("ok"|"skip", bad_key)``: read mode, except that an edit refused only for its key is kept (flagged), so the
    writer host can say why it never applies, instead of the line vanishing as "bad"."""

    if not isinstance(line, dict) or line.get("schema") != RECORD:
        return "skip", False
    if line.get("type") not in schema.known_types("vt-record-1"):
        return "skip", False                 # newer than this vt: skipped, counted by vt state
    errors = schema.validator("vt-record-1", "read").errors(line)
    if not errors:
        return "ok", False
    if line.get("type") == "edit" and all(e.path == "key" for e in errors):
        return "ok", True
    return "skip", False


#: A day file's record line, by a digest of its exact text -> :func:`_classify`'s verdict (bounded as state's own memo).
_CLASSIFIED: dict[bytes, tuple[str, bool]] = {}
_CLASSIFIED_MAX = 1_000_000


def _classified(body: str, line: Any) -> tuple[str, bool]:
    """:func:`_classify` of a day file's line, remembered by the line's text. WHY (2026-11-13): apply reads every record
    before each state pass, and checking every line against the schema again was nearly all of its ~0.35 s; a verdict
    depends only on the text and the schema, both fixed for this process (state.valid_line's rule, PEP 0017)."""

    key = hashlib.blake2b(body.encode("utf-8"), digest_size=16).digest()
    held = _CLASSIFIED.get(key)
    if held is None:
        if len(_CLASSIFIED) >= _CLASSIFIED_MAX:
            _CLASSIFIED.clear()
        held = _CLASSIFIED[key] = _classify(line, None)
    return held


def _lines(raw: bytes) -> Iterable[str]:
    chunks = raw.decode("utf-8", errors="replace").split("\n")
    return chunks[:-1]                         # a last line with no newline is a write in progress: skipped


#: What SpecVerdicts and its readers read of an item row: ``_is`` (item_id, title), ``verdict`` (success, features),
#: state's guards (the latest row's title and features). A row keeps these and nothing else (:func:`_item_rows`).
VERDICT_FIELDS = ("item_id", "title", "success", "features")
#: One row per distinct verdict row, by a digest of its JSON text, across every kept items file; started over past
#: ``_ROWS_MAX`` (bounded as state's line memo).
_ROWS: dict[bytes, dict] = {}
_ROWS_MAX = 100_000


def _item_rows(raw: bytes) -> tuple[list[dict], dict[str, list[dict]]]:
    """A spec run's items file (``runs_table.jsonl``'s ``items.path``): its rows that ran, and an empty map that
    ``SpecVerdicts.hits`` fills with the rows each test it is asked about matches (the file never changes under it: a
    changed file is parsed anew, with a new map).

    WHY a row is what a verdict reads, one per distinct row (2026-11-25): every counted run's items were kept in full,
    once per run, and the issue guards read every run since an issue was reported. ClaudeParty's unit suite writes
    ~2,800 rows a run (1.4 MB) and had 120 counted runs: 558 MB of vt serve's resident memory, ~5.5 MB more with each
    run. A row's message, duration, links and media are read by nothing here, and run after run the four fields that
    are read are the same: kept as one shared row they cost a pointer per run. Equal JSON text is the key, so a
    ``success`` of ``1`` is never taken for ``true`` (a verdict asks ``is True``). Shared and read-only, as everything
    filecache keeps."""

    rows = []
    if len(_ROWS) >= _ROWS_MAX:
        _ROWS.clear()
    for body in _lines(raw):
        try:
            row = json.loads(body) if body.strip() else None
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("ran") is not False:
            slim = {key: row[key] for key in VERDICT_FIELDS if key in row}
            text = hashlib.blake2b(json.dumps(slim, ensure_ascii=False).encode("utf-8"), digest_size=16).digest()
            held = _ROWS.get(text)
            if held is None:
                held = _ROWS[text] = filecache.shared_keys(slim)
            rows.append(held)
    return rows, {}


def read_records(config: cfg.Config, *, spool: bool = True) -> SaidRead:
    """Every record this host can read, from every space (PEP 0011 §2.5: records are read across spaces), each
    space's root and every peer's copy, deduped on ``(host, id)`` with the first line kept; then, with ``spool``,
    this host's records still in its spool (said, not yet drained): ``vt answers`` shows an answer the moment it is
    given, ``vt set`` chains on this host's own pending edits, and ``vt brief`` says what is not drained yet."""

    me = cfg.this_host_or_none()
    out = SaidRead()
    seen: set[tuple[str, str]] = set()
    for space in spaces_mod.spaces(config):
        for host, folder, peer in spaces_mod.log_folders(space.root, "records"):
            if not cfg.HOST_ID.match(host) or (peer is not None and host != peer):
                continue
            for path in spaces_mod.day_files(folder):
                try:
                    raw = path.read_bytes()
                except OSError as exc:
                    out.problems.append(f"{path}: {exc}")
                    continue
                for body in _lines(raw):
                    try:
                        line = json.loads(body) if body.strip() else None
                    except ValueError:
                        continue
                    verdict, bad_key = _classified(body, line)
                    if verdict != "ok" or line.get("host") != host:
                        continue
                    key = (line["host"], line["id"])
                    if key in seen:
                        continue
                    seen.add(key)
                    out.records.append(Said(line, space.name, bad_key))
    if spool and me:
        for folder in ingest.spool_dirs(config):
            try:
                files = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix == ".jsonl"
                               and not p.name.startswith("."))
            except OSError:
                continue
            for path in files:
                try:
                    raw = path.read_bytes()
                except OSError:
                    continue
                for body in raw.decode("utf-8", errors="replace").splitlines():
                    try:
                        line = json.loads(body) if body.strip() else None
                    except ValueError:
                        continue
                    if not isinstance(line, dict):
                        continue
                    line = {k: v for k, v in line.items() if k != "spool_space"}
                    line.setdefault("host", me)
                    verdict, bad_key = _classify(line, me)
                    if verdict != "ok" or line.get("host") != me or not isinstance(line.get("id"), str):
                        continue
                    key = (line["host"], line["id"])
                    if key in seen:
                        continue
                    seen.add(key)
                    out.records.append(Said(line, None, bad_key))
    # WHY by time and then the order read, never by id: vt writes second precision, so two answers given in one
    # second share a ts; one host's day file and its spool (file names carry microseconds) are in the order said.
    out.records.sort(key=lambda s: rules.parse_ts(s.line["ts"]))
    return out


def is_agent(line: dict) -> bool:
    return "agent" in (line.get("by") or {})


def added_by(said: SaidRead, track: str, space: str) -> Said | None:
    """The ``create`` record that added ``track`` to ``space``: the first one said (records are read in time order).
    A later create of the same id finds the note there and never writes it (``vt apply``: exists)."""

    return next((s for s in said.of_type("create") if s.line.get("track") == track and s.space == space), None)


# ------------------------------------------------------------------------------------------------ the answers a loop reads


def answers_for(track: str, said: SaidRead) -> dict[str, Any]:
    """``vt answers <track> --json``: the latest answer per need, by a person or an agent (``by`` says which), and the
    needs dismissed. A loop reads this; nothing ever writes into a producer folder but its producer.

    WHY an agent's answer counts (PEP 0011 §16; Zach, 2026-10-26: "agents have no limitations with Vibe Tracks"):
    ``ignored`` stays in the output, always empty, so a loop that reads it still parses."""

    latest: dict[str, Said] = {}
    ignored: list[dict] = []
    for s in said.of_type("answer"):
        of = s.line.get("of") or {}
        if s.line.get("track") != track or of.get("kind") != "need" or of.get("track") != track:
            continue
        latest[of["id"]] = s
    dismissed = []
    for s in said.of_type("ack"):
        of = s.line.get("of") or {}
        if of.get("kind") == "need" and of.get("track") == track:
            dismissed.append({"need": of.get("id"), "record": s.line["id"], "ts": s.line["ts"],
                              "why": s.line.get("why"), "pending": s.pending})
    rows = []
    for need, s in sorted(latest.items(), key=lambda kv: (kv[1].line["ts"], kv[0])):
        line = s.line
        rows.append({"need": need, "choice": line["choice"], "option": line.get("option"), "text": line.get("text"),
                     "record": line["id"], "ts": line["ts"], "by": line["by"], "pending": s.pending})
    return {"track": track, "answers": rows, "dismissed": dismissed, "ignored": ignored}


# ------------------------------------------------------------------------------------------------ checking claims


class SpecVerdicts:
    """What a track's spec runs measured, per test and per feature (PEP 0011 §2.5: "a done claim names a target and is
    checked"; memory "is marked stale when its cited test or gate now says otherwise").

    Read from the producer folders a spec run writes (``runs_table.jsonl`` rows carrying ``items``, PEP 0007): each
    suite's latest **clean** run, at or before a time when one is given. WHY clean only: a dirty tree's run is drawn
    hollow, "a claim", so it can't be the measurement a claim is checked against. Release and lane runs both count
    here, and the why says which: a lane agent's claim is checked on its own branch's run, and says so."""

    def __init__(self, folders: Iterable[dict]) -> None:
        self.runs: list[tuple[datetime, dict, Path]] = []
        for folder in folders:
            base = folder.get("path")
            for run in folder.get("runs") or []:
                items = run.get("items")
                facets = run.get("facets") or {}
                if not isinstance(items, dict) or not isinstance(items.get("path"), str) or base is None:
                    continue
                if facets.get("dirty") is not False or not isinstance(run.get("t"), str):
                    continue
                try:
                    when = rules.parse_ts(run["t"])
                except ValueError:
                    continue
                self.runs.append((when, run, Path(base) / items["path"]))
        self.runs.sort(key=lambda entry: entry[0])
        self._items: dict[Path, list[dict]] = {}
        self._files: dict[Path, tuple[list[dict], dict[str, list[dict]]]] = {}

    def _parsed(self, path: Path) -> tuple[list[dict], dict[str, list[dict]]]:
        """(the items file's rows that ran, the rows each test asked so far matched: :meth:`hits`). WHY through
        filecache (2026-11-13): a proof reads every counted run's items at each measurement, and every pass re-parsed
        them all (700 files for one producer), ~17 % of a state pass; a run's items file is written once, so it is
        parsed once."""

        if path not in self._files:
            try:
                self._files[path] = filecache.parsed(path, _item_rows)
            except OSError:
                self._files[path] = ([], {})
        return self._files[path]

    def _rows(self, path: Path) -> list[dict]:
        if path not in self._items:
            self._items[path] = list(self._parsed(path)[0])      # a fresh list, shared rows
        return self._items[path]

    def _latest(self, at: datetime | None) -> list[tuple[dict, Path]]:
        by_suite: dict[str, tuple[dict, Path]] = {}
        for when, run, path in self.runs:
            if at is not None and when > at:
                continue
            by_suite[str((run.get("facets") or {}).get("suite"))] = (run, path)
        return list(by_suite.values())

    def latest(self, at: datetime | None = None) -> list[tuple[dict, list[dict]]]:
        """Each suite's latest clean run at or before ``at`` (default: the latest), with its rows."""

        return [(run, self._rows(path)) for run, path in self._latest(at)]

    @staticmethod
    def _is(row: dict, test: str) -> bool:
        item = str(row.get("item_id") or "")
        return test in (item, item.split(":", 1)[-1], row.get("title"))

    def hits(self, test: str, at: datetime | None = None) -> list[tuple[dict, dict]]:
        """(run, row) for each row that :meth:`_is` ``test`` in the latest counted runs at ``at``, in run then file
        order. WHY remembered per file (2026-11-13): a proof asks once per test per counted measurement, and each ask
        scanned every row of every latest run (600k row checks a pass); a file's rows are matched once per test."""

        out: list[tuple[dict, dict]] = []
        for run, path in self._latest(at):
            rows, matched = self._parsed(path)
            found = matched.get(test)
            if found is None:
                found = matched[test] = [row for row in rows if self._is(row, test)]
            out += [(run, row) for row in found]
        return out

    def verdict(self, kind: str, target: str, at: datetime | None = None) -> tuple[bool | None, str | None]:
        """``(passes, why)`` for ``test:<id>`` or ``feature:<id>``; ``(None, None)`` when no clean run measured it."""

        hits: list[tuple[dict, dict]] = []
        if kind == "test" and isinstance(target, str):
            hits = self.hits(target, at)
        else:
            for run, rows in self.latest(at):
                for row in rows:
                    if (kind == "test" and self._is(row, target)) or (kind == "feature" and target in (row.get("features") or [])):
                        hits.append((run, row))
        if not hits:
            return None, None
        failed = [row for _run, row in hits if row.get("success") is False]
        passed = [row for _run, row in hits if row.get("success") is True]
        run, row = max(hits, key=lambda hit: rules.parse_ts(hit[0]["t"]))
        facets = run.get("facets") or {}
        where = f"{facets.get('channel') or 'a'} run on {facets.get('branch') or '?'} at {facets.get('sha') or '?'} ({run['t']})"
        if kind == "test":
            ok = row.get("success")
            return ok, f"test {target} {'passed' if ok else 'failed' if ok is False else 'did not finish'} in the {where}"
        if failed:
            return False, f"feature {target}: {len(failed)} of {len(hits)} tests failed in the latest clean runs ({where})"
        if not passed:
            return None, None
        return True, f"feature {target}: all {len(passed)} tests passed in the latest clean runs ({where})"


def check_spec_claim(folders: Iterable[dict], target: dict) -> tuple[str, str]:
    """A done claim on a ``test`` or ``feature``: agrees, disagrees or unchecked (lane A's ``check_claim`` calls it)."""

    kind, name = target.get("kind"), target.get("id")
    if kind not in ("test", "feature") or not isinstance(name, str):
        return "unchecked", f"{kind} results are not read here"
    passes, why = SpecVerdicts(folders).verdict(kind, name)
    if passes is None:
        return "unchecked", f"no clean spec run in this track's folders has run {kind} {name} yet"
    return ("agrees" if passes else "disagrees"), why or ""


def spec_cites_changed(folders: Iterable[dict], record: dict) -> bool:
    """A memory that cites ``test:<id>`` or ``feature:<id>``: measured one way when it was written, the other now."""

    cites = [c for c in record.get("evidence") or [] if isinstance(c, str) and c.split(":", 1)[0] in ("test", "feature")]
    if not cites:
        return False
    verdicts = SpecVerdicts(folders)
    written = rules.parse_ts(record["ts"])
    for cite in cites:
        kind, name = cite.split(":", 1)
        then, _ = verdicts.verdict(kind, name, written)
        now, _ = verdicts.verdict(kind, name)
        if then is not None and now is not None and then != now:
            return True
    return False


# ------------------------------------------------------------------------------------------------ values for vt set


_SHORT = {key.removeprefix("vibe-"): key for key in (*edit_keys(), *WRITER_ONLY_KEYS)}


def full_key(key: str) -> str:
    return key if key.startswith("vibe-") else _SHORT.get(key, f"vibe-{key}")


def parse_value(key: str, words: Sequence[str]) -> Any:
    """A value for ``key`` from the command line. Strings stay strings (a title of ``yes`` is not true); numbers,
    lists and mappings are read as YAML (flow style: ``'[gate:a, "kpi:b >= 1"]'``)."""

    text = " ".join(words)
    if key in ("vibe-priority", "vibe-stall-hours"):
        try:
            value = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            raise VerbError(f"{key}: {text!r} is not a number") from exc
        return value
    if key == "vibe-done-when":
        if len(words) == 1 and words[0].lstrip().startswith("["):
            try:
                return yaml.safe_load(words[0])
            except yaml.YAMLError as exc:
                raise VerbError(f"{key}: {words[0]!r} is not a YAML list") from exc
        return list(words)
    # vibe-history is only ever {repo, path} or a list of them (docs/peps/0022), so it is read as YAML too
    if key in ("vibe-targets", "vibe-history"):
        try:
            return yaml.safe_load(text)
        except yaml.YAMLError as exc:
            raise VerbError(f"{key}: {text!r} is not a YAML mapping") from exc
    if key == "vibe-objective":
        # PEP 0019: one spec item id (VT-076.4), or a mapping {kpis: [{id, weight, direction}]}, YAML flow or block
        if text.lstrip().startswith(("{", "kpis:")):
            try:
                return yaml.safe_load(text)
            except yaml.YAMLError as exc:
                raise VerbError(f"{key}: not a YAML mapping ({exc})") from exc
        return text
    if key == "vibe-kpi-layout":
        # PEP 0014: a layout is a mapping (hero, groups), YAML flow or block; `@<file>` reads it from a file, since an
        # agent's first layout of a busy track is many lines (vt set <track> vibe-kpi-layout @layout.yaml)
        if len(words) == 1 and words[0].startswith("@"):
            try:
                text = Path(words[0][1:]).expanduser().read_text(encoding="utf-8")
            except OSError as exc:
                raise VerbError(f"{key}: cannot read {words[0][1:]!r}: {exc}") from exc
        try:
            value = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            raise VerbError(f"{key}: not a YAML mapping ({exc})") from exc
        if not isinstance(value, dict):
            raise VerbError(f"{key}: a layout is a mapping, {{hero: 1, groups: [{{title: …, kpis: [<kpi id>, …]}}]}}")
        return value
    return text


def check_value(track: str, key: str, value: Any) -> list[str]:
    """Why ``value`` can't be ``key``'s value in a ``vt-track/1`` note (strict, the key alone), or ``[]``."""

    if value is None:
        return ["vibe-title can't be unset: a note needs a title"] if key == "vibe-title" else []
    probe = {"vibe-track": 1, "vibe-id": track, "vibe-title": "probe", key: value}
    errors = schema.validator("vt-track-1", "strict").errors(probe)
    return [str(e) for e in errors if e.path.split(".")[0].split("[")[0] == key or e.path == ""]


# ------------------------------------------------------------------------------------------------ the verbs


def _target(spec: str) -> dict[str, Any]:
    """``gate:<id>`` | ``kpi:<id> >= 3`` | ``test:<id>`` | ``feature:<id>`` | ``need:<id>`` | ``issue:<id>`` → a claim's
    target."""

    kind, _, rest = spec.partition(":")
    if kind not in TARGET_KINDS or not rest.strip():
        raise VerbError(f"--target {spec!r}: one of gate:<id>, \"kpi:<id> >= <value>\", test:<id>, feature:<id>, "
                        "need:<id>, issue:<id>")
    if kind == "kpi":
        match = re.match(r"^(\S+)\s*(>=|<=|==|>|<)\s*(-?[0-9]+(?:[.][0-9]+)?(?:[eE][+-]?[0-9]+)?)$", rest.strip())
        if not match:
            raise VerbError(f"--target {spec!r}: a kpi target reads \"kpi:<id> <op> <value>\" (op >=, >, <=, <, ==)")
        value = float(match.group(3))
        return {"kind": "kpi", "id": match.group(1), "op": match.group(2),
                "value": int(value) if value.is_integer() and "." not in match.group(3) else value}
    if kind in ("need", "issue"):
        return {"kind": kind, "id": rest.strip()}
    return {"kind": kind, "id": rest.strip(), "op": "passes"}


def _emit(line: dict, args: argparse.Namespace, text: str) -> None:
    print(json.dumps(line, ensure_ascii=False) if getattr(args, "json", False) else text)


@dataclass
class Ctx:
    """What every verb needs: the config, this host, the session it runs in, and the clock."""

    config: cfg.Config
    host: str
    session: AgentSession | None
    now: datetime

    @classmethod
    def load(cls, now: datetime | None = None) -> "Ctx":
        config = cfg.read_config()
        host = cfg.this_host()
        return cls(config, host, agent_session(), now or _now())

    @property
    def who(self) -> str:
        return f"an agent ({self.session.sid})" if self.session else "a person"

    def by(self, via: str = "cli") -> dict[str, Any]:
        return stamp(self.config, self.session, via)


def cmd_remember(args: argparse.Namespace, ctx: Ctx) -> int:
    note = require_note(args.track, ctx.config)
    track = note.track
    notes = all_notes(ctx.config)
    if args.top:
        track = top_of(track, notes)
    kind = args.kind.replace("-", "_")
    line: dict[str, Any] = {"type": "memory", "track": track, "by": ctx.by(), "kind": kind, "text": " ".join(args.text)}
    if args.why:
        line["why"] = args.why
    if args.evidence:
        line["evidence"] = list(args.evidence)
    if args.supersedes:
        line["supersedes"] = args.supersedes
    if args.builds_on:
        line["builds_on"] = list(dict.fromkeys(args.builds_on))
    full, _ = say(line, now=ctx.now)
    # WHY "every track under it": a track's brief shows the memory of every track above it (PEP 0011 §14)
    space = notes[track].space.name if track in notes else note.space.name
    parent_of = {tid: n.data.get("vibe-parent") for tid, n in notes.items() if n.space.name == space}
    under = any(parent == track for parent in parent_of.values())
    _emit(full, args, f"remembered {full['id']} on {track} ({kind}): it shows in `vt brief {track}`"
                      + (", and first in the brief of every track under it" if under else ""))
    return 0


def cmd_claim(args: argparse.Namespace, ctx: Ctx) -> int:
    note = require_note(args.track, ctx.config)
    text = " ".join(args.text).strip()
    line: dict[str, Any] = {"type": "claim", "track": note.track, "by": ctx.by(), "kind": args.kind}
    if args.kind == "done":
        if not args.target:
            raise VerbError("a done claim names what it says is done: --target gate:<id> (or kpi:, test:, feature:, "
                            "need:), so it can be checked against what was measured")
        line["target"] = _target(args.target)
    elif args.kind in ("lease", "release"):
        # PEP 0016: the one state an agent asserts, and it lapses unless its session's activity renews it
        if not args.target or not args.target.startswith("issue:"):
            raise VerbError(f"a {args.kind} names the issue it takes or gives back: --target issue:<id>")
        line["target"] = _target(args.target)
        if args.epoch is not None:
            line["epoch"] = args.epoch
        text = text or f"{'Leased' if args.kind == 'lease' else 'Released'} issue {line['target']['id']}"
    elif args.target:
        raise VerbError(f"--target is for a done claim; an {args.kind} claim carries none")
    if args.epoch is not None and args.kind != "lease":
        raise VerbError("--epoch is for a lease: the epoch the agent read, so a lease taken meanwhile wins")
    if args.kind == "audit":
        if not args.verdict:
            raise VerbError("an audit claim carries --verdict pass|fail|mixed|blocked")
        line["verdict"] = args.verdict
        text = text or f"Audit: {args.verdict}"
        if args.effort:
            line["effort"] = args.effort
    elif args.verdict or args.effort:
        raise VerbError("--verdict and --effort are for an audit claim")
    if args.file:
        # a ref: relative to the space root (syncs everywhere), or {local} for a file on this host only
        line["file"] = {"local": args.file} if re.match(r"^(~|/|[A-Za-z]:[\\/])", args.file) else args.file
    if not text:
        raise VerbError(f"a {args.kind} claim says what it claims in one line of text")
    line["text"] = text
    if args.evidence:
        line["evidence"] = list(args.evidence)
    full, _ = say(line, now=ctx.now)
    checked = " (checked against what was measured, never trusted)" if args.kind == "done" else ""
    _emit(full, args, f"claimed {full['id']} on {note.track}: {args.kind}{checked}")
    return 0


def _attach(values: list[str] | None, note: Note, ctx: Ctx) -> list[str] | None:
    """``--observed-media`` / ``--desired-media``: each file stored once in the track's space (or a name already there),
    the list the record carries; ``''`` empties the box. None when the flag was not given."""

    from . import attachments  # noqa: PLC0415

    if values is None:
        return None
    out: list[str] = []
    for value in values:
        if value == "":
            continue
        try:
            out.append(value if attachments.NAME.match(value) else attachments.store_path(note.space.root, Path(value)))
        except attachments.Refused as exc:
            raise VerbError(f"{value}: {exc}") from exc
    return list(dict.fromkeys(out))


def parse_link(text: str) -> dict[str, str] | None:
    """``--link``: where a row came from, a URL or a note reference (``[[note#^block]]``); ``''`` clears it."""

    text = text.strip()
    if not text:
        return None
    if re.match(r"^(https?|obsidian)://", text):
        return {"kind": "url", "ref": text[:500], "url": text}
    return {"kind": "note", "ref": text[:500]}


def relation_line(track: str, kind: str, a: str, b: str, by: dict, *, clear: bool = False, why: str | None = None) -> dict:
    """One ``relation`` record (PEP 0020): the two rows or spec items, and whether they ARE or are NOT ``kind``."""

    from . import issues, spec_items  # noqa: PLC0415

    for one in (a, b):
        if not (issues.ID.match(one) or spec_items.SPEC_ID.match(one)):
            raise VerbError(f"{one!r} is not a feedback row's id or a spec item's id")
    if a == b:
        raise VerbError(f"a {kind} is between two: {a} and {b} are the same")
    line: dict[str, Any] = {"type": "relation", "track": track, "by": by, "kind": kind, "a": a, "b": b}
    if clear:
        line["cleared"] = True
    if why:
        line["why"] = why
    return line


def _mark(args: argparse.Namespace, ctx: Ctx, track: str, other: str | None) -> int:
    """``vt feedback|spec <track> repeat|conflict <id> --of|--with <other> [--clear]``."""

    flag = "--of" if args.action == "repeat" else "--with"
    if not args.mark_id or not other:
        raise VerbError(f"say which two: `vt {args.verb_name} {track} {args.action} <id> {flag} <id>`")
    line = relation_line(track, args.action, args.mark_id, other, ctx.by(), clear=args.clear, why=args.why)
    full, _ = say(line, now=ctx.now)
    said = "not " if args.clear else ""
    _emit(full, args, f"{args.mark_id} and {other} are {said}a {args.action} on {track} ({full['id']})")
    return 0


def person_name(by: Mapping[str, Any]) -> str:
    """What ``filed_by`` and ``from`` call a person: the name before the @, as a name is written."""

    who = by.get("person") if isinstance(by.get("person"), str) else ""
    return who.split("@")[0].capitalize() or "Someone"


def filer_of(by: Mapping[str, Any]) -> str:
    return by["agent"] if isinstance(by.get("agent"), str) and by["agent"] else person_name(by)


def split_list(text: str | None) -> list[str] | None:
    return None if text is None else [word.strip() for word in text.split(",") if word.strip()]


def _feedback_paths(ctx: Ctx) -> tuple[Path | None, dict[str, Path]]:
    from . import feedback_notes as fn  # noqa: PLC0415

    return fn.configured_folder(ctx.config), {name: Path(entry.path) for name, entry in ctx.config.spaces.items()}


def _with_media(words: str, values: list[str] | None, folder: Path) -> str:
    """A box's words with these files embedded at their end, stored once beside the notes. An edit replaces what the box embeds."""

    from . import attachments, feedback_notes as fn  # noqa: PLC0415

    if values is None:
        return words
    kept = "\n".join(line for line in words.splitlines() if not fn.EMBED.fullmatch(line.strip())).strip()
    names = []
    for value in values:
        if value:
            try:
                names.append(value if attachments.NAME.match(value) else attachments.store_path(Path(folder).parent, Path(value)))
            except attachments.Refused as exc:
                raise VerbError(f"{value}: {exc}") from exc
    return "\n\n".join([part for part in [kept, *(fn.embed_of(n) for n in dict.fromkeys(names))] if part])


def _said(note: Any) -> dict[str, Any]:
    return {"id": note.id, "target": {"kind": "issue", "id": note.id}, "path": str(note.path)}


def feedback_arguments(args: argparse.Namespace) -> None:
    """``vt feedback add …`` names no track; ``vt feedback <track> add …`` tags the new row with one. WHY both: the registry is
    flat, so a row needs no track and an id is enough to find one."""

    if args.track in FEEDBACK_ACTIONS and (args.action is None or args.action not in FEEDBACK_ACTIONS):
        args.track, args.action, args.id = None, args.track, args.action
    if args.action not in FEEDBACK_ACTIONS:
        raise VerbError(f"say what to do: {', '.join(FEEDBACK_ACTIONS)}")


def cmd_feedback(args: argparse.Namespace, ctx: Ctx) -> int:
    """PEP 0023: a row is a note in the registry, written here the way the page writes it (act/feedback), so an agent can file one
    too. A producer's row is edited by its own id, as an override record over its line. An agent's words go in an ``[!ai]`` callout
    beside a person's, and an agent never rewrites a person's exact words."""

    from . import feedback_notes as fn, issues  # noqa: PLC0415

    feedback_arguments(args)
    configured, spaces = _feedback_paths(ctx)
    by = ctx.by()
    is_agent = isinstance(by.get("agent"), str)
    if args.action == "file":
        if args.id:
            note = fn.find(configured, spaces, args.id)
            if note is None:
                raise VerbError(f"no feedback note {args.id}")
            print(note.path)
        else:
            print(fn.home_folder(ctx.config))
        return 0
    if args.action == "history":
        note = fn.find(configured, spaces, args.id) if args.id else None
        if note is None:
            raise VerbError(f"no feedback note {args.id}: `vt feedback history <id>`")
        trail = fn.trail_of(note)
        if getattr(args, "json", False):
            print(json.dumps(trail, ensure_ascii=False, indent=1))
            return 0
        for entry in [*filter(None, [trail["captured"]]), *trail["edits"]]:
            print(f"{entry.get('at')}  {entry.get('by') or 'outside vt'} ({entry.get('via')}): {', '.join(entry.get('what') or [])}")
        if trail["outside"]:
            print("the note changed outside vt since: no author, normally the person in Obsidian")
        return 0
    track = require_note(args.track, ctx.config).track if args.track else None
    tracks = split_list(args.tracks)
    for name in tracks or ():
        require_note(name, ctx.config)
    fields: dict[str, Any] = {}
    if args.polarity:
        fields["polarity"] = args.polarity
    for name in ("observed", "desired", "why"):
        if getattr(args, name) is not None:
            fields[name] = getattr(args, name)
    folder = fn.folder_for(ctx.config, require_note(args.track, ctx.config).space.root if args.track else None)
    if args.action == "add":
        if args.id:
            raise VerbError("add makes a new row (its id is minted); to change one, `vt feedback edit <id>`")
        if args.comment:
            raise VerbError("--comment goes on a row that exists: `vt feedback edit <id> --comment \"…\"`")
        observed = _with_media(fields.get("observed") or "", args.observed_media, folder)
        desired = _with_media(fields.get("desired") or "", args.desired_media, folder)
        if not args.blank and not fn.says_something(observed, desired):
            raise VerbError("say what you observed (--observed) or how it should be (--desired, 'Not sure' is an answer), or attach "
                            "something (--observed-media, --desired-media); both boxes empty says nothing")
        props = {"polarity": fields.get("polarity"), "from": args.from_person or ("AI" if is_agent else person_name(by)),
                 "filed_by": filer_of(by), "words": args.words or ("ai" if is_agent else "exact"),
                 "tracks": tracks if tracks is not None else ([track] if track else []), "tags": split_list(args.tags) or None,
                 "source": args.link or None, "reacting_to": by.get("sid"), "model": by.get("model")}
        if args.became:
            props["became"] = _became(track or (tracks or [""])[0], args.became, ctx)
        note = fn.create(folder, props, {"Observed": observed, "Desired": desired, "Why": fields.get("why") or ""}, ctx.now, via="cli")
        _emit(_said(note), args, f"filed feedback {note.id}: {note.path}")
        return 0
    if not args.id or not issues.ID.match(args.id):
        raise VerbError(f"{args.action} names the row: `vt feedback {args.action} <id>`")
    note = fn.find(configured, spaces, args.id)
    if note is None:
        return _override(args, ctx, track, fields, by)
    if args.action in ("withdraw", "restore"):
        if fields or args.comment:
            raise VerbError(f"{args.action} takes no fields; to change the row, `edit` it")
        fields = {"withdrawn": True if args.action == "withdraw" else None}
    else:
        for box, media, name in (("observed", args.observed_media, "Observed"), ("desired", args.desired_media, "Desired")):
            if media is not None:
                fields[box] = _with_media(fields.get(box, note.sections.get(name, "")), media, folder)
        if args.link is not None:
            fields["source"] = args.link or None
        if tracks is not None:
            fields["tracks"] = tracks
        if args.tags is not None:
            fields["tags"] = split_list(args.tags) or None
        if args.became is not None:
            where = [t for t in [track, *note.tracks] if t]
            fields["became"] = (_became(where[0], args.became, ctx) if where else args.became) or None
        if args.words is not None:
            fields["words"] = args.words
        if args.from_person is not None:
            fields["from"] = args.from_person
        if not fields and not args.comment:
            raise VerbError("edit sets at least one of --positive/--negative, --observed, --desired, --why, --tracks, --tags, --link, "
                            "--became, --comment")
    try:
        text = fn.edit(note, fields, by_agent=is_agent)
    except fn.Refused as exc:
        raise VerbError(str(exc)) from exc
    if args.comment:
        text = fn.with_comment(text, filer_of(by), args.comment, ctx.now.date().isoformat())
    path = fn.save(note, text, filer_of(by), "cli", [*fields, *(["comment"] if args.comment else [])], ctx.now)
    verb = {"edit": "edited", "withdraw": "withdrew", "restore": "restored"}[args.action]
    _emit(_said(note), args, f"{verb} feedback {note.id}: {path}")
    return 0


def _override(args: argparse.Namespace, ctx: Ctx, track: str | None, fields: dict[str, Any], by: dict) -> int:
    """A producer's row: an override record over its line, its file stays the producer's."""

    from . import issues  # noqa: PLC0415

    if issues.FEEDBACK_ID.match(args.id) or not track:
        raise VerbError(f"no feedback note {args.id}" + ("" if track else "; a producer's row is edited as `vt feedback <track> edit <id>`"))
    if args.action != "edit":
        raise VerbError(f"{args.id} is its producer's row: edit it (--desired, --observed), it is never withdrawn")
    if args.link is not None:
        fields["link"] = parse_link(args.link)
    if args.became is not None:
        fields["became"] = _became(track, args.became, ctx)
    fields.pop("why", None)
    if not fields:
        raise VerbError("edit sets at least one of --positive/--negative, --observed, --desired, --link, --became")
    line = {"type": "feedback", "track": track, "by": by, "kind": "override", "target": {"kind": "issue", "id": args.id}, **fields}
    full, _ = say(line, now=ctx.now)
    _emit(full, args, f"edited feedback {args.id} on {track} ({full['id']}): it shows in the track's Feedback tab")
    return 0


def _raw_path(note: Note, table: Any, args: argparse.Namespace) -> int:
    """``vt feedback|spec <track> file``: where the track's raw file is, so a person or an agent can open it (PEP 0020)."""

    from . import rawfile  # noqa: PLC0415

    path = rawfile.path_of(note.space.root, table, note.track)
    _emit({"track": note.track, "path": str(path), "exists": path.is_file()}, args, str(path))
    return 0


def _became(track: str, value: str, ctx: Ctx) -> str | None:
    """A feedback row's ``became``: a spec item of the same track that a record added and did not withdraw, or None
    (``''`` clears it)."""

    from . import spec_items  # noqa: PLC0415

    if value == "":
        return None
    if not spec_items.SPEC_ID.match(value):
        raise VerbError(f"--became {value!r}: a spec item id, such as VT-076.1 (`vt spec {track} list` shows them)")
    items, _ = spec_items.fold([s.line for s in read_records(ctx.config).of_type("spec")])
    item = items.get((track, value))
    if item is None or spec_items.view(item) is None:
        raise VerbError(f"no spec item {value} on {track} (`vt spec {track} add` makes one; `vt spec {track} list` "
                        "shows them)")
    return value


# ------------------------------------------------------------------------------------------------ spec items (PEP 0019)

FEEDBACK_ACTIONS = ("add", "edit", "withdraw", "restore", "file", "history")
SPEC_ACTIONS = ("add", "edit", "defer", "activate", "withdraw", "list", "repeat", "conflict", "file")
ITERATION_ACTIONS = ("add", "edit", "withdraw", "list")


def parse_source(text: str) -> dict[str, str]:
    """``--source``: ``feedback:<id>``, ``note:<ref>``, ``quote:<words>``, ``paper:<ref>``, ``url:<url>``, or the
    source as JSON (``{"kind": "quote", "text": "…", "ref": "Daily Note Oct 29"}``)."""

    from . import spec_items  # noqa: PLC0415

    if text.lstrip().startswith("{"):
        try:
            value = json.loads(text)
        except ValueError as exc:
            raise VerbError(f"--source {text!r} is not JSON ({exc})") from exc
        if not isinstance(value, dict) or value.get("kind") not in spec_items.SOURCE_KINDS:
            raise VerbError(f"--source: a source is {{kind: {'|'.join(spec_items.SOURCE_KINDS)}, ref, text?}}")
        return {k: v for k, v in value.items() if k in ("kind", "ref", "text") and isinstance(v, str) and v}
    kind, _, rest = text.partition(":")
    if kind not in spec_items.SOURCE_KINDS or not rest.strip():
        raise VerbError(f"--source {text!r}: one of feedback:<id>, note:<ref>, quote:<words>, paper:<ref>, url:<url> "
                        "(or JSON)")
    if kind == "quote":
        return {"kind": "quote", "text": rest.strip()}
    # WHY url:https://… keeps its own scheme: only the first colon separates the kind
    return {"kind": kind, "ref": rest.strip()}


def parse_kpi(text: str) -> dict[str, Any]:
    """``--kpi``: ``"<id> <op> <value>"`` (op < <= > >=), ``"<id> between <low> <high>"``, ``"<id> minimize"`` or
    ``"<id> maximize"``."""

    number = r"(-?[0-9]+(?:[.][0-9]+)?(?:[eE][+-]?[0-9]+)?)"

    def num(raw: str) -> int | float:
        value = float(raw)
        return int(value) if value.is_integer() and "." not in raw and "e" not in raw.lower() else value

    words = text.strip()
    found = re.match(rf"^(\S+)\s*(<=|>=|<|>)\s*{number}$", words)
    if found:
        return {"id": found.group(1), "op": found.group(2), "value": num(found.group(3))}
    found = re.match(rf"^(\S+)\s+between\s+{number}\s+(?:and\s+)?{number}$", words)
    if found:
        low, high = num(found.group(2)), num(found.group(3))
        if low > high:
            raise VerbError(f"--kpi {text!r}: the low bound is above the high one")
        return {"id": found.group(1), "op": "between", "low": low, "high": high}
    found = re.match(r"^(\S+)\s+(minimize|maximize)$", words)
    if found:
        return {"id": found.group(1), "op": found.group(2)}
    raise VerbError(f"--kpi {text!r}: \"<id> <op> <value>\" (op <, <=, >, >=), \"<id> between <low> <high>\", or "
                    "\"<id> minimize|maximize\"")


def _spec_state(track: str, ctx: Ctx) -> tuple[dict, list[str]]:
    """(this track's folded spec items by id, every id ever used on it, withdrawn ones too)."""

    from . import spec_items  # noqa: PLC0415

    items, _ = spec_items.fold([s.line for s in read_records(ctx.config).of_type("spec")])
    mine = {sid: item for (t, sid), item in items.items() if t == track}
    return mine, list(mine)


def _feedback_became(track: str, row: str, sid: str, ctx: Ctx) -> tuple[Any, dict | None]:
    """Says row ``row`` became ``sid`` (``--from-feedback``): (the note to set it on, or the override record of a producer's row)."""

    from . import feedback_notes as fn, issues  # noqa: PLC0415

    if not issues.ID.match(row):
        raise VerbError(f"--from-feedback {row!r}: a feedback row's id (fb-<8 hex>, or a producer's issue id)")
    configured, spaces = _feedback_paths(ctx)
    note = fn.find(configured, spaces, row)
    if note is not None:
        return note, None
    if issues.FEEDBACK_ID.match(row):
        raise VerbError(f"no feedback {row} (`vt feedback add` files one)")
    return None, {"type": "feedback", "track": track, "by": ctx.by(), "kind": "override", "target": {"kind": "issue", "id": row}, "became": sid}


def spec_plan(track: str, action: str, inputs: dict[str, Any], items: dict[str, Any], *, by_id: str | None = None,
              new_id: str | None = None, deferred: bool = False, replace_sources: bool = False) -> dict[str, Any]:
    """The one rule set of a spec item's write (PEP 0019 §3.4), for ``vt spec``, ``act/spec`` and the raw file alike, so
    the three can never disagree: ``{kind, id, fields}`` or a :class:`VerbError` that says what to do.

    ``inputs``: ``verb``, ``statement``, ``verify``, ``feature``, ``description``, ``tests``, ``kpi`` (parsed), ``sources``
    (parsed), ``status``. ``items`` is this track's fold, ``{id: Item}``."""

    from . import spec_items  # noqa: PLC0415

    statement, verb = inputs.get("statement"), inputs.get("verb")
    sources = list(inputs.get("sources") or [])
    if verb is not None and verb not in spec_items.VERBS:
        raise VerbError(f"verb {verb!r} is not shall or should")
    if inputs.get("verify") is not None and inputs["verify"] not in spec_items.VERIFY:
        raise VerbError(f"verify {inputs['verify']!r} is not one of {', '.join(spec_items.VERIFY)}")
    if inputs.get("status") is not None and inputs["status"] not in spec_items.STATUSES:
        raise VerbError(f"status {inputs['status']!r} is not active or deferred")
    fields: dict[str, Any] = {}
    if statement is not None:
        if not statement.strip() or len(statement) > 500:
            raise VerbError("a statement is one sentence of at most 500 characters, stored as typed")
        fields["statement"] = statement
    for name in ("verb", "verify", "feature", "description", "status"):
        if inputs.get(name) is not None:
            fields[name] = inputs[name]
    if "tests" in inputs and (inputs["tests"] or replace_sources):
        fields["tests"] = list(dict.fromkeys(inputs["tests"]))
    if inputs.get("kpi") is not None:
        fields["kpi"] = inputs["kpi"]
    if action == "add":
        if by_id:
            raise VerbError(f"add mints the id; to change an item, `vt spec {track} edit <id>`")
        if verb is None or statement is None:
            raise VerbError("say the requirement and its importance: --shall \"The … shall …\" or --should \"…\"")
        if inputs.get("verify") is None:
            raise VerbError("say how it is verified: --verify test|kpi|analysis|inspection|demonstration")
        if not sources:
            raise VerbError("name where it came from: --source feedback:<id> | note:<ref> | quote:<words> | "
                            "paper:<ref> | url:<url>, or --from-feedback <id>")
        if new_id:
            if not spec_items.SPEC_ID.match(new_id):
                raise VerbError(f"--id {new_id!r}: an id such as VT-076.3 (a prefix, a dot and a number)")
            if new_id in items:
                raise VerbError(f"{new_id} is taken on {track}: ids are never reused")
            sid = new_id
        else:
            prefix = inputs.get("feature") or track
            sid = spec_items.mint(prefix, list(items))
            if not spec_items.SPEC_ID.match(sid):
                raise VerbError(f"{prefix!r} cannot prefix a spec id: name a feature (--feature VT-076) or an --id")
        fields["sources"] = sources
        if deferred:
            fields["status"] = "deferred"
        kind, current = "added", {}
    else:
        sid = by_id
        withdrawn = sid in items and items[sid].fields.get("withdrawn") is True
        # WHY activate takes a withdrawn item: it is the one way back (the records stay, never a hard delete)
        if not sid or sid not in items or (withdrawn and action != "activate"):
            raise VerbError(f"no spec item {sid} on {track} (`vt spec {track} list` shows them"
                            + (f"; it was withdrawn: `vt spec {track} activate {sid}` puts it back)" if withdrawn else ")"))
        if new_id or deferred:
            raise VerbError("--id and --deferred are for add; edit, defer and activate name the item")
        current = dict(items[sid].fields)
        if action != "edit" and (fields or sources):
            raise VerbError(f"{action} takes no fields; to change the item, `vt spec {track} edit {sid}`")
        if action == "defer":
            fields = {"status": "deferred"}
        elif action == "activate":
            fields = {"status": "active", **({"withdrawn": False} if current.get("withdrawn") else {})}
        elif action == "withdraw":
            fields = {"withdrawn": True}
        else:
            if sources or (replace_sources and "sources" in inputs):
                if replace_sources:
                    if not sources:
                        raise VerbError("a spec item keeps at least one source: where it came from")
                    fields["sources"] = sources
                else:
                    known = [dict(x) for x in current.get("sources") or []]
                    fields["sources"] = known + [x for x in sources if x not in known]
            if not fields:
                raise VerbError("edit sets at least one of --statement, --shall/--should, --verify, --feature, "
                                "--description, --test, --kpi, --source, --from-feedback")
        kind = "edited"
    after = {**current, **fields}
    if after.get("verb") == "shall" and (after.get("kpi") or {}).get("op") in spec_items.DIRECTIONS:
        raise VerbError("a shall needs a bound (<, <=, >, >=, between): minimize and maximize are a should's direction")
    if after.get("verify") == "kpi" and not after.get("kpi"):
        raise VerbError("verified by a KPI: say which and its bound, --kpi \"<id> <op> <value>\"")
    return {"kind": kind, "id": sid, "fields": fields}


def cmd_spec(args: argparse.Namespace, ctx: Ctx) -> int:
    """PEP 0019: a spec item of the track's black box, added or changed the way the page does it (one record each), so
    an agent turns feedback into a requirement the same way a person does. WHY a source is required on add (Zach,
    2026-10-29): "All Specs are likend to sources wether that is a feedback entry, or somethinig in my vault, or
    something I said, or a research paper, etc. very important"."""

    from . import rawfile  # noqa: PLC0415

    note = require_note(args.track, ctx.config)
    track = note.track
    args.verb_name = "spec"
    if args.action == "list":
        return _spec_list(track, args)
    if args.action == "file":
        return _raw_path(note, rawfile.SPEC, args)
    if args.action in ("repeat", "conflict"):
        args.mark_id = args.id_arg
        return _mark(args, ctx, track, args.of if args.action == "repeat" else args.other)
    items, _taken = _spec_state(track, ctx)
    inputs: dict[str, Any] = {}
    verb = statement = None
    for name in ("shall", "should"):
        value = getattr(args, name)
        if value is not None:
            if verb is not None:
                raise VerbError("say --shall or --should, not both: the verb is the importance")
            verb = name
            if isinstance(value, str):
                statement = value
    if args.statement is not None:
        if statement is not None:
            raise VerbError("give the statement once: --shall/--should \"…\" or --statement \"…\"")
        statement = args.statement
    if statement is not None:
        inputs["statement"] = statement
    if verb is not None:
        inputs["verb"] = verb
    for name in ("verify", "feature", "description"):
        if getattr(args, name) is not None:
            inputs[name] = getattr(args, name)
    if args.test:
        inputs["tests"] = args.test
    if args.kpi is not None:
        inputs["kpi"] = parse_kpi(args.kpi)
    inputs["sources"] = [parse_source(text) for text in args.source or []]
    if args.from_feedback:
        inputs["sources"].append({"kind": "feedback", "ref": args.from_feedback})
    plan = spec_plan(track, args.action, inputs, items, by_id=args.id_arg, new_id=args.id, deferred=args.deferred)
    sid = plan["id"]
    line = {"type": "spec", "track": track, "by": ctx.by(), "kind": plan["kind"], "target": {"kind": "spec", "id": sid},
            **plan["fields"]}
    # WHY the row's record is made (and checked) before anything is said: an unknown row refuses both, never half
    note, became = _feedback_became(track, args.from_feedback, sid, ctx) if args.from_feedback else (None, None)
    full, _ = say(line, now=ctx.now)
    said = [full]
    if became is not None:
        linked, _ = say(became, now=ctx.now)
        said.append(linked)
    if note is not None:
        from . import feedback_notes as fn  # noqa: PLC0415

        fn.save(note, fn.edit(note, {"became": sid}), filer_of(ctx.by()), "cli", ["became"], ctx.now)
    words = {"add": "added", "edit": "edited", "defer": "deferred", "activate": "activated", "withdraw": "withdrew"}
    text = f"{words[args.action]} spec item {sid} on {track} ({full['id']})"
    if args.from_feedback:
        text += f"; feedback {args.from_feedback} became it"
    _emit(full if len(said) == 1 else {"spec": full, "feedback": said[1]}, args, text + ": it shows in the track's Spec tab")
    return 0


def _computed_doc(track: str) -> dict:
    from .brief import BriefError, load_state  # noqa: PLC0415

    try:
        doc, _computed = load_state(track)
    except BriefError as exc:
        raise VerbError(str(exc)) from exc
    return doc


def _spec_list(track: str, args: argparse.Namespace) -> int:
    doc = _computed_doc(track)
    items = doc.get("spec_items") or []
    if getattr(args, "json", False):
        print(json.dumps({"track": track, "spec_items": items, "spec_score": doc.get("spec_score")}, ensure_ascii=False))
        return 0
    if not items:
        print(f"{track} has no spec items yet: `vt spec {track} add --shall \"…\" --verify test --source …`")
        return 0
    score = doc.get("spec_score") or {}
    pct = score.get("shall_pct")
    print(f"{track}: {score.get('shall_passing')} of {score.get('shall_total')} shalls pass"
          + (f" ({pct:g}%)" if pct is not None else "") + f", {score.get('should_total')} shoulds, "
          f"{score.get('deferred')} deferred")
    for item in items:
        print(f"  {item['id']:<14} {item['verb']:<6} {item['result']:<10} {item['statement']}")
    return 0


# ------------------------------------------------------------------------------------------------ iterations (PEP 0019)


def _resolve_iteration(name: str, items: list[dict], what: str) -> str:
    """An iteration's stable key from what a person types: its key, its id (G4-1, as the bundle numbers it now) or one
    of its commits."""

    from . import iterations  # noqa: PLC0415

    for item in items:
        if name in (item.get("key"), item.get("id")):
            return item["key"]
    if iterations.SHA.match(name.lower()):
        hits = [item["key"] for item in items if any(iterations.same_commit(name.lower(), c) for c in item.get("commits") or [])]
        if len(hits) == 1:
            return hits[0]
        if len(hits) > 1:
            raise VerbError(f"{what} {name}: {len(hits)} iterations hold that commit ({', '.join(hits)}); name one by its key")
    if name.startswith("main:") or iterations.RECORD_KEY.match(name) or "#" in name:
        return name
    raise VerbError(f"{what} {name!r}: no iteration of this track is called that (an id such as G4-1, a commit, or a key)")


def iteration_plan(track: str, action: str, inputs: dict[str, Any], items: list[dict], declared: Any,
                   key: str | None = None) -> dict[str, Any]:
    """The one rule set of a declared candidate's write (PEP 0019 §3.4), for ``vt iteration`` and ``act/iteration``:
    ``{kind, key, fields}`` or a :class:`VerbError`. ``items`` is the bundle's iterations, ``declared`` the fold."""

    from . import iterations  # noqa: PLC0415

    fields: dict[str, Any] = {}
    if inputs.get("commits"):
        commits = [c.strip() for chunk in inputs["commits"] for c in chunk.split(",") if c.strip()]
        bad = [c for c in commits if not iterations.SHA.match(c.lower())]
        if bad:
            raise VerbError(f"--commits {', '.join(bad)}: commits are hex, at least 7 digits")
        fields["commits"] = commits
    if inputs.get("branch"):
        fields["branch"] = inputs["branch"]
    if inputs.get("title") is not None:
        if not inputs["title"].strip() or len(inputs["title"]) > 200:
            raise VerbError("a title is one line of at most 200 characters")
        fields["title"] = inputs["title"]
    if inputs.get("parent") is not None:
        fields["parent"] = _resolve_iteration(inputs["parent"], items, "--parent")
    if inputs.get("variant"):
        if inputs.get("parent") is not None:
            pass                                   # a parent already makes it the next generation's next variant
        elif not items:
            raise VerbError(f"--variant is another candidate of the newest generation, and {track} has none yet")
        else:
            fields["sibling_of"] = items[-1]["key"]
    if action == "add":
        if key:
            raise VerbError(f"add mints the key; to change one, `vt iteration {track} edit <key>`")
        if not fields.get("commits"):
            raise VerbError("say which commits the candidate is: --commits <sha>[,<sha>…]")
        return {"kind": "added", "key": iterations.mint_key(), "fields": fields}
    if not key or (track, key) not in declared:
        raise VerbError(f"no declared iteration {key} on {track} (a commit on main is numbered by vt state itself)")
    if action == "withdraw":
        if fields:
            raise VerbError("withdraw takes no fields")
        fields = {"withdrawn": True}
    elif not fields:
        raise VerbError("edit sets at least one of --commits, --branch, --title, --parent, --variant")
    return {"kind": "edited", "key": key, "fields": fields}


def cmd_iteration(args: argparse.Namespace, ctx: Ctx) -> int:
    """PEP 0019: declare a candidate (``add``) the way a parallel search does, so it is evaluated by the runs at its
    commits and shows as G<gen>-<variant>. WHY no score here: what was said never becomes what was measured (PEP 0011
    §2.5); a producer that measured a candidate elsewhere writes ``<producer>/iterations.jsonl`` instead."""

    from . import iterations  # noqa: PLC0415

    note = require_note(args.track, ctx.config)
    track = note.track
    if args.action == "list":
        doc = _computed_doc(track)
        block = doc.get("iterations") or {}
        if getattr(args, "json", False):
            print(json.dumps({"track": track, "iterations": block or None}, ensure_ascii=False))
            return 0
        rows = block.get("items") or []
        if not rows:
            print(f"{track} has no iterations yet (a shall, a vibe-objective or `vt iteration {track} add` starts them)")
            return 0
        title = ((block.get("ruler") or {}).get("objective") or {}).get("title")
        print(f"{track}: {len(rows)} iterations, scored on {title}")
        for row in rows:
            score = row.get("score") or {}
            shown = score.get("objective")
            print(f"  {row['id']:<8} {row['verdict']:<9} {('' if shown is None else f'{shown:g}'):>10}  {row['key']}"
                  + (f"  {row['title']}" if row.get("title") else ""))
        return 0
    needs_doc = args.parent is not None or args.variant
    items = ((_computed_doc(track).get("iterations") or {}).get("items") or []) if needs_doc else []
    declared = iterations.fold_records([s.line for s in read_records(ctx.config).of_type("iteration")])
    plan = iteration_plan(track, args.action, {"commits": args.commits, "branch": args.branch, "title": args.title,
                                               "parent": args.parent, "variant": args.variant}, items, declared, args.key)
    key = plan["key"]
    line = {"type": "iteration", "track": track, "by": ctx.by(), "kind": plan["kind"],
            "target": {"kind": "iteration", "id": key}, **plan["fields"]}
    full, _ = say(line, now=ctx.now)
    verb = {"add": "declared", "edit": "edited", "withdraw": "withdrew"}[args.action]
    _emit(full, args, f"{verb} iteration {key} on {track} ({full['id']}): vt state numbers it G<gen>-<variant> and "
                      "scores it on the runs at its commits")
    return 0


def cmd_answer(args: argparse.Namespace, ctx: Ctx) -> int:
    note = require_note(args.track, ctx.config)
    words = list(args.value)
    line: dict[str, Any] = {"type": "answer", "track": note.track, "by": ctx.by(),
                            "of": {"kind": "need", "track": note.track, "id": args.need}, "choice": args.choice}
    if args.choice == "option":
        if not words:
            raise VerbError("vt answer … option <name>: say which option")
        line["option"] = words[0]
        if len(words) > 1:
            line["text"] = " ".join(words[1:])
    elif args.choice == "other":
        if not words:
            raise VerbError("vt answer … other \"<your answer>\": say it")
        line["text"] = " ".join(words)
    elif words:
        line["text"] = " ".join(words)
    full, _ = say(line, now=ctx.now)
    _emit(full, args, f"answered {args.need} on {note.track} ({args.choice}) as {full['id']}: the loop reads it with "
                      f"`vt answers {note.track} --json`")
    return 0


def cmd_answers(args: argparse.Namespace, ctx: Ctx) -> int:
    note = require_note(args.track, ctx.config)
    result = answers_for(note.track, read_records(ctx.config))
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=1))
        return 0
    if not result["answers"] and not result["dismissed"]:
        print(f"{note.track}: no answers yet")
    for row in result["answers"]:
        extra = f" {row['option']}" if row.get("option") else ""
        extra += f": {row['text']}" if row.get("text") else ""
        print(f"{row['need']}: {row['choice']}{extra} ({row['ts']}{', not drained yet' if row['pending'] else ''})")
    for row in result["dismissed"]:
        print(f"{row['need']}: dismissed ({row['ts']})")
    for row in result["ignored"]:
        print(f"{row['need']}: ignored {row['record']}: {row['why']}")
    return 0


def _writer_is_me(space: spaces_mod.Space, host: str) -> bool:
    return space.writer is None or space.writer == host


def writer_name(space: spaces_mod.Space, host: str) -> str:
    """The space's writer host as a person reads it: "this machine", or its name from its synced live file and id."""

    if _writer_is_me(space, host):
        return "this machine"
    name = spaces_mod.known_machines(space.root).get(space.writer or "") or ""
    return f"{name} ({space.writer})" if name else str(space.writer)


def _try_apply_now(ctx: Ctx, track: str | None = None) -> list[dict] | None:
    """On the writer host, drain the spool and apply at once, so a person's own edit lands before the command ends.
    None when another ingest holds the lock: the running service applies it on its next pass."""

    from . import apply as apply_mod  # noqa: PLC0415 - apply imports this module

    try:
        ingest.run_once(config=ctx.config, now=ctx.now, poll=False)
    except ingest.Busy:
        return None
    return [d.as_dict() for d in apply_mod.apply(ctx.config, now=ctx.now, tracks={track} if track else None)]


def _say_outcome(decisions: list[dict] | None, record_id: str, pending_on: str) -> str:
    if decisions is None:
        return f"the service on this writer applies it on its next pass ({pending_on})"
    mine = next((d for d in decisions if d["record"] == record_id), None)
    if mine is None:
        return f"spooled; not decided this pass ({pending_on})"
    return f"{mine['outcome']}: {mine['why']}"


#: The record schema's bound on ``why`` (vt-record-1).
SET_WHY_MAX = 500


def cmd_set(args: argparse.Namespace, ctx: Ctx) -> int:
    from . import apply as apply_mod  # noqa: PLC0415

    note = require_note(args.track, ctx.config)
    key = full_key(args.key)
    value = None if args.unset else parse_value(key, args.value)
    if not args.unset and not args.value:
        raise VerbError(f"vt set {note.track} {key} <value>, or --unset")
    writer = _writer_is_me(note.space, ctx.host)
    why = args.why
    if why is not None and len(why) > SET_WHY_MAX:
        raise VerbError(f"--why is at most {SET_WHY_MAX} characters (the record schema's bound), stored exactly as typed")
    if key in WRITER_ONLY_KEYS:
        if why is not None:
            # WHY refused, not dropped (PEP 0029): this path writes the note directly and leaves no record to hold it
            raise VerbError(f"--why has nowhere to live on {key}: a key that points at files is written straight into "
                            "the note on the writer host, with no record. Run it without --why.")
        # WHY the writer host only, and no longer "by a person": agents do everything a person does (PEP 0011 §16)
        if not writer:
            raise Refused(f"{key} points at files (or steers the join), so it is edited on the writer host only, in "
                          "the note itself. WHY: a remote edit could otherwise point an export at any local file "
                          "(PEP 0011 §2.5).")
        problems = check_value(note.track, key, value)
        if problems:
            raise VerbError(f"{key}: {problems[0]}")
        changed = apply_mod.write_value(note.path, note.sha, key, value)
        by = f", by {ctx.who}" if ctx.session is not None else ""
        print(f"{note.track}: {key} {'set' if changed else 'already had that value'} in {note.path.name} (the writer "
              f"host's own edit of a key that points at files{by})")
        return 0
    if key not in edit_keys():
        raise VerbError(f"{key} is not a key a note edit may set: {', '.join(edit_keys())}")
    problems = check_value(note.track, key, value)
    if problems:
        raise VerbError(f"{key}: {problems[0]}")
    said = read_records(ctx.config)
    base = apply_mod.expected_base(note, said, ctx.host)
    line = {"type": "edit", "track": note.track, "by": ctx.by(), "key": key, "value": value, "base": base}
    if why is not None:
        line["why"] = why
    full, _ = say(line, now=ctx.now)
    name = writer_name(note.space, ctx.host)
    outcome = _say_outcome(_try_apply_now(ctx, note.track), full["id"], f"pending on {name}") if writer \
        else f"pending on {name}: the writer host applies it when its base still matches the note"
    _emit(full, args, f"edit {full['id']}: {note.track} {key} → {json.dumps(value, ensure_ascii=False)}; {outcome}")
    return 0


def _decide(verb: str, args: argparse.Namespace, ctx: Ctx) -> int:
    if not RECORD_ID.match(args.record):
        raise VerbError(f"{args.record!r} is not a record id")
    said = read_records(ctx.config)
    target = said.by_id().get(args.record)
    track = args.track
    if target is not None:
        line = target.line
        if line.get("type") not in ("edit", "create"):
            raise VerbError(f"{args.record} is a {line.get('type')} record: only an edit or a new track is accepted "
                            "or rejected")
        track = track or line["track"]
    elif not track:
        raise VerbError(f"no record {args.record} on this host yet (not synced?): pass --track <track> to decide it "
                        "anyway")
    line = {"type": verb, "track": track, "by": ctx.by(), "of": {"kind": "record", "id": args.record}}
    if args.why:
        line["why"] = args.why
    full, _ = say(line, now=ctx.now)
    note = find_note(track, ctx.config)
    tail = ""
    # WHY a reject is applied at once too: rejecting an agent's new track archives it (PEP 0011 §15)
    if note is not None and _writer_is_me(note.space, ctx.host):
        tail = "; " + _say_outcome(_try_apply_now(ctx, track), args.record, "pending on this machine")
    elif verb == "accept":
        tail = f"; pending on {writer_name(note.space, ctx.host) if note else 'the writer host'}"
    _emit(full, args, f"{verb}ed {args.record} on {track} as {full['id']}{tail}")
    return 0


def cmd_ack(args: argparse.Namespace, ctx: Ctx) -> int:
    if args.what == "need":
        if len(args.ids) != 2:
            raise VerbError("vt ack need <track> <need id>")
        track, need = args.ids
        require_note(track, ctx.config)
        of: dict[str, Any] = {"kind": "need", "track": track, "id": need}
    elif args.what == "ask":
        if len(args.ids) != 2 or not args.track:
            raise VerbError("vt ack ask <sid> <ask id> --track <track>")
        track = args.track
        require_note(track, ctx.config)
        of = {"kind": "ask", "sid": args.ids[0], "ask": args.ids[1]}
    else:
        if len(args.ids) != 1:
            raise VerbError("vt ack record <record id>")
        target = read_records(ctx.config).by_id().get(args.ids[0])
        track = args.track or (target.line.get("track") if target else None)
        if not track:
            raise VerbError(f"no record {args.ids[0]} on this host yet: pass --track <track>")
        of = {"kind": "record", "id": args.ids[0]}
    line: dict[str, Any] = {"type": "ack", "track": track, "by": ctx.by(), "of": of}
    if args.why:
        line["why"] = args.why
    full, _ = say(line, now=ctx.now)
    _emit(full, args, f"acked {args.what} {' '.join(args.ids)} on {track} as {full['id']}")
    return 0


def note_text(track: str, title: str, *, parent: str | None = None, goal: str | None = None,
              done_when: Sequence[str] = (), target: str | None = None, priority: int | None = None,
              body: str = "") -> str:
    """A new ``vt-track/1`` note: the required keys, the destination keys given, and a body under its title."""

    front: dict[str, Any] = {"vibe-track": 1, "vibe-id": track, "vibe-title": title}
    if parent:
        front["vibe-parent"] = parent
    if priority is not None:
        front["vibe-priority"] = priority
    if goal:
        front["vibe-goal"] = goal
    if done_when:
        front["vibe-done-when"] = list(done_when)
    if target:
        front["vibe-target"] = target
    front["vibe-sessions"] = {"branches": [f"vt/{track}-*"]}
    dumped = yaml.safe_dump(front, sort_keys=False, allow_unicode=True, default_flow_style=False, width=1000)
    text = f"---\n{dumped}---\n\n# {title}\n"
    return text + (f"\n{body.strip()}\n" if body.strip() else "")


def check_note(text: str, track: str, space: spaces_mod.Space, notes: dict[str, Note],
               host: str | None) -> list[str]:
    """Why a new note can't be ``tracks/<track>.md`` in ``space``, or ``[]``: the strict schema, its id equal to the
    file name, no retired key, a parent in the same space, and an id no space uses yet."""

    data, why = front_matter(text)
    if data is None:
        return [why or "no front matter"]
    problems = []
    if data.get("vibe-track") != 1:
        problems.append("a note carries vibe-track: 1")
    if data.get("vibe-id") != track or not TRACK_ID.match(track):
        problems.append(f"vibe-id must be the file name {track!r} (lowercase letters, digits and '-')")
    problems += [f"{key} is retired: {instead}" for key, instead in RETIRED_KEYS.items() if key in data]
    # a deprecated key still reads in an old note, and a new one never carries it (PEP 0011 §14)
    problems += [f"{key} is deprecated: {instead}" for key, instead in DEPRECATED_KEYS.items() if key in data]
    problems += [str(e) for e in schema.validator("vt-track-1", "strict").errors(data)]
    parent = data.get("vibe-parent")
    if isinstance(parent, str):
        holder = notes.get(parent)
        if holder is None or holder.space.name != space.name:
            problems.append(f"vibe-parent {parent!r} is not a track in space {space.name}")
    if track in notes:
        problems.append(f"track id {track!r} is already used in space {notes[track].space.name}: ids are unique "
                        "across spaces and never move")
    if (space.writer_root(host) / "tracks" / f"{track}.md").exists():
        problems.append(f"tracks/{track}.md already exists in {space.name}")
    return problems


def write_new(path: Path, text: str) -> None:
    """Write a new note atomically, never over an existing file: a temp file hard-linked into place (the link fails
    when the name exists), so two writers racing can't overwrite each other."""

    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.link(tmp, path)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def cmd_new(args: argparse.Namespace, ctx: Ctx) -> int:
    space = spaces_mod.space_named(args.space, ctx.config)
    if space.name not in ctx.config.spaces:
        raise VerbError(f"no space {args.space!r} pinned on this machine: `vt space list` shows them")
    notes = all_notes(ctx.config)
    text = note_text(args.id, args.title, parent=args.parent, goal=args.goal, done_when=args.done_when or (),
                     target=args.target, priority=args.priority, body=args.body or "")
    problems = check_note(text, args.id, space, notes, ctx.host)
    if problems:
        raise VerbError(f"vt new {space.name} {args.id}: {problems[0]}"
                        + (f" (and {len(problems) - 1} more)" if len(problems) > 1 else ""))
    writer = _writer_is_me(space, ctx.host)
    if writer and ctx.session is None:
        path = space.root / "tracks" / f"{args.id}.md"
        try:
            write_new(path, text)
        except FileExistsError as exc:
            raise VerbError(f"{path} already exists") from exc
        print(json.dumps({"created": str(path)}) if args.json else f"created {path} (this machine is the writer of "
                                                                     f"{space.name})")
        return 0
    line = {"type": "create", "track": args.id, "by": ctx.by(), "note": text}
    full, _ = say(line, space=space.name, now=ctx.now)
    if ctx.session is not None and writer:
        # WHY an agent's new track goes through a create record even on the writer host: the record is its provenance
        # (agent, model, session), which the track's page shows and a `vt reject` of it undoes (PEP 0011 §15, §16)
        outcome = _say_outcome(_try_apply_now(ctx, args.id), full["id"], "pending on this machine")
        _emit(full, args, f"added {args.id} in {space.name} as {full['id']} (by {ctx.who}: its page says so, and "
                          f"`vt reject {full['id']}` archives it); {outcome}")
        return 0
    _emit(full, args, f"new track {args.id} in {space.name} as {full['id']}: pending on "
                      f"{writer_name(space, ctx.host)}; the writer host checks it and writes tracks/{args.id}.md")
    return 0


def cmd_bind(args: argparse.Namespace, ctx: Ctx) -> int:
    from . import box_peers, boxes

    if (args.clear and (args.track or args.box or args.peers)) or (args.track and args.box):
        raise VerbError("use vt bind <track>, vt bind --box <folder>, or vt bind --clear")
    if not (args.clear or args.track or args.box):
        raise VerbError("vt bind <track>, vt bind --box <folder>, or vt bind --clear")
    if not args.sid and ctx.session is not None and ctx.session.child:
        # WHY (fix round C-13): a subagent's env names its parent's session; binding it would move the orchestrator
        raise VerbError(f"this shell is a subagent: its env names the parent session {ctx.session.sid}, so `vt bind` "
                        "would rebind the parent; pass --sid <agent>:<id> to bind a session on purpose")
    sid = args.sid or (ctx.session.sid if ctx.session else None)
    if sid is None:
        raise VerbError("no session to bind: this shell is not inside an agent session; pass --sid <agent>:<id>")
    if not SID.match(sid):
        raise VerbError(f"{sid!r} is not a session id (<agent>:<native id>)")
    listed = {}
    track = args.track
    try:
        if args.box or args.peers or (track and find_note(track, ctx.config) is None):
            listed = box_peers.folders(boxes.read(boxes.tree_path(ctx.config.path.parent)))
        if args.box:
            track = box_peers.track_for(args.box, listed)
            if track is None:
                raise VerbError(f"no Vibe Tracks box lists the checkout at {args.box.resolve()}")
        if track and track not in listed:
            require_note(track, ctx.config)
    except boxes.TreeError as exc:
        raise VerbError(str(exc)) from exc
    by = "agent" if ctx.session is not None else "human"
    full, _ = say_event({"sid": sid, "type": "bind", "track": track, "by": by}, now=ctx.now)
    message = f"bound {sid} to {track} (by {by})" if track else f"cleared the {by} bind of {sid}"
    if args.peers:
        try:
            peers = box_peers.active(ctx, listed, track, sid)
        except (OSError, cfg.ConfigError) as exc:
            print(f"vt bind: peer activity unavailable ({exc})", file=sys.stderr)
        else:
            full = {**full, "active_peers": peers}
            message += "\n" + ("Active peers:\n" + "\n".join(
                f"  {p['sid']}  {p['title'] or ''}  {p['branch'] or ''}".rstrip() for p in peers)
                if peers else "No active peers observed.")
    _emit(full, args, message)
    return 0


# ------------------------------------------------------------------------------------------------ the parsers


def _common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--json", action="store_true", help="print the spooled line as JSON")


def _marks(p: argparse.ArgumentParser) -> None:
    p.add_argument("--of", help="repeat: the earlier row or item it repeats")
    p.add_argument("--with", dest="other", help="conflict: the row or spec item it conflicts with")
    p.add_argument("--clear", action="store_true", help="repeat / conflict: they are NOT that (clears a mark, and "
                   "dismisses a suggestion for good)")
    p.add_argument("--why", help="repeat / conflict: one line on why")


def parser_for(verb: str) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog=f"vt {verb}")
    if verb == "remember":
        p.description = "Say something the next agent on this track should know (memory, never a number)."
        p.add_argument("track")
        p.add_argument("kind", choices=[*MEMORY_KINDS, "dead-end"])
        p.add_argument("text", nargs="+")
        p.add_argument("--why")
        p.add_argument("--evidence", action="append", help="test:/gate:/kpi:/run:/commit:/pep:/session:/file:/url: …")
        p.add_argument("--supersedes", help="the memory record this one replaces")
        p.add_argument("--builds-on", action="append", help="a memory record or a decision record (<track>:<ref>, "
                       "e.g. vibetracks:0011) this one builds on; repeatable. The History tab draws it as an edge")
        p.add_argument("--top", action="store_true", help="file it on the track's top-level track, so the brief of "
                       "every track under it shows it")
        # deprecated alias of --top, hidden: scripts written before 2026-10-25 keep working (PEP 0011 §14)
        p.add_argument("--project", dest="top", action="store_true", help=argparse.SUPPRESS)
    elif verb == "claim":
        p.description = ("Claim something is done, record an audit round, leave a one-line note (checked, never trusted), or "
                         "lease / release an issue (PEP 0016: one agent per issue; the lease lapses unless activity renews it).")
        p.add_argument("track")
        p.add_argument("kind", choices=CLAIM_KINDS)
        p.add_argument("text", nargs="*")
        p.add_argument("--target", help="done: gate:<id> | \"kpi:<id> >= <v>\" | test:<id> | feature:<id> | need:<id> | "
                       "issue:<id>; lease / release: issue:<id>")
        p.add_argument("--epoch", type=int, help="lease: the issue's epoch as the bundle shows it (a lease taken since "
                       "then wins)")
        p.add_argument("--verdict", choices=VERDICTS, help="audit: the round's verdict")
        p.add_argument("--file", help="a ref (relative to the space root) to the audit file or evidence")
        p.add_argument("--effort", help="audit: the judge's effort (xhigh …)")
        p.add_argument("--evidence", action="append")
    elif verb == "feedback":
        p.description = ("File or edit a row of the feedback registry (PEP 0023): one Markdown note per row, with Observed, Desired and "
                         "Why sections. Tracks are tags: `vt feedback add` files a row with none, `vt feedback <track> add` tags it. An id "
                         "finds a row: `vt feedback edit <id>`. A producer's row is edited as `vt feedback <track> edit <id>` (an override "
                         "folded over its line) and never withdrawn. `vt feedback file` prints the folder: edit the notes by hand or in "
                         "Obsidian, they are the same data. `vt feedback mine` finds feedback in what you said to your agents.")
        p.add_argument("track", nargs="?", help="a track to tag a new row with, or the action")
        p.add_argument("action", nargs="?", help=", ".join(FEEDBACK_ACTIONS))
        p.add_argument("id", nargs="?", help="edit / withdraw / restore / file: the row's id")
        way = p.add_mutually_exclusive_group()
        way.add_argument("--positive", dest="polarity", action="store_const", const="positive",
                         help="I really like how that was")
        way.add_argument("--negative", dest="polarity", action="store_const", const="negative",
                         help="something to change")
        p.add_argument("--observed", help="the Observed section's words, stored as typed")
        p.add_argument("--desired", help="the Desired section's words: how it should be; 'Not sure' is an answer")
        p.add_argument("--why", help="the Why section's words")
        p.add_argument("--observed-media", action="append", metavar="FILE", help="an image or video for Observed, stored once beside "
                       "the notes and embedded; repeat; an edit replaces what the section embeds, '' empties it")
        p.add_argument("--desired-media", action="append", metavar="FILE", help="the same for Desired")
        p.add_argument("--tracks", help="the row's tracks, comma separated; none is fine")
        p.add_argument("--tags", help="the row's tags, comma separated")
        p.add_argument("--from", dest="from_person", help="whose feedback it is: a name, Customer or AI")
        p.add_argument("--blank", action="store_true", help="add: a row with nothing in it yet, as the page's New makes")
        p.add_argument("--words", choices=("exact", "ai"), help="exact: a person's own words; ai: an agent's")
        p.add_argument("--comment", help="edit: an agent's commentary, added in an [!ai] callout under Why")
        p.add_argument("--link", help="where the row came from: a URL or a [[note#^block]]; '' clears it")
        p.add_argument("--became", help="the spec item this row became (PEP 0019); '' clears it")
    elif verb == "spec":
        p.description = ("A spec item of the track's black box (PEP 0019): a requirement whose verb is its importance "
                         "(shall: a constraint, pass or fail; should: an objective or a nice-to-have), how it is "
                         "verified, and where it came from. Its result is computed from what was measured, never typed.")
        p.prog = "vt spec <track>"
        p.add_argument("track")
        p.add_argument("action", choices=SPEC_ACTIONS)
        p.add_argument("id_arg", nargs="?", metavar="id", help="edit / defer / activate / withdraw: the item's id")
        p.add_argument("--shall", nargs="?", const=True, metavar="STATEMENT",
                       help="a constraint; with words, its statement (\"The … shall …\")")
        p.add_argument("--should", nargs="?", const=True, metavar="STATEMENT",
                       help="an objective or a nice-to-have; with words, its statement")
        p.add_argument("--statement", help="the requirement in one sentence, stored as typed")
        p.add_argument("--verify", choices=("test", "kpi", "analysis", "inspection", "demonstration"))
        p.add_argument("--feature", help="the feature it belongs to (VT-076): the id prefix, and the Spec tab's group")
        p.add_argument("--id", help="add: this id instead of the next one minted")
        p.add_argument("--description", help="the longer description")
        p.add_argument("--test", action="append", help="a test that verifies it (the spec producer's item id); "
                       "repeat; an edit replaces the list")
        p.add_argument("--kpi", help="\"<id> <op> <value>\" (op <, <=, >, >=), \"<id> between <low> <high>\", "
                       "or \"<id> minimize|maximize\" (a should's objective)")
        p.add_argument("--source", action="append", help="feedback:<id> | note:<ref> | quote:<words> | paper:<ref> | "
                       "url:<url>, or JSON; repeat; an edit adds to the list")
        p.add_argument("--from-feedback", help="a feedback row this came from: a source, and the row's became")
        p.add_argument("--deferred", action="store_true", help="add it as Future scope (status deferred)")
        _marks(p)
    elif verb == "iteration":
        p.description = ("Declare a candidate of the track's search (PEP 0019): its commits and the candidate it came "
                         "from. vt state numbers it G<gen>-<variant> and computes its verdict from the runs at its "
                         "commits; a commit on main with a counted run is an iteration by itself.")
        p.prog = "vt iteration <track>"
        p.add_argument("track")
        p.add_argument("action", choices=ITERATION_ACTIONS)
        p.add_argument("key", nargs="?", help="edit / withdraw: the declared candidate's key (it-<8 hex>)")
        p.add_argument("--commits", action="append", help="<sha>[,<sha>…]: the commits the candidate is")
        p.add_argument("--parent", help="the candidate it came from: an id (G4-1), a commit, or a key")
        p.add_argument("--variant", action="store_true", help="another candidate of the newest generation (a "
                       "parallel variant): its generation and parent")
        p.add_argument("--title")
        p.add_argument("--branch")
    elif verb == "answer":
        p.description = "Answer a need."
        p.add_argument("track")
        p.add_argument("need")
        p.add_argument("choice", choices=CHOICES)
        p.add_argument("value", nargs="*", help="option: its name; other: your answer")
    elif verb == "answers":
        p.description = "The person's answers to a track's needs, as a loop reads them."
        p.add_argument("track")
    elif verb == "set":
        p.description = "Change one key of a track's note (a key that points at files: on the writer host)."
        p.add_argument("track")
        p.add_argument("key", help=f"one of {', '.join(k.removeprefix('vibe-') for k in edit_keys())}")
        p.add_argument("value", nargs="*")
        p.add_argument("--unset", action="store_true", help="remove the key")
        p.add_argument("--why", help="the reason, kept as typed on the edit record (not for a key that points at files)")
    elif verb in ("accept", "reject"):
        p.description = f"{verb.title()} an edit or a new track (rejecting a new track archives it)."
        p.add_argument("record")
        p.add_argument("--track", help="the record's track, when it is not on this host yet")
        p.add_argument("--why")
    elif verb == "ack":
        p.description = "Dismiss a need or an ask, or retire a memory entry."
        p.add_argument("what", choices=("need", "ask", "record"))
        p.add_argument("ids", nargs="+")
        p.add_argument("--track")
        p.add_argument("--why")
    elif verb == "new":
        p.description = ("A new track, top-level or a sub-track of --parent: written here on the writer host by a "
                         "person, else a create record the writer host applies (an agent's carries its provenance).")
        p.add_argument("space")
        p.add_argument("id")
        p.add_argument("--title", required=True)
        p.add_argument("--parent", help="the track it sits under, in the same space (left out: a top-level track)")
        p.add_argument("--goal")
        p.add_argument("--done-when", action="append")
        p.add_argument("--target", help="due date, YYYY-MM-DD")
        p.add_argument("--priority", type=int)
        p.add_argument("--body")
    elif verb == "bind":
        p.description = "Join a session to a track (inside an agent session: this one, by the agent)."
        p.add_argument("track", nargs="?")
        p.add_argument("--clear", action="store_true")
        p.add_argument("--sid", help="the session (<agent>:<id>); default: the one this shell is inside")
        p.add_argument("--box", type=Path, help="find the registered track for this checkout or worktree")
        p.add_argument("--peers", action="store_true", help="list observed active sessions on the same track")
    _common(p)
    return p


COMMANDS = {"remember": cmd_remember, "claim": cmd_claim, "feedback": cmd_feedback, "spec": cmd_spec,
            "iteration": cmd_iteration, "answer": cmd_answer,
            "answers": cmd_answers,
            "set": cmd_set, "accept": lambda a, c: _decide("accept", a, c),
            "reject": lambda a, c: _decide("reject", a, c), "ack": cmd_ack, "new": cmd_new, "bind": cmd_bind}


def run(verb: str, argv: Sequence[str] | None = None) -> int:
    args = parser_for(verb).parse_args(list(argv or []))
    try:
        ctx = Ctx.load()
        return COMMANDS[verb](args, ctx)
    except (VerbError, cfg.ConfigError) as exc:
        print(f"vt {verb}: {exc}", file=sys.stderr)
        return getattr(exc, "code", EXIT_ERROR)


def main_for(verb: str):
    def main(argv: list[str] | None = None) -> int:
        return run(verb, argv)
    main.__name__ = f"{verb}_main"
    return main


remember_main = main_for("remember")
claim_main = main_for("claim")
feedback_main = main_for("feedback")
spec_main = main_for("spec")
iteration_main = main_for("iteration")
answer_main = main_for("answer")
answers_main = main_for("answers")
set_main = main_for("set")
accept_main = main_for("accept")
reject_main = main_for("reject")
ack_main = main_for("ack")
new_main = main_for("new")
bind_main = main_for("bind")


__all__ = ["AgentSession", "CHOICES", "CLAIM_KINDS", "EXIT_REFUSED", "FEEDBACK_ACTIONS", "ITERATION_ACTIONS", "MEMORY_KINDS",
           "Note", "SPEC_ACTIONS", "iteration_plan", "move_lines", "parse_kpi", "parse_link", "parse_source", "relation_line",
           "spec_plan",
           "Refused", "Said", "SaidRead", "VerbError", "WRITER_ONLY_KEYS", "added_by", "agent_session", "all_notes",
           "answers_for", "check_note", "check_value", "edit_keys", "find_note", "full_key", "is_agent", "note_text",
           "parse_value", "person_of", "read_records", "require_note", "run", "say",
           "say_event", "sha256", "stamp", "top_of", "write_new"]
