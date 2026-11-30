"""Join the existing agent activity stream to the boxes in the local track tree."""

from datetime import timedelta
from pathlib import Path

from . import boxes, config, rules


def folders(tree: dict) -> dict[str, Path]:
    return {entry["id"]: boxes.full_path(entry["path"]) for entry in tree["tracks"]
            if isinstance(entry, dict) and isinstance(entry.get("id"), str) and isinstance(entry.get("path"), str)}


def track_for(folder: Path, listed: dict[str, Path]) -> str | None:
    folder = folder.resolve()
    paths = {track: path.resolve() for track, path in listed.items()}
    matches = [track for track, path in paths.items() if path == folder]
    if not matches:
        identity = config.repo_identity(folder)
        if identity:
            matches = [track for track, path in paths.items() if path == identity[1].resolve()]
    if len(matches) > 1:
        raise boxes.TreeError(f"several tracks list this checkout ({', '.join(matches)}); name the intended track")
    return next(iter(matches), None)


def _local_live_ids(state) -> frozenset[str]:
    folder, host = state.ctx.local_dir, state.ctx.host
    if folder is not None and host is not None:
        state.reader.live_file(folder / "live.json", None, host)
    live = state.reader.lives.get(host)
    if not live or rules.parse_ts(live["ts"]) + timedelta(seconds=live["ttl_s"]) < state.now:
        return frozenset()
    return frozenset(sid for adapter in live["adapters"] if adapter["ok"]
                     for key in ("open", "unsure") for sid in adapter.get(key, []))


def _joined(ctx, listed: dict[str, Path], *, recent: bool, live_first: bool = False):
    from ..activity.join import SessionRules
    from .state import State, Track, context_of

    state = State(context_of(ctx.config, ctx.now))
    state.read_notes()
    state.check_tree()
    extra_rules = []
    for box, folder in listed.items():
        state.tracks.setdefault(box, Track(box, "", {}, "self"))
        # WHY use the repo identity as well as cwd: a peer may already be in a sibling git worktree without a bind.
        identity = config.repo_identity(folder)
        repos = [identity[0]] if identity and not identity[0].startswith("local/") else []
        # WHY both spellings: a session records the cwd it saw. After a box moves behind a symlink (2026-11-29: 140
        # repos moved into ~/bam_ws/src/repos, links left at ~/<name>), its earlier sessions name the link's path.
        extra_rules.append(SessionRules(box, cwds=sorted({str(folder), str(folder.resolve())}), repos=repos))
    if live_first:
        state.reader.session_filter = _local_live_ids(state)
    sessions = state.activity_sessions(include_spool=True)
    shown = {sid for sid, session in sessions.items() if not recent or state.in_window(session)}
    state.join_sessions(sessions, shown, extra_rules=extra_rules)
    state.all_sessions = sessions
    state.acks = {"ask": {(r["of"].get("sid"), r["of"].get("ask")) for r in state.reader.records
                          if r["type"] == "ack" and (r.get("of") or {}).get("kind") == "ask"}}
    return state


def active(ctx, listed: dict[str, Path], track: str, sid: str) -> list[dict]:
    from .state import is_subagent

    state = _joined(ctx, listed, recent=False)
    return [{"sid": s.sid, "agent": s.agent, "host": s.host, "account": s.get("account"), "title": s.get("title"),
             "branch": s.get("branch"), "open": s.get("open") or []}
            for s in state.tracks[track].sessions
            if s.sid != sid and not is_subagent(s) and s.get("archived") is not True
            and state.session_word(s) == "working"]


def _status(state, session, live: dict | None) -> str:
    if session.get("archived") is True:
        return "archived"
    # WHY establish liveness before asks: an unanswered historical question or a failed adapter is not a live blocker.
    agent = session.sid.split(":", 1)[0]
    adapter = next((a for a in live["adapters"] if a["name"] == agent), None) if live else None
    if session.live is None or adapter is None or not adapter["ok"]:
        return "unknown"
    if session.live is False:
        newest = rules.newest(session.times)
        # WHY a just-registered session can precede the poll that sees it: absence only proves it ended as of the read.
        if newest and rules.parse_ts(newest) > rules.parse_ts(live["ts"]):
            return "unknown"
        return "done"
    word = state.session_word(session)
    if word == "needs_you":
        return "blocked"
    if session.open_turn:
        return "working"
    last_turn_end = max((when for when, phase, _ in session.turns if phase == 1), default=None)
    last_activity = session.last_activity
    # WHY an actual turn end beats the activity-gap heuristic: an open chat can finish answering and wait for input.
    if word == "working" and last_turn_end and last_activity and last_activity <= last_turn_end:
        return "idle"
    return word


