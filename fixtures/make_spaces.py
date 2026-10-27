#!/usr/bin/env python3
"""Write the synthetic golden spaces and the expected owner bundle (docs/peps/0011; core build plan step 0.3).

    python3 fixtures/make_spaces.py        (from the repo root; rewrites fixtures/spaces/ and fixtures/expected/,
                                            byte-identical on every run)

Inputs, all synthetic and already in this public repo:

- ``tests/fixtures/home/claude-fixa`` and ``proc``: one fake Claude Code account frozen at 2026-10-09 12:00 PDT. A small
  transcript reader below stands in for core lane B's adapter and turns it into ``vt-event/1`` lines and a ``vt-live/1``
  file. It reads what the home reads today (``vibetracks/activity/harness.py``): assistant lines are activity, an
  ``AskUserQuestion`` tool_use opens a question, its tool_result closes it, an ``isApiErrorMessage`` line ends the turn
  in an error. Lane B's own golden compares its events with these modulo ``id``.
- ``tests/fixtures/home/workspace``: the seven rule-case notes, migrated to ``vt-track/1`` with storybook's nesting
  (``storybook/scripts/make_fixtures.py``): t-subagent under t-busy, t-waiting under t-subagent.
- ``tests/fixtures/kpi/synthetic``: the synthetic bench, as t-claim's producer folder, cut at 2026-10-08 03:00 PDT (the
  time today's t-claim projection last wrote), so t-claim reads stale exactly as it does today.
- Written here: t-needs (a needs-only producer covering all six groups), t-paused (a person's verdict), the top-level
  track's note, the records, the shares, and a laptop that last synced at 18:02 PDT the evening before (read mode, "as
  of").

The expected bundle is computed below by applying PEP 0011's rules as written (§2.2 needs, §2.4 join, §2.6 state),
with the shared rule functions of ``vibetracks.core.rules``. No ``vt state`` exists yet to produce it, and
``build.py`` builds schemas, not bundles. Two rulers check it: ``HAND`` below, every track's verdicts entered by hand
from the PEP (the generator refuses to write a bundle that disagrees), and ``tests/test_fixture_spaces.py``, which
holds it against today's computed home (``storybook/fixtures/synthetic/home.json``) with the differences named in
``fixtures/README.md``.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(REPO))

from vibetracks.activity.derive import fmt_duration  # noqa: E402  (kept on purpose, PEP 0011 §9)
from vibetracks.core import rules  # noqa: E402

UTC = timezone.utc
NOW = datetime(2026, 10, 9, 19, 0, 0, tzinfo=UTC)          # 2026-10-09 12:00 PDT, the claude-fixa clock
DAY = timedelta(days=1)
WEEK = timedelta(days=7)
H1, H1_NAME = "b55e9683-7854-4121-a56a-9bae7c3ab1da", "ws"          # this host: the writer of both spaces
H2, H2_NAME = "0f1e2d3c-4b5a-4968-8776-5a4b3c2d1e0f", "laptop"      # a peer, last synced the evening before
PERSON = "owner@example.com"
VT = "0.4.0"
SOURCE = REPO / "tests" / "fixtures" / "home"
KPI_SOURCE = REPO / "tests" / "fixtures" / "kpi" / "synthetic"
KPI_CUT = datetime(2026, 10, 8, 10, 0, 0, tzinfo=UTC)          # 2026-10-08 03:00 PDT
SPACES = HERE / "spaces"
EXPECTED = HERE / "expected"
LABELS = {"needs_you": "Needs you", "error": "Error", "stale": "Stale", "working": "Working", "idle": "Idle",
          "paused": "Paused", "done": "Done", "archived": "Archived"}
HEALTH = {"needs_you": "yellow", "error": "red", "stale": "red", "working": "green", "idle": "green",
          "paused": "none", "done": "none", "archived": "none"}
ROLLUP_ORDER = ("needs_you", "error", "stale", "working", "idle")
ERROR_WORDS = {"rate_limit": "rate limit", "auth": "not signed in", "overloaded": "API overloaded",
               "invalid_request": "invalid request", "other": "API error"}

#: The verdicts entered by hand from PEP 0011 (§2.6) for this clock: (state word, rule, moving, improving, waiting).
#: The computed bundle must agree, or nothing is written.
HAND = {
    "side-project": ("idle", "idle", "moving", None, 0),
    "fixture-robotics": ("working", "recent", "moving", "improving", 0),
    "t-waiting": ("needs_you", "waiting", "moving", None, 1),
    "t-ratelimit": ("error", "error_entry", "moving", None, 0),
    "t-stale": ("working", "recent", "moving", None, 0),
    "t-busy": ("working", "busy", "moving", None, 0),
    "t-openask": ("needs_you", "open_question", "moving", None, 1),
    "t-subagent": ("idle", "idle", "moving", None, 0),
    "t-claim": ("stale", "stale", "still", "improving", 0),
    "t-needs": ("needs_you", "needs", "moving", None, 3),
    "t-paused": ("paused", "person", "still", None, 0),
    "t-history-parent": ("stale", "stale", "still", None, 0),
    "t-history": ("stale", "stale", "still", None, 0),
}
#: The commit ledger's verdicts entered by hand from PEP 0012 §1 and §3 for the frozen view grid
#: (tests/fixtures/history/history_grid.json): the suite is broken from the 9th commit on, the 8th never ran, and it is
#: still broken at the newest commit, so first_bad names the 9th, bounded (the 7th was green before it), and no run has
#: been fixed (no broke_at / fixed_at).
HAND_LEDGER = {"t-history-parent": {"first_bad": {"t-history/tests": "09aaaaaaaaaa"},
                                    "first_bad_bounded": {"t-history/tests": True}, "broke_at": {},
                                    "broke_at_bounded": {}, "fixed_at": {}}}
#: The spec producer's health KPIs (PEP 0012 §2.2) for the 12-commit scenario: 5 green, 4 broken, 1 flaky only of 10
#: decided commits; the median time to signal 19 min; one flaky test. A declared vibe-spec contributes them to the track
#: as its "Tests" group without a vibe-kpi entry, never as its headline.
HEALTH_T = "2026-10-08T12:00:00Z"
HEALTH_VALUES = [("main_green", 0.5, 10), ("red_broken", 0.4, 10), ("red_flaky_only", 0.1, 10),
                 ("time_to_signal_min", 19.0, 8), ("flaky_tests", 1, 3)]
HEALTH_CATALOG = {"schema": "vt-kpi-catalog/1", "unit_of_iteration": "run", "gates": [], "kpis": [
    {"id": "main_green", "title": "Main commits green", "unit": "", "direction": "higher", "level": 0, "parent": None,
     "target": 1.0, "headline_role": "release", "aggregate": None, "format": "percent",
     "description": "green / (green + broken + flaky_only) over the newest first-parent commits"},
    {"id": "red_broken", "title": "Red because broken", "unit": "", "direction": "lower", "level": 1,
     "parent": "main_green", "target": 0, "headline_role": "release", "aggregate": None, "format": "percent",
     "description": "broken / decided commits"},
    {"id": "red_flaky_only", "title": "Red only because of a flake", "unit": "", "direction": "lower", "level": 1,
     "parent": "main_green", "target": 0, "headline_role": "release", "aggregate": None, "format": "percent",
     "description": "flaky_only / decided commits"},
    {"id": "time_to_signal_min", "title": "Time to signal, median", "unit": "min", "direction": "lower", "level": 1,
     "parent": "main_green", "target": None, "headline_role": "release", "aggregate": None,
     "description": "median of (first live counted run start - commit time) over decided commits"},
    {"id": "flaky_tests", "title": "Flaky tests", "unit": "", "direction": "lower", "level": 1,
     "parent": "main_green", "target": 0, "headline_role": "release", "aggregate": None,
     "description": "tests with at least one flaky cell in the window"}]}


def health_points() -> list[dict]:
    return [{"schema": "vt-kpi-point/1", "kpi": kpi, "t": HEALTH_T, "value": value, "n": n, "status": "measured",
             "labels": {"role": "release"}, "source": {"code_sha": "12aaaaaaaaaa"}} for kpi, value, n in HEALTH_VALUES]


#: The "Tests" group each track's file must carry, entered by hand: (kpi, latest value, n), in catalog order. Only
#: t-history declares vibe-spec with a catalog; its parent gets none (a ledger, not KPIs).
HAND_TESTS = {"t-history": [("main_green", 0.5, 10), ("red_broken", 0.4, 10), ("red_flaky_only", 0.1, 10),
                            ("time_to_signal_min", 19.0, 8), ("flaky_tests", 1, 3)]}
#: The frozen view grid (PEP 0012 §5, views), copied byte for byte into t-history's spec folder.
HISTORY_SOURCE = REPO / "tests" / "fixtures" / "history" / "history_grid.json"


def ts(when: datetime) -> str:
    return rules.fmt_ts(when)


def parse(value: str) -> datetime:
    return rules.parse_ts(value).astimezone(UTC)


def eid(*parts: str) -> str:
    """A stable id from the agent's own key (PEP 0011 §2.3): re-running changes nothing."""

    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()[:16]


def dumps_line(value: dict) -> str:
    return json.dumps(value, ensure_ascii=False) + "\n"


def dumps_doc(value: Any) -> str:
    return json.dumps(value, indent=1, ensure_ascii=False) + "\n"


# ---------------------------------------------------------------- 1. claude-fixa -> sessions (the lane B stand-in)


@dataclass
class Session:
    sid: str
    host: str
    account: str
    kind: str
    cwd: str
    branch: str | None
    title: str | None
    parent: str | None = None
    model: str | None = None
    activity: list[datetime] = field(default_factory=list)          # assistant lines
    prompts: list[tuple[datetime, str, str]] = field(default_factory=list)   # (when, prompt id, by)
    asks: list[dict] = field(default_factory=list)                   # {id, at, kind, label, text, closed}
    error: tuple[datetime, str, datetime | None] | None = None       # (when, kind, resets)
    turn_ended: datetime | None = None
    ended: bool = False
    open: list[dict] = field(default_factory=list)
    pid_live: bool = False
    status: str | None = None
    status_at: datetime | None = None
    waiting_for: str | None = None
    extra: list[dict] = field(default_factory=list)                  # hand-made lines (newer peer, etc.)
    tokens_at: datetime | None = None                                # the beat that carries a newer vt's field
    incarnation: str = ""


