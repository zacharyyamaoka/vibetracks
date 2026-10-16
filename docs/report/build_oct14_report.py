"""Build the Oct 14 review report: runs in, KPIs out (PEP 0005/0006) — one self-contained HTML page.

    python3 docs/report/build_oct14_report.py --assets <capture dir> --out <report.html>

The captures (screenshots, the hero video) are real BAM data, so they never enter this public repo: they are read from
--assets and inlined into a page written to the main checkout's gitignored reports/media/. This script holds only the
words and the layout.
"""

from __future__ import annotations

import argparse
import base64
import html
import subprocess
import tempfile
from pathlib import Path

# (key, path under --assets, caption). JPEG-recompressed and inlined in this order of first use.
SHOTS = {
    "overview": ("take6/rec/dark-02-grasping-overview.png", "The grasping track on real data: tabs, the README its loop maintains, then the KPIs."),
    "kpihead": ("take6/rec/dark-03-kpi-head.png", "The KPI head: SPPM is L0, its drivers beside it, each computed from runs."),
    "peek": ("take6/rec/dark-04-peek.png", "Click the chart: the side peek. Stacked panels share one x axis, champion events run along the top, the formula and 'computed from N runs' sit under the number."),
    "chart": ("shots/grasping-final-chart.png", "Real grasping panels after the K2 fixes: the slow oracle is an edge label, not a fake ceiling; a static line marks one robot at the declared cycle; a run strip shows every run."),
    "strip": ("shots/grasping-strip-brushed.png", "Drag across the run strip: the runs in that window, without inventing KPI points."),
    "runs": ("take6/rec/dark-05-point-runs.png", "Click a point: its value, CI, status, commit and model, and exactly the runs behind it (its run_ids)."),
    "items": ("take6/rec/dark-06-run-items.png", "Click a run: its facets, its metrics and the real GraspNet frames of its episodes. The breadcrumb records every level."),
    "lightbox": ("take6/rec/dark-07-lightbox.png", "Click a frame: the lightbox (RGB + depth), with zoom, arrows and the episode caption."),
    "moving": ("take6/rec/dark-08-moving-slice.png", "'Moving slices': the environments whose SPPM moved in the window, ranked by relative change; one click slices by it."),
    "ruckig": ("lane-k/shots/i_ruckig_peek_dark.png", "The same chart on bam_ruckig's real history.jsonl: your 'How we got here' pattern, generic now."),
    "synthetic_peek": ("lane-k/shots/b_peek_1440_light.png", "Light theme, synthetic fixture: bench-version separators, three lanes as marker shapes, gate and target lines, the oracle as a real ceiling."),
    "phone": ("lane-k/shots/b_peek_390_light.png", "At 390 px the peek takes the whole screen."),
    "nested": ("shots/nested-home-1440.png", "Nested tracks on a synthetic workspace: any depth, a Storybook-style tree, a parent with nothing of its own renders as a folder (Golf)."),
    "pips": ("shots/side-1440-dark.png", "A dot is always the track's own state; a worse sub-track shows as a small pip, so a parent is never painted with a state it isn't in."),
    "results": ("take6/rec/dark-09-results.png", "The Results tab: every real run pivoted on FINOS Perspective, families collapsed, rung order, sort by any column, expand to full screen."),
    "pivot_max": ("shots/pivot-maximized-dark.png", "Maximized (synthetic): frozen headers and row labels, Perspective's own field sidebar, sorted highest-first."),
    "card": ("shots/tabs/real-card-1440-dark.png", "A real model card (M2.hill): title, picture, summary and facts from the grasp session's catalog; 'Open page' opens its interactive page."),
    "page": ("shots/tabs/real-peek-page-1440-dark.png", "M2.hill's interactive model page in the side peek, sandboxed (scripts run; no access to the page or storage)."),
    "card_env": ("take6/rec/dark-10-card.png", "Hover a column header: the environment's card (picture, summary, facts) — Fusion 360's pattern. Pivot cells now read compactly; the exact value is in each cell's hover."),
    "page_env": ("take6/rec/dark-11-model-page.png", "'Open page': the environment gallery in the side peek, scrolled to that environment."),
    "custom_tab": ("shots/tabs/synthetic-custom-1440-dark.png", "A per-track custom tab: the note declares an HTML file; it runs sandboxed."),
    "media_grid": ("shots/1440x900-dark-grid.png", "The media viewer (synthetic): equal tiles, video, broken files say so, '+N more'."),
    "sb_before": ("sb/manager.png", "Storybook before: the onboarding checklist, no controls on any story, page dumps of fixture data."),
    "sb_spark_before": ("sb/home-primitives--sparkline.png", "Before: the Sparkline 'primitive' as raw fragments on a black page."),
    "sb_intro": ("final/introduction-dark.png", "After: a design-system catalogue on IBM Carbon's structure — Foundations, Components, Patterns, Pages."),
    "sb_spark": ("final/sparkline-docs-dark.png", "After: the Sparkline docs page — description, a framed and labelled specimen, a props table with live controls."),
    "sb_color": ("final/color-light.png", "After: Foundations/Color reads every token live, in both themes."),
}

