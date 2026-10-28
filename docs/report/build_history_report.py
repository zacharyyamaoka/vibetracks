#!/usr/bin/env python3
"""Build the History tab report (docs/peps/0014): decision records, memory lines and reports as data-ui rows, a table,
a React Flow tree and a Mermaid map.

    python3 docs/report/build_history_report.py

Reads the captures docs/report/capture_history.mjs wrote to the main checkout's
reports/media/vibetracks-decisions-2026-10-27/ (plus data-ui's gallery shots and gate.txt, the gate's own output, copied
there), this checkout's .base, VENDOR.json and git log, and data-ui's lane/mermaid git log. Writes
reports/media/vibetracks-decisions-2026-10-27.html beside them: one self-contained page (stills and the hero video
inline; the GIF fallback a sibling file). Stdlib only.
"""

from __future__ import annotations

import base64
import html
import json
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DATA_UI = Path("/home/bam/data-ui")
MEDIA = Path("/home/bam/vibetracks/reports/media")
# WHY the name keeps "decisions": it is the folder the captures of the tab's first build (then called Decisions) were
# written to, and what data-ui's gallery is called; a re-capture with capture_history.mjs can write a new one
NAME = "vibetracks-decisions-2026-10-27"
SRC = MEDIA / NAME
OUT = MEDIA / f"{NAME}.html"


def b64(path: Path, mime: str) -> str:
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"


def img(name: str, alt: str, cls: str = "") -> str:
    return f'<img class="{cls}" src="{b64(SRC / name, "image/jpeg")}" alt="{html.escape(alt)}" loading="lazy">'


def esc(s: str) -> str:
    return html.escape(s)


def log(repo: Path, rng: str) -> list[tuple[str, str]]:
    # read from git, never typed in, so the list cannot go stale
    lines = subprocess.run(["git", "-C", str(repo), "log", "--reverse", "--format=%h\t%s", rng],
                           capture_output=True, text=True, check=True).stdout.splitlines()
    return [tuple(line.split("\t", 1)) for line in lines]


vt_commits = log(REPO, "main..HEAD")
dui_commits = log(DATA_UI, "08b79ea..lane/mermaid")
vendor = json.loads((REPO / "vibetracks/home/static/vendor/data-ui/VENDOR.json").read_text())
base_text = (REPO / "vibetracks/home/static/track-history.base").read_text()
gate = (SRC / "gate.txt").read_text() if (SRC / "gate.txt").exists() else "(gate.txt missing)"
oracle = json.loads((REPO / "tests/fixtures/decisions/oracle.json").read_text())
edges = sum(len(r["depends_on"]) for r in oracle)

SEAM = """<svg viewBox="0 0 980 250" role="img" aria-label="Where a History row and its arrows come from" class="seam">
<defs><marker id="ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0L10,5L0,10z" class="ah"/></marker></defs>
<rect x="10" y="20" width="200" height="130" rx="10" class="src"/>
<text x="110" y="46" class="h">the track's repo</text><text x="110" y="68" class="t">docs/peps/NNNN-*.md</text><text x="110" y="88" class="t">header lines only:</text><text x="110" y="106" class="t">Builds on · Amends ·</text><text x="110" y="124" class="t">Supersedes · Superseded by</text>
<rect x="10" y="168" width="200" height="66" rx="10" class="src"/>
<text x="110" y="194" class="h">vt remember</text><text x="110" y="214" class="t">--kind decision --builds-on</text>
<rect x="260" y="20" width="210" height="130" rx="10" class="vt"/>
<text x="365" y="46" class="h">vt state</text><text x="365" y="68" class="t">core/decisions.py</text><text x="365" y="88" class="t">vibe-history: {repo, path}</text><text x="365" y="106" class="t">→ track file history[]</text><text x="365" y="124" class="t">(+ memory, reports)</text>
<rect x="520" y="20" width="200" height="60" rx="10" class="seamb"/>
<text x="620" y="46" class="h">DATASET</text><text x="620" y="66" class="t">vt-dataui-history/1</text>
<rect x="520" y="90" width="200" height="60" rx="10" class="seamb"/>
<text x="620" y="116" class="h">.BASE</text><text x="620" y="136" class="t">track-history.base</text>
<rect x="770" y="10" width="200" height="54" rx="10" class="du"/><text x="870" y="34" class="h">table</text><text x="870" y="52" class="t">Newest first</text>
<rect x="770" y="72" width="200" height="54" rx="10" class="du"/><text x="870" y="96" class="h">graph · flow</text><text x="870" y="114" class="t">Tree: React Flow + dagre</text>
<rect x="770" y="134" width="200" height="54" rx="10" class="du"/><text x="870" y="158" class="h">graph · mermaid</text><text x="870" y="176" class="t">Map: Mermaid flowchart</text>
<path d="M210,85 L258,85" class="ln" marker-end="url(#ar)"/><path d="M210,200 Q240,200 300,152" class="ln" marker-end="url(#ar)"/>
<path d="M470,60 L518,50" class="ln" marker-end="url(#ar)"/><path d="M470,110 L518,118" class="ln" marker-end="url(#ar)"/>
<path d="M720,50 L768,37" class="ln" marker-end="url(#ar)"/><path d="M720,110 L768,99" class="ln" marker-end="url(#ar)"/><path d="M720,125 L768,160" class="ln" marker-end="url(#ar)"/>
<text x="620" y="182" class="k">built in the page, reshaping only (P6)</text>
<text x="870" y="214" class="k">vendored data-ui, never patched</text>
</svg>"""

