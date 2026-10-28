"""PEP 0014's report: the Overview as a landing page, one page Zach reads in a minute.

    python3 docs/report/build_overview_landing_report.py --shots <captures dir> --out <report dir> --head <sha> \
        [--gates <gates.json>] [--extra <dir of files copied as-is>]

<captures dir> holds before/ (Preview, main's code) and after/ (the lane's vt serve over a scratch copy of the real
spaces): the hero video (hero.mp4, hero.gif), each variant at 1440 and 390 px, the README and the drill-in before and
after, the proposal banner. The page links its media beside it (never data: URIs), so it stays small; the media are
real data and the folder lives in the main checkout's gitignored reports/media/, never in git. Nothing here holds a
real figure: the words are the lane's, the numbers are in the captures.
"""

from __future__ import annotations

import argparse
import html
import json
import shutil
from pathlib import Path

VARIANTS = [("rows", "V1 · Hero, then grouped rows", "the default: the hero across, then every group as rows that fold"),
            ("cards", "V2 · Cards by group", "a panel per group, its KPIs as data-ui cards, two groups to a row"),
            ("split", "V3 · Headline left, rows right", "the hero in 3-8 of 12 columns, the rows beside it; the boundary drags")]


def esc(text: str) -> str:
    return html.escape(str(text), quote=True)


def fig(src: str, caption: str, full: str | None = None, cls: str = "") -> str:
    img = f'<img src="{esc(src)}" alt="{esc(caption)}" loading="lazy">'
    link = f'<a href="{esc(full or src)}" target="_blank" rel="noopener">{img}</a>'
    return f'<figure class="{cls}">{link}<figcaption>{caption}</figcaption></figure>'


