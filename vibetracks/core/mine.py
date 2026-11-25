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
- **Never the same words twice.** A person pastes one note into several chats, so the same words turn up in more than one
  session, and some are already filed by hand. A found row whose words (case, white space and punctuation aside) are the
  words of any row on any track, withdrawn ones included, or of a row found earlier in this run, is the same moment pasted
  again: it is not filed and is counted as a duplicate. The same idea in other words is a real repeat and is filed; the
  repeat suggestions (PEP 0020 §8) deal with it. See :class:`Earlier` for the rule.
- **Never a guessed track.** The content decides: the classifier is given every track's id, title and the first line of its
  purpose and names the track the feedback is *about* (a person reacts to Robot Parts while talking to an agent in a
  Vibe Tracks chat). Only a real track id is taken, else the session's join as ``vt state`` computed it, else the track's
  own ``vibe-sessions`` rules on that message's cwd and branch (``activity.join.match``, PEP 0011 §2.4), else no track at all:
  an untagged row is just a row (PEP 0023). The report says which rule decided.
- **His exact words.** Each quote must be found in the message; a classifier's paraphrase is dropped and counted, never
  filed. A row with no quote is dropped too.
- **A pointer, never a copy.** The row carries ``session`` and ``message`` ids and, when a transcript store is configured,
  a link to that exact point. A pasted image travels as an attachment (stored once).

**The transcript link** is a command named in ``config.toml`` (``[feedback] transcript_link = ["…", …]``) or by
``--link-command``, so the core knows no vault: it gets ``{session, message, at, quote, dry_run}`` as one JSON line on
stdin and prints ``{ref, url}``, or ``{}`` when it can't. ``tools/transcript_link.py`` is that command for an Obsidian
vault of chat exports.

**The watermark** is ``<vt home>/mine.json``, this machine's, moved only by a real run that finished, and only forward: a
run that fails (the classifier not logged in, a timeout) or looks at an older window leaves it where it was, so nothing
is lost. Transcripts live on the machine that wrote them. ``--dry-run`` reads, classifies and prints, and writes nothing
at all.
"""

from __future__ import annotations

import argparse
import base64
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
from . import attachments, feedback_notes, ingest, records, rules
from . import config as cfg

#: The first run with no watermark and no --since looks this far back.
FIRST_LOOK = timedelta(days=1)
DEFAULT_LIMIT = 200
BATCH = 20
ADAPTER_TIMEOUT_S = 300
#: How much of a failed adapter's stderr an error keeps: its end, cut at a line (``adapter_said``).
ADAPTER_SAID_MAX = 2000
PREVIEW = 400
#: A box's words, the record schema's bound.
TEXT_MAX = 2000
#: The words the shorter of two texts needs before it can make them the same moment (see :class:`Earlier`).
MIN_WORDS = 4
#: A track's purpose line in the classifier's prompt: a hint to choose by, never stored.
PURPOSE_MAX = 300


def words_of(text: str) -> str:
    """``text`` as plain lower-case words: case, white space and punctuation gone, nothing else changed."""

    return re.sub(r"[\W_]+", " ", text.casefold()).strip()


class Earlier:
    """The words already filed on any track, withdrawn rows included, and found earlier in this run: is this the same
    moment pasted again?

    **The rule.** A row has up to three texts, its observed words, its desired words and the two together. Two rows are the
    same moment when one text of each is, as :func:`words_of` has it, equal or whole words inside the other, and the shorter
    has at least :data:`MIN_WORDS` words. So "not just a link" inside "The Cad should be shown as a 3D preview not just a
    link:" is the same moment, in either order, and so is one box of a row inside both boxes of another.

    WHY a floor of 4 words, and on equality too: a fragment of one to three words ("too slow", "looks good", "not a link")
    is said about a dozen different things, and filing it twice is cheap while dropping a real moment is a loss nobody sees.
    Four is the shortest fragment measured on the real sample that still names one claim ("not just a link"). WHY whole
    words and not characters: "cannot just a linked" is not "not just a link". Words that differ are never merged here, even
    when the idea is the same: that is a repeat, which a person or the repeat suggestions mark."""

    def __init__(self) -> None:
        self.rows: list[tuple[str, list[str]]] = []

    @staticmethod
    def texts(observed: str, desired: str) -> list[str]:
        mine = [words_of(observed or ""), words_of(desired or "")]
        both = words_of(f"{observed or ''} {desired or ''}")
        return [t for t in dict.fromkeys([*mine, both]) if t]

    def add(self, rid: str, observed: str, desired: str) -> None:
        texts = self.texts(observed, desired)
        if texts:
            self.rows.append((rid, texts))

    def same(self, observed: str, desired: str) -> str | None:
        """The id of the earlier row these words repeat verbatim, or None."""

        ours = self.texts(observed, desired)
        for rid, theirs in self.rows:
            if any(self._inside(a, b) for a in ours for b in theirs):
                return rid
        return None

    @staticmethod
    def _inside(a: str, b: str) -> bool:
        short, long = (a, b) if len(a) <= len(b) else (b, a)
        return len(short.split()) >= MIN_WORDS and f" {short} " in f" {long} "


def earlier_rows(lines: Iterable[dict], notes: Iterable[Any] = ()) -> Earlier:
    """Every note in the registry as it stands, withdrawn ones too, and every feedback record: an override of a producer's words,
    and any row not migrated yet."""

    from . import issues  # noqa: PLC0415

    pool = Earlier()
    for note in notes:
        pool.add(note.id, note.sections.get("Observed", ""), note.sections.get("Desired", ""))
    for book in issues.fold_feedback(lines):
        for folded in book.values():
            fields = folded.fields
            pool.add(folded.id, *(fields[box] if isinstance(fields.get(box), str) else "" for box in ("observed", "desired")))
    return pool


def purpose_line(note: records.Note) -> str:
    """The first line of a track's purpose: the first prose line of its note, else its goal, as a hint for the classifier."""

    body = re.sub(r"^\ufeff?---\r?\n.*?\r?\n---[ \t]*(?:\r?\n|$)", "", note.text, count=1, flags=re.S)
    for line in body.splitlines():
        line = line.strip()
        if line and not line.startswith(("#", ">", "```", "---", "![[", "|")):
            return line[:PURPOSE_MAX]
    goal = note.data.get("vibe-goal")
    return goal.strip()[:PURPOSE_MAX] if isinstance(goal, str) else ""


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