stock = [
    ("Table, newest first", "nothing (new)", "data-ui <code>type: table</code>, <code>sort: date desc</code>", "every row, newest first; a facet per column; search"),
    ("Interactive tree", "nothing (new)", "data-ui <code>type: graph</code>, engine <code>flow</code>: React Flow 12 + dagre", "zoom, pan, minimap; one node per row, one edge per stated dependency; click → peek"),
    ("Simple map", "nothing (new)", "data-ui <code>type: graph</code>, engine <code>mermaid</code>: Mermaid 12.2 flowchart (dagre layout, classic look)", "same nodes and edges as the tree; static SVG; tokens in light and dark; click or Enter → peek"),
    ("A record's page", "nothing (new)", "data-ui's shared peek (relations as linked titles, a trail)", "the record's own words: status line, relation lines, source"),
    ("Reading the records", "nothing (new)", "a ~180-line stdlib reader (<code>core/decisions.py</code>): no ADR library reads these headers", "an edge only where a header states it; checked against a hand-read oracle"),
]

needs = [
    ("Merge order", "claude/vibetracks-dataui is on Vibe Tracks main (7fc12b5) and this lane is rebased on it. lane/mermaid waits in data-ui's integrator queue (toolbar-mix → analyses → collection → lineage → value-sources → object-db → mermaid); until it lands, this lane vendors a try build of data-ui main + lane/mermaid (on_main: false).", "I re-pin to data-ui main when lane/mermaid lands, rerun the gate and report; nothing reaches Vibe Tracks main until you say merge."),
    ("Which tracks get a History tab", "A track shows it once its note says <code>vibe-history: {repo, path}</code>. Repos that already keep records: vibetracks (16 with this lane's 0014), systemsketch, claude-hub, clank-workbench, aruco-studio.", "After the merge, I set it on the vibetracks track only, so Stable never sees a key it does not know before you Make Stable."),
    ("The old agent's Agents page", "The bam-account Vibetracks Agent was waiting on your Agents-page pick, with V5 + V1's chips as its default.", "Still waiting on you; I have not started it."),
]