ASKS = [
    ("done", "SPPM as the one headline; success rate and computation time under it; slice it any way",
     "The grasping session rebuilt grasp_bench's KPIs (contract v5.2, its PEP 0003). Vibe Tracks renders them through one generic path: L0 tile, L1 drivers, and 'Slice by' any facet, recomputed from run sums.", ["kpihead", "moving"]),
    ("done", "A progress view like EVO and the trajectory agent's 'How we got here'",
     "One chart component on stock ECharts draws every KPI panel the ruckig way: a mark per point, lanes as shapes, hollow for estimates, latest in blue, gates dashed, events along the top. It renders ruckig's real history unchanged.", ["ruckig", "chart"]),
    ("done", "Click the KPI chart: larger, change the time window, see the runs and items behind each point",
     "A Notion-style side peek with an expand button and a breadcrumb for every level: KPI › point › run › item › frame. 7 d / 30 d / All plus drag-to-zoom; the run strip shows every run.", ["peek", "runs", "items", "lightbox", "strip"]),
    ("done", "Computed, measured, calculated — not entered. Gates set the bounds, KPIs are what to optimise",
     "PEP 0005 binds the meaning now: the unit of iteration is a run; KPIs are declared once with a formula and computed from additive run sums; gates are pass/fail reference lines; nothing on the chart is typed in.", ["peek"]),
    ("done", "Images and videos first-class (3D later)",
     "A viewer registry by media kind: image (grid, lightbox, zoom), video, unknown → link; '3d' is reserved, not stubbed.", ["media_grid", "lightbox"]),
    ("done", "Tracks inside tracks — and maybe folders?",
     "vibe-parent at any depth. No folder concept: a parent with nothing of its own renders as a folder. bam_ruckig is the first real sub-track, under Sim to Real.", ["nested", "pips"]),
    ("done", "A couple of standard tabs, plus custom HTML per track",
     "Overview · Results · Activity · Agents · Auditor, then the note's own tabs, sandboxed.", ["custom_tab"]),
    ("done", "A README on the Overview for the qualitative story",
     "vibe-readme renders on top (stock marked + DOMPurify), collapsed so the KPIs stay above the fold. Grasping's is written by its own loop.", ["overview"]),
    ("done", "The oracle as the upper bound",
     "Drawn as a ceiling only where it is one (success rate, bench score). On SPPM and compute time the oracle is slow, so it shows as an edge label instead of a ceiling it isn't.", ["chart"]),
    ("done", "A pivot with roll-ups, selective expand, sort, speed — without reinventing the wheel; full screen like Google Docs",
     "FINOS Perspective (stock, Apache-2.0): families collapse to one row, expand selectively, sort by any column, rung order by default, maximize and true full screen. Cold start 0.2–0.7 s.", ["results", "pivot_max"]),
    ("done", "Richer hover cards (Fusion 360) and a Bret-Victor-style model page",
     "Cards from the grasp session's model and environment catalogs; 'Open page' opens its interactive page in the peek, sandboxed.", ["card_env", "page_env", "card", "page"]),
    ("partial", "Storybook 'done by an amateur' — do real component-based design",
     "S1 rebuilt the catalogue (Carbon structure, stock doc blocks, controls on every story, branding). S2 — turning the page's private parts into props-driven components — is still running.", ["sb_before", "sb_intro", "sb_spark"]),
    ("partial", "Integrate the grasp bench's custom viewer",
     "KPIs, runs, items, frames, the pivot and the cards now live in Vibe Tracks. The why-it-failed panel and the 3-D inspector stay in grasp-bench serve, reached by deep links from each run and item.", []),
]

