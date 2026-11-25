"""``vt-adapter-claude-code``: Claude Code's adapter, found on PATH by ``vt ingest`` the way git finds ``git-<cmd>``
(PEP 0011 §2.7). Four modes, and two that only ``vt feedback mine`` runs (PEP 0020, said.py):

    vt-adapter-claude-code poll [--backfill] [--ask-text]   events since the cursor, then the vt-adapter/1 status line
    vt-adapter-claude-code hook                              a Claude Code hook: stdin JSON -> one spool file, no output
    vt-adapter-claude-code session-env                       which session this shell is inside, as one JSON line
    vt-adapter-claude-code doctor [--json]                   what this adapter can see on this host
    vt-adapter-claude-code said --since <t> [--until <t>] [--limit N]    a person's own messages, one JSON line each
    vt-adapter-claude-code classify [--model sonnet]         stdin {messages: [{n, text}], tracks: [{id, title, purpose}]}: the feedback in them

Shared options: ``--home`` (repeatable; default every ``~/.claude*``), ``--state-dir`` (default ``$VT_HOME`` or
``~/.vibetracks``), ``--host`` (default ``~/.folder-sync/host.json``'s id), ``--now`` (RFC 3339 or epoch seconds, for
tests), ``--proc-root`` and ``--pid-domain`` (for fixtures).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Iterable

from . import reader
from .fold import parse_ts
from .poll import NAME, SESSION_ENV, Cursor, cursor_dir, host_id, poll, state_dir

#: The env vars that mark a shell as inside a Claude Code session; ``vt serve`` clears them at start (PEP 0011 §2.5).
#: set (to 1) in a subagent's env, whose CLAUDE_CODE_SESSION_ID is its parent's
CHILD_ENV = "CLAUDE_CODE_CHILD_SESSION"
SESSION_VARS = (SESSION_ENV,"CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_PID", "CLAUDE_CODE_HOST_SESSION_ID")


def _now(value: str | None) -> float:
    if value is None:
        return time.time()
    try:
        return float(value)
    except ValueError:
        when = parse_ts(value)
        if when is None:
            raise SystemExit(f"--now {value!r}: expected RFC 3339 with an offset, or epoch seconds")
        return when


def _common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--home", action="append", help="a Claude Code config dir (repeatable)")
    parser.add_argument("--state-dir", help="where the cursor lives (default $VT_HOME or ~/.vibetracks)")
    parser.add_argument("--host", help="this machine's id (default: ~/.folder-sync/host.json)")
    parser.add_argument("--host-file", help="a folder-sync-host/1 file to read the id from")
    parser.add_argument("--now", help="the clock, RFC 3339 or epoch seconds (tests)")
    parser.add_argument("--proc-root", default="/proc", help="where pids are checked (fixtures)")
    parser.add_argument("--pid-domain", help="this host's pid domain, as Claude Code writes it (fixtures)")
    parser.add_argument("--machine-id-file", default="/etc/machine-id")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vt-adapter-claude-code", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("poll", help="print new vt-event/1 lines, then the vt-adapter/1 status line")
    _common(p)
    p.add_argument("--backfill", action="store_true", help="read the whole 7-day window; leave the cursor alone")
    p.add_argument("--ask-text", action="store_true", help="send an open question's text (at most 120 characters)")
    h = sub.add_parser("hook", help="a Claude Code hook: stdin JSON -> one spool file, prints nothing")
    _common(h)
    e = sub.add_parser("session-env", help="the session this shell is inside, as one JSON line")
    _common(e)
    d = sub.add_parser("doctor", help="what this adapter can see on this host")
    _common(d)
    d.add_argument("--json", action="store_true")
    s = sub.add_parser("said", help="a person's own messages in a window, one JSON line each (vt feedback mine)")
    _common(s)
    s.add_argument("--since", required=True)
    s.add_argument("--until")
    s.add_argument("--limit", type=int)
    c = sub.add_parser("classify", help="stdin {messages: [{n, text}], tracks: [{id, title, purpose}]}: the feedback in them, as JSON (vt feedback mine)")
    c.add_argument("--model", default="sonnet")
    return parser


def _domain(args: argparse.Namespace) -> str | None:
    return args.pid_domain or reader.my_pid_domain(args.proc_root, args.machine_id_file)


def cmd_poll(args: argparse.Namespace) -> int:
    homes = reader.claude_homes(args.home)
    host = host_id(args.host, args.host_file)
    if not host:
        status = {"schema": "vt-adapter/1", "name": NAME, "ok": False,
                  "problem": "no machine id: run `vt init` (it writes ~/.folder-sync/host.json)", "sees_all": False,
                  "open": [], "unsure": [], "session_env": SESSION_ENV}
        print(json.dumps(status))
        return 0
    poll(homes, now=_now(args.now), host=host, base=state_dir(args.state_dir), backfill=args.backfill,
         proc_root=args.proc_root, pid_domain=_domain(args), ask_text=args.ask_text)
    return 0


def cmd_hook(args: argparse.Namespace) -> int:
    from .hook import run_hook, spool_dir, write_spool  # noqa: PLC0415

    try:
        payload = json.loads(sys.stdin.read() or "{}")
        if isinstance(payload, dict):
            base = state_dir(args.state_dir)
            lines = run_hook(payload, base=base, host=host_id(args.host, args.host_file),
                             now=_now(args.now) if args.now else None, proc_root=args.proc_root)
            write_spool(spool_dir(base), lines)
    except Exception:  # noqa: BLE001 - a hook must never fail or slow its agent
        pass
    return 0


def session_env(environ: dict | None = None, homes: list[Path] | None = None, *,
                proc_root: str | os.PathLike[str] = "/proc", pid: int | None = None, now: float | None = None) -> dict:
    """Which Claude Code session this process runs inside, from the env var the adapter names (PEP 0011 §2.5).
    ``proc_root``, ``pid`` (this process) and ``now`` are for fixtures."""

    environ = dict(os.environ if environ is None else environ)
    native = environ.get(SESSION_ENV) or None
    home = environ.get("CLAUDE_CONFIG_DIR")
    account = reader.account_of(Path(home)) if home else None
    model = None
    if native and home:
        transcript = reader.find_transcript(home, native)
        model = _last_model(transcript)
    info = {"agent": NAME, "env": SESSION_ENV, "clear": list(SESSION_VARS),
            "sid": f"{NAME}:{native}" if native else None, "account": account, "model": model}
    if native and environ.get(CHILD_ENV):
        searched = [Path(home)] if home else (homes if homes is not None else reader.claude_homes())
        stop = environ.get("CLAUDE_PID")
        if _a_subagents_shell(native, searched, now=time.time() if now is None else now, proc_root=proc_root,
                              pid=os.getpid() if pid is None else pid,
                              stop=int(stop) if stop and stop.isdigit() else None):
            # WHY (fix round C-13): inside a workflow subagent, the session id in the env is the PARENT's; vt brief
            # and vt bind read "child" and never bind it, or the orchestrator would follow whichever lane briefed last
            info["child"] = True
    return info


#: A subagent whose transcript was written this recently may be running the command this process runs in. WHY 15 min:
#: a call is written when it starts, and the Bash tool's longest timeout is 10 min.
RUNNING_S = 15 * 60


def _a_subagents_shell(native: str, homes: Iterable[Path], *, now: float, proc_root: str | os.PathLike[str],
                       pid: int, stop: int | None) -> bool:
    """Is this shell a subagent's of session ``native`` rather than the session's own? Only on evidence: a subagent of
    it has a command running now, and either the session itself has none or this shell's command is the subagent's.

    WHY not the env flag alone (lane H, 2026-11-25): Claude Code 2.1.3xx sets CLAUDE_CODE_CHILD_SESSION=1 in every
    Bash shell it opens, a top-level chat's included (a desktop chat's own ``env`` shows it), so the C-13 rule "the
    flag means a subagent" refused every chat's bind: one bind event reached the log from Nov 12 to Nov 25, and a
    headless ``claude -p`` that ran ``vt brief pick-place-r1`` counted on the bam_ws catch-all, not on its track. The
    env of a subagent's shell is its parent's, byte for byte, so the transcripts are the only witness left."""

    homes = list(homes)
    lanes: list[str] = []
    for home in homes:
        for path in reader.subagent_transcripts(home, native):
            try:
                written = os.stat(path).st_mtime
            except OSError:
                continue
            if now - written <= RUNNING_S:
                lanes += reader.running_commands(path)
    if not lanes:
        return False                                  # no subagent is running a command: this is the session's own
    own: list[str] = []
    for home in homes:
        transcript = reader.find_transcript(home, native)
        if transcript:
            own += reader.running_commands(transcript)
    if not own:
        return True                                   # the session waits (on its Agent call): a subagent runs this
    shells = reader.ancestors(pid, proc_root, stop)
    # WHY conservative when it can't be told (no /proc, both commands match): a wrong refusal costs one bind, which
    # the next brief or `vt bind --sid` gives back; a wrong bind moves the orchestrator to a lane's track (C-13)
    return not (any(_runs(c, shells) for c in own) and not any(_runs(c, shells) for c in lanes))


def _runs(command: str, shells: list[list[str]]) -> bool:
    """Is ``command`` the one a shell above this process runs? Claude Code's Bash tool runs it as
    ``bash -c "... eval '<command>' ..."`` with each ``'`` written ``'"'"'`` (measured on 2.1.3xx)."""

    want = command.strip()
    return bool(want) and any(want in arg or want in arg.replace("'\"'\"'", "'") for argv in shells for arg in argv)


