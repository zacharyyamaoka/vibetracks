"""``vt feedback mine``: finding feedback in what a person said to their agents (PEP 0020).

    vt feedback mine [--since <time>] [--until <time>] [--limit N] [--dry-run] [--json] [--link-command "<cmd>"]

Zach, 2026-10-30: "in rpactice it will be much faster for the AI to kinda like mine the feedback from my conversation...
And so yes the feedback should almost link back to the conversatino transcript right... if its being mined... that is
possiblly where like URIs that open to aparticular point could be helpful."

**Why a verb and not a producer.** A producer folder belongs to the tracks that list it, and its lines are its own: a
person can only override them. A mined row lands on any track and is the person's from then on: edited, withdrawn,
marked a repeat, in the raw file, like one they typed. And a producer's folder is a pure function of its input, which a
classifier is not. So mining is one more way to file a row, stamped ``by.via: mine``.

**What the core does and does not know.** It names no agent and calls no model: each ``vt-adapter-<agent>`` that has the
modes ``said`` (a person's messages since a time) and ``classify`` does that; an adapter without them is skipped and said.
Here: which messages are new, which track each belongs to, that the words are exact, and filing the rows.

**The rules it keeps:**

- **Never the same moment twice.** A message that any row names (``link.message``) is skipped, withdrawn rows included, on
  every machine, whatever the watermark says; a re-run files nothing new. A row's id comes from its message and its
  words, so even a run that dies half way and is run again cannot file one twice.
- **Never a guessed track.** The session's join as ``vt state`` computed it, else the track's own ``vibe-sessions`` rules on
  that message's cwd and branch (``activity.join.match``, PEP 0011 §2.4), else the ``inbox`` track, where a person moves
  the row with ``vt feedback inbox move``. The row says which rule decided (``link.join``).
- **His exact words.** Each quote must be found in the message; a classifier's paraphrase is dropped and counted, never
  filed. A row with no quote is dropped too.
- **A pointer, never a copy.** The row carries ``session`` and ``message`` ids and, when a transcript store is configured,
  a link to that exact point. A pasted image travels as an attachment (stored once).

**The transcript link** is a command named in ``config.toml`` (``[feedback] transcript_link = ["…", …]``) or by
``--link-command``, so the core knows no vault: it gets ``{session, message, at, quote, dry_run}`` as one JSON line on
stdin and prints ``{ref, url}``, or ``{}`` when it can't. ``tools/transcript_link.py`` is that command for an Obsidian
vault of chat exports.

**The watermark** is ``<vt home>/mine.json``, this machine's, moved only by a real run that finished: transcripts live on
the machine that wrote them. ``--dry-run`` reads, classifies and prints, and writes nothing at all.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import hashlib
import io
import json
import os
import re
import shlex
import subprocess
import sys
from datetime import timedelta
from pathlib import Path
from typing import Any, Callable, Iterable

from ..activity.join import match, parse_rules
from . import attachments, ingest, records, rules
from . import config as cfg

INBOX = "inbox"
#: The first run with no watermark and no --since looks this far back.
FIRST_LOOK = timedelta(days=1)
DEFAULT_LIMIT = 200
BATCH = 20
ADAPTER_TIMEOUT_S = 300
PREVIEW = 400
#: A box's words, the record schema's bound.
TEXT_MAX = 2000


def exact_span(text: str, quote: str) -> str | None:
    """The stretch of ``text`` a quote names, as ``text`` has it, or None when the words are not there. Only runs of white
    space may differ (a model returns a line break as a space); anything else is a paraphrase."""

    quote = quote.strip()
    if not quote:
        return None
    if quote in text:
        return quote
    words = quote.split()
    found = re.search(r"\s+".join(re.escape(w) for w in words), text)
    return found.group(0) if found else None


def row_id(message: str, observed: str, desired: str) -> str:
    """The row's id from its moment and its words: a second run of the same moment makes the same id."""

    return "fb-" + hashlib.sha256("\x1f".join((message, observed, desired)).encode("utf-8")).hexdigest()[:8]