def mined_messages(lines: Iterable[dict], notes: Iterable[Any] = ()) -> set[str]:
    """Every message a row already names, in any state: never mined again. A note names it in ``reacting_to``, ``<session>#<message>``."""

    seen = {note.data["reacting_to"].rsplit("#", 1)[1] for note in notes
            if isinstance(note.data.get("reacting_to"), str) and "#" in note.data["reacting_to"]}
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
        self.notes = notes
        self.known = set(notes)
        self.rules = [parse_rules(tid, note.data.get("vibe-sessions")) for tid, note in sorted(notes.items())]
        self.joined = joined_sessions(cfg.local_dir() / "bundle")

    def catalog(self) -> list[dict[str, str]]:
        """What the classifier is told to choose a track by: id, title and the first line of the purpose."""

        out = []
        for tid, note in sorted(self.notes.items()):
            title = note.data.get("vibe-title")
            out.append({"id": tid, "title": title if isinstance(title, str) and title.strip() else tid,
                        "purpose": purpose_line(note)})
        return out

    def of(self, message: dict, named: Any = None) -> tuple[str | None, str]:
        """``(track, how)``: the track the classifier named if it is a real one, else the session's, else none."""

        if isinstance(named, str) and named in self.known:
            return named, f"classifier:{named}"
        hit = self.joined.get(message["session"])
        if not (hit and hit[0] in self.known):
            track, join = match(self.rules, branch=message.get("branch"), cwd=message.get("cwd"), title=message.get("title"),
                                known=self.known)
            hit = (track, f"{join['by']}:{join['value']}") if track else None
        if hit is None:
            return None, "no rule"
        return self.checked(hit, message)

    def checked(self, hit: tuple[str, str], message: dict) -> tuple[str | None, str]:
        """A weak rule that the session's own branch contradicts is not an answer: two signals disagree, so no track.
        WHY (measured on PEP 0020's sample): a worktree of the vault named ``claude/robotparts-…`` joined the vault's track
        by ``cwd``, and 9 of its 11 rows were about another product. A bind or a branch rule is a decision and stands."""

        track, how = hit
        if how.startswith(("bind", "branch", "parent")):
            return hit
        branch = str(message.get("branch") or "")
        named = sorted(t for t in self.known if t != track and len(t) > 3 and t in branch)
        return (None, f"no track: {how}, but the branch says {named[0]}"[:200]) if named else hit


