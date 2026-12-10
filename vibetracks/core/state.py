"""``vt state``: files in, the owner bundle out (PEP 0011 §2.6, §2.7; core build plan step 1, lane A).

    vt state --json                       # state.json on stdout, nothing written
    vt state --out ~/.vibetracks/bundle   # bundle.json, state.json, tracks/<id>.json (a file is rewritten only when
                                          # its bytes change; bundle.json, which holds the compute time, every pass)

A pure fold. It reads, and only reads:

- **notes** (``vt-track/1``) from each space's pinned writer host only: ``tracks/`` when this host is the writer, else
  ``hosts/<writer>/tracks/``. A note anywhere else is ignored and reported (PEP 0011 §1, "Reading").
- **events** (``vt-event/1``), **live files** (``vt-live/1``) and **records** (``vt-record/1``) from this host's own
  folders, every ``hosts/<peer>/`` copy, and this host's ``~/.vibetracks/live.json`` and ``pending.jsonl`` (so a local
  view is never behind the minute-long flush). Read mode: unknown fields ignored, unknown types skipped and counted
  "newer than me", a bad or torn line counted, never fatal; lines deduped on ``(host, id)``, first wins.
- **producer folders** (``vt-kpi/1``, ``needs.jsonl``) named by each note's ``vibe-kpi``. Several merge: a KPI or gate
  defined twice takes the first folder's entry; series and runs are unioned.

It computes, per track, PEP 0010's one question in three parts (moving, improving, waiting), the state word with its
why, the destination with its due date, gates in order, needs with their groups, sessions with ``join.by``, worked
time, memory and claims (checked, never trusted), precomputed KPI slices and a timeline, plus each subtree's rollup.

**What never happens here** (each a WHY from PEP 0011):

- Records never feed the state word, health, KPIs, gates or the headline (§2.5: what was said never becomes what was
  measured). Answers close needs; claims get their own column; memory goes to the brief.
- The catalog's ``generated_at`` never counts as a producer write, and a file's modification time is never read (§1,
  "Time"; §2.2): activity is the ``t`` inside series, runs and needs lines and the beats inside events.
- No compute time in ``state.json`` or ``tracks/<id>.json``: only ``bundle.json`` carries it (§2.6), so an export
  changes bytes only when its content changes.
- No agent is named: sessions are joined on neutral fields by :mod:`vibetracks.activity.join`; links to open a session
  are the adapter's ``open[]``, passed through.

The rule order of the state word is ``derive.track_state``'s with ``paused`` added as a person's verdict (§2.6); the
wording follows the golden bundle's calls (``fixtures/README.md``): every why names the declared parameter it used.
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import re
import sys
import tempfile
import tomllib
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone, tzinfo
from pathlib import Path
from typing import Any, Iterable

from ..activity.derive import HEALTH, LABELS, PERSON_VERDICTS, fmt_duration
from ..activity.join import Bind, SessionRules, match, parse_rules
from . import feedback_notes, release_notes, attachments, blackbox, filecache, issues, iterations, kpi_layout, rawfile, relations, rules, schema, spec_items, viewfiles
from .check import DAY_FILE, HOST_ID, _this_host, front_matter, legacy_parent
from .decisions import read_records

UTC = timezone.utc
DAY = timedelta(days=1)
WEEK = timedelta(days=rules.WINDOW_D)
DEFAULT_STALL_HOURS = 24
ROLLUP_ORDER = ("needs_you", "error", "stale", "working", "idle")
ERROR_WORDS = {"rate_limit": "rate limit", "auth": "not signed in", "overloaded": "API overloaded",
               "invalid_request": "invalid request", "other": "API error"}
#: Asks that close as ``gone`` when their session is no longer live; only a question stays (PEP 0011 §2.6).
GONE_KINDS = ("permission", "plan", "input", "auth")
CAPABILITIES = {"rerun": True, "stop": True, "rename": True, "answer": True, "edit": True, "open_links": True,
                "processes": True}
TIMELINE_MAX = 200
#: The newest producer runs, and the newest test runs, a timeline lists (each, like the KPI moves' 20)
RUN_ENTRIES = 20
SLICE_CAP = 12
DESTINATION_NEED = "destination-reached"
NO_ROLE: dict[str, Any] = {"role": None, "uncounted": 0}
#: vt-state-track-1's $defs/sid: <agent>:<native id>
SID = re.compile(r"^[a-z0-9][a-z0-9-]*:.+$")
#: More gate verdict changes than this at one time fold into one timeline entry (fix round C-10)
GATE_FOLD = 8
#: The spec producer's test history (vt-spec-history-grid/1, PEP 0012 §2.1), beside its tree.json
HISTORY_GRID = "history_grid.json"
#: A suite's state at a commit (PEP 0012 §1), the ledger's cell values
LEDGER_STATES = ("green", "broken", "flaky_only", "undecided")


# ---------------------------------------------------------------- context: where the spaces are, who this host is


@dataclass
class Space:
    name: str
    path: Path
    writer: str | None


@dataclass
class Context:
    """Everything ``vt state`` needs besides the files. ``load_context`` reads it from ``config.toml`` and
    ``~/.folder-sync/host.json``; tests build it from ``fixtures/expected/context.json``."""

    now: datetime
    host: str | None
    host_name: str | None = None
    person: str | None = None
    vt: str = "dev"
    home: str | None = None
    spaces: list[Space] = field(default_factory=list)
    #: this host's ~/.vibetracks: its current live.json and pending.jsonl (None: read the spaces only)
    local_dir: Path | None = None
    #: repo id -> checkout path, for {repo, path} refs (config.toml [repos])
    repos: dict[str, str] = field(default_factory=dict)
    #: host id -> name, for machines whose live file is not here yet
    hosts: dict[str, str] = field(default_factory=dict)
    #: the zone whose calendar days ``worked_daily`` uses: config.toml ``tz`` (IANA), else this host's zone at load.
    #: WHY not UTC days: tonight's work in Vancouver was labelled tomorrow ("Wed 21") on the Activity tab (C-06).
    #: Fixtures pin UTC.
    tz: str = "UTC"
    #: PEP 0023: ``[feedback] folder``, where this machine's feedback notes are (None: each space's own feedback/ folder)
    feedback_folder: Path | None = None
    #: the Obsidian vault those notes lie in, {name, root}: where a row's "Open in Obsidian" goes (None: nowhere)
    vault: dict[str, str] | None = None
    #: PEP 0034: ``[releases] folder``, where this machine's release notes are (None: each space's own releases/ folder)
    releases_folder: Path | None = None
    #: problems found while building the context (an unknown config.toml tz), reported in state.json
    problems: list[dict[str, str]] = field(default_factory=list)


def _vt_version() -> str:
    try:
        from importlib.metadata import version  # noqa: PLC0415

        return version("vibetracks")
    except Exception:  # noqa: BLE001 - a checkout that was never installed
        return "dev"


def config_dir() -> Path:
    home = os.environ.get("VT_HOME")
    return Path(home) if home else Path.home() / ".vibetracks"


_FIXED = re.compile(r"^UTC([+-])(\d\d):(\d\d)$")


def zone(name: str | None) -> tzinfo | None:
    """The tzinfo of an IANA name or a fixed ``UTC±hh:mm`` offset; None when it is neither."""

    if not isinstance(name, str) or not name:
        return None
    fixed = _FIXED.match(name)
    if fixed:
        offset = timedelta(hours=int(fixed.group(2)), minutes=int(fixed.group(3)))
        return timezone(-offset if fixed.group(1) == "-" else offset)
    if name == "UTC":
        return UTC
    try:
        from zoneinfo import ZoneInfo  # noqa: PLC0415

        return ZoneInfo(name)
    except Exception:  # noqa: BLE001 - not a zone this host's tz database knows
        return None


def local_zone() -> str:
    """This host's zone at load, as an IANA name: ``$TZ``, else ``/etc/localtime``'s zoneinfo target, else
    ``/etc/timezone``; with none of those (Windows without tzdata), the fixed offset in force now (``UTC-07:00``)."""

    candidates = [os.environ.get("TZ", "").lstrip(":")]
    try:
        real = os.path.realpath("/etc/localtime")
        if "/zoneinfo/" in real:
            candidates.append(re.sub(r"^(posix|right)/", "", real.split("/zoneinfo/", 1)[1]))
    except OSError:
        pass
    try:
        candidates.append(Path("/etc/timezone").read_text(encoding="utf-8").strip())
    except OSError:
        pass
    for name in candidates:
        if name and not name.startswith("/") and zone(name) is not None:
            return name
    offset = datetime.now().astimezone().utcoffset() or timedelta(0)
    if not offset:
        return "UTC"
    sign, offset = ("-", -offset) if offset < timedelta(0) else ("+", offset)
    minutes = int(offset.total_seconds() // 60)
    return f"UTC{sign}{minutes // 60:02d}:{minutes % 60:02d}"


def _tz_of(data: dict) -> tuple[str, str | None]:
    """(zone, problem): config.toml ``tz`` when it names a zone, else this host's local zone."""

    wanted = data.get("tz")
    if wanted is None:
        return local_zone(), None
    if zone(wanted) is not None:
        return wanted, None
    here = local_zone()
    return here, f"config.toml tz {wanted!r} is not a zone this host knows; worked_daily uses {here}"


def load_context(config: Path | None = None, now: datetime | None = None) -> Context:
    """The context from ``config.toml`` (``person``, ``home``, ``tz``, ``[spaces.<name>] path, writer``, ``[repos]``)
    and the machine id both tools share. WHY here and small: core lane D's data-path resolver replaces this reader;
    until then ``vt state`` reads the same two files ``vt check`` reads."""

    path = config or config_dir() / "config.toml"
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise SystemExit(f"vt state: cannot read {path}: {exc}") from exc
    host, name = _this_host()
    spaces = []
    for space_name, entry in sorted((data.get("spaces") or {}).items()):
        if isinstance(entry, dict) and isinstance(entry.get("path"), str):
            spaces.append(Space(space_name, Path(os.path.expanduser(entry["path"])), entry.get("writer")))
    repos = {str(k): os.path.expanduser(str(v)) for k, v in (data.get("repos") or {}).items()}
    tz, problem = _tz_of(data)
    return Context(now=now or datetime.now(UTC), host=host, host_name=name, person=data.get("person"),
                   vt=_vt_version(), home=data.get("home"), spaces=spaces, local_dir=path.parent, repos=repos, tz=tz,
                   **_feedback_of(data), **_releases_of(data), problems=[{"where": "config.toml", "what": problem}] if problem else [])


def _feedback_of(data: dict) -> dict[str, Any]:
    """config.toml's ``[feedback]``: where the notes are, and the vault they lie in (PEP 0023)."""

    named = (data.get("feedback") or {}).get("folder") if isinstance(data.get("feedback"), dict) else None
    if not isinstance(named, str) or not named:
        return {}
    folder = Path(os.path.expanduser(named))
    vault = (data.get("feedback") or {}).get("vault")
    found = feedback_notes.vault_of(folder)
    return {"feedback_folder": folder, "vault": {**found, "name": vault} if found and isinstance(vault, str) and vault else found}


def _releases_of(data: dict) -> dict[str, Any]:
    """config.toml's ``[releases] folder`` (PEP 0034)."""

    named = (data.get("releases") or {}).get("folder") if isinstance(data.get("releases"), dict) else None
    return {"releases_folder": Path(os.path.expanduser(named))} if isinstance(named, str) and named else {}


def context_of(config: Any, now: datetime) -> Context:
    """The Context of a parsed ``config.toml`` (:class:`vibetracks.core.config.Config`), for ``tick`` and ``vt serve``:
    its spaces with their writer, person, home, ``[repos]`` and ``tz``; the host from ``~/.folder-sync/host.json``;
    ``local_dir`` the config's folder. Raises ConfigError when this machine has no id."""

    from . import config as cfg  # noqa: PLC0415

    host = cfg.load_host()
    spaces = [Space(name, entry.path, entry.writer) for name, entry in sorted(config.spaces.items())]
    tz, problem = _tz_of(config.data)
    return Context(now=now, host=host["id"], host_name=host.get("name") or None, person=config.person,
                   vt=_vt_version(), home=config.home, spaces=spaces, local_dir=config.path.parent,
                   repos={repo: str(path) for repo, path in config.repos.items()}, tz=tz, **_feedback_of(config.data),
                   **_releases_of(config.data),
                   problems=[{"where": "config.toml", "what": problem}] if problem else [])


def tick(*, config: Any, now: datetime, out: Path | None = None) -> dict[str, Any]:
    """The ``vt tick`` / ``vt service run`` / ``vt serve`` seam (core/service.py, PEP 0011 contract A): one pass of
    ``vt state`` over this machine's config, written to ``out`` (default ``<config folder>/bundle``, the owner bundle
    ``vt serve`` shows). A file is rewritten only when its bytes change. Raises ConfigError with no machine id."""

    ctx = context_of(config, now)
    result = compute(ctx)
    written = write_bundle(result, Path(out) if out is not None else config.path.parent / "bundle")
    return {"tracks": len(result["tracks"]), "written": written}


# ---------------------------------------------------------------- small helpers


def ts(when: datetime) -> str:
    return rules.fmt_ts(when)


#: Each time string -> its instant in UTC (:func:`parse`), remembered as rules.parse_ts remembers its own.
_UTC: dict[str, datetime] = {}


def parse(value: str) -> datetime:
    when = _UTC.get(value) if type(value) is str else None
    if when is None:
        when = rules.parse_ts(value).astimezone(UTC)
        if type(value) is str:
            if len(_UTC) >= rules._TS_MAX:  # noqa: SLF001 - one bound for both memos
                _UTC.clear()
            _UTC[value] = when
    return when


def _said_words(row: dict) -> str:
    """The words a row or spec item says, for a mark or a suggestion to show (a row's two boxes, an item's statement)."""

    if "statement" in row:
        return str(row["statement"])
    return " · ".join(str(row[k]) for k in ("observed", "desired") if isinstance(row.get(k), str) and row[k].strip()) \
        or str(row.get("title") or "")


def _parse_or_none(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return parse(value)
    except ValueError:
        return None


def dumps_doc(value: Any) -> str:
    """The one serialisation of a bundle file (the golden's): one-space indent, UTF-8 kept, a final newline."""

    return json.dumps(value, indent=1, ensure_ascii=False) + "\n"


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'s' if n != 1 else ''}"


# ---------------------------------------------------------------- reading lines (read mode, PEP 0011 §1, §2)


@dataclass
class Input:
    """One ``(space, host)`` input row of ``state.json``: what was read from that machine's folders in that space."""

    space: str
    host: str
    times: list[str] = field(default_factory=list)
    live: dict | None = None
    newer: int = 0
    torn: int = 0
    bad: int = 0
    problems: list[str] = field(default_factory=list)
    #: the line times read, by contract ("vt-event/1", "vt-record/1"): the bundle's newest_input names which (K-12)
    kinds: dict[str, list[str]] = field(default_factory=dict)


#: Lines already checked against a schema in this process: (schema name, digest of the line's text) -> valid.
#: WHY 250k, not 1M (2026-11-25): since the file cache keeps each line's verdict with the file (``Reader._steps``), this
#: memo serves only a file read again (today's, growing; one a peer's sync rewrote), and at ~160 bytes an entry a
#: million is 160 MB that vt serve held for verdicts it already had (400k entries, 63 MB, on the real machine).
_VALID: dict[tuple[str, bytes], bool] = {}
_VALID_MAX = 250_000


def valid_line(name: str, body: str, check: Any, line: dict) -> bool:
    """Whether one event or record line passes its schema in read mode, remembered by the line's exact text.

    WHY (PEP 0017): checking every line of every day file was 80 % of a pass on real data (11 s of state for 122k lines),
    and that pass is what stands between a producer's new point and the page. A line's verdict depends only on its text
    and the schema, both fixed for this process (schemas are read once), so a pass re-checks only lines it has not seen.
    The fold itself still runs whole: only the check is remembered."""

    key = (name, hashlib.blake2b(body.encode("utf-8"), digest_size=16).digest())
    known = _VALID.get(key)
    if known is None:
        if len(_VALID) >= _VALID_MAX:
            _VALID.clear()
        known = _VALID[key] = not check.errors(line)
    return known


#: What a line of a day file does (Reader._steps): it may count; an old beat (its time only); bad; a newer type; a problem.
_LINE, _OLD_BEAT, _BAD, _NEWER, _PROBLEM = range(5)
#: How far the window moves before a kept file's beats that turned old are dropped to their times (:func:`_aged`).
AGED_EVERY = timedelta(hours=1)


def _aged(steps: list[tuple], cutoff: datetime) -> list[tuple]:
    """A kept file's steps with each beat older than ``cutoff`` as ``(_OLD_BEAT, ts or None)``: what :meth:`Reader._steps`
    makes of it at a read with this cutoff, and what :meth:`Reader.lines` already does with it at a replay (its time
    only, before any check).

    WHY (2026-11-25): a beat read inside the window was kept as its full line for as long as vt serve ran, so a vt serve
    up for a week held twice the window's beats (the window holds ~145k on the real machine, ~600 bytes each kept)."""

    return [(_OLD_BEAT, step[2][1]) if step[0] == _LINE and step[2] is not None and step[2][0] < cutoff else step
            for step in steps]


class Reader:
    """Reads ``vt-event/1`` and ``vt-record/1`` day files and ``vt-live/1`` files in read mode, deduped on (host, id)."""

    def __init__(self, ctx: Context) -> None:
        self.ctx = ctx
        self.inputs: dict[tuple[str, str], Input] = {}
        self.events: list[dict] = []
        self.records: list[dict] = []
        self.lives: dict[str, dict] = {}            # host -> the newest live file seen for it
        self.problems: list[dict[str, str]] = []
        self._seen: dict[str, set[tuple[str, str]]] = {"vt-event/1": set(), "vt-record/1": set()}
        #: Startup roster: keep every session's join metadata, with activity and ask acknowledgements for these sids.
        self.session_filter: frozenset[str] | None = None
        #: an events/<host>/ folder in some space, or this host's pending.jsonl: agent events were ingested somewhere.
        #: WHY (contract F, fix round C-07): with none, agent time was not observed, so it reads null, never 0
        self.ingested = False

    def _cutoff(self) -> datetime:
        """A beat older than this is old: the window, plus a day of slack (PEP 0011 §1)."""

        return self.ctx.now.astimezone(UTC) - WEEK - DAY

    def input(self, space: str, host: str) -> Input:
        return self.inputs.setdefault((space, host), Input(space, host))

    def lines(self, path: Path, expect: str, name: str, row: Input) -> Iterable[dict]:
        """The file's lines that count, in order, with ``row``'s counts and times as they read.

        WHY what a file says is kept between passes (2026-11-13): every pass parsed the whole event log again (235k
        lines, 70 MB on the real machine; a past day's file never changes), ~20 % of a state pass. :meth:`_steps` reads
        a file once per change (filecache) into what each line does; each pass replays that here, so the counts, the
        times, the dedupe across files and which beats are old stay exactly as a full read makes them. A beat old at
        the read is kept as its time only (it never counts again), and so is one that turned old since, once the window
        has moved :data:`AGED_EVERY` (:func:`_aged`); a pass with an earlier ``now`` (a replay, a test) reads the file
        again."""

        cutoff = self._cutoff()
        key = (os.fspath(path), ("Reader.lines", expect, name, row.host))
        try:
            seal = filecache.stamp(path)
            # WHY a filtered read is independent: the next full fold needs every line under the same file stamp.
            found, held = filecache.get(key, seal) if self.session_filter is None else (False, None)
            if not found or cutoff < held[0]:
                held = (cutoff, *self._steps(path, path.read_bytes().decode("utf-8"), expect, name, row.host, cutoff,
                                             self.session_filter))
                if self.session_filter is None:
                    filecache.put(key, seal, held)
            elif cutoff - held[0] >= AGED_EVERY:
                held = (cutoff, held[1], _aged(held[2], cutoff))
                filecache.put(key, seal, held)
        except (OSError, UnicodeDecodeError) as exc:
            row.problems.append(f"{path.name}: unreadable ({exc})")
            return
        _read_at, torn, steps = held
        row.torn += torn                    # a last line with no newline: a write in progress, skipped
        seen = self._seen[expect]
        for step in steps:
            kind = step[0]
            if kind == _LINE:
                _kind, line, beat, verdict = step
                if beat is not None and beat[0] < cutoff:
                    if beat[1] is not None:
                        row.times.append(beat[1])
                        row.kinds.setdefault(expect, []).append(beat[1])
                    continue
                if verdict is not None:
                    if verdict[0] == _BAD:
                        row.bad += 1
                    else:
                        row.problems.append(verdict[1])
                    continue
                ident = (line["host"], line["id"])
                if ident in seen:
                    continue
                seen.add(ident)
                row.times.append(line["ts"])
                row.kinds.setdefault(expect, []).append(line["ts"])
                yield line
            elif kind == _OLD_BEAT:
                if step[1] is not None:
                    row.times.append(step[1])
                    row.kinds.setdefault(expect, []).append(step[1])
            elif kind == _BAD:
                row.bad += 1
            elif kind == _NEWER:
                row.newer += 1                   # a newer peer's type: skipped and counted, never fatal
            else:
                row.problems.append(step[1])     # an unknown major version: refused, said plainly

    @staticmethod
    def _steps(path: Path, text: str, expect: str, name: str, host: str, cutoff: datetime,
               session_filter: frozenset[str] | None = None) -> tuple[int, list[tuple]]:
        """(torn, what each line does): ``(_LINE, line, beat, verdict)`` for a line that may count (``beat`` is its
        (time, ts it adds to the times or None) when it is a beat, ``verdict`` None or why it does not count), and
        ``(_OLD_BEAT, ts or None)``, ``(_BAD,)``, ``(_NEWER,)``, ``(_PROBLEM, text)``. Exactly the checks a pass made,
        in its order; only what depends on ``now`` (is a beat old) and on the other files (the dedupe) is left to
        :meth:`lines`."""

        bodies = text.split("\n")
        torn = 0
        if bodies and bodies[-1].strip():
            torn = 1
            bodies = bodies[:-1]
        known = schema.known_types(name)
        check = schema.validator(name, "read")
        steps: list[tuple] = []
        for body in bodies:
            if not body.strip():
                continue
            try:
                line = json.loads(body)
            except ValueError:
                steps.append((_BAD,))
                continue
            if not isinstance(line, dict):
                steps.append((_BAD,))
                continue
            if line.get("schema") != expect:
                _contract, why = schema.contract_for(line.get("schema"))
                steps.append((_PROBLEM, f"{path.name}: {why}") if why and schema.family(line.get("schema")) else (_BAD,))
                continue
            if line.get("type") not in known:
                steps.append((_NEWER,))
                continue
            if session_filter is not None:
                if expect == "vt-event/1":
                    # Parent and prev links may carry bindings from long before the current session was opened.
                    sid = line.get("sid")
                    if line["type"] not in ("session.start", "session.update", "bind") and (
                        not isinstance(sid, str) or sid not in session_filter
                    ):
                        continue
                else:
                    target = line.get("of")
                    sid = target.get("sid") if isinstance(target, dict) else None
                    if line["type"] != "ack" or not isinstance(sid, str) or sid not in session_filter:
                        continue
            beat = None
            if line.get("type") == "beat":
                when = _parse_or_none(line.get("ts"))
                if when is not None:
                    # WHY before validation: beats are one a minute per session, nearly every line; one older than the
                    # window (plus a day of slack, PEP 0011 §1) feeds no number, and validating a year of them took 30 s.
                    beat = (when, line["ts"] if line.get("host") == host and isinstance(line.get("ts"), str) else None)
                    if when < cutoff:
                        steps.append((_OLD_BEAT, beat[1]))
                        continue
            if not valid_line(name, body, check, line):
                verdict: tuple | None = (_BAD,)
            elif line.get("host") != host:
                verdict = (_PROBLEM, f"{path.name}: a line of host {line.get('host')} in {host}'s folder, skipped")
            else:
                verdict = None
            steps.append((_LINE, filecache.shared_keys(line), beat, verdict))
        return torn, steps

    def day_files(self, folder: Path, expect: str, name: str, space: str, host: str) -> list[dict]:
        out: list[dict] = []
        row = self.input(space, host)
        for path in sorted(folder.iterdir()):
            if path.is_file() and DAY_FILE.match(path.name):
                out += list(self.lines(path, expect, name, row))
        return out

    def live_file(self, path: Path, space: str | None, host: str) -> None:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            if space is not None:
                self.input(space, host).problems.append(f"live.json unreadable ({exc})")
            return
        if not isinstance(data, dict) or data.get("schema") != "vt-live/1" or schema.validator("vt-live-1", "read").errors(data):
            if space is not None:
                self.input(space, host).problems.append("live.json is not vt-live/1, ignored")
            return
        if data.get("host") != host:
            if space is not None:
                self.input(space, host).problems.append(f"live.json names host {data.get('host')}, ignored")
            return
        if space is not None:
            self.input(space, host).live = data
        held = self.lives.get(host)
        if held is None or parse(data["ts"]) > parse(held["ts"]):
            self.lives[host] = data

    def space(self, space: Space) -> None:
        """This host's folders at the space root and every peer's copy under ``hosts/<peer>/``."""

        roots = [space.path] + sorted(p for p in (space.path / "hosts").glob("*") if p.is_dir()) \
            if (space.path / "hosts").is_dir() else [space.path]
        for root in roots:
            for kind, expect, name in (("events", "vt-event/1", "vt-event-1"), ("records", "vt-record/1", "vt-record-1")):
                base = root / kind
                if not base.is_dir():
                    continue
                for folder in sorted(p for p in base.iterdir() if p.is_dir() and HOST_ID.match(p.name)):
                    if kind == "events":
                        self.ingested = True
                    lines = self.day_files(folder, expect, name, space.name, folder.name)
                    (self.events if kind == "events" else self.records).extend(lines)
                    if kind == "events" and (folder / "live.json").is_file():
                        self.live_file(folder / "live.json", space.name, folder.name)

    def local(self) -> None:
        """This host's own current files (~/.vibetracks/live.json, pending.jsonl), refreshed every 10 s."""

        local, host = self.ctx.local_dir, self.ctx.host
        if local is None or host is None:
            return
        if (local / "live.json").is_file():
            self.live_file(local / "live.json", None, host)
        if (local / "pending.jsonl").is_file() and self.ctx.home:
            self.ingested = True
            row = self.input(self.ctx.home, host)
            self.events.extend(self.lines(local / "pending.jsonl", "vt-event/1", "vt-event-1", row))

    def local_spool(self) -> None:
        from .ingest import spool_dirs

        if self.ctx.host is None:
            return
        row = self.input(self.ctx.home or "local", self.ctx.host)
        # WHY read the spool too: a second agent can join before the next ingest drains the first agent's bind.
        for folder in spool_dirs():
            for path in sorted(folder.glob("*.jsonl")):
                self.events.extend(self.lines(path, "vt-event/1", "vt-event-1", row))


