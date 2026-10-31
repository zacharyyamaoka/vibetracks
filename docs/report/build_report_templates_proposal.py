#!/usr/bin/env python3
"""Build the report-templates proposal: python3 docs/report/build_report_templates_proposal.py [<taxonomy.json> <labels.json>]

Reads the report census (report-taxonomy.json: 731 top-level reports in 9 types; report-labels.json: one row per
page), by default from the main checkout's reports/media/report-templates-2026-10-27/data/, and the template thumbs
docs/report/capture_report_templates.mjs wrote beside it. Writes reports/media/report-templates-2026-10-27.html with
the kit's own memo template (report_templates/build.py), so the page dogfoods the kit. Every number on the page is
read from the two JSON files. Stdlib only.
"""
from __future__ import annotations

import html
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "report_templates"))
import build as kit  # noqa: E402

MEDIA = Path("/home/bam/vibetracks/reports/media")
NAME = "report-templates-2026-10-27"
SRC = MEDIA / NAME
OUT = MEDIA / f"{NAME}.html"
BABBLE = Path("/home/bam/bam_ws/reports/media/babble-report-general-2026-10-25.html")
DECISIONS_REPORT = MEDIA / "vibetracks-decisions-2026-10-27.html"
esc = html.escape

# Which census types each template covers (the analysis settled this; the variant pick is the Proposal-report
# session's template, header type "compare").
TEMPLATES = [
    {"id": "handoff", "name": "Handoff", "types": ["build", "bug"], "page": SRC / "handoff.html", "thumb": "thumb-handoff.jpg",
     "skeleton": ["Verdict line and where the work lives", "Hero video, muted and looping, with controls", "Run bar: one-line fences with copy and an is-it-up dot",
                  "What changed: before/after stills", "Proof: test output, measured checks", "Root cause (a bug)", "Decision surface, links"],
     "from": "today's Decisions tab report"},
    {"id": "memo", "name": "Decision memo", "types": ["research", "results", "explainer"], "page": SRC / "memo.html", "thumb": "thumb-memo.jpg",
     "skeleton": ["The question, then the verdict", "A first chart on the first screen", "Recommendation", "Criteria, weighted",
                  "Options scored (the kit computes the score)", "Evidence: inline-SVG charts, tables, prior art", "The decision, sources, decision surface"],
     "from": "Wait or switch (claude-hub)"},
    {"id": "compare", "name": "Variant pick", "types": ["variants"], "page": BABBLE, "thumb": "thumb-variants.jpg", "owner": True,
     "skeleton": ["Owned by the Proposal-report session (worktree proposal-report-improvements-1c5275)", "Its comparison page: five general formats on eight past rounds",
                  "Header type compare, same report-meta/1"],
     "from": "the Proposal-report session's own comparison page"},
    {"id": "ledger", "name": "Ledger", "types": ["status", "audit"], "page": SRC / "ledger.html", "thumb": "thumb-ledger.jpg",
     "skeleton": ["Summary counts that filter the rows", "Needs you first: decisions, then hands-on steps", "Findings",
                  "Rows with a state chip: done, left, blocked, failed", "Per-row evidence and a per-row vote", "Copy decisions: the votes as Markdown"],
     "from": "the ClaudeParty request audit"},
]
MEDIA_COLUMNS = ["video", "screenshots", "tables", "charts", "code", "inputs"]
RUN_TOKENS = ("python3 ", "python ", "npm ", "pnpm ", "uv run", "npx ", "/home/bam/.local/bin/open", "http.server", "vt serve", "review_runtime.py")


def pct(x: float, digits: int = 0) -> str:
    return f"{x * 100:.{digits}f}%"


def run_command(path: str) -> str | None:
    """The first one-line run command a report shows, read from the report itself."""
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    text = re.sub(r"data:[^\"')\s]{200,}", "", text)
    for chunk in re.findall(r"<(?:pre|code)[^>]*>(.*?)</(?:pre|code)>", text, flags=re.S):
        for line in html.unescape(re.sub(r"<[^>]+>", "", chunk)).splitlines():
            line = line.strip().lstrip("$ ").strip()
            if 8 < len(line) < 260 and any(t in line for t in RUN_TOKENS):
                return line
    return None


