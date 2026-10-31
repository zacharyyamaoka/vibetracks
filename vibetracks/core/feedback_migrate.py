"""``vt feedback migrate --to <folder> [--dry-run] [--json]``: the rows the records hold, as notes in the registry (PEP 0023).

Once, and safe to run again: a row whose id a note in the folder already has is left alone, so a note edited since is never
overwritten. Exact words stay exact: a box's text is written as the records hold it, and nothing is rephrased.

**Who said it, from the record.**

- filed from the page (``via: page``): from the person, filed by the person, ``words: exact``.
- mined (``via: mine``): from the person, filed by the agent that ran the miner, ``words: exact``: each quote was checked against the
  message when it was mined.
- written by an agent with ``vt feedback`` (``via: cli``): ``words: ai``, unless the row names a note and its words are in that note,
  verbatim: an agent copying his words is ``exact``. ``from`` is the record's person: such a row is his feedback in an agent's words,
  and a record cannot tell it from an agent's own observation, so the report counts them.

A withdrawn row stays, with ``withdrawn: true``. A row moved between tracks is one note. The inbox is gone: such a row has no track.
Each picture is copied beside the folder, once, and embedded with a relative wikilink; a file on no machine here is counted and the
words stay. The space's ``views/feedback.base`` is replaced by the one that knows the notes' columns, the old one kept beside it.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any

from . import attachments, feedback_notes as fn, issues, records, viewfiles
from . import config as cfg
from .rules import parse_ts

OLD_BASE = "feedback-pre-0023.base"
INBOX = "inbox"
_WS = re.compile(r"\s+")


def said_in(note_text: str, words: str) -> bool:
    return _WS.sub(" ", words).strip() in _WS.sub(" ", note_text)


def verbatim(folded: Any, vault_root: Path | None) -> bool:
    """An agent's row whose words are in the note it names, as written: an independent check, from the note itself."""

    from ..views import vault  # noqa: PLC0415

    link = folded.fields.get("link")
    if vault_root is None or not isinstance(link, dict) or link.get("kind") != "note":
        return False
    words = [folded.fields.get(k) for k in ("observed", "desired") if isinstance(folded.fields.get(k), str) and folded.fields[k].strip()]
    target = str(link.get("ref") or "").strip().strip("[]")
    path = vault.resolve(vault.index_of(vault_root), target)
    if not words or path is None:
        return False
    try:
        text = (vault_root / path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    return all(said_in(text, w) for w in words)


def attribution(folded: Any, vault_root: Path | None) -> dict[str, str]:
    by = folded.first.get("by") or {}
    via, agent = by.get("via"), by.get("agent") if isinstance(by.get("agent"), str) else None
    person = records.person_name(by)
    if via == "mine":
        return {"from": person, "filed_by": agent or "vt feedback mine", "words": "exact"}
    if agent:
        return {"from": person, "filed_by": agent, "words": "exact" if verbatim(folded, vault_root) else "ai"}
    return {"from": person, "filed_by": person, "words": "exact"}


def body(words: str, names: list[str]) -> str:
    return "\n\n".join(part for part in [words, *(fn.embed_of(name) for name in names)] if part)


def plan_of(config: Any, lines: list[dict], vault_root: Path | None) -> list[dict[str, Any]]:
    """One entry per row id, the tracks of a moved row joined, oldest first."""

    mine, _ = issues.fold_feedback(lines)
    rows: dict[str, dict[str, Any]] = {}
    for (track, rid), folded in sorted(mine.items(), key=lambda kv: kv[1].first["ts"]):
        f = folded.fields
        entry = rows.setdefault(rid, {"id": rid, "folded": folded, "tracks": [], "withdrawn": True})
        if f.get("moved_to"):
            continue
        entry["folded"] = folded
        entry["withdrawn"] = f.get("withdrawn") is True
        if track and track != INBOX and track not in entry["tracks"]:
            entry["tracks"].append(track)
    return list(rows.values())


def copy_media(config: Any, names: list[str], tracks: list[str], folder: Path, dry: bool, report: dict[str, Any]) -> list[str]:
    """Each file beside the notes, copied once from whichever space holds it. Only the names a file was found for embed."""

    out = fn.attachments_of(folder)
    kept: list[str] = []
    for name in names:
        src = next((Path(e.path) / attachments.FOLDER / name for e in config.spaces.values() if (Path(e.path) / attachments.FOLDER / name).is_file()), None)
        if src is None:
            report["attachments_missing"].append(name)
            kept.append(name)                       # the embed stays, so the row still says a picture was there
            continue
        kept.append(name)
        if name in report["_copied"]:
            continue
        report["_copied"].add(name)
        report["attachments"] += 1
        report["attachment_bytes"] += src.stat().st_size
        if not dry and not (out / name).exists():
            out.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, out / name)
    return kept


