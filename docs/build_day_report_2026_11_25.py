"""Build the Nov 25 2026 Vibe Tracks day report: one self-contained page over what landed and what it measured.

    python3 docs/build_day_report_2026_11_25.py --data <dir with boxes.json, ab.json> --media <dir with hero.webm, *.png>

Writes reports/media/vibetracks-day-2026-11-25.html (media inlined, so it is in the gitignored reports/media/).
WHY one page over the day: Zach asked for the speed KPI, folding, search, BAM/Personal sections, box discovery, the
21 new boxes and /vibetrack across one day; one page answers "what is now true" without opening eight lanes' reports.
"""

from __future__ import annotations

import argparse
import base64
import html
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "reports" / "media" / "vibetracks-day-2026-11-25.html"


def data_uri(path: Path, kind: str) -> str:
    return f"data:{kind};base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def esc(text: object) -> str:
    return html.escape("" if text is None else str(text))


def value_of(row: dict) -> str:
    v = row.get("value")
    if v is None:
        return '<span class="un">unmeasured</span>'
    if isinstance(v, float):
        v = round(v, 3)
    return f"{esc(v)} <span class=\"u\">{esc(row.get('unit') or '')}</span>"


def speed_chart(points: list[tuple[str, float, str]]) -> str:
    """A horizontal bar chart (inline SVG) of open_ms per version, the 400 ms line marked."""

    top = max(v for _, v, _ in points) * 1.1
    w, bar, gap, left = 720, 26, 12, 300
    h = len(points) * (bar + gap) + 40
    x = lambda v: left + (w - left - 20) * v / top  # noqa: E731
    out = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="open_ms by version">']
    line = x(400)
    out.append(f'<line x1="{line:.0f}" y1="8" x2="{line:.0f}" y2="{h - 20}" class="lim"/>'
               f'<text x="{line + 4:.0f}" y="{h - 6}" class="lt">400 ms (S1.6 median)</text>')
    for i, (label, v, note) in enumerate(points):
        y = 10 + i * (bar + gap)
        out.append(f'<text x="{left - 8}" y="{y + bar * 0.68:.0f}" class="lab" text-anchor="end">{esc(label)}</text>'
                   f'<rect x="{left}" y="{y}" width="{x(v) - left:.0f}" height="{bar}" rx="3" class="b {esc(note)}"/>'
                   f'<text x="{x(v) + 6:.0f}" y="{y + bar * 0.68:.0f}" class="val">{v:.0f} ms</text>')
    out.append("</svg>")
    return "".join(out)


def page(boxes: list[dict], ab: dict, media: Path) -> str:
    video = media / "hero.webm"
    gif = media / "hero.gif"
    stills = [(p, cap) for p, cap in [
        (media / "sidebar-sections.png", "The sidebar now: BAM and Personal sections, the 21 new tracks under BAM Robotics Agent"),
        (media / "search-ruler-v1.png", "Ctrl+K, “ruler v1”: the open track’s hits first, file and line, then the other tracks"),
        (media / "fold-chevron.png", "Hovering a parent’s dot turns it into the fold chevron (S2.9, now required)"),
        (media / "row-menu.png", "The ··· menu: Rename R, Pause Z, Delete D (Delete takes the track out of Vibe Tracks only)"),
    ] if p.exists()]
    points = [("Ruler fixture: this morning", 816, "old"), ("Ruler fixture: + speedups", 383, "new")]
    for label, v in ab.get("rows", []):
        points.append((label, v, "ab"))
    rows = "".join(
        f"<tr><td>{esc(b['title'])}<div class='id'>{esc(b['id'])}</div></td><td>{esc(b.get('parent') or 'top')}</td>"
        f"<td>{esc(b.get('kpi'))}</td><td class='num'>{value_of(b)}</td>"
        f"<td>{'pushed' if b.get('pushed') else '<b>not pushed</b>'} · {esc(b.get('built'))}</td></tr>" for b in boxes)
    hero = ""
    if video.exists():
        hero = (f'<video controls autoplay muted loop playsinline src="{data_uri(video, "video/webm")}"></video>'
                + (f'<details><summary>GIF fallback</summary><img alt="the same flow as a GIF" src="{data_uri(gif, "image/gif")}"></details>' if gif.exists() else ""))
    figs = "".join(f'<figure><img alt="{esc(c)}" src="{data_uri(p, "image/png")}"><figcaption>{esc(c)}</figcaption></figure>'
                   for p, c in stills)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Vibe Tracks, Nov 25</title><style>
