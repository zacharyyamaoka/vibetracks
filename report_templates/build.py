#!/usr/bin/env python3
"""Build one self-contained report from a payload: python3 report_templates/build.py <payload.json> <out.html>

The payload is ``{"meta": <report-meta/1 minus "schema">, "sections": [...]}`` (README.md has the shape of every
part and block; SPEC-report-meta.md the header). ``meta.type`` picks the skeleton: ``handoff``, ``memo`` or
``ledger``. Media named by path (relative to the payload file, or absolute) are inlined as base64; a hero video is
mp4, and its GIF fallback is written beside the page as ``<out stem>-hero.gif``. kit.css and kit.js are inlined.
Every page also carries the review layer (review_layer.py: image zoom, inline comments, Copy feedback for AI)
just before </body>. A payload that is missing something fails with a ``PayloadError`` naming the field. Stdlib only.
"""
from __future__ import annotations

import base64
import html
import json
import math
import os
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import review_layer  # noqa: E402

SCHEMA = "report-meta/1"

# Skeletons: the parts each type takes, in the order the page shows them. "req" parts must be present (for the
# named subtypes only, when a tuple); "many" parts may repeat. Everything not in a skeleton is an error.
SKELETONS = {
    "handoff": {
        "subtypes": ("build", "bug"),
        "parts": [("hero", "req"), ("changed", "many"), ("proof", "req many"), ("root_cause", ("bug",)), ("surface", "req")],
    },
    "memo": {
        "subtypes": ("decision", "results", "explainer"),
        "parts": [("question", "req"), ("hero", ""), ("recommendation", ""), ("criteria", ("decision",)),
                  ("options", ("decision",)), ("evidence", "many"), ("decision", ("decision",)), ("sources", ""),
                  ("surface", "req")],
    },
    "ledger": {
        "subtypes": ("audit", "status"),
        "parts": [("summary", ""), ("needs", ""), ("findings", "many"), ("rows", "req"), ("sources", ""), ("surface", "req")],
    },
}
HEADINGS = {
    "changed": "What changed", "proof": "Proof", "root_cause": "Root cause", "recommendation": "Recommendation",
    "criteria": "Criteria", "options": "Options, scored", "evidence": "Evidence", "decision": "The decision",
    "sources": "Sources", "surface": "Where this leaves us", "needs": "Needs you", "findings": "Findings",
    "rows": "Every row",
}
REQUIRED_META = ("type", "title", "verdict", "created", "repo", "where", "author")
RUN_KINDS = ("server", "file", "command")
ROW_STATES = ("done", "left", "blocked", "failed")
STATE_NAMES = {"done": "Done", "left": "Left", "blocked": "Blocked", "failed": "Failed"}
BLOCK_KINDS = ("html", "list", "figures", "video", "table", "chart", "heat", "kpis", "code", "output", "checks", "details")
CHARTS = ("line", "stacked", "hbar", "donut")
MIME = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".gif": "image/gif",
        ".svg": "image/svg+xml", ".mp4": "video/mp4"}
DEFAULT_VOTES = ("Accept", "Redo", "Drop")
MAX_DISCLOSURE = 2


class PayloadError(ValueError):
    """A payload the kit cannot build; the message names the field."""


esc = lambda s: html.escape(str(s), quote=True)


# ---------------------------------------------------------------- validation

def _need(obj: dict, key: str, where: str, kind=str):
    if not isinstance(obj, dict) or key not in obj or obj[key] in (None, "", [], {}):
        raise PayloadError(f"{where}.{key} is missing")
    if kind is not None and not isinstance(obj[key], kind):
        name = kind.__name__ if isinstance(kind, type) else " or ".join(k.__name__ for k in kind)
        raise PayloadError(f"{where}.{key} must be a {name}")
    return obj[key]


def validate(payload: dict) -> None:
    """Raise PayloadError naming the first missing or malformed field."""
    if not isinstance(payload, dict):
        raise PayloadError("payload must be a JSON object with meta and sections")
    meta = _need(payload, "meta", "payload", dict)
    for key in REQUIRED_META:
        _need(meta, key, "meta", dict if key == "author" else str)
    if meta.get("schema") not in (None, SCHEMA):
        raise PayloadError(f"meta.schema must be {SCHEMA!r} or left out (the kit writes it)")
    if meta["type"] not in SKELETONS:
        raise PayloadError(f"meta.type {meta['type']!r} is not a kit template; expected one of {', '.join(SKELETONS)}"
                           " (variant picks are the Proposal-report session's template)")
    if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", meta["created"]):
        raise PayloadError("meta.created must be UTC ISO 8601 like 2026-10-27T15:08:49Z")
    _need(meta["author"], "agent", "meta.author")
    _need(meta["author"], "model", "meta.author")
    for i, run in enumerate(meta.get("run") or []):
        for key in ("label", "kind", "cmd"):
            _need(run, key, f"meta.run[{i}]")
        if run["kind"] not in RUN_KINDS:
            raise PayloadError(f"meta.run[{i}].kind {run['kind']!r} must be one of {', '.join(RUN_KINDS)}")
        if "\n" in run["cmd"]:
            raise PayloadError(f"meta.run[{i}].cmd must be one physical line")
        if run["kind"] == "server":
            _need(run, "url", f"meta.run[{i}]")
    for i, ask in enumerate(meta.get("asks") or []):
        for key in ("q", "recommendation", "default"):
            _need(ask, key, f"meta.asks[{i}]")
    links = meta.get("links") or {}
    if not isinstance(links, dict):
        raise PayloadError("meta.links must be an object of decisions, reports and commits")
    for key, value in links.items():
        if key not in ("decisions", "reports", "commits") or not isinstance(value, list):
            raise PayloadError(f"meta.links.{key} must be one of decisions, reports, commits, and a list")

    skeleton = SKELETONS[meta["type"]]
    subtype = payload.get("subtype", skeleton["subtypes"][0])
    if subtype not in skeleton["subtypes"]:
        raise PayloadError(f"subtype {subtype!r} is not a {meta['type']} subtype; expected one of {', '.join(skeleton['subtypes'])}")
    sections = _need(payload, "sections", "payload", list)
    allowed = dict(skeleton["parts"])
    seen: dict[str, int] = {}
    for i, sec in enumerate(sections):
        where = f"sections[{i}]"
        part = _need(sec, "part", where)
        if part not in allowed:
            raise PayloadError(f"{where}.part {part!r} is not in the {meta['type']} skeleton; expected one of {', '.join(allowed)}")
        seen[part] = seen.get(part, 0) + 1
        if seen[part] > 1 and "many" not in str(allowed[part]):
            raise PayloadError(f"{where}.part {part!r} appears twice; a {meta['type']} has one")
        _validate_part(meta, part, sec, f"{where} ({part})")
    for part, rule in skeleton["parts"]:
        needed = subtype in rule if isinstance(rule, tuple) else "req" in rule
        if needed and part not in seen:
            what = f"a {subtype} {meta['type']}" if isinstance(rule, tuple) else f"a {meta['type']}"
            raise PayloadError(f"sections: part {part!r} is missing; {what} needs one")
    if meta["type"] == "memo" and "options" in seen and "criteria" not in seen:
        raise PayloadError("sections: part 'criteria' is missing; options are scored against it")