def mined_messages(lines: Iterable[dict]) -> set[str]:
    """Every message a row already names, in any state: never mined again."""

    seen = set()
    for line in lines:
        link = line.get("link") if line.get("type") == "feedback" else None
        if isinstance(link, dict) and isinstance(link.get("message"), str):
            seen.add(link["message"])
    return seen


def joined_sessions(root: Path) -> dict[str, tuple[str, str]]:
    """``{sid: (track, how)}`` from the owner bundle: the join ``vt state`` computed, binds and parents included."""

    out: dict[str, tuple[str, str]] = {}
    try:
        files = sorted((root / "tracks").glob("*.json"))
    except OSError:
        return out
    for path in files:
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for session in doc.get("sessions") or []:
            join = session.get("join") or {}
            if isinstance(session.get("sid"), str) and doc.get("id") and join.get("by"):
                out.setdefault(session["sid"], (doc["id"], f"{join['by']}:{join.get('rule')}"))
    return out


class Tracks:
    """Which track a message belongs to (see the module's docstring): never a guess."""

    def __init__(self, config: cfg.Config) -> None:
        notes = records.all_notes(config)
        self.known = set(notes)
        self.rules = [parse_rules(tid, note.data.get("vibe-sessions")) for tid, note in sorted(notes.items())]
        self.joined = joined_sessions(cfg.local_dir() / "bundle")

    def of(self, message: dict) -> tuple[str, str]:
        hit = self.joined.get(message["session"])
        if not (hit and hit[0] in self.known):
            track, join = match(self.rules, branch=message.get("branch"), cwd=message.get("cwd"), title=message.get("title"),
                                known=self.known)
            hit = (track, f"{join['by']}:{join['value']}") if track else None
        if hit is None:
            return INBOX, "inbox"
        return self.checked(hit, message)

    def checked(self, hit: tuple[str, str], message: dict) -> tuple[str, str]:
        """A weak rule that the session's own branch contradicts is not an answer: two signals disagree, so the inbox.
        WHY (measured on PEP 0020's sample): a worktree of the vault named ``claude/robotparts-…`` joined the vault's track
        by ``cwd``, and 9 of its 11 rows were about another product. A bind or a branch rule is a decision and stands."""

        track, how = hit
        if how.startswith(("bind", "branch", "parent")):
            return hit
        branch = str(message.get("branch") or "")
        named = sorted(t for t in self.known if t != track and len(t) > 3 and t in branch)
        return (INBOX, f"inbox: {how}, but the branch says {named[0]}"[:200]) if named else hit


def _adapter(exe: Path, mode: str, *args: str, stdin: str | None = None, timeout: float = ADAPTER_TIMEOUT_S) -> str | None:
    """One adapter mode's stdout, or None when this adapter has no such mode."""

    done = subprocess.run([*ingest.adapter_command(exe, mode), *args], input=stdin, capture_output=True, text=True,
                          timeout=timeout, env=ingest.adapter_env(exe, dict(os.environ)))
    if done.returncode == 2 and "invalid choice" in (done.stderr or ""):
        return None
    if done.returncode != 0:
        raise records.VerbError(f"{exe.name} {mode}: {(done.stderr or done.stdout).strip()[:300]}")
    return done.stdout


def link_command(config: cfg.Config, given: str | None) -> list[str] | None:
    if given:
        return shlex.split(given)
    named = config.section("feedback").get("transcript_link")
    return [str(p) for p in named] if isinstance(named, list) and named else None