def read_transcript(path: Path, session: Session) -> None:
    open_asks: dict[str, dict] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        row = json.loads(raw)
        if row.get("type") == "custom-title":
            session.title = row["customTitle"]
            continue
        when = parse(row["timestamp"]) if "timestamp" in row else None
        message = row.get("message") if isinstance(row.get("message"), dict) else {}
        content = message.get("content")
        if row.get("type") == "user" and isinstance(content, str):
            session.prompts.append((when, row["promptId"], "agent" if session.kind == "subagent" else "human"))
        elif row.get("type") == "user" and isinstance(content, list):
            for item in content:
                if item.get("type") == "tool_result" and item.get("tool_use_id") in open_asks:
                    open_asks.pop(item["tool_use_id"])["closed"] = when
        elif row.get("type") == "assistant":
            session.activity.append(when)
            if isinstance(message.get("model"), str) and not message["model"].startswith("<"):
                session.model = message["model"]
            if row.get("isApiErrorMessage"):
                resets = (row.get("quotaLimits") or {}).get("resetsAt")
                kind = {"rate_limit": "rate_limit", "authentication_failed": "auth", "server_error": "overloaded",
                        "invalid_request": "invalid_request"}.get(row.get("error"), "other")
                session.error = (when, kind, datetime.fromtimestamp(resets, UTC) if resets else None)
            for item in content if isinstance(content, list) else []:
                if item.get("type") == "tool_use" and item.get("name") == "AskUserQuestion":
                    question = item["input"]["questions"][0]
                    ask = {"id": item["id"], "at": when, "kind": "question", "label": question["header"][:40],
                           "text": question["question"][:120], "closed": None}
                    session.asks.append(ask)
                    open_asks[item["id"]] = ask