STOCK = [
    ("Progress chart panels, zoom, marks", "hand-drawn SVG in the ruckig report", "Apache ECharts 6.1.0 (Apache-2.0), vendored", "shape by lane, hollow estimates, latest in blue, dashed gates, edge labels, log scale, zoom kept across polls"),
    ("Pivot engine and grid", "hand-rolled HTML table in grasp-bench serve", "Perspective 5.6.0 (@perspective-dev, Apache-2.0), WASM, vendored", "cell = Σnum/Σden, rung order, roll-ups, sort by value, frozen headers, '—' never 0"),
    ("README rendering", "none", "marked 18.1.1 (MIT) + DOMPurify 3.4.17 (Apache-2.0/MPL-2.0)", "GFM tables and code; scripts and javascript: links stripped"),
    ("Lightbox modal, focus, Esc", "none", "native <dialog>.showModal()", "page behind inert; focus returns to the tile"),
    ("Side peek", "none", "Notion's side peek (pattern, no library)", "back pops one level; refresh restores; expand to full"),
    ("Storybook structure", "page dumps, no controls", "Storybook 10.6 + @storybook/addon-docs; IBM Carbon's layer structure", "play tests and axe at error stay the gate"),
]


def jpeg_data_uri(path: Path, width: int = 1280) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "x.jpg"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(path), "-vf", f"scale='min({width},iw)':-2", "-q:v", "6",
                        str(out)], check=True)
        return "data:image/jpeg;base64," + base64.b64encode(out.read_bytes()).decode()


def figure(key: str, uris: dict[str, str]) -> str:
    path, caption = SHOTS[key]
    return (f'<figure><img loading="lazy" src="{uris[key]}" alt="{html.escape(caption)}">'
            f"<figcaption>{html.escape(caption)}</figcaption></figure>")


DIAGRAM = """<svg viewBox="0 0 960 300" role="img" aria-label="Runs in, KPIs out: producers write vt-kpi files; Vibe Tracks computes and renders" class="dia">
 <defs><marker id="ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="currentColor"/></marker></defs>
 <g font-size="13" fill="currentColor">
  <text x="20" y="28" class="h">Producers (bind technology late)</text>
  <rect x="20" y="44" width="230" height="56" rx="8" class="box"/><text x="34" y="68">grasp_bench (grasping loop)</text><text x="34" y="88" class="m">writes OUT/kpi/ · contract v5.2</text>
  <rect x="20" y="116" width="230" height="56" rx="8" class="box"/><text x="34" y="140">bam_ruckig history.jsonl</text><text x="34" y="160" class="m">read by the ruckig-history importer</text>
  <rect x="20" y="188" width="230" height="56" rx="8" class="box dash"/><text x="34" y="212">any next track</text><text x="34" y="232" class="m">one vibe-kpi: line in its note</text>
  <text x="330" y="28" class="h">The contract, vt-kpi/1 (bind meaning early)</text>
  <rect x="330" y="44" width="290" height="40" rx="8" class="box"/><text x="344" y="69">kpi_catalog.json — KPIs, formula, gates</text>
  <rect x="330" y="94" width="290" height="40" rx="8" class="box"/><text x="344" y="119">kpi_series.jsonl — a KPI at a moment</text>
  <rect x="330" y="144" width="290" height="40" rx="8" class="box acc"/><text x="344" y="169">runs_table.jsonl — the unit of iteration</text>
  <rect x="330" y="194" width="290" height="40" rx="8" class="box"/><text x="344" y="219">items + media — episodes, frames</text>
  <text x="344" y="262" class="m">gates bound the design space · KPIs are optimised</text>
  <text x="700" y="28" class="h">Vibe Tracks (computes, renders)</text>
  <rect x="700" y="44" width="240" height="40" rx="8" class="box"/><text x="714" y="69">KPI head: L0 + L1 tiles</text>
  <rect x="700" y="94" width="240" height="40" rx="8" class="box"/><text x="714" y="119">progress chart + run strip</text>
  <rect x="700" y="144" width="240" height="40" rx="8" class="box"/><text x="714" y="169">side peek: point › run › item</text>
  <rect x="700" y="194" width="240" height="40" rx="8" class="box"/><text x="714" y="219">Results pivot + hover cards</text>
  <line x1="252" y1="72" x2="326" y2="110" class="ln" marker-end="url(#ar)"/><line x1="252" y1="144" x2="326" y2="140" class="ln" marker-end="url(#ar)"/>
  <line x1="252" y1="216" x2="326" y2="190" class="ln dash" marker-end="url(#ar)"/>
  <line x1="622" y1="64" x2="696" y2="64" class="ln" marker-end="url(#ar)"/><line x1="622" y1="114" x2="696" y2="114" class="ln" marker-end="url(#ar)"/>
  <line x1="622" y1="164" x2="696" y2="164" class="ln" marker-end="url(#ar)"/><line x1="622" y1="214" x2="696" y2="214" class="ln" marker-end="url(#ar)"/>
 </g></svg>"""