def _last_model(transcript: str | None, tail: int = 256 * 1024) -> str | None:
    if not transcript:
        return None
    try:
        with open(transcript, "rb") as handle:
            size = handle.seek(0, os.SEEK_END)
            handle.seek(max(0, size - tail))
            data = handle.read()
    except OSError:
        return None
    for raw in reversed(data.split(b"\n")):
        if b'"assistant"' not in raw:
            continue
        try:
            row = json.loads(raw)
        except ValueError:
            continue
        message = row.get("message") if isinstance(row, dict) else None
        model = message.get("model") if isinstance(message, dict) else None
        if isinstance(model, str) and model and not model.startswith("<"):
            return model
    return None


def cmd_said(args: argparse.Namespace) -> int:
    from .said import said  # noqa: PLC0415

    homes = reader.claude_homes(args.home)
    until = _now(args.until) if args.until else _now(args.now)
    for message in said(homes, _now(args.since), until, args.limit):
        print(json.dumps(message, ensure_ascii=False))
    return 0


def cmd_classify(args: argparse.Namespace) -> int:
    from .said import classify  # noqa: PLC0415

    asked = json.loads(sys.stdin.read())
    try:
        found = classify(asked["messages"], args.model, tracks=asked.get("tracks"))
    except RuntimeError as error:  # the classifier failed and said why: one line, never a traceback (vt feedback mine)
        print(f"vt-adapter-claude-code classify: {error}", file=sys.stderr)
        return 1
    print(json.dumps(found, ensure_ascii=False))
    return 0


