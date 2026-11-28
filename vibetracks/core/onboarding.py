"""Check the committed New Track Report after a locally created track's grace period."""

from __future__ import annotations

import base64
import json
import math
import posixpath
import re
import subprocess
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urljoin, urlsplit

from . import boxes, config, rules
from .check import front_matter
from ..vendor.blackbox_agent.fold.folds import _goals_format, _notes
from ..vendor.blackbox_agent.fold.lib import ideas_parse


REPORT = "site/analysis/new-track-report.html"
INDEX = "analysis/new-track-report.md"
NAV = "site/nav.json"
REPORT_WORKSPACE = "new-track-report"
MARKER = "vt-new-track-report"
DEFAULT_HOURS = 24
MAX_FIRST_SPRINT = timedelta(days=7)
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
HIDDEN_TAGS = frozenset(("script", "style", "template", "head", "iframe", "noscript", "textarea", "title"))
VOID_TAGS = frozenset(("area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source",
                       "track", "wbr"))
ITEM_ATTRIBUTE = "data-vt-item"
CHOSEN_ATTRIBUTE = "data-vt-chosen"
REF_ATTRIBUTE = "data-vt-ref"
GOAL_PATH = re.compile(r"goals/G\d+-[^/\\\x00]+\.md\Z")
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


@dataclass
class _ReportItem:
    chosen: bool
    ref: str
    content: list[str] = field(default_factory=list)
    links: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return " ".join(self.content)


@dataclass
class _ReportElement:
    tag: str
    section: str | None = None
    hidden: bool = False
    item: _ReportItem | None = None
    heading: list[str] | None = None
    anchor: tuple[str, list[str]] | None = None