CSS = """
:root{--bg:#fcfcfb;--fg:#1f1e1c;--mut:#6b6862;--line:#e6e3dd;--card:#fff;--acc:#2f6fd8;--ok:#2e7d32;--warn:#a86200;--chip:#f1efea}
@media (prefers-color-scheme: dark){:root:not([data-theme="light"]){--bg:#0f0f0e;--fg:#ecebe7;--mut:#a29f97;--line:#2a2927;--card:#181817;--acc:#6aa2ff;--ok:#7cc47f;--warn:#e0a24a;--chip:#232220}}
:root[data-theme="dark"]{--bg:#0f0f0e;--fg:#ecebe7;--mut:#a29f97;--line:#2a2927;--card:#181817;--acc:#6aa2ff;--ok:#7cc47f;--warn:#e0a24a;--chip:#232220}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1180px;margin:0 auto;padding:28px 16px 80px}h1{font-size:26px;margin:0 0 6px}h2{font-size:19px;margin:42px 0 10px;padding-top:8px;border-top:1px solid var(--line)}
h3{font-size:15px;margin:22px 0 6px}.lede{font-size:16px}.mut{color:var(--mut)}code{font-size:13px;background:var(--chip);padding:1px 5px;border-radius:4px}
video,img{max-width:100%;border-radius:8px;border:1px solid var(--line);display:block}figure{margin:12px 0}figcaption{color:var(--mut);font-size:13px;margin-top:6px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(340px,1fr));gap:14px}.ask{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin:12px 0}
.chip{display:inline-block;font-size:12px;padding:1px 8px;border-radius:999px;margin-right:8px;background:var(--chip)}.chip.done{color:var(--ok)}.chip.partial{color:var(--warn)}
table{border-collapse:collapse;width:100%;font-size:14px}th,td{border-bottom:1px solid var(--line);padding:7px 8px;text-align:left;vertical-align:top}th{color:var(--mut);font-weight:600}
.tw{overflow-x:auto}.dia{width:100%;height:auto;color:var(--fg)}.dia .box{fill:var(--card);stroke:var(--line)}.dia .acc{stroke:var(--acc);stroke-width:2}.dia .dash{stroke-dasharray:5 4}
.dia .ln{stroke:var(--mut);stroke-width:1.3}.dia .h{font-weight:700}.dia .m{fill:var(--mut);font-size:12px}ul{padding-left:20px}li{margin:4px 0}a{color:var(--acc)}
.q{background:var(--card);border:1px solid var(--line);border-left:3px solid var(--acc);border-radius:8px;padding:10px 14px;margin:10px 0}
"""


def build(assets: Path, out: Path, sections: dict[str, str]) -> None:
    uris = {key: jpeg_data_uri(assets / path) for key, (path, _) in SHOTS.items()}
    video = "data:video/mp4;base64," + base64.b64encode((assets / "hero/hero.mp4").read_bytes()).decode()
    poster = uris["peek"]
    asks = []
    for state, ask, answer, shots in ASKS:
        figs = "".join(figure(k, uris) for k in shots)
        asks.append(f'<div class="ask"><div><span class="chip {state}">{"done" if state == "done" else "partly"}</span>'
                    f'<strong>{html.escape(ask)}</strong></div><p>{html.escape(answer)}</p>'
                    f'{"<div class=grid>" + figs + "</div>" if figs else ""}</div>')
    stock = "".join(f"<tr><td>{html.escape(a)}</td><td>{html.escape(b)}</td><td>{html.escape(c)}</td><td>{html.escape(d)}</td></tr>"
                    for a, b, c, d in STOCK)
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Runs In, KPIs Out</title><style>{CSS}</style></head><body><main>
<h1>Runs in, KPIs out</h1>
<p class="lede">{sections['verdict']}</p>
<video controls muted loop playsinline autoplay poster="{poster}" src="{video}">Your browser can't play this video; the GIF beside this report shows the same flow.</video>
<p class="mut">{sections['hero']}</p>
<h2>What you asked, and where it stands</h2>{''.join(asks)}
<h2>How it works</h2>{sections['how']}{DIAGRAM}
<div class="grid">{figure('synthetic_peek', uris)}{figure('phone', uris)}</div>
<div class="grid">{figure('sb_spark_before', uris)}{figure('sb_color', uris)}</div>
<h2>Stock parts, not hand-rolled</h2><div class="tw"><table><tr><th>Element</th><th>Before</th><th>Off-the-shelf part</th><th>Behaviour that must survive</th></tr>{stock}</table></div>
<h2>Your two questions</h2>{sections['questions']}
<h2>Decision surface</h2>{sections['decisions']}
<h2>Lanes and commits</h2>{sections['lanes']}
</main></body></html>"""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--sections", type=Path, required=True, help="a JSON file of the dated prose sections")
    args = parser.parse_args()
    import json
    build(args.assets, args.out, json.loads(args.sections.read_text()))
    print(f"{args.out} {args.out.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