# ---------------------------------------------------------------- sessions, folded from events


@dataclass
class Ask:
    id: str
    at: datetime
    kind: str
    label: str
    text: str | None
    closed: datetime | None = None
    how: str | None = None


@dataclass
class Session:
    sid: str
    host: str
    fields: dict = field(default_factory=dict)
    beats: list[tuple[datetime, datetime]] = field(default_factory=list)
    turns: list[tuple[datetime, int, dict]] = field(default_factory=list)   # (ts, 0 start | 1 end, line)
    asks: dict[str, Ask] = field(default_factory=dict)
    binds: list[Bind] = field(default_factory=list)
    ended: datetime | None = None
    times: list[str] = field(default_factory=list)
    live: bool | None = None
    track: str | None = None
    join: dict[str, Any] = field(default_factory=dict)
    #: K-06: the sids folded into this row (the same subagent under a fork or a moved copy of its parent)
    copies: list[str] = field(default_factory=list)
    #: K-06: the earlier session whose history this one repeats (a fork, a moved copy), and the beats it repeats
    copy_of: str | None = None
    shared: set[tuple[datetime, datetime]] = field(default_factory=set)

    def get(self, key: str) -> Any:
        return self.fields.get(key)

    @property
    def own_activity(self) -> list[datetime]:
        """Its beats' t0 and t1, without the beats it repeats from the session it is a copy of (K-06)."""

        return [t for beat in self.beats if beat not in self.shared for t in beat]

    @property
    def agent(self) -> str:
        return self.fields.get("agent") or self.sid.split(":", 1)[0]

    @property
    def parent(self) -> str | None:
        return self.fields.get("parent") or self.fields.get("parent_hint")

    @property
    def activity(self) -> list[datetime]:
        """Every beat's t0 and t1: worked time is the 15-minute gap rule over their union (PEP 0011 §2.3)."""

        return [t for beat in self.beats for t in beat]

    @property
    def last_activity(self) -> datetime | None:
        return max((t1 for _t0, t1 in self.beats), default=None)

    @property
    def error_only(self) -> bool:
        """Its only activity is its error entries: it has beats, and each is a zero-length beat at the moment one of
        its turns ended in an error (a rate limit, an API error). The adapter stamps both in whole seconds.

        WHY (round 3, grasping): "5 h 11 min of agent time in 24 h" while no agent worked. 84 loop sessions each started,
        hit a rate limit within a second and wrote one zero-length beat, and the 15-minute gap rule over the union of
        every session's instants bridged them across four staggered hourly loops. A session that worked and then hit
        the limit (one 50-minute turn ending in an error) is not error-only: its beats are work."""

        errors = {when for when, phase, line in self.turns if phase == 1 and line.get("outcome") == "error"}
        return bool(errors) and bool(self.beats) and all(t0 == t1 and t0 in errors for t0, t1 in self.beats)

    @property
    def work(self) -> list[datetime]:
        """The times worked time reads: its activity, and none for an error-only session (an error is not work)."""

        return [] if self.error_only else self.activity

    @property
    def own_work(self) -> list[datetime]:
        """:attr:`own_activity` as worked time reads it: none for an error-only session."""

        return [] if self.error_only else self.own_activity

    @property
    def last_work(self) -> datetime | None:
        """Its last activity, unless its only activity was an error: what "moving" reads."""

        return None if self.error_only else self.last_activity

    @property
    def error(self) -> tuple[datetime, str, datetime | None] | None:
        """The latest turn that ended in an error: (when, kind, resets_at)."""

        ends = [(when, line) for when, phase, line in self.turns if phase == 1 and line.get("outcome") == "error"]
        if not ends:
            return None
        when, line = max(ends, key=lambda pair: pair[0])
        error = line.get("error") or {}
        return when, error.get("kind") or "other", _parse_or_none(error.get("resets_at"))

    @property
    def open_turn(self) -> bool:
        """A turn.start with no turn.end after it (an end at the same second closes it)."""

        if not self.turns:
            return False
        return max(self.turns, key=lambda turn: (turn[0], turn[1]))[1] == 0


def subagent_key(session: Session) -> str | None:
    """A subagent's own identity, ``<agent>:<agent id>``, whichever parent it sits under (PEP 0011 §2.3: a subagent's
    sid is ``<agent>:<parent>/<agent id>``); None for a session that is no subagent. A fork or a moved copy of the
    parent repeats the agent id (K-06)."""

    agent, _, native = session.sid.partition(":")
    return f"{agent}:{native.rsplit('/', 1)[1]}" if "/" in native and native.rsplit("/", 1)[1] else None


def is_subagent(session: Session) -> bool:
    """A subagent by its kind or by the shape of its sid (``<agent>:<parent>/<agent id>``): a part of its parent's
    work, never a session of its own."""

    return session.get("kind") == "subagent" or subagent_key(session) is not None


def merge_copy(keep: Session, other: Session) -> None:
    """Fold ``other``, a copy of the same subagent, into ``keep``: their beats, turns, asks and event times unioned
    (identical beats once), live true if either is, else unknown if either is (K-06)."""

    have = set(keep.beats)
    keep.beats += [beat for beat in other.beats if beat not in have]
    turns = {(when, phase) for when, phase, _line in keep.turns}
    keep.turns += [turn for turn in other.turns if (turn[0], turn[1]) not in turns]
    keep.times = sorted(set(keep.times) | set(other.times), key=parse)
    for ask_id, ask in other.asks.items():
        held = keep.asks.get(ask_id)
        if held is None:
            keep.asks[ask_id] = ask
        elif held.closed is None and ask.closed is not None:
            held.closed, held.how = ask.closed, ask.how
    if other.live is True or keep.live is True:
        keep.live = True
    elif other.live is None:
        keep.live = None
    if keep.ended is not None and (other.ended is None or other.ended > keep.ended):
        keep.ended = other.ended


def fold_sessions(events: list[dict]) -> dict[str, Session]:
    sessions: dict[str, Session] = {}
    for line in sorted(events, key=lambda e: (parse(e["ts"]), e["type"] != "session.start", e["id"])):
        session = sessions.get(line["sid"])
        if session is None:
            session = sessions[line["sid"]] = Session(line["sid"], line["host"])
        when = parse(line["ts"])
        session.times.append(line["ts"])
        kind = line["type"]
        if kind in ("session.start", "session.update"):
            session.fields.update({k: v for k, v in line.items()
                                   if k not in ("schema", "id", "ts", "host", "src", "sid", "type")})
            if kind == "session.start":
                session.ended = None          # a resumed sid gets a fresh start line
        elif kind == "session.end":
            session.ended = when
        elif kind == "beat":
            t0, t1 = _parse_or_none(line.get("t0")), _parse_or_none(line.get("t1"))
            if t0 and t1:
                session.beats.append((t0, t1))
        elif kind == "turn.start":
            session.turns.append((when, 0, line))
        elif kind == "turn.end":
            session.turns.append((when, 1, line))
        elif kind == "ask.open":
            session.asks[line["ask"]] = Ask(line["ask"], when, line.get("kind") or "other", line.get("label") or "",
                                            line.get("text"))
        elif kind == "ask.close":
            ask = session.asks.get(line["ask"])
            if ask is not None and ask.closed is None:
                ask.closed, ask.how = when, line.get("how")
        elif kind == "bind":
            session.binds.append(Bind(line.get("track"), line.get("by") or "agent", line["ts"]))
    return sessions


# ---------------------------------------------------------------- notes and producer folders


@dataclass
class Track:
    id: str
    space: str
    data: dict
    owner: str                      # "self" or the writer host id: where the note was read from (refs)
    parent: str | None = None
    depth: int = 0
    sessions: list[Session] = field(default_factory=list)
    folders: list[dict] = field(default_factory=list)
    #: producers/spec-<slug>/ (contract C), each machine's copy; ``spec_extra`` the ones vibe-kpi does not list
    spec_folders: list[dict] = field(default_factory=list)
    spec_extra: list[dict] = field(default_factory=list)
    #: session rows folded into another as copies (a fork's or a moved session's subagents: K-06)
    copies: int = 0
    problems: list[dict[str, str]] = field(default_factory=list)


def _jsonl(path: Path) -> list[dict]:
    """A producer file's lines. WHY through filecache (2026-11-13): every state pass re-parsed every producer's whole
    series (11 MB for one of them), ~15 % of a pass; now a file is parsed once per change. A fresh list, shared lines."""

    if not path.is_file():
        return []
    return list(filecache.parsed(path, _jsonl_lines))


def _jsonl_lines(data: bytes) -> list[dict]:
    # WHY the newline translation: this was read_text(), whose universal newlines turn \r\n and \r into \n
    text = data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    bodies = text.split("\n")
    if bodies and bodies[-1].strip():
        bodies = bodies[:-1]                  # torn last line: skipped, as every reader does
    out = []
    for body in bodies:
        try:
            line = json.loads(body) if body.strip() else None
        except ValueError:
            continue
        if isinstance(line, dict):
            out.append(filecache.shared_keys(line))
    return out


def _json_doc(data: bytes) -> Any:
    return filecache.shared_keys(json.loads(data.decode("utf-8")))


def _features_without_tests(path: Path) -> int | None:
    """From a spec folder's ``tree.json`` (``vt-spec-tree/1``): how many features no test links (the Spec tab's "No
    tests"); None when the tree can't be read."""

    try:
        tree = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    counts = tree.get("counts") if isinstance(tree, dict) else None
    if isinstance(counts, dict) and isinstance(counts.get("features"), int) \
            and isinstance(counts.get("features_with_checks"), int):
        return max(0, counts["features"] - counts["features_with_checks"])
    found: dict[str, int] = {}
    todo = [tree.get("root")] if isinstance(tree, dict) else []
    while todo:
        node = todo.pop()
        if isinstance(node, dict):
            if node.get("kind") == "feature" and isinstance(node.get("id"), str):
                found[node["id"]] = int(node.get("total") or 0)
            todo.extend(node.get("children") or [])
    return sum(1 for total in found.values() if total == 0) if found else None


def _times_ok(lines: Iterable[dict], key: str = "t") -> list[dict]:
    return [line for line in lines if _parse_or_none(line.get(key)) is not None]


def read_folder(path: Path, label: str, refs: dict[str, str] | None, local_only: bool) -> dict:
    catalog = None
    if (path / "kpi_catalog.json").is_file():
        try:
            catalog = filecache.parsed(path / "kpi_catalog.json", _json_doc)
        except (OSError, ValueError):
            catalog = None
    raw = _times_ok(_jsonl(path / "kpi_series.jsonl"))
    # WHY the raw series kept beside the settled one (PEP 0016 §4): a stale issue reads a producer's write history,
    # and settling drops every running line but the last, which would read a producer written each 15 min as daily
    return {"ref": label, "path": path, "catalog": catalog if isinstance(catalog, dict) else None,
            "series": rules.settle(raw), "series_raw": raw, "runs": _times_ok(_jsonl(path / "runs_table.jsonl")),
            "needs": [n for n in _times_ok(_jsonl(path / "needs.jsonl")) if isinstance(n.get("id"), str)],
            "issues": issues.lines_of(_jsonl(path / issues.ISSUES_FILE), _jsonl(path / issues.BUGS_FILE)),
            # PEP 0019: candidates a producer measured (a rig, a search run elsewhere), vt-iteration/1
            "iterations": _jsonl(path / iterations.ITERATIONS_FILE),
            "refs": refs or {}, "local_only": local_only}


# ---------------------------------------------------------------- the fold