def _adapter(exe: Path, mode: str, *args: str, stdin: str | None = None, timeout: float = ADAPTER_TIMEOUT_S) -> str | None:
    """One adapter mode's stdout, or None when this adapter has no such mode."""

    try:
        done = subprocess.run([*ingest.adapter_command(exe, mode), *args], input=stdin, capture_output=True, text=True,
                              timeout=timeout, env=ingest.adapter_env(exe, dict(os.environ)))
    except subprocess.TimeoutExpired:
        raise records.VerbError(f"{exe.name} {mode}: no answer in {timeout:.0f} s") from None
    if done.returncode == 2 and "invalid choice" in (done.stderr or ""):
        return None
    if done.returncode != 0:
        said = adapter_said(done.stderr or done.stdout)
        # WHY: an adapter's own one-line error already names it ("vt-adapter-claude-code classify: ..."); said twice
        # in the journal, 2026-11-25
        said = said[len(f"{exe.name} {mode}: "):] if said.startswith(f"{exe.name} {mode}: ") else said
        raise records.VerbError(f"{exe.name} {mode}: {said}")
    return done.stdout


def adapter_said(text: str, limit: int = ADAPTER_SAID_MAX) -> str:
    """What a failed adapter said, for the error: all of it when short, else its last ``limit`` characters from a line's
    start, after a ``…`` line. WHY the end: a traceback's error is its last line. Until 2026-11-25 the miner kept the
    first 300 characters, so the hourly vt-feedback-mine.service journal showed "Traceback (most recent call last)" and
    two frames, every hour, and never the error (the classifier's account had signed out)."""

    text = (text or "").strip()
    if len(text) <= limit:
        return text
    tail = text[-limit:]
    start = tail.find("\n")
    return "…\n" + (tail[start + 1:] if 0 <= start < len(tail) - 1 else tail)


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


def _images(message: dict, root: Path) -> list[str]:
    """The pictures pasted in the message, stored once beside the notes: "a picture is worth 100% words"."""

    out: list[str] = []
    for image in message.get("images") or []:
        try:
            out.append(attachments.store(root, io.BytesIO(base64.b64decode(image.get("data") or "", validate=True)))[0])
        except (ValueError, attachments.Refused):
            continue
    return list(dict.fromkeys(out))


