"""The four modes of ``vt-adapter-codex`` (PEP 0011 §2.7): poll, hook, session-env, doctor; and the two that only
``vt feedback mine`` runs (PEP 0020, said.py): said, classify."""

from __future__ import annotations

import argparse
import glob
import json
import os
import shlex
import shutil
import sys
from datetime import datetime
from pathlib import Path

from . import NAME, SESSION_ENV, __version__
from .common import codex_homes, machine_id, parse_ts, state_dir
from .live import ALL_EVENTS, configured_events, hooks_seen, status
from .poll import WINDOW, Poller, rollout_files
from .rollout import sids_of


def _now(text: str | None) -> datetime:
    if text:
        when = parse_ts(text)
        if when is None:
            raise SystemExit(f"--now {text!r} is not an RFC 3339 time with an offset")
        return when
    return datetime.now().astimezone()


def _homes(args: argparse.Namespace) -> list[Path]:
    return [Path(h) for h in args.codex_home] if args.codex_home else codex_homes()


def cmd_poll(args: argparse.Namespace) -> int:
    homes = _homes(args)
    host, why = machine_id(args.host or os.environ.get("VT_HOST") or None)
    state = Path(args.state) if args.state else state_dir()
    if host is None:
        # WHY print no events and keep the cursor: every vt-event/1 line names its host; lines without one would be
        # refused, so they wait until vt init has written the machine id.
        print(json.dumps({"schema": "vt-adapter/1", "name": NAME, "ok": True, "problem": why, "sees_all": False,
                          "open": [], "unsure": [], "session_env": SESSION_ENV}))
        return 0
    since = parse_ts(args.since) if args.since else None
    if args.since and since is None:
        raise SystemExit(f"--since {args.since!r} is not an RFC 3339 time with an offset")
    def publish(result):
        out = sys.stdout
        for event in result.events:
            out.write(json.dumps(event, ensure_ascii=False) + "\n")
        out.write(json.dumps(result.status, ensure_ascii=False) + "\n")
        out.flush()

    Poller(homes, state, host, _now(args.now), since=since, proc_root=args.proc_root,
           save=not args.dry_run, observe_archives=True).run(publish)
    return 0


def cmd_hook(_args: argparse.Namespace) -> int:
    from .hook import main as hook_main

    return hook_main()


def current_session(env: dict | None = None, homes: list[Path] | None = None) -> str | None:
    """The sid of the Codex session this process runs inside, from ``CODEX_THREAD_ID``: a subagent's sid names its
    root, which only its rollout's meta knows, so the rollout is looked up by the id in its file name."""

    env = os.environ if env is None else env
    thread = env.get(SESSION_ENV)
    if not isinstance(thread, str) or not thread.strip():
        return None
    thread = thread.strip()
    for home in homes or codex_homes():
        pattern = os.path.join(glob.escape(str(home)), "sessions", "*", "*", "*", f"rollout-*-{glob.escape(thread)}.jsonl")
        for path in sorted(glob.glob(pattern)):
            try:
                with open(path, "rb") as handle:
                    row = json.loads(handle.readline())
            except (OSError, ValueError):
                continue
            meta = row.get("payload") if isinstance(row, dict) and row.get("type") == "session_meta" else None
            ids = sids_of(meta) if isinstance(meta, dict) else None
            if ids:
                return ids[0]
    return f"{NAME}:{thread}"


def cmd_session_env(args: argparse.Namespace) -> int:
    sid = current_session(homes=_homes(args))
    print(json.dumps({"agent": NAME, "env": SESSION_ENV, "sid": sid}))
    return 0 if sid else 1


def hooks_snippet(command: str) -> dict:
    """The hooks.json entries that turn the hooks on (opt-in, N6b). Printed, never written."""

    return {"hooks": {event: [{"hooks": [{"type": "command", "command": f"{command} hook"}]}] for event in ALL_EVENTS}}


def own_command() -> str:
    found = shutil.which("vt-adapter-codex")
    if found:
        return shlex.quote(str(Path(found).resolve()))
    return f"{shlex.quote(sys.executable)} -m vt_adapters.codex"