class State:
    """One pass: ``State(ctx).compute()`` -> ``{"bundle", "state", "tracks": {id: doc}}``."""

    def __init__(self, ctx: Context) -> None:
        self.ctx = ctx
        self.now = ctx.now.astimezone(UTC)
        self.reader = Reader(ctx)
        self.problems: list[dict[str, str]] = list(ctx.problems)
        self.tracks: dict[str, Track] = {}
        self.spaces = {space.name: space for space in ctx.spaces}
        self._points: dict[int, dict[str, list[dict]]] = {}
        self._fresh: dict[int, dict | None] = {}              # id(folder) -> its freshness, once per pass
        self._by_kpi: dict[int, dict[str, list[dict]]] = {}   # id(folder) -> its series by KPI, once per pass
        #: the host-local roots the notes declare, by key (contract B): {key: {path, kind, tracks}}
        self.roots: dict[str, dict[str, Any]] = {}
        #: worked_daily's calendar days (contract E): Context.tz, UTC when this host does not know the zone
        self.zone = zone(ctx.tz) or UTC
        self.tz = ctx.tz if zone(ctx.tz) is not None else "UTC"
        #: PEP 0019's blocks by track (spec items, their score, iterations), computed once per pass in compute()
        self.blackbox: dict[str, dict[str, Any]] = {}

    # -- inputs
    def read_notes(self) -> None:
        for space in self.ctx.spaces:
            writer = space.writer or self.ctx.host
            own = writer == self.ctx.host
            folder = space.path / "tracks" if own else space.path / "hosts" / str(writer) / "tracks"
            owner = "self" if own else str(writer)
            if not own and (space.path / "tracks").is_dir() and any((space.path / "tracks").glob("*.md")):
                self.problems.append({"where": f"{space.name}/tracks", "what": f"notes at this machine's root, but "
                                      f"the writer of {space.name} is {writer}: ignored (use vt new or vt set)"})
            for peer in sorted((space.path / "hosts").glob("*")) if (space.path / "hosts").is_dir() else []:
                if peer.name != writer and (peer / "tracks").is_dir() and any((peer / "tracks").glob("*.md")):
                    self.problems.append({"where": f"{space.name}/hosts/{peer.name}/tracks", "what":
                                          f"notes from {peer.name}, which is not the writer of {space.name}: ignored"})
            for path in sorted(folder.glob("*.md")) if folder.is_dir() else []:
                where = f"{space.name}/tracks/{path.name}"
                data, why = front_matter(path.read_text(encoding="utf-8"))
                if data is None:
                    self.problems.append({"where": where, "what": why})
                    continue
                if data.get("vibe-track") != 1:
                    self.problems.append({"where": where, "what": "not a vt-track/1 note (vibe-track: 1); skipped"})
                    continue
                tid = data.get("vibe-id")
                if tid != path.stem or not isinstance(data.get("vibe-title"), str):
                    self.problems.append({"where": where, "what": "vibe-id must equal the file name and vibe-title "
                                          "must be set; skipped"})
                    continue
                if tid in self.tracks:
                    self.problems.append({"where": where, "track": tid, "what": f"id {tid} is also in space "
                                          f"{self.tracks[tid].space}: ids are unique across spaces; skipped"})
                    continue
                track = Track(tid, space.name, data, owner)
                for invalid in schema.validator("vt-track-1", "read").errors(data):
                    track.problems.append({"where": f"tracks/{tid}.md", "what": f"{invalid.path or 'note'}: {invalid.message}"})
                unknown = sorted(k for k in data if k.startswith("vibe-")
                                 and k not in schema.load("vt-track-1")["properties"])
                if unknown:
                    track.problems.append({"where": f"tracks/{tid}.md", "what": f"unknown keys {unknown} (a newer vt?): "
                                           "ignored"})
                self.tracks[tid] = track

    def check_tree(self) -> None:
        for track in self.tracks.values():
            parent = track.data.get("vibe-parent")
            if parent is None:
                parent = self.legacy_parent(track)
            elif "vibe-project" in track.data:
                track.problems.append({"where": f"tracks/{track.id}.md", "what": f"vibe-project "
                                       f"{track.data['vibe-project']!r} is deprecated and ignored: vibe-parent {parent} "
                                       "says where this track sits"})
            if parent is None:
                continue
            if parent not in self.tracks or self.tracks[parent].space != track.space:
                track.problems.append({"where": f"tracks/{track.id}.md", "what": f"vibe-parent {parent!r} is no track "
                                       f"in space {track.space}; shown at top level"})
                continue
            track.parent = parent
        for track in self.tracks.values():
            seen, cursor = [track.id], track.parent
            while cursor is not None:
                if cursor in seen:
                    track.problems.append({"where": f"tracks/{track.id}.md", "what": "vibe-parent makes a cycle; shown "
                                           "at top level"})
                    track.parent = None
                    break
                seen.append(cursor)
                cursor = self.tracks[cursor].parent
        for track in self.tracks.values():
            track.depth = len(self.ancestors(track.id))

    def legacy_parent(self, track: Track) -> str | None:
        """The parent a deprecated ``vibe-project`` names (vt-track-1), for a note with no ``vibe-parent``: the track in
        this space whose id or title it is (check.legacy_parent, the rule vt check warns with). Said in the track's
        problems either way.

        WHY (Zach, Oct 25: "lets just have one concept. that of a track. tracks can have children tracks. that is all
        that is needed to know"; PEP 0011 §14): there is no project any more, only a track and its sub-tracks, so an
        old note's project is read as the track it sits under, and it still loads."""

        if "vibe-project" not in track.data:
            return None
        titles = {t.id: t.data.get("vibe-title") for t in self.tracks.values() if t.space == track.space}
        found, why = legacy_parent(track.data["vibe-project"], track.id, titles)
        track.problems.append({"where": f"tracks/{track.id}.md", "what": why})
        return found

    def ancestors(self, tid: str) -> list[str]:
        out, cursor = [], self.tracks[tid].parent
        while cursor is not None and cursor not in out:
            out.append(cursor)
            cursor = self.tracks[cursor].parent
        return out

    def top(self, tid: str) -> str:
        chain = self.ancestors(tid)
        return chain[-1] if chain else tid

    def children(self, tid: str) -> list[str]:
        return sorted((t.id for t in self.tracks.values() if t.parent == tid), key=self.priority_key)

    def descendants(self, tid: str) -> list[str]:
        out, todo = [], self.children(tid)
        while todo:
            child = todo.pop(0)
            out.append(child)
            todo.extend(self.children(child))
        return out

    def priority_key(self, tid: str) -> tuple:
        priority = self.tracks[tid].data.get("vibe-priority")
        return (priority if isinstance(priority, int) and not isinstance(priority, bool) else 99, tid)

    def folders_of(self, track: Track) -> list[dict]:
        """The note's ``vibe-kpi`` folders. A space path is read from every machine that holds it, the writer host's
        copy first (PEP 0011 §2.2); ``{local}`` and ``{repo, path}`` resolve on this host only."""

        raw = track.data.get("vibe-kpi")
        refs = raw if isinstance(raw, list) else [raw] if raw is not None else []
        out = []
        for entry in refs:
            if isinstance(entry, str):
                holders = self.holders(track.space, entry)
                if not holders:
                    track.problems.append({"where": f"tracks/{track.id}.md", "what": f"vibe-kpi {entry}: no such folder "
                                           "in the space yet"})
                for owner, path in holders:
                    out.append({**read_folder(path, entry, self._refs(track.space, owner, entry, path), False),
                                "owner": owner})
            elif isinstance(entry, dict) and isinstance(entry.get("local") or entry.get("repo"), str):
                path = self.local_root(track, entry, "dir", "vibe-kpi")
                if path is not None:
                    label = entry["local"] if isinstance(entry.get("local"), str) else f"{entry['repo']}/{entry.get('path')}"
                    out.append(read_folder(path, label, self._local_refs(path), True))
        return out

    def holders(self, space_name: str, rel: str) -> list[tuple[str, Path]]:
        """Every machine's copy of the space folder ``rel``: (``self`` or the peer's id, path), the writer host's
        copy first (PEP 0011 §2.2)."""

        space = self.spaces[space_name]
        holders = [("self", space.path / rel)] if (space.path / rel).is_dir() else []
        hosts = space.path / "hosts"
        for peer in sorted(hosts.glob("*")) if hosts.is_dir() else []:
            if (peer / rel).is_dir():
                holders.append((peer.name, peer / rel))
        writer = space.writer if space.writer != self.ctx.host else "self"
        holders.sort(key=lambda pair: pair[0] != writer)
        return holders

    def spec_folders_of(self, track: Track) -> list[dict]:
        """``producers/spec-<slug>/`` for a note that declares vibe-spec (contract C): ``slug`` is ``vibe-spec.slug``
        lowercased, else the track id. Each machine's copy, the writer's first; a folder the note also lists in
        vibe-kpi is the one already read, never read twice."""

        spec = track.data.get("vibe-spec")
        if not isinstance(spec, dict):
            return []
        slug = spec.get("slug").lower() if isinstance(spec.get("slug"), str) and spec.get("slug") else track.id
        rel = f"producers/spec-{slug}"
        listed = [f for f in track.folders if f["ref"] == rel]
        if listed:
            return listed
        return [{**read_folder(path, rel, self._refs(track.space, owner, rel, path), False), "owner": owner}
                for owner, path in self.holders(track.space, rel)]

    def spec_of(self, track: Track) -> dict | None:
        """The spec block (PEP 0011 contract C). Counted numbers come only from each suite's latest RELEASE run (a
        clean run on the declared branch, ``facets.channel == release``); with none they are null, "not measured",
        never 0. Lane runs are shown apart and never counted. Null only when the note declares no vibe-spec."""

        spec = track.data.get("vibe-spec")
        if not isinstance(spec, dict):
            return None
        folders = track.spec_folders          # read once per pass (compute)
        runs = [(folder, run) for folder in folders for run in folder["runs"]
                if isinstance(run.get("facets"), dict) and isinstance(run.get("metrics"), dict)]

        def latest_per_suite(pairs):
            latest: dict[str, tuple[dict, dict]] = {}
            for folder, run in sorted(pairs, key=lambda pair: parse(pair[1]["t"])):
                latest[str(run["facets"].get("suite"))] = (folder, run)
            return list(latest.values())

        def summed(pairs) -> dict[str, Any]:
            newest = max(pairs, key=lambda pair: parse(pair[1]["t"]))[1]
            total = lambda key: sum(int(r["metrics"].get(key) or 0) for _f, r in pairs)  # noqa: E731
            return {"pass": total("passed"), "fail": total("failed"), "notrun": total("skipped"),
                    "sha": newest["facets"].get("sha"), "t": rules.as_written(newest["t"])}

        # WHY the declared suites only (round 3, vibetracks): after clank left the note, its last lane run still summed
        # into the lane line ("1563 pass" over a tree of 1524 of 1527); the runner and the tree read the note's suites
        declared = set(spec["suites"]) if isinstance(spec.get("suites"), dict) else set()
        runs = [(folder, run) for folder, run in runs if str(run["facets"].get("suite")) in declared]
        release = [(f, r) for f, r in runs if r["facets"].get("channel") == "release"]
        lane = [(f, r) for f, r in runs if r["facets"].get("channel") != "release"]
        newest_release = max((parse(r["t"]) for _f, r in release), default=None)
        out: dict[str, Any] = {"pass": None, "fail": None, "notrun": None, "notests": None, "sha": None,
                               "branch": spec.get("branch") if isinstance(spec.get("branch"), str) else None, "t": None,
                               "lane_runs": sum(1 for _f, r in lane if newest_release is None
                                                or parse(r["t"]) > newest_release),
                               "lane": summed(latest_per_suite(lane)) if lane else None}
        if release:
            latest = latest_per_suite(release)
            out.update(summed(latest))
            out["failing"] = self.failing_tests(latest)
        tree = next(((f, f["path"] / "tree.json") for f in folders if (f["path"] / "tree.json").is_file()), None)
        if tree is not None:
            out["notests"] = _features_without_tests(tree[1])
            out["tree"] = f"f/{track.space}/{tree[0].get('owner', 'self')}/{tree[0]['ref']}/tree.json"
        # PEP 0012 §3: the test history is a ref like the tree; the History view reads the grid, never a copy of it
        grid = next((f for f in folders if (f["path"] / HISTORY_GRID).is_file()), None)
        if grid is not None:
            out["history"] = f"f/{track.space}/{grid.get('owner', 'self')}/{grid['ref']}/{HISTORY_GRID}"
        return out

    def ledger_of(self, track: Track) -> list[dict]:
        """The commit ledger (PEP 0012 §3): one block per repo the track's children name in ``vibe-spec``, each the
        union of those children's history grids by sha. Empty when no child declares vibe-spec."""

        members: dict[str, list[tuple]] = {}
        for cid in self.children(track.id):
            child = self.tracks[cid]
            spec = child.data.get("vibe-spec")
            if not isinstance(spec, dict) or not isinstance(spec.get("repo"), str):
                continue
            grid = next((g for g in (_history_grid(f["path"] / HISTORY_GRID) for f in child.spec_folders) if g), None)
            suites = spec.get("suites") if isinstance(spec.get("suites"), dict) else {}
            titles = {s: v["title"] if isinstance(v, dict) and isinstance(v.get("title"), str) else s
                      for s, v in suites.items()}
            members.setdefault(spec["repo"], []).append((cid, titles, spec.get("branch"), grid))
        return [ledger(repo, rows) for repo, rows in sorted(members.items())]

    @staticmethod
    def failing_tests(latest: list[tuple[dict, dict]]) -> list[dict]:
        """The tests that failed in the latest release runs (``success: false`` in each run's item file), at most 20."""

        out: list[dict] = []
        for folder, run in latest:
            rel = (run.get("items") or {}).get("path") if isinstance(run.get("items"), dict) else None
            if not isinstance(rel, str) or rel.startswith(("/", "~")) or ".." in Path(rel).parts:
                continue
            for item in _jsonl(folder["path"] / rel):
                if item.get("success") is False and isinstance(item.get("item_id"), str):
                    purposes = item.get("purposes") if isinstance(item.get("purposes"), dict) else {}
                    purpose = next((p for p in purposes.values() if isinstance(p, str) and p), None)
                    out.append({"id": item["item_id"], "title": item.get("title") if isinstance(item.get("title"), str)
                                else None, "purpose": purpose})
                    if len(out) >= 20:
                        return out
        return out

    def history_of(self, track: Track) -> list[dict] | None:
        """The decision records of the note's ``vibe-history`` folders (docs/peps/0022), as ``core.decisions`` reads them; None
        when the note declares none. Each folder is a ``{repo, path}`` DIR root, registered as servable, so a row's
        ``url`` is its file's ``f/local/<key>/<name>``. A repo or folder missing on this host is a problem line and no
        rows; an id a second folder repeats keeps the first folder's row."""

        raw = track.data.get("vibe-history")
        if raw is None:
            return None
        out: list[dict] = []
        for entry in raw if isinstance(raw, list) else [raw]:
            if not (isinstance(entry, dict) and isinstance(entry.get("repo"), str)):
                continue
            path = self.local_root(track, entry, "dir", "vibe-history")
            if path is None:
                continue
            # WHY the {repo, path} label as the source, never the realpath: no ref or field of a bundle holds an
            # absolute path (contract B); the url is the servable ref
            label = f"{entry['repo']}/{entry.get('path') or ''}".rstrip("/")
            key = local_key(path)
            seen = {row["id"] for row in out}
            for row in read_records(path, track.id, source_prefix=label):
                if row["id"] in seen:
                    track.problems.append({"where": f"tracks/{track.id}.md", "what": f"vibe-history {label}: "
                                           f"{row['ref']} is also in an earlier folder; the first one is shown"})
                    continue
                out.append({**row, "url": f"f/local/{key}/{Path(row['source']).name}"})
        return out

    def folders_of_local(self, track: Track) -> list[Path]:
        """The note's host-local ``vibe-kpi`` folders (DIR roots), registered, without reading them."""

        raw = track.data.get("vibe-kpi")
        entries = raw if isinstance(raw, list) else [raw] if raw is not None else []
        return [path for entry in entries if isinstance(entry, dict) and isinstance(entry.get("local") or entry.get("repo"), str)
                for path in [self.local_root(track, entry, "dir", "vibe-kpi")] if path is not None]

    def _refs(self, space: str, owner: str, rel: str, path: Path) -> dict[str, str]:
        out = {}
        for key, name in (("catalog", "kpi_catalog.json"), ("series", "kpi_series.jsonl"), ("runs", "runs_table.jsonl"),
                          ("needs", "needs.jsonl")):
            if (path / name).is_file():
                out[key] = f"f/{space}/{owner}/{rel}/{name}"
        return out

    # -- host-local roots (PEP 0011 contract B)
    def local_root(self, track: Track, value: dict, kind: str, what: str) -> Path | None:
        """A ``{local}`` or ``{repo, path}`` value the note declares as a root of ``kind`` ('dir' or 'file'): this
        host's realpath, registered as servable, or None with a problem line when it isn't on this host. ``{repo,
        path}`` resolves only through config.toml ``[repos]``, never from where the note sits."""

        where = f"tracks/{track.id}.md"
        if isinstance(value.get("local"), str):
            raw, label = Path(os.path.expanduser(value["local"])), value["local"]
        else:
            checkout = self.ctx.repos.get(str(value.get("repo")))
            label = f"{value.get('repo')}/{value.get('path') or ''}"
            if checkout is None:
                track.problems.append({"where": where, "what": f"{what} {value.get('repo')} is not checked out on this "
                                       "host ([repos] in config.toml)"})
                return None
            raw = Path(checkout) / str(value.get("path") or "")
        real = Path(os.path.realpath(raw))
        if not (real.is_dir() if kind == "dir" else real.is_file()):
            track.problems.append({"where": where, "what": f"{what} {label} is not on this host "
                                   f"(no {'folder' if kind == 'dir' else 'file'} there)"})
            return None
        self._register(real, kind, track)
        return real

    def _register(self, real: Path, kind: str, track: Track) -> str:
        key = local_key(real)
        held = self.roots.setdefault(key, {"path": real, "kind": kind, "tracks": []})
        if track.id not in held["tracks"]:
            held["tracks"].append(track.id)
        return key

    def _local_refs(self, path: Path) -> dict[str, str]:
        # WHY f/local/<key>/<name> (contract B): a host-local folder is served by this host's vt serve only, by a key
        # of its realpath, so no ref ever holds an absolute path, a drive letter or '~', and an export drops them.
        base = f"f/local/{local_key(path)}"
        return {key: f"{base}/{name}" for key, name in (("catalog", "kpi_catalog.json"), ("series", "kpi_series.jsonl"),
                                                        ("runs", "runs_table.jsonl"), ("needs", "needs.jsonl"))
                if (path / name).is_file()}

    def ref(self, track: Track, path: Any) -> str | None:
        """A bundle-relative ref to a space file (PEP 0011 §2.6): ``f/<space>/<self|writer>/<path>``. A ``{local}`` or
        ``{repo, path}`` value is not a root the note declares here (a claim's file): no ref."""

        if isinstance(path, str):
            return f"f/{track.space}/{track.owner}/{path}"
        return None

    def file_ref(self, track: Track, value: Any, what: str) -> str | None:
        """vibe-readme or a vibe-tabs path: a space path, or a ``{local}`` / ``{repo, path}`` FILE root, ``f/local/<key>``
        (contract B), on this host only."""

        if isinstance(value, dict) and isinstance(value.get("local") or value.get("repo"), str):
            real = self.local_root(track, value, "file", what)
            return f"f/local/{local_key(real)}" if real is not None else None
        return self.ref(track, value)

    def report_refs(self, track: Track, pattern: Any) -> list[str]:
        """One vibe-reports entry: a space glob; or a ``{local}`` / ``{repo, path}`` glob whose every matched file is a
        FILE root (the glob itself is never served)."""

        if isinstance(pattern, str):
            root = self.spaces[track.space].path
            root = root if track.owner == "self" else root / "hosts" / track.owner
            return [self.ref(track, p.relative_to(root).as_posix()) for p in sorted(root.glob(pattern))]
        if not isinstance(pattern, dict):
            return []
        if isinstance(pattern.get("local"), str):
            hits = sorted(glob.glob(os.path.expanduser(pattern["local"])))
        elif isinstance(pattern.get("repo"), str) and pattern["repo"] in self.ctx.repos:
            hits = sorted(glob.glob(os.path.join(self.ctx.repos[pattern["repo"]], str(pattern.get("path") or ""))))
        else:
            if isinstance(pattern.get("repo"), str):
                track.problems.append({"where": f"tracks/{track.id}.md", "what": f"vibe-reports {pattern['repo']} is "
                                       "not checked out on this host ([repos] in config.toml)"})
            return []
        out = []
        for hit in hits:
            real = Path(os.path.realpath(hit))
            if real.is_file():
                out.append(f"f/local/{self._register(real, 'file', track)}")
        return out

    # -- joins
    def join_sessions(self, sessions: dict[str, Session], shown: set[str], *,
                      extra_rules: Iterable[SessionRules] = ()) -> int:
        """Joins every session (an old ``prev`` or parent still lends its bind or track), lists only ``shown`` ones and
        returns how many of those joined no track ("Other sessions": a count only)."""

        rule_set = [parse_rules(t.id, t.data.get("vibe-sessions"), t.depth) for t in self.tracks.values()]
        rule_set.extend(extra_rules)
        known = set(self.tracks)

        def depth(session: Session) -> int:
            """Parents are joined before their children (a subagent reads its parent's track)."""
            n, cursor, seen = 0, session.parent, {session.sid}
            while cursor and cursor not in seen:
                seen.add(cursor)
                n, cursor = n + 1, sessions[cursor].parent if cursor in sessions else None
            return n

        other: set[str] = set()
        for session in sorted(sessions.values(), key=lambda s: (depth(s), s.sid)):
            binds = list(session.binds)
            cursor, seen = session.get("prev"), {session.sid}
            while cursor in sessions and cursor not in seen:      # binds carry over a clear (PEP 0011 §2.3, prev)
                seen.add(cursor)
                binds += sessions[cursor].binds
                cursor = sessions[cursor].get("prev")
            parent = session.parent
            parent_pair = (parent, sessions[parent].track if parent in sessions else None) if parent else None
            repo = (session.get("repo") or {}).get("id") if isinstance(session.get("repo"), dict) else None
            track, join = match(rule_set, branch=session.get("branch"), cwd=session.get("cwd"),
                                title=session.get("title"), repo=repo, binds=binds, parent=parent_pair,
                                hint=session.get("track_hint"), known=known)
            session.track, session.join = track, {"by": join["by"], "rule": join["value"]}
            if session.sid not in shown:
                continue
            if track is None:
                # WHY a subagent is never "other" (found on a Mac, 2026-10-25: 837 = 17 interactive + 827 subagent
                # sids): it is part of its parent's work, and a parent that joins nothing is the one session counted
                if not is_subagent(session):
                    other.add(session.sid)
            else:
                self.tracks[track].sessions.append(session)
        return len(other)

    # -- forks and moved copies (polish round K-06)
    def fold_copies(self, track: Track) -> None:
        """A forked or account-moved session copies its transcript, so the copy repeats its subagents (same agent id
        under the copy's sid), its asks (same ask id) and its beats (same t0 and t1). Each counts once:

        - the same subagent under two parents is one row, the earliest (first event, then sid); the rest are folded
          into it (``copies``: their sids, their beats and asks merged), so worked time and the session count say it
          once;
        - two top-level sessions that share a subagent or an ask are copies: the later one is ``copy_of`` the
          earlier, and its own worked time counts only the beats the earlier one does not have;
        - an ask they share is one ask, closed when either copy closed it, shown on the copy that is most alive.

        WHY (polish round K-06): a track listed each of its subagents about three times over (once per fork of the
        parent), two rows showed the same hours of work, and an account move listed every subagent twice. A track's own
        worked time was already a union of beat times, so it never counted the copies twice."""

        sessions = track.sessions
        rank = {s.sid: (min((parse(t) for t in s.times), default=datetime.max.replace(tzinfo=UTC)), s.sid)
                for s in sessions}
        groups: dict[str, list[Session]] = {}
        for session in sessions:
            key = subagent_key(session)
            if key:
                groups.setdefault(key, []).append(session)
        folded: set[str] = set()
        links: list[tuple[str, str]] = []
        for group in groups.values():
            if len(group) < 2:
                continue
            group.sort(key=lambda s: rank[s.sid])
            keep = group[0]
            for other in group[1:]:
                merge_copy(keep, other)
                folded.add(other.sid)
                if keep.parent and other.parent and keep.parent != other.parent:
                    links.append((keep.parent, other.parent))
            keep.copies = sorted(o.sid for o in group[1:])
        rows = [s for s in sessions if s.sid not in folded]
        holders: dict[tuple[str, str], list[Session]] = {}
        for session in rows:
            for ask_id in session.asks:
                holders.setdefault((session.agent, ask_id), []).append(session)
        alive = {True: 0, None: 1, False: 2}
        for (_agent, ask_id), mine in holders.items():
            if len(mine) < 2:
                continue
            best = min(mine, key=lambda s: (alive[s.live], rank[s.sid]))
            ask = best.asks[ask_id]
            closes = [s.asks[ask_id] for s in mine if s.asks[ask_id].closed is not None]
            if ask.closed is None and closes:
                first = min(closes, key=lambda a: a.closed)
                ask.closed, ask.how = first.closed, first.how
            for session in mine:
                if session is not best:
                    del session.asks[ask_id]
            ordered = sorted(mine, key=lambda s: rank[s.sid])
            links += [(ordered[0].sid, s.sid) for s in ordered[1:]]
        by_sid = {s.sid: s for s in rows}
        root: dict[str, str] = {}

        def find(sid: str) -> str:
            while root.get(sid, sid) != sid:
                sid = root[sid]
            return sid

        for a, b in links:
            if a in by_sid and b in by_sid:
                ra, rb = find(a), find(b)
                if ra != rb:
                    root[max(ra, rb, key=lambda s: rank[s])] = min(ra, rb, key=lambda s: rank[s])
        family: dict[str, list[Session]] = {}
        for sid in by_sid:
            family.setdefault(find(sid), []).append(by_sid[sid])
        for members in family.values():
            members.sort(key=lambda s: rank[s.sid])
            seen = set(members[0].beats)
            for later in members[1:]:
                later.copy_of = members[0].sid
                later.shared = {beat for beat in later.beats if beat in seen}
                seen |= set(later.beats)
        track.sessions = rows
        track.copies = len(folded)

    # -- per-session rules
    def acked(self, kind: str, *key: str) -> bool:
        return key in self.acks.get(kind, set())

    def open_asks(self, session: Session) -> list[Ask]:
        """Asks of the last 7 days that are neither closed nor acked. A session that is no longer live (False, not
        null) closes its permission, plan, input or auth asks as gone; only a question stays (PEP 0011 §2.6)."""

        out = []
        for ask in session.asks.values():
            if ask.closed is not None or self.now - ask.at > WEEK or self.acked("ask", session.sid, ask.id):
                continue
            if session.live is False and ask.kind != "question":
                continue                      # closed as gone: nobody can answer it (GONE_KINDS, and "other")
            out.append(ask)
        return out

    def busy(self, session: Session) -> bool:
        """A live session in an open turn."""

        return session.live is True and session.open_turn

    def session_word(self, session: Session) -> str:
        if self.open_asks(session):
            return "needs_you"
        if session.live is False:
            return "ended"
        if session.live is None:
            return "unknown"
        last = session.last_activity
        error = session.error
        if error and (last is None or last <= error[0]):
            return "error"
        if self.busy(session) or (last is not None and self.now - last <= timedelta(seconds=rules.GAP_S)):
            return "working"
        return "idle"

    @staticmethod
    def parent_sid(session: Session) -> str | None:
        """The session's parent (a subagent's orchestrator, or a run launched from another agent), when it names one
        as a session id (contract F: the Agents tab folds subagents under it)."""

        parent = session.parent
        return parent if isinstance(parent, str) and len(parent) <= 200 and SID.match(parent) else None

    def worked(self, sessions: Iterable[Session], since: datetime, until: datetime | None = None) -> int:
        """Worked time: the 15-minute gap rule over the union of the sessions' work (an error-only session adds none:
        :attr:`Session.error_only`)."""

        return rules.worked_seconds([t for s in sessions for t in s.work], since, until or self.now)

    def days(self) -> list[tuple[str, datetime, datetime]]:
        """The 7 calendar days in Context.tz, today included, oldest first: (date, start, end) in UTC, today's end
        clipped at now. Each day runs from its local midnight to the next (23 or 25 h on a clock change)."""

        today = self.now.astimezone(self.zone).date()
        out = []
        for back in range(rules.WINDOW_D - 1, -1, -1):
            day = today - timedelta(days=back)
            start = datetime.combine(day, time(0), tzinfo=self.zone).astimezone(UTC)
            end = datetime.combine(day + timedelta(days=1), time(0), tzinfo=self.zone).astimezone(UTC)
            out.append((day.isoformat(), start, min(end, self.now)))
        return out

    def week(self, times: list[datetime]) -> int:
        """Worked time over :meth:`days`: the sum of the days ``worked_daily`` lists.

        WHY one window (polish round K-11): worked_s_7d was a rolling 168 h while worked_daily was 7 calendar days, so
        a track read hours of work in 7 d over a day strip of dashes (the work was on the eighth day back). Both are now
        the 7 calendar days in generated_on.tz, today included, so the week is the sum of its days."""

        return sum(rules.worked_seconds(times, start, end) for _day, start, end in self.days())

    def live_unknown(self, sessions: Iterable[Session]) -> list[str]:
        """Why these sessions' machines, and this one, cannot say what is running (K-07): a live file past its ttl
        or missing, an adapter missing from a fresh one, or one that does not see every session. A session its
        adapter lists ``unsure`` (no process proof, a fresh file) is that session's unknown, not its machine's.

        WHY this machine always: with this host's live file past its ttl, a track with no session in 7 d still read
        "0 live", though a session started here since the last ingest would be unseen."""

        reasons: set[str] = set()
        here = self.ctx.host
        if here is not None and self.reader.ingested:
            live = self.reader.lives.get(here)
            if live is None:
                reasons.add(f"no live file from {self.host_name(here)}")
            elif parse(live["ts"]) + timedelta(seconds=live["ttl_s"]) < self.now:
                reasons.add(f"the live file of {self.host_name(here)} is from {rules.fmt_at(parse(live['ts']))}, past "
                            f"its ttl {live['ttl_s']:g} s")
        for session in sessions:
            if session.live is not None:
                continue
            live = self.reader.lives.get(session.host)
            name = self.host_name(session.host)
            agent = session.sid.split(":", 1)[0]
            if live is None:
                reasons.add(f"no live file from {name}")
                continue
            if parse(live["ts"]) + timedelta(seconds=live["ttl_s"]) < self.now:
                reasons.add(f"the live file of {name} is from {rules.fmt_at(parse(live['ts']))}, past its ttl "
                            f"{live['ttl_s']:g} s")
                continue
            adapter = next((a for a in live.get("adapters") or [] if a.get("name") == agent), None)
            if adapter is None:
                reasons.add(f"{agent} is not in the live file of {name}")
            elif session.sid not in (adapter.get("unsure") or []) and not adapter.get("sees_all"):
                reasons.add(f"{agent} on {name} does not see every session")
        return sorted(reasons)

    # -- the state word (derive.track_state's order, with paused)
    def state_word(self, track: Track, needs: list[dict]) -> dict[str, str]:
        data, now = track.data, self.now
        stall = data.get("vibe-stall-hours", DEFAULT_STALL_HOURS)

        def out(word: str, rule: str, why: str) -> dict[str, str]:
            return {"word": word, "label": LABELS[word], "rule": rule, "why": why}

        status = data.get("vibe-status")
        if status in PERSON_VERDICTS:
            return out(status, "person", f"marked {status} in the note (vibe-status)")
        reasons, names = [], []
        waiting_live = [(s, a) for s in track.sessions for a in self.open_asks(s) if a.kind != "question" and s.live is True]
        if waiting_live:
            detail = ", ".join(sorted({a.label for _s, a in waiting_live}))
            count = len({s.sid for s, _a in waiting_live})
            reasons.append(f"{count} live session{'s' if count > 1 else ''} waiting ({detail})")
            names.append("waiting")
        questions = [a for s in track.sessions for a in self.open_asks(s) if a.kind == "question"]
        if questions:
            newest = max(questions, key=lambda a: a.at)
            more = len(questions) - 1
            text = f"“{newest.text}”" if newest.text else f"({newest.label})"
            reasons.append(f"unanswered question {text} (asked at {rules.fmt_at(newest.at)})"
                           + (f" and {more} more" if more else ""))
            names.append("open_question")
        counts = self.need_counts(track, needs)
        if counts["waiting_on_you"]:
            where = ", ".join(f["ref"] for f in track.folders if f["needs"]) or "the core"
            reasons.append(f"{counts['waiting_on_you']} need{'s' if counts['waiting_on_you'] > 1 else ''} waiting on "
                           f"you ({counts['blocking']} blocking) in {where}")
            names.append("needs")
        if reasons:
            return out("needs_you", "+".join(names), " · ".join(reasons))
        errored = [s for s in track.sessions if s.error]
        last = self.last_activity(track)
        if errored:
            session = max(errored, key=lambda s: s.error[0])
            when, kind, resets = session.error
            if last is None or last <= when:
                why = f"last agent entry is an error at {rules.fmt_at(when)} · " \
                      f"{ERROR_WORDS.get(kind, kind.replace('_', ' '))}"
                if resets is not None:
                    why += (f" · resets at {rules.fmt_at(resets)}" if resets > now
                            else " · its reset has passed; not resumed since")
                return out("error", "error_entry", why)
        broken = self.not_reporting(track)
        if broken:
            return out("error", "not_reporting", broken)
        # WHY the live note (polish round K-07): with a stale live file busy can't be proved, so a working parent track
        # read Idle with no word about the file; unknown is never idle, so each word below says it
        unknown = self.live_unknown(track.sessions)
        note = f" · live unknown ({'; '.join(unknown)})" if unknown else ""
        own, source = self.newest_activity(track)
        newest, where = own, source
        if self.children(track.id):
            # WHY (needs_zach #3's default, contract F): a parent's own "stale" reads the newest activity anywhere in
            # its subtree; a top-level track whose child had a producer write 2 h ago read Stale while its subtree worked.
            newest, where = self.subtree_activity(track)
        # WHY data times and the declared parameters in these whys (PEP 0011 §2.6; fix round C-04, C-05): a why names
        # the rule's inputs (when, what it was, vibe-stall-hours, the 15-min gap), never an age, so a pass a minute
        # later writes the same bytes and a changed threshold shows beside the verdict it changed.
        if newest is None:
            unseen = "" if self.reader.ingested else "no agent events ingested on this machine yet; "
            return out("stale", "stale", f"no activity observed ({unseen}vibe-stall-hours {stall:g})" + note)
        if now - newest > timedelta(hours=stall):
            return out("stale", "stale", f"no activity since {rules.fmt_at(newest)} ({where}; vibe-stall-hours "
                                         f"{stall:g})" + note)
        busy = sum(1 for s in track.sessions if self.busy(s))
        if busy:
            return out("working", "busy", f"{busy} live session{'s' if busy > 1 else ''} busy" + note)
        if own is not None and now - own <= timedelta(seconds=rules.GAP_S):
            return out("working", "recent", f"last activity at {rules.fmt_at(own)} ({source}), inside the 15-min "
                                             f"gap (vibe-stall-hours {stall:g})" + note)
        if own is None or newest > own:
            mine = f"its own last activity at {rules.fmt_at(own)} ({source}), past the 15-min gap" if own is not None \
                else "no activity of its own"
            return out("idle", "idle", f"{mine} · newest in its subtree at {rules.fmt_at(newest)} ({where}) · nothing "
                                       f"open · inside vibe-stall-hours {stall:g}" + note)
        return out("idle", "idle", f"last activity at {rules.fmt_at(own)} ({source}) · nothing open · past the "
                                   f"15-min gap, inside vibe-stall-hours {stall:g}" + note)

    def subtree_activity(self, track: Track) -> tuple[datetime | None, str]:
        """The newest activity in the track's subtree (itself included) and what it was, naming the member when it
        is not the track itself: ``a producer write in t-needs``."""

        best: tuple[datetime | None, str] = self.newest_activity(track)
        for member in self.descendants(track.id):
            when, what = self.newest_activity(self.tracks[member])
            if when is not None and (best[0] is None or when > best[0]):
                best = (when, f"{what} in {member}")
        return best

    def newest_activity(self, track: Track) -> tuple[datetime | None, str]:
        """The newest activity the stale, recent and idle rules read, and what it was (agent time, a producer write)."""

        last = self.last_activity(track)
        lpw, what = self.last_write(track)
        write = parse(lpw) if lpw else None
        if last is not None and (write is None or last >= write):
            return last, "agent time"
        if write is not None:
            return write, what
        return None, ""

    def writes(self, track: Track) -> list[tuple[str, str]]:
        """The track's newest producer writes, as written: ``(t, "a producer write")`` from its vibe-kpi folders and
        ``(t, "a test run")`` from its spec folder when vibe-kpi does not list it.

        WHY a spec run is activity (polish round K-05): minutes after a clean release run on main, a track still read
        "Stale" from a write days old. The spec runner is the producer of producers/spec-<slug>; its runs, release and
        lane alike, are writes. Only release runs count toward the spec numbers (spec_of)."""

        out = []
        for folders, what in ((track.folders, "a producer write"), (track.spec_extra, "a test run")):
            newest = self.producer_write([f for f in folders if self.is_activity(f)])
            if newest:
                out.append((newest, what))
        return out

    @staticmethod
    def is_activity(folder: dict) -> bool:
        """Whether a folder's writes are the track's activity: every folder's are, unless its catalog says
        ``"activity": false``.

        WHY (ClaudeParty's live timings, 2026-10-27): a product's own telemetry writes a point whenever the product is
        used. Read as activity, it kept the ClaudeParty track "working" and "moving" whenever Zach clicked a row of
        ClaudeParty, and never stale, while nobody worked on it. Its points still chart; it only stops being work."""

        return (folder.get("catalog") or {}).get("activity") is not False

    def last_write(self, track: Track) -> tuple[str | None, str]:
        """The newest of :meth:`writes` (the producer's own string) and what it was, or (None, "")."""

        found = self.writes(track)
        return max(found, key=lambda pair: (parse(pair[0]), pair[1])) if found else (None, "")

    def not_reporting(self, track: Track) -> str | None:
        """Error, "including not reporting" (PEP 0011 §2.6): every adapter that could see this track's sessions says
        it cannot read its agent at all (``ok: false`` in a fresh live file)."""

        hosts = {s.host for s in track.sessions if s.live is not False}
        broken = []
        for host in sorted(hosts):
            live = self.reader.lives.get(host)
            if live is None or parse(live["ts"]) + timedelta(seconds=live["ttl_s"]) < self.now:
                continue
            agents = {s.agent for s in track.sessions if s.host == host}
            for adapter in live.get("adapters") or []:
                if adapter.get("name") in agents and adapter.get("ok") is False:
                    broken.append(f"{adapter['name']} on {self.host_name(host)}: {adapter.get('problem') or 'cannot read'}")
        return ("adapter not reporting: " + "; ".join(broken)) if broken and len(broken) == len(hosts) else None

    def last_activity(self, track: Track) -> datetime | None:
        return max((s.last_activity for s in track.sessions if s.last_activity), default=None)

    def last_work(self, track: Track) -> datetime | None:
        """The newest activity of a session that worked: "moving" reads it, never an error-only session's entry."""

        return max((s.last_work for s in track.sessions if s.last_work), default=None)

    def error_only_note(self, track: Track) -> str:
        """The why's words for the error-only rule, when it left sessions of the last 24 h out of the agent time."""

        mine = [s for s in track.sessions if s.error_only and s.last_activity and self.now - s.last_activity <= DAY]
        if not mine:
            return ""
        kinds: dict[str, int] = {}
        for session in mine:
            word = ERROR_WORDS.get(session.error[1], session.error[1].replace("_", " ")) if session.error else "an error"
            kinds[word] = kinds.get(word, 0) + 1
        said = ", ".join(word if len(kinds) == 1 else f"{n} {word}" for word, n in sorted(kinds.items()))
        n = len(mine)
        return (f" · {n} session{'s' if n > 1 else ''} in 24 h whose only activity was an error ({said}): a session "
                "whose only activity is an error adds no agent time")

    @staticmethod
    def producer_write(folders: list[dict]) -> str | None:
        return rules.last_producer_write([p for f in folders for p in f["series"]], [r for f in folders for r in f["runs"]],
                                         [n for f in folders for n in f["needs"]])

    # -- freshness: is a producer keeping the pace its catalog declares?
    def folder_fresh(self, folder: dict) -> dict | None:
        """``{last_write, cadence_s, state, expect, day}`` for a producer folder with a catalog (:func:`rules.freshness`),
        once per pass; None without one. ``last_write`` is as the producer wrote it (rules.folder_last_write)."""

        if id(folder) not in self._fresh:
            catalog = folder["catalog"]
            if catalog is None:
                self._fresh[id(folder)] = None
            else:
                day = catalog.get("unit_of_iteration") == "day"
                cadence = rules.cadence_of(catalog)
                last = rules.folder_last_write(folder["series"], folder["runs"], folder["needs"], day, self.now)
                state, expect = rules.freshness(last, cadence, day, self.now)
                self._fresh[id(folder)] = {"last_write": last, "cadence_s": cadence, "state": state, "expect": expect,
                                           "day": day}
        return self._fresh[id(folder)]

    def kpi_fresh(self, entry: dict, folder: dict) -> dict | None:
        """The KPI's freshness: its own, from its own series lines, when its catalog entry declares ``cadence_s``; else
        its folder's. Same shape as :meth:`folder_fresh`."""

        base = self.folder_fresh(folder)
        own = rules.cadence_of(entry)
        if own is None or base is None:
            return base
        if id(folder) not in self._by_kpi:
            by_kpi: dict[str, list[dict]] = {}
            for point in folder["series"]:
                by_kpi.setdefault(point.get("kpi"), []).append(point)
            self._by_kpi[id(folder)] = by_kpi
        last = rules.folder_last_write(self._by_kpi[id(folder)].get(entry["id"], []), [], [], base["day"], self.now)
        state, expect = rules.freshness(last, own, base["day"], self.now)
        return {"last_write": last, "cadence_s": own, "state": state, "expect": expect, "day": base["day"]}

    def producers_of(self, track: Track) -> list[dict]:
        """``producers`` of the track file: each producer folder with a catalog, the note's vibe-kpi folders then the
        spec producers, with when it last wrote and whether it keeps its pace. Empty when none has a catalog."""

        out = []
        for folder in [*track.folders, *track.spec_extra]:
            fresh = self.folder_fresh(folder)
            if fresh is None:
                continue
            title = folder["catalog"].get("title")
            out.append({"folder": folder["ref"], "title": title if isinstance(title, str) else None,
                        "last_write": fresh["last_write"], "cadence_s": fresh["cadence_s"], "expect": fresh["expect"],
                        "freshness": fresh["state"]})
        return out

    def stale_issues(self, track: Track) -> list[dict]:
        """A built-in issue of kind ``stale`` for each producer folder that went stale, now or within the look-back
        (PEP 0016 §4): the producer folder, and each KPI with a cadence of its own, judged by PEP 0015's rule over the
        folder's whole write history, so the issue has the lifecycle of any issue: red while stale, green once it writes
        again, closed after clean days, regressed when it goes stale again.

        WHY an issue and not PEP 0015's need (Zach, 2026-10-28: "if you are expecting an update every X its like
        detecting stale things... they can automatically add bugs.. its like built in diagnostics"): one fact, one object.
        A need only waits on a person and vanishes when the producer writes again, so "solved" could never be counted;
        an issue keeps its stable id, counts its occurrences, can be leased by an agent, and closes on evidence.
        WHY one per folder (Zach's calm-UI rule; seen 2026-10-28: native parity's four KPIs made four needs for one late
        producer): a folder is one issue that names how many of its KPIs went stale. WHY every copy: a space folder is
        read from each machine that holds it, and a write in any copy is a write (one machine's unsynced copy is not a
        stale producer)."""

        found: dict[tuple[str, str | None], dict] = {}
        for folder in [*track.folders, *track.spec_extra]:
            fresh = self.folder_fresh(folder)
            if fresh is None:
                continue
            catalog = folder["catalog"]
            title = catalog.get("title") if isinstance(catalog.get("title"), str) else folder["ref"].rstrip("/").rsplit("/", 1)[-1]
            raw = folder.get("series_raw", folder["series"])
            if fresh["expect"] is not None:
                item = found.setdefault((folder["ref"], None), {"title": title, "kpi": None, "copies": [], "writes": []})
                item["copies"].append(fresh)
                item["writes"] += [w for w, _s in rules.write_times(raw, fresh["day"], self.now)]
                item["writes"] += [w for line in [*folder["runs"], *folder["needs"]] if (w := _parse_or_none(line.get("t")))]
                item["bound"] = rules.stale_after_s(fresh["cadence_s"], fresh["day"])
            for entry in catalog.get("kpis") or []:
                if isinstance(entry, dict) and isinstance(entry.get("id"), str) and rules.cadence_of(entry):
                    kpi_title = entry.get("title") if isinstance(entry.get("title"), str) else entry["id"]
                    item = found.setdefault((folder["ref"], entry["id"]), {"title": kpi_title, "kpi": entry["id"], "copies": [], "writes": []})
                    item["copies"].append(self.kpi_fresh(entry, folder))
                    item["writes"] += [w for w, _s in rules.write_times([p for p in raw if p.get("kpi") == entry["id"]],
                                                                         fresh["day"], self.now)]
                    item["bound"] = rules.stale_after_s(rules.cadence_of(entry), fresh["day"])
        by_folder: dict[str, list[dict]] = {}
        for (ref, _kpi), item in found.items():
            item["spans"] = issues.stale_intervals(item["writes"], item["bound"], self.now) if item["bound"] else []
            item["stale_now"] = bool(item["copies"]) and all(c["state"] == "stale" for c in item["copies"])
            if item["spans"]:
                by_folder.setdefault(ref, []).append(item)
        out = []
        for ref, items in by_folder.items():
            folder_item = next((i for i in items if i["kpi"] is None), None)
            kpis = [i for i in items if i["kpi"] is not None]
            lead = folder_item or kpis[0]
            newest = max(lead["copies"], key=lambda c: parse(c["last_write"]) if c["last_write"] else datetime.min.replace(tzinfo=UTC))
            expect = ("daily" if newest["expect"] == "daily" or newest["cadence_s"] == 86400
                      else f"every {cadence_words(newest['cadence_s'])}")
            others = len(kpis) - (0 if folder_item else 1)
            subject = lead["title"] + (f" ({len(kpis)} KPIs)" if folder_item and len(kpis) > 1
                                       else f" and {others} more KPI{'s' if others != 1 else ''}" if others > 0 else "")
            spans = issues.merge_intervals(s for i in items for s in i["spans"])
            stale_now = any(i["stale_now"] for i in items)
            if stale_now and newest["last_write"]:
                when = parse(newest["last_write"]).astimezone(self.zone)
                title = f"{subject} hasn't updated since {MONTHS[when.month - 1]} {when.day} (expected {expect})"
            else:
                title = f"{subject} went stale (expected {expect})"
            slug = re.sub(r"[^a-z0-9]+", "-", ref.lower()).strip("-")
            check = f"freshness:{ref}"
            out.append({"id": f"stale-{slug}"[:120].rstrip("-"), "kind": "stale", "title": title, "source": ref,
                        "kpi": lead["kpi"], "reported": rules.fmt_ts(spans[0][0]), "last_seen": rules.fmt_ts(spans[-1][0]),
                        "occurrences": len(spans), "severity": "degraded", "clean_days": issues.CLEAN_DAYS,
                        "test": check, "feature": None, "folder": ref, "_schema": "core",
                        "repro": "Run its producer again, or declare a slower cadence_s in its kpi_catalog.json if this "
                                 "pace is expected.",
                        "_timeline": issues.stale_timeline(spans),
                        "_tests": [{"id": check, "title": f"{lead['title']} writes {expect}",
                                    "result": "fail" if stale_now else "pass", "sha": None,
                                    "t": newest["last_write"]}],
                        "_spec": [{"id": f"{ref}/kpi_catalog.json#cadence_s", "title": f"the producer's declared pace: {expect}"}]})
        return out

    # -- issues (PEP 0016): filed by producers and by the core's own diagnostics, every state computed
    def guards(self, track: Track) -> tuple[Any, list[datetime]]:
        """The track's counted main runs (release channel, clean) as records.SpecVerdicts reads them, once per pass,
        with their times oldest first. WHY release only: "the proof state is read on main" (the design note §1.3)."""

        cache = self.__dict__.setdefault("_guards", {})
        if track.id not in cache:
            from .records import SpecVerdicts  # noqa: PLC0415

            folders = [{**f, "runs": [r for r in f["runs"] if (r.get("facets") or {}).get("channel") == "release"]}
                       for f in [*track.folders, *track.spec_extra]]
            verdicts = SpecVerdicts(folders)
            cache[track.id] = (verdicts, sorted({when for when, _run, _path in verdicts.runs}))
        return cache[track.id]

    @staticmethod
    def guard_at(verdicts: Any, test: str, at: datetime | None = None) -> tuple[str, dict | None, dict | None]:
        """(``pass`` | ``fail`` | ``not_run``, its item row, its run) for one test in the latest counted runs at ``at``."""

        hits = verdicts.hits(test, at)
        if not hits:
            return "not_run", None, None
        run, row = max(hits, key=lambda hit: parse(hit[0]["t"]))
        ok = row.get("success")
        return ("pass" if ok is True else "fail" if ok is False else "not_run"), row, run

    def filed(self) -> list[tuple[Track, dict]]:
        """Every issue line, the latest per id within a track: its producer folders' issues.jsonl and bugs.jsonl, then
        the core's built-in ones (a stale producer)."""

        # PEP 0023: a person's and a mined row is a note; only an override of a producer's row is still a record
        _, overrides = issues.fold_feedback(self.records)
        out: list[tuple[Track | None, dict]] = []
        for tid in sorted(self.tracks):
            track = self.tracks[tid]
            lines = [{**line, "folder": folder["ref"]} for folder in [*track.folders, *track.spec_extra]
                     for line in folder.get("issues") or []]
            lines = issues.latest(lines) + self.stale_issues(track)
            out += [(track, issues.apply_override(line, overrides.get((tid, line["id"])))) for line in lines]
        # WHY a producer's id wins over a note's: one id is one issue
        taken = {line["id"] for _, line in out}
        for note in self.notes:
            if not note.withdrawn and note.id not in taken:
                line = feedback_notes.line_of(note, self.zone)
                out.append((self.note_track(note, line), line))
        return out

    def note_track(self, note: Any, line: dict) -> Track | None:
        """The track a note's proof and work are kept on: the one its ``became`` names, else the first of its ``tracks`` that
        exists. None for an untagged row, which is just a row."""

        known = [self.tracks[t] for t in note.tracks if t in self.tracks]
        return next((t for t in known if self.became_item(t, line) is not None), known[0] if known else None)

    def proof_row(self, track: Track, line: dict) -> tuple[issues.Proof, list[dict], list[dict], dict]:
        """(the proof, the tests with their results on main, the spec items, the why and notes) of one issue."""

        reported = _parse_or_none(line.get("reported")) or parse(line["t"])
        last_seen = _parse_or_none(line.get("last_seen"))
        clean = line.get("clean_days") if isinstance(line.get("clean_days"), int) and line["clean_days"] >= 1 else issues.CLEAN_DAYS
        builtin = "_timeline" in line
        test = line.get("test") if isinstance(line.get("test"), str) and line.get("test") else None
        spec = [{"id": line["feature"], "title": None, "from": "issue"}] if isinstance(line.get("feature"), str) else []
        # PEP 0019 (closes PEP 0018's F-1): a row that became a spec item is proved by that item, its verification on
        # main at each counted measurement, through the same lifecycle (green, watching, closed, regressed)
        became = self.became_item(track, line)
        if became is not None:
            item, block = became
            guarded, timeline, unguarded = block.proof_timeline(item["id"])
            tests = [{"id": t["id"], "title": None, "result": t["result"], "sha": t["sha"], "t": t["t"]}
                     for t in item["tests"]]
            spec = [{"id": item["id"], "title": item["statement"], "from": "became"}] + spec
            proof = issues.proof_of([(t, r) for t, r in timeline], guarded=guarded, reported=reported,
                                    last_seen=last_seen, clean_days=clean, now=self.now)
            return proof, tests, spec, self.became_proof(item, proof, clean, unguarded)
        if builtin:
            timeline, tests = line["_timeline"], line["_tests"]
            spec = line["_spec"]
        elif test:
            verdicts, times = self.guards(track)
            timeline = [(t, self.guard_at(verdicts, test, t)[0]) for t in times if t >= reported]
            result, row, run = self.guard_at(verdicts, test)
            facets = (run or {}).get("facets") or {}
            tests = [{"id": test, "title": row.get("title") if row and isinstance(row.get("title"), str) else None,
                      "result": result, "sha": facets.get("sha"), "t": rules.as_written(run["t"]) if run else None}]
            for feature in (row or {}).get("features") or []:
                if isinstance(feature, str) and all(s["id"] != feature for s in spec):
                    spec.append({"id": feature, "title": None, "from": "test"})
        else:
            timeline, tests = [], []
        proof = issues.proof_of(timeline, guarded=bool(builtin or test), reported=reported, last_seen=last_seen,
                                clean_days=clean, now=self.now)
        day = lambda when: issues.day_words(when, self.zone)  # noqa: E731
        failing = "its producer has not written" if builtin else "its test fails on main"
        passing = "its producer writes again" if builtin else "its test passes on main"
        if proof.state == "unguarded":
            why = "no test guards it yet: it needs a failing test first"
        elif proof.state == "red":
            if builtin:
                why = f"its producer has been stale since {day(proof.since)}" if proof.since else failing
            elif tests and tests[0]["result"] == "fail":
                why = f"{failing} ({tests[0]['sha'] or 'no sha'}, {tests[0]['t']})"
            else:
                why = "its test has not run on main since it was reported"
        elif proof.state == "regressed":
            if proof.green_since is not None and proof.since is not None and last_seen is not None and last_seen == proof.since:
                why = f"it came back on {day(proof.since)}, after its fix went live on {day(proof.green_since)}"
            else:
                again = "it went stale again" if builtin else "its test fails on main again"
                why = f"it was green, and {again}" + (f" since {day(proof.since)}" if proof.since else "")
        elif proof.state == "green":
            why = (f"{passing} since {day(proof.green_since)}; watching, day {proof.watching_day + 1} of {clean} "
                   f"(closes {day(proof.closes)} if it stays quiet)")
        else:
            why = f"{passing} since {day(proof.green_since)} and it stayed quiet for {clean} days"
        notes = []
        if test and not builtin and proof.state in ("green", "closed") and not proof.seen_red:
            # PEP 0007's red-first rule: a note, never a state
            notes.append("never seen red: no counted main run measured its test failing")
        detail = {"state": proof.state, "why": why, "since": rules.fmt_ts(proof.since) if proof.since else None,
                  "clean_days": clean, "watching_day": proof.watching_day,
                  "closes": rules.fmt_ts(proof.closes) if proof.closes else None, "notes": notes}
        return proof, tests, spec, detail

    def became_item(self, track: Track, line: dict) -> tuple[dict, Any] | None:
        """(the spec item a row became, its block), or None when the row names none or one this track does not have."""

        sid = line.get("became")
        if track is None or not isinstance(sid, str) or not sid:
            return None
        block = self.blackbox.get(track.id) or {}
        item = (block.get("index") or {}).get(sid)
        return (item, block["block"]) if item is not None else None

    def became_proof(self, item: dict, proof: issues.Proof, clean: int, unguarded: str) -> dict:
        """The proof block of a row guarded by a spec item: the state and its why, said in the item's words."""

        day = lambda when: issues.day_words(when, self.zone)  # noqa: E731
        name = f"its spec item {item['id']}"
        if proof.state == "unguarded":
            why = f"{unguarded or name + ' cannot verify it yet'}: until it can, nothing proves this row"
        elif proof.state == "red":
            why = (f"{name} fails on main ({item['why']})" if item["result"] == "fail"
                   else f"{name} has not passed on main since this was reported ({item['why']})")
        elif proof.state == "regressed":
            why = f"{name} passed, and fails on main again" + (f" since {day(proof.since)}" if proof.since else "")
        elif proof.state == "green":
            why = (f"{name} passes on main since {day(proof.green_since)}; watching, day {proof.watching_day + 1} of "
                   f"{clean} (closes {day(proof.closes)} if it stays quiet)")
        else:
            why = f"{name} passes on main since {day(proof.green_since)} and it stayed quiet for {clean} days"
        notes = ["never seen red: no counted main run measured its spec item failing"] \
            if proof.state in ("green", "closed") and not proof.seen_red else []
        return {"state": proof.state, "why": why, "since": rules.fmt_ts(proof.since) if proof.since else None,
                "clean_days": clean, "watching_day": proof.watching_day,
                "closes": rules.fmt_ts(proof.closes) if proof.closes else None, "notes": notes}

    def issue_rows(self) -> list[dict]:
        """``state.json``'s ``issues.items``: every issue with its proof state, its work state and its holder."""

        filed = self.filed()
        if not filed:
            return []
        proofs = {(track.id if track else None, line["id"]): (track, line, *self.proof_row(track, line)) for track, line in filed}
        targets = lambda r: (r.get("target") or {}).get("kind") == "issue"  # noqa: E731
        leases = [r for r in self.records if r["type"] == "claim" and r.get("kind") in ("lease", "release") and targets(r)]
        dones = [r for r in self.records if r["type"] == "claim" and r.get("kind") == "done" and targets(r)]

        def done_of(key: tuple, lease: issues.Lease, at: datetime) -> datetime | None:
            """The holder's latest done claim on the issue that counts at ``at``: after it took the lease and after the
            proof last went red (WHY: a done said before a regression is not about the work that is open now)."""

            entry = proofs.get(key)
            red = entry[2].since if entry and entry[2].state in ("red", "regressed") and entry[2].since else None
            said = [parse(r["ts"]) for r in dones if (r.get("track"), r["target"]["id"]) == key
                    and issues.holder_of(r.get("by") or {})[0] == lease.hid and lease.acquired <= parse(r["ts"]) <= at
                    and (red is None or parse(r["ts"]) >= red)]
            return max(said) if said else None

        def activity_of(sid: str | None) -> list[datetime]:
            session = self.sessions.get(sid) if sid else None
            return list(session.work) if session else []

        slots = issues.fold_leases(leases, activity_of, reviewing=lambda key, lease, at: done_of(key, lease, at) is not None)
        rows = []
        for key, (track, line, proof, tests, spec, detail) in proofs.items():
            slot = slots.get(key)
            done = done_of(key, slot.lease, self.now) if slot and slot.lease else None
            work = issues.work_of(slot, proof, done, self.now, issues.LEASE_TTL_S)
            if slot and slot.events:
                work["history"] = slot.events[-10:]
            row = {"id": line["id"], "track": track.id if track else None, "folder": line.get("folder"), "kind": line["kind"],
                   "title": line["title"].strip(), "severity": line.get("severity") if line.get("severity") in
                   ("blocking", "degraded", "cosmetic") else "degraded",
                   "reported": rules.as_written(line["reported"]) if _parse_or_none(line.get("reported")) else rules.as_written(line["t"]),
                   "last_seen": rules.as_written(line["last_seen"]) if _parse_or_none(line.get("last_seen")) else None,
                   "occurrences": line.get("occurrences") if isinstance(line.get("occurrences"), int) else None,
                   "source": line.get("source") if isinstance(line.get("source"), str) else None,
                   "kpi": line.get("kpi") if isinstance(line.get("kpi"), str) else None,
                   "repro": line.get("repro") if isinstance(line.get("repro"), str) else None,
                   "filed_as": "core" if line["_schema"] == "core" else line["_schema"],
                   "spec": spec, "tests": tests, "proof": detail, "work": work}
            if isinstance(line.get("impact"), dict):
                row["impact"] = line["impact"]
            # PEP 0018: which way it cuts, what was observed, what is desired; only when the line (or a person's
            # override of it) says, so a bundle with no feedback stays byte for byte what it was
            if "polarity" in line:
                row["polarity"] = issues.polarity_of(line)
            for name in ("observed", "desired"):
                if isinstance(line.get(name), str):
                    row[name] = line[name]
            note = line.get("_note")
            if note is not None:
                # PEP 0023: what a note says, the one definition vt serve's quick patch uses too
                row.update(feedback_notes.row_fields(note, self.zone, self.ctx.vault, self.note_ref))
            if isinstance(line.get("links"), list):
                # /rate and any producer: where its own note is; a row links to it and never copies it
                row["links"] = [x for x in line["links"] if isinstance(x, dict) and isinstance(x.get("url"), str)]
            # PEP 0020: what each box holds, by ref (one file in the space; only when there is some), and where it came from
            for box in ("observed_media", "desired_media"):
                names = issues.media_of(line, box)
                if names and note is None:
                    row[box] = [attachments.view(track.space, self.space_root(track), name) for name in names]
            if isinstance(line.get("link"), dict):
                row["link"] = line["link"]
            if isinstance(line.get("became"), str) and line["became"]:
                # PEP 0019: the spec item it became, and that item's result now (missing: no such item on this track)
                found = self.became_item(track, line) if track else None
                row["became"] = ({"id": found[0]["id"], "result": found[0]["result"], "statement": found[0]["statement"]}
                                 if found else {"id": line["became"], "result": None, "missing": True})
            edited = line.get("_edited") or line.get("_override")
            if edited:
                row["edited"] = {"ts": rules.as_written(edited["ts"]), "by": issues.who_of(edited["by"])["name"]}
            rows.append(row)
        rows.sort(key=lambda r: (issues.PROOF_RANK.get(r["proof"]["state"], 9), parse(r["reported"]), r["track"] or "", r["id"]))
        return rows

    def marked(self) -> dict[str, Any]:
        """PEP 0020: repeats and conflicts onto the feedback rows and the spec items, each shown on both sides, with the
        computed suggestions beside them; ``{repeat_rate, withdrawn}`` for ``state.json``'s ``issues``.

        WHY after the issues and the spec items: a mark joins a row to an item, so both must exist. Anchors are the
        earliest live member; a mark naming something withdrawn stays in the records and shows nothing."""

        marks = relations.fold(self.records)
        said_tracks = {r.get("track") for r in self.records if r["type"] == "relation"} | {t for n in self.notes for t in n.tracks}
        rates: dict[str, dict] = {}
        for tid in sorted(self.tracks):
            rows = [x for x in self.issues if x["track"] == tid or tid in (x.get("tracks") or ())]
            block = self.blackbox.get(tid) or {}
            items = list(block.get("items") or [])
            feedback_when = {x["id"]: parse(x["reported"]) for x in rows}
            spec_when = {x["id"]: parse(x["added"]) for x in items}
            pairs = relations.of_track(marks, tid, "repeat")
            repeated: set[str] = set()
            for when, table in ((feedback_when, rows), (spec_when, items)):
                by_id = {x["id"]: x for x in table}
                for anchor, members in relations.groups(pairs, when).items():
                    dates = [rules.fmt_ts(when[m]) for m in members]
                    by_id[anchor]["repeats"] = {"count": len(members), "dates": dates, "ids": members}
                    for later in members[1:]:
                        by_id[later]["repeat_of"] = anchor
                        repeated.add(later)
            everything = {x["id"]: ("feedback", x) for x in rows} | {x["id"]: ("spec", x) for x in items}
            for x, y in relations.of_track(marks, tid, "conflict"):
                if x not in everything or y not in everything:
                    continue
                mark = marks[(tid, "conflict", x, y)]
                for one, other in ((x, y), (y, x)):
                    kind, row = everything[other]
                    entry = {"id": other, "kind": kind, "text": _said_words(row), "by": issues.who_of(mark.by)["name"]}
                    if mark.why:
                        entry["why"] = mark.why
                    everything[one][1].setdefault("conflicts", []).append(entry)
            if tid in said_tracks:
                told = [(x["id"], feedback_when[x["id"]]) for x in rows if x["kind"] == "feedback"]
                rates[tid] = relations.repeat_rate(told, repeated & {rid for rid, _ in told}, self.now)
        # PEP 0023: repeats and conflicts are a view computed over the whole registry, any track or none, and never written to a note
        everything = {x["id"]: x for x in self.issues} | {x["id"]: x for block in self.blackbox.values() for x in block.get("items") or []}
        said = [relations.Said(x["id"], "feedback", _said_words(x), parse(x["reported"]), x.get("polarity")) for x in self.issues if x["kind"] == "feedback"]
        said += [relations.Said(x["id"], "spec", x["statement"], parse(x["added"])) for block in self.blackbox.values() for x in block.get("items") or []]
        decided = {(k, a, b) for (t, k, a, b) in marks}
        for rid, entry in relations.suggest(said, lambda k, a, b: (k, *relations.pair(a, b)) in decided).items():
            everything[rid]["suggest"] = entry
        #: what the raw file and the track files read, once a pass: (this host's own file edits, the spec items)
        self.folded = (rawfile.last_by_file(self.records, self.ctx.host), spec_items.fold(self.records)[0])
        gone = []
        for note in self.notes:
            if note.withdrawn:
                fields = feedback_notes.row_fields(note, self.zone, self.ctx.vault, self.note_ref)
                gone.append({"id": note.id, "track": next(iter(note.tracks), None), **{k: v for k, v in fields.items() if k in
                             ("title", "tracks", "tags", "reported", "note", "observed", "desired", "why", "polarity", "from", "words", "filed_by")}})
        return {"repeat_rate": rates, "withdrawn": gone}

    def space_root(self, track: Track) -> Path:
        """This machine's root of the track's space (attachments sit there, and raw files; PEP 0020)."""

        return next(s.path for s in self.ctx.spaces if s.name == track.space)

    # -- needs
    def need_counts(self, track: Track, needs: list[dict]) -> dict[str, int]:
        counts = dict.fromkeys(rules.NEED_GROUPS, 0)
        for need in needs:
            counts[self.need_group(track, need)] += 1
        counts["waiting_on_you"] = sum(counts[g] for g in rules.WAITING_GROUPS)
        return counts

    def need_group(self, track: Track, need: dict) -> str:
        if self.acked("need", track.id, need["id"]):
            return "done"                      # a person dismissed it (ack)
        return rules.need_group(need, self.now, (track.id, need["id"]) in self.answered)

    # -- KPIs, gates, headline
    @staticmethod
    def merged(folders: list[dict]) -> tuple[list[tuple[dict, dict]], list[dict], list[dict]]:
        """(kpi entries with their folder, first folder wins; gate entries likewise; the union of every series)."""

        kpis, gates, seen_k, seen_g = [], [], set(), set()
        for folder in folders:
            for entry in (folder["catalog"] or {}).get("kpis") or []:
                if isinstance(entry, dict) and entry.get("id") not in seen_k:
                    seen_k.add(entry.get("id"))
                    kpis.append((entry, folder))
            for gate in (folder["catalog"] or {}).get("gates") or []:
                if isinstance(gate, dict) and gate.get("id") not in seen_g:
                    seen_g.add(gate.get("id"))
                    gates.append(gate)
        return kpis, gates, [p for f in folders for p in f["series"]]

    def headline_points(self, folders: list[dict], kpi: str, role: str | None) -> list[dict]:
        """rules.headline_points over the folders' union series, indexed by KPI once per pass (a bench with ~400 KPIs
        and 16k points was 10 s scanned per KPI; indexed it is linear)."""

        return rules.headline_points(self.kpi_points(folders).get(kpi, []), kpi, role)

    def kpi_points(self, folders: list[dict]) -> dict[Any, list[dict]]:
        """The folders' union series by KPI, in series order, built once per pass (headline points and gate points)."""

        key = id(folders)
        index = self._points.get(key)
        if index is None:
            index = {}
            for folder in folders:
                for point in folder["series"]:
                    index.setdefault(point.get("kpi"), []).append(point)
            self._points[key] = index
        return index

    def gate_points(self, folders: list[dict], gate: dict, known: dict[str, dict]) -> list[dict]:
        """rules.gate_points over the folders' union series, through the KPI index: a gate counts only points whose
        ``kpi`` is its id (WHY: scanned per gate, the whole series was a quarter of a real pass, 2026-11-11)."""

        gid = gate.get("id")
        if not isinstance(gid, str):
            return rules.gate_points(self.merged(folders)[2], gate, known)
        return rules.gate_points(self.kpi_points(folders).get(gid, []), gate, known)

    @staticmethod
    def gate_entries(folders: list[dict]) -> list[tuple[dict, dict]]:
        """(gate entry, its folder), first folder wins on an id defined twice (PEP 0011 §2.1)."""

        out, seen = [], set()
        for folder in folders:
            for gate in (folder["catalog"] or {}).get("gates") or []:
                if isinstance(gate, dict) and isinstance(gate.get("id"), str) and gate["id"] not in seen:
                    seen.add(gate["id"])
                    out.append((gate, folder))
        return out

    def gates_of(self, folders: list[dict]) -> dict[str, dict]:
        """Every gate's verdict, in ladder order: each folder's gates by their ``order``, the folders in the note's
        ``vibe-kpi`` order; each row names its ``folder``.

        WHY per folder (polish round K-04): a track listing two producers' ladders (orders 0-21 and 0-10) sorted them
        as one: the rungs interleaved, and the next leg became the second producer's second rung. An order is a
        position on its own producer's ladder; the note's folder order says which ladder comes first."""

        kpis, _gates, series = self.merged(folders)
        entries = self.gate_entries(folders)
        if not entries:
            return {}
        known = [e for e, _f in kpis]           # read for headline_role (K-02) and lines_by (VT-076) only
        out = {}
        for folder in folders:
            mine = [gate for gate, home in entries if home is folder]
            if not mine:
                continue
            for g in rules.gate_verdicts({"gates": mine, "kpis": known}, series):
                row = {**g, "t": rules.as_written(g["t"]) if g["t"] else None, "folder": folder["ref"]}
                if "lines" in g:
                    row["lines"] = [{**line, "t": rules.as_written(line["t"]) if line["t"] else None}
                                    for line in g["lines"]]
                out[g["id"]] = row
        return out

    def headline_of(self, track: Track, computed: dict[str, dict]) -> tuple[dict | None, list[dict], dict]:
        """(headline, its headline points, {role, uncounted}): the KPI's headline_role and how many of its other points
        that role leaves out, for the improving why (fix round C-05)."""

        name = track.data.get("vibe-headline")
        if isinstance(name, str) and " in " in name:
            kpi, _, other = name.partition(" in ")
            source = computed.get(other)
            if source is None or other not in self.descendants(track.id):
                track.problems.append({"where": f"tracks/{track.id}.md", "what": f"vibe-headline reads {other!r}, "
                                       "which is not a track below this one"})
                return None, [], NO_ROLE
            if source["headline"] and source["headline"]["kpi"] == kpi:
                return {**source["headline"], "track": other}, source["points"], source["role"]
            head, points, role = self.headline_for(self.tracks[other].folders, kpi, track)
            return ({**head, "track": other} if head else None), points, role
        head = self.headline_for(track.folders, name if isinstance(name, str) else None, track)
        # a spec producer's KPI is the headline only when vibe-headline names it (PEP 0012 §2.2)
        extra = [f for f in track.spec_extra if f["catalog"]]
        if head[0] is None and isinstance(name, str) and extra:
            return self.headline_for(extra, name, track)
        return head

    def headline_for(self, folders: list[dict], name: str | None, track: Track) -> tuple[dict | None, list[dict], dict]:
        """The headline (PEP 0011 §2.1): ``vibe-headline``, else the first folder's level-0 KPI; none: null, never 0."""

        kpis, _gates, series = self.merged(folders)
        for folder in folders:
            # WHY: a grouped folder's level-0 KPI heads its own group, never the track, unless vibe-headline names it
            if not name and self.group_of(folder):
                continue
            entries = [e for e, f in kpis if f is folder and (e.get("id") == name if name else e.get("level") == 0)]
            if not entries:
                continue
            entry = entries[0]
            role = entry.get("headline_role") if isinstance(entry.get("headline_role"), str) else None
            points = self.headline_points(folders, entry["id"], role)
            every = self.headline_points(folders, entry["id"], None) if role else points
            latest = points[-1] if points else None
            measured = measured_of(points)
            change = rules.improving(measured, self.now, entry.get("direction"))
            delta = measured[-1]["value"] - change["from"] if measured and change["from"] is not None else None
            head = {"kpi": entry["id"], "title": entry.get("title"), "value": latest["value"] if latest else None,
                    "unit": entry.get("unit"), "status": latest.get("status") if latest else None,
                    "t": rules.as_written(latest["t"]) if latest else None, "delta_7d": delta,
                    "direction": entry.get("direction"), "target": self.target(track, entry),
                    "format": entry.get("format") if isinstance(entry.get("format"), str) else None,
                    **(running_of(latest) if latest else {})}
            return head, points, {"role": role, "uncounted": len(every) - len(points)}
        return None, [], NO_ROLE

    @staticmethod
    def target(track: Track, entry: dict) -> Any:
        targets = track.data.get("vibe-targets") or {}
        own = targets.get(entry.get("id")) if isinstance(targets, dict) else None
        return own.get("value") if isinstance(own, dict) else entry.get("target")

    def kpis_cached(self, track: Track) -> list[dict]:
        """``kpis_of`` once per pass: PEP 0019's spec items read the KPI rows' latest values, and the track file the rows."""

        cache = self.__dict__.setdefault("_kpis_cache", {})
        if track.id not in cache:
            cache[track.id] = self.kpis_of(track)
        return cache[track.id]

    def kpis_of(self, track: Track) -> list[dict]:
        """The note's vibe-kpi rows, then the KPIs of its spec producer (producers/spec-<slug>) when vibe-kpi does not
        list that folder; a spec producer's rows carry ``group: "Tests"`` either way.

        WHY implicit (PEP 0012 §2.2; Zach, 2026-10-25, picking V2: "100% we likely want to be working towards like 100%
        green at all times"): on bam_ruckig main_green never reached the track, because its vibe-kpi named only the
        bench. Never the headline unless vibe-headline names one (headline_of reads track.folders first)."""

        own = self.kpi_rows(track, track.folders)
        extra = [f for f in track.spec_extra if f["catalog"]]
        ids = {row["id"] for row in own}
        rows = own + [row for row in (self.kpi_rows(track, extra) if extra else []) if row["id"] not in ids]
        spec = {f["ref"] for f in track.spec_folders}
        # a folder whose catalog names its group (live telemetry beside a bench) is drawn under that head
        named = {f["ref"]: self.group_of(f) for f in track.folders if self.group_of(f)}
        return [{**row, "group": "Tests"} if row["folder"] in spec else {**row, "group": named[row["folder"]]}
                if row["folder"] in named else row for row in rows]

    @staticmethod
    def group_of(folder: dict) -> str | None:
        """The catalog's ``group``: the head its KPIs are drawn under, apart from the note's own; None without one."""

        group = (folder.get("catalog") or {}).get("group")
        return group.strip()[:60] if isinstance(group, str) and group.strip() else None

    def kpi_rows(self, track: Track, folders: list[dict]) -> list[dict]:
        kpis, _gates, series = self.merged(folders)
        out = []
        for entry, folder in kpis:
            if entry.get("level") is None:
                continue
            points = self.headline_points(folders, entry["id"], entry.get("headline_role"))
            latest = points[-1] if points else None
            # WHY the finished points alone: a running day is not comparable with finished days (see rules.settle)
            measured = measured_of(points)
            change = rules.improving(measured, self.now, entry.get("direction"))
            values = [p["value"] for p in measured]
            best = (min(values) if entry.get("direction") == "lower" else max(values)) if values else None
            fresh = self.kpi_fresh(entry, folder)
            row = {"id": entry["id"], "title": entry.get("title"), "level": entry["level"], "unit": entry.get("unit"),
                   "direction": entry.get("direction"), "folder": folder["ref"],
                   "latest": latest_of(latest) if latest else None,
                   "best": best,
                   "change": measured[-1]["value"] - change["from"] if measured and change["from"] is not None else None,
                   "trend": change["word"], "target": self.target(track, entry),
                   "headline_role": entry.get("headline_role") if isinstance(entry.get("headline_role"), str) else None,
                   **({"fresh": {k: fresh[k] for k in ("last_write", "cadence_s", "state")}} if fresh else {})}
            slices, omitted = self.slices(entry, kpis, folders, latest)
            if slices:
                row["slices"] = slices
            if omitted:
                row["omitted"] = omitted
            role = entry.get("headline_role") if isinstance(entry.get("headline_role"), str) else None
            cuts = rules.slice_points(self._points.get(id(folders), {}).get(entry["id"], []), entry["id"], role) \
                if not rules.lines_facet(entry) else []
            if cuts:
                # K-08: the drill's "Moving slices", ranked here from counted points (P6: the page only shows them);
                # a lines KPI's lines carry their own 7-day change instead
                row["moving"] = rules.moving_slices(cuts, self.now, entry.get("direction"), cap=SLICE_CAP)
            if rules.lines_facet(entry):
                row["lines_by"] = rules.lines_facet(entry)
                row["lines"], more = self.lines_of(entry, folders)
                if more:
                    row["lines_omitted"] = more
            out.append(row)
        return out

    def lines_of(self, entry: dict, folders: list[dict]) -> tuple[list[dict], int]:
        """VT-076, Zach (Oct 23): "we should support multiple lines in a KPI tracker... putting these 3 lines in one
        chart... so more compact than 3". One entry per line of a ``lines_by`` KPI, in legend order
        (:func:`rules.line_values`), each with what a whole KPI's row holds (latest, best, the 7-day change and trend
        by the KPI's direction) computed from that line's points alone, plus the points themselves (the newest
        LINE_POINTS_CAP). WHY here and never in the page (P6): the browser only draws what vt state wrote. Lines past
        LINES_CAP are counted, not drawn. The row's own latest keeps the headline rule: null when every point is
        sliced (PEP 0011 §2.2), so a lines KPI never invents a whole value."""

        facet = rules.lines_facet(entry)
        mine = self._points.get(id(folders), {}).get(entry["id"], [])
        role = entry.get("headline_role") if isinstance(entry.get("headline_role"), str) else None
        values = rules.line_values(entry, mine)
        out = []
        for value in values[:rules.LINES_CAP]:
            points = rules.line_points(mine, entry["id"], facet, value, role)
            latest = points[-1] if points else None
            measured = measured_of(points)
            change = rules.improving(measured, self.now, entry.get("direction"))
            numbers = [p["value"] for p in measured]
            kept = points[-rules.LINE_POINTS_CAP:]
            line = {"value": value,
                    "latest": latest_of(latest) if latest else None,
                    "best": (min(numbers) if entry.get("direction") == "lower" else max(numbers)) if numbers else None,
                    "change": measured[-1]["value"] - change["from"] if measured and change["from"] is not None else None,
                    "trend": change["word"], "why": change["why"],
                    "points": [{"t": rules.as_written(p["t"]), "value": p["value"], "status": p.get("status")} for p in kept]}
            if len(points) > len(kept):
                line["points_omitted"] = len(points) - len(kept)
            out.append(line)
        return out, max(0, len(values) - rules.LINES_CAP)

    def slices(self, entry: dict, kpis: list[tuple[dict, dict]], folders: list[dict],
               latest: dict | None) -> tuple[dict[str, list[dict]], int]:
        """Precomputed slices for each facet the catalog declares on this KPI (PEP 0011 §2.6; replaces /kpi/slice).

        With an ``aggregate``, the KPI is recomputed per facet value on the runs behind its latest headline point, from
        that point's own folder (a run is identified by (folder, run_id)); all runs when the point names none. Without
        one, the producer's own slice points are read, the latest per value. Capped at SLICE_CAP rows per facet, the
        rest counted in ``omitted``."""

        from ..kpi import aggregate  # noqa: PLC0415 - pure, stdlib

        facets = [f for f in entry.get("facets") or [] if isinstance(f, str)]
        if not facets:
            return {}, 0
        by_id = {e["id"]: e for e, _f in kpis if isinstance(e.get("id"), str)}
        wanted = set(((latest or {}).get("source") or {}).get("run_ids") or [])
        home = next((f for f in folders if any(p is latest for p in f["series"])), None) if latest else None
        population = [r for r in (home or {"runs": []})["runs"] if r.get("run_id") in wanted] \
            or [r for f in folders for r in f["runs"]]
        own = [p for p in self._points.get(id(folders), {}).get(entry["id"], []) if isinstance(p.get("slice"), dict)]
        out, omitted = {}, 0
        for facet in facets:
            rows: list[dict] = []
            if aggregate.has_aggregate(entry["id"], by_id) and any(facet in (r.get("facets") or {}) for r in population):
                try:
                    rows = [{"value": r["value"], "kpi_value": r["kpi_value"], "n_runs": r["n_runs"]}
                            for r in aggregate.slice_by(entry["id"], by_id, population, facet)]
                except aggregate.NoAggregate:
                    rows = []
            if not rows:
                latest_by_value: dict[str, dict] = {}
                for point in sorted((p for p in own if list(p["slice"]) == [facet]), key=lambda p: parse(p["t"])):
                    latest_by_value[json.dumps(point["slice"][facet])] = point
                rows = [{"value": p["slice"][facet], "kpi_value": p.get("value"), "n_runs": p.get("n")}
                        for _k, p in sorted(latest_by_value.items())]
            if rows:
                out[facet] = rows[:SLICE_CAP]
                omitted += max(0, len(rows) - SLICE_CAP)
        return out, omitted

    # -- destination
    def condition(self, cond: str, track: Track, computed: dict[str, dict]) -> dict:
        body, _, other = cond.partition(" in ")
        kind, _, name = body.partition(":")
        if other and other not in self.descendants(track.id):
            return {"cond": cond, "met": None, "why": f"{other} is not a track below this one"}
        source = computed[other] if other else computed[track.id]
        where = f" in {other}" if other else ""
        if kind == "gate":
            gate = source["gates"].get(name)
            if gate is None or gate["pass"] is None:
                waiting = [str(line["value"]) for line in (gate or {}).get("lines") or [] if line["pass"] is None]
                return {"cond": cond, "met": None, "why": "not evaluated yet" + (f" on {', '.join(waiting)}" if waiting else "")}
            verdict = "pass" if gate["pass"] else "fail"
            return {"cond": cond, "met": gate["pass"],
                    "why": f"{name}{where} last evaluated {verdict}{failing_on(gate)} ({gate['t']})"}
        if kind == "kpi":
            kpi, op, value = (name.split(" ") + ["", ""])[:3]
            latest = self.latest_value(source["track"], kpi)
            if latest is None:
                return {"cond": cond, "met": None, "why": f"{kpi}{where} not measured yet"}
            met = _compare(latest["value"], op, float(value))
            return {"cond": cond, "met": met, "why": f"{kpi}{where} is {latest['value']:g} ({rules.as_written(latest['t'])})"}
        return {"cond": cond, "met": None, "why": f"{kind} conditions are read from spec results, not read yet"}

    def latest_value(self, track: Track, kpi: str) -> dict | None:
        kpis, _gates, series = self.merged(track.folders)
        entry = next((e for e, _f in kpis if e.get("id") == kpi), None)
        points = self.headline_points(track.folders, kpi, (entry or {}).get("headline_role"))
        return points[-1] if points else None

    def due_of(self, track: Track, conds: list[str], computed: dict[str, dict]) -> str | None:
        """``vibe-target``; else the earliest due of the gates the done-when names; else the earliest due of the
        destinations of the descendants it names (PEP 0011 §2.1)."""

        target = track.data.get("vibe-target")
        if isinstance(target, str):
            return target
        gate_dues, named = [], []
        for cond in conds:
            body, _, other = cond.partition(" in ")
            kind, _, name = body.partition(":")
            if other and other not in computed:
                continue
            if kind == "gate":
                gate = (computed[other] if other else computed[track.id])["gates"].get(name)
                if gate and gate.get("due"):
                    gate_dues.append(gate["due"])
            if other:
                named.append(other)
        if gate_dues:
            return min(gate_dues)
        dues = [computed[o]["due"] for o in named if computed[o].get("due")]
        return min(dues) if dues else None

    # -- the pass
    def activity_sessions(self, *, include_spool: bool = False) -> dict[str, Session]:
        for space in self.ctx.spaces:
            self.reader.space(space)
        self.reader.local()
        if include_spool:
            self.reader.local_spool()
        sessions = fold_sessions(self.reader.events)
        for session in sessions.values():
            live = self.reader.lives.get(session.host)
            session.live = rules.liveness(session.sid, live, self.now) if live else None
        return sessions

    def compute(self) -> dict[str, Any]:
        ctx = self.ctx
        sessions = self.sessions = self.activity_sessions()
        self.read_notes()
        self.check_tree()
        other_sessions = self.join_sessions(sessions, {sid for sid, s in sessions.items() if self.in_window(s)})
        for track in self.tracks.values():
            self.fold_copies(track)
        # WHY on the parsed ts alone, a stable sort (fix round C-12): vt writes second precision, so two answers in one
        # second tied on ts and the random id decided which one stood; within a second, read order is the order said.
        records = sorted(self.reader.records, key=lambda r: parse(r["ts"]))
        self.records = records
        # PEP 0023: the feedback registry, read once a pass
        roots = {space.name: space.path for space in self.ctx.spaces}
        self.notes = feedback_notes.read_all(self.ctx.feedback_folder, roots)
        self.note_ref = feedback_notes.ref_maker(roots, local_key)
        # WHY an agent's answer, ack, accept and reject count as a person's (PEP 0011 §16; Zach, 2026-10-26: "Agents
        # should be able to do everything a human can do"): each record's ``by`` still says who made it
        self.answered = {(r["of"].get("track"), r["of"].get("id")) for r in records if r["type"] == "answer"}
        self.answers = {(r["of"].get("track"), r["of"].get("id")): r for r in records if r["type"] == "answer"}
        self.acks: dict[str, set[tuple]] = {"ask": set(), "need": set(), "record": set()}
        for r in records:
            if r["type"] == "ack":
                of = r.get("of") or {}
                if of.get("kind") == "ask":
                    self.acks["ask"].add((of.get("sid"), of.get("ask")))
                elif of.get("kind") == "need":
                    self.acks["need"].add((of.get("track"), of.get("id")))
                elif of.get("kind") == "record":
                    self.acks["record"].add((of.get("id"),))
        for track in self.tracks.values():
            track.folders = self.folders_of(track)
            track.spec_folders = self.spec_folders_of(track)
            track.spec_extra = [f for f in track.spec_folders if not any(f is g for g in track.folders)]

        computed: dict[str, dict] = {}
        for tid in sorted(self.tracks, key=lambda t: (-self.tracks[t].depth, t)):      # descendants first
            track = self.tracks[tid]
            needs = rules.latest_needs([n for f in track.folders for n in f["needs"]])
            computed[tid] = {"track": track, "gates": self.gates_of(track.folders), "needs": needs}
            head, points, role = self.headline_of(track, computed)
            computed[tid].update({"headline": head, "points": points, "role": role})
            conds = [c for c in track.data.get("vibe-done-when") or [] if isinstance(c, str)]
            computed[tid]["conds"] = [self.condition(c, track, computed) for c in conds]
            computed[tid]["due"] = self.due_of(track, conds, computed)
            if conds and all(c["met"] for c in computed[tid]["conds"]) and not self.acked("need", tid, DESTINATION_NEED):
                needs = needs + [self.destination_need(computed[tid]["conds"])]
                computed[tid]["needs"] = needs
            # WHY no stale need any more (PEP 0016 §4): a stale producer is a built-in issue (issue_rows), not a need
            computed[tid]["state"] = self.state_word(track, needs)
            computed[tid]["waiting"] = self.waiting_of(track, needs)

        # PEP 0019: spec items with their results and each track's iterations, before the issues, so a feedback row
        # that became a spec item is proved by it; then each item lists the rows that became it
        self.blackbox = blackbox.compute_all(self)
        self.issues = self.issue_rows()
        blackbox.attach_feedback(self.blackbox, self.issues)
        marked = self.marked()
        summaries, details = {}, {}
        for tid in sorted(self.tracks, key=lambda t: (self.space_rank(self.tracks[t].space), *self.priority_key(t))):
            summaries[tid] = self.summary(self.tracks[tid], computed)
        for tid, summary in summaries.items():
            details[tid] = self.detail(self.tracks[tid], computed[tid], summary)
        problems = list(self.problems) + [{**p, "track": t.id} for t in self.tracks.values() for p in t.problems]
        state = {"schema": "vt-state/1",
                 "generated_on": {"host": ctx.host, **({"host_name": ctx.host_name} if ctx.host_name else {}),
                                  "vt": ctx.vt, "tz": self.tz},
                 "inputs": self.inputs(), "tracks": list(summaries.values()), "other_sessions": other_sessions,
                 "problems": problems}
        # WHY only when there is one (PEP 0016 §5): a bundle with no issue stays byte for byte what it was
        if self.issues:
            state["issues"] = {"items": self.issues, "counts": issues.counts(self.issues),
                               "rules": {"clean_days": issues.CLEAN_DAYS, "lease_ttl": issues.LEASE_TTL_S,
                                         "in_progress_per_account": issues.IN_PROGRESS_PER_ACCOUNT}}
            # PEP 0020: only when a track has one, so a bundle with no feedback stays byte for byte what it was
            state["issues"].update({k: v for k, v in marked.items() if v})
        # PEP 0021: the text of each space's view files; only when there is one, so such a bundle stays what it was
        views = viewfiles.report({t.space: self.space_root(t) for t in self.tracks.values()})
        if views:
            state["views"] = views
            # WHY: the top-level Feedback page has no track to name a space, and the first space by name is not the
            # owner's: Zach's page read the bam space's file and kept presets he had removed (2026-11-01)
            if self.ctx.home in views:
                state["views_home"] = self.ctx.home
        # PEP 0034: the release register, one note per release; only when there is one, so such a bundle stays what it was
        releases = release_notes.report(release_notes.folders(ctx.releases_folder, roots),
                                        release_notes.vault_for(ctx.releases_folder, ctx.vault), self.note_ref)
        if releases["items"]:
            state["releases"] = releases
        bundle = {"schema": "vt-bundle/1", "generated_at": ts(self.now), "vt": ctx.vt, "audience": {"kind": "owner"},
                  "capabilities": dict(CAPABILITIES), "state": "state.json", "as_of": self.as_of()}
        newest = self.newest_input()
        if newest is not None:
            bundle["newest_input"] = newest
        return {"bundle": bundle, "state": state, "tracks": details}

    def newest_input(self) -> dict[str, str] | None:
        """``{t, what}``: the newest data time among the lines this pass read (events, records, every track's producer
        folders and spec runs), as written, and what it was. Live files are left out: ``as_of`` carries them, per
        machine, and they move every poll with nothing measured.

        WHY (polish round K-12): the freshness line showed bundle.as_of, the live file's time, so a bundle computed
        after a producer write read "as of" a time before it. bundle.json says when it was computed
        (``generated_at``: the one compute time, in the one file rewritten every pass; never in state.json or
        tracks/*.json, which change bytes only with their content, PEP 0011 §2.6) and the newest input behind it,
        which moves only when an input does."""

        found: list[tuple[datetime, str, str]] = []
        for (space, host), row in self.reader.inputs.items():
            for kind, word in (("vt-event/1", "an event"), ("vt-record/1", "a record")):
                t = rules.newest(row.kinds.get(kind) or [])
                if t:
                    found.append((parse(t), f"{word} from {self.host_name(host)} in {space}", t))
        seen: set[int] = set()
        for track in self.tracks.values():
            for folders, word in ((track.folders, "a producer write"), (track.spec_extra, "a test run")):
                for folder in folders:
                    if id(folder) in seen or not self.is_activity(folder):
                        continue
                    seen.add(id(folder))
                    t = self.producer_write([folder])
                    if t:
                        where = f"{track.id}'s host-local folder" if folder["local_only"] else f"{track.space}/{folder['ref']}"
                        found.append((parse(t), f"{word} in {where}", t))
        if not found:
            return None
        when, what, t = max(found, key=lambda item: (item[0], item[1]))
        return {"t": rules.as_written(t), "what": what}

    def in_window(self, session: Session) -> bool:
        """Sessions with an event in the last 7 days, or running now: older ones are history, not rows."""

        last = max((parse(t) for t in session.times), default=None)
        return session.live is True or (last is not None and self.now - last <= WEEK)

    def space_rank(self, name: str) -> tuple:
        return (name,)

    @staticmethod
    def destination_need(conds: list[dict]) -> dict:
        """PEP 0011 §5, "Reaching the destination": the core raises a need when every done-when condition is met."""

        return {"schema": "vt-need/1", "id": DESTINATION_NEED, "ask": "Destination reached: raise it or retire it?",
                "created": None, "default": None, "blocking": False, "source": "core"}

    # -- documents
    def host_name(self, host: str) -> str:
        if host == self.ctx.host and self.ctx.host_name:
            return self.ctx.host_name
        live = self.reader.lives.get(host)
        if live and live.get("host_name"):
            return live["host_name"]
        return self.ctx.hosts.get(host) or host[:8]

    def host_order(self, hosts: Iterable[str]) -> list[str]:
        return sorted(set(hosts), key=lambda h: (h != self.ctx.host, h))

    def inputs(self) -> list[dict]:
        out = []
        for space in sorted({s for s, _h in self.reader.inputs}):
            for host in self.host_order(h for s, h in self.reader.inputs if s == space):
                row = self.reader.inputs[(space, host)]
                problems = list(row.problems)
                if row.newer:
                    problems.append(f"{_plural(row.newer, 'line')} of a type newer than this vt, skipped")
                if row.torn:
                    problems.append(f"{_plural(row.torn, 'last line')} with no newline (a write in progress), skipped")
                if row.bad:
                    problems.append(f"{_plural(row.bad, 'line')} not a valid {('vt-event/1 or vt-record/1')}, skipped")
                live = row.live
                if host == self.ctx.host and space == self.ctx.home:
                    live = self.reader.lives.get(host) or live     # this host's newest: ~/.vibetracks/live.json first
                entry: dict[str, Any] = {"space": space, "host": host, "host_name": self.host_name(host),
                                         "read_to": rules.newest(row.times),
                                         "live_ts": live["ts"] if live else None,
                                         "live_fresh": (parse(live["ts"]) + timedelta(seconds=live["ttl_s"]) >= self.now)
                                         if live else None}
                if live:
                    entry["adapters"] = live.get("adapters") or []
                entry["problems"] = problems
                out.append(entry)
        return out

    def as_of(self) -> list[dict]:
        hosts = self.host_order(list(self.reader.lives) + [h for _s, h in self.reader.inputs])
        out = []
        for host in hosts:
            live = self.reader.lives.get(host)
            when = live["ts"] if live else rules.newest(t for (s, h), row in self.reader.inputs.items() if h == host
                                                         for t in row.times)
            out.append({"name": self.host_name(host), "as_of": when})
        return out

    def summary(self, track: Track, computed: dict[str, dict]) -> dict:
        info = computed[track.id]
        data, now = track.data, self.now
        folders = track.folders
        ingested = self.reader.ingested
        producers = folders + track.spec_extra
        observable = bool(data.get("vibe-sessions")) or bool(track.sessions) or bool(producers)
        # WHY the last WORK (round 3): an error-only session (a rate limit within a second of its start) is no agent
        # activity, so it neither moves the track nor stands as its last activity; the state word still reads it
        last = self.last_work(track)
        lpw, _what = self.last_write(track)
        has_rules = bool(data.get("vibe-sessions") or track.sessions)
        # WHY null, never 0, when no agent events were ingested on this machine (contract F, fix round C-07): agent
        # time was not observed, and 0 read like a join that matched nothing ("No agent matched this track").
        w24 = self.worked(track.sessions, now - DAY) if has_rules and ingested else None
        w7 = self.week([t for s in track.sessions for t in s.work]) if has_rules and ingested else None
        activity_24 = last is not None and now - last <= DAY
        writes_24 = sorted((parse(t), what) for t, what in self.writes(track) if now - parse(t) <= DAY)
        write_24 = bool(writes_24)
        said = [f"{what} at {rules.fmt_at(when)}" for when, what in writes_24]      # a producer write, a test run
        newest_any = max([t for t in [last, parse(lpw) if lpw else None] if t is not None], default=None)
        if not observable:
            moving = {"word": None, "why": "nothing to observe: no vibe-sessions rules and no producer"}
        elif not ingested:
            unseen = "no agent events ingested on this machine yet (vt serve or vt tick ingests)"
            if not producers:
                moving = {"word": None, "why": f"{unseen}; no producer"}
            elif write_24:
                moving = {"word": "moving", "why": f"{' · '.join(said)} · {unseen}"}
            else:
                since = f"last at {rules.fmt_at(parse(lpw))}" if lpw else "none observed"
                moving = {"word": "still", "why": f"no producer write in 24 h ({since}) · {unseen}"}
        elif activity_24 or write_24:
            parts = []
            if w24:
                parts.append(f"{fmt_duration(w24)} of agent time in 24 h")
            elif activity_24:
                parts.append(f"agent activity at {rules.fmt_at(last)}")
            moving = {"word": "moving", "why": " · ".join(parts + said)}
        else:
            since = f"last activity at {rules.fmt_at(newest_any)}" if newest_any else "none observed"
            moving = {"word": "still", "why": f"no agent time or producer write in 24 h ({since})"}
        if ingested:
            # the error-only rule, named beside the agent time it left out (round 3)
            moving["why"] += self.error_only_note(track)
        repeats = track.copies + sum(1 for s in track.sessions if s.copy_of)
        if repeats and ingested:
            # K-06: the rule that folded them, named beside the time it kept counted once
            moving["why"] += (f" · {repeats} forked or moved session cop{'ies' if repeats > 1 else 'y'} counted once "
                              "(a fork repeats its parent's subagent and ask ids and beats)")
        moving.update({"worked_s_24h": w24, "worked_s_7d": w7, "last_activity": ts(newest_any) if newest_any else None})
        moving = {k: moving[k] for k in ("word", "worked_s_24h", "worked_s_7d", "last_activity", "why")}
        head, points = info["headline"], info["points"]
        if head:
            measured = measured_of(points)
            change = rules.improving(measured, now, head["direction"])
            improving = {"word": change["word"], "kpi": head["kpi"], "from": change["from"], "to": change["to"],
                         "window_d": change["window_d"], "why": role_why(change["why"], measured, info["role"])}
        else:
            improving = {"word": None, "kpi": None, "from": None, "to": None, "window_d": rules.WINDOW_D,
                         "why": "no headline KPI"}
        waiting = info["waiting"]
        conds = info["conds"]
        goal = data.get("vibe-goal")
        # WHY no "proposed" any more: an agent's edit is applied as a person's is (PEP 0011 §16), so none is open
        if conds and all(c["met"] for c in conds):
            status = "reached"
        elif goal or conds:
            status = "set"
        else:
            status = "unset"
        destination = {"status": status, "goal": goal, "due": info["due"], "met": sum(1 for c in conds if c["met"]),
                       "of": len(conds)}
        words = [self.session_word(s) for s in track.sessions]
        session_times = [t for s in track.sessions for t in s.times]
        record_times = [r["ts"] for r in self.records if r.get("track") == track.id]
        as_of = rules.newest(session_times + record_times + ([rules.as_written(lpw)] if lpw else []))
        children = self.children(track.id)
        rollup = self.rollup(track, computed) if children else None
        state = info["state"]
        status_word = data.get("vibe-status") if data.get("vibe-status") in PERSON_VERDICTS else None
        priority = data.get("vibe-priority") if isinstance(data.get("vibe-priority"), int) else None
        score = (self.blackbox.get(track.id) or {}).get("score")
        return {
            "id": track.id, "space": track.space, "title": data["vibe-title"], "parent": track.parent,
            "children": children, "status": status_word, "priority": priority, "state": state,
            "health": HEALTH[state["word"]], "rollup": rollup,
            "answer": {"moving": moving, "improving": improving, "waiting": waiting},
            "headline": head, "destination": destination, "sessions": self.sessions_summary(track, words),
            "last_producer_write": rules.as_written(lpw) if lpw else None, "as_of": as_of,
            # PEP 0019: the shall % beside the headline, for Home and the sidebar; only when the track has spec items
            **({"spec_score": score} if score else {}),
            "detail": f"tracks/{track.id}.json"}

    def sessions_summary(self, track: Track, words: list[str]) -> dict[str, Any]:
        """``{live, working, total_7d, copies?, why?}``. Live and working are null, with a why, when they can't be
        known: nothing ingested on this machine, or a machine whose sessions joined this track has a live file past
        its ttl (or none).

        WHY (polish round K-07): with the host's live file past its ttl every session read live unknown but
        sessions.live read 0, so Home said "no agents" and a working top-level track read Idle. Unknown is never 0."""

        if not self.reader.ingested:
            return {"live": None, "working": None, "total_7d": None,
                    "why": "no agent events ingested on this machine yet (vt serve or vt tick ingests)"}
        total = sum(1 for s in track.sessions if s.last_activity and self.now - s.last_activity <= WEEK)
        unknown = self.live_unknown(track.sessions)
        out: dict[str, Any] = {"live": None if unknown else sum(1 for s in track.sessions if s.live is True),
                               "working": None if unknown else words.count("working"), "total_7d": total}
        if track.copies:
            out["copies"] = track.copies
        if unknown:
            out["why"] = "live unknown: " + "; ".join(unknown)
        return out

    def waiting_of(self, track: Track, needs: list[dict]) -> dict:
        """Waiting on you (PEP 0011 §2.6): the needs waiting on you plus the open asks of the last 7 days."""

        asks = [(s, a) for s in track.sessions for a in self.open_asks(s)]
        counts = self.need_counts(track, needs)
        waiting_needs = [n for n in needs if self.need_group(track, n) in rules.WAITING_GROUPS]
        created = [parse(n["created"]) for n in waiting_needs if n.get("created")] + [a.at for _s, a in asks]
        parts = []
        live_asks = [a for s, a in asks if s.live is True]
        if live_asks:
            labels = ", ".join(sorted({a.label for a in live_asks}))
            parts.append(f"{len(live_asks)} live session{'s' if len(live_asks) > 1 else ''} waiting ({labels})")
        ended_q = [a for s, a in asks if s.live is not True]
        if ended_q:
            parts.append(f"{len(ended_q)} unanswered question{'s' if len(ended_q) > 1 else ''} (session ended)")
        if counts["waiting_on_you"]:
            parts.append(f"{counts['waiting_on_you']} need{'s' if counts['waiting_on_you'] > 1 else ''} "
                         f"({counts['blocking']} blocking)")
        return {"count": counts["waiting_on_you"] + len(asks), "blocking": counts["blocking"],
                "live": len(live_asks), "oldest": ts(min(created)) if created else None,
                "why": " · ".join(parts) if parts else "nothing waiting on you"}

    def rollup(self, track: Track, computed: dict[str, dict]) -> dict:
        """Over this subtree only, the track itself included (contract F; PEP 0011 §2.6, "No totals across tracks"):
        the worst state word and a count per word; waiting; worked time (the 15-min gap rule over the union of every
        member's beats, so overlapping agents count once); live sessions; the newest activity."""

        members = [track.id, *self.descendants(track.id)]
        tally: dict[str, int] = {}
        for member in members:
            word = computed[member]["state"]["word"]
            tally[word] = tally.get(word, 0) + 1
        worst = next((w for w in ROLLUP_ORDER if tally.get(w)), None)
        sessions = [s for m in members for s in self.tracks[m].sessions]
        rules_ = any(self.tracks[m].data.get("vibe-sessions") for m in members) or bool(sessions)
        counted = rules_ and self.reader.ingested
        newest, _what = self.subtree_activity(track)
        # K-07: a subtree's live count is unknown (null) when nothing is ingested or a machine of its sessions has a
        # stale live file, as each member's own is
        known = self.reader.ingested and not self.live_unknown(sessions)
        return {"word": worst or computed[track.id]["state"]["word"],
                "counts": {w: tally[w] for w in LABELS if w in tally},
                "waiting": {"count": sum(computed[m]["waiting"]["count"] for m in members),
                            "blocking": sum(computed[m]["waiting"]["blocking"] for m in members)},
                "worked_s_24h": self.worked(sessions, self.now - DAY) if counted else None,
                "worked_s_7d": self.week([t for s in sessions for t in s.work]) if counted else None,
                "live": sum(1 for s in sessions if s.live is True) if known else None,
                "last_activity": ts(newest) if newest is not None else None}

    def added_by(self, track: Track) -> dict | None:
        """The agent that added this track, or None (a person added it, or no create record is read here): the first
        create record of its id, its ``by``, and the latest decision on it (a person's or an agent's), if any.

        WHY on the page: an agent adds a track without an accept (Zach, 2026-10-26; PEP 0011 §15, §16), so the page
        says who added it, and a reject of that record archives it."""

        create = next((r for r in self.records if r["type"] == "create" and r.get("track") == track.id), None)
        if create is None or "agent" not in create["by"]:
            return None
        decisions = [r for r in self.records if r["type"] in ("accept", "reject")
                     and (r.get("of") or {}).get("id") == create["id"]]
        latest = decisions[-1] if decisions else None
        return {"record": create["id"], "by": create["by"], "ts": create["ts"],
                "decision": {"verb": latest["type"], "by": latest["by"], "ts": latest["ts"]} if latest else None}

    def raw_files(self, track: Track) -> dict[str, Any]:
        """PEP 0020: where the track's raw files are on this machine, and what is wrong with each, naming the line. Only
        when there is a file, so a bundle over a space with none is byte for byte what it was."""

        own, items = self.folded
        known = {rid: item for (t, rid), item in items.items() if t == track.id}
        block = self.blackbox.get(track.id) or {}
        tables = ((rawfile.SPEC, rawfile.current_of(rawfile.SPEC, track.id, {}, {"spec_items": block.get("items") or []}),
                   {x["id"] for x in block.get("items") or []},
                   {rid for rid, item in known.items() if item.fields.get("withdrawn") is True}),)
        out = {}
        for index, (table, current, deletable, gone) in enumerate(tables):
            found = rawfile.report(track.space, self.space_root(track), table, track.id, current, deletable,
                                   lambda rid: (track.id, rid) in own, known, gone, {x["id"] for x in self.issues if x["track"] == track.id})
            if found is None:
                continue
            out[table.name] = found
            for problem in found.get("problems") or []:
                track.problems.append({"where": f"{table.name}/{track.id}.csv:{problem['line']}", "what": problem["what"]})
        return out

    def detail(self, track: Track, info: dict, summary: dict) -> dict:
        data, now = track.data, self.now
        raw = self.raw_files(track)
        spec_gone = [{"id": rid, "statement": item.fields.get("statement") or ""} for (tid, rid), item in sorted(self.folded[1].items())
                     if tid == track.id and item.fields.get("withdrawn") is True]
        group_rank = {g: i for i, g in enumerate(rules.NEED_GROUPS)}
        need_rows = []
        for need in info["needs"]:
            group = self.need_group(track, need)
            answer = self.answers.get((track.id, need["id"]))
            need_rows.append({"target": f"need:{track.id}/{need['id']}", "source": need.get("source", "producer"),
                              "ask": need["ask"], "question_md": need.get("question_md"), "group": group,
                              "created": need.get("created"), "recommendation_md": need.get("recommendation_md"),
                              "options": need.get("options", []), "default": need.get("default"), "media": [],
                              "answer": {"record": answer["id"], "choice": answer["choice"], "ts": answer["ts"]}
                              if answer else None})
        for session in track.sessions:
            for ask in self.open_asks(session):
                need_rows.append({"target": f"ask:{session.sid}#{ask.id}", "source": "session",
                                  "ask": ask.text or ask.label, "question_md": None, "group": "waiting",
                                  "created": ts(ask.at), "recommendation_md": None, "options": [], "default": None,
                                  "media": [], "answer": None, "session_ended": session.live is False})
        need_rows.sort(key=lambda n: (group_rank[n["group"]], n["created"] or "", n["target"]))
        session_rows = []
        for session in sorted(track.sessions, key=lambda s: (-(s.last_activity or datetime.min.replace(tzinfo=UTC))
                                                             .timestamp(), s.sid)):
            row = {"sid": session.sid, "agent": session.agent, "account": session.get("account"), "host": session.host,
                   "host_name": self.host_name(session.host), "kind": session.get("kind"), "title": session.get("title"),
                   "branch": session.get("branch"), "model": session.get("model"), "word": self.session_word(session),
                   "live": session.live, "as_of": rules.newest(session.times), "join": dict(session.join),
                   # K-06: a copy's own time only (the beats it repeats are its original's); K-11: the 7 local days;
                   # round 3: an error-only session's own time is none
                   "worked_s_24h": rules.worked_seconds(session.own_work, now - DAY, now),
                   "parent": self.parent_sid(session), "worked_s_7d": self.week(session.own_work)}
            if session.get("open"):
                row["open"] = session.get("open")          # the adapter's links, passed through (local only)
            if session.copies:
                row["copies"] = list(session.copies)
            if session.copy_of:
                row["copy_of"] = session.copy_of
            session_rows.append(row)
        worked_daily = []
        if (data.get("vibe-sessions") or track.sessions) and self.reader.ingested:
            # WHY calendar days in Context.tz (contract E, fix round C-06): UTC days labelled tonight's work in
            # Vancouver as tomorrow ("Wed 21"). The page prints the date string as given; worked_s_7d is their sum.
            times = [t for s in track.sessions for t in s.work]
            worked_daily = [{"date": day, "s": rules.worked_seconds(times, start, end)} for day, start, end in self.days()]
        kpis = self.kpis_cached(track)
        block = self.blackbox.get(track.id) or {}
        return {"schema": "vt-state-track/1", "id": track.id, "summary": summary,
                "destination": {"goal": data.get("vibe-goal"), "due": summary["destination"]["due"],
                                "conditions": info["conds"]},
                # the ladder's order is gates_of's (per folder, then order: K-04), never one sort across folders
                "kpis": kpis, "gates": list(info["gates"].values()),
                "needs": need_rows, "sessions": session_rows, "worked_daily": worked_daily,
                "timeline": self.timeline(track, info), "memory": self.memory(track, info), "claims": self.claims(track, info),
                "spec": self.spec_of(track), **({"ledger": rows} if (rows := self.ledger_of(track)) else {}),
                **({"producers": rows} if (rows := self.producers_of(track)) else {}),
                **self.kpi_layout_of(track, kpis),
                **({"added_by": added} if (added := self.added_by(track)) else {}),
                # PEP 0019: only when the track has them, so every other track file stays byte for byte what it was
                **({"spec_items": block["items"], "spec_score": block["score"]} if block.get("items") else {}),
                **({"iterations": block["iterations"]} if block.get("iterations") is not None else {}),
                **({"raw_files": raw} if raw else {}), **({"spec_withdrawn": spec_gone} if spec_gone else {}),
                **({"history": entries} if (entries := self.history_of(track)) is not None else {}),
                "refs": self.refs(track), "problems": list(track.problems)}

    def kpi_layout_of(self, track: Track, kpis: list[dict]) -> dict[str, Any]:
        """``kpi_layout``: the note's ``vibe-kpi-layout`` resolved (PEP 0014), only when the note has the key.

        WHY absent without the key: the Overview arranges an undeclared track exactly as the classic head does (the
        headline, then its drivers), so every track file that declares nothing stays byte for byte what it was.
        WHY no proposals of a layout any more: an agent's edit is applied as a person's is (PEP 0011 §16), so an agent's
        layout is the note's own and arrives here as ``kpi_layout``."""

        folders = []
        for folder in [*track.folders, *track.spec_extra]:
            catalog = folder.get("catalog") or {}
            folders.append((folder["ref"], catalog.get("title") if isinstance(catalog.get("title"), str) else None))
        out: dict[str, Any] = {}
        if kpi_layout.KEY in track.data:
            out["kpi_layout"] = kpi_layout.resolve(track.data.get(kpi_layout.KEY), kpis, folders, "note")
        return out

    def memory(self, track: Track, info: dict) -> list[dict]:
        """Every track above this one first, top-level first, then the track's own; each one's newest first. Each entry
        names the track it is filed on (``track``) and whether that is an ``ancestor`` or this ``track``. Superseded when
        a later entry names it; retired when a person acks it; stale when a gate it cites now says otherwise.

        WHY every ancestor, not only the top-level one (Zach, Oct 25: "lets just have one concept. that of a track.
        tracks can have children tracks. that is all that is needed to know"; PEP 0011 §14): a top-level track is a
        track like any other, so what a parent records applies to every track under it at any depth. The old rule (the
        top-level track's memory alone, scope "project") singled it out as a second kind of thing; that scope is
        deprecated, read as "ancestor", and never written."""

        out = []
        for owner in [*reversed(self.ancestors(track.id)), track.id]:
            scope = "track" if owner == track.id else "ancestor"
            mine = [r for r in self.records if r["type"] == "memory" and r.get("track") == owner]
            superseded = {r["supersedes"] for r in mine if r.get("supersedes")}
            for r in sorted(mine, key=lambda r: r["ts"], reverse=True):
                status = "superseded" if r["id"] in superseded else "retired" if self.acked("record", r["id"]) \
                    else "stale" if self.cites_changed(r, self.tracks.get(owner)) else "current"
                entry = {"id": r["id"], "scope": scope, "track": owner, "kind": r["kind"], "text": r["text"],
                         "why": r.get("why"), "by": r["by"], "ts": r["ts"], "evidence": r.get("evidence", []),
                         "status": status}
                # WHY as the record says it, and only when it says it: the History tab draws an edge from these and
                # nothing else (docs/peps/0022; feedback_do_not_invent_undefined_relationships)
                for key in ("builds_on", "supersedes"):
                    if r.get(key):
                        entry[key] = r[key]
                out.append(entry)
        return out

    def cites_changed(self, record: dict, owner: Track | None) -> bool:
        """A gate the memory cites was evaluated one way when it was written and the other way now."""

        if owner is None:
            return False
        kpis, _gates, _series = self.merged(owner.folders)
        known = {e["id"]: e for e, _f in kpis if isinstance(e.get("id"), str)}
        entries = {gate["id"]: gate for gate, _f in self.gate_entries(owner.folders)}
        written = parse(record["ts"])
        for cite in record.get("evidence") or []:
            if not cite.startswith("gate:"):
                continue
            name = cite.split(":", 1)[1]
            # the gate's counted evaluations, one verdict per instant (K-02, K-03), as its ladder reads them
            instants = rules.gate_instants(self.gate_points(owner.folders, entries.get(name) or {"id": name}, known))
            then = [i for i in instants if parse(i["t"]) <= written]
            if then and instants and then[-1]["pass"] is not instants[-1]["pass"]:
                return True
        # a cited test or feature: the clean spec runs then and now (core lane F, records.py)
        from .records import spec_cites_changed  # noqa: PLC0415

        return spec_cites_changed(owner.folders, record)

    def claims(self, track: Track, info: dict) -> list[dict]:
        out = []
        # WHY not a lease or a release (PEP 0016 §3): they are an issue's work state, shown on the issue with its
        # history; a done claim on an issue stays here, checked against main like any done claim
        for r in sorted((r for r in self.records if r["type"] == "claim" and r.get("track") == track.id
                         and r.get("kind") not in ("lease", "release")), key=lambda r: r["ts"], reverse=True):
            if r["kind"] == "done":
                check, why = self.check_claim(track, info, r.get("target") or {})
            else:
                check, why = "uncheckable", {"audit": "an audit claim carries a verdict, not a target",
                                             "note": "a note claim carries no target"}.get(r["kind"], "no target")
            out.append({"id": r["id"], "kind": r["kind"], "text": r["text"], "target": r.get("target"),
                        "verdict": r.get("verdict"),
                        "file": self.ref(track, r.get("file")) if r.get("file") else None,
                        "by": r["by"], "ts": r["ts"], "check": check, "why": why})
        return out

    def check_claim(self, track: Track, info: dict, target: dict) -> tuple[str, str]:
        """A done claim against what was measured: agrees, disagrees or unchecked (PEP 0011 §2.5)."""

        kind, name = target.get("kind"), target.get("id")
        if kind == "gate":
            gate = info["gates"].get(name)
            if gate is None or gate["pass"] is None:
                return "unchecked", "its target has no evaluation yet"
            return ("agrees" if gate["pass"] else "disagrees",
                    f"gate {gate['id']} last evaluated {'pass' if gate['pass'] else 'fail'}{failing_on(gate)} "
                    f"({gate['t']})")
        if kind == "kpi":
            latest = self.latest_value(track, name)
            if latest is None or target.get("op") in (None, "passes") or target.get("value") is None:
                return "unchecked", "its target has no evaluation yet"
            met = _compare(latest["value"], target["op"], float(target["value"]))
            return ("agrees" if met else "disagrees", f"kpi {name} is {latest['value']:g} ({rules.as_written(latest['t'])})")
        if kind == "need":
            need = next((n for n in info["needs"] if n["id"] == name), None)
            if need is None:
                return "unchecked", "its target has no evaluation yet"
            group = self.need_group(track, need)
            return ("agrees" if group in ("answered", "done", "defaulted") else "disagrees", f"need {name} is {group}")
        if kind == "issue":
            row = next((r for r in getattr(self, "issues", []) if r["id"] == name and track.id in (r["track"], *(r.get("tracks") or ()))), None)
            if row is None:
                return "unchecked", f"no issue {name} on this track"
            return ("agrees" if row["proof"]["state"] in ("green", "closed") else "disagrees",
                    f"issue {name} is {row['proof']['state']} on main: {row['proof']['why']}")
        # test and feature targets: the clean spec runs in the track's own folders (core lane F, records.py)
        from .records import check_spec_claim  # noqa: PLC0415

        return check_spec_claim(track.folders, target)

    def refs(self, track: Track) -> dict:
        data = track.data
        kpi_refs = []
        for folder in track.folders:
            kpi_refs.append({"folder": folder["ref"], **folder["refs"], "local_only": folder["local_only"]})
        # the spec producer's catalog and series, for its implicit Tests KPIs (kpis_of); its runs stay the Spec tab's
        for folder in track.spec_extra:
            if folder["catalog"]:
                kpi_refs.append({"folder": folder["ref"], **{k: v for k, v in folder["refs"].items() if k in ("catalog", "series")},
                                 "local_only": folder["local_only"]})
        reports = [ref for pattern in data.get("vibe-reports") or [] for ref in self.report_refs(track, pattern)]
        tabs = [{"title": t["title"], "ref": self.file_ref(track, t.get("path"), "vibe-tabs")}
                for t in data.get("vibe-tabs") or [] if isinstance(t, dict) and isinstance(t.get("title"), str)]
        out = {"note": self.ref(track, f"tracks/{track.id}.md"),
               "readme": self.file_ref(track, data.get("vibe-readme"), "vibe-readme"),
               "kpi": kpi_refs, "tabs": [t for t in tabs if t["ref"]], "reports": reports}
        names = self.local_names([out["readme"], *(t["ref"] for t in out["tabs"]), *reports,
                                  *(ref for k in kpi_refs for key, ref in k.items() if key not in ("folder", "local_only"))])
        if names:
            out["names"] = names
        return out

    def local_names(self, refs: Iterable[Any]) -> dict[str, str]:
        """``{ref: file name}`` for each host-local ref (``f/local/<key>[/<rest>]``): the file's own name, never a path.

        WHY (polish round K-09): a host-local ref is an opaque key by design (contract B: no absolute path in any ref),
        so the README's source and the Reports tab read 'f/local/<16 hex>'. The name rides beside the ref; an export
        drops both."""

        out: dict[str, str] = {}
        for ref in refs:
            if not isinstance(ref, str) or not ref.startswith("f/local/"):
                continue
            parts = ref.split("/")
            root = self.roots.get(parts[2]) if len(parts) > 2 else None
            if root is None:
                continue
            name = parts[-1] if len(parts) > 3 else Path(root["path"]).name
            if name:
                out[ref] = name
        return out

    def timeline(self, track: Track, info: dict) -> list[dict]:
        """At most TIMELINE_MAX entries, newest first: each session's churn folded per day (its starts, errors and
        ends, its subagents'), asks, headline points, gate changes, needs, producer and test runs, and what was said
        (styled apart by kind: ``claim``, ``memory``, ``answer``, ``edit``; an agent's names the agent)."""

        out: list[dict] = self.session_entries(track)
        for session in track.sessions:
            for ask in session.asks.values():
                out.append({"ts": ts(ask.at), "kind": "session", "text": f"asked: {ask.label}"})
        out += self.run_entries(track)
        head = info["headline"]
        # WHY a move is a changed value (polish round K-10): the Activity tab logged the same KPI value twice, a minute
        # apart; a point that repeats the value before it moved nothing. The first one is a move.
        moves, previous = [], object()
        for point in info["points"]:
            if point["value"] != previous:
                moves.append(point)
            previous = point["value"]
        for point in moves[-20:]:
            out.append({"ts": rules.as_written(point["t"]), "kind": "kpi", "text": f"{head['kpi']} = {point['value']:g}"})
        out += self.gate_changes(track, info)
        for need in info["needs"]:
            if need.get("created"):
                out.append({"ts": rules.as_written(need["created"]), "kind": "need", "text": f"need: {need['ask'][:120]}"})
        for r in self.records:
            if r.get("track") != track.id:
                continue
            kind = r["type"]
            text = r.get("text") or (f"{r.get('key')} → {json.dumps(r.get('value'), ensure_ascii=False)}"
                                     if r["type"] == "edit" else r["type"])
            if r["type"] == "relation":
                # PEP 0020: which two, and what was said of them
                what = f"not a {r.get('kind')}" if r.get("cleared") is True else r.get("kind")
                text = f"{what} · {r.get('a')} · {r.get('b')}"
            elif r["type"] == "feedback":
                # PEP 0018: the person's own words, which way they cut, and which row
                said = "withdrawn" if r.get("withdrawn") is True else (r.get("observed") or r.get("desired") or (
                    f"became {r['became']}" if isinstance(r.get("became"), str) else
                    "attached" if r.get("observed_media") or r.get("desired_media") else "edited"))
                text = f"{r.get('polarity') or 'feedback'} · {said} · {(r.get('target') or {}).get('id')}"
            elif r["type"] in ("spec", "iteration"):
                # PEP 0019: which item or candidate, what was done to it, and its words when it carries some
                what = "withdrawn" if r.get("withdrawn") is True else (
                    r["status"] if r.get("status") in ("deferred", "active") else r.get("kind"))
                words = r.get("statement") or r.get("title") or ""
                text = f"{r['type']} · {what} · {(r.get('target') or {}).get('id')}" + (f" · {words}" if words else "")
            if r["type"] in ("edit", "create", "answer", "accept", "reject", "ack") and "agent" in r["by"]:
                # WHY: an agent's verb is no longer refused (PEP 0011 §16), so the timeline says who made it
                text = f"{text} · by {r['by']['agent']}"
            out.append({"ts": r["ts"], "kind": kind, "text": str(text)[:200]})
        out.sort(key=lambda e: (parse(e["ts"]), e["kind"], e["text"]), reverse=True)
        return out[:TIMELINE_MAX]

    def session_entries(self, track: Track) -> list[dict]:
        """Session churn, one entry per session per day (a calendar day in Context.tz): how many started, errored and
        ended that day, and how many of its subagents started (a subagent folds into its top-level session's entry).
        A session is named by its title, else its sid, so a loop's hourly restarts under one title are one session
        here. The entry stands at the day's last churn.

        WHY (round 3): the 200-entry cap was filled with churn. On grasping, 67 rate-limit errors, 67 starts and 66
        ends of a loop's hourly sessions in 20 h left no room for a KPI move, a gate change or a need; on vibetracks,
        199 of the 200 entries were subagent starts named by raw sids."""

        by_sid = {s.sid: s for s in track.sessions}

        def top(session: Session) -> Session:
            seen, cursor = {session.sid}, session
            while cursor.parent and cursor.parent in by_sid and cursor.parent not in seen:
                seen.add(cursor.parent)
                cursor = by_sid[cursor.parent]
            return cursor

        groups: dict[tuple[str, str], dict[str, Any]] = {}
        for session in track.sessions:
            root = top(session)
            name = root.get("title") or root.sid
            sub = root is not session or is_subagent(session)
            if root is session and sub and isinstance(session.parent, str):
                name = session.parent              # its parent joined another track (or none): named by that parent
            marks: list[tuple[datetime, str, str | None]] = []
            if session.times:
                marks.append((parse(session.times[0]), "subagent" if sub else "start", None))
            if session.ended is not None and not sub:
                marks.append((session.ended, "end", None))
            if session.error:
                marks.append((session.error[0], "error", session.error[1]))
            for when, what, kind in marks:
                day = when.astimezone(self.zone).date().isoformat()
                group = groups.setdefault((name, day), {"last": when, "start": 0, "end": 0, "subagent": 0, "errors": {}})
                group["last"] = max(group["last"], when)
                if what == "error":
                    word = ERROR_WORDS.get(kind, str(kind).replace("_", " "))
                    group["errors"][word] = group["errors"].get(word, 0) + 1
                else:
                    group[what] += 1
        out = []
        for (name, _day), group in groups.items():
            parts = []
            if group["start"]:
                parts.append("started" if group["start"] == 1 else f"{group['start']} sessions started")
            if group["subagent"]:
                parts.append(_plural(group["subagent"], "subagent"))
            errors = group["errors"]
            if errors:
                total = sum(errors.values())
                kinds = ", ".join(word if len(errors) == 1 else f"{n} {word}" for word, n in sorted(errors.items()))
                parts.append(f"{'an error' if total == 1 else f'{total} errors'} ({kinds})")
            if group["end"]:
                parts.append("ended" if group["end"] == 1 else f"{group['end']} ended")
            out.append({"ts": ts(group["last"]), "kind": "session", "text": f"{name}: {', '.join(parts)}"})
        return out

    def run_entries(self, track: Track) -> list[dict]:
        """Producer runs and test runs (the runs tables of the track's folders and of its spec folder), one entry per
        folder per instant: a producer pass that writes its runs at one time is one entry. The newest RUN_ENTRIES of
        each kind; a run's time as written.

        WHY (round 3): the why named "a producer write" or "a test run" as the track's last activity while the
        Activity tab listed no such thing (tycoon-crm's three producer runs, scantunnel's and bernini3d's test runs):
        a run that changed no value made no KPI move."""

        spec = {id(f) for f in track.spec_folders}
        groups: dict[tuple[int, datetime], tuple[dict, list[dict]]] = {}
        seen: set[int] = set()
        for folder in [*track.folders, *track.spec_extra]:
            if id(folder) in seen or not self.is_activity(folder):
                continue
            seen.add(id(folder))
            for run in folder["runs"]:
                groups.setdefault((id(folder), parse(run["t"])), (folder, []))[1].append(run)
        produced, tested = [], []
        for (_fid, when), (folder, runs) in groups.items():
            first = runs[0]
            if id(folder) in spec:
                for run in runs:
                    facets = run.get("facets") if isinstance(run.get("facets"), dict) else {}
                    metrics = run.get("metrics") if isinstance(run.get("metrics"), dict) else {}
                    counts = f"{int(metrics.get('passed') or 0)} passed, {int(metrics.get('failed') or 0)} failed"
                    skipped = int(metrics.get("skipped") or 0)
                    text = (f"test run {facets.get('suite') or 'a suite'} ({facets.get('channel') or 'lane'}): {counts}"
                            + (f", {skipped} not run" if skipped else ""))
                    tested.append((when, {"ts": rules.as_written(run["t"]), "kind": "run", "text": text}))
                continue
            where = f"{Path(folder['ref']).name} (on this machine only)" if folder["local_only"] else folder["ref"]
            text = (f"producer run {first.get('run_id')} in {where}" if len(runs) == 1
                    else f"producer run: {len(runs)} runs in {where}")
            produced.append((when, {"ts": rules.as_written(first["t"]), "kind": "run", "text": str(text)[:200]}))
        newest = lambda rows: [entry for _when, entry in sorted(rows, key=lambda r: r[0], reverse=True)[:RUN_ENTRIES]]  # noqa: E731
        return newest(produced) + newest(tested)

    def gate_changes(self, track: Track, info: dict) -> list[dict]:
        """Timeline entries for gates: one when a gate's verdict changes, its first evaluation included; more than
        GATE_FOLD changes at one time fold into one entry, "N gates evaluated: x pass, y fail".

        WHY (fix round C-10): every gate's latest evaluation was an entry, so a bench with ~200 per-check gates filled
        the 200-entry timeline (all but one of its KPI moves pushed out) and said nothing had changed."""

        kpis, _gates, _series = self.merged(track.folders)
        known = {e["id"]: e for e, _f in kpis if isinstance(e.get("id"), str)}
        entries = {gate["id"]: gate for gate, _f in self.gate_entries(track.folders)}
        # Each history is a series of verdicts, one per instant, from the gate's counted points only (K-02): the
        # evaluations at one instant read as their worst, naming the slices that failed (K-03).
        # WHY a gate read per line changes per line (VT-076): its lines' evaluations interleave, so one series per
        # gate would log "fail, pass, fail" each time two platforms disagree; each line is its own series, named
        # "<gate> (<facet> <value>)", and a gate's other evaluations stay the gate's
        histories: list[tuple[str, list[dict]]] = []
        for gid, gate in info["gates"].items():
            points = self.gate_points(track.folders, entries.get(gid) or {"id": gid}, known)
            facet = self.gate_facet(track, gid) if gate.get("lines") is not None else None
            if not facet:
                histories.append((gid, rules.gate_instants(points)))
                continue
            by_line: dict[str, tuple[Any, list[dict]]] = {}
            rest = []
            for point in points:
                ok, value = rules.on_line(point, facet)
                if ok:
                    by_line.setdefault(rules.line_key(value), (value, []))[1].append(point)
                else:
                    rest.append(point)
            for value, mine in by_line.values():
                histories.append((f"{gid} ({facet} {value})",
                                  [{**i, "sliced": False} for i in rules.gate_instants(mine)]))
            if rest:
                histories.append((gid, rules.gate_instants(rest)))
        at: dict[datetime, tuple[str, list[tuple[str, dict]]]] = {}
        for name, instants in sorted(histories, key=lambda pair: pair[0]):
            unset = previous = object()
            for instant in instants:
                if previous is unset or instant["pass"] != previous:
                    at.setdefault(parse(instant["t"]), (instant["t"], []))[1].append((name, instant))
                previous = instant["pass"]
        out = []
        for _when, (when, changed) in at.items():
            when = rules.as_written(when)
            if len(changed) > GATE_FOLD:
                passed = sum(1 for _g, i in changed if i["pass"] is True)
                failed = sum(1 for _g, i in changed if i["pass"] is False)
                rest_n = len(changed) - passed - failed
                out.append({"ts": when, "kind": "gate", "text": f"{len(changed)} gates evaluated: {passed} pass, "
                                                                 f"{failed} fail" + (f", {rest_n} not evaluated" if rest_n else "")})
            else:
                out += [{"ts": when, "kind": "gate", "text": rules.gate_change_text(name, instant)}
                        for name, instant in changed]
        return out

    def gate_facet(self, track: Track, gate_id: str) -> str | None:
        """The lines_by facet of the KPI a gate applies to, when it has one (VT-076)."""

        kpis, gates, _series = self.merged(track.folders)
        gate = next((g for g in gates if g.get("id") == gate_id), {})
        entry = next((e for e, _f in kpis if e.get("id") == gate.get("applies_to")), None)
        return rules.lines_facet(entry)