def cmd_session_env(args: argparse.Namespace) -> int:
    info = session_env(proc_root=args.proc_root, now=_now(args.now) if args.now else None)
    print(json.dumps(info))
    return 0 if info["sid"] else 1


def doctor(args: argparse.Namespace) -> dict:
    homes = reader.claude_homes(args.home)
    domain = _domain(args)
    sessions, unreadable = reader.read_session_files(homes)
    verdicts: dict[str, int] = {}
    versions: set[str] = set()
    for session in sessions:
        session.verdict = reader.verify(session, args.proc_root, domain)
        verdicts[session.verdict] = verdicts.get(session.verdict, 0) + 1
        if session.version:
            versions.add(session.version)
    listing, failed = reader.walk_transcripts(homes)
    now = _now(args.now)
    recent = sum(1 for t in listing if t.stat.st_mtime >= now - reader.WINDOW_S)
    base = state_dir(args.state_dir)
    cursor = Cursor.load(base)
    hooks = []
    for home in homes:
        try:
            text = (home / "settings.json").read_text(encoding="utf-8")
        except OSError:
            continue
        if "vt-adapter-claude-code" in text:
            hooks.append(reader.account_of(home))
    host = host_id(args.host, args.host_file)
    problems = []
    if not homes:
        problems.append("no Claude Code home found")
    if not host:
        problems.append("no machine id: run `vt init`")
    if domain is None:
        problems.append("pid domain unknown here: every session file counts as this host's")
    return {
        "adapter": NAME, "ok": bool(homes) and bool(host), "host": host, "pid_domain": domain,
        "homes": [{"account": reader.account_of(h), "path": str(h), "sessions_dir": (h / "sessions").is_dir()} for h in homes],
        "sees_all": bool(homes) and all((h / "sessions").is_dir() for h in homes),
        "session_files": {"total": len(sessions), "unreadable": unreadable, **verdicts},
        "claude_code_versions": sorted(versions),
        "transcripts": {"total": len(listing), "in_window": recent, "unstatable": failed},
        "cursor": {"path": str(cursor_dir(base)), "files_tracked": len(cursor.folds)},
        "hooks_installed_in": hooks, "session_env": SESSION_ENV, "problems": problems,
    }


def cmd_doctor(args: argparse.Namespace) -> int:
    report = doctor(args)
    if args.json:
        print(json.dumps(report, indent=1))
    else:
        print(f"vt-adapter-claude-code: {'ok' if report['ok'] else 'NOT OK'}")
        print(f"  machine id     {report['host'] or 'missing'}")
        print(f"  pid domain     {report['pid_domain'] or 'unknown'}")
        for home in report["homes"]:
            print(f"  home           {home['account']:<14} {home['path']}{'' if home['sessions_dir'] else '  (no sessions/: liveness unknown)'}")
        files = report["session_files"]
        print("  session files  " + ", ".join(f"{k} {v}" for k, v in files.items()))
        print(f"  transcripts    {report['transcripts']['in_window']} in the 7-day window of {report['transcripts']['total']}")
        print(f"  sees all       {report['sees_all']}")
        print(f"  cursor         {report['cursor']['path']} ({report['cursor']['files_tracked']} files)")
        print(f"  hooks          {', '.join(report['hooks_installed_in']) or 'none (log mode only)'}")
        for problem in report["problems"]:
            print(f"  problem        {problem}")
    return 0 if report["ok"] else 1


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return {"poll": cmd_poll, "hook": cmd_hook, "session-env": cmd_session_env, "doctor": cmd_doctor, "said": cmd_said,
            "classify": cmd_classify}[args.mode](args)


if __name__ == "__main__":
    raise SystemExit(main())