def claude_fixa() -> list[Session]:
    account = SOURCE / "claude-fixa"
    proc = SOURCE / "proc"
    files = {}
    for path in sorted((account / "sessions").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        files[data["sessionId"]] = data
    sessions: list[Session] = []
    for transcript in sorted((account / "projects").glob("*/*.jsonl")):
        native = transcript.stem
        first = json.loads(next(line for line in transcript.read_text(encoding="utf-8").splitlines() if '"timestamp"' in line))
        info = files.get(native)
        sid = f"claude-code:{native}"
        session = Session(sid=sid, host=H1, account="fixa", kind=(info or {}).get("kind", "interactive"),
                          cwd=first["cwd"], branch=first["gitBranch"], title=(info or {}).get("name"))
        read_transcript(transcript, session)
        if info:
            stat = proc / str(info["pid"]) / "stat"
            # process proof: the pid is alive with the start time the session file recorded (1008 is a reused pid)
            session.pid_live = stat.is_file() and stat.read_text().split(") ", 1)[1].split()[19] == info["procStart"]
            session.status = info["status"]
            session.status_at = datetime.fromtimestamp(info["statusUpdatedAt"] / 1000, UTC)
            session.waiting_for = info.get("waitingFor")
            session.incarnation = info["procStart"]
            links = [{"label": "Open in Claude", "href": f"claude://code/continue?session={info['hostSessionId']}"}]
            if info.get("bridgeSessionId"):
                links.append({"label": "Remote control", "href": f"https://claude.ai/code/{info['bridgeSessionId']}"})
            session.open = links
        session.open = session.open + [{"label": "Resume", "command": f"claude --resume {native}"}]
        session.incarnation = session.incarnation or ts(session.prompts[0][0])
        if not session.pid_live:
            session.ended = True
        elif session.status == "idle" and session.error is None:
            # The transcripts carry no end_turn line; an idle status file means the turn ended at the last entry.
            session.turn_ended = max(session.activity)
        if session.pid_live and session.status == "waiting":
            session.asks.append({"id": f"status-{info['pid']}-waiting", "at": session.status_at, "kind": "input",
                                 "label": (session.waiting_for or "input")[:40], "text": None, "closed": None,
                                 "src": "status"})
        sessions.append(session)
        for agent_file in sorted((transcript.parent / native / "subagents").rglob("agent-*.jsonl")):
            line = json.loads(agent_file.read_text(encoding="utf-8").splitlines()[0])
            sub = Session(sid=f"{sid}/{line['agentId']}", host=H1, account="fixa", kind="subagent", cwd=line["cwd"],
                          branch=line["gitBranch"], title=None, parent=sid)
            read_transcript(agent_file, sub)
            sub.incarnation = ts(sub.prompts[0][0])
            sessions.append(sub)
    by_sid = {s.sid: s for s in sessions}
    for sub in (s for s in sessions if s.parent):
        parent = by_sid[sub.parent]
        # A subagent has no process of its own: while its parent lives and its transcript moved in the last 15 min the
        # adapter lists it as unsure (believed running, no proof); otherwise it is not listed.
        sub.pid_live = None if parent.pid_live and NOW - max(sub.activity) <= timedelta(minutes=15) else False
    return sessions


def laptop() -> list[Session]:
    """The peer: two sessions the evening before; its live file is stale at NOW, so both read "as of", never live."""

    start = datetime(2026, 10, 9, 0, 0, tzinfo=UTC)
    side = Session(sid="claude-code:22222222-0000-4000-8000-000000000001", host=H2, account="fixb", kind="interactive",
                   cwd="/home/fix/side", branch="claude/side-pane-x1", title="Side pane", model="claude-opus-5-5")
    side.prompts = [(start, "p-1", "human")]
    side.activity = [start + timedelta(minutes=m) for m in range(1, 40, 2)]
    side.turn_ended = side.activity[-1]
    side.open = [{"label": "Resume", "command": "claude --resume 22222222-0000-4000-8000-000000000001"}]
    side.incarnation = ts(start)
    # A newer vt on the laptop: one beat carries a field this vt doesn't know (kept, ignored), and one line has a type
    # it doesn't know (skipped, counted "newer than me").
    side.extra = [{"schema": "vt-event/1", "type": "tool.span", "at": side.activity[3], "tool": "Edit", "ms": 840}]
    side.tokens_at = side.activity[5]
    other = Session(sid="claude-code:22222222-0000-4000-8000-000000000002", host=H2, account="fixb", kind="interactive",
                    cwd="/srv/scratch", branch="main", title="Scratch", model="claude-opus-5-5")
    other.prompts = [(start + timedelta(minutes=49), "p-1", "human")]
    other.activity = [start + timedelta(minutes=50), start + timedelta(minutes=52)]
    other.turn_ended = other.activity[-1]
    other.open = [{"label": "Resume", "command": "claude --resume 22222222-0000-4000-8000-000000000002"}]
    other.incarnation = ts(other.prompts[0][0])
    for session in (side, other):
        session.pid_live = None
    return [side, other]


def events_of(session: Session) -> list[dict]:
    """The session as vt-event/1 lines, sorted by time; keys in the PEP's order (schema, id, ts, host, src, sid, type)."""

    log = "claude-code/log"

    def ev(event_type: str, key: str, when: datetime, src: str = log, **fields: Any) -> dict:
        return {"schema": "vt-event/1", "id": eid(session.sid, event_type, key), "ts": ts(when), "host": session.host,
                "src": src, "sid": session.sid, "type": event_type, **fields}

    out = [ev("session.start", session.incarnation, session.prompts[0][0], agent="claude-code", account=session.account,
              kind=session.kind, parent=session.parent, cwd=session.cwd, branch=session.branch, title=session.title,
              model=session.model, **({"open": session.open} if session.open else {}))]
    for when, prompt, by in session.prompts:
        out.append(ev("turn.start", prompt, when, turn=prompt, by=by))
    minutes: dict[datetime, list[datetime]] = {}
    for when in session.activity:
        minutes.setdefault(when.replace(second=0, microsecond=0), []).append(when)
    for minute, whens in sorted(minutes.items()):
        beat = ev("beat", ts(minute), minute + timedelta(minutes=1), t0=ts(min(whens)), t1=ts(max(whens)), n=len(whens))
        if session.tokens_at is not None and minute == session.tokens_at.replace(second=0, microsecond=0):
            beat["tokens"] = 812                                          # the newer peer's extra field
        out.append(beat)
    for ask in session.asks:
        src = "claude-code/status" if ask.get("src") == "status" else log
        opened = ev("ask.open", ask["id"], ask["at"], src, ask=ask["id"], kind=ask["kind"], label=ask["label"])
        if ask.get("text"):
            opened["text"] = ask["text"]                                  # this host opted in to --ask-text
        out.append(opened)
        if ask["closed"]:
            out.append(ev("ask.close", ask["id"], ask["closed"], ask=ask["id"], how="answered"))
    prompt = session.prompts[-1][1]
    if session.error:
        when, kind, resets = session.error
        out.append(ev("turn.end", prompt, when, turn=prompt, outcome="error",
                      error={"kind": kind, "resets_at": ts(resets) if resets else None}))
    elif session.turn_ended:
        out.append(ev("turn.end", prompt, session.turn_ended, turn=prompt, outcome="done"))
    if session.ended and session.kind != "subagent":
        last = max(session.activity)
        out.append(ev("session.end", session.incarnation, last, reason="unknown", last_seen=ts(last)))
    for extra in session.extra:
        out.append(ev(extra["type"], ts(extra["at"]), extra["at"],
                      **{k: v for k, v in extra.items() if k not in ("at", "type", "schema")}))
    return sorted(out, key=order)


def order(line: dict) -> tuple:
    return (line["ts"], line["type"] != "session.start", line["type"] == "session.end", line["id"])


LAPTOP_SEEN = datetime(2026, 10, 9, 1, 2, tzinfo=UTC)               # 18:02 PDT the evening before


def live_file(host: str, sessions: list[Session]) -> dict:
    """This host's live file 30 s before NOW (fresh); the laptop's from its last sync (stale at NOW, so its sessions
    read null: "as of", never live). As of that sync both laptop sessions were running."""

    mine = [s for s in sessions if s.host == host]
    if host == H1:
        at, name, os_name = NOW - timedelta(seconds=30), H1_NAME, "linux"
        open_ = sorted(s.sid for s in mine if s.pid_live is True)
        unsure = sorted(s.sid for s in mine if s.pid_live is None)
    else:
        at, name, os_name = LAPTOP_SEEN, H2_NAME, "darwin"
        open_, unsure = sorted(s.sid for s in mine), []
    return {"schema": "vt-live/1", "ts": ts(at), "ttl_s": 600, "host": host, "host_name": name, "os": os_name, "vt": VT,
            "adapters": [{"name": "claude-code", "ok": True, "problem": None, "sees_all": True, "open": open_,
                          "unsure": unsure}]}


# ---------------------------------------------------------------- 2. the notes, producers, records, shares

NOTE_BODY = "\n# {title}\n\n{purpose}\n"
NOTES = {
    "home": [
        ("side-project", {"vibe-title": "Side track", "vibe-priority": 1, "vibe-stall-hours": 48,
                          "vibe-sessions": {"branches": ["claude/side-*", "vt/side-project-*"]}},
         "A personal track whose only sessions ran on the laptop: read from the peer's copy, as of its last sync."),
    ],
    "work": [
        ("fixture-robotics", {"vibe-title": "Fixture Robotics", "vibe-priority": 0,
                              "vibe-goal": "Every rule case reads as designed",
                              "vibe-done-when": ["gate:gate.success_floor in t-claim"],
                              "vibe-headline": "sppm in t-claim",
                              "vibe-sessions": {"cwds": ["/home/fix"]}},
         "A top-level track with sub-tracks. Its number is read from t-claim; its own sessions join by cwd, the "
         "catch-all."),
        ("t-waiting", {"vibe-title": "Waiting fixture", "vibe-parent": "t-subagent", "vibe-priority": 1,
                       "vibe-stall-hours": 24, "vibe-sessions": {"branches": ["claude/t-waiting-*", "vt/t-waiting-*"]}},
         "The waiting fixture: a live session whose status file says waiting."),
        ("t-ratelimit", {"vibe-title": "Rate-limit fixture", "vibe-parent": "fixture-robotics", "vibe-priority": 2,
                         "vibe-stall-hours": 24,
                         "vibe-sessions": {"branches": ["claude/t-ratelimit-*", "vt/t-ratelimit-*"]}},
         "The rate-limit fixture: the last agent entry is a rate-limit card."),
        ("t-stale", {"vibe-title": "Stale fixture", "vibe-parent": "fixture-robotics", "vibe-priority": 3,
                     "vibe-stall-hours": 24, "vibe-sessions": {"branches": ["claude/t-stale-*", "vt/t-stale-*"]}},
         "The stale fixture: an ended session 30 h ago, and a lane subagent whose own branch names this track."),
        ("t-busy", {"vibe-title": "Busy fixture", "vibe-parent": "fixture-robotics", "vibe-priority": 4,
                    "vibe-stall-hours": 24, "vibe-sessions": {"branches": ["claude/t-busy-*", "vt/t-busy-*"]}},
         "The busy fixture: a live session in an open turn."),
        ("t-openask", {"vibe-title": "Open question fixture", "vibe-parent": "fixture-robotics", "vibe-priority": 5,
                       "vibe-stall-hours": 24, "vibe-sessions": {"branches": ["claude/t-openask-*", "vt/t-openask-*"]}},
         "The open question fixture: an ended session's unanswered question outranks a live session's newer actions."),
        ("t-subagent", {"vibe-title": "Subagent fixture", "vibe-parent": "t-busy", "vibe-priority": 6,
                        "vibe-stall-hours": 24,
                        "vibe-sessions": {"branches": ["claude/t-subagent-*", "vt/t-subagent-*"]}},
         "The subagent fixture: a parent session and its workflow agent join here; its builder joins t-stale by branch."),
        ("t-claim", {"vibe-title": "Claim fixture", "vibe-parent": "fixture-robotics", "vibe-priority": 7,
                     "vibe-stall-hours": 24, "vibe-goal": "Hold the success floor",
                     "vibe-done-when": ["gate:gate.success_floor"], "vibe-kpi": ["producers/syn"],
                     "vibe-readme": "tracks/t-claim/README.md",
                     "vibe-tabs": [{"title": "Wave notes", "path": "tracks/t-claim/wave-notes.html"}],
                     "vibe-reports": ["tracks/t-claim/reports/*.html"],
                     "vibe-sessions": {"branches": ["claude/t-claim-*", "vt/t-claim-*"]}},
         "The claim fixture: a frozen bench folder, claims that are checked, and audit rounds as claims."),
        ("t-needs", {"vibe-title": "Needs fixture", "vibe-parent": "fixture-robotics", "vibe-priority": 8,
                     "vibe-kpi": ["producers/needs-loop"]},
         "The needs fixture: a needs-only producer folder with one need in every group, and an agent's proposal."),
        ("t-paused", {"vibe-title": "Paused fixture", "vibe-parent": "fixture-robotics", "vibe-priority": 9,
                      "vibe-status": "paused", "vibe-sessions": {"branches": ["claude/t-paused-*", "vt/t-paused-*"]}},
         "The paused fixture: a person's verdict wins over everything computed."),
        ("t-history-parent", {"vibe-title": "History parent fixture", "vibe-parent": "fixture-robotics", "vibe-priority": 10,
                              "vibe-sessions": {"branches": ["claude/t-history-*", "vt/t-history-*"]}},
         "A parent track whose child declares vibe-spec: its Commits tab is the child's test history by commit."),
        ("t-history", {"vibe-title": "History fixture", "vibe-parent": "t-history-parent", "vibe-priority": 1,
                       "vibe-spec": {"repo": "local/fixture-history", "branch": "main",
                                     "suites": {"tests": {"runner": "pytest", "title": "Tests", "start": "tests"}}}},
         "The history fixture: a spec producer folder holding only the frozen view grid (12 first-parent commits)."),
    ],
}
README = """# Claim fixture: where the track stands

*Synthetic: written for the fixtures, not by a loop.*

One ruler, frozen before the wave: the success floor, read from the synthetic bench.

| Wave | Floor | Audit |
|---|---|---|
| W1 | fail | unsound |
| W2 | fail | sound with fixes |
"""
TAB = """<!doctype html><meta charset="utf-8"><title>Wave notes</title>
<style>body{font:14px system-ui;margin:16px}</style>
<h1>Wave notes</h1><p>A track's own page, sandboxed: synthetic content for the fixtures.</p>
"""
REPORT = """<!doctype html><meta charset="utf-8"><title>Wave 1</title><h1>Wave 1</h1><p>Synthetic report.</p>
"""
AUDITS = {"2026-10-08-claim-r1.md": "**UNSOUND: the ruler can be gamed.**\n\nSynthetic audit round 1.\n",
          "2026-10-08-claim-r2.md": "SOUND WITH FIXES: two minor findings.\n\nSynthetic audit round 2.\n"}


def note_text(track: str, keys: dict, purpose: str) -> str:
    import yaml

    front = {"vibe-track": 1, "vibe-id": track, **keys}
    return "---\n" + yaml.safe_dump(front, sort_keys=False, allow_unicode=True, width=120) + "---\n" + NOTE_BODY.format(
        title=keys["vibe-title"], purpose=purpose)


def needs_lines() -> list[dict]:
    def need(nid: str, t: str, ask: str, **extra) -> dict:
        return {"schema": "vt-need/1", "id": nid, "t": t, "ask": ask, **extra}

    t = "2026-10-09T15:00:00Z"
    return [
        need("n-done", "2026-10-08T15:00:00Z", "Keep the old ruler for one more wave?", created="2026-10-08T15:00:00Z",
             default={"text": "Keep it"}, blocking=False),
        need("n-blocking", t, "Which gripper for the first real pick?", created="2026-10-08T15:00:00Z",
             question_md="The bench can't climb the next rung until a gripper is picked.",
             recommendation_md="The soft gripper.", options=[{"id": "soft", "label": "Soft gripper", "recommended": True},
                                                             {"id": "rigid", "label": "Rigid gripper"}],
             default=None, blocking=True, evidence=["gate:gate.success_floor"]),
        need("n-nodefault", t, "Name the bench's second environment", created=None, default=None, blocking=False),
        need("n-waiting", t, "Retire the old ruler after wave 4?", created="2026-10-09T09:00:00Z",
             default={"text": "Retire it", "applies_when": "after wave 4"}, blocking=False),
        need("n-defaulted", t, "Which day is the bench window?", created="2026-10-07T00:00:00Z",
             default={"text": "Thursday", "applies_at": "2026-10-09T16:00:00Z"}, blocking=False),
        need("n-answered", t, "Ship the probe now?", created="2026-10-09T10:00:00Z", default={"text": "Yes"},
             blocking=False),
        need("n-done", "2026-10-09T15:30:00Z", "Keep the old ruler for one more wave?", created="2026-10-08T15:00:00Z",
             default={"text": "Keep it"}, blocking=False, closed="2026-10-09T15:30:00Z"),
    ]


BY_HUMAN = {"person": PERSON, "via": "cli"}
BY_PAGE = {"person": PERSON, "via": "page"}


def by_agent(sid: str) -> dict:
    return {"person": PERSON, "agent": "claude-code", "model": "claude-opus-5-5", "sid": sid, "via": "cli"}


def records(note_sha: dict[str, str]) -> list[dict]:
    claim_sid = "claude-code:11111111-0000-4000-8000-00000000000b"
    base = {"schema": "vt-record/1", "host": H1}
    return [
        {**base, "id": "rec-fixture-0002", "ts": "2026-10-08T11:00:00Z", "type": "memory", "track": "t-claim",
         "by": by_agent(claim_sid), "kind": "decision", "text": "The success floor gate reads success_rate, not sppm",
         "evidence": ["gate:gate.success_floor"]},
        {**base, "id": "rec-fixture-0004", "ts": "2026-10-08T11:00:30Z", "type": "claim", "track": "t-claim",
         "by": by_agent(claim_sid), "kind": "done", "text": "The success floor holds",
         "target": {"kind": "gate", "id": "gate.success_floor", "op": "passes"}},
        {**base, "id": "rec-fixture-0005", "ts": "2026-10-08T17:00:00Z", "type": "claim", "track": "t-claim",
         "by": BY_HUMAN, "kind": "audit", "text": "Audit round 1: the ruler can be gamed", "verdict": "fail",
         "file": "tracks/t-claim/audits/2026-10-08-claim-r1.md", "effort": "xhigh"},
        {**base, "id": "rec-fixture-0006", "ts": "2026-10-08T17:10:00Z", "type": "claim", "track": "t-claim",
         "by": BY_HUMAN, "kind": "audit", "text": "Audit round 2: sound with two minor findings", "verdict": "mixed",
         "file": "tracks/t-claim/audits/2026-10-08-claim-r2.md", "effort": "xhigh"},
        {**base, "id": "rec-fixture-0001", "ts": "2026-10-09T15:00:00Z", "type": "memory", "track": "fixture-robotics",
         "by": BY_HUMAN, "kind": "convention", "text": "Fixture tracks never point at real loop data",
         "why": "the repo is public"},
        {**base, "id": "rec-fixture-0003", "ts": "2026-10-09T16:00:00Z", "type": "memory", "track": "t-claim",
         "by": BY_HUMAN, "kind": "decision", "text": "The success floor reads success_rate at 55 %",
         "supersedes": "rec-fixture-0002"},
        {**base, "id": "rec-fixture-0008", "ts": "2026-10-09T17:00:00Z", "type": "answer", "track": "t-needs",
         "by": BY_PAGE, "of": {"kind": "need", "track": "t-needs", "id": "n-answered"}, "choice": "recommended"},
        {**base, "id": "rec-fixture-0009", "ts": "2026-10-09T17:30:00Z", "type": "edit", "track": "t-needs",
         "by": by_agent("claude-code:11111111-0000-4000-8000-000000000006"), "key": "vibe-goal",
         "value": "Every need group shows once", "base": note_sha["t-needs"]},
        {**base, "id": "rec-fixture-0007", "ts": "2026-10-09T18:00:00Z", "type": "claim", "track": "t-busy",
         "by": by_agent("claude-code:11111111-0000-4000-8000-000000000004"), "kind": "note",
         "text": "Busy is read from the turn events alone"},
    ]


# ---------------------------------------------------------------- 3. the expected bundle (PEP 0011's rules, applied)


@dataclass
class Track:
    id: str
    space: str
    data: dict
    sessions: list[Session] = field(default_factory=list)
    joins: dict[str, tuple[str, str | None]] = field(default_factory=dict)


def join(session: Session, tracks: dict[str, Track], joined: dict[str, str]) -> tuple[str | None, str, str | None]:
    """PEP 0011 §2.4 for what the fixtures hold (no binds, no hints): branch, then parent, then cwd, title, repo."""

    import fnmatch

    candidates = []
    for track in tracks.values():
        rules_ = track.data.get("vibe-sessions") or {}
        for pattern in rules_.get("branches", []):
            if session.branch and fnmatch.fnmatch(session.branch, pattern):
                candidates.append((track.id, "branch", pattern))
    if candidates:
        return candidates[0]
    if session.parent and session.parent in joined:
        return joined[session.parent], "parent", session.parent
    best = None
    for track in tracks.values():
        for prefix in (track.data.get("vibe-sessions") or {}).get("cwds", []):
            if session.cwd == prefix or session.cwd.startswith(prefix.rstrip("/") + "/"):
                if best is None or len(prefix) > len(best[2]):
                    best = (track.id, "cwd", prefix)
    if best:
        return best
    return None, "other", None


def worked(sessions: list[Session], since: datetime, until: datetime = NOW) -> int:
    times = [t for s in sessions for t in s.activity]
    return rules.worked_seconds(times, since, until)


def days() -> list[tuple[str, datetime, datetime]]:
    """The 7 calendar days (the fixtures pin UTC), today included: (date, start, end clipped at NOW)."""

    out = []
    for back in range(6, -1, -1):
        day = (NOW - timedelta(days=back)).date()
        start = datetime(day.year, day.month, day.day, tzinfo=UTC)
        out.append((day.isoformat(), start, min(start + DAY, NOW)))
    return out


def week(sessions: list[Session]) -> int:
    """worked_s_7d: the sum of the 7 days worked_daily lists (polish round K-11), never a rolling 168 h."""

    return sum(worked(sessions, start, end) for _day, start, end in days())


def live_unknown(sessions: list[Session]) -> list[str]:
    """K-07: a machine whose live file is past its ttl says nothing about what runs; the fixtures' laptop."""

    stale = {s.host for s in sessions if s.host == H2}
    return [f"the live file of {H2_NAME} is from {rules.fmt_at(LAPTOP_SEEN)}, past its ttl 600 s"] if stale else []


def last_activity(sessions: list[Session]) -> datetime | None:
    times = [t for s in sessions for t in s.activity]
    return max(times) if times else None


def open_asks(session: Session) -> list[dict]:
    """Asks of the last 7 days that are not closed. A dead session's (live False) permission, plan, input or auth asks
    close as gone; only a question stays, as "unanswered, session ended" (PEP 0011 §2.6)."""

    out = []
    for ask in session.asks:
        if ask["closed"] or NOW - ask["at"] > WEEK:
            continue
        if session.pid_live is False and ask["kind"] != "question":
            continue
        out.append(ask)
    return out


def session_word(session: Session) -> str:
    if open_asks(session):
        return "needs_you"
    if session.pid_live is False:
        return "ended"
    if session.pid_live is None:
        return "unknown"
    if session.error and (not session.activity or max(session.activity) <= session.error[0]):
        return "error"
    if busy(session) or NOW - max(session.activity) <= timedelta(seconds=rules.GAP_S):
        return "working"
    return "idle"


def busy(session: Session) -> bool:
    """A live session in an open turn: a turn.start with no turn.end after it."""

    return session.pid_live is True and session.error is None and session.turn_ended is None


def kpi_folder(space: Path, ref: str) -> dict:
    folder = space / ref

    def lines(name: str) -> list[dict]:
        path = folder / name
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.is_file() else []

    catalog = json.loads((folder / "kpi_catalog.json").read_text(encoding="utf-8")) if (folder / "kpi_catalog.json").is_file() else None
    return {"ref": ref, "catalog": catalog, "series": lines("kpi_series.jsonl"), "runs": lines("runs_table.jsonl"),
            "needs": lines("needs.jsonl")}


def waiting_of(track: Track, needs: list[dict], answered: set[str]) -> dict:
    asks = [(s, a) for s in track.sessions for a in open_asks(s)]
    counts = rules.need_counts(needs, NOW, answered)
    waiting_needs = [n for n in needs if rules.need_group(n, NOW, n["id"] in answered) in rules.WAITING_GROUPS]
    created = [parse(n["created"]) for n in waiting_needs if n.get("created")] + [a["at"] for _s, a in asks]
    parts = []
    live_asks = [a for s, a in asks if s.pid_live]
    if live_asks:
        labels = ", ".join(sorted({a["label"] for a in live_asks}))
        parts.append(f"{len(live_asks)} live session{'s' if len(live_asks) > 1 else ''} waiting ({labels})")
    ended_q = [a for s, a in asks if not s.pid_live]
    if ended_q:
        parts.append(f"{len(ended_q)} unanswered question{'s' if len(ended_q) > 1 else ''} (session ended)")
    if counts["waiting_on_you"]:
        parts.append(f"{counts['waiting_on_you']} need{'s' if counts['waiting_on_you'] > 1 else ''} "
                     f"({counts['blocking']} blocking)")
    return {"count": counts["waiting_on_you"] + len(asks), "blocking": counts["blocking"],
            "live": len(live_asks), "oldest": ts(min(created)) if created else None,
            "why": " · ".join(parts) if parts else "nothing waiting on you"}


def spec_producer(track: Track, spaces: dict[str, Path]) -> dict | None:
    """The note's spec folder (producers/spec-<slug>) when vibe-kpi does not list it: its writes are "a test run" and its
    catalog's KPIs the track's "Tests" group (PEP 0012 §2.2)."""

    spec = track.data.get("vibe-spec")
    if not isinstance(spec, dict):
        return None
    rel = f"producers/spec-{spec.get('slug') or track.id}"
    if rel in (track.data.get("vibe-kpi") or []) or not (spaces[track.space] / rel).is_dir():
        return None
    return kpi_folder(spaces[track.space], rel)


def newest_of(track: Track, folders: list[dict], spec: dict | None = None) -> tuple[datetime | None, str]:
    """The newest activity of the track itself and what it was: agent time (a beat), a producer write, or a test run
    (its spec folder's write)."""

    last = last_activity(track.sessions)
    writes = [(parse(w), "a producer write") for w in (rules.last_producer_write(f["series"], f["runs"], f["needs"])
                                                       for f in folders) if w]
    if spec is not None:
        w = rules.last_producer_write(spec["series"], spec["runs"], spec["needs"])
        writes += [(parse(w), "a test run")] if w else []
    write = max(writes, default=None)
    if last is not None and (write is None or last >= write[0]):
        return last, "agent time"
    return write if write is not None else (None, "")


def state_of(track: Track, folders: list[dict], needs: list[dict], answered: set[str],
             subtree: tuple[datetime | None, str] | None = None, spec: dict | None = None) -> dict:
    data = track.data
    status = data.get("vibe-status")
    stall = data.get("vibe-stall-hours", 24)
    out = lambda word, rule, why: {"word": word, "label": LABELS[word], "rule": rule, "why": why}  # noqa: E731
    if status in ("paused", "done", "archived"):
        return out(status, "person", f"marked {status} in the note (vibe-status)")
    reasons, rule_names = [], []
    waiting_live = [(s, a) for s in track.sessions for a in open_asks(s) if a["kind"] != "question" and s.pid_live]
    if waiting_live:
        detail = ", ".join(sorted({a["label"] for _s, a in waiting_live}))
        count = len({s.sid for s, _a in waiting_live})
        reasons.append(f"{count} live session{'s' if count > 1 else ''} waiting ({detail})")
        rule_names.append("waiting")
    questions = [a for s in track.sessions for a in open_asks(s) if a["kind"] == "question"]
    if questions:
        newest = max(questions, key=lambda a: a["at"])
        more = len(questions) - 1
        text = f"“{newest['text']}”" if newest.get("text") else f"({newest['label']})"
        reasons.append(f"unanswered question {text} (asked at {rules.fmt_at(newest['at'])})"
                       + (f" and {more} more" if more else ""))
        rule_names.append("open_question")
    counts = rules.need_counts(needs, NOW, answered)
    if counts["waiting_on_you"]:
        where = ", ".join(f["ref"] for f in folders if f["needs"])
        reasons.append(f"{counts['waiting_on_you']} need{'s' if counts['waiting_on_you'] > 1 else ''} waiting on you "
                       f"({counts['blocking']} blocking) in {where}")
        rule_names.append("needs")
    if reasons:
        return out("needs_you", "+".join(rule_names), " · ".join(reasons))
    errored = [s for s in track.sessions if s.error]
    last = last_activity(track.sessions)
    if errored:
        session = max(errored, key=lambda s: s.error[0])
        when, kind, resets = session.error
        if last is None or last <= when:
            why = f"last agent entry is an error at {rules.fmt_at(when)} · {ERROR_WORDS[kind]}"
            if resets is not None:
                why += (f" · resets at {rules.fmt_at(resets)}" if resets > NOW
                        else " · its reset has passed; not resumed since")
            return out("error", "error_entry", why)
    unknown = live_unknown(track.sessions)
    note = f" · live unknown ({'; '.join(unknown)})" if unknown else ""          # K-07
    own, source = newest_of(track, folders, spec)
    # a track with children: its stale rule reads the newest activity anywhere in its subtree (contract F)
    newest, where = subtree if subtree is not None else (own, source)
    if newest is None:
        return out("stale", "stale", f"no activity observed (vibe-stall-hours {stall:g})" + note)
    if NOW - newest > timedelta(hours=stall):
        return out("stale", "stale", f"no activity since {rules.fmt_at(newest)} ({where}; vibe-stall-hours {stall:g})"
                   + note)
    busy_n = sum(1 for s in track.sessions if busy(s))
    if busy_n:
        return out("working", "busy", f"{busy_n} live session{'s' if busy_n > 1 else ''} busy" + note)
    if own is not None and NOW - own <= timedelta(seconds=rules.GAP_S):
        return out("working", "recent", f"last activity at {rules.fmt_at(own)} ({source}), inside the 15-min gap "
                                         f"(vibe-stall-hours {stall:g})" + note)
    if own is None or newest > own:
        mine = f"its own last activity at {rules.fmt_at(own)} ({source}), past the 15-min gap" if own is not None \
            else "no activity of its own"
        return out("idle", "idle", f"{mine} · newest in its subtree at {rules.fmt_at(newest)} ({where}) · nothing open "
                                   f"· inside vibe-stall-hours {stall:g}" + note)
    return out("idle", "idle", f"last activity at {rules.fmt_at(own)} ({source}) · nothing open · past the 15-min "
                               f"gap, inside vibe-stall-hours {stall:g}" + note)


def headline_of(track: Track, folders: list[dict], computed: dict[str, dict]) -> tuple[dict | None, list[dict], dict | None]:
    """(headline, its headline points, its catalog entry); ' in <track>' reads the descendant's computed headline."""

    name = track.data.get("vibe-headline")
    if name and " in " in name:
        kpi, _, other = name.partition(" in ")
        source = computed[other]
        if source["headline"] and source["headline"]["kpi"] == kpi:
            return {**source["headline"], "track": other}, source["points"], source["entry"]
        return None, [], None
    for folder in folders:
        catalog = folder["catalog"] or {}
        entries = [k for k in catalog.get("kpis", []) if (k["id"] == name if name else k.get("level") == 0)]
        if entries:
            entry = entries[0]
            points = rules.headline_points([p for f in folders for p in f["series"]], entry["id"], entry.get("headline_role"))
            latest = points[-1] if points else None
            change = rules.improving(points, NOW, entry.get("direction"))
            delta = latest["value"] - change["from"] if latest and change["from"] is not None else None
            head = {"kpi": entry["id"], "title": entry.get("title"), "value": latest["value"] if latest else None,
                    "unit": entry.get("unit"), "status": latest.get("status") if latest else None,
                    "t": rules.as_written(latest["t"]) if latest else None, "delta_7d": delta,
                    "direction": entry.get("direction"), "target": entry.get("target"), "format": entry.get("format")}
            return head, points, entry
    return None, [], None


def kpis_of(folders: list[dict]) -> list[dict]:
    out, seen = [], set()
    series = [p for f in folders for p in f["series"]]
    for folder in folders:
        for entry in (folder["catalog"] or {}).get("kpis", []):
            if entry["id"] in seen or entry.get("level") is None:
                continue
            seen.add(entry["id"])
            points = rules.headline_points(series, entry["id"], entry.get("headline_role"))
            latest = points[-1] if points else None
            change = rules.improving(points, NOW, entry.get("direction"))
            values = [p["value"] for p in points]
            best = (min(values) if entry.get("direction") == "lower" else max(values)) if values else None
            out.append({"id": entry["id"], "title": entry.get("title"), "level": entry["level"], "unit": entry.get("unit"),
                        "direction": entry.get("direction"), "folder": folder["ref"],
                        "latest": {"t": rules.as_written(latest["t"]), "value": latest["value"],
                                   "status": latest.get("status"),
                                   "n": latest.get("n"), "runs": len((latest.get("source") or {}).get("run_ids") or [])
                                   or None} if latest else None,
                        "best": best, "change": latest["value"] - change["from"] if latest and change["from"] is not None else None,
                        "trend": change["word"], "target": entry.get("target"), "headline_role": entry.get("headline_role")})
            cuts = rules.slice_points(series, entry["id"], entry.get("headline_role")) if not entry.get("lines_by") else []
            if cuts:
                out[-1]["moving"] = rules.moving_slices(cuts, NOW, entry.get("direction"))      # K-08
    return out


def condition(cond: str, track: Track, gates: dict[str, dict], computed: dict[str, dict]) -> dict:
    body, _, other = cond.partition(" in ")
    kind, _, name = body.partition(":")
    source = computed[other]["gates"] if other else gates
    if kind == "gate":
        gate = source.get(name)
        if gate is None or gate["pass"] is None:
            return {"cond": cond, "met": None, "why": "not evaluated yet"}
        verdict = "pass" if gate["pass"] else "fail"
        return {"cond": cond, "met": gate["pass"], "why": f"{name}{' in ' + other if other else ''} last evaluated "
                                                          f"{verdict} ({gate['t']})"}
    return {"cond": cond, "met": None, "why": "not evaluated by the fixtures"}


def build_expected(spaces: dict[str, Path], sessions: list[Session], recs: list[dict]) -> dict[str, Any]:
    import yaml

    tracks: dict[str, Track] = {}
    for space, root in spaces.items():
        for path in sorted((root / "tracks").glob("*.md")):
            front = yaml.safe_load(path.read_text(encoding="utf-8").split("---")[1])
            tracks[front["vibe-id"]] = Track(front["vibe-id"], space, front)
    joined: dict[str, str] = {}
    other_sessions = 0
    for session in sorted(sessions, key=lambda s: (s.parent is not None, s.sid)):
        track, by, rule = join(session, tracks, joined)
        if track is None:
            other_sessions += 1
            continue
        joined[session.sid] = track
        tracks[track].sessions.append(session)
        tracks[track].joins[session.sid] = (by, rule)
    children: dict[str, list[str]] = {}
    for track in tracks.values():
        if track.data.get("vibe-parent"):
            children.setdefault(track.data["vibe-parent"], []).append(track.id)
    priority = lambda t: (tracks[t].data.get("vibe-priority", 99), t)  # noqa: E731
    answered = {r["of"]["id"] for r in recs if r["type"] == "answer" and "agent" not in r["by"]}
    answers = {r["of"]["id"]: r for r in recs if r["type"] == "answer"}

    computed: dict[str, dict] = {}
    # descendants first, so ' in <track>' reads a computed state
    order = sorted(tracks, key=lambda t: -len(ancestors(t, tracks)))
    for tid in order:
        track = tracks[tid]
        folders = [kpi_folder(spaces[track.space], ref) for ref in (track.data.get("vibe-kpi") or [])]
        needs = rules.latest_needs([n for f in folders for n in f["needs"]])
        # K-02..04: per folder (vibe-kpi order, each by its own order) over the union series, the folder named
        union = [p for f in folders for p in f["series"]]
        known = [k for f in folders for k in (f["catalog"] or {}).get("kpis", [])]
        gates = {g["id"]: {**g, "t": rules.as_written(g["t"]) if g["t"] else None, "folder": f["ref"]}
                 for f in folders if f["catalog"]
                 for g in rules.gate_verdicts({"gates": f["catalog"].get("gates", []), "kpis": known}, union)}
        head, points, entry = headline_of(track, folders, computed)
        spec = spec_producer(track, spaces)
        own = newest_of(track, folders, spec)
        subtree = None
        if children.get(tid):
            subtree = own
            for member in descendants(tid, children):
                when, what = computed[member]["newest"]
                if when is not None and (subtree[0] is None or when > subtree[0]):
                    subtree = (when, f"{what} in {member}")
        computed[tid] = {"headline": head, "points": points, "entry": entry, "gates": gates, "folders": folders,
                         "needs": needs, "newest": own, "subtree": subtree, "spec": spec,
                         "state": state_of(track, folders, needs, answered, subtree, spec)}
        computed[tid]["waiting"] = waiting_of(track, needs, answered)

    summaries, details = {}, {}
    for tid in sorted(tracks, key=lambda t: (tracks[t].space, *priority(t))):
        track, info = tracks[tid], computed[tid]
        data, folders, needs = track.data, info["folders"], info["needs"]
        # a note's spec folder is a producer too (call 6), even before it holds a run
        spec_folder = spaces[track.space] / f"producers/spec-{(data.get('vibe-spec') or {}).get('slug') or tid}"
        observable = bool(data.get("vibe-sessions")) or bool(track.sessions) or bool(folders) \
            or (isinstance(data.get("vibe-spec"), dict) and spec_folder.is_dir())
        last = last_activity(track.sessions)
        producers = folders + ([info["spec"]] if info["spec"] else [])
        lpw = rules.last_producer_write([p for f in producers for p in f["series"]],
                                        [r for f in producers for r in f["runs"]], [n for f in producers for n in f["needs"]])
        w24 = worked(track.sessions, NOW - DAY) if (data.get("vibe-sessions") or track.sessions) else None
        w7 = week(track.sessions) if (data.get("vibe-sessions") or track.sessions) else None
        activity_24 = last is not None and NOW - last <= DAY
        write_24 = lpw is not None and NOW - parse(lpw) <= DAY
        newest_any = max([t for t in [last, parse(lpw) if lpw else None] if t is not None], default=None)
        if not observable:
            moving = {"word": None, "why": "nothing to observe: no vibe-sessions rules and no producer"}
        elif activity_24 or write_24:
            parts = []
            if w24:
                parts.append(f"{fmt_duration(w24)} of agent time in 24 h")
            elif activity_24:
                parts.append(f"agent activity at {rules.fmt_at(last)}")
            if write_24:
                parts.append(f"a producer write at {rules.fmt_at(parse(lpw))}")
            moving = {"word": "moving", "why": " · ".join(parts)}
        else:
            since = f"last activity at {rules.fmt_at(newest_any)}" if newest_any else "none observed"
            moving = {"word": "still", "why": f"no agent time or producer write in 24 h ({since})"}
        moving.update({"worked_s_24h": w24, "worked_s_7d": w7, "last_activity": ts(newest_any) if newest_any else None})
        moving = {k: moving[k] for k in ("word", "worked_s_24h", "worked_s_7d", "last_activity", "why")}
        head, points, entry = info["headline"], info["points"], info["entry"]
        if head:
            change = rules.improving(points, NOW, head["direction"])
            improving = {"word": change["word"], "kpi": head["kpi"], "from": change["from"], "to": change["to"],
                         "window_d": change["window_d"], "why": change["why"]}
        else:
            improving = {"word": None, "kpi": None, "from": None, "to": None, "window_d": rules.WINDOW_D,
                         "why": "no headline KPI"}
        waiting = info["waiting"]
        conds =[condition(c, track, info["gates"], computed) for c in data.get("vibe-done-when") or []]
        proposals = [{"record": r["id"], "key": r["key"], "value": r["value"], "by": r["by"], "ts": r["ts"]}
                     for r in recs if r["type"] == "edit" and r["track"] == tid and "agent" in r["by"]]
        goal = data.get("vibe-goal")
        if conds and all(c["met"] for c in conds):
            dest_status = "reached"
        elif goal or conds:
            dest_status = "set"
        elif proposals:
            dest_status = "proposed"
        else:
            dest_status = "unset"
        due = data.get("vibe-target") or min((g["due"] for g in info["gates"].values() if g.get("due")), default=None)
        destination = {"status": dest_status, "goal": goal, "due": due, "met": sum(1 for c in conds if c["met"]),
                       "of": len(conds)}
        words = [session_word(s) for s in track.sessions]
        session_times = [e["ts"] for s in track.sessions for e in events_of(s)]
        record_times = [r["ts"] for r in recs if r["track"] == tid]
        as_of = rules.newest(session_times + record_times + ([rules.as_written(lpw)] if lpw else []))
        subtree = [tid, *descendants(tid, children)]
        rollup = None
        if children.get(tid):
            tally: dict[str, int] = {}
            for member in subtree:
                word = computed[member]["state"]["word"]
                tally[word] = tally.get(word, 0) + 1
            worst = next(w for w in ROLLUP_ORDER if tally.get(w))
            # contract F: over the subtree only, the track itself included; worked is the gap rule over the union
            members = [s for m in subtree for s in tracks[m].sessions]
            counted = any(tracks[m].data.get("vibe-sessions") for m in subtree) or bool(members)
            newest = info["subtree"][0]
            rollup = {"word": worst, "counts": {w: tally[w] for w in LABELS if w in tally},
                      "waiting": {"count": sum(computed[m]["waiting"]["count"] for m in subtree),
                                  "blocking": sum(computed[m]["waiting"]["blocking"] for m in subtree)},
                      "worked_s_24h": worked(members, NOW - DAY) if counted else None,
                      "worked_s_7d": week(members) if counted else None,
                      "live": sum(1 for s in members if s.pid_live is True),
                      "last_activity": ts(newest) if newest is not None else None}
        state = info["state"]
        summaries[tid] = {
            "id": tid, "space": track.space, "title": data["vibe-title"], "parent": data.get("vibe-parent"),
            "children": sorted(children.get(tid, []), key=priority), "status": data.get("vibe-status"),
            "priority": data.get("vibe-priority"), "state": state, "health": HEALTH[state["word"]], "rollup": rollup,
            "answer": {"moving": moving, "improving": improving, "waiting": waiting},
            "headline": head, "destination": destination,
            "sessions": sessions_summary(track, words),
            "last_producer_write": rules.as_written(lpw) if lpw else None, "as_of": as_of, "detail": f"tracks/{tid}.json"}
        details[tid] = detail_of(track, info, summaries[tid], conds, proposals, needs, answered, answers, recs, spaces)
        commits = ledger_of(tid, children, tracks, spaces, priority)
        if commits:
            at = list(details[tid]).index("refs")
            items = list(details[tid].items())
            details[tid] = dict(items[:at] + [("ledger", commits)] + items[at:])
    state_doc = {"schema": "vt-state/1", "generated_on": {"host": H1, "host_name": H1_NAME, "vt": VT, "tz": "UTC"},
                 "inputs": inputs_of(sessions, recs), "tracks": list(summaries.values()),
                 "other_sessions": other_sessions, "problems": []}
    return {"state": state_doc, "details": details, "tracks": tracks}


def sessions_summary(track: Track, words: list[str]) -> dict:
    """K-07: live and working are null, with a why, when a machine of the track's sessions has a stale live file."""

    unknown = live_unknown(track.sessions)
    out = {"live": None if unknown else sum(1 for s in track.sessions if s.pid_live is True),
           "working": None if unknown else words.count("working"),
           "total_7d": sum(1 for s in track.sessions if s.activity and NOW - max(s.activity) <= WEEK)}
    if unknown:
        out["why"] = "live unknown: " + "; ".join(unknown)
    return out


def ancestors(tid: str, tracks: dict[str, Track]) -> list[str]:
    out, cursor = [], tracks[tid].data.get("vibe-parent")
    while cursor:
        out.append(cursor)
        cursor = tracks[cursor].data.get("vibe-parent")
    return out


def descendants(tid: str, children: dict[str, list[str]]) -> list[str]:
    out, todo = [], list(children.get(tid, []))
    while todo:
        child = todo.pop(0)
        out.append(child)
        todo.extend(children.get(child, []))
    return out


def ref(space: str, path: str) -> str:
    return f"f/{space}/self/{path}"


def detail_of(track: Track, info: dict, summary: dict, conds: list, proposals: list, needs: list[dict],
              answered: set[str], answers: dict[str, dict], recs: list[dict], spaces: dict[str, Path]) -> dict:
    data, space = track.data, track.space
    group_rank = {g: i for i, g in enumerate(rules.NEED_GROUPS)}
    need_rows = []
    for need in needs:
        group = rules.need_group(need, NOW, need["id"] in answered)
        answer = answers.get(need["id"])
        need_rows.append({"target": f"need:{track.id}/{need['id']}", "source": "producer", "ask": need["ask"],
                          "question_md": need.get("question_md"), "group": group, "created": need.get("created"),
                          "recommendation_md": need.get("recommendation_md"), "options": need.get("options", []),
                          "default": need.get("default"), "media": [],
                          "answer": {"record": answer["id"], "choice": answer["choice"], "ts": answer["ts"]} if answer else None})
    for session in track.sessions:
        for ask in open_asks(session):
            need_rows.append({"target": f"ask:{session.sid}#{ask['id']}", "source": "session",
                              "ask": ask.get("text") or ask["label"], "question_md": None, "group": "waiting",
                              "created": ts(ask["at"]), "recommendation_md": None, "options": [], "default": None,
                              "media": [], "answer": None, "session_ended": session.pid_live is False})
    need_rows.sort(key=lambda n: (group_rank[n["group"]], n["created"] or "", n["target"]))
    session_rows = []
    for session in sorted(track.sessions, key=lambda s: (-max(s.activity).timestamp(), s.sid)):
        by, rule = track.joins[session.sid]
        row = {"sid": session.sid, "agent": "claude-code", "account": session.account, "host": session.host,
               "host_name": H1_NAME if session.host == H1 else H2_NAME, "kind": session.kind, "title": session.title,
               "branch": session.branch, "model": session.model, "word": session_word(session), "live": session.pid_live,
               "as_of": events_of(session)[-1]["ts"], "join": {"by": by, "rule": rule},
               "worked_s_24h": worked([session], NOW - DAY), "parent": session.parent,
               "worked_s_7d": week([session])}
        if session.open:
            row["open"] = session.open
        session_rows.append(row)
    days = [(NOW - timedelta(days=d)).date() for d in range(6, -1, -1)]
    worked_daily = []
    if data.get("vibe-sessions") or track.sessions:
        for day in days:
            start = datetime(day.year, day.month, day.day, tzinfo=UTC)
            worked_daily.append({"date": day.isoformat(), "s": worked(track.sessions, start, min(start + DAY, NOW))})
    # PEP 0011 §14 (2026-10-25, one concept: a track): every track above this one first, top-level first, then its own;
    # each entry names the track it is filed on
    memory = []
    for owner in ancestors_of(track.id) + [track.id]:
        scope = "track" if owner == track.id else "ancestor"
        mine = [r for r in recs if r["type"] == "memory" and r["track"] == owner]
        superseded = {r["supersedes"] for r in mine if r.get("supersedes")}
        for r in sorted(mine, key=lambda r: r["ts"], reverse=True):
            entry = {"id": r["id"], "scope": scope, "track": owner, "kind": r["kind"], "text": r["text"],
                     "why": r.get("why"), "by": r["by"], "ts": r["ts"], "evidence": r.get("evidence", []),
                     "status": "superseded" if r["id"] in superseded else "current"}
            # PEP 0014: what the record says it builds on or replaces, as said, only when it says it
            entry.update({key: r[key] for key in ("builds_on", "supersedes") if r.get(key)})
            memory.append(entry)
    claims = []
    for r in sorted((r for r in recs if r["type"] == "claim" and r["track"] == track.id), key=lambda r: r["ts"], reverse=True):
        if r["kind"] == "done":
            gate = info["gates"].get(r["target"]["id"]) if r["target"]["kind"] == "gate" else None
            if gate is None or gate["pass"] is None:
                check, why = "unchecked", "its target has no evaluation yet"
            else:
                check = "agrees" if gate["pass"] else "disagrees"
                why = f"gate {gate['id']} last evaluated {'pass' if gate['pass'] else 'fail'} ({gate['t']})"
        else:
            check, why = "uncheckable", {"audit": "an audit claim carries a verdict, not a target",
                                         "note": "a note claim carries no target"}[r["kind"]]
        claims.append({"id": r["id"], "kind": r["kind"], "text": r["text"], "target": r.get("target"),
                       "verdict": r.get("verdict"), "file": ref(space, r["file"]) if isinstance(r.get("file"), str) else None,
                       "by": r["by"], "ts": r["ts"], "check": check, "why": why})
    folders = info["folders"]
    kpi_refs = []
    for folder in folders:
        entry = {"folder": folder["ref"]}
        for key, name in (("catalog", "kpi_catalog.json"), ("series", "kpi_series.jsonl"), ("runs", "runs_table.jsonl"),
                          ("needs", "needs.jsonl")):
            if (spaces[space] / folder["ref"] / name).is_file():
                entry[key] = ref(space, f"{folder['ref']}/{name}")
        entry["local_only"] = False
        kpi_refs.append(entry)
    spec = info["spec"]
    if spec is not None and spec["catalog"]:
        kpi_refs.append({"folder": spec["ref"], "catalog": ref(space, f"{spec['ref']}/kpi_catalog.json"),
                         **({"series": ref(space, f"{spec['ref']}/kpi_series.jsonl")}
                            if (spaces[space] / spec["ref"] / "kpi_series.jsonl").is_file() else {}),
                         "local_only": False})
    # PEP 0012 §2.2: the spec producer's KPIs, the "Tests" group, after the note's own (never twice)
    kpis = kpis_of(folders)
    if spec is not None and spec["catalog"]:
        kpis += [row for row in kpis_of([spec]) if row["id"] not in {k["id"] for k in kpis}]
    spec_rel = f"producers/spec-{(data.get('vibe-spec') or {}).get('slug') or track.id}" if data.get("vibe-spec") else None
    kpis = [{**row, "group": "Tests"} if row["folder"] == spec_rel else row for row in kpis]
    reports = []
    for pattern in data.get("vibe-reports") or []:
        reports += [ref(space, p.relative_to(spaces[space]).as_posix()) for p in sorted(spaces[space].glob(pattern))]
    gates = list(info["gates"].values())             # each folder's by order, the folders in vibe-kpi order (K-04)
    return {"schema": "vt-state-track/1", "id": track.id, "summary": summary,
            "destination": {"goal": data.get("vibe-goal"), "due": summary["destination"]["due"], "conditions": conds,
                            "proposals": proposals},
            "kpis": kpis, "gates": gates, "needs": need_rows, "sessions": session_rows,
            "worked_daily": worked_daily, "memory": memory, "claims": claims, "spec": spec_of(track, spaces),
            "refs": {"note": ref(space, f"tracks/{track.id}.md"),
                     "readme": ref(space, data["vibe-readme"]) if isinstance(data.get("vibe-readme"), str) else None,
                     "kpi": kpi_refs,
                     "tabs": [{"title": t["title"], "ref": ref(space, t["path"])} for t in data.get("vibe-tabs") or []],
                     "reports": reports},
            "problems": []}


def spec_of(track: Track, spaces: dict[str, Path]) -> dict | None:
    """Contract C's spec block for a note that declares vibe-spec, with PEP 0012 §3's history ref. The fixture's spec
    folder holds no runs, so every count is null ("not measured") and no lane run is listed; a folder with runs would
    need the release / lane rules, so it is refused rather than guessed."""

    spec = track.data.get("vibe-spec")
    if not isinstance(spec, dict):
        return None
    folder = f"producers/spec-{spec.get('slug') or track.id}"
    if (spaces[track.space] / folder / "runs_table.jsonl").exists():
        raise SystemExit(f"{track.id}: the stand-in spec block reads no runs; {folder} has some")
    out = {"pass": None, "fail": None, "notrun": None, "notests": None, "sha": None, "branch": spec.get("branch"),
           "t": None, "lane_runs": 0, "lane": None}
    if (spaces[track.space] / folder / "history_grid.json").is_file():
        out["history"] = ref(track.space, f"{folder}/history_grid.json")
    return out


def ledger_of(tid: str, children: dict[str, list[str]], tracks: dict[str, Track], spaces: dict[str, Path],
              priority: Any) -> list[dict]:
    """PEP 0012 §3, applied as written: per repo the children's vibe-spec names, their grids' commits by sha (oldest
    first), a column per child suite, each cell the suite's state at the commit, and of each column's newest run of
    broken states (walked oldest to newest: green or flaky_only ends a run; undecided or no run does not) its start as
    first_bad while no decided commit came after it (first_bad_bounded: a green or flaky_only commit came before it),
    else its start as broke_at and the commit that ended it as fixed_at."""

    blocks: dict[str, dict] = {}
    for cid in sorted(children.get(tid, []), key=priority):
        spec = tracks[cid].data.get("vibe-spec")
        if not isinstance(spec, dict):
            continue
        path = spaces[tracks[cid].space] / f"producers/spec-{spec.get('slug') or cid}" / "history_grid.json"
        grid = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"commits": []}
        block = blocks.setdefault(spec["repo"], {"repo": spec["repo"], "branch": grid.get("branch") or spec.get("branch"),
                                                 "commits": [], "columns": [], "cells": {}, "first_bad": {},
                                                 "first_bad_bounded": {}, "broke_at": {}, "broke_at_bounded": {},
                                                 "fixed_at": {}})
        for suite, decl in spec["suites"].items():
            block["columns"].append({"track": cid, "suite": suite, "title": decl.get("title") or suite})
        for commit in grid["commits"]:
            if all(c["sha"] != commit["sha"] for c in block["commits"]):
                block["commits"].append({k: commit.get(k) for k in ("sha", "title", "t", "author")})
            for suite, entry in commit["suites"].items():
                if entry.get("run_ids") or entry["state"] != "undecided":      # no counted run there: no cell
                    block["cells"].setdefault(commit["sha"], {})[f"{cid}/{suite}"] = entry["state"]
    for block in blocks.values():
        block["commits"].sort(key=lambda c: parse(c["t"]))
        block["cells"] = {c["sha"]: block["cells"][c["sha"]] for c in block["commits"] if c["sha"] in block["cells"]}
        for column in block["columns"]:
            key, run, newest, ender = f"{column['track']}/{column['suite']}", None, None, None
            for commit in block["commits"]:
                state = block["cells"].get(commit["sha"], {}).get(key)
                if state == "broken" and run is None:
                    run = newest = commit["sha"]
                    ender = None
                elif state in ("green", "flaky_only"):
                    if run is not None:
                        ender = commit["sha"]
                    run = None
            if newest and ender is None:
                block["first_bad"][key] = newest
                before = [c["sha"] for c in block["commits"]][:[c["sha"] for c in block["commits"]].index(newest)]
                block["first_bad_bounded"][key] = any(block["cells"].get(sha, {}).get(key) in ("green", "flaky_only")
                                                      for sha in before)
            elif newest:
                block["broke_at"][key], block["fixed_at"][key] = newest, ender
                before = [c["sha"] for c in block["commits"]][:[c["sha"] for c in block["commits"]].index(newest)]
                block["broke_at_bounded"][key] = any(block["cells"].get(sha, {}).get(key) in ("green", "flaky_only")
                                                     for sha in before)
    return [blocks[repo] for repo in sorted(blocks)]