def failing_on(gate: dict) -> str:
    """`` on <what fails>`` for a gate read per line (VT-076: which lines fail; it reads as its worst line) or per slice
    (K-03: which slices failed at its newest evaluation); else empty."""

    failing = [str(line["value"]) for line in gate.get("lines") or [] if line["pass"] is False]
    if not failing and isinstance(gate.get("slices"), dict):
        failing = [rules.slice_name(cut) for cut in gate["slices"].get("fail") or []]
        more = gate["slices"].get("fail_omitted") or 0
        if failing and more:
            failing.append(f"{more} more")
    return f" on {', '.join(failing)}" if failing else ""


def role_why(why: str, points: list[dict], role: dict) -> str:
    """The improving why, naming the KPI's declared headline_role when it has one (PEP 0011 §2.6: every why names
    the declared parameter it used). WHY (fix round C-05): a lane-only series under headline_role release read "no
    measurement yet", which hid that 30 points exist and that the role is what leaves them out."""

    name, uncounted = role.get("role"), role.get("uncounted") or 0
    if not name:
        return why
    others = f"; {_plural(uncounted, 'other point')} not counted" if uncounted else ""
    if not points:
        return f"no {name} measurement yet (headline_role {name}{others})"
    return f"{why} (headline_role {name}{others})"


MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def cadence_words(seconds: float) -> str:
    """A cadence as plain words after "every": ``15 min`` under an hour, else ``2 h`` (``1.5 h``)."""

    if seconds < 3600:
        return f"{max(1, round(seconds / 60))} min"
    return f"{seconds / 3600:g} h"


def measured_of(points: list[dict]) -> list[dict]:
    """The counted points without the running one: best, change, trend and improving read finished periods only."""

    return [p for p in points if not rules.is_partial(p)]


def running_of(point: dict) -> dict:
    """``{"partial": true, "as_of": <labels.as_of as written>}`` for a running point, else nothing. WHY absent, never
    false: every existing track file stays byte for byte what it was. ``as_of`` is left out when it is not a time in
    the state schemas' form."""

    if not rules.is_partial(point):
        return {}
    as_of = point["labels"].get("as_of")
    return {"partial": True, **({"as_of": as_of} if isinstance(as_of, str) and rules.RFC3339.match(as_of) else {})}


def latest_of(point: dict) -> dict:
    """A KPI row's (or a line's) ``latest``: the newest counted point, marked when it is a running value."""

    return {"t": rules.as_written(point["t"]), "value": point["value"], "status": point.get("status"),
            "n": point.get("n"), "runs": run_count(point), **running_of(point)}


