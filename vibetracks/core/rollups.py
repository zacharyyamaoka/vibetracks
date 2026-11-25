"""The roll-up pages over the boxes (PEP 0025): a parent's roll-up, Review's waits, Feedback's notes, and the one write.

    GET /tree.json            tracks[].rollup (roll_up), tracks[].feedback_open and the total feedback_open
    GET /rollup/review.json   every box's open asks, each carrying its track (review)
    GET /rollup/feedback.json every box's feedback/*.md, one row each, each carrying its track (feedback)
    POST act/boxfeedback      one new note in one box's feedback/, in the box's own format (add_feedback)
    vt box-feedback <track> <words…> [--title] [--positive] [--desired] [--why] [--from] [--json]

Everything here reads what a box already publishes (status.json, agents/, ideas.md, site/data/state.json, feedback/) and
nothing a box adds for Vibe Tracks; every number is computed here, once, so the page draws and never counts (P6).
WHY the waits come from the box's own site/data/state.json first: Review draws them with the viewer's <bb-needs-you>,
the component a box's own page draws that same list with, so the two can never say different things; a box with no
built site falls back to what the box's fold reads (ideas.md's "Suggestions for" lines and status.json blocked_on).
WHY add_feedback is the one write into a box (S3.3, PEP 0025 §5): a person asked for it, on that box, and it is one new
file in the box's own format, created exclusively; nothing else, no stage, no commit (the box's own agent files it).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

#: The order "worse" reads in (PEP 0025 §2): waits on someone, then broken. A word not here is never worse.
WORSE = ("needs_you", "error")
#: A note no longer open (front matter ``status``), and ``withdrawn: true``.
CLOSED = {"done", "closed", "withdrawn", "solved"}
CLI_VERB = "box-feedback"
ACT_KEYS = ("track", "observed", "title", "polarity", "desired", "why", "from")
POLARITY = ("negative", "positive")
TITLE_MAX = 80
WORDS_MAX = 20000


# ------------------------------------------------------------------------------------------------ a parent's roll-up
def _severity(track: dict[str, Any]) -> str | None:
    if track.get("problem"):
        return "error"
    word = (track.get("state") or {}).get("word")
    return word if word in WORSE else None


def roll_up(tracks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Adds ``rollup`` to each of the view's tracks, in place: ``agents`` (its own and every descendant's agents working),
    ``below`` (how many descendants), ``counts`` (their status.json words), ``blocked`` (how many descendants wait on
    someone, whatever word each wrote: PEP 0028 §5) and ``worse`` (the worst descendant's word when it waits on someone
    or is broken and the track itself is not already that bad, else None). Archived descendants are out of it. Pure over
    the tracks: it reads ``id``, ``parent``, ``state``, ``raw_state``, ``agents_working``, ``archived`` and ``problem``."""

    by_id = {t["id"]: t for t in tracks}
    kids: dict[str | None, list[dict[str, Any]]] = {}
    for t in tracks:
        if t.get("archived"):
            continue
        parent = t.get("parent") if t.get("parent") in by_id else None
        kids.setdefault(parent, []).append(t)
    done: dict[str, dict[str, Any]] = {}

    def walk(track: dict[str, Any], seen: frozenset) -> dict[str, Any]:
        if track["id"] in done:
            return done[track["id"]]
        agents, below, counts, worst, blocked = int(track.get("agents_working") or 0), 0, {}, None, 0
        for kid in kids.get(track["id"], []):
            if kid["id"] in seen:          # a cycle the view already broke; never walk it twice
                continue
            sub = walk(kid, seen | {kid["id"]})
            agents += sub["agents"]
            below += 1 + sub["below"]
            blocked += sub["blocked"] + ((kid.get("state") or {}).get("word") == "needs_you")
            word = kid.get("raw_state") or (kid.get("state") or {}).get("word") or "unknown"
            counts[word] = counts.get(word, 0) + 1
            for k, n in sub["counts"].items():
                counts[k] = counts.get(k, 0) + n
            for w in (_severity(kid), sub["_worst"]):
                if w and (worst is None or WORSE.index(w) < WORSE.index(worst)):
                    worst = w
        own = _severity(track)
        worse = worst if worst and (own is None or WORSE.index(worst) < WORSE.index(own)) else None
        out = {"agents": agents, "below": below, "worse": worse, "counts": counts, "blocked": blocked, "_worst": worst}
        done[track["id"]] = out
        return out

    for t in tracks:
        r = walk(t, frozenset({t["id"]}))
        t["rollup"] = {k: v for k, v in r.items() if not k.startswith("_")}
    return tracks


# ------------------------------------------------------------------------------------------------ a box's waits
def _json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


ITEM = re.compile(r"^\s*- \[( |x|X)\]\s+(.*)$")
BOLD_LEAD = re.compile(r"^\*\*(.+?)\*\*")