def _validate_part(meta: dict, part: str, sec: dict, where: str) -> None:
    if part == "hero":
        if meta["type"] == "handoff":
            if not (sec.get("video") or sec.get("image")):
                raise PayloadError(f"{where}.video is missing (a handoff opens on its hero video, or an image)")
        elif not sec.get("blocks"):
            raise PayloadError(f"{where}.blocks is missing")
    elif part == "question":
        _need(sec, "text", where)
    elif part == "criteria":
        for j, item in enumerate(_need(sec, "items", where, list)):
            _need(item, "name", f"{where}.items[{j}]")
            _need(item, "weight", f"{where}.items[{j}]", (int, float))
    elif part == "options":
        for j, item in enumerate(_need(sec, "items", where, list)):
            _need(item, "name", f"{where}.items[{j}]")
            _need(item, "scores", f"{where}.items[{j}]", list)
    elif part == "sources":
        for j, item in enumerate(_need(sec, "items", where, list)):
            _need(item, "text", f"{where}.items[{j}]")
    elif part == "root_cause":
        for key in ("symptom", "cause", "fix"):
            _need(sec, key, where)
    elif part == "rows":
        for j, row in enumerate(_need(sec, "items", where, list)):
            for key in ("id", "title", "state"):
                _need(row, key, f"{where}.items[{j}]")
            if row["state"] not in ROW_STATES:
                raise PayloadError(f"{where}.items[{j}].state {row['state']!r} must be one of {', '.join(ROW_STATES)}")
    elif part == "surface":
        for key in ("done", "left", "not_done"):
            if not isinstance(sec.get(key, []), list):
                raise PayloadError(f"{where}.{key} must be a list")
        if not (sec.get("done") or sec.get("left") or meta.get("asks")):
            raise PayloadError(f"{where}.done is missing (the surface says what is done, what is left, or what needs Zach)")
    for j, block in enumerate(sec.get("blocks") or []):
        _validate_block(block, f"{where}.blocks[{j}]")


def _validate_block(block: dict, where: str) -> None:
    kind = _need(block, "kind", where)
    if kind not in BLOCK_KINDS:
        raise PayloadError(f"{where}.kind {kind!r} is unknown; expected one of {', '.join(BLOCK_KINDS)}")
    required = {"html": ("html",), "list": ("items",), "figures": ("items",), "video": ("src",), "table": ("rows",),
                "chart": ("chart",), "heat": ("rows", "columns"), "kpis": ("items",), "code": ("text",),
                "output": ("text",), "checks": ("items",), "details": ("summary", "blocks")}[kind]
    for key in required:
        _need(block, key, where, None)
    if kind == "chart":
        if block["chart"] not in CHARTS:
            raise PayloadError(f"{where}.chart {block['chart']!r} must be one of {', '.join(CHARTS)}")
        _need(block, "items" if block["chart"] in ("hbar", "donut") else "series", where, list)
        _need(block, "title", where)
    if kind == "figures":
        for j, item in enumerate(block["items"]):
            _need(item, "src", f"{where}.items[{j}]")
    if kind == "details":
        for j, inner in enumerate(block["blocks"]):
            _validate_block(inner, f"{where}.blocks[{j}]")


# ---------------------------------------------------------------- media

class Media:
    def __init__(self, base: Path):
        self.base = base

    def path(self, ref: str, where: str) -> Path:
        path = Path(ref) if os.path.isabs(ref) else self.base / ref
        if not path.is_file():
            raise PayloadError(f"{where}: media not found: {path}")
        return path

    def data_uri(self, ref: str, where: str) -> str:
        path = self.path(ref, where)
        mime = MIME.get(path.suffix.lower())
        if not mime:
            raise PayloadError(f"{where}: {path.name} is not a supported media type ({', '.join(MIME)})")
        return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"


# ---------------------------------------------------------------- charts (inline SVG)

def _fmt(value, fmt: str) -> str:
    if value is None:
        return "—"
    if fmt == "pct":
        return f"{value * 100:.0f}%"
    if fmt == "pct1":
        return f"{value * 100:.1f}%"
    if isinstance(value, float) and not value.is_integer():
        return f"{value:,.1f}"
    return f"{int(value):,}"