def run_count(point: dict) -> int | None:
    """How many runs a KPI point was computed from: its ``source.run_ids``, or None when it names none (contract D).
    WHY apart from ``n``: n is the point's sample size (N checks), never its run count (1 run); the tile said
    "computed from N runs" (fix round C-09)."""

    ids = (point.get("source") or {}).get("run_ids") if isinstance(point.get("source"), dict) else None
    return len(ids) if isinstance(ids, list) and ids else None


def _history_grid(path: Path) -> dict | None:
    """A ``vt-spec-history-grid/1`` file as read, or None when it is absent, unreadable or another schema."""

    try:
        grid = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
    except (OSError, ValueError):
        return None
    return grid if isinstance(grid, dict) and grid.get("schema") == "vt-spec-history-grid/1" else None


def ledger(repo: str, members: list[tuple[str, dict[str, str], Any, dict | None]]) -> dict:
    """One repo's commit ledger (PEP 0012 §3) from its child tracks ``(track id, {suite: title}, vibe-spec branch,
    grid or None)``: the commits of every grid by sha (oldest first, by commit time), a column per child suite, each
    cell the suite's state at that commit (green, broken, flaky_only, undecided; no run, no cell), and per column:

    - ``first_bad``: only while the column is broken NOW (its newest decided commit is broken), the oldest commit of
      that run of broken states; ``first_bad_bounded`` says whether a decided green or flaky_only commit precedes it in
      the window. WHY (coordinator, round 3, on bam_ruckig's real replay): a run already red at the window's oldest
      commit has no known start, and "first bad commit" there would claim one;
    - ``broke_at`` and ``fixed_at``: when the newest broken run has ended, where it began and the decided commit that
      ended it (green, or flaky_only: neither is broken); ``broke_at_bounded``, the same rule as first_bad_bounded.

    A cell is a suite's state at a commit where it had a counted run; a commit with no run in that suite has no cell.

    A commit with no state for a column, or an undecided one, does not end a run; green or flaky_only does (the rule of
    vibetracks/spec/grid.py's first red). WHY first_bad only for current breakage (coordinator, round 2): a "first bad
    commit" on a column that is green again reads as a live alarm about something already fixed, which is not a
    truthful rendering; the fixed run stays visible as broke_at / fixed_at, said quietly. WHY a union and not one grid: each child records only its own suites, and
    "if we already tracking the commits then that is just a view over that data" (Zach, 2026-10-25)."""

    commits: dict[str, dict] = {}
    columns: list[dict] = []
    cells: dict[str, dict[str, str]] = {}
    branch = None
    for track_id, titles, declared, grid in members:
        rows = [c for c in (grid or {}).get("commits") or [] if isinstance(c, dict) and isinstance(c.get("sha"), str)]
        branch = branch or (grid or {}).get("branch") or (declared if isinstance(declared, str) else None)
        suites = list(titles) + sorted({s for c in rows for s in c.get("suites") or {}} - set(titles))
        columns += [{"track": track_id, "suite": s, "title": titles.get(s, s)} for s in suites]
        for c in rows:
            text = lambda key: c.get(key) if isinstance(c.get(key), str) else None  # noqa: E731
            commits.setdefault(c["sha"], {"sha": c["sha"], "title": text("title"),
                                          "t": text("t") if _parse_or_none(c.get("t")) else None, "author": text("author")})
            for suite, entry in (c.get("suites") or {}).items():
                # WHY no cell without a counted run (round 4, rig's real ledger): the producer writes every declared
                # suite at every commit, "undecided" with no run_ids where none ran, which drew "?" (infra) on commits
                # never tested; no run is an empty cell, as the fixture's untested commit is
                ran = bool(entry.get("run_ids")) or entry.get("state") in ("green", "broken", "flaky_only") \
                    if isinstance(entry, dict) else False
                if ran and entry.get("state") in LEDGER_STATES:
                    cells.setdefault(c["sha"], {})[f"{track_id}/{suite}"] = entry["state"]
    seen = {sha: i for i, sha in enumerate(commits)}
    order = sorted(seen, key=lambda sha: (_parse_or_none(commits[sha]["t"]) or datetime.min.replace(tzinfo=UTC),
                                          seen[sha]))
    first_bad: dict[str, str] = {}
    bounded: dict[str, bool] = {}
    broke_at: dict[str, str] = {}
    broke_bounded: dict[str, bool] = {}
    fixed_at: dict[str, str] = {}
    for column in columns:
        key, first, ended = f"{column['track']}/{column['suite']}", None, None
        for sha in reversed(order):                     # newest first
            here = cells.get(sha, {}).get(key)
            if here == "broken":
                first = sha
            elif here in ("green", "flaky_only"):
                if first is not None:
                    break                               # a decided commit before the run: its start is known
                ended = sha                             # the oldest decided commit after the run seen so far
        else:
            sha = None                                  # the window ran out inside the run (or never met one)
        if first is not None and ended is None:
            first_bad[key] = first
            bounded[key] = sha is not None
        elif first is not None:
            broke_at[key], fixed_at[key] = first, ended
            broke_bounded[key] = sha is not None
    return {"repo": repo, "branch": branch, "commits": [commits[sha] for sha in order], "columns": columns,
            "cells": {sha: cells[sha] for sha in order if sha in cells}, "first_bad": first_bad,
            "first_bad_bounded": bounded, "broke_at": broke_at, "broke_at_bounded": broke_bounded, "fixed_at": fixed_at}