#: track -> its ancestors, top-level first (filled from the notes in main)
ANCESTORS: dict[str, list[str]] = {}


def ancestors_of(tid: str) -> list[str]:
    return ANCESTORS[tid]


def inputs_of(sessions: list[Session], recs: list[dict]) -> list[dict]:
    h1 = [e for s in sessions if s.host == H1 for e in events_of(s)]
    h2 = [e for s in sessions if s.host == H2 for e in events_of(s)]
    known = {"session.start", "session.update", "session.end", "turn.start", "turn.end", "beat", "ask.open", "ask.close", "bind"}
    newer = sum(1 for e in h2 if e["type"] not in known)
    live_h1, live_h2 = live_file(H1, sessions), live_file(H2, sessions)
    return [
        {"space": "home", "host": H1, "host_name": H1_NAME, "read_to": max(e["ts"] for e in h1), "live_ts": live_h1["ts"],
         "live_fresh": True, "adapters": live_h1["adapters"], "problems": []},
        {"space": "home", "host": H2, "host_name": H2_NAME,
         "read_to": max(e["ts"] for e in h2 if e["type"] in known), "live_ts": live_h2["ts"], "live_fresh": False,
         "adapters": live_h2["adapters"],
         "problems": [f"{newer} line{'s' if newer != 1 else ''} of a type newer than this vt, skipped"]},
        {"space": "work", "host": H1, "host_name": H1_NAME, "read_to": max(r["ts"] for r in recs), "live_ts": None,
         "live_fresh": None, "problems": []},
    ]