:root {{ --bg:#fbfaf8; --fg:#1f1e1c; --mut:#6b6862; --line:#e4e1dc; --acc:#2f6fdf; --ok:#2e7d4f; --bad:#b3261e; --card:#fff; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg:#1c1b19; --fg:#ece9e4; --mut:#a09c95; --line:#34322f; --acc:#7aa7ff; --ok:#6cc08b; --bad:#ff8a80; --card:#252421; }} }}
body {{ margin:0; background:var(--bg); color:var(--fg); font:15px/1.55 system-ui, sans-serif; }}
main {{ max-width:1040px; margin:0 auto; padding:28px 16px 60px; }}
h1 {{ font-size:26px; margin:0 0 6px; }} h2 {{ font-size:19px; margin:34px 0 10px; }}
.lead {{ font-size:17px; }} .mut, .id {{ color:var(--mut); font-size:13px; }}
video, figure img, details img {{ width:100%; border:1px solid var(--line); border-radius:8px; background:var(--card); }}
figure {{ margin:0 0 18px; }} figcaption {{ color:var(--mut); font-size:13px; margin-top:4px; }}
.grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(300px,1fr)); gap:16px; }}
table {{ width:100%; border-collapse:collapse; font-size:14px; }} td, th {{ border-bottom:1px solid var(--line); padding:6px 8px; text-align:left; vertical-align:top; }}
.num {{ white-space:nowrap; }} .u {{ color:var(--mut); font-size:12px; }} .un {{ color:var(--mut); font-style:italic; }}
svg {{ width:100%; max-width:720px; }} .b.old {{ fill:#b9b4ab; }} .b.new {{ fill:var(--acc); }} .b.ab {{ fill:#8fb0ea; }}
.lim {{ stroke:var(--bad); stroke-dasharray:4 3; }} .lt, .lab, .val {{ fill:var(--fg); font-size:12px; }} .lt {{ fill:var(--bad); }}
ul {{ padding-left:20px; }} li {{ margin:3px 0; }} code {{ font-size:13px; }}
.wrap {{ overflow-x:auto; }}
</style></head><body><main>
<h1>Vibe Tracks, Nov 25</h1>
<p class="lead"><b>On the speed ruler a track page now opens in 383 ms instead of 816, but your real boxes still take about 750 ms on a first open, above the 400 ms target.</b> The rest of the gap is the dashboard itself (about 98 files a box). The sidebar also gained search, BAM/Personal sections and box discovery, and 22 new tracks are built. Everything is on vibetracks <code>main</code> @ <code>{esc(ab.get('main', ''))}</code>, which your Preview runs. Stable stays on the Nov 11 release until you click Make Stable.</p>
{hero}
<h2>Speed: open_ms, the Vibe Tracks Agent's headline number</h2>
<p>From pressing a track to its page showing, timed inside the page (ruler v3, S1.6). Required: median ≤ 400 ms and 19 of 20 opens ≤ 1 s. Target: 100 ms.</p>
{speed_chart(points)}
<p class="mut">{esc(ab.get('note', ''))}</p>
<h2>What landed</h2>
<ul>
<li><b>Speed (server):</b> every box’s site is built in the background before you click it; <code>/tree.json</code> re-reads only boxes that changed; replies leave without Nagle’s 40 ms hold.</li>
<li><b>Speed (page):</b> boxes you opened stay loaded (reopen ≈ 140 ms); loading starts on press; no blank white pane.</li>
<li><b>Search:</b> Ctrl+K / Ctrl+O / Ctrl+P, the open track first, full text over every box’s files (MiniSearch, PEP 0031).</li>
<li><b>Sections:</b> BAM and Personal, with five sidebar depth variants behind a bottom-right switch (default: faint indent lines).</li>
<li><b>Folding</b> is now a required spec item (S2.9): hover the dot, the chevron folds sub-tracks, ← → too.</li>
<li><b>Box discovery</b> (PEP 0032): a box made with <code>blackbox new</code> shows up by itself within ~30 s; a box you delete stays deleted.</li>
<li><b>/vibetrack</b> (renamed from /vibetracks): “make a new /vibetrack for X” makes a filled-in track repo under the right parent; <code>vt create</code> = <code>vt new</code>.</li>
<li><b>Measured, not landed:</b> blackbox-agent 0.1.18’s service worker made a reloaded switch slower here (median 763 → 1142 ms, three alternating rounds), so it stays on <code>vt/bb-0118</code>. The time goes to the dashboard’s module waterfall (395–665 ms even when every file is a 304) more than to parsing (72–435 ms). 0.1.19 turns the worker off and adds <code>modulepreload</code>; I re-vendor it when it is tagged.</li>
<li><b>Fixes on the way:</b> Windows CI (vt serve no longer pins its launch folder), menus no longer open a submenu under a still pointer, a search hit opens an already-open box on the right page.</li>
</ul>
<div class="grid">{figs}</div>
<h2>The 21 new tracks (+ Robot Parts moved into its own repo)</h2>
<p class="mut">Each is a private GitHub repo with its spec in your words, a frozen ruler v1 and one baseline row from real data; “unmeasured” means the data is not there yet and the gate fails closed.</p>
<div class="wrap"><table><tr><th>Track</th><th>Under</th><th>Objective</th><th>Baseline</th><th>State</th></tr>{rows}</table></div>
</main></body></html>"""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--media", type=Path, required=True)
    args = parser.parse_args()
    boxes = json.loads((args.data / "boxes.json").read_text(encoding="utf-8"))
    ab_path = args.data / "ab.json"
    ab = json.loads(ab_path.read_text(encoding="utf-8")) if ab_path.exists() else {}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(page(boxes, ab, args.media), encoding="utf-8")
    print(OUT, OUT.stat().st_size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