def transcript_link(command: list[str] | None, message: dict, quote: str, join: str, dry_run: bool) -> dict[str, Any]:
    """The row's ``link``: the moment's own ids, and where to open it when a command can say."""

    link: dict[str, Any] = {"kind": "transcript", "session": message["session"], "message": message["message"],
                            "at": rules.fmt_ts(rules.parse_ts(message["at"])), "join": join[:200]}
    if command is None:
        return link
    ask = json.dumps({"session": message["session"], "message": message["message"], "at": message["at"], "quote": quote,
                      "dry_run": dry_run}, ensure_ascii=False)
    try:
        done = subprocess.run(command, input=ask, capture_output=True, text=True, timeout=60)
        said = json.loads(done.stdout or "{}") if done.returncode == 0 else {}
    except (OSError, ValueError, subprocess.SubprocessError):
        said = {}
    for key in ("ref", "url"):
        if isinstance(said.get(key), str) and said[key]:
            link[key] = said[key]
    return link


def ensure_inbox(ctx: records.Ctx) -> None:
    """The inbox is a track like any other (PEP 0011 §14: one concept), made the first time a row needs it."""

    if records.find_note(INBOX, ctx.config) is None:
        # WHY quiet: what this verb prints is its own report (--json is read by machines)
        with contextlib.redirect_stdout(io.StringIO()):
            made = records.run("new", [str(ctx.config.home), INBOX, "--title", "Inbox"])
        if made != 0:
            raise records.VerbError("could not make the inbox track")


def _images(message: dict, ctx: records.Ctx, note: records.Note | None) -> list[str]:
    """The pictures pasted in the message, stored once in the track's space: "a picture is worth 100% words"."""

    out: list[str] = []
    for image in message.get("images") or []:
        try:
            data = base64.b64decode(image.get("data") or "", validate=True)
            if note is not None:
                out.append(attachments.store(note.space.root, io.BytesIO(data))[0])
        except (ValueError, attachments.Refused):
            continue
    return list(dict.fromkeys(out))