def cmd_doctor(args: argparse.Namespace) -> int:
    homes = _homes(args)
    state = Path(args.state) if args.state else state_dir()
    now = _now(args.now)
    host, host_why = machine_id(args.host or os.environ.get("VT_HOST") or None)
    window = []
    compressed = 0
    for home in homes:
        listing, zst = rollout_files(home)
        compressed += zst
        window += [path for path, info in listing
                   if datetime.fromtimestamp(info.st_mtime).astimezone() >= now - WINDOW]
    live = status(homes, state, now, args.proc_root, prune=False)
    events = sorted(configured_events(homes))
    report = {
        "adapter": NAME, "version": __version__, "machine_id": host, "machine_id_problem": host_why,
        "codex_homes": [{"path": str(h), "sessions": (h / "sessions").is_dir(),
                         "session_index": (h / "session_index.jsonl").is_file()} for h in homes],
        "rollouts_in_window": len(window), "compressed_skipped": compressed,
        "hooks_configured": events, "hooks_missing": [e for e in ALL_EVENTS if e not in events],
        "hooks_seen": hooks_seen(state), "sees_all": live.sees_all, "why_not_sees_all": live.why,
        "open": len(live.open), "unsure": len(live.unsure), "codex_processes": len(live.processes),
        "unaccounted_processes": len(live.unaccounted), "session_env": SESSION_ENV,
        "state": str(state), "hooks_snippet": hooks_snippet(own_command()),
    }
    if args.json:
        print(json.dumps(report, indent=1))
        return 0
    lines = [f"vt-adapter-codex {__version__}",
             f"  machine id: {host or host_why}"]
    for item in report["codex_homes"]:
        lines.append(f"  Codex home {item['path']}: sessions {'yes' if item['sessions'] else 'MISSING'}, "
                     f"session_index {'yes' if item['session_index'] else 'no'}")
    lines.append(f"  rollouts touched in the last 7 d: {len(window)}; compressed skipped: {compressed}")
    lines.append(f"  hooks configured: {', '.join(events) or 'none (opt-in, N6b)'}")
    lines.append(f"  sees_all: {live.sees_all}" + ("" if live.sees_all else " — " + "; ".join(live.why)))
    lines.append(f"  now: {len(live.open)} open, {len(live.unsure)} unsure, {len(live.processes)} codex process(es)")
    if not live.sees_all:
        lines.append("  Without hooks every Codex session reads unknown (null), never idle. To opt in, merge these")
        lines.append(f"  entries into {homes[0] / 'hooks.json'}; Codex marks a new hook 'review required' until you trust it:")
        lines.append(json.dumps(report["hooks_snippet"], indent=1))
    print("\n".join(lines))
    return 0


def cmd_said(args: argparse.Namespace) -> int:
    from .said import said  # noqa: PLC0415

    since = parse_ts(args.since)
    if since is None:
        raise SystemExit(f"--since {args.since!r} is not an RFC 3339 time with an offset")
    until = _now(args.until or args.now)
    for message in said(_homes(args), since, until, args.limit):
        print(json.dumps(message, ensure_ascii=False))
    return 0


def cmd_classify(args: argparse.Namespace) -> int:
    from .said import classify  # noqa: PLC0415

    asked = json.loads(sys.stdin.read())
    try:
        found = classify(asked["messages"], args.model, tracks=asked.get("tracks"))
    except RuntimeError as error:  # the classifier failed and said why: one line, never a traceback (vt feedback mine)
        print(f"vt-adapter-codex classify: {error}", file=sys.stderr)
        return 1
    print(json.dumps(found, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vt-adapter-codex", description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--codex-home", action="append", help="a Codex home (repeatable; default $CODEX_HOME or ~/.codex)")
        p.add_argument("--state", help="this adapter's state folder (default ~/.vibetracks/cursors/codex)")
        p.add_argument("--host", help="this machine's id (default: ~/.folder-sync/host.json)")
        p.add_argument("--now", help="the poll's clock, RFC 3339 (tests and backfills)")
        p.add_argument("--proc-root", default="/proc", help=argparse.SUPPRESS)

    p_poll = sub.add_parser("poll", help="print new vt-event/1 lines, then one vt-adapter/1 status line")
    common(p_poll)
    p_poll.add_argument("--since", help="re-emit from this time (a backfill; resets the cursor)")
    p_poll.add_argument("--dry-run", action="store_true", help="print, but keep the cursor where it was")
    p_poll.set_defaults(func=cmd_poll)
    p_hook = sub.add_parser("hook", help="one Codex hook call on stdin; writes one spool file, prints nothing")
    p_hook.set_defaults(func=cmd_hook)
    p_env = sub.add_parser("session-env", help="the Codex session this process runs in (exit 1 when none)")
    common(p_env)
    p_env.set_defaults(func=cmd_session_env)
    p_doc = sub.add_parser("doctor", help="what this adapter sees, and the opt-in hooks.json entries")
    common(p_doc)
    p_doc.add_argument("--json", action="store_true")
    p_doc.set_defaults(func=cmd_doctor)
    p_said = sub.add_parser("said", help="a person's own messages in a window, one JSON line each (vt feedback mine)")
    common(p_said)
    p_said.add_argument("--since", required=True)
    p_said.add_argument("--until")
    p_said.add_argument("--limit", type=int)
    p_said.set_defaults(func=cmd_said)
    p_classify = sub.add_parser("classify", help="stdin {messages: [{n, text}], tracks: [{id, title, purpose}]}: the feedback in them, as JSON (vt feedback mine)")
    p_classify.add_argument("--model", default="sonnet")
    p_classify.set_defaults(func=cmd_classify)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)

