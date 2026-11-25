"""The modes of ``vt-adapter-notes``: poll, session-env, doctor (PEP 0011 §2.7), and the two that only ``vt feedback mine``
runs (PEP 0020): said, classify. No hook: a note has no agent to hook."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone

from . import NAME, SESSION_ENV
from .said import classify, notes_in_scope, parse_ts, poll, read_config, read_seen, said, state_file


def _when(value: str | None) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    when = parse_ts(value)
    if when is None:
        raise SystemExit(f"{value!r} is not an RFC 3339 time with an offset")
    return when


def cmd_poll(args: argparse.Namespace) -> int:
    problem = None
    try:
        poll(read_config(), _when(args.now))
    except OSError as exc:
        problem = f"could not keep {state_file()}: {exc.strerror or exc}"[:200]
    # WHY sees_all true with nothing open: this adapter owns no session, so none of its sids can read unknown
    print(json.dumps({"schema": "vt-adapter/1", "name": NAME, "ok": True, "problem": problem, "sees_all": True, "open": [],
                      "unsure": [], "session_env": SESSION_ENV}))
    return 0


def cmd_said(args: argparse.Namespace) -> int:
    for message in said(read_config(), _when(args.since), _when(args.until or args.now), args.limit):
        print(json.dumps(message, ensure_ascii=False))
    return 0


def cmd_classify(args: argparse.Namespace) -> int:
    asked = json.loads(sys.stdin.read())
    try:
        found = classify(asked["messages"], args.model, tracks=asked.get("tracks"))
    except RuntimeError as error:  # the classifier failed and said why: one line, never a traceback (vt feedback mine)
        print(f"vt-adapter-notes classify: {error}", file=sys.stderr)
        return 1
    print(json.dumps(found, ensure_ascii=False))
    return 0


def cmd_session_env(_args: argparse.Namespace) -> int:
    print(json.dumps({"agent": NAME, "env": SESSION_ENV, "sid": None}))
    return 1


def doctor() -> dict:
    config = read_config()
    found, skipped = notes_in_scope(config)
    voice = [note for note in found if note.voice]
    state = state_file()
    return {"adapter": NAME, "vault": str(config.vault) if config.vault else None, "start": config.start.isoformat(),
            "notes": len(found) - len(voice), "paragraphs": sum(len(note.paragraphs) for note in found),
            "voice": {"files": len(voice) + len(skipped), "his": len(voice), "skipped": len(skipped)},
            "state": str(state), "notes_seen": len(read_seen(state))}


def cmd_doctor(args: argparse.Namespace) -> int:
    report = doctor()
    if args.json:
        print(json.dumps(report, indent=1))
    elif report["vault"] is None:
        print("vt-adapter-notes: off, no vault named ([feedback.notes] vault in config.toml)")
    else:
        voice = report["voice"]
        print(f"vt-adapter-notes: {report['vault']} from {report['start']}: {report['notes']} note(s), {report['paragraphs']} paragraph(s); "
              f"voice {voice['his']} of {voice['files']} file(s) name him, {voice['skipped']} skipped")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vt-adapter-notes", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("poll", help="notice new paragraphs, then print the vt-adapter/1 status line")
    p.add_argument("--now", help="the clock, RFC 3339 (tests)")
    sub.add_parser("session-env", help="always no session: a note is not an agent's")
    d = sub.add_parser("doctor", help="what this adapter can see on this host")
    d.add_argument("--json", action="store_true")
    s = sub.add_parser("said", help="a person's own paragraphs in a window, one JSON line each (vt feedback mine)")
    s.add_argument("--since", required=True)
    s.add_argument("--until")
    s.add_argument("--limit", type=int)
    s.add_argument("--now", help="the clock, RFC 3339 (tests)")
    c = sub.add_parser("classify", help="stdin {messages: [{n, text}], tracks: [{id, title, purpose}]}: the feedback in them, as JSON (vt feedback mine)")
    c.add_argument("--model", default="sonnet")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return {"poll": cmd_poll, "session-env": cmd_session_env, "doctor": cmd_doctor, "said": cmd_said, "classify": cmd_classify}[args.mode](args)


if __name__ == "__main__":
    raise SystemExit(main())
