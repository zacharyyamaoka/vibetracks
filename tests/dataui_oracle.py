"""The independent oracle for the track page's KPI head on data-ui (docs/peps/0013 §5).

    python3 tests/dataui_oracle.py <bundle dir> <space>=<dir> [<space>=<dir> …] [--tracks a,b]   -> JSON on stdout

For each track it says, from the bundle's track file and the PRODUCER'S OWN FILES only (never the page's code, never
static/dataui.js), what every card of the head must show: its section and order, its label, the number (vt state's
latest; a percent KPI's share × 100), the unit, the 7-day change and the tone it must be coloured (good / bad /
neutral, by the KPI's direction, never by the sign), "computed from N runs" (latest.runs), and the history's filled
and hollow reading counts of the headline. It also checks the bundle against the producer: every latest must be a
whole row of that producer's kpi_series.jsonl at that time with that value, and refuses (exit 1) when it is not.

Python's own arithmetic and formatting, so a JS bug and this agree only by being right. Stdlib only.
"""

from __future__ import annotations

import json
import math
import sys
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

HOLLOW_STATUS = {"estimate", "stand-in"}


def when(t: str) -> float:
    return datetime.fromisoformat(t.replace("Z", "+00:00")).timestamp()


def jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def resolve(ref: str, spaces: dict[str, Path]) -> Path:
    """`f/<space>/self/<path>` (or an absolute folder) -> a file on disk."""
    if ref.startswith("/"):
        return Path(ref)
    _, space, _, rel = ref.split("/", 3)
    return spaces[space] / rel


def sig3(v: float) -> str:
    """v as the head must write it: 3 significant figures (the .base's format.digits), an integer part never cut,
    thousands separators. Half away from zero on the exact binary value: ECMA-402's Intl.NumberFormat rounds
    "halfExpand" (1102.5 -> 1,103); half-even here first disagreed with the page on the real 100k-row card."""
    if v == 0:
        return "0"
    whole = math.floor(math.log10(abs(v))) + 1 if abs(v) >= 1 else 0
    sig = max(3, whole)
    exp = math.floor(math.log10(abs(v)))
    q = Decimal(1).scaleb(exp - sig + 1)
    d = Decimal(v).quantize(q, rounding=ROUND_HALF_UP)
    text = f"{abs(d):,f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return ("-" if d < 0 else "") + text


def cards(track_file: dict, summary: dict, spaces: dict[str, Path]) -> tuple[list[dict], list[str]]:
    kpis = [k for k in track_file.get("kpis") or [] if k.get("level") in (0, 1)]
    head = (summary.get("headline") or {})
    hk = head.get("kpi") if not head.get("track") else None
    catalogs, series = {}, {}
    for ref in (track_file.get("refs") or {}).get("kpi") or []:
        if not ref.get("catalog"):
            continue
        cat = json.loads(resolve(ref["catalog"], spaces).read_text(encoding="utf-8"))
        catalogs[ref["folder"]] = cat
        series[ref["folder"]] = jsonl(resolve(ref["series"], spaces)) if ref.get("series") else []
    problems, out = [], []
    groups = [None] + sorted({k["group"] for k in kpis if k.get("group")}, key=lambda g: [k.get("group") for k in kpis].index(g))
    for group in groups:
        mine = [k for k in kpis if (k.get("group") or None) == group]
        if not mine:
            continue
        lead = next((k for k in mine if k["id"] == hk), None) or next((k for k in mine if k["level"] == 0), None) or mine[0]
        order = [lead] + [k for k in mine if k is not lead and k["level"] == 0] + [k for k in mine if k is not lead and k["level"] == 1]
        for i, k in enumerate(order):
            cat = catalogs.get(k.get("folder"), {})
            entry = next((c for c in cat.get("kpis") or [] if c.get("id") == k["id"]), {})
            percent = (entry.get("format") or k.get("format")) == "percent"
            latest = k.get("latest") or {}
            v = latest.get("value")
            lower = (k.get("direction") or entry.get("direction")) in ("lower", "min")
            if k.get("lines_by") and v is None:
                continue                                  # a lines KPI: one card per line (the unit test holds those)
            card = {"section": group or "own", "kpi": k["id"], "label": k.get("title") or entry.get("title") or k["id"],
                    "lead": i == 0 and group is None, "measured": isinstance(v, (int, float))}
            if card["measured"]:
                shown = v * 100 if percent else v
                card.update({"value": shown, "text": sig3(float(shown)), "unit": "%" if percent else ("" if k.get("unit") == "count" else k.get("unit") or ""),
                             "runs": latest.get("runs"), "basis": latest.get("status")})
                ch = k.get("change")
                if isinstance(ch, (int, float)):
                    c = ch * 100 if percent else ch
                    card["change"] = c
                    card["change_text"] = sig3(abs(float(c)))
                    card["tone"] = "neutral" if c == 0 else ("good" if (c > 0) != lower else "bad")
                # the independent check: the bundle's latest is the producer's own row
                rows = [p for p in series.get(k.get("folder"), []) if p.get("kpi") == k["id"] and not p.get("slice")
                        and p.get("t") and abs(when(p["t"]) - when(latest["t"])) < 1]
                if not any(p.get("value") == v for p in rows):
                    problems.append(f"{k['id']}: vt state's latest {v} at {latest.get('t')} is not a row of {k.get('folder')}/kpi_series.jsonl")
                card["producer_row"] = bool(rows)
            if card["lead"]:
                marks = cat.get("marks") or {}
                hb = marks.get("hollow_by") or {}
                pts = [p for p in series.get(k.get("folder"), []) if p.get("kpi") == k["id"] and not p.get("slice")
                       and isinstance(p.get("value"), (int, float)) and (p.get("labels") or {}).get("role") != "reference"
                       and (not entry.get("headline_role") or (p.get("labels") or {}).get("role") == entry.get("headline_role"))
                       and (not latest.get("t") or when(p["t"]) <= when(latest["t"]))]
                hollow = [p for p in pts if p.get("status") in HOLLOW_STATUS or (hb and (p.get("labels") or {}).get(hb.get("label")) in (hb.get("values") or []))]
                card["history"] = {"points": len(pts), "hollow": len(hollow)}
            out.append(card)
    return out, problems


def main(argv: list[str]) -> int:
    bundle = Path(argv[0])
    spaces = dict((a.split("=", 1)[0], Path(a.split("=", 1)[1])) for a in argv[1:] if "=" in a and not a.startswith("--"))
    only = next((a.split("=", 1)[1].split(",") for a in argv if a.startswith("--tracks=")), None)
    state = json.loads((bundle / "state.json").read_text(encoding="utf-8"))
    result, problems = {}, []
    for t in state["tracks"]:
        if only and t["id"] not in only:
            continue
        path = bundle / "tracks" / f"{t['id']}.json"
        if not path.exists():
            continue
        doc = json.loads(path.read_text(encoding="utf-8"))
        if not (doc.get("refs") or {}).get("kpi"):
            continue
        c, p = cards(doc, t, spaces)
        if c:
            result[t["id"]] = c
        problems += [f"{t['id']}/{x}" for x in p]
    json.dump({"tracks": result, "problems": problems}, sys.stdout, indent=1)
    sys.stdout.write("\n")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