def mine(args: argparse.Namespace, ctx: records.Ctx,
         ask: Callable[[Path, list[dict], list[dict]], list[dict]] | None = None) -> dict[str, Any]:
    """One pass; returns what it found (and, without ``--dry-run``, filed)."""

    state_file = cfg.local_dir() / "mine.json"
    try:
        marks = json.loads(state_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        marks = {}
    now = ctx.now
    report: dict[str, Any] = {"dry_run": bool(args.dry_run), "agents": {}, "messages": 0, "known": 0, "classified": 0,
                              "found": 0, "not_exact": 0, "duplicates": 0, "duplicate_rows": [], "rows": [],
                              "skipped_agents": []}
    said = records.read_records(ctx.config)
    notes = feedback_notes.read_all(feedback_notes.configured_folder(ctx.config),
                                    {name: Path(entry.path) for name, entry in ctx.config.spaces.items()})
    seen = mined_messages((s.line for s in said.of_type("feedback")), notes)
    tracks = Tracks(ctx.config)
    catalog = tracks.catalog()
    earlier = earlier_rows((s.line for s in said.of_type("feedback")), notes)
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
            answers = ask(exe, items, catalog) if ask else _classified(exe, items, catalog)
            for found in answers:
                index = found.get("n")
                if not isinstance(index, int) or not start <= index < start + len(batch):
                    continue
                report["found"] += 1
                _one(batch[index - start], found, tracks, earlier, command, report, ctx, args)
        if messages:
            newest[agent] = max((m["at"] for m in messages), key=lambda at: rules.parse_ts(at))
    if not args.dry_run and newest:
        cfg.local_dir().mkdir(parents=True, exist_ok=True)
        # WHY only forward: a run over an older window (--until) must not make the next default look at it again
        moved = {agent: at for agent, at in newest.items() if not _later(marks.get(agent), at)}
        state_file.write_text(json.dumps({**marks, **moved}, indent=1) + "\n", encoding="utf-8")
    return report


def _later(mark: Any, at: str) -> bool:
    """Is the existing watermark ``mark`` at or after ``at``?"""

    try:
        return isinstance(mark, str) and rules.parse_ts(mark) >= rules.parse_ts(at)
    except (ValueError, TypeError):
        return False


def _classified(exe: Path, items: list[dict], catalog: list[dict]) -> list[dict]:
    """The classifier's answers for a batch; a failed call raises and the run ends before the watermark moves."""

    body = _adapter(exe, "classify", stdin=json.dumps({"messages": items, "tracks": catalog}, ensure_ascii=False))
    try:
        answers = json.loads(body or "[]")
    except ValueError:
        raise records.VerbError(f"{exe.name} classify: its answer is not JSON: {(body or '')[:200]!r}") from None
    if not isinstance(answers, list):
        raise records.VerbError(f"{exe.name} classify: its answer is not a list")
    return [a for a in answers if isinstance(a, dict)]


def _one(message: dict, found: dict, tracks: Tracks, earlier: Earlier, command: list[str] | None, report: dict,
         ctx: records.Ctx, args: argparse.Namespace) -> None:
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
    twin = earlier.same(words.get("observed", ""), words.get("desired", ""))
    if twin:
        report["duplicates"] += 1
        report["duplicate_rows"].append({"message": message["message"], "of": twin,
                                         "words": words.get("observed") or words.get("desired")})
        return
    track, join = tracks.of(message, found.get("track"))
    polarity = "positive" if found.get("polarity") == "positive" else "negative"
    rid = row_id(message["message"], words.get("observed", ""), words.get("desired", ""))
    link = transcript_link(command, message, words.get("observed") or words.get("desired"), join, bool(args.dry_run))
    row = {"id": rid, "track": track, "polarity": polarity, **words, "link": link, "session_title": message.get("title"),
           "preview": text[:PREVIEW], "cwd": message.get("cwd"), "branch": message.get("branch")}
    report["rows"].append(row)
    earlier.add(rid, words.get("observed", ""), words.get("desired", ""))
    if args.dry_run:
        return
    by = ctx.by("mine")
    folder = feedback_notes.home_folder(ctx.config)
    embeds = [feedback_notes.embed_of(name) for name in _images(message, folder.parent)]
    observed = "\n\n".join(part for part in [words.get("observed", ""), *embeds] if part)
    props = {"polarity": polarity, "added": feedback_notes.local_stamp(rules.parse_ts(link["at"])), "from": records.person_name(by),
             "filed_by": by["agent"] if isinstance(by.get("agent"), str) else "vt feedback mine", "words": "exact",
             "tracks": [track] if track else [], "source": link.get("ref") or link.get("url"),
             "reacting_to": f"{message['session']}#{message['message']}", "model": message.get("model")}
    feedback_notes.create(folder, props, {"Observed": observed, "Desired": words.get("desired", ""), "Why": ""}, ctx.now, rid=rid, via="mine")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vt feedback mine", description="Find feedback in what you said to your agents and "
                                     "file it as rows: your exact words, each row linked to that point in the transcript, "
                                     "never the same moment twice, never a guessed track (no rule: no track).")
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
          f"{len(report['rows'])} rows {verb}" + (f", {report['duplicates']} duplicates (same words as a row already there)" if report["duplicates"] else "") + (f", {report['not_exact']} dropped (not his exact words)" if report["not_exact"] else ""))
    for row in report["rows"]:
        where = row["link"].get("ref") or row["link"].get("session")
        print(f"  {row['track'] or '(no track)'}  {row['polarity'][:3]}  {row['id']}  ({row['link']['join']})")
        for box in ("observed", "desired"):
            if row.get(box):
                print(f"    {box}: {row[box][:160]}")
        print(f"    from: {where}")
    if report["skipped_agents"]:
        print(f"no `said` mode, skipped: {', '.join(report['skipped_agents'])}")
    return 0


__all__ = ["MIN_WORDS", "Earlier", "Tracks", "earlier_rows", "words_of", "exact_span", "main", "mine", "mined_messages", "row_id", "transcript_link"]