# ---------------------------------------------------------------- 4. write


def clear(folder: Path) -> None:
    """Remove the files this script wrote last time (and only files under the folder it owns)."""

    if not folder.exists():
        return
    for path in sorted(folder.rglob("*"), key=lambda p: -len(p.parts)):
        if path.is_file() or path.is_symlink():
            path.unlink()
        elif path.is_dir():
            path.rmdir()


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def copy_producer(dest: Path) -> None:
    """The synthetic bench, cut at KPI_CUT; the catalog's generated_at is set after the cut, which must never count as
    a producer write (PEP 0011 §2.2)."""

    catalog = json.loads((KPI_SOURCE / "kpi_catalog.json").read_text(encoding="utf-8"))
    catalog = {"schema": catalog["schema"], "generated_at": "2026-10-09T18:00:00Z",
               **{k: v for k, v in catalog.items() if k != "schema"}}
    write(dest / "kpi_catalog.json", dumps_doc(catalog))
    kept = [line for line in (KPI_SOURCE / "kpi_series.jsonl").read_text(encoding="utf-8").splitlines()
            if parse(json.loads(line)["t"]) <= KPI_CUT]
    write(dest / "kpi_series.jsonl", "".join(line + "\n" for line in kept))
    runs = [json.loads(line) for line in (KPI_SOURCE / "runs_table.jsonl").read_text(encoding="utf-8").splitlines()]
    # WHY no per-run items: they are ~0.4 MB of the same synthetic episodes tests/fixtures/kpi/synthetic already holds,
    # and no state rule reads them; the copy drops the field rather than leave refs that resolve nowhere.
    runs = [{k: v for k, v in r.items() if k != "items"} for r in runs if parse(r["t"]) <= KPI_CUT]
    write(dest / "runs_table.jsonl", "".join(dumps_line(r) for r in runs))
    needed = {m["path"] for r in runs for m in r.get("media") or []}
    for name in ("envs_catalog.json", "models_catalog.json"):
        text = (KPI_SOURCE / name).read_text(encoding="utf-8")
        write(dest / name, text)
        for entry in json.loads(text).get("entries", []):
            needed |= {entry.get("image"), entry.get("page")}
    for rel in sorted(p for p in needed if p):
        if (KPI_SOURCE / rel).is_file():
            (dest / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(KPI_SOURCE / rel, dest / rel)


def main() -> None:
    clear(SPACES)
    clear(EXPECTED)
    spaces = {"home": SPACES / "home", "work": SPACES / "work"}
    for name, root in spaces.items():
        write(root / ".folder-sync.toml", f'# folder-sync project config (docs/peps/0001). Synthetic fixture.\n'
                                          f'project = "{name}"\nbucket = "folder-sync"\npeers_dir = "hosts"\n'
                                          f'interval = "10s"\nmax_delete = 50\nignore = []\n\n[modes]\n')
        write(root / "space.yaml", f"schema: vt-space/1\nname: {name}\ntitle: {name.title()}\nowner: {PERSON}\n"
                                   f"owner_hosts: [{H1}, {H2}]\n")
    note_sha = {}
    for name, notes in NOTES.items():
        for track, keys, purpose in notes:
            text = note_text(track, keys, purpose)
            write(spaces[name] / "tracks" / f"{track}.md", text)
            note_sha[track] = hashlib.sha256(text.encode()).hexdigest()
    work = spaces["work"]
    write(work / "tracks" / "t-claim" / "README.md", README)
    write(work / "tracks" / "t-claim" / "wave-notes.html", TAB)
    write(work / "tracks" / "t-claim" / "reports" / "wave-1.html", REPORT)
    for fname, text in AUDITS.items():
        write(work / "tracks" / "t-claim" / "audits" / fname, text)
    copy_producer(work / "producers" / "syn")
    write(work / "producers" / "needs-loop" / "needs.jsonl", "".join(dumps_line(n) for n in needs_lines()))
    (work / "producers" / "spec-t-history").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(HISTORY_SOURCE, work / "producers" / "spec-t-history" / "history_grid.json")
    write(work / "producers" / "spec-t-history" / "kpi_catalog.json", dumps_doc(HEALTH_CATALOG))
    write(work / "producers" / "spec-t-history" / "kpi_series.jsonl", "".join(dumps_line(p) for p in health_points()))
    recs = records(note_sha)
    for day in sorted({r["ts"][:10] for r in recs}):
        write(work / "records" / H1 / f"{day}.jsonl", "".join(dumps_line(r) for r in recs if r["ts"][:10] == day))
    write(spaces["home"] / "shares" / "me.yaml",
          f"schema: vt-share/1\nid: me\ntitle: Everything\naudience:\n  emails: [{PERSON}]\n"
          "tracks: [side-project, fixture-robotics]\nsubtree: true\ninclude:\n  sessions: rows\n  needs: items\n"
          "  memory: true\n  claims: true\n  evidence: runs\n  readme: true\n  tabs: true\n  reports: true\n")
    write(work / "shares" / "public.yaml",
          "schema: vt-share/1\nid: public\ntitle: Claim fixture\naudience:\n  public: true\ntracks: [t-claim]\n"
          "include:\n  sessions: none\n  needs: counts\n  evidence: summary\n")

    sessions = claude_fixa() + laptop()
    home = spaces["home"]
    for host, folder in ((H1, home / "events" / H1), (H2, home / "hosts" / H2 / "events" / H2)):
        lines = [e for s in sessions if s.host == host for e in events_of(s)]
        for day in sorted({e["ts"][:10] for e in lines}):
            write(folder / f"{day}.jsonl", "".join(dumps_line(e) for e in sorted(lines, key=order) if e["ts"][:10] == day))
    write(home / "events" / H1 / "live.json", dumps_doc(live_file(H1, sessions)))
    write(home / "hosts" / H2 / "events" / H2 / "live.json", dumps_doc(live_file(H2, sessions)))

    for name, notes in NOTES.items():
        keys_of = {t: keys for t, keys, _ in notes}
        for track in keys_of:
            chain, cursor = [], keys_of[track].get("vibe-parent")
            while cursor:
                chain.insert(0, cursor)
                cursor = keys_of[cursor].get("vibe-parent")
            ANCESTORS[track] = chain
    expected = build_expected(spaces, sessions, recs)
    for summary in expected["state"]["tracks"]:
        hand = HAND[summary["id"]]
        got = (summary["state"]["word"], summary["state"]["rule"], summary["answer"]["moving"]["word"],
               summary["answer"]["improving"]["word"], summary["answer"]["waiting"]["count"])
        if got != hand:
            raise SystemExit(f"{summary['id']}: computed {got} but the hand table says {hand}; nothing written")
    for tid, detail in expected["details"].items():
        tests = [(k["id"], k["latest"]["value"], k["latest"]["n"]) for k in detail["kpis"] if k.get("group") == "Tests"]
        if tests != HAND_TESTS.get(tid, []):
            raise SystemExit(f"{tid}: computed Tests group {tests} but the hand table says {HAND_TESTS.get(tid, [])}; "
                             "nothing written")
        if any(h and h.get("kpi") in {k for k, _v, _n in HAND_TESTS.get(tid, [])}
               for h in [detail["summary"]["headline"]]):
            raise SystemExit(f"{tid}: a Tests KPI became the headline without vibe-headline naming it; nothing written")
        marks = ("first_bad", "first_bad_bounded", "broke_at", "broke_at_bounded", "fixed_at")
        got = {name: {k: v for block in detail["ledger"] for k, v in block[name].items()} for name in marks} \
            if detail.get("ledger") else {}
        if got != HAND_LEDGER.get(tid, {}):
            raise SystemExit(f"{tid}: computed ledger marks {got} but the hand table says {HAND_LEDGER.get(tid, {})}; "
                             "nothing written")
    bundle = EXPECTED / "bundle"
    # K-12: the newest data time among the lines read (events, records, producer lines; never a live file)
    known = {"session.start", "session.update", "session.end", "turn.start", "turn.end", "beat", "ask.open", "ask.close",
             "bind"}
    found = [(parse(e["ts"]), f"an event from {H1_NAME if s.host == H1 else H2_NAME} in home", e["ts"])
             for s in sessions for e in events_of(s) if e["type"] in known]
    found += [(parse(r["ts"]), f"a record from {H1_NAME} in work", r["ts"]) for r in recs]
    for name in ("syn", "needs-loop"):
        folder = kpi_folder(work, f"producers/{name}")
        newest = rules.last_producer_write(folder["series"], folder["runs"], folder["needs"])
        found.append((parse(newest), f"a producer write in work/producers/{name}", newest))
    when, what, newest = max(found, key=lambda item: (item[0], item[1]))
    write(bundle / "bundle.json", dumps_doc({
        "schema": "vt-bundle/1", "generated_at": ts(NOW), "vt": VT, "audience": {"kind": "owner"},
        "capabilities": {"rerun": True, "stop": True, "rename": True, "answer": True, "edit": True, "open_links": True,
                         "processes": True},
        "state": "state.json",
        "as_of": [{"name": H1_NAME, "as_of": ts(NOW - timedelta(seconds=30))}, {"name": H2_NAME, "as_of": ts(LAPTOP_SEEN)}],
        "newest_input": {"t": rules.as_written(newest), "what": what}}))
    write(bundle / "state.json", dumps_doc(expected["state"]))
    for tid, detail in expected["details"].items():
        write(bundle / "tracks" / f"{tid}.json", dumps_doc(detail))
    write(EXPECTED / "context.json", dumps_doc({
        "now": ts(NOW), "host": H1, "host_name": H1_NAME, "person": PERSON, "vt": VT, "home_space": "home",
        "spaces": {"home": {"path": "spaces/home", "writer": H1}, "work": {"path": "spaces/work", "writer": H1}},
        "hosts": {H1: H1_NAME, H2: H2_NAME}}))
    print(f"wrote {SPACES.relative_to(REPO)} and {EXPECTED.relative_to(REPO)}: "
          f"{len(expected['details'])} tracks, {len(sessions)} sessions")


if __name__ == "__main__":
    os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    main()