def _half_up(value: float) -> str:
    """One decimal, halves rounded up (2.65 -> 2.7), as a person scoring by hand would."""
    return f"{math.floor(value * 10 + 0.5 + 1e-9) / 10:.1f}"


def _nice_max(value: float) -> float:
    if value <= 0:
        return 1
    exp = 10 ** math.floor(math.log10(value))
    for step in (1, 2, 2.5, 5, 10):
        if step * exp >= value:
            return step * exp
    return 10 * exp


def _slot(i: int, item: dict | None = None) -> str:
    if item and item.get("slot"):
        return f"s{item['slot']}"
    return f"s{min(i + 1, 9)}"


def _legend(series: list[dict]) -> str:
    if len(series) < 2:
        return ""
    return '<div class="legend">' + "".join(
        f'<span><i class="{_slot(i, s)}" style="background:var(--{_slot(i, s)})"></i>{esc(s["name"])}</span>'
        for i, s in enumerate(series)) + "</div>"


def _xy_chart(block: dict) -> str:
    """A line chart or vertical stacked bars over categories, one y axis."""
    x = block.get("x") or [str(i + 1) for i in range(len(block["series"][0]["values"]))]
    series, fmt, stacked = block["series"], block.get("fmt", "num"), block["chart"] == "stacked"
    rows = max([m.get("row", 0) for m in block.get("marks", [])], default=-1) + 1
    width, left, top = 680, 52, 18 + 15 * rows  # mark labels sit above the plot, never on the bars
    height = 290 + 15 * rows
    right = width - (150 if block.get("end_labels") else 16)
    bottom = height - (48 if block.get("x_label") else 30)
    if stacked:
        top_value = max(sum((s["values"][i] or 0) for s in series) for i in range(len(x)))
    else:
        top_value = max(v for s in series for v in s["values"] if v is not None)
    y_max = block.get("y_max") or _nice_max(top_value)
    band = (right - left) / len(x)
    ux = lambda u: left + u * band
    vy = lambda v: bottom - (v / y_max) * (bottom - top)
    out = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{esc(block["title"])}">']
    ticks = 4 if y_max <= 1 or not (y_max / 5).is_integer() else 5
    for k in range(ticks + 1):
        v = y_max * k / ticks
        out.append(f'<line class="grid" x1="{left}" x2="{right}" y1="{vy(v):.1f}" y2="{vy(v):.1f}"/>'
                   f'<text x="{left - 8}" y="{vy(v) + 4:.1f}" text-anchor="end">{esc(_fmt(v, fmt))}</text>')
    step = max(1, math.ceil(len(x) / 12))
    for i, label in enumerate(x):
        if i % step == 0:
            out.append(f'<text x="{ux(i + .5):.1f}" y="{bottom + 16}" text-anchor="middle">{esc(label)}</text>')
    if block.get("x_label"):
        out.append(f'<text x="{(left + right) / 2:.1f}" y="{height - 8}" text-anchor="middle">{esc(block["x_label"])}</text>')
    if stacked:
        bar = band * 0.66
        for i, label in enumerate(x):
            base = 0.0
            for j, s in enumerate(series):
                v = s["values"][i] or 0
                if v <= 0:
                    continue
                y0, y1 = vy(base), vy(base + v)
                tip = f'{label}: {s["name"]} {_fmt(v, fmt)}'
                out.append(f'<rect class="bar {_slot(j, s)}" x="{ux(i) + (band - bar) / 2:.1f}" y="{y1:.1f}" width="{bar:.1f}" '
                           f'height="{max(y0 - y1, 0.5):.1f}" rx="2"><title>{esc(tip)}</title></rect>')
                base += v
            if block.get("totals"):
                out.append(f'<text class="lab" x="{ux(i + .5):.1f}" y="{vy(base) - 6:.1f}" text-anchor="middle">{esc(_fmt(base, fmt))}</text>')
    else:
        for j, s in enumerate(series):
            pts = [(ux(i + .5), vy(v)) for i, v in enumerate(s["values"]) if v is not None]
            out.append(f'<path class="ln {_slot(j, s)}" d="' + " ".join(
                f'{"M" if k == 0 else "L"}{px:.1f},{py:.1f}' for k, (px, py) in enumerate(pts)) + '"/>')
            for i, v in enumerate(s["values"]):
                if v is not None:
                    out.append(f'<circle class="{_slot(j, s)}" cx="{ux(i + .5):.1f}" cy="{vy(v):.1f}" r="4" stroke="var(--card)" stroke-width="2">'
                               f'<title>{esc(f"{x[i]}: {s["name"]} {_fmt(v, fmt)}")}</title></circle>')
            if block.get("end_labels") and pts:
                out.append(f'<text class="lab" x="{pts[-1][0] + 9:.1f}" y="{pts[-1][1] + 4:.1f}">{esc(s.get("end_label", s["name"]))}</text>')
    out.append(f'<line class="axis" x1="{left}" x2="{right}" y1="{bottom}" y2="{bottom}"/>')
    for mark in block.get("marks", []):
        mx = ux(mark["at"])
        out.append(f'<line class="mark" x1="{mx:.1f}" x2="{mx:.1f}" y1="{16 + 15 * mark.get("row", 0)}" y2="{bottom}"/>'
                   f'<text x="{mx + 4:.1f}" y="{12 + 15 * mark.get("row", 0)}">{esc(mark["label"])}</text>')
    for ref in block.get("hlines", []):
        hy = vy(ref["y"])
        out.append(f'<line class="mark" x1="{left}" x2="{right}" y1="{hy:.1f}" y2="{hy:.1f}"/>'
                   f'<text x="{left + 4}" y="{hy - 5:.1f}">{esc(ref["label"])}</text>')
    for note in block.get("notes", []):
        out.append(f'<text class="lab" x="{ux(note["at"]):.1f}" y="{vy(note["y"]):.1f}" '
                   f'text-anchor="{note.get("anchor", "start")}">{esc(note["text"])}</text>')
    out.append("</svg>")
    table = {"columns": [block.get("x_name", "")] + [s["name"] for s in series],
             "rows": [[esc(label)] + [esc(_fmt(s["values"][i], fmt)) for s in series] for i, label in enumerate(x)],
             "numeric": list(range(1, len(series) + 1))}
    return _legend(series) + "".join(out), table