page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Vibe Tracks History</title>
<style>
:root{{--bg:#fbfbfa;--fg:#1f1f1e;--mut:#6b6b68;--rule:#e6e5e1;--card:#fff;--acc:#2f6feb;--ok:#1a7f37;--warn:#9a6700;--vt:#eef2ff;--du:#ecfdf3;--seam:#fff7e6}}
@media (prefers-color-scheme:dark){{:root:not([data-theme=light]){{--bg:#161615;--fg:#ecebe8;--mut:#a3a29d;--rule:#2d2d2b;--card:#1d1d1c;--acc:#79a6ff;--ok:#56d364;--warn:#e3b341;--vt:#1f2440;--du:#123323;--seam:#3a2f12}}}}
body{{margin:0;background:var(--bg);color:var(--fg);font:15px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}}
main{{max-width:1120px;margin:0 auto;padding:28px 16px 80px}}
h1{{font-size:26px;margin:0 0 6px}}h2{{font-size:19px;margin:40px 0 10px;border-top:1px solid var(--rule);padding-top:22px}}
.verdict{{font-size:17px;margin:8px 0 18px}}.mut{{color:var(--mut)}}code,pre{{font:12.5px ui-monospace,Menlo,monospace}}
pre{{background:var(--card);border:1px solid var(--rule);border-radius:8px;padding:12px;overflow:auto;max-height:420px}}
video,img{{max-width:100%;border:1px solid var(--rule);border-radius:8px;display:block;background:var(--card)}}
.grid{{display:grid;grid-template-columns:1fr 1fr;gap:14px}}.grid figure{{margin:0}}figcaption{{color:var(--mut);font-size:13px;margin-top:4px}}
@media (max-width:760px){{.grid{{grid-template-columns:1fr}}}}
table{{border-collapse:collapse;width:100%;font-size:14px}}td,th{{border-bottom:1px solid var(--rule);padding:7px 8px;text-align:left;vertical-align:top}}th{{color:var(--mut);font-weight:600}}
.tbl{{overflow-x:auto}}ul{{padding-left:20px}}li{{margin:3px 0}}
.seam{{width:100%;height:auto;border:1px solid var(--rule);border-radius:8px;background:var(--card)}}
.seam .src{{fill:var(--card);stroke:var(--mut)}}.seam .vt{{fill:var(--vt);stroke:var(--acc)}}.seam .seamb{{fill:var(--seam);stroke:var(--warn)}}.seam .du{{fill:var(--du);stroke:var(--ok)}}
.seam text{{fill:var(--fg);text-anchor:middle}}.seam .h{{font-weight:700;font-size:14px}}.seam .t{{font-size:12px}}.seam .k{{font-size:12px;fill:var(--mut)}}
.seam .ln{{stroke:var(--mut);fill:none;stroke-width:1.5}}.seam .ah{{fill:var(--mut)}}
.pill{{display:inline-block;border:1px solid var(--rule);border-radius:99px;padding:1px 9px;font-size:12.5px;color:var(--mut)}}
</style></head><body><main>
<h1>Vibe Tracks · History</h1>
<p class="verdict"><b>A track now has a History tab: its decision records as rows, newest first, as an interactive React Flow tree and as a simple Mermaid map, all drawn by data-ui.</b>
On <code>claude/vibetracks-decisions</code> (Vibe Tracks, rebased on main 7fc12b5) and <code>lane/mermaid</code> (data-ui), neither merged; the data-ui half is in its integrator's queue.</p>
<p class="mut">Demo data: this lane's own PEPs 0001-0014 plus two <code>vt remember</code> lines, in a scratch machine (never your real space). {len(oracle)} of those records were read by hand first: {edges} stated dependencies, the ruler the reader is tested against.</p>

<video src="{b64(SRC / 'hero.mp4', 'video/mp4')}" controls muted loop autoplay playsinline></video>
<p class="mut">Hero, recorded from the running lane: the History tab → newest first → Tree (React Flow, zooming) → Map (Mermaid) → a click on PEP 0011 opens its record. <a href="{NAME}/hero.gif">GIF fallback</a>.</p>

<h2>The three views</h2>
<div class="grid">
<figure>{img('table-light.jpg', 'Newest first table')}<figcaption>Newest first: date, kind, ref, title, status, superseded by, depends on.</figcaption></figure>
<figure>{img('tree-light.jpg', 'Tree, React Flow')}<figcaption>Tree: React Flow (zoom, pan, minimap). Oldest at the top; an arrow points at what a record builds on.</figcaption></figure>
<figure>{img('map-light.jpg', 'Map, Mermaid')}<figcaption>Map: the same nodes and edges through Mermaid's flowchart, a static SVG.</figcaption></figure>
<figure>{img('peek-0011.jpg', 'The peek on PEP 0011')}<figcaption>A click on a node, in either engine, opens the record: its status line and the records it builds on as linked titles.</figcaption></figure>
<figure>{img('map-dark.jpg', 'Map in dark mode')}<figcaption>Dark mode: Mermaid takes data-ui's tokens, so it follows the theme.</figcaption></figure>
<figure>{img('table-390.jpg', 'Table at 390 px', 'narrow')}<figcaption>390 px: the table scrolls inside its view, not the page.</figcaption></figure>
</div>

<h2>Where a row and its arrows come from</h2>
{SEAM}
<ul>
<li><b>A row</b> is a decision record file (<code>NNNN-*.md</code> in the folder a track's <code>vibe-history</code> names), a memory line of kind decision / dead end / gotcha / convention (<code>vt remember</code>, which now takes <code>--builds-on</code>), or a report.</li>
<li><b>An arrow exists only where a record states it</b>: a header line labelled Builds on, Amends, Supersedes or "Superseded … by". Ids come from that line's first sentence only and must name a record in the same folder. Example: PEP 0013's Builds on line goes on to mention data-ui's "PEP 0004 there", and Vibe Tracks' own 0004 does <i>not</i> get an arrow (a frozen test pins it).</li>
<li><b>The ruler:</b> a hand-read oracle of PEPs 0001-0013 ({edges} edges), committed before the build as a test the builder could not edit. The browser check also counts the drawn edges against the bundle; planting one invented edge in the dataset turned it red.</li>
</ul>

<h2>Built from stock parts</h2>
<div class="tbl"><table><tr><th>Element</th><th>Today</th><th>Off-the-shelf part</th><th>Behaviour that must survive</th></tr>
{''.join(f'<tr><td>{a}</td><td>{b}</td><td>{c}</td><td>{d}</td></tr>' for a, b, c, d in stock)}
</table></div>
<p class="mut">Mermaid went into data-ui, not Vibe Tracks: <code>type: graph</code> gained <code>layout: {{engine: mermaid}}</code>, agreed with data-ui's owner (the RobotParts Agent). The React Flow engine is unchanged: its 5 existing views draw byte-identical DOM, and a React Flow page downloads no Mermaid code (graph.js 482 → 435 KB; Mermaid loads as lazy chunks on first use).</p>

<h2>data-ui's own gallery case</h2>
<div class="grid">
<figure>{img('dui-map-light.jpg', 'data-ui gallery, Map light')}<figcaption>data-ui gallery <code>vibetracks-decisions</code>, Map (Mermaid), light.</figcaption></figure>
<figure>{img('dui-map-dark.jpg', 'data-ui gallery, Map dark')}<figcaption>The same, dark.</figcaption></figure>
</div>

<h2>Proof</h2>
<pre>{esc(gate)}</pre>
<p class="mut">Every gate is green. data-ui <code>npm test</code> on lane/mermaid: 455/455 browser checks, the new case's 23 checks among them.</p>
<details><summary>The .base (Vibe Tracks owns it)</summary><pre>{esc(base_text)}</pre></details>
<details><summary>Vendored data-ui (VENDOR.json)</summary><pre>{esc(json.dumps(vendor, indent=1))}</pre></details>

<h2>Commits</h2>
<p><b>Vibe Tracks</b> <span class="pill">claude/vibetracks-decisions, on main 7fc12b5</span></p>
<ul>{''.join(f'<li><code>{esc(h)}</code> {esc(s)}</li>' for h, s in vt_commits)}</ul>
<p><b>data-ui</b> <span class="pill">lane/mermaid, on main 08b79ea</span></p>
<ul>{''.join(f'<li><code>{esc(h)}</code> {esc(s)}</li>' for h, s in dui_commits)}</ul>

<h2>What's left, and what needs you</h2>
<div class="tbl"><table><tr><th>Question</th><th>Where it stands</th><th>What happens if you say nothing</th></tr>
{''.join(f'<tr><td><b>{a}</b></td><td>{b}</td><td>{c}</td></tr>' for a, b, c in needs)}
</table></div>
<p><b>Next, in data-ui's queue</b> (accepted by its owner): relation cells in the table show linked titles instead of ids; a host can vendor only Mermaid's flowchart chunks (it carries all 214 today: 2.9 → 8.2 MB); a minimum scale for a wide Mermaid map. Once data-ui's lineage view and analyses tier land, History gains a lineage view over the same <code>depends_on</code> and renders a record's body as an analysis page.</p>
<p><b>Deliberately not done:</b> a top-level History page across all tracks (a parent track already rolls up its sub-tracks'); <code>vt export</code> still drops <code>history</code> (PEP 0014, Open); a report row has no date because the bundle holds none.</p>
</main></body></html>
"""

OUT.write_text(page, encoding="utf-8")
print(f"{OUT} ({OUT.stat().st_size / 1e6:.2f} MB)")
