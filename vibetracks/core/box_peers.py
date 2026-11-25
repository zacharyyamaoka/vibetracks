"""Join the existing agent activity stream to the boxes in the local track tree."""

from pathlib import Path

from . import boxes, config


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


def active(ctx, listed: dict[str, Path], track: str, sid: str) -> list[dict]:
    from ..activity.join import SessionRules
    from .state import State, Track, context_of, is_subagent

    state = State(context_of(ctx.config, ctx.now))
    state.read_notes()
    state.check_tree()
    extra_rules = []
    for box, folder in listed.items():
        state.tracks.setdefault(box, Track(box, "", {}, "self"))
        # WHY use the repo identity as well as cwd: a peer may already be in a sibling git worktree without a bind.
        identity = config.repo_identity(folder)
        repos = [identity[0]] if identity and not identity[0].startswith("local/") else []
        extra_rules.append(SessionRules(box, cwds=[str(folder.resolve())], repos=repos))
    sessions = state.activity_sessions(include_spool=True)
    state.join_sessions(sessions, set(sessions), extra_rules=extra_rules)
    return [{"sid": s.sid, "agent": s.agent, "host": s.host, "account": s.get("account"), "title": s.get("title"),
             "branch": s.get("branch"), "open": s.get("open") or []}
            for s in state.tracks[track].sessions
            if s.sid != sid and not is_subagent(s) and state.session_word(s) == "working"]