def migrate(ctx: records.Ctx, to: Path, dry: bool = False, vault_root: Path | None = None) -> dict[str, Any]:
    to = Path(to).expanduser()
    root = vault_root or (Path(v["root"]) if (v := fn.vault_of(to, ctx.config)) else None)
    said = records.read_records(ctx.config)
    plan = plan_of(ctx.config, [s.line for s in said.of_type("feedback")], root)
    have = {note.id for note in fn.notes_in(to)}
    report: dict[str, Any] = {"dry_run": dry, "to": str(to), "rows": len(plan), "written": 0, "already": 0, "live": 0, "withdrawn": 0,
                              "words": {"exact": 0, "ai": 0}, "from": {}, "filed_by": {}, "agent_words_from_person": 0, "no_track": 0,
                              "attachments": 0, "attachment_bytes": 0, "attachments_missing": [], "views": [], "_copied": set()}
    for entry in plan:
        folded, rid = entry["folded"], entry["id"]
        f = folded.fields
        who = attribution(folded, root)
        report["withdrawn" if entry["withdrawn"] else "live"] += 1
        report["words"][who["words"]] += 1
        report["from"][who["from"]] = report["from"].get(who["from"], 0) + 1
        report["filed_by"][who["filed_by"]] = report["filed_by"].get(who["filed_by"], 0) + 1
        report["agent_words_from_person"] += who["words"] == "ai"
        report["no_track"] += not entry["tracks"]
        observed = copy_media(ctx.config, issues.media_of(f, "observed_media"), entry["tracks"], to, dry, report)
        desired = copy_media(ctx.config, issues.media_of(f, "desired_media"), entry["tracks"], to, dry, report)
        if rid in have:
            report["already"] += 1
            continue
        report["written"] += 1
        if dry:
            continue
        link = f.get("link") if isinstance(f.get("link"), dict) else {}
        by = folded.first.get("by") or {}
        said_at = f.get("said_at") if isinstance(f.get("said_at"), str) else folded.first["ts"]
        props = {"polarity": f.get("polarity") if f.get("polarity") in issues.POLARITIES else None, "added": fn.local_stamp(parse_ts(said_at)),
                 **who, "tracks": entry["tracks"], "source": link.get("ref") or link.get("url"),
                 "reacting_to": f"{link['session']}#{link['message']}" if link.get("session") and link.get("message") else by.get("sid"),
                 "model": by.get("model") if by.get("via") != "mine" else None,
                 "became": f.get("became") if isinstance(f.get("became"), str) and f.get("became") else None,
                 "withdrawn": True if entry["withdrawn"] else None}
        words = {"Observed": body(f.get("observed") if isinstance(f.get("observed"), str) else "", observed),
                 "Desired": body(f.get("desired") if isinstance(f.get("desired"), str) else "", desired), "Why": ""}
        title = f.get("title") if isinstance(f.get("title"), str) and f["title"].strip() else None
        have.add((_titled(to, props, words, title, ctx, rid) if title else fn.create(to, props, words, ctx.now, rid=rid)).id)
    for name, entry in ctx.config.spaces.items():
        path = viewfiles.path_of(Path(entry.path), "feedback")
        if path.is_file() and "Not sure" not in path.read_text(encoding="utf-8"):
            report["views"].append(str(path))
            if not dry:
                shutil.copyfile(path, path.with_name(OLD_BASE))
                viewfiles._write(path, viewfiles.default_text("feedback"))  # noqa: SLF001 - the one upgrade of a person's view file
    report["attachments_missing"] = sorted(set(report["attachments_missing"]))
    del report["_copied"]
    return report


def _titled(to: Path, props: dict, words: dict, title: str, ctx: records.Ctx, rid: str) -> fn.Note:
    """A row with a title of its own is named by it."""

    path = fn.free_path(to, str(props["added"])[:10], fn.clean_title(title, rid))
    fn.write_atomic(path, fn.compose({"tracks": [], **props, "id": rid}, words))
    return fn.read_note(path)  # type: ignore[return-value]


def name_folder(config: cfg.Config, to: Path) -> bool:
    """``[feedback] folder`` in config.toml, so ``vt state`` reads the notes; False when it already says so."""

    text = config.path.read_text(encoding="utf-8")
    if fn.configured_folder(config) == to:
        return False
    line = f'folder = {json.dumps(str(to))}\n'
    if re.search(r"^\s*folder\s*=", text.split("[feedback]", 1)[1].split("\n[", 1)[0], re.M) if "[feedback]" in text else False:
        return False                                # it names another folder: that is the person's to change
    config.path.with_name(f"{config.path.name}.pre-0023").write_text(text, encoding="utf-8")
    text = text.replace("[feedback]\n", f"[feedback]\n{line}", 1) if "[feedback]\n" in text else f"{text.rstrip()}\n\n[feedback]\n{line}"
    config.path.write_text(text, encoding="utf-8")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vt feedback migrate", description="Turn the feedback rows the records hold into notes: exact "
                                     "words kept, attachments copied, withdrawn rows kept as withdrawn. Safe to run again.")
    parser.add_argument("--to", required=True, type=Path, help="the feedback folder")
    parser.add_argument("--dry-run", action="store_true", help="count and report; write nothing")
    parser.add_argument("--vault-root", type=Path, help="the vault an agent's row is checked against (default: the one --to lies in)")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        ctx = records.Ctx.load()
        report = migrate(ctx, args.to, args.dry_run, args.vault_root)
        report["config_named"] = False if args.dry_run else name_folder(ctx.config, Path(args.to).expanduser())
    except (records.VerbError, cfg.ConfigError) as exc:
        print(f"vt feedback migrate: {exc}", file=sys.stderr)
        return getattr(exc, "code", records.EXIT_ERROR)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
        return 0
    verb = "would write" if args.dry_run else "wrote"
    print(f"{report['rows']} rows: {report['live']} live, {report['withdrawn']} withdrawn. {verb} {report['written']} notes, "
          f"{report['already']} already there.")
    print(f"words: {report['words']['exact']} exact, {report['words']['ai']} an agent's; from {report['from']}; filed by {report['filed_by']}")
    print(f"{report['no_track']} rows with no track; {report['attachments']} attachments ({report['attachment_bytes'] // 1024} KB), "
          f"{len(report['attachments_missing'])} on no machine here")
    for path in report["views"]:
        print(f"{'would replace' if args.dry_run else 'replaced'} {path}, the old one kept as {OLD_BASE}")
    return 0


__all__ = ["attribution", "main", "migrate", "plan_of"]
