"""Check the committed New Track Report after a locally created track's grace period."""

from __future__ import annotations

import base64
import math
import posixpath
import re
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

from . import boxes, config, rules


REPORT = "site/analysis/new-track-report.html"
INDEX = "analysis/new-track-report.md"
MARKER = "vt-new-track-report"
DEFAULT_HOURS = 24
GIT_REF = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?\Z")
IMAGE_EXTENSIONS = frozenset((".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"))
MEDIA_EXTENSIONS = IMAGE_EXTENSIONS | {".webm", ".mp4", ".mov"}
NOTE_IMAGE = re.compile(r'(?<!\\)!\[(?:[^\[\]]|\[[^\]]*\])*\]\((<[^>]+>|[^)\s]+)(?:\s+"[^"]*")?\)')
NOTE_EMBED = re.compile(r"(?<!\\)!\[\[([^\]|]+)(?:\|[^\]]*)?\]\]")
INLINE_CODE = re.compile(r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)")
# HTML uses <section id="…"> for these four sections. The Analysis note uses the corresponding Markdown headings.
SECTIONS = {"success-proposals": "Success proposals", "prior-art": "Prior art", "idea-queue": "Idea queue",
            "sprint-goals": "Sprint goals"}
SHAPES = {"path": ("d",), "rect": ("width", "height"), "circle": ("r",), "ellipse": ("rx", "ry"),
          "line": ("x2", "y2"), "polyline": ("points",), "polygon": ("points",)}
HEADINGS = ("h1", "h2", "h3", "h4", "h5", "h6")
INERT = ("script", "style", "template")
HIDDEN_TAGS = frozenset((*INERT, "head", "iframe", "noscript", "textarea", "title"))
VOID_TAGS = frozenset(("area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source",
                       "track", "wbr"))
ITEM_ATTRIBUTE = "data-vt-item"
CHOSEN_ATTRIBUTE = "data-vt-chosen"
# WHY: authors can use cards, tables, or lists. Mark the original visible content so there is no count to maintain twice.
ITEM_RULES = {"success-proposals": ("proposal", 3, True), "prior-art": ("source", 5, False),
              "idea-queue": ("idea", 10, False), "sprint-goals": ("goal", 3, True)}


@dataclass(frozen=True)
class Finding:
    track: str
    path: Path
    status: str
    message: str
    due: datetime | None = None

    def as_dict(self) -> dict:
        return {"track": self.track, "folder": str(self.path), "status": self.status, "message": self.message,
                "due_at": self.due.astimezone(timezone.utc).isoformat() if self.due else None,
                "index": INDEX, "report": REPORT, "href": report_href(self.track)}


def report_href(track: str) -> str:
    return f"/box/{track}/analysis/new-track-report.html"


