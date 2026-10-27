"""``vt apply [--space NAME] [--track ID] [--dry-run] [--json]``: the writer host applies note edits and new notes.

PEP 0011 §2.5, §4: every machine says what it wants changed as a record (``vt set`` → ``edit``, ``vt new`` on a
non-writer host or by an agent → ``create``); only the space's **writer host** writes ``tracks/<id>.md``. On each space
this machine is the writer of, every ``edit`` and ``create`` record (from every space this host reads, in record order)
is decided, first match wins:

``edit``
  1. **refused** when it came from a machine not in ``space.yaml``'s ``owner_hosts``, or sets a key no edit may set
     (``vibe-kpi``, ``-readme``, ``-tabs``, ``-reports``, ``-spec``, ``vibe-sessions``: they point at files or steer the
     join, so they are edited on the writer host only. WHY: a remote edit could otherwise point an export at any local
     file), or its value is not a valid value of its key;
  2. **proposed** when an agent made it and no person has decided it; **rejected** when a person rejected it. An
     agent's own ``accept`` is **ignored and flagged**, like a fix that edits its own test (PEP 0009). WHY every key is
     a proposal, not only the destination: a raised stall rule, a picked headline or a lowered target changes the
     computed verdict with no change in what was measured;
  3. **already** when the note's value is the edit's value; **stale** when ``base`` is not the note's current sha256:
     the note changed after the edit was made, so it is shown as not applied, never merged over (make it again);
  4. otherwise **applied**: only that key's span of the front matter changes (``edits.replace_frontmatter_entry``),
     written atomically.

``create``
  refused (unlisted machine; a key that points at files or steers the join from another machine or an agent; a note
  that fails the strict schema, a parent outside the space, an id already used) · rejected (a person rejected it) ·
  **exists** (``tracks/<id>.md`` is there: vt never overwrites a note) · **applied** (written, never over a file). An
  agent's new track is applied without an accept (PEP 0011 §15, amended 2026-10-26), and the track file says it was
  added by an agent. **Undo stays with the person:** rejecting the agent's record that wrote a note archives that note
  (``vibe-status: archived``, while the note carries no status of its own); accepting it again keeps the track.

Nothing here is stored: every outcome is recomputed from the records and the notes on each pass, so ``vt apply`` is
idempotent (an applied edit's base no longer matches) and two passes give the same notes. ``tick(*, config, now)`` is
the seam ``vt tick`` and ``vt service run`` call (core/service.py).

Exit status: 0, or 1 on an error (a note that could not be written).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import yaml

from . import config as cfg
from . import records as rec
from . import rules
from . import space as spaces_mod
from .check import front_matter
from .schema import json_equal
from ..edits import _lines_keepends, _span_end, replace_frontmatter_entry
from ..notes import FRONTMATTER

OUTCOMES = ("applied", "already", "exists", "proposed", "rejected", "stale", "refused", "waiting")


@dataclass
class Decision:
    record: str
    type: str
    track: str
    space: str
    outcome: str
    why: str
    by: dict = field(default_factory=dict)
    key: str | None = None
    value: Any = None
    flags: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        out = {"record": self.record, "type": self.type, "track": self.track, "space": self.space,
               "outcome": self.outcome, "why": self.why, "by": self.by}
        if self.type == "edit":
            out.update(key=self.key, value=self.value)
        if self.flags:
            out["flags"] = self.flags
        return out


# ------------------------------------------------------------------------------------------------ one key, one note


def _drop_key(markdown: str, key: str) -> str:
    """The note without ``key`` in its front matter; every other byte as it was."""

    match = FRONTMATTER.match(markdown)
    if not match:
        return markdown
    lines = _lines_keepends(match.group("yaml"))
    bare = [line.rstrip("\r\n") for line in lines]
    out, index = [], 0
    key_line = re.compile(rf"^{re.escape(key)}\s*:")
    while index < len(lines):
        if key_line.match(bare[index]):              # a top-level key only: never a nested one of the same name
            index = _span_end(bare, index + 1)
            continue
        out.append(lines[index])
        index += 1
    source = "".join(out)
    if not match.group("yaml").endswith(("\r", "\n")):
        # the block's last line carries no ending (the one before ``---`` belongs to the delimiter): keep it so
        source = re.sub(r"(\r\n|\n|\r)\Z", "", source)
    return markdown[:match.start("yaml")] + source + markdown[match.end("yaml"):]


def apply_value(text: str, key: str, value: Any) -> str:
    """``text`` with ``key`` set to ``value`` (removed when None). Deterministic: the writer host and a machine that
    simulates its own pending edits (``expected_base``) compute the same bytes."""

    if value is None:
        return _drop_key(text, key)
    return replace_frontmatter_entry(text, key, value)


def _write_atomic(path: Path, text: str) -> None:
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.chmod(tmp, path.stat().st_mode & 0o777)
        except OSError:
            pass
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def write_value(path: Path, base: str, key: str, value: Any) -> bool:
    """Set one key in the note at ``path`` if its bytes still hash to ``base``; True when the file changed.

    Raises ``rec.VerbError`` when the note changed since ``base`` (the fence) or the edit would leave it unreadable."""

    raw = path.read_bytes()
    if rec.sha256(raw) != base:
        raise rec.VerbError(f"{path.name} changed since it was read; read it again")
    text = raw.decode("utf-8")
    try:
        updated = apply_value(text, key, value)
    except Exception as exc:  # noqa: BLE001 - VibeTracksError from the splicer: a corrupting edit
        raise rec.VerbError(str(exc)) from exc
    if updated == text:
        return False
    if rec.sha256(path.read_bytes()) != base:          # re-checked immediately before the rename
        raise rec.VerbError(f"{path.name} changed while it was being edited; read it again")
    _write_atomic(path, updated)
    return True


def expected_base(note: rec.Note, said: rec.SaidRead, host: str) -> str:
    """The base for this host's next person edit of ``note``: the sha of the note as it will be once this host's own
    earlier edits, still waiting on the writer, are applied in order.

    WHY: ``vt set a title X`` then ``vt set a priority 2`` on a laptop are both made before the writer has applied
    either; with the note's current sha as both bases the second would always arrive stale. The writer applies the
    first, and the bytes it writes are exactly what this simulation computed, so the second's base matches. An agent's
    edit never chains: a proposal may be rejected."""

    text, sha = note.text, note.sha
    for s in said.of_type("edit"):
        line = s.line
        if line.get("track") != note.track or line.get("host") != host or rec.is_agent(line) or s.bad_key:
            continue
        if line.get("base") != sha:
            continue
        try:
            text = apply_value(text, line["key"], line.get("value"))
        except Exception:  # noqa: BLE001 - an edit the writer would refuse: the chain stops here
            break
        sha = rec.sha256(text.encode("utf-8"))
    return sha


# ------------------------------------------------------------------------------------------------ deciding


def _space_yaml(root: Path) -> dict | None:
    try:
        data = yaml.safe_load((root / "space.yaml").read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return None
    return data if isinstance(data, dict) else None


def _decisions_of(said: rec.SaidRead) -> tuple[dict[str, rec.Said], list[rec.Said]]:
    """``({proposal id: the latest person accept or reject}, [agents' accepts and rejects])``."""

    latest: dict[str, rec.Said] = {}
    agents: list[rec.Said] = []
    for s in said.of_type("accept", "reject"):
        of = s.line.get("of") or {}
        if of.get("kind") != "record":
            continue
        if rec.is_agent(s.line):
            agents.append(s)
            continue
        latest[of["id"]] = s
    return latest, agents


def _who(line: dict) -> str:
    by = line.get("by") or {}
    return f"{by.get('agent')} ({by.get('sid')})" if by.get("agent") else str(by.get("person"))


class Applier:
    """One pass over the spaces this host is the writer of."""

    def __init__(self, config: cfg.Config, now: datetime, dry_run: bool = False,
                 tracks: set[str] | None = None, only_spaces: Iterable[str] | None = None) -> None:
        self.config = config
        self.now = now
        self.dry_run = dry_run
        self.tracks = tracks
        self.host = cfg.this_host()
        self.spaces = [s for s in spaces_mod.spaces(config)
                       if (s.writer is None or s.writer == self.host)
                       and (only_spaces is None or s.name in set(only_spaces))]
        self.said = rec.read_records(config, spool=False)    # what was said is what ingest drained into a space
        self.person_decisions, self.agent_decisions = _decisions_of(self.said)
        self.problems: list[str] = []

    def run(self) -> list[Decision]:
        out: list[Decision] = []
        flagged = {s.line["of"]["id"]: s for s in self.agent_decisions}

        # WHY an accepted proposal takes its accept's time: the person decided it then, so a person's own edit made
        # before that accept lands first, and the proposal (made against the older note) is the one that goes stale.
        def effective(s: rec.Said) -> datetime:
            decided = self.person_decisions.get(s.line["id"]) if rec.is_agent(s.line) else None
            when = rules.parse_ts(s.line["ts"])
            return max(when, rules.parse_ts(decided.line["ts"])) if decided is not None else when

        # a stable sort: within one second, the order said (one host's edits chain in that order, expected_base)
        ordered = sorted(self.said.records, key=effective)
        for space in self.spaces:
            meta = _space_yaml(space.root)
            owners = set(meta.get("owner_hosts") or []) if isinstance(meta, dict) else set()
            for s in ordered:
                line = s.line
                if line.get("type") not in ("edit", "create"):
                    continue
                if self.tracks is not None and line.get("track") not in self.tracks:
                    continue
                if line["type"] == "edit":
                    path = space.root / "tracks" / f"{line['track']}.md"
                    if not path.is_file():
                        continue                       # another space's note
                    decision = self.edit(space, owners, meta, s, path)
                else:
                    if s.space != space.name:
                        continue                       # a create belongs to the space whose records hold it
                    decision = self.create(space, owners, meta, s)
                agent_decision = flagged.get(line["id"])
                if agent_decision is not None:
                    decision.flags.append(f"{agent_decision.line['type']} {agent_decision.line['id']} by "
                                          f"{_who(agent_decision.line)} was ignored: accepting and rejecting are a "
                                          "person's (PEP 0011 §2.5)")
                out.append(decision)
        return out

    # -- the shared gates
    def _gate(self, space: spaces_mod.Space, owners: set[str], meta: dict | None, s: rec.Said,
              base: Decision) -> Decision | None:
        line = s.line
        if meta is None:
            base.outcome, base.why = "waiting", f"no space.yaml at {space.name}'s root: owner_hosts unknown"
            return base
        if line.get("host") not in owners:
            base.outcome, base.why = "refused", (f"made on {line.get('host')}, which is not one of {space.name}'s "
                                                 "owner_hosts (space.yaml): records from other machines are shown, "
                                                 "never applied")
            return base
        if rec.is_agent(line):
            decided = self.person_decisions.get(line["id"])
            if decided is None and line["type"] == "create":
                # WHY an agent's new track needs no accept: Zach, 2026-10-26, "in the future no need to ask my
                # permission of course to add new vibe tracks" (PEP 0011 §15). Its edits stay proposals.
                return None
            if decided is None:
                base.outcome, base.why = "proposed", (f"an agent's {line['type']} ({_who(line)}): it changes nothing "
                                                      "until a person accepts it")
                return base
            if decided.line["type"] == "reject":
                base.outcome = "rejected"
                base.why = f"rejected by {_who(decided.line)} at {decided.line['ts']}" + (
                    f": {decided.line['why']}" if decided.line.get("why") else "")
                return base
            if decided.line.get("host") not in owners:
                base.outcome, base.why = "refused", (f"accepted on {decided.line.get('host')}, which is not one of "
                                                     f"{space.name}'s owner_hosts")
                return base
        return None

    def edit(self, space: spaces_mod.Space, owners: set[str], meta: dict | None, s: rec.Said, path: Path) -> Decision:
        line = s.line
        d = Decision(line["id"], "edit", line["track"], space.name, "", "", line.get("by") or {},
                     key=line.get("key"), value=line.get("value"))
        if s.bad_key or line.get("key") not in rec.edit_keys():
            d.outcome = "refused"
            d.why = (f"{line.get('key')} points at files or steers the join, so it is edited on the writer host only, "
                     "in the note itself (PEP 0011 §2.5)" if line.get("key") in rec.WRITER_ONLY_KEYS
                     else f"{line.get('key')!r} is not a key a note edit may set")
            return d
        gated = self._gate(space, owners, meta, s, d)
        if gated is not None:
            return gated
        problems = rec.check_value(line["track"], line["key"], line.get("value"))
        if line["key"] == "vibe-parent" and line.get("value") is not None and not problems:
            problems = self._parent_problems(space, line["track"], line["value"])
        if problems:
            d.outcome, d.why = "refused", f"not a valid {line['key']}: {problems[0]}"
            return d
        raw = path.read_bytes()
        data, _ = front_matter(raw.decode("utf-8", errors="replace"))
        current = (data or {}).get(line["key"])
        in_effect = (current is None and line.get("value") is None) or (
            current is not None and json_equal(current, line.get("value")))
        sha = rec.sha256(raw)
        if line.get("base") != sha:
            if in_effect:
                d.outcome, d.why = "already", f"the note's {line['key']} is this edit's value"
            else:
                d.outcome, d.why = "stale", (f"not applied: the note changed after this edit was made (base "
                                             f"{str(line.get('base'))[:12]}…, the note is now {sha[:12]}…); make it "
                                             "again against the current note")
            return d
        if in_effect:
            d.outcome, d.why = "already", f"the note's {line['key']} is this edit's value"
            return d
        if self.dry_run:
            d.outcome, d.why = "applied", "would be applied (dry run)"
            return d
        try:
            write_value(path, sha, line["key"], line.get("value"))
        except rec.VerbError as exc:
            d.outcome, d.why = "refused", str(exc)
            return d
        d.outcome = "applied"
        d.why = f"{line['key']} → {json.dumps(line.get('value'), ensure_ascii=False)} in tracks/{line['track']}.md"
        return d

    def _parent_problems(self, space: spaces_mod.Space, track: str, parent: str) -> list[str]:
        notes = rec.all_notes(self.config, self.host)
        holder = notes.get(parent)
        if holder is None or holder.space.name != space.name:
            return [f"vibe-parent {parent!r} is not a track in space {space.name}"]
        cursor, seen = parent, {track}
        while isinstance(cursor, str):
            if cursor in seen:
                return [f"vibe-parent {parent!r} would make a cycle"]
            seen.add(cursor)
            cursor = notes[cursor].data.get("vibe-parent") if cursor in notes else None
        return []

    def _undo(self, space: spaces_mod.Space, owners: set[str], s: rec.Said, d: Decision,
              path: Path) -> Decision | None:
        """A person rejected the agent's create that wrote this note: archive it. None when this record is not the one
        that added the note (the first create of that id in the space), was made by a person, or stands.

        WHY archive, never delete: the undo is the person's (PEP 0011 §15) and a rejected track keeps its records and
        producer; a person's later accept keeps it, and a status the person set on the note is never overwritten."""

        line = s.line
        adder = rec.added_by(self.said, line["track"], space.name)
        if not rec.is_agent(line) or adder is None or adder.line["id"] != line["id"]:
            return None
        decided = self.person_decisions.get(line["id"])
        if decided is None or decided.line["type"] != "reject" or decided.line.get("host") not in owners:
            return None
        d.outcome = "rejected"
        why = f"rejected by {_who(decided.line)} at {decided.line['ts']}" + (
            f" ({decided.line['why']})" if decided.line.get("why") else "")
        raw = path.read_bytes()
        status = (front_matter(raw.decode("utf-8", errors="replace"))[0] or {}).get("vibe-status")
        if status is not None:
            d.why = f"{why}: tracks/{line['track']}.md already carries vibe-status: {status}, kept"
            return d
        if self.dry_run:
            d.why = f"{why}: would archive tracks/{line['track']}.md (dry run)"
            return d
        try:
            write_value(path, rec.sha256(raw), "vibe-status", "archived")
        except rec.VerbError as exc:
            d.why = f"{why}: not archived yet ({exc})"
            return d
        d.why = f"{why}: archived tracks/{line['track']}.md (vibe-status: archived)"
        return d

    def create(self, space: spaces_mod.Space, owners: set[str], meta: dict | None, s: rec.Said) -> Decision:
        line = s.line
        d = Decision(line["id"], "create", line["track"], space.name, "", "", line.get("by") or {})
        path = space.root / "tracks" / f"{line['track']}.md"
        if path.exists():
            undone = self._undo(space, owners, s, d, path)
            if undone is not None:
                return undone
            d.outcome, d.why = "exists", (f"tracks/{line['track']}.md is there (this note, or an earlier one with that "
                                          "id): vt never overwrites a note")
            return d
        gated = self._gate(space, owners, meta, s, d)
        if gated is not None:
            return gated
        data, why = front_matter(line.get("note") or "")
        remote = line.get("host") != self.host or rec.is_agent(line)
        if data is not None and remote:
            default_sessions = {"branches": [f"vt/{line['track']}-*"]}
            for key in rec.WRITER_ONLY_KEYS:
                if key in data and not (key == "vibe-sessions" and data[key] == default_sessions):
                    d.outcome, d.why = "refused", (f"{key} points at files or steers the join: a new note from "
                                                   "another machine or an agent may not set it; add it on the writer "
                                                   "host once the note exists")
                    return d
        problems = rec.check_note(line.get("note") or "", line["track"], space,
                                  rec.all_notes(self.config, self.host), self.host)
        if problems:
            d.outcome, d.why = "refused", f"not a valid new note: {problems[0]}"
            return d
        if self.dry_run:
            d.outcome, d.why = "applied", "would be written (dry run)"
            return d
        try:
            rec.write_new(path, line["note"])
        except FileExistsError:
            d.outcome, d.why = "exists", f"tracks/{line['track']}.md appeared during this pass: never overwritten"
            return d
        d.outcome, d.why = "applied", f"wrote tracks/{line['track']}.md"
        return d


def apply(config: cfg.Config | None = None, now: datetime | None = None, *, dry_run: bool = False,
          tracks: set[str] | None = None, spaces: Iterable[str] | None = None) -> list[Decision]:
    """One pass (see the module docstring). Returns every edit and create record's decision this pass."""

    config = config or cfg.read_config()
    now = now or datetime.now(timezone.utc)
    return Applier(config, now, dry_run=dry_run, tracks=tracks, only_spaces=spaces).run()


def tick(*, config: cfg.Config, now: datetime) -> dict[str, Any]:
    """The ``vt tick`` / ``vt service run`` seam (core/service.py): one pass, counted by outcome."""

    decisions = apply(config, now)
    counts: dict[str, int] = {}
    for decision in decisions:
        counts[decision.outcome] = counts.get(decision.outcome, 0) + 1
    return {"decided": len(decisions), **counts,
            "applied_now": [d.record for d in decisions if d.outcome == "applied"]}


# ------------------------------------------------------------------------------------------------ the command


def _say(decisions: list[Decision], verbose: bool) -> str:
    if not decisions:
        return "vt apply: nothing to decide (no edit or create records for the spaces this machine writes)"
    lines = []
    shown = [d for d in decisions if verbose or d.outcome not in ("already", "exists")]
    for d in shown:
        what = f"{d.key} → {json.dumps(d.value, ensure_ascii=False)}" if d.type == "edit" else "new note"
        lines.append(f"{d.outcome:<8} {d.record} {d.track} {what}: {d.why}")
        lines += [f"         flagged: {flag}" for flag in d.flags]
    counts: dict[str, int] = {}
    for d in decisions:
        counts[d.outcome] = counts.get(d.outcome, 0) + 1
    lines.append("vt apply: " + " · ".join(f"{counts[o]} {o}" for o in OUTCOMES if o in counts))
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vt apply", description=__doc__.split("\n\n")[0])
    parser.add_argument("--space", action="append", help="only this space (repeatable)")
    parser.add_argument("--track", action="append", help="only this track's records (repeatable)")
    parser.add_argument("--dry-run", action="store_true", help="decide, write nothing")
    parser.add_argument("--verbose", "-v", action="store_true", help="also list records already in effect")
    parser.add_argument("--json", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        config = cfg.read_config()
        decisions = apply(config, dry_run=args.dry_run, tracks=set(args.track) if args.track else None,
                          spaces=args.space)
    except (cfg.ConfigError, rec.VerbError) as exc:
        print(f"vt apply: {exc}", file=sys.stderr)
        return 1
    print(json.dumps([d.as_dict() for d in decisions], indent=1, ensure_ascii=False) if args.json
          else _say(decisions, args.verbose))
    return 0


__all__ = ["Applier", "Decision", "OUTCOMES", "apply", "apply_value", "expected_base", "main", "tick", "write_value"]