def _hbar(block: dict):
    items, fmt = block["items"], block.get("fmt", "num")
    width, label_w, row = 680, 230, 30
    height = len(items) * row + 10
    v_max = block.get("max") or _nice_max(max(i["value"] for i in items))
    bar_w = width - label_w - 70
    out = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{esc(block["title"])}">']
    for k, item in enumerate(items):
        y = 6 + k * row
        w = max(item["value"] / v_max * bar_w, 1)
        out.append(f'<text class="lab" x="{label_w - 10}" y="{y + 15}" text-anchor="end">{esc(item["label"])}</text>'
                   f'<rect x="{label_w}" y="{y + 4}" width="{bar_w}" height="16" rx="3" fill="var(--soft)"/>'
                   f'<rect class="{_slot(0, item)}" x="{label_w}" y="{y + 4}" width="{w:.1f}" height="16" rx="3">'
                   f'<title>{esc(item["label"])}: {esc(_fmt(item["value"], fmt))}</title></rect>'
                   f'<text class="lab" x="{label_w + bar_w + 8}" y="{y + 16}">{esc(_fmt(item["value"], fmt))}</text>')
    out.append("</svg>")
    table = {"columns": ["", block.get("value_name", "value")],
             "rows": [[esc(i["label"]), esc(_fmt(i["value"], fmt))] for i in items], "numeric": [1]}
    return "".join(out), table


def _donut(block: dict):
    """A donut with leader-line labels (name and share on each slice), so no slice is named by colour alone."""
    items = block["items"]
    total = sum(i["value"] for i in items)
    width, height, cx, cy, r0, r1 = 600, 330, 300, 165, 70, 112
    out = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{esc(block["title"])}">']
    angle, labels = -math.pi / 2, []
    for k, item in enumerate(items):
        sweep = item["value"] / total * 2 * math.pi
        a0, a1 = angle, angle + sweep
        large = 1 if sweep > math.pi else 0
        p = lambda r, a: (cx + r * math.cos(a), cy + r * math.sin(a))
        (x0, y0), (x1, y1), (x2, y2), (x3, y3) = p(r1, a0), p(r1, a1), p(r0, a1), p(r0, a0)
        share = item["value"] / total
        tip = f'{item["label"]}: {item["value"]:,} ({share * 100:.1f}%)'
        out.append(f'<path class="bar {_slot(k, item)}" d="M{x0:.1f},{y0:.1f} A{r1},{r1} 0 {large} 1 {x1:.1f},{y1:.1f} '
                   f'L{x2:.1f},{y2:.1f} A{r0},{r0} 0 {large} 0 {x3:.1f},{y3:.1f} Z" stroke-width="2"><title>{esc(tip)}</title></path>')
        mid = (a0 + a1) / 2
        labels.append({"mid": mid, "side": 1 if math.cos(mid) >= 0 else -1, "y": cy + (r1 + 22) * math.sin(mid),
                       "text": f'{item.get("short", item["label"])} {share * 100:.0f}%'})
        angle = a1
    for side in (1, -1):
        group = sorted((l for l in labels if l["side"] == side), key=lambda l: l["y"])
        for k in range(1, len(group)):
            group[k]["y"] = max(group[k]["y"], group[k - 1]["y"] + 19)
        overflow = (group[-1]["y"] - (height - 10)) if group else 0
        if overflow > 0:
            for l in group:
                l["y"] -= overflow
            for k in range(len(group) - 2, -1, -1):
                group[k]["y"] = min(group[k]["y"], group[k + 1]["y"] - 19)
        for l in group:
            ex, ey = cx + (r1 + 3) * math.cos(l["mid"]), cy + (r1 + 3) * math.sin(l["mid"])
            kx = cx + side * (r1 + 34)
            out.append(f'<polyline class="mark" style="stroke-dasharray:none" fill="none" points="{ex:.1f},{ey:.1f} {kx:.1f},{l["y"]:.1f} {kx + side * 8:.1f},{l["y"]:.1f}"/>'
                       f'<text class="lab" x="{kx + side * 12:.1f}" y="{l["y"] + 4:.1f}" text-anchor="{"start" if side > 0 else "end"}">{esc(l["text"])}</text>')
    center = block.get("center") or {"big": f"{total:,}", "small": "total"}
    out.append(f'<text class="big" x="{cx}" y="{cy + 4}" text-anchor="middle">{esc(center["big"])}</text>'
               f'<text x="{cx}" y="{cy + 22}" text-anchor="middle">{esc(center["small"])}</text></svg>')
    table = {"columns": ["", "count", "share"],
             "rows": [[esc(i["label"]), f'{i["value"]:,}', f'{i["value"] / total * 100:.1f}%'] for i in items], "numeric": [1, 2]}
    return "".join(out), table


# ---------------------------------------------------------------- blocks