class _Report(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.markers: list[str] = []
        self.media: list[str] = []
        self.headings: list[str] = []
        self.inline_svg = False
        self.sections: dict[str, list[str]] = {name: [] for name in SECTIONS}
        self._heading_tag = ""
        self._heading: list[str] = []
        self._inert = 0
        self._video = 0
        self._svg = 0
        self._sections: list[str | None] = []

    def handle_starttag(self, tag, attributes):
        values = dict(attributes)
        if tag in INERT:
            self._inert += 1
        if self._inert:
            return
        if tag == "meta" and values.get("name") == MARKER:
            self.markers.append(values.get("content") or "")
        if tag in HEADINGS:
            self._heading_tag = tag
            self._heading = []
        if tag == "section":
            self._sections.append(values.get("id"))
        if tag == "video":
            self._video += 1
        if tag == "svg":
            self._svg += 1
        if self._svg and any(values.get(attribute) for attribute in SHAPES.get(tag, ())):
            self.inline_svg = True
        if tag in ("img", "video") or (tag == "source" and self._video):
            if source := values.get("src"):
                self.media.append(source)

    def handle_endtag(self, tag):
        if tag in INERT:
            self._inert = max(0, self._inert - 1)
        if self._inert:
            return
        if tag == self._heading_tag:
            if tag == "h1":
                self.headings.append(" ".join("".join(self._heading).split()))
            self._heading_tag = ""
        if tag == "section" and self._sections:
            self._sections.pop()
        if tag == "video":
            self._video = max(0, self._video - 1)
        if tag == "svg":
            self._svg = max(0, self._svg - 1)

    def handle_data(self, data):
        if self._inert:
            return
        if self._heading_tag:
            self._heading.append(data)
        elif section := next((name for name in reversed(self._sections) if name in SECTIONS), None):
            self.sections[section].append(data)


@dataclass
class _ReportItem:
    chosen: bool
    content: list[str] = field(default_factory=list)


@dataclass
class _ReportElement:
    tag: str
    section: str | None = None
    hidden: bool = False
    item: _ReportItem | None = None


class _ReportItems(HTMLParser):
    """Read the text of the marked report entries, excluding hidden and nested item markers."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self._elements = [_ReportElement("")]
        self._items: dict[str, list[_ReportItem]] = {section: [] for section in ITEM_RULES}

    def handle_starttag(self, tag, attributes):
        if tag in VOID_TAGS:
            return
        values = dict(attributes)
        parent = self._elements[-1]
        section = values.get("id") if tag == "section" and values.get("id") in ITEM_RULES else parent.section
        hidden = parent.hidden or tag in HIDDEN_TAGS or "hidden" in values or "inert" in values
        item = parent.item if section == parent.section else None
        if not hidden and item is None and section is not None and values.get(ITEM_ATTRIBUTE) == ITEM_RULES[section][0]:
            item = _ReportItem(chosen=CHOSEN_ATTRIBUTE in values)
            self._items[section].append(item)
        self._elements.append(_ReportElement(tag, section, hidden, item))

    def handle_endtag(self, tag):
        for index in range(len(self._elements) - 1, 0, -1):
            if self._elements[index].tag == tag:
                del self._elements[index:]
                break

    def handle_data(self, data):
        element = self._elements[-1]
        if not element.hidden and element.item is not None:
            element.item.content.append(data)

    def problems(self) -> list[str]:
        problems = []
        for section, (kind, limit, exact) in ITEM_RULES.items():
            texts = [(" ".join(item.content), item.chosen) for item in self._items[section]]
            rendered = [(text, chosen) for text, chosen in texts if _substantive(text)]
            count = len({" ".join(text.casefold().split()) for text, _ in rendered})
            if count < limit or (exact and count > limit):
                quantity = "exactly" if exact else "at least"
                problems.append(f"#{section} needs {quantity} {limit} distinct visible entries with "
                                f'{ITEM_ATTRIBUTE}="{kind}" (found {count})')
            if exact and sum(chosen for _, chosen in rendered) != 1:
                problems.append(f"#{section} needs one {kind} marked {CHOSEN_ATTRIBUTE}")
        return problems


def _git(folder: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "--no-optional-locks", "--literal-pathspecs", "-C", str(folder), *args],
                          capture_output=True, timeout=10)


def _file_object(folder: Path, revision: str, name: str) -> str | None:
    result = _git(folder, "ls-tree", "-z", revision, "--", name)
    if result.returncode:
        return None
    record, _, rest = result.stdout.partition(b"\0")
    metadata, _, path = record.partition(b"\t")
    fields = metadata.split()
    if not rest and path == name.encode() and len(fields) == 3 and fields[:2] in (
            [b"100644", b"blob"], [b"100755", b"blob"]):
        return fields[2].decode("ascii")
    return None


def _blob_header(folder: Path, blob: str) -> bytes:
    # A video may be large. Read only its signature and close the pipe so Git stops writing the rest.
    with subprocess.Popen(["git", "--no-optional-locks", "-C", str(folder), "cat-file", "blob", blob],
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
        assert process.stdout is not None
        with process.stdout:
            return process.stdout.read(4096)


def _media_signature(suffix: str, data: bytes) -> bool:
    if suffix == ".png":
        return (len(data) >= 33 and data.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR") and
                int.from_bytes(data[16:20], "big") > 0 and int.from_bytes(data[20:24], "big") > 0)
    if suffix in (".jpg", ".jpeg"):
        return len(data) >= 11 and data.startswith(b"\xff\xd8\xff")
    if suffix == ".gif":
        return (len(data) >= 13 and data[:6] in (b"GIF87a", b"GIF89a") and
                bool(int.from_bytes(data[6:8], "little") and int.from_bytes(data[8:10], "little")))
    if suffix == ".webp":
        return len(data) >= 21 and data.startswith(b"RIFF") and data[8:16] in (b"WEBPVP8 ", b"WEBPVP8L", b"WEBPVP8X")
    if suffix in (".mov", ".mp4"):
        return len(data) >= 16 and data[4:8] == b"ftyp" and int.from_bytes(data[:4], "big") >= 16
    if suffix == ".webm":
        return len(data) >= 16 and data.startswith(b"\x1a\x45\xdf\xa3") and b"webm" in data
    return bool(re.search(rb"<svg(?:\s|>)", data) and
                re.search(rb"<(?:path|rect|circle|ellipse|line|polyline|polygon|text|image)(?:\s|>)", data))


def _valid_media(folder: Path, revision: str, source: str, *, from_markdown: bool = False) -> bool:
    extensions = IMAGE_EXTENSIONS if from_markdown else MEDIA_EXTENSIONS
    if source.startswith("data:"):
        media, _, value = source.partition(",")
        ext = {"data:image/png;base64": ".png", "data:image/jpeg;base64": ".jpeg", "data:image/gif;base64": ".gif",
               "data:image/webp;base64": ".webp", "data:image/svg+xml;base64": ".svg",
               "data:video/mp4;base64": ".mp4", "data:video/webm;base64": ".webm"}.get(media)
        if ext not in extensions or not value:
            return False
        try:
            header = base64.b64decode(value[:5464], validate=True)
        except ValueError:
            return False
        return _media_signature(ext, header)
    try:
        ref = urlsplit(source)
    except ValueError:
        return False
    raw = unquote(ref.path)
    if ref.scheme or ref.netloc or not raw or "\\" in raw or "\x00" in raw:
        return False
    # WHY: Blackbox resolves Markdown embeds from the note's folder or the box root, and carries the named images.
    # Standalone HTML opens under site/, so its relative assets must come from there.
    base = posixpath.dirname(INDEX if from_markdown else REPORT)
    name = posixpath.normpath(raw.lstrip("/") if from_markdown and raw.startswith("/") else posixpath.join(base, raw))
    if not from_markdown and not name.startswith("site/"):
        return False
    if any(part.startswith(".") for part in PurePosixPath(name).parts):
        return False
    suffix = PurePosixPath(name).suffix.lower()
    blob = _file_object(folder, revision, name) if suffix in extensions else None
    return bool(blob and _media_signature(suffix, _blob_header(folder, blob)))


def _committed_text(folder: Path, blob: str) -> str:
    result = _git(folder, "cat-file", "blob", blob)
    if result.returncode:
        raise ValueError("Git could not read the file")
    return result.stdout.decode("utf-8")


def _substantive(text: str) -> bool:
    text = re.sub(r"!?\[[^\]]*\]\([^)]*\)|https?://\S+", "", text)
    words = re.findall(r"[^\W\d_]+", text.casefold())
    return bool(words) and " ".join(words) not in {"todo", "tbd", "placeholder", "coming soon", "fill in"}


def _index_contents(text: str) -> tuple[bool, list[str], list[str]]:
    head = False
    fence = ""
    section = ""
    sections: dict[str, list[str]] = {name: [] for name in SECTIONS.values()}
    owners = {name.casefold(): name for name in sections}
    images: list[str] = []
    for line in re.sub(r"<!--.*?-->", "", text, flags=re.S).splitlines():
        if marker := re.match(r"^ {0,3}(`{3,}|~{3,})", line):
            if not fence or (marker[1][0] == fence[0] and len(marker[1]) >= len(fence)):
                fence = "" if fence else marker[1]
            continue
        if fence or line.startswith(("    ", "\t")):
            continue
        rendered = INLINE_CODE.sub("", line)
        images.extend(match[1].strip("<>") for match in NOTE_IMAGE.finditer(rendered))
        images.extend(match[1].strip() for match in NOTE_EMBED.finditer(rendered))
        if heading := re.match(r"^ {0,3}(#{1,6})\s+(.+?)\s*#*\s*$", line):
            label = " ".join(heading[2].split())
            head |= len(heading[1]) == 1 and label == "New Track Report"
            if len(heading[1]) <= 2 or label.casefold() in owners:
                section = owners.get(label.casefold(), "")
            continue
        if section:
            sections[section].append(line)
    return head, [name for name, lines in sections.items() if not _substantive(" ".join(lines))], images


def _quality(folder: Path, revision: str, track: str, version: int) -> tuple[str, str]:
    report, index = (_file_object(folder, revision, path) for path in (REPORT, INDEX))
    if not report or not index:
        missing = " and ".join(path for path, blob in ((REPORT, report), (INDEX, index)) if not blob)
        return "missing", f"commit {missing} so the New Track Report opens from Analysis"
    try:
        title, missing, images = _index_contents(_committed_text(folder, index))
        if not title or missing:
            needed = [*([] if title else ["a New Track Report H1"]), *missing]
            return "invalid", f"{INDEX} needs readable content for {', '.join(needed)}"
    except (UnicodeError, ValueError):
        return "invalid", f"{INDEX} is not readable UTF-8 Markdown"
    parser = _Report()
    try:
        html = _committed_text(folder, report)
        parser.feed(html)
        parser.close()
    except (UnicodeError, ValueError):
        return "invalid", f"{REPORT} is not readable UTF-8 HTML"
    if parser.markers != [track] or "New Track Report" not in parser.headings:
        return "invalid", f"{REPORT} needs the New Track Report heading and one {MARKER} meta tag for {track}"
    if missing := [name for name, text in parser.sections.items() if not _substantive(" ".join(text))]:
        return "invalid", f"{REPORT} needs readable content in these sections: {', '.join(missing)}"
    if not parser.inline_svg and not any(_valid_media(folder, revision, source) for source in parser.media):
        return "invalid", f"{REPORT} needs a real embedded image, video or diagram, or a relative asset committed under site/"
    if not any(_valid_media(folder, revision, source, from_markdown=True) for source in images):
        return "invalid", (f"{INDEX} needs a visible local image committed with the report, "
                           "for example ![Baseline chart](../site/analysis/chart.svg)")
    if version >= 2:
        items = _ReportItems()
        items.feed(html)
        items.close()
        if problems := items.problems():
            return "invalid", f"{REPORT}: " + "; ".join(problems)
    return "ready", f"{REPORT} is ready in Analysis"


def _deadline(vt_home: Path) -> timedelta:
    raw = config.read_config(vt_home / "config.toml").data.get("onboarding", {})
    hours = raw.get("report_after_hours", DEFAULT_HOURS) if isinstance(raw, dict) else raw
    try:
        if type(hours) in (int, float) and math.isfinite(hours) and hours >= 0:
            return timedelta(hours=hours)
    except OverflowError:
        pass
    raise config.ConfigError("[onboarding] report_after_hours must be a finite non-negative number of hours")


def inspect(vt_home: Path, now: datetime, folders: list[Path], *, explicit: bool = True) -> list[Finding]:
    # WHY: a regular file-contract check only takes on onboarding for an exact track folder in its scope.
    if not explicit and not folders:
        return []
    try:
        tree = boxes.read(boxes.tree_path(vt_home))
    except (boxes.TreeError, UnicodeError):
        if explicit:
            raise
        return []
    listed = {boxes.full_path(row["path"]).resolve(): row for row in tree["tracks"]
              if isinstance(row.get("path"), str) and isinstance(row.get("id"), str)}
    if explicit and (unlisted := next((folder for folder in folders if folder not in listed), None)):
        raise boxes.TreeError(f"{unlisted} is not a locally registered track")
    selected = [(folder, row) for folder, row in listed.items()
                if (not folders or folder in folders) and not row.get("archived") and "onboarding" in row]
    if not explicit and not selected:
        return []
    grace = _deadline(vt_home)
    results = []
    for folder, row in selected:
        track = row["id"]
        stamp = row["onboarding"]
        try:
            first = stamp["initial_ref"]
            due = rules.parse_ts(stamp["created_at"]) + grace
            version = stamp.get("report_version", 1)
            if not isinstance(first, str) or not GIT_REF.fullmatch(first):
                raise ValueError("invalid commit")
            if type(version) is not int or version not in (1, boxes.ONBOARDING_REPORT_VERSION):
                raise ValueError("unsupported report version")
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
            results.append(Finding(track, folder, "invalid", "the local onboarding creation record is invalid"))
            continue
        try:
            root = _git(folder, "rev-parse", "--show-toplevel")
            head = _git(folder, "rev-parse", "--verify", "HEAD^{commit}")
            revision = head.stdout.decode().strip()
            if (root.returncode or Path(root.stdout.decode().strip()).resolve() != folder or head.returncode or
                    not GIT_REF.fullmatch(revision) or _git(folder, "merge-base", "--is-ancestor", first, revision).returncode):
                status, message = "invalid", "the registered creation commit is not in this track's current Git history"
            else:
                status, message = _quality(folder, revision, track, version)
                if status != "ready" and now < due:
                    status = "pending"
        except (OSError, subprocess.TimeoutExpired, UnicodeError):
            status, message = "invalid", "could not read the track's committed report"
        results.append(Finding(track, folder, status, message, due))
    return results