class _Report(HTMLParser):
    """Read report content with the same visibility rules for media, headings and marked entries."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.markers: list[str] = []
        self.media: list[str] = []
        self.headings: list[str] = []
        self.inline_svg = False
        self.base_href: str | None = None
        self.sections: dict[str, list[str]] = {section: [] for section in SECTIONS}
        self._elements = [_ReportElement("")]
        self._items: dict[str, list[_ReportItem]] = {section: [] for section in ITEM_RULES}

    def handle_starttag(self, tag, attributes):
        values = dict(attributes)
        parent = self._elements[-1]
        hidden = parent.hidden or tag in HIDDEN_TAGS or "hidden" in values or "inert" in values
        if tag == "meta" and values.get("name") == MARKER and (not hidden or parent.tag == "head"):
            self.markers.append(values.get("content") or "")
        if tag == "base" and self.base_href is None and "href" in values and (not hidden or parent.tag == "head"):
            self.base_href = values["href"] or ""
        if not hidden:
            if tag in ("img", "video") or tag == "source" and any(element.tag == "video" for element in self._elements):
                if source := values.get("src"):
                    self.media.append(source)
            if (tag in SHAPES and any(values.get(attribute) for attribute in SHAPES[tag])
                    and any(element.tag == "svg" for element in self._elements)):
                self.inline_svg = True
        if tag in VOID_TAGS:
            return
        section = values.get("id") if tag == "section" and values.get("id") in SECTIONS else parent.section
        item = parent.item if section == parent.section else None
        if not hidden and item is None and section is not None and values.get(ITEM_ATTRIBUTE) == ITEM_RULES[section][0]:
            item = _ReportItem(CHOSEN_ATTRIBUTE in values, values.get(REF_ATTRIBUTE) or "")
            self._items[section].append(item)
        heading = [] if tag == "h1" and not hidden else parent.heading
        anchor = parent.anchor
        if tag == "a":
            href = values.get("href")
            anchor = (href, []) if not hidden and section == "prior-art" and item is not None and href else None
        self._elements.append(_ReportElement(tag, section, hidden, item, heading, anchor))

    def handle_endtag(self, tag):
        for index in range(len(self._elements) - 1, 0, -1):
            element = self._elements[index]
            if element.tag == tag:
                if tag == "h1" and not element.hidden and element.heading is not None:
                    self.headings.append(" ".join("".join(element.heading).split()))
                if tag == "a" and element.anchor is not None and element.item is not None:
                    href, label = element.anchor
                    if "".join(label).strip():
                        element.item.links.append(href)
                del self._elements[index:]
                break

    def handle_data(self, data):
        element = self._elements[-1]
        if element.hidden:
            return
        if element.item is not None:
            element.item.content.append(data)
        if element.heading is not None:
            element.heading.append(data)
        if element.anchor is not None:
            element.anchor[1].append(data)
        if element.section is not None and not any(parent.tag in HEADINGS for parent in self._elements):
            self.sections[element.section].append(data)

    def problems(self) -> list[str]:
        problems = []
        for section, (kind, limit, exact) in ITEM_RULES.items():
            rendered = self.visible_items(section)
            count = len({" ".join(item.text.casefold().split()) for item in rendered})
            if count < limit or (exact and count > limit):
                quantity = "exactly" if exact else "at least"
                problems.append(f"#{section} needs {quantity} {limit} distinct visible entries with "
                                f'{ITEM_ATTRIBUTE}="{kind}" (found {count})')
            if exact and sum(item.chosen for item in rendered) != 1:
                problems.append(f"#{section} needs one {kind} marked {CHOSEN_ATTRIBUTE}")
        return problems

    def visible_items(self, section: str) -> list[_ReportItem]:
        return [item for item in self._items[section] if _substantive(item.text)]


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


def _valid_media(folder: Path, revision: str, source: str, *, from_markdown: bool = False, base_href: str = "") -> bool:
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
        # WHY: an authored <base> changes where the browser gets the visual, even if the default path has a blob.
        ref = urlsplit(source if from_markdown else urljoin(urljoin(REPORT, base_href), source))
    except ValueError:
        return False
    raw = unquote(ref.path)
    if ref.scheme or ref.netloc or not raw or "\\" in raw or "\x00" in raw:
        return False
    # WHY: Blackbox resolves Markdown embeds from the note's folder or the box root, and carries the named images.
    # Standalone HTML opens under site/, so its relative assets must come from there.
    if from_markdown:
        raw = raw.lstrip("/") if raw.startswith("/") else posixpath.join(posixpath.dirname(INDEX), raw)
    name = posixpath.normpath(raw)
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


def _markdown_lines(text: str) -> Iterator[str]:
    fence = ""
    for line in text.splitlines():
        if marker := re.match(r"^ {0,3}(`{3,}|~{3,})", line):
            if not fence or (marker[1][0] == fence[0] and len(marker[1]) >= len(fence)):
                fence = "" if fence else marker[1]
        elif not fence:
            yield line


def _analysis_title(text: str) -> str | None:
    # WHY: Blackbox's Analysis fold uses the first unindented H1 outside code fences, including one in a comment.
    # A later heading can be right in the preview while the row still has the wrong title.
    for line in _markdown_lines(text):
        heading = re.match(r"^#[ \t]+(.*?)[ \t]*(?:[ \t]#+[ \t]*)?$", line)
        if heading and heading[1]:
            return heading[1]
    return None


def _index_contents(text: str) -> tuple[bool, list[str], list[str]]:
    title = None
    section = ""
    sections: dict[str, list[str]] = {name: [] for name in SECTIONS.values()}
    owners = {name.casefold(): name for name in sections}
    images: list[str] = []
    for line in _markdown_lines(re.sub(r"<!--.*?-->", "", text, flags=re.S)):
        if line.startswith(("    ", "\t")):
            continue
        rendered = INLINE_CODE.sub("", line)
        images.extend(match[1].strip("<>") for match in NOTE_IMAGE.finditer(rendered))
        images.extend(match[1].strip() for match in NOTE_EMBED.finditer(rendered))
        if heading := re.match(r"^ {0,3}(#{1,6})\s+(.+?)\s*#*\s*$", line):
            label = " ".join(heading[2].split())
            if title is None and len(heading[1]) == 1:
                title = label
            if len(heading[1]) <= 2 or label.casefold() in owners:
                section = owners.get(label.casefold(), "")
            continue
        if section:
            sections[section].append(line)
    return title == "New Track Report", [name for name, lines in sections.items() if not _substantive(" ".join(lines))], images


def _goal_criteria_problem(folder: Path, revision: str, goal: str, goal_id: str) -> str | None:
    from ..vendor.blackbox_agent.fold import fold_state
    from ..vendor.blackbox_agent.fold.folds import goals, spec

    # WHY: syntactically valid criteria can hide the sprint from Goals. Resolve them against the same
    # committed facts as the viewer, without running evaluators or unrelated dashboard slices.
    try:
        tree = fold_state.Tree(str(folder), revision)
        state, facts = fold_state.fold_standard(tree)
        state["spec"] = spec.fold(facts)
        measurements = goals.read_measurements(tree.text("goals/metrics.json") or "")
        ids = _goals_format.box_ids(state, facts["ledger"], measurements)
        notes = {path: tree.text(path) or "" for path in tree.files
                 if path.startswith(f"goals/{goal_id}-") and _goals_format.NOTE.fullmatch(path)}
        checked = _goals_format.read_notes(notes, ids)
    except (AttributeError, KeyError, RuntimeError, TypeError, ValueError) as error:
        return f"could not resolve {goal} against the committed track: {error}"
    if any(item["path"] == goal for item in checked["goals"]):
        return None
    problem = next((item["what"] for item in checked["problems"]
                    if item["where"] == goal or item["where"].startswith(f"{goal} ")), None)
    return f"{goal}: {problem or 'the selected sprint does not resolve in Goals'}"


def _source_reference(folder: Path, revision: str, href: str, base: str, prefix: str) -> str | None:
    try:
        if not href.strip() or href.lstrip().startswith(("#", "?")):
            return None
        ref = urlsplit(urljoin(base, href))
        if (ref.scheme in ("http", "https") and ref.hostname and ref.username is None
                and (ref.port is None or ref.port > 0) and not any(char.isspace() for char in ref.netloc)):
            return ref._replace(netloc=ref.netloc.lower(), path=ref.path or "/", fragment="").geturl()
    except ValueError:
        return None
    if ref.scheme or ref.netloc or not ref.path.startswith(prefix):
        return None
    # The box handler decodes one segment at a time, so an escaped slash cannot stand in for a directory.
    parts = [unquote(part) for part in ref.path.removeprefix(prefix).split("/") if part]
    if any(part.startswith(".") or "/" in part or "\\" in part or "\x00" in part for part in parts):
        return None
    if ref.path.endswith("/"):
        parts.append("index.html")
    name = posixpath.join("site", *parts)
    # The package replaces the authored dashboard directory with the stock viewer during build.
    if name == REPORT or name.startswith("site/dashboard/") or not _file_object(folder, revision, name):
        return None
    return name


def _prior_art_problem(folder: Path, revision: str, report: _Report) -> str | None:
    # WHY: Zach needs to be able to follow each lesson back to its evidence. Keep lint local so offline reports work.
    track = report.markers[0]
    try:
        base = urljoin(report_href(track), report.base_href or "")
    except ValueError:
        return "#prior-art could not resolve source links because the report's base URL is invalid"
    prefix = f"/box/{track}/"
    all_sources = set()
    for item in report.visible_items("prior-art"):
        sources = {source for href in item.links
                   if (source := _source_reference(folder, revision, href, base, prefix))}
        if not sources:
            return "#prior-art needs a direct HTTP(S) or committed local source link in every entry"
        all_sources.update(sources)
    if len(all_sources) < ITEM_RULES["prior-art"][1]:
        return "#prior-art needs links to at least five distinct sources"
    return None


def _working_plan_problem(folder: Path, revision: str, report: _Report, version: int) -> str | None:
    # WHY: the report explains the picks. Agents actually work from Ideas and Goals at the same committed revision.
    idea_blob = _file_object(folder, revision, "ideas.md")
    try:
        text = _committed_text(folder, idea_blob) if idea_blob else ""
    except (UnicodeError, ValueError):
        return "ideas.md is not readable UTF-8 Markdown"
    parsed = ideas_parse.parse("\n".join(_markdown_lines(text)))
    ids = Counter(idea.block_id for idea in parsed.ideas if idea.lane == "agent" and _substantive(idea.title))
    references = [item.ref for item in report.visible_items("idea-queue")]
    if len(set(references)) != len(references) or any(ids[ref] != 1 for ref in references):
        return f"#idea-queue must link each idea to a distinct committed agent idea in ideas.md using {REF_ATTRIBUTE}"

    goal = next(item.ref for item in report.visible_items("sprint-goals") if item.chosen)
    if not GOAL_PATH.fullmatch(goal):
        return f"#sprint-goals needs {REF_ATTRIBUTE}=\"goals/G1-<name>.md\" on the selected sprint"
    blob = _file_object(folder, revision, goal)
    if not blob:
        return f"#sprint-goals refers to {goal}. Commit the selected sprint goal"
    try:
        goal_text = _committed_text(folder, blob)
    except (UnicodeError, ValueError):
        return f"{goal} is not readable UTF-8 Markdown"
    if version < 4:
        try:
            meta, _ = front_matter(goal_text)
        except ValueError:
            meta = None
        if not meta or any(not meta.get(key) for key in ("vibe-goal", "vibe-done-when", "vibe-target", "tier", "set")):
            return f"{goal} needs the selected sprint's goal, done conditions, due date, tier, and set time"
        return None
    # WHY: use the same grammar the dashboard uses to display the selected sprint in Goals.
    selected, problems = _goals_format.read_note(goal, goal_text, ids=None)
    if problems:
        return f"{goal}: {problems[0]['what']}"
    assert selected is not None
    duration = datetime.fromisoformat(selected["due"]) - datetime.fromisoformat(selected["set"])
    if duration <= timedelta(0):
        return f"{goal} needs a first sprint due date after its set time"
    if duration > MAX_FIRST_SPRINT:
        return f"{goal} needs a first sprint no longer than seven days from set time to due date"
    if version >= 5:
        return _goal_criteria_problem(folder, revision, goal, selected["id"])
    return None


def _legacy_workspace_problem(folder: Path, revision: str) -> str | None:
    # Older tracks registered their rich report in the workspace switcher.
    blob = _file_object(folder, revision, NAV)
    if not blob:
        return f"commit {NAV} so the full New Track Report opens from the dashboard switcher"
    try:
        nav = json.loads(_committed_text(folder, blob))
    except (UnicodeError, ValueError):
        return f"{NAV} is not readable UTF-8 JSON"
    if not isinstance(nav, dict) or nav.get("schema") != "bb-site-nav/1":
        return f"{NAV} needs the bb-site-nav/1 schema"
    dashboards, order = nav.get("dashboards"), nav.get("order")
    if not isinstance(dashboards, list) or not isinstance(order, list):
        return f"{NAV} needs dashboards and order lists"
    entries = [item for item in dashboards if isinstance(item, dict) and item.get("id") == REPORT_WORKSPACE]
    href = REPORT.removeprefix("site/")
    if (len(entries) != 1 or entries[0].get("label") != "New Track Report"
            or entries[0].get("href") != href or order.count(REPORT_WORKSPACE) != 1):
        return f"{NAV} needs the New Track Report workspace pointing to {href} in dashboards and order"
    site, groups = nav.get("site"), nav.get("groups")
    if not isinstance(site, dict) or not isinstance(site.get("name"), str) or not site["name"].strip():
        return f"{NAV} needs a named site for the dashboard switcher"
    groups = groups if isinstance(groups, list) else []
    matching_groups = [group for group in groups if isinstance(group, dict) and group.get("id")
                       and group["id"] == entries[0].get("group")]
    if (len(matching_groups) != 1 or matching_groups[0].get("kind") not in ("box", "domain")
            or not isinstance(matching_groups[0].get("label"), str) or not matching_groups[0]["label"].strip()):
        return f"{NAV} needs a declared dashboard group for the New Track Report workspace"
    ids = [item.get("id") for item in dashboards if isinstance(item, dict)]
    if (len(ids) != len(dashboards) or any(not isinstance(item, str) for item in [*ids, *order])
            or sorted(ids) != sorted(order) or len(set(ids)) != len(ids)):
        return f"{NAV} needs every dashboard in order once"
    return None


def _quality(folder: Path, revision: str, track: str, version: int) -> tuple[str, str]:
    report, index = (_file_object(folder, revision, path) for path in (REPORT, INDEX))
    if not report or not index:
        missing = " and ".join(path for path, blob in ((REPORT, report), (INDEX, index)) if not blob)
        return "missing", f"commit {missing} so the New Track Report opens from Analysis"
    try:
        text = _committed_text(folder, index).removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
        fields, body = _notes.front_matter(text)
        html_path = dict(fields).get("html")
        shown_title = _analysis_title(body)
        if shown_title != "New Track Report":
            current = repr(shown_title) if shown_title is not None else "the file name"
            return "invalid", f"{INDEX} has {current} as its Analysis title. Start the note with # New Track Report"
        title, missing, images = _index_contents(body)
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
    if not parser.inline_svg and not any(_valid_media(folder, revision, source, base_href=parser.base_href or "")
                                         for source in parser.media):
        return "invalid", f"{REPORT} needs a real embedded image, video or diagram, or a relative asset committed under site/"
    if not any(_valid_media(folder, revision, source, from_markdown=True) for source in images):
        return "invalid", (f"{INDEX} needs a visible local image committed with the report, "
                           "for example ![Baseline chart](../site/analysis/chart.svg)")
    if version >= 2 and (problems := parser.problems()):
        return "invalid", f"{REPORT}: " + "; ".join(problems)
    if version >= 3 and (problem := _working_plan_problem(folder, revision, parser, version)):
        return "invalid", problem
    if version >= 6 and (problem := _prior_art_problem(folder, revision, parser)):
        return "invalid", f"{REPORT}: {problem}"
    if version >= 7:
        linked = (isinstance(html_path, str) and not re.search(r"[:\\?#%\x00-\x1f]", html_path)
                  and not html_path.startswith("/")
                  and posixpath.normpath(posixpath.join(posixpath.dirname(INDEX), html_path)) == REPORT)
        if not linked and (legacy_problem := _legacy_workspace_problem(folder, revision)):
            return "invalid", (f"{INDEX} needs html: ../{REPORT} in its front matter. "
                               f"For legacy tracks, {legacy_problem}")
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
            if type(version) is not int or not 1 <= version <= boxes.ONBOARDING_REPORT_VERSION:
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