def mine(args: argparse.Namespace, ctx: records.Ctx,
         ask: Callable[[Path, list[dict]], list[dict]] | None = None) -> dict[str, Any]:
    """One pass; returns what it found (and, without ``--dry-run``, filed)."""

    state_file = cfg.local_dir() / "mine.json"
    try:
        marks = json.loads(state_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        marks = {}
    now = ctx.now
    report: dict[str, Any] = {"dry_run": bool(args.dry_run), "agents": {}, "messages": 0, "known": 0, "classified": 0,
                              "found": 0, "not_exact": 0, "rows": [], "skipped_agents": []}
    said = records.read_records(ctx.config)
    seen = mined_messages(s.line for s in said.of_type("feedback"))
    tracks = Tracks(ctx.config)
    command = link_command(ctx.config, args.link_command)
    newest: dict[str, str] = {}
    for agent, exe in sorted(ingest.find_adapters(ctx.config).items()):
        since = args.since or marks.get(agent) or rules.fmt_ts(now - FIRST_LOOK)
        until = args.until or rules.fmt_ts(now)
        output = _adapter(exe, "said", "--since", since, "--until", until, "--limit", str(args.limit))
        if output is None:
            report["skipped_agents"].append(agent)
            continue
        messages = [json.loads(line) for line in output.splitlines() if line.strip()]
        report["agents"][agent] = {"since": since, "until": until, "messages": len(messages)}
        report["messages"] += len(messages)
        fresh = [m for m in messages if m["message"] not in seen]
        report["known"] += len(messages) - len(fresh)
        for start in range(0, len(fresh), args.batch):
            batch = fresh[start:start + args.batch]
            items = [{"n": start + i, "text": m["text"]} for i, m in enumerate(batch)]
            report["classified"] += len(items)
            answers = ask(exe, items) if ask else json.loads(
                _adapter(exe, "classify", stdin=json.dumps({"messages": items}, ensure_ascii=False)) or "[]")
            for found in answers:
                index = found.get("n")
                if not isinstance(index, int) or not start <= index < start + len(batch):
                    continue
                report["found"] += 1
                _one(batch[index - start], found, tracks, command, report, ctx, args)
        if messages:
            newest[agent] = max((m["at"] for m in messages), key=lambda at: rules.parse_ts(at))
    if not args.dry_run and newest:
        cfg.local_dir().mkdir(parents=True, exist_ok=True)
        state_file.write_text(json.dumps({**marks, **newest}, indent=1) + "\n", encoding="utf-8")
    return report


def _one(message: dict, found: dict, tracks: Tracks, command: list[str] | None, report: dict, ctx: records.Ctx,
         args: argparse.Namespace) -> None:
    text = message["text"]
    words = {}
    for box in ("observed", "desired"):
        quote = found.get(box) if isinstance(found.get(box), str) else ""
        if quote.strip():
            span = exact_span(text, quote)
            if span is None:
                report["not_exact"] += 1
                return
            words[box] = span[:TEXT_MAX]
    if not words:
        return
    track, join = tracks.of(message)
    polarity = "positive" if found.get("polarity") == "positive" else "negative"
    rid = row_id(message["message"], words.get("observed", ""), words.get("desired", ""))
    link = transcript_link(command, message, words.get("observed") or words.get("desired"), join, bool(args.dry_run))
    row = {"id": rid, "track": track, "polarity": polarity, **words, "link": link, "session_title": message.get("title"),
           "preview": text[:PREVIEW], "cwd": message.get("cwd"), "branch": message.get("branch")}
    report["rows"].append(row)
    if args.dry_run:
        return
    if track == INBOX:
        ensure_inbox(ctx)
    note = records.find_note(track, ctx.config)
    media = _images(message, ctx, note)
    line = {"type": "feedback", "track": track, "by": ctx.by("mine"), "kind": "filed", "target": {"kind": "issue", "id": rid},
            "polarity": polarity, **words, "link": link, "said_at": link["at"], **({"observed_media": media} if media else {})}
    records.say(line, now=ctx.now)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vt feedback mine", description="Find feedback in what you said to your agents and "
                                     "file it as rows: your exact words, each row linked to that point in the transcript, "
                                     "never the same moment twice, never a guessed track (no rule: the inbox track).")
    parser.add_argument("--since", help="from this time (RFC 3339); default: where the last run stopped, else a day ago")
    parser.add_argument("--until", help="up to this time (RFC 3339); default: now")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help="at most this many messages per agent, the newest")
    parser.add_argument("--batch", type=int, default=BATCH, help="messages per classifier call")
    parser.add_argument("--dry-run", action="store_true", help="read, classify and print; write nothing at all")
    parser.add_argument("--link-command", help="the command that turns a moment into a link (default: config.toml's "
                                               "[feedback] transcript_link)")
    parser.add_argument("--json", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        ctx = records.Ctx.load()
        report = mine(args, ctx)
    except (records.VerbError, cfg.ConfigError) as exc:
        print(f"vt feedback mine: {exc}", file=sys.stderr)
        return getattr(exc, "code", records.EXIT_ERROR)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
        return 0
    verb = "would file" if args.dry_run else "filed"
    print(f"{report['messages']} messages, {report['known']} already mined, {report['classified']} classified: "
          f"{len(report['rows'])} rows {verb}" + (f", {report['not_exact']} dropped (not his exact words)" if report["not_exact"] else ""))
    for row in report["rows"]:
        where = row["link"].get("ref") or row["link"].get("session")
        print(f"  {row['track']}  {row['polarity'][:3]}  {row['id']}  ({row['link']['join']})")
        for box in ("observed", "desired"):
            if row.get(box):
                print(f"    {box}: {row[box][:160]}")
        print(f"    from: {where}")
    if report["skipped_agents"]:
        print(f"no `said` mode, skipped: {', '.join(report['skipped_agents'])}")
    return 0


__all__ = ["INBOX", "Tracks", "exact_span", "main", "mine", "mined_messages", "row_id", "transcript_link"]