def _freshness(state) -> dict:
    local_live = state.reader.lives.get(state.ctx.host)
    observed_at = local_live["ts"] if local_live else None
    deadline = rules.parse_ts(observed_at) + timedelta(seconds=local_live["ttl_s"]) if local_live else None
    adapters = local_live["adapters"] if local_live else []
    # WHY an empty roster needs poll evidence as much as a working roster: zero verified sessions and no observations
    # have different meanings. A partial adapter can prove that a process is open without proving every other one closed.
    status = ("stale" if deadline is not None and deadline < state.now else
              "current" if any(adapter["ok"] for adapter in adapters) else "unavailable")
    coverage = ("complete" if status == "current" and all(a["ok"] and a["sees_all"] for a in adapters) else
                "partial" if status == "current" else "unknown")
    return {"observed_at": observed_at, "fresh_until": rules.fmt_ts(deadline) if deadline else None,
            "status": status, "coverage": coverage}


def _rows(state, track: str) -> list[dict]:
    from .state import is_subagent

    rows = []
    for session in state.tracks[track].sessions:
        if is_subagent(session):
            continue
        live = state.reader.lives.get(session.host)
        registered = (session.join.get("by") or "").startswith("bind:")
        # WHY keep a just-issued bind too: opens and their registrations can land on either side of the last poll.
        if state.reader.session_filter is not None and session.sid not in state.reader.session_filter and not (
            session.host == state.ctx.host and registered and live and
            rules.parse_ts(session.join["rule"]) >= rules.parse_ts(live["ts"])
        ):
            continue
        links = [item for item in (session.get("open") or [])
                 if item.get("href", "").startswith(("codex://threads/", "claude://code/", "https://claude.ai/code/"))]
        work_times = [when for when, _, _ in session.turns]
        if session.last_activity:
            work_times.append(session.last_activity)
        rows.append({"sid": session.sid, "agent": session.agent, "title": session.get("title"),
                     "branch": session.get("branch"), "status": _status(state, session, live),
                     "observed_at": session.get("archive_observed_at") if session.get("archived") is True else
                     live["ts"] if live else None,
                     "last_activity": rules.fmt_ts(max(work_times)) if work_times else None,
                     "registered": registered, "open": links})
    return rows


def _top(sessions: dict, session):
    """The chat a session belongs to: its parent chain's top (a subagent is part of its parent's work)."""
    seen = {session.sid}
    while True:
        parent = session.parent or (session.sid.split("/", 1)[0] if "/" in session.sid else None)
        if parent not in sessions or parent in seen:
            return session
        seen.add(parent)
        session = sessions[parent]


def chats(state, listed: dict[str, Path]) -> dict[str, list[dict]]:
    """Every chat that worked on each track, at any time: joined to it, or it or one of its subagents ran in the box's
    folder. WHY all time and the subagents too (Zach, 2026-11-29, fb-abcf1a5d: "I was hoping to see my old transcripts
    in the track"): a track is often made by a dispatcher chat that sits in another repo and works in the box only
    through its subagents, and the roster's 7-day window drops the chats that hold the earlier context."""

    sessions = getattr(state, "all_sessions", {})
    roots: dict[str, str] = {}
    for track, folder in listed.items():
        for spelling in {str(folder), str(folder.resolve())}:
            roots[spelling] = track
    found: dict[str, dict] = {track: {} for track in listed}

    def track_of(cwd) -> str | None:
        if not isinstance(cwd, str) or not cwd.startswith("/"):
            return None
        path = Path(cwd)
        for candidate in (path, *path.parents):     # the longest prefix first: a box inside another box's folder
            if str(candidate) in roots:
                return roots[str(candidate)]
        return None

    for session in sessions.values():
        hits = {track for track in (session.track, track_of(session.get("cwd"))) if track in found}
        if not hits:
            continue
        owner = _top(sessions, session)
        for track in hits:
            found[track][owner.sid] = owner
    rows = {}
    for track, owners in found.items():
        listed_rows = []
        for session in owners.values():
            times = sorted(session.times)
            listed_rows.append({"sid": session.sid, "agent": session.agent, "title": session.get("title"),
                                "started": times[0] if times else None, "last": times[-1] if times else None})
        rows[track] = sorted(listed_rows, key=lambda row: (row["started"] or "", row["sid"]))
    return rows


def observation(ctx, listed: dict[str, Path], track: str) -> dict:
    """Snapshot of a track's recent top-level sessions, timestamped by the adapters that observed them."""
    state = _joined(ctx, listed, recent=True)
    return {**_freshness(state), "agents": _rows(state, track)}


def observations(ctx, listed: dict[str, Path], *, live_first: bool = False) -> dict[str, dict]:
    """One shared fold, with an optional partial preview based on the local live adapter snapshot."""
    if not listed:
        return {}
    state = _joined(ctx, listed, recent=True, live_first=live_first)
    freshness = _freshness(state)
    if live_first:
        freshness["history_pending"] = True
        if freshness["coverage"] == "complete":
            freshness["coverage"] = "partial"
    history = chats(state, listed)
    return {track: {**freshness, "agents": _rows(state, track), "chats": history[track]} for track in listed}