def _ideas_asks(folder: Path) -> list[dict[str, Any]]:
    """The open items under a "## Suggestions for …" heading of the box's ideas.md (the format's place for asks). The
    ask is the item's bold lead when it has one (the format writes ``- [ ] **The ask.** More words``), else its first
    sentence; the text is the whole item, as written."""

    try:
        lines = (folder / "ideas.md").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    out, section, inside, item = [], None, False, None

    def close() -> None:
        if item and item["open"]:
            body = " ".join(item["lines"]).strip()
            lead = BOLD_LEAD.match(body)
            ask = lead.group(1).strip() if lead else re.split(r"(?<=[^\s.])[.?](?=\s|$)", body, maxsplit=1)[0].strip()
            # the item's text is the whole item; an item that is its ask alone (in bold) says it once
            text = ask if body.replace("**", "").strip() == ask else body
            out.append({"ask": ask or body, "text": text, "kind": "ruler" if ask.lower().startswith("ruler") else
                        "test" if "test" in ask.lower() else "decision", "source": f"ideas.md:{item['line']}",
                        "section": section})

    for n, line in enumerate(lines, 1):
        if line.startswith("## "):
            close()
            item = None
            section = line[3:].strip()
            inside = section.lower().startswith("suggestion")
            continue
        if not inside:
            continue
        hit = ITEM.match(line)
        if hit:
            close()
            item = {"open": hit.group(1) == " ", "lines": [hit.group(2)], "line": n}
        elif item and line.strip() and line.startswith((" ", "\t")):
            item["lines"].append(line.strip())
        elif not line.strip():
            continue
        else:
            close()
            item = None
    close()
    return out


def needs_of(folder: Path) -> list[dict[str, Any]]:
    """What waits on Zach in one box: its own site/data/state.json ``needs`` (what its own page's Needs-you shows) when
    it has that list, else status.json ``blocked_on`` and ideas.md's open asks (what the box's fold reads)."""

    folder = Path(folder)
    state = _json(folder / "site" / "data" / "state.json")
    if isinstance(state, dict) and isinstance(state.get("needs"), list):
        return [n for n in state["needs"] if isinstance(n, dict) and isinstance(n.get("ask"), str)]
    out = []
    status = _json(folder / "status.json")
    blocked = status.get("blocked_on") if isinstance(status, dict) else None
    if isinstance(blocked, str) and blocked.strip():
        out.append({"ask": blocked, "text": blocked, "kind": "blocked", "source": "status.json blocked_on", "section": None})
    return out + _ideas_asks(folder)


def _version(payload: Any) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def _shown(view: dict[str, Any]) -> list[dict[str, Any]]:
    """The view's boxes that are in the work: not archived, their folder there."""

    return [t for t in view.get("tracks", []) if not t.get("archived") and Path(t["folder"]).is_dir()]


def review(view: dict[str, Any]) -> dict[str, Any]:
    """``GET /rollup/review.json``: every box's open asks in the tree's order, blocked first within a box (as the
    viewer's Needs-you sorts), each with ``track`` (its id) and ``track_title`` (its name in the sidebar)."""

    needs = []
    for t in _shown(view):
        mine = needs_of(Path(t["folder"]))
        mine.sort(key=lambda n: n.get("kind") != "blocked")
        for n in mine:
            needs.append({**n, "track": t["id"], "track_title": t.get("label") or t.get("title") or t["id"]})
    out = {"schema": "vt-rollup-review/1", "needs": needs}
    out["version"] = _version(out)
    return out


# ------------------------------------------------------------------------------------------------ a box's feedback notes
def _simple_yaml(block: str) -> dict[str, Any]:
    """Front matter's simple YAML, as the viewer's fold reads it: ``key: value``, ``key: [a, b]`` and ``key:`` with
    ``- item`` lines, as lists."""

    meta: dict[str, Any] = {}
    key = None
    unq = lambda s: s.strip().strip('"').strip("'")  # noqa: E731
    for line in block.splitlines():
        if re.match(r"^\s*-\s+", line) and key is not None:
            meta[key] = (meta[key] if isinstance(meta.get(key), list) else []) + [unq(line.split("-", 1)[1])]
        elif ":" in line and not line.startswith((" ", "-", "#")):
            key, value = (s.strip() for s in line.split(":", 1))
            if value.startswith("[") and value.endswith("]"):
                meta[key] = [unq(x) for x in value[1:-1].split(",") if x.strip()]
            else:
                meta[key] = unq(value) if value else []
    return meta


def _note_files(folder: Path) -> list[Path]:
    try:
        return sorted(p for p in (folder / "feedback").glob("*.md") if p.is_file() and p.name.lower() != "readme.md")
    except OSError:
        return []