def git_log() -> list[str]:
    out = subprocess.run(["git", "-C", str(REPO), "log", "--reverse", "--format=%h %s", "c237b3b..HEAD"],
                         capture_output=True, text=True, check=True).stdout
    return [line for line in out.splitlines() if line]


def main(argv: list[str]) -> int:
    tax_path = Path(argv[0]) if argv else SRC / "data" / "report-taxonomy.json"
    labels_path = Path(argv[1]) if len(argv) > 1 else SRC / "data" / "report-labels.json"
    tax = json.loads(tax_path.read_text(encoding="utf-8"))
    labels = json.loads(labels_path.read_text(encoding="utf-8"))
    types = {t["id"]: t for t in tax["types"]}
    total = tax["totals"]["top_level"]
    by_path = {r["path"]: r for r in labels}
    cross = tax["crosscut"]

    order = [t for tpl in TEMPLATES for t in tpl["types"]] + [t for t in types if not any(t in tpl["types"] for tpl in TEMPLATES)]
    template_of = {t: tpl for tpl in TEMPLATES for t in tpl["types"]}
    covered = sum(types[t]["count"] for t in template_of) / total
    short = {"build": "Build", "bug": "Bug", "research": "Research", "results": "Results", "explainer": "Explainer",
             "variants": "Variants", "status": "Status", "audit": "Audit", "other": "Other"}
    slot = {t: (k + 1 if t in template_of else 9) for k, t in enumerate(order)}

    # ---- hero: the donut, with its legend grouped by template
    legend = '<div class="figs cols-3" style="gap:6px 18px;margin-top:4px">' + "".join(
        f'<div><b>{esc(tpl["name"])} · {pct(sum(types[t]["count"] for t in tpl["types"]) / total)}</b>'
        + "".join(f'<div class="note"><i style="display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:6px;background:var(--s{slot[t]})"></i>'
                  f'{esc(types[t]["name"])}: {types[t]["count"]} ({pct(types[t]["count"] / total, 1)})</div>' for t in tpl["types"]) + "</div>"
        for tpl in TEMPLATES) + "".join(
        f'<div><b>No template · {pct(types[t]["count"] / total, 1)}</b><div class="note"><i style="display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:6px;background:var(--s9)"></i>'
        f'{esc(types[t]["name"])}: {types[t]["count"]}</div></div>' for t in order if t not in template_of) + "</div>"
    donut = {"kind": "chart", "chart": "donut", "title": f"{total} reports by type (top-level pages, {tax['totals']['date_range'][0]} to {tax['totals']['date_range'][1]}, {tax['totals']['repos']} repos)",
             "items": [{"label": types[t]["name"], "short": short.get(t, t), "value": types[t]["count"], "slot": slot[t]} for t in order],
             "center": {"big": f"{total}", "small": "reports"}, "after": legend}

    # ---- analysis
    first_title = {t: by_path.get(types[t]["exemplars"][0], {}).get("title", Path(types[t]["exemplars"][0]).name) for t in order}
    type_rows = [[f'<i style="display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:6px;background:var(--s{slot[t]})"></i>{esc(types[t]["name"])}',
                  esc(template_of[t]["name"]) if t in template_of else "none", f'{types[t]["count"]}', pct(types[t]["share"], 1),
                  f'{round(types[t]["median_kb"]):,}', esc(types[t]["asks"]),
                  f'{esc(first_title[t])}<div class="note"><code>{esc(types[t]["exemplars"][0].replace("/home/bam/", "~/"))}</code></div>'] for t in order]
    heat = {"kind": "heat", "title": "What each type carries: share of its reports with each kind of media", "columns": MEDIA_COLUMNS,
            "rows": [{"label": types[t]["name"], "values": [types[t]["media"][c] for c in MEDIA_COLUMNS]} for t in order],
            "caption": "Shaded by share. Inputs means a form control a reader can use (a radio, a checkbox, a text box)."}
    months = sorted(tax["monthly"])
    month_label = {m: datetime.strptime(m, "%Y-%m").strftime("%b %Y") for m in months}
    month_label[months[0]] += f' (from {tax["totals"]["date_range"][0][-5:]})'
    month_label[months[-1]] += f' (to {tax["totals"]["date_range"][1][-5:]})'
    monthly = {"kind": "chart", "chart": "stacked", "title": "Reports per month, by type (file date)", "totals": True,
               "x": [month_label[m] for m in months], "x_name": "month",
               "series": [{"name": types[t]["name"], "slot": slot[t], "values": [tax["monthly"][m].get(t, 0) for m in months]} for t in order]}
    crosscut = {"kind": "chart", "chart": "hbar", "title": f"How many of the {total} reports carry each part of the handoff", "fmt": "pct", "max": 1, "value_name": "share of reports",
                "items": [{"label": "A run command", "value": cross["run_cmd"]}, {"label": "A verdict line", "value": cross["verdict"]},
                          {"label": "A decision surface", "value": cross["decision_surface"]},
                          {"label": "The full done / left / needs-you set", "value": cross["decision_surface_full_triad"]},
                          {"label": "A link to a decision record", "value": cross["links_records"]},
                          {"label": "A link to another report", "value": cross["links_reports"]}],
                "caption": f"A run command in the broader sense (any command at all): {pct(cross['run_cmd_broad'])}. Through the open shim, as the handoff rule asks: {pct(cross['run_cmd_via_open_shim'], 1)}."}
    sep, octo = tax["monthly"]["2026-09"]["variants"], tax["monthly"]["2026-10"]["variants"]
    sub = tax["totals"]["subpage_kinds"]
    surprises = (
        '<div class="figs cols-3">'
        f'<div class="card"><b>Reports are islands.</b><p>Only {pct(cross["run_cmd"])} carry a command to run the thing again, '
        f'{pct(cross["links_records"])} link a decision record and {pct(cross["links_reports"])} link another report. Each is read once, in chat, and then lost.</p></div>'
        f'<div class="card"><b>Variant picks tripled.</b><p>{sep} in September, {octo} in October (to the {tax["totals"]["date_range"][1][-2:]}th): ×{octo / sep:.1f}. '
        f'They are now {pct(types["variants"]["share"])} of all reports, so their template matters.</p></div>'
        f'<div class="card"><b>Copies inflate the raw count by {pct(tax["totals"]["pages"] / total - 1)}.</b><p>{tax["totals"]["pages"]:,} HTML files are {total} reports: '
        f'{sub["child"]} child pages, {sub["copy"]} copies and {sub["rebuild"]} rebuilds. A tracker must count reports, not files.</p></div></div>')

    # ---- the templates
    template_sections = []
    for tpl in TEMPLATES:
        share = sum(types[t]["count"] for t in tpl["types"]) / total
        covers = ", ".join(f'{types[t]["name"]} ({types[t]["count"]})' for t in tpl["types"])
        asks = "; ".join(dict.fromkeys(types[t]["asks"] for t in tpl["types"]))
        owner = ' <span class="chip blocked">owned by the Proposal-report session</span>' if tpl.get("owner") else ' <span class="chip done">built here</span>'
        template_sections.append({"part": "evidence", "title": f'{tpl["name"]} · {pct(share)} of reports', "blocks": [
            {"kind": "html", "html": f'<p><b>Covers</b> {esc(covers)}.{owner}</p>'},
            {"kind": "figures", "cols": 1, "items": [{"src": str(SRC / tpl["thumb"]), "href": str(tpl["page"]),
                                                       "caption": (f'The first screen of {tpl["from"]}. Click it for the full page.' if tpl.get("owner") else
                                                                   f'The first screen of the rendered example, made from {tpl["from"]}. Click it for the full page.')}]},
            {"kind": "html", "html": "<p><b>Skeleton</b></p>"},
            {"kind": "list", "ordered": not tpl.get("owner"), "items": [esc(s) for s in tpl["skeleton"]]},
            {"kind": "html", "html": f'<p><b>What the reader is asked to do:</b> {esc(asks)}.</p>'},
        ]})

    # ---- the header
    handoff_meta = json.loads((REPO / "report_templates" / "examples" / "handoff.json").read_text(encoding="utf-8"))["meta"]
    header = json.dumps({"schema": kit.SCHEMA, **{k: handoff_meta[k] for k in ("type", "title", "verdict", "created", "repo", "branch", "where", "track", "author", "run", "asks")},
                         "links": {"decisions": handoff_meta["links"]["decisions"], "reports": [], "commits": handoff_meta["links"]["commits"][:2]}},
                        ensure_ascii=False, indent=1)

    # ---- the To-review mock: the 25 newest reports
    top = [r for r in labels if not r["subpage"]]
    mtime = lambda r: os.stat(r["path"]).st_mtime if os.path.exists(r["path"]) else 0
    recent = sorted(top, key=lambda r: (r["date"] or "", mtime(r)), reverse=True)[:25]
    states = ["To review"] * 25
    for k, r in enumerate(recent):  # illustrative: Vibe Tracks would keep these, never the file
        if k >= 12:
            states[k] = "Picked" if r["type"] == "variants" else "Reviewed"
    tpl_name = lambda t: template_of[t]["name"] if t in template_of else "Other"
    tpl_slot = {"Handoff": 1, "Decision memo": 3, "Variant pick": 6, "Ledger": 7, "Other": 9}
    type_chip = lambda name: (f'<span class="chip" style="background:var(--soft);color:var(--fg);font-weight:500">'
                              f'<i style="display:inline-block;width:8px;height:8px;border-radius:2px;margin-right:6px;background:var(--s{tpl_slot[name]})"></i>{esc(name)}</span>')
    review_chip = {"To review": "left", "Reviewed": "done", "Picked": "done"}
    page_name = lambda p: Path(p).parent.name + "/" if Path(p).name == "index.html" else Path(p).name
    mock_rows = []
    for r, state in zip(recent, states):
        cmd = run_command(r["path"]) if r["has_run_cmd"] else None
        run = (f'<button class="copy" data-copy="{esc(cmd)}" title="{esc(cmd)}">▸ Run</button>' if cmd else '<span class="note">—</span>')
        mock_rows.append(f'<tr><td class="when">{esc(r["date"][5:])}</td><td>{type_chip(tpl_name(r["type"]))}</td>'
                         f'<td>{esc(r["title"])}<div class="note">{esc(page_name(r["path"]))}</div></td><td class="note">{esc(r["repo"])}</td><td>{run}</td>'
                         f'<td><span class="chip {review_chip[state]}">{state}</span></td></tr>')
    to_review = sum(1 for s in states if s == "To review")
    with_cmd = sum(1 for row in mock_rows if "▸ Run" in row)
    mock = (
        '<div class="card" style="padding:0;overflow:hidden">'
        '<div style="display:flex;flex-wrap:wrap;gap:4px 18px;align-items:center;padding:10px 14px;border-bottom:1px solid var(--rule)">'
        '<b style="font-size:15px">Vibe Tracks</b><span class="note">Home / Reports</span>'
        f'<span style="margin-left:auto" class="filters"><button aria-pressed="true">To review · {to_review}</button><button aria-pressed="false">Reviewed</button><button aria-pressed="false">All · {total}</button></span></div>'
        '<div class="tablewrap" style="border:0;border-radius:0;margin:0"><table class="ledger" style="min-width:860px"><thead><tr><th>Date</th><th>Type</th><th>Title</th><th>Repo</th><th>Run</th><th>Review</th></tr></thead>'
        f'<tbody>{"".join(mock_rows)}</tbody></table></div></div>')
    sketch = """<svg viewBox="0 0 680 190" role="img" aria-label="A decision row and the report behind it point at each other">
<rect x="10" y="20" width="290" height="120" rx="10" fill="var(--card)" stroke="var(--rule)"/>
<text class="lab" x="26" y="46" style="font-weight:650">Decisions tab · row</text>
<text x="26" y="70">vibetracks:0014 · proposed · 2026-10-27</text>
<text class="lab" x="26" y="92">The Decisions tab: decision records as rows</text>
<text x="26" y="116">Reports: 1 · Vibe Tracks: the Decisions tab</text>
<rect x="380" y="20" width="290" height="120" rx="10" fill="var(--card)" stroke="var(--rule)"/>
<text class="lab" x="396" y="46" style="font-weight:650">To review · row</text>
<text x="396" y="70">handoff · not merged · To review</text>
<text class="lab" x="396" y="92">Vibe Tracks: the Decisions tab</text>
<text x="396" y="116">links.decisions: ["vibetracks:0014"]</text>
<line class="axis" x1="304" y1="80" x2="374" y2="80" marker-end="url(#arr)" marker-start="url(#arr)"/>
<defs><marker id="arr" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L8,4 L0,8 Z" fill="var(--axis)"/></marker></defs>
<text x="340" y="170" text-anchor="middle">vt state joins them on the report's links.decisions; neither file is edited</text>
</svg>"""

    created = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    verdict = (f"{total} reports in {len(types)} types; 4 templates cover {pct(covered)} of them. Reports today are islands: "
               f"{pct(cross['run_cmd'])} carry a run command and {pct(cross['links_reports'])} link another report.")
    open_cmd = lambda p: f"/home/bam/.local/bin/open {p}"
    payload = {
        "meta": {
            "type": "memo", "title": "Report templates", "verdict": verdict, "created": created, "repo": "vibetracks",
            "branch": "claude/vibetracks-decisions", "where": "not merged", "track": "vibetracks",
            "author": {"agent": "claude-code", "model": "claude-opus-5-5"},
            "run": [{"label": "Handoff example", "kind": "file", "what": "the Decisions tab report, rebuilt with the kit", "cmd": open_cmd(SRC / "handoff.html")},
                    {"label": "Memo example", "kind": "file", "what": "Wait or switch, rebuilt with the kit", "cmd": open_cmd(SRC / "memo.html")},
                    {"label": "Ledger example", "kind": "file", "what": "the request audit, rebuilt with the kit; vote on a few rows and press Copy decisions", "cmd": open_cmd(SRC / "ledger.html")}],
            "asks": [
                {"q": "Approve the three templates here and the Proposal-report session's variant pick as the standard four?",
                 "recommendation": "Yes. Together they cover " + pct(covered) + " of the reports agents wrote since " + tax["totals"]["date_range"][0] + ".",
                 "default": "Proceed: agents start emitting report-meta/1 through the kit."},
                {"q": "Where should the kit live?",
                 "recommendation": "Its own small repo, report-kit, once it is stable: every repo's agents use it, not only Vibe Tracks'.",
                 "default": "It stays in Vibe Tracks' report_templates/ for now."},
                {"q": "Build the real To-review tab next?",
                 "recommendation": "Yes: a data-ui table over report-meta, read by vt state from each track's repo reports/.",
                 "default": "The next lane builds it after this one merges."}],
            "links": {"decisions": ["vibetracks:0014"],
                      "reports": [str(SRC / "handoff.html"), str(SRC / "memo.html"), str(SRC / "ledger.html"), str(BABBLE), str(DECISIONS_REPORT)],
                      "commits": git_log()},
        },
        "subtype": "explainer",
        "sections": [
            {"part": "question", "text": "Zach loses agents' HTML reports in chat. What shapes do they take, and which few templates would let Vibe Tracks keep them until he reviews them?"},
            {"part": "hero", "blocks": [donut]},
            {"part": "recommendation", "blocks": [{"kind": "list", "items": [
                f"<b>Four templates, one header.</b> Handoff, decision memo, variant pick and ledger cover {pct(covered)} of the {total} reports. Each page starts its <code>&lt;head&gt;</code> with a <code>report-meta/1</code> JSON header.",
                "<b>Vibe Tracks tracks reports by that header.</b> It reads them from each track's repo <code>reports/</code>, lists them newest first as To review, and keeps the review state itself, never in the file.",
                "<b>A server report carries its command.</b> <code>run[]</code> holds the one-line command and the URL, so the To-review row has a Run button and the page shows whether it is up.",
                "<b>Reports stay self-contained HTML.</b> The kit inlines its CSS, its script and every image and video; nothing loads from the network."]}]},
            {"part": "evidence", "title": "The 9 types", "blocks": [
                {"kind": "table", "columns": ["Type", "Template", "Reports", "Share", "Median KB", "The reader is asked to", "Example"], "numeric": [2, 3, 4], "rows": type_rows,
                 "caption": f"Every top-level label was reviewed by hand; sub-pages inherit their parent's type. Dates are file dates. Source: report-taxonomy.json, {tax['totals']['pages']:,} pages in {tax['totals']['repos']} repos."}]},
            {"part": "evidence", "title": "What they carry", "blocks": [heat, crosscut]},
            {"part": "evidence", "title": "How it is moving", "blocks": [monthly]},
            {"part": "evidence", "title": "Three surprises", "blocks": [{"kind": "html", "html": surprises}]},
            *template_sections,
            {"part": "evidence", "title": "The report-meta/1 header", "blocks": [
                {"kind": "html", "html": "<p>The first element of every report's <code>&lt;head&gt;</code>, agreed with the Proposal-report session and already emitted by its pages. This is the handoff example's:</p>"},
                {"kind": "code", "text": header},
                {"kind": "list", "items": [
                    "<b>vt state</b> finds <code>reports/**/*.html</code> in each track's repo, reads the first 64 KB of each page, and parses the <code>script#report-meta</code> JSON. A page without one is listed as untyped, with its title and file date.",
                    "<b>type</b> picks the chip, <b>verdict</b> is the row's text, <b>where</b> and <b>branch</b> say where the work lives, <b>run[]</b> gives the Run button and the is-it-up dot, <b>asks[]</b> becomes the row's Needs-you count.",
                    "<b>links.decisions</b> joins the report to decision rows (below), <b>links.reports</b> to other reports.",
                    "<b>No review state in the file.</b> To review, Reviewed and Picked live in Vibe Tracks, keyed by the report's path; the page stays immutable. The full field list is <code>report_templates/SPEC-report-meta.md</code>."]}]},
            {"part": "evidence", "title": "To review, in Vibe Tracks (a mock)", "blocks": [
                {"kind": "html", "html": f"<p>The {len(recent)} newest real reports from the census, in a calm table in Vibe Tracks' own visual language. The Run buttons copy the command each report actually shows ({with_cmd} of {len(recent)} have one). The review states are illustrative.</p>"},
                {"kind": "html", "html": mock},
                {"kind": "html", "html": "<h3>A decision row and the reports behind it</h3><p>Decision 0014 (the Decisions tab) and today's Decisions report point at each other through the report's header:</p>"},
                {"kind": "html", "html": f'<div class="chart">{sketch}</div>'},
                {"kind": "details", "summary": "The real Decisions tab this mock borrows its look from", "blocks": [
                    {"kind": "figures", "cols": 1, "items": [{"src": str(MEDIA / "vibetracks-decisions-2026-10-27" / "table-light.jpg"), "caption": "Vibe Tracks' Decisions tab (lane claude/vibetracks-decisions), newest first."}]}]}]},
            {"part": "sources", "items": [
                {"text": "The report census: every report under each repo's reports/, labelled by rule and reviewed by hand.", "ref": "reports/media/report-templates-2026-10-27/data/report-taxonomy.json"},
                {"text": "One row per page, with its type, date, repo and the cross-cut flags.", "ref": "reports/media/report-templates-2026-10-27/data/report-labels.json"},
                {"text": "The Proposal-report session's comparison page (variant pick).", "ref": str(BABBLE)}]},
            {"part": "surface",
             "done": ["The kit: <code>report_templates/build.py</code>, <code>kit.css</code>, <code>kit.js</code>, three skeletons, a README and the header spec.",
                      "Three real reports rebuilt with it (handoff, memo, ledger), their text and media kept; the links above open them.",
                      "<code>tests/test_report_templates.py</code>: every example builds, the header is first and valid, nothing loads from the network, a missing field is a clear error."],
             "left": ["The To-review tab itself (the third question).",
                      "Agents adopting the kit: the README says how; nothing enforces it yet.",
                      "The variant-pick template, in the Proposal-report session's hands."],
             "not_done": ["No review state in the page, by design: Vibe Tracks keeps it.",
                          "The 731 existing reports were not rewritten; the To-review tab lists a page without a header as untyped.",
                          "No Vibe Tracks code changed in this lane."]},
        ],
    }
    out = kit.write(payload, OUT, REPO)
    print(out, f"{out.stat().st_size / 1e6:.2f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