def _compare(value: Any, op: str, bound: float) -> bool | None:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    return {">=": value >= bound, ">": value > bound, "<=": value <= bound, "<": value < bound,
            "==": value == bound}.get(op)


# ---------------------------------------------------------------- writing the bundle


def bundle_files(result: dict[str, Any]) -> dict[str, str]:
    """Published path -> text, for every file of the owner bundle."""

    files = {"bundle.json": dumps_doc(result["bundle"]), "state.json": dumps_doc(result["state"])}
    for tid, doc in result["tracks"].items():
        files[f"tracks/{tid}.json"] = dumps_doc(doc)
    return files


def write_bundle(result: dict[str, Any], out: Path) -> list[str]:
    """Writes the bundle into ``out``: a file only when its bytes change (bundle.json, which carries the compute time,
    on every pass), atomically (a temp file, then rename); a track file of a track that is gone is removed. Returns the
    paths it wrote."""

    files = bundle_files(result)
    written = []
    for rel, text in files.items():
        path = out / rel
        data = text.encode("utf-8")
        if path.is_file() and path.read_bytes() == data:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        # WHY a unique temp name: vt serve's tick thread and vt service may both write ~/.vibetracks/bundle
        fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            os.replace(tmp, path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        written.append(rel)
    tracks = out / "tracks"
    for path in sorted(tracks.glob("*.json")) if tracks.is_dir() else []:
        if f"tracks/{path.name}" not in files:
            path.unlink()
            written.append(f"tracks/{path.name} (removed)")
    return written


def compute(ctx: Context) -> dict[str, Any]:
    return State(ctx).compute()


# ---------------------------------------------------------------- host-local roots (PEP 0011 contract B)


def local_key(path: str | os.PathLike[str]) -> str:
    """A host-local root's key: the first 16 hex of sha256 over its realpath as a POSIX string (UTF-8), lowercase."""

    return hashlib.sha256(Path(os.path.realpath(path)).as_posix().encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True)
class LocalRoot:
    """A folder or file a note vt state reads declares on this host (vibe-kpi, vibe-readme, vibe-tabs, vibe-reports
    as ``{local}`` or ``{repo, path}``; vibe-history as ``{repo, path}``), which ``vt serve`` may map ``f/local/<key>[/<rest>]`` to."""

    key: str
    path: Path               # its realpath on this host
    kind: str                # "dir" (a vibe-kpi or vibe-history folder) or "file" (a readme, a tab, one report)
    tracks: tuple[str, ...]  # the notes that declare it


def local_roots(ctx: Context) -> dict[str, LocalRoot]:
    """Every host-local root the notes declare, by key. Pure: it reads the notes exactly as :func:`compute` does (the
    pinned writer's copy, in a configured space) and the declared paths' realpaths, nothing else. ``vibe-spec`` is
    never a root, and a root missing on this host is no root. WHY recomputed, never cached, by vt serve: a note edit
    that drops a root stops it being served on the next request."""

    st = State(ctx)
    st.read_notes()
    st.check_tree()
    for track in st.tracks.values():
        st.folders_of_local(track)
        data = track.data
        st.file_ref(track, data.get("vibe-readme"), "vibe-readme")
        for tab in data.get("vibe-tabs") or []:
            if isinstance(tab, dict):
                st.file_ref(track, tab.get("path"), "vibe-tabs")
        for pattern in data.get("vibe-reports") or []:
            if isinstance(pattern, dict):
                st.report_refs(track, pattern)
        folders = data.get("vibe-history")
        for entry in folders if isinstance(folders, list) else [folders] if folders is not None else []:
            if isinstance(entry, dict) and isinstance(entry.get("repo"), str):
                st.local_root(track, entry, "dir", "vibe-history")
    # PEP 0023: the feedback notes and their attachments: the page reads a note's raw text, and the watcher follows it, as any local folder
    for folder in feedback_notes.folders(ctx.feedback_folder, {space.name: space.path for space in ctx.spaces}):
        for root in (folder, feedback_notes.attachments_of(folder)):
            if root.is_dir():
                real = os.path.realpath(root)
                st.roots.setdefault(local_key(real), {"path": real, "kind": "dir", "tracks": set()})
    # PEP 0034: the release notes, so the page reads a note's text and the watcher follows the folder
    for folder in release_notes.folders(ctx.releases_folder, {space.name: space.path for space in ctx.spaces}):
        if folder.is_dir():
            real = os.path.realpath(folder)
            st.roots.setdefault(local_key(real), {"path": real, "kind": "dir", "tracks": set()})
    return {key: LocalRoot(key, held["path"], held["kind"], tuple(sorted(held["tracks"])))
            for key, held in sorted(st.roots.items())}


# ---------------------------------------------------------------- the command


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vt state", description="Fold the spaces into the owner bundle (PEP 0011).")
    parser.add_argument("--json", action="store_true", help="print state.json (or --track's file) on stdout")
    parser.add_argument("--track", help="with --json: print this track's tracks/<id>.json instead")
    parser.add_argument("--out", type=Path, help="write the bundle here (default: ~/.vibetracks/bundle unless --json)")
    parser.add_argument("--config", type=Path, help="config.toml (default: $VT_HOME or ~/.vibetracks)")
    parser.add_argument("--now", help="compute as of this RFC 3339 time (tests, replays)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    now = rules.parse_ts(args.now).astimezone(UTC) if args.now else None
    ctx = load_context(args.config, now)
    if ctx.host is None:
        print("vt state: no machine id (~/.folder-sync/host.json); run vt init", file=sys.stderr)
        return 2
    result = compute(ctx)
    if args.json:
        doc = result["tracks"].get(args.track) if args.track else result["state"]
        if doc is None:
            print(f"vt state: no track {args.track!r}", file=sys.stderr)
            return 1
        sys.stdout.write(dumps_doc(doc))
    out = args.out or (None if args.json else config_dir() / "bundle")
    if out is not None:
        written = write_bundle(result, out)
        print(f"vt state: {len(result['tracks'])} tracks -> {out} ({len(written)} files written)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