def build(shots: Path, out: Path, head: str, gates: dict, extra: Path | None) -> Path:
    media = out / "media"
    media.mkdir(parents=True, exist_ok=True)
    for sub in ("after", "before"):
        for f in sorted((shots / sub).glob("*")):
            if f.is_file() and f.suffix in (".png", ".mp4", ".gif"):
                shutil.copy2(f, media / f"{sub}-{f.name}")
    if extra and extra.is_dir():
        for f in sorted(extra.glob("*")):
            if f.is_file():
                shutil.copy2(f, out / f.name)
    m = lambda name: f"media/{name}"  # noqa: E731

    variants = "".join(
        f'<div class="var"><h3>{esc(title)}</h3><p class="faint">{esc(what)}</p>'
        + fig(m(f"after-dash-claudeparty-{key}.png"), "ClaudeParty · the KPIs at 1440 px (click: the whole page)", m(f"after-claudeparty-{key}-1440.png"))
        + fig(m(f"after-dash-data-ui-{key}.png"), "data-ui · no layout yet: the classic order (click: the whole page)", m(f"after-data-ui-{key}-1440.png"))
        + '<div class="phones">'
        + fig(m(f"after-claudeparty-{key}-390-fold.png"), "ClaudeParty · 390 px", m(f"after-claudeparty-{key}-390.png"), "phone")
        + fig(m(f"after-data-ui-{key}-390-fold.png"), "data-ui · 390 px", m(f"after-data-ui-{key}-390.png"), "phone")
        + "</div></div>" for key, title, what in VARIANTS)

    gate_rows = "".join(f"<tr><td>{esc(k)}</td><td>{esc(v)}</td></tr>" for k, v in gates.items())
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Overview landing</title>
<style>
:root {{ --bg: #fbfaf8; --fg: #1f1e1d; --muted: #6b6862; --line: #e5e2dc; --card: #fff; --accent: #2a6fdb; --good: #1d7a46; --warn: #a15c00; }}
@media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) {{ --bg: #1d1c1a; --fg: #ecebe8; --muted: #a29f98; --line: #3a3835; --card: #262522; --accent: #7aa7ff; --good: #5cc58b; --warn: #e3a14b; }} }}
:root[data-theme="dark"] {{ --bg: #1d1c1a; --fg: #ecebe8; --muted: #a29f98; --line: #3a3835; --card: #262522; --accent: #7aa7ff; --good: #5cc58b; --warn: #e3a14b; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: var(--bg); color: var(--fg); font: 15px/1.55 system-ui, -apple-system, "Segoe UI", sans-serif; }}
main {{ max-width: 1240px; margin: 0 auto; padding: 28px 16px 80px; }}
h1 {{ font-size: 26px; letter-spacing: -0.01em; margin: 0 0 6px; }}
h2 {{ font-size: 19px; margin: 40px 0 10px; padding-top: 10px; border-top: 1px solid var(--line); }}
h3 {{ font-size: 15px; margin: 10px 0 2px; }}
p, li {{ max-width: 84ch; }}
.faint {{ color: var(--muted); }}
.verdict {{ font-size: 17px; margin: 8px 0 18px; }}
video, img {{ max-width: 100%; height: auto; display: block; border-radius: 10px; border: 1px solid var(--line); background: var(--card); }}
figure {{ margin: 0 0 14px; }}
figcaption {{ font-size: 12.5px; color: var(--muted); margin-top: 4px; }}
.grid3 {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px; align-items: start; }}
.grid2 {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; align-items: start; }}
.phones {{ display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }}
.phone img {{ max-height: 420px; width: auto; object-fit: cover; object-position: top; }}
@media (max-width: 900px) {{ .grid3, .grid2 {{ grid-template-columns: minmax(0, 1fr); }} }}
code, pre {{ font: 12.5px/1.45 ui-monospace, Menlo, monospace; }}
pre {{ background: var(--card); border: 1px solid var(--line); border-radius: 8px; padding: 10px 12px; overflow-x: auto; }}
table {{ border-collapse: collapse; font-size: 13.5px; }} td, th {{ border-bottom: 1px solid var(--line); padding: 5px 10px 5px 0; text-align: left; vertical-align: top; }}
.tag {{ display: inline-block; font-size: 12px; padding: 1px 8px; border-radius: 999px; border: 1px solid var(--line); color: var(--muted); }}
.ok {{ color: var(--good); }} .warn {{ color: var(--warn); }}
</style></head>
<body><main>
<h1>The Overview is a landing page</h1>
<p class="verdict"><b>ClaudeParty's Overview now leads with blocked agent minutes, then its KPIs in your four areas as rows that fold; rows drag to reorder; the drill-in shows one KPI.</b> It's on branch <code>claude/vibetracks-overview-landing</code> at <code>{esc(head)}</code>, not merged. The layout itself is an agent's proposal, filed after merge (§ClaudeParty).</p>

<h2 id="video">Open ClaudeParty → blocked minutes on top → drag a row → the drill-in</h2>
<video src="{m('after-hero.mp4')}" autoplay muted loop playsinline controls poster="{m('after-claudeparty-rows-1440-fold.png')}"></video>
<p class="faint">Real data: the lane's <code>vt serve --no-tick</code> over a scratch copy of the real spaces, with the proposed layout applied as an accept would. The drag says "Saving…": with no tick nothing applies it (on your machine the writer host does, within a tick). <a href="{m('after-hero.gif')}">GIF</a></p>

<h2 id="variants">Three layouts over the same data (pick one; V1 is the default)</h2>
<p>The bottom-right <b>Prototype · Overview</b> drop-down switches them live and remembers the choice in this browser.</p>
<div class="grid3">{variants}</div>

<h2 id="before-after">Before and after</h2>
<h3>The Overview's first screen</h3>
<div class="grid2">{fig(m('before-before-overview-fold-1440.png'), 'Before (Preview, main): the README first, then 60 tiles', m('before-before-overview-1440.png'))}{fig(m('after-claudeparty-rows-1440-fold.png'), 'After (V1): what it is, where it stands, the #1 KPI large, the areas', m('after-claudeparty-rows-1440.png'))}</div>
<h3>The README</h3>
<div class="grid2">{fig(m('before-before-readme-1440.png'), 'Before: dense paragraphs, cut at 12 lines')}{fig(m('after-after-readme.png'), 'After: a section per KPI area, each folded after its first paragraph; your quotes kept word for word')}</div>
{fig(m('after-after-readme-open.png'), 'A section opened ("Show more")')}
<h3>The drill-in</h3>
<div class="grid2">{fig(m('before-before-drill-1440.png'), 'Before: blocked minutes with every other KPI\'s chart stacked under it')}{fig(m('after-after-drill-1.png'), 'After: blocked minutes alone; "Compare with…" adds one on demand')}</div>
<div class="grid2">{fig(m('after-after-drill-2.png'), 'Its siblings beside it, then agent hours per day against blocked minutes (the view you liked)')}{fig(m('after-after-drill-3.png'), 'The KPIs its producer reports under it')}</div>

<h2 id="proposal">An agent's layout is a proposal</h2>
<div class="grid2">{fig(m('after-proposal-1.png'), 'Before you accept: the note\'s order (here the classic one), the proposal above it')}{fig(m('after-proposal-2.png'), 'Preview: its groups drawn, nothing changed until Accept')}</div>

<h2 id="claudeparty">ClaudeParty</h2>
<ul>
<li><b>Seed layout</b> (<a href="claudeparty-layout.yaml">claudeparty-layout.yaml</a>): Blocked agents (blocked agent minutes, the hero; unknown minutes; session rate limits per day), Output (accounts managed; usage left at the end of the week; account similarity), Performance (live actions as you use them; the command palette's sandbox benchmark), Cross platform (native parity per platform; main green; checks passing). 18 entries; 128 other KPIs fold into Other.</li>
<li><b>Not measured yet</b>, for claude-hub's producer: <code>session_rate_limits</code> (per day, lower is better), <code>accounts_managed</code>, <code>usage_left_end_of_week</code> (per account and overall, target 0). <code>unknown_minutes</code> is already measured (blocked-agents' level-1 KPI), so it shows its number.</li>
<li><b>README</b> rewritten in your track note: a one-paragraph what, a section per area, short bullets, your ten quotes word for word (checked against your note, the vault and the producer's catalog before writing). The old body: <a href="claudeparty.md.before-2026-10-27">claudeparty.md.before-2026-10-27</a>.</li>
<li><b>File the layout after merge</b> (main's vt serve, which ingests the spool, would set an unknown key's record aside today):
<pre>vt set claudeparty vibe-kpi-layout @/home/bam/vibetracks/reports/media/vibetracks-overview-landing-2026-10-27/claudeparty-layout.yaml</pre></li>
</ul>

<h2 id="proof">Proof</h2>
<table><tbody>{gate_rows}</tbody></table>

<h2 id="decisions">Decisions, and what needs you</h2>
<ul>
<li><b>Which layout?</b> Recommended V1 (scans fastest, keeps every area on one column). Default if you say nothing: V1 stays, and the drop-down goes at merge with V2 and V3.</li>
<li><b>Make blocked agent minutes the Home's headline too?</b> The Overview's hero is now blocked minutes, while <code>vibe-headline</code> still names native parity (Linux), so the Home row shows parity. Recommended: yes. Default: unchanged until you say so.</li>
<li><b>Account similarity sits in Output</b> (your areas don't name it): drag it elsewhere if it belongs under another area.</li>
<li>A row's numbers use data-ui's formatting (minutes as "1,100 min"); the drill-in keeps the classic "18.3 h" (gap G-5).</li>
</ul>

<h2 id="not-done">Deliberately not done</h2>
<ul>
<li>Not merged, and the layout proposal not filed: both wait for the merge (the running vt serve is main's code).</li>
<li>The README and the parts with verbs (destination, gates, memory) follow the dashboard rather than being dashboard panels: data-ui's text panel has no images or verbs (gap G-19).</li>
<li>Usage per account over the week (the 5-hour and weekly bars) is not in any producer folder, so the drill-in's usage view uses agent hours per day (vt state's) against blocked minutes.</li>
</ul>
</main></body></html>
"""
    (out / "index.html").write_text(page, encoding="utf-8")
    return out / "index.html"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--shots", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--head", required=True)
    parser.add_argument("--gates", type=Path)
    parser.add_argument("--extra", type=Path)
    args = parser.parse_args()
    gates = json.loads(args.gates.read_text(encoding="utf-8")) if args.gates else {}
    print(build(args.shots, args.out, args.head, gates, args.extra))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