class Renderer:
    def __init__(self, payload: dict, out: Path, base: Path):
        self.payload, self.meta, self.out, self.media = payload, payload["meta"], out, Media(base)
        self.gifs: list[tuple[Path, Path]] = []

    def href(self, ref: str) -> str:
        """A local link, relative to the page so it works from file:// and from a static server."""
        if re.match(r"^[a-z][a-z0-9+.-]*:", ref) or ref.startswith("#"):
            return ref
        target = Path(ref) if os.path.isabs(ref) else self.media.base / ref
        return os.path.relpath(target, self.out.parent)

    def table(self, block: dict) -> str:
        numeric = set(block.get("numeric", []))
        head = "".join(f'<th{" class=n" if k in numeric else ""}>{esc(c)}</th>' for k, c in enumerate(block.get("columns", [])))
        picks = set(block.get("pick_rows", []))
        body = "".join(
            f'<tr{" class=pick" if r in picks else ""}>' + "".join(
                f'<td{" class=n" if k in numeric else ""}>{cell}</td>' for k, cell in enumerate(row)) + "</tr>"
            for r, row in enumerate(block["rows"]))
        table = f'<div class="tablewrap"><table>{"<thead><tr>" + head + "</tr></thead>" if head else ""}<tbody>{body}</tbody></table></div>'
        if block.get("caption"):
            table += f'<p class="note">{block["caption"]}</p>'
        if block.get("collapsed"):
            return f'<details><summary>{esc(block.get("summary", "Table"))}</summary>{table}</details>'
        return table

    def figure(self, item: dict, where: str) -> str:
        src = self.media.data_uri(item["src"], where)
        image = f'<img src="{src}" alt="{esc(item.get("alt", item.get("caption", "")))}">'
        if item.get("href"):
            image = f'<a href="{esc(self.href(item["href"]))}">{image}</a>'
        tag = f'<span class="tag">{esc(item["tag"])}</span>' if item.get("tag") else ""
        caption = f'<figcaption>{tag}{esc(item.get("caption", ""))}</figcaption>' if (tag or item.get("caption")) else ""
        return f"<figure>{image}{caption}</figure>"

    def video(self, src: str, gif: str | None, caption: str, where: str, hero: bool) -> str:
        fallback = ""
        if gif:
            gif_path = self.media.path(gif, where)
            sibling = self.out.parent / f"{self.out.stem}-{'hero' if hero else Path(gif).stem}.gif"
            self.gifs.append((gif_path, sibling))
            fallback = f'<img src="{esc(sibling.name)}" alt="{esc(caption)}">'
        tag = (f'<video autoplay muted loop playsinline controls preload="auto" aria-label="{esc(caption)}">'
               f'<source src="{self.media.data_uri(src, where)}" type="video/mp4">{fallback}</video>')
        link = f' <a href="{esc(self.out.stem)}-{"hero" if hero else Path(gif).stem}.gif">GIF fallback</a>' if gif else ""
        return f'<figure class="{"hero" if hero else ""}">{tag}<figcaption>{esc(caption)}{link}</figcaption></figure>'

    def block(self, block: dict, where: str) -> str:
        kind = block["kind"]
        if kind == "html":
            return block["html"]
        if kind == "list":
            tag = "ol" if block.get("ordered") else "ul"
            return f"<{tag}>" + "".join(f"<li>{item}</li>" for item in block["items"]) + f"</{tag}>"
        if kind == "figures":
            cols = f' cols-{block["cols"]}' if block.get("cols") else ""
            return f'<div class="figs{cols}">' + "".join(
                self.figure(item, f"{where}.items[{k}]") for k, item in enumerate(block["items"])) + "</div>"
        if kind == "video":
            return self.video(block["src"], block.get("gif"), block.get("caption", ""), where, hero=False)
        if kind == "table":
            return self.table(block)
        if kind == "chart":
            svg, data = {"line": _xy_chart, "stacked": _xy_chart, "hbar": _hbar, "donut": _donut}[block["chart"]](block)
            caption = f'<p class="note">{block["caption"]}</p>' if block.get("caption") else ""
            extra = block.get("after", "")
            details = "" if block.get("no_table") else f'<details><summary>Table</summary>{self.table(data)}</details>'
            return f'<div class="chart"><div class="title">{esc(block["title"])}</div>{svg}{extra}{caption}{details}</div>'
        if kind == "heat":
            fmt = block.get("fmt", "pct")
            head = "<th></th>" + "".join(f"<th class=n>{esc(c)}</th>" for c in block["columns"])
            body = "".join(
                f'<tr><td>{esc(row["label"])}</td>' + "".join(
                    f'<td class="heat" style="background:color-mix(in srgb, var(--s1) {round(v * 55)}%, transparent)">{esc(_fmt(v, fmt))}</td>'
                    for v in row["values"]) + "</tr>" for row in block["rows"])
            caption = f'<p class="note">{block["caption"]}</p>' if block.get("caption") else ""
            title = f'<div class="title" style="font-weight:600;font-size:14px">{esc(block["title"])}</div>' if block.get("title") else ""
            return f'{title}<div class="tablewrap"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>{caption}'
        if kind == "kpis":
            return '<div class="kpis">' + "".join(
                f'<div class="kpi"><div class="l">{esc(k["label"])}</div><div class="v">{esc(k["value"])}</div>'
                + (f'<div class="d">{esc(k["detail"])}</div>' if k.get("detail") else "") + "</div>" for k in block["items"]) + "</div>"
        if kind in ("code", "output"):
            status = block.get("status")
            chip = f' <span class="chip {"done" if status == "pass" else "failed"}">{esc(status)}</span>' if status else ""
            title = f'<div class="caption">{esc(block.get("title", ""))}{chip}</div>' if (block.get("title") or chip) else ""
            return f'{title}<pre><code>{esc(block["text"].rstrip())}</code></pre>'
        if kind == "checks":
            rows = [[item["claim"], item.get("result", ""),
                     f'<span class="chip {"done" if item.get("status", "pass") == "pass" else "failed"}">{esc(item.get("status", "pass"))}</span>']
                    for item in block["items"]]
            return self.table({"columns": ["Check", "Measured", ""], "rows": rows})
        if kind == "details":
            inner = "".join(self.block(b, f"{where}.blocks[{k}]") for k, b in enumerate(block["blocks"]))
            return f'<details><summary>{esc(block["summary"])}</summary>{inner}</details>'
        raise PayloadError(f"{where}.kind {kind!r} is unknown")

    def blocks(self, sec: dict, where: str) -> str:
        return "".join(self.block(b, f"{where}.blocks[{k}]") for k, b in enumerate(sec.get("blocks") or []))

    # ------------------------------------------------------------ parts

    def heading(self, part: str, sec: dict) -> str:
        title = sec.get("title") or HEADINGS.get(part, part)
        return title, re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")

    def wrap(self, part: str, sec: dict, body: str) -> str:
        title, anchor = self.heading(part, sec)
        intro = f'<p>{sec["intro"]}</p>' if sec.get("intro") else ""
        if sec.get("collapsed"):
            return f'<details class="section" id="{anchor}"><summary>{esc(title)}</summary>{intro}{body}</details>'
        return f'<section id="{anchor}"><h2>{esc(title)}</h2>{intro}{body}</section>'

    def part(self, part: str, sec: dict, where: str) -> str:
        meta = self.meta
        if part == "hero":
            if meta["type"] == "handoff":
                if sec.get("video"):
                    return self.video(sec["video"], sec.get("gif"), sec.get("caption", ""), where, hero=True)
                return f'<div class="hero">{self.figure({"src": sec["image"], "caption": sec.get("caption", "")}, where)}</div>'
            return f'<div class="hero">{self.blocks(sec, where)}</div>'
        if part == "question":
            return ""  # drawn above the verdict
        if part == "root_cause":
            body = (f'<div class="card ask"><dl>'
                    f'<dt>Symptom</dt><dd>{sec["symptom"]}</dd><dt>Cause</dt><dd>{sec["cause"]}</dd><dt>Fix</dt><dd>{sec["fix"]}</dd>'
                    f'</dl></div>' + self.blocks(sec, where))
            return self.wrap(part, sec, body)
        if part == "criteria":
            total = sum(i["weight"] for i in sec["items"])
            rows = "".join(
                f'<div class="w">{i["weight"] / total * 100:.0f}%<div class="wbar" style="width:{i["weight"] / total * 100:.0f}%"></div></div>'
                f'<div><b>{esc(i["name"])}</b>{" · " + i["why"] if i.get("why") else ""}</div>' for i in sec["items"])
            return self.wrap(part, sec, f'<div class="crit">{rows}</div>' + self.blocks(sec, where))
        if part == "options":
            criteria = next(s for s in self.payload["sections"] if s["part"] == "criteria")["items"]
            total = sum(c["weight"] for c in criteria)
            scored = []
            for k, item in enumerate(sec["items"]):
                if len(item["scores"]) != len(criteria):
                    raise PayloadError(f"{where}.items[{k}].scores has {len(item['scores'])} scores for {len(criteria)} criteria")
                scored.append(sum(s * c["weight"] for s, c in zip(item["scores"], criteria)) / total)
            pick = next((k for k, i in enumerate(sec["items"]) if i["name"] == sec.get("recommended")),
                        max(range(len(scored)), key=scored.__getitem__))
            columns = ["Option"] + [f'{c.get("short", c["name"])} ×{c["weight"] / total:.2f}'.replace("×0.", "×.") for c in criteria] + ["score"]
            rows = [[esc(i["name"])] + [_fmt(s, "num") for s in i["scores"]] + [f"<b>{_half_up(scored[k])}</b>"] for k, i in enumerate(sec["items"])]
            table = self.table({"columns": columns, "rows": rows, "numeric": list(range(1, len(criteria) + 2)), "pick_rows": [pick]})
            note = f'<p class="note">Score = the weighted mean of the 1–5 scores, computed by the kit. {sec.get("note", "")}</p>'
            return self.wrap(part, sec, table + note + self.blocks(sec, where))
        if part == "sources":
            items = "".join(f'<li id="s{k + 1}">{i["text"]}' + (f' <code>{esc(i["ref"])}</code>' if i.get("ref") else "") + "</li>"
                            for k, i in enumerate(sec["items"]))
            return self.wrap(part, sec, f'<ol class="sources">{items}</ol>')
        if part == "summary":
            return ""  # drawn with the rows' counts, under the verdict
        if part == "needs":
            return ""  # drawn first, under the summary
        if part == "rows":
            return self.wrap(part, sec, self.ledger(sec))
        if part == "surface":
            return self.wrap(part, sec, self.surface(sec))
        return self.wrap(part, sec, self.blocks(sec, where))

    def asks(self, details: dict | None = None) -> str:
        details = details or {}
        return "".join(
            f'<div class="ask"><div class="q">{esc(a["q"])}</div><dl><dt>Recommended</dt><dd>{esc(a["recommendation"])}</dd>'
            f'<dt>If silent</dt><dd>{esc(a["default"])}</dd></dl>{details.get(a["q"], "")}</div>'
            for a in self.meta.get("asks") or [])

    def surface(self, sec: dict) -> str:
        li = lambda items: "<ul>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>" if items else '<p class="note">Nothing.</p>'
        asks = self.meta.get("asks") or []
        if self.meta["type"] == "ledger":
            needs = f'<p><a href="#needs-you">{len(asks)} decision{"s" if len(asks) != 1 else ""}, at the top</a>.</p>' if asks else '<p class="note">Nothing.</p>'
        else:
            needs = self.asks() if asks else '<p class="note">Nothing; this is finished and proved.</p>'
        return (f'<div class="surface"><div class="card done"><h3>Done and proved</h3>{li(sec.get("done"))}</div>'
                f'<div class="card left"><h3>Left</h3>{li(sec.get("left"))}</div>'
                f'<div class="card needs"><h3>Needs you</h3>{needs}</div>'
                f'<div class="card not"><h3>Deliberately not done</h3>{li(sec.get("not_done"))}</div></div>')

    def ledger(self, sec: dict) -> str:
        votes = sec.get("vote", list(DEFAULT_VOTES))
        columns = sec.get("columns", {})
        head = (f'<th>{esc(columns.get("when", "When"))}</th><th>{esc(columns.get("title", "Item"))}</th>'
                f'<th>{esc(columns.get("state", "State"))}</th><th>{esc(columns.get("evidence", "Evidence"))}</th>'
                f'<th>{esc(columns.get("note", "Note"))}</th><th>Vote</th>')
        body = []
        for row in sec["items"]:
            rid = esc(row["id"])
            title_text = html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"<sup\b.*?</sup>", "", row["title"], flags=re.S)))
            chip = f'<span class="chip {row["state"]}">{esc(row.get("label") or STATE_NAMES[row["state"]])}</span>'
            flag = ' <span class="needs-flag">· needs you</span>' if row.get("needs") else ""
            radios = "".join(f'<label><input type="radio" name="v-{rid}" value="{esc(v)}">{esc(v)}</label>' for v in votes)
            body.append(f'<tr data-id="{rid}" data-title="{esc(title_text[:140])}" data-state="{row["state"]}" data-needs="{1 if row.get("needs") else 0}">'
                        f'<td class="when">{esc(row.get("when", ""))}</td><td>{row["title"]}</td><td>{chip}{flag}</td>'
                        f'<td class="ev">{row.get("evidence", "")}</td><td>{row.get("note", "")}</td>'
                        f'<td><div class="vote">{radios}</div></td></tr>')
        counts = {s: sum(1 for r in sec["items"] if r["state"] == s) for s in ROW_STATES}
        filters = '<button data-filter="all" aria-pressed="true">All</button>' + "".join(
            f'<button data-filter="{s}" aria-pressed="false">{STATE_NAMES[s]} · {counts[s]}</button>' for s in ROW_STATES if counts[s]) + (
            '<button data-filter="needs" aria-pressed="false">Needs you</button>' if any(r.get("needs") for r in sec["items"]) else "")
        bar = (f'<div class="votebar"><button class="copy export-votes">Copy decisions</button>'
               f'<span class="vote-count">0 of {len(sec["items"])} voted</span><span>Votes stay in this page until you copy them as Markdown.</span></div>')
        return (f'<div class="filters" role="group" aria-label="Filter rows">{filters}</div>{bar}'
                f'<div class="tablewrap ledger-block"><table class="ledger"><thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table></div>')

    def tiles(self) -> str:
        rows = next(s for s in self.payload["sections"] if s["part"] == "rows")["items"]
        summary = next((s for s in self.payload["sections"] if s["part"] == "summary"), {})
        out = []
        for state in ROW_STATES:
            members = [r for r in rows if r["state"] == state]
            if not members and state in ("blocked",):
                continue
            labels: dict[str, int] = {}
            for r in members:
                if r.get("label"):
                    labels[r["label"]] = labels.get(r["label"], 0) + 1
            small = " · ".join(f"{n} {name.lower()}" for name, n in labels.items()) if len(labels) > 1 else ""
            out.append(f'<button class="tile" data-filter="{state}" aria-pressed="false"><b>{len(members)}</b>'
                       f'<span>{STATE_NAMES[state]}</span>{f"<small>{esc(small)}</small>" if small else ""}</button>')
        needs = sum(1 for r in rows if r.get("needs"))
        if needs:
            out.append(f'<button class="tile" data-filter="needs" aria-pressed="false"><b>{needs}</b><span>Rows that need you</span></button>')
        note = f'<p class="note">{summary["note"]}</p>' if summary.get("note") else '<p class="note">Click a count to filter the rows below.</p>'
        return f'<div class="tiles">{"".join(out)}</div>{note}'

    def needs_first(self) -> str:
        sec = next((s for s in self.payload["sections"] if s["part"] == "needs"), {})
        asks = self.meta.get("asks") or []
        todo = sec.get("todo") or []
        if not asks and not todo and not sec.get("blocks"):
            return ""
        title = sec.get("title") or "Needs you"
        body = f'<div class="card">{self.asks(sec.get("details"))}</div>' if asks else ""
        if todo:
            body += f'<h3>{esc(sec.get("todo_title", "Things only you can do"))}</h3><div class="todo">' + "".join(
                f'<div class="card"><h4>{esc(t["title"])}</h4><div>{t.get("html", "")}</div></div>' for t in todo) + "</div>"
        body += self.blocks(sec, "needs")
        return f'<section id="needs-you"><h2>{esc(title)}</h2>{body}</section>'

    # ------------------------------------------------------------ page

    def runbar(self) -> str:
        runs = self.meta.get("run") or []
        if not runs:
            return ""
        icon = {"server": "🖱", "file": "📄", "command": "▸"}
        out = []
        for run in runs:
            url = run.get("url")
            probe = f'<span class="probe" data-url="{esc(url)}">checking</span> <a href="{esc(url)}">{esc(url)}</a>' if url else ""
            what = f'<span class="what">— {esc(run["what"])}</span>' if run.get("what") else ""
            out.append(f'<div class="run"><div class="run-label">{icon[run["kind"]]} <b>{esc(run["label"])}</b>{what}{probe}</div>'
                       f'<div class="fence"><pre><code>{esc(run["cmd"])}</code></pre>'
                       f'<button class="copy" data-copy="{esc(run["cmd"])}" aria-label="Copy the {esc(run["label"])} command">Copy</button></div></div>')
        return f'<div class="runbar">{"".join(out)}</div>'

    def links(self) -> str:
        links = self.meta.get("links") or {}
        rows = []
        if links.get("decisions"):
            rows.append("<div><b>Decisions</b>" + " · ".join(f"<code>{esc(d)}</code>" for d in links["decisions"]) + "</div>")
        if links.get("reports"):
            rows.append("<div><b>Reports</b>" + " · ".join(
                f'<a href="{esc(self.href(r))}">{esc(Path(r).name if Path(r).name != "index.html" else Path(r).parent.name)}</a>'
                for r in links["reports"]) + "</div>")
        if links.get("commits"):
            rows.append("<div><b>Commits</b></div><ul>" + "".join(
                f"<li><code>{esc(c.split(' ', 1)[0])}</code> {esc(c.split(' ', 1)[1] if ' ' in c else '')}</li>" for c in links["commits"]) + "</ul>")
        author = self.meta["author"]
        rows.append(f'<div><b>Made by</b>{esc(author["agent"])} · {esc(author["model"])}'
                    + (f' · session <code>{esc(author["session"])}</code>' if author.get("session") else "")
                    + ' · built with <code>report_templates/build.py</code></div>')
        return f'<footer class="links">{"".join(rows)}</footer>'

    def render(self) -> str:
        meta, kind = self.meta, self.meta["type"]
        order = [p for p, _ in SKELETONS[kind]["parts"]]
        sections = sorted(enumerate(self.payload["sections"]), key=lambda pair: (order.index(pair[1]["part"]), pair[0]))
        created = datetime.strptime(meta["created"], "%Y-%m-%dT%H:%M:%SZ")
        line = [meta["repo"]] + ([meta["track"]] if meta.get("track") else []) + ([meta["branch"]] if meta.get("branch") else []) + [
            created.strftime("%Y-%m-%d %H:%M UTC")]
        top = [f'<h1>{esc(meta["title"])}</h1>', '<p class="meta-line">' + "".join(f"<span>{esc(x)}</span>" for x in line) + "</p>"]
        question = next((s for _, s in sections if s["part"] == "question"), None)
        if question:
            top.append(f'<p class="question">{esc(question["text"])}</p>')
        where = esc(meta["where"]) + (f' · on <code>{esc(meta["branch"])}</code>' if meta.get("branch") and meta["where"] != "on main" else "")
        top.append(f'<p class="verdict"><b>{esc(meta["verdict"])}</b> <span class="where">{where}</span></p>')
        body = []
        for index, sec in sections:
            where_ = f"sections[{index}]"
            if sec["part"] == "hero":
                top.append(self.part("hero", sec, where_))
            else:
                body.append(self.part(sec["part"], sec, where_))
        top.append(self.runbar())
        if kind == "ledger":
            top.append(self.tiles())
            top.append(self.needs_first())
        head_meta = {"schema": SCHEMA, **{k: v for k, v in meta.items() if k != "schema"}}
        meta_json = json.dumps(head_meta, ensure_ascii=False, indent=1).replace("</", "<\\/").replace("<!--", "<\\!--")
        css = (HERE / "kit.css").read_text(encoding="utf-8")
        js = (HERE / "kit.js").read_text(encoding="utf-8")
        subtype = self.payload.get("subtype", SKELETONS[kind]["subtypes"][0])
        # WHY report-meta right after <meta charset>: the charset must sit in the first 1024 bytes a browser prescans,
        # and the header right behind it is the first thing a reader finds (same placement as the babble kit's inject()).
        page = (f'<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<script type="application/json" id="report-meta">\n{meta_json}\n</script>\n'
                f'<meta name="viewport" content="width=device-width,initial-scale=1">\n'
                f'<title>{esc(meta["title"])}</title>\n<style>\n{css}</style>\n</head>\n'
                f'<body data-report-type="{kind}" data-subtype="{subtype}"><main>\n' + "\n".join(top) + "\n" + "\n".join(body) + "\n"
                + self.links() + f"\n</main>\n<script>\n{js}</script>\n{review_layer.snippet()}</body>\n</html>\n")
        self.check(page)
        return page

    def check(self, page: str) -> None:
        """The page loads nothing from the network and nests disclosure at most two deep."""
        allowed = {r.get("url") for r in self.meta.get("run") or []}
        for attr, url in re.findall(r'\b(src|href)="(https?:[^"]*)"', page):
            if html.unescape(url) not in allowed:
                raise PayloadError(f"external URL in {attr}: {url} (a report is self-contained; only run[].url may link out)")
        depth = deepest = 0
        for tag in re.findall(r"<(/?)details\b", page):
            depth += -1 if tag else 1
            deepest = max(deepest, depth)
        if deepest > MAX_DISCLOSURE:
            raise PayloadError(f"disclosure nests {deepest} deep; the kit allows {MAX_DISCLOSURE} (details inside details)")


def render(payload: dict, out: Path, base: Path) -> tuple[str, list[tuple[Path, Path]]]:
    """Validate and render; return the page and the (source, sibling) GIF copies to write next to it."""
    validate(payload)
    renderer = Renderer(payload, out, base)
    return renderer.render(), renderer.gifs


def build(payload_path: Path, out: Path) -> Path:
    payload_path, out = Path(payload_path), Path(out).resolve()
    try:
        payload = json.loads(payload_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise PayloadError(f"{payload_path}: not valid JSON ({exc})") from None
    return write(payload, out, payload_path.resolve().parent)


def write(payload: dict, out: Path, base: Path) -> Path:
    page, gifs = render(payload, out, base)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    for src, dst in gifs:
        shutil.copyfile(src, dst)
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__.splitlines()[0], file=sys.stderr)
        return 2
    try:
        out = build(Path(argv[0]), Path(argv[1]))
    except PayloadError as exc:
        print(f"build.py: {exc}", file=sys.stderr)
        return 1
    print(out, f"{out.stat().st_size / 1e6:.2f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