def _is_open(meta: dict[str, Any]) -> bool:
    status = meta.get("status")
    withdrawn = meta.get("withdrawn")
    return not ((isinstance(status, str) and status.strip().lower() in CLOSED)
                or (isinstance(withdrawn, str) and withdrawn.strip().lower() == "true"))


def note_row(folder: Path, path: Path) -> dict[str, Any]:
    """One feedback note as the viewer's fold reads it (front matter, its first ``# `` heading, ``## Observed / Desired /
    Why``, the body as plain text), plus ``note`` (the file's whole text) and ``open``."""

    text = path.read_text(encoding="utf-8", errors="replace")
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    meta = _simple_yaml(m.group(1)) if m else {}
    if "spec" not in meta and isinstance(meta.get("specs"), list):
        meta["spec"] = meta["specs"]
    if "date" not in meta and meta.get("added"):
        meta["date"] = meta["added"]
    title = next((line.lstrip("# ").strip() for line in text.splitlines() if line.startswith("# ")), path.stem)
    body = text[m.end():] if m else text
    parts: dict[str, list[str]] = {}
    current = None
    for line in body.splitlines():
        if line.startswith("## "):
            current = line[3:].strip().lower()
            parts[current] = []
        elif current is not None:
            parts[current].append(line)
    row: dict[str, Any] = {"path": path.relative_to(folder).as_posix(), "title": title, **meta}
    for key in ("observed", "desired", "why"):
        if key in parts:
            row[key] = "\n".join(parts[key]).strip() or None
    row["description"] = "\n".join(line for line in body.splitlines() if not line.startswith("# ")).strip() or None
    spec = row.get("spec")
    row["spec_first"] = spec[0] if isinstance(spec, list) and spec else spec if isinstance(spec, str) and spec else None
    row["note"] = text
    row["open"] = _is_open(meta)
    return row


def notes_of(folder: Path) -> list[dict[str, Any]]:
    folder = Path(folder)
    out = []
    for path in _note_files(folder):
        try:
            out.append(note_row(folder, path))
        except OSError:
            continue
    return out


def feedback_open(folder: Path) -> int:
    """How many of the box's feedback notes are open (the sidebar's Feedback count)."""

    count = 0
    for path in _note_files(Path(folder)):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
        count += _is_open(_simple_yaml(m.group(1)) if m else {})
    return count


def feedback(view: dict[str, Any]) -> dict[str, Any]:
    """``GET /rollup/feedback.json``: every box's notes in the tree's order, each with ``id`` (``<track>/<path>``),
    ``track`` (its name in the sidebar) and ``track_id``."""

    rows = []
    for t in _shown(view):
        for row in notes_of(Path(t["folder"])):
            rows.append({**row, "id": f"{t['id']}/{row['path']}", "track": t.get("label") or t.get("title") or t["id"],
                         "track_id": t["id"]})
    out = {"schema": "vt-rollup-feedback/1", "rows": rows}
    out["version"] = _version(out)
    return out


def dir_signature(folder: Path) -> tuple:
    """Each ``*.md`` under ``folder`` with its size and time: a note added, removed or edited changes it."""

    try:
        entries = sorted(os.scandir(folder), key=lambda e: e.name)
    except OSError:
        return ()
    out = []
    for e in entries:
        if e.name.endswith(".md"):
            try:
                info = e.stat()
                out.append((e.name, info.st_size, info.st_mtime_ns))
            except OSError:
                continue
    return tuple(out)


# ------------------------------------------------------------------------------------------------ the one write
def _slug(title: str) -> str:
    return "-".join(re.findall(r"[a-z0-9]+", title.lower())[:8]) or "feedback"


def _title_of(words: str) -> str:
    first = next((line.strip() for line in words.splitlines() if line.strip()), "")
    if len(first) <= TITLE_MAX:
        return first
    cut = first[:TITLE_MAX + 1]
    return (cut[:cut.rfind(" ")] if " " in cut else cut[:TITLE_MAX]).rstrip(" ,;:-")


def _person(folder: Path) -> str | None:
    """git's ``user.name`` as the box sees it (its own config, then the person's), else None."""

    try:
        out = subprocess.run(["git", "-C", str(folder), "config", "user.name"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    name = out.stdout.strip()
    return name if out.returncode == 0 and name else None


def add_feedback(vt_home: Path | None, body: dict[str, Any], today: str | None = None) -> dict[str, Any]:
    """Writes one new note in the named box's feedback/, in the box's own format, and nothing else; returns
    ``{id, track, path, said}``. Raises ``boxes.TreeError`` (status 400 or 404) for a body it cannot take."""

    from . import boxes  # noqa: PLC0415 - boxes imports this module for the view's roll-up

    if not isinstance(body, dict):
        raise boxes.TreeError("act/boxfeedback takes a JSON object")
    extra = sorted(set(body) - set(ACT_KEYS))
    if extra:
        raise boxes.TreeError(f"act/boxfeedback does not take {', '.join(extra)} (it takes {', '.join(ACT_KEYS)})")
    track = body.get("track")
    if not isinstance(track, str) or not track:
        raise boxes.TreeError("name the track to file it under: its id, the box folder's name (`vt tree list`)")
    words = body.get("observed")
    if not isinstance(words, str) or not words.strip():
        raise boxes.TreeError("say what you saw: the feedback's words are empty")
    if len(words) > WORDS_MAX:
        raise boxes.TreeError(f"the words are {len(words)} characters; a note holds at most {WORDS_MAX}")
    polarity = body.get("polarity") or "negative"
    if polarity not in POLARITY:
        raise boxes.TreeError(f"polarity is {' or '.join(POLARITY)}, not {polarity!r}")
    fields = {}
    for key in ("title", "desired", "why", "from"):
        value = body.get(key)
        if value is not None and not isinstance(value, str):
            raise boxes.TreeError(f"{key} is text")
        fields[key] = value.strip() if isinstance(value, str) and value.strip() else None
    if fields["title"] and ("\n" in fields["title"] or len(fields["title"]) > 200):
        raise boxes.TreeError("a title is one line of at most 200 characters")
    if fields["from"] and "\n" in fields["from"]:
        raise boxes.TreeError("from is one line")
    tree = boxes.read(boxes.tree_path(vt_home))
    folder = boxes.find(tree, track)
    if folder is None:
        raise boxes.TreeError(f"no track {track!r} in the tree (`vt tree list` names them)", 404)
    if boxes.missing(folder):
        raise boxes.TreeError(f"{track}'s folder {folder} is not a box: it has no {', '.join(boxes.missing(folder))}", 404)
    title = fields["title"] or _title_of(words)
    day = today or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    person = fields["from"] or _person(folder)
    note_id = "fb-" + hashlib.sha256(f"{track}\n{day}\n{title}\n{words}\n{datetime.now(timezone.utc).isoformat()}".encode("utf-8")).hexdigest()[:8]
    head = f"---\nid: {note_id}\npolarity: {polarity}\nadded: {day}\n" + (f"from: {person}\n" if person else "") + "---\n"
    text = (f"{head}\n# {title}\n\n## Observed\n\n{words.rstrip()}\n\n## Desired\n\n"
            + (f"{fields['desired']}\n\n" if fields["desired"] else "") + "## Why\n"
            + (f"\n{fields['why']}\n" if fields["why"] else ""))
    target_dir = folder / "feedback"
    if target_dir.is_symlink() or (target_dir.exists() and not target_dir.is_dir()):
        raise boxes.TreeError(f"{track}'s feedback/ is not a folder here")
    target_dir.mkdir(exist_ok=True)
    stem = f"{day}-{_slug(title)}"
    for n in range(1, 1000):
        name = f"{stem}.md" if n == 1 else f"{stem}-{n}.md"
        try:
            # WHY exclusive: two writes of one title in one second must make two notes, never one overwritten
            fd = os.open(target_dir / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o644)
        except FileExistsError:
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        rel = f"feedback/{name}"
        return {"id": note_id, "track": track, "path": rel, "said": f"filed {rel} in {track} ({folder})"}
    raise boxes.TreeError(f"{track}'s feedback/ already holds 999 notes named {stem}")


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog=f"vt {CLI_VERB}", description="File one feedback note in a box's feedback/, in the "
                                "box's own format (the Feedback page's Add feedback; PEP 0025 §5). Writes that one file "
                                "and nothing else: no stage, no commit.")
    p.add_argument("track", help="the track to file it under: its id, the box folder's name (`vt tree list`)")
    p.add_argument("words", nargs="+", help="what you saw, as you would say it (the note's Observed)")
    p.add_argument("--title", help="the note's title (default: the first line of the words, at most 80 characters)")
    p.add_argument("--positive", action="store_true", help="good feedback (default: negative, something to change)")
    p.add_argument("--desired", help="what you want instead")
    p.add_argument("--why", help="why it matters")
    p.add_argument("--from", dest="person", help="who said it (default: git's user.name)")
    p.add_argument("--json", action="store_true", help="print the answer as JSON")
    return p


def main(argv: list[str] | None = None) -> int:
    from . import boxes  # noqa: PLC0415

    args = parser().parse_args(argv)
    body = {"track": args.track, "observed": " ".join(args.words), "polarity": "positive" if args.positive else "negative"}
    for key, value in (("title", args.title), ("desired", args.desired), ("why", args.why), ("from", args.person)):
        if value is not None:
            body[key] = value
    try:
        said = add_feedback(None, body)
    except boxes.TreeError as error:
        print(f"vt {CLI_VERB}: {error}", file=sys.stderr)
        return 2
    print(json.dumps(said, indent=2) if args.json else said["said"])
    return 0
