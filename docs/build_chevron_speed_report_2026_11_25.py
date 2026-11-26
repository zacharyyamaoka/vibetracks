"""Builds the review page for Zach's Nov 25 2026 "Issues with vibe tracks" note: why a track opens slowly, where the
speed KPI is, and the sidebar's chevron moved left (Obsidian) with the status moved right (Claude).

    python3 -I docs/build_chevron_speed_report_2026_11_25.py /home/bam/vibetracks/reports/media/chevron-speed-2026-11-25

Reads from that folder: speed-preview.json (`vta speed --json` over his Preview), modgraph.json (the dashboard's ES
module graph), facts.json (shas, gate numbers, KPI state, written by the session), before-*/after-* captures and their
*-geometry-*.json. Writes <folder>.html beside it with every image inlined. WHY reports/media/: the page inlines its
captures, and Zach's rule puts such pages in the gitignored media folder.
"""
import base64, html, json, statistics, sys
from pathlib import Path

M = Path(sys.argv[1])
OUT = M.with_suffix(".html")
esc = lambda s: html.escape("" if s is None else str(s))  # noqa: E731


def load(name, default=None):
    p = M / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def img(name, alt):
    p = M / name
    if not p.exists():
        return f'<div class="missing">missing capture: {esc(name)}</div>'
    mime = {".png": "image/png", ".webp": "image/webp", ".gif": "image/gif"}[p.suffix]
    return f'<img src="data:{mime};base64,{base64.b64encode(p.read_bytes()).decode()}" alt="{esc(alt)}" loading="lazy">'


def video(name):
    p = M / name
    if not p.exists():
        return ""
    mime = {".webm": "video/webm", ".mp4": "video/mp4"}[p.suffix]
    return (f'<video controls autoplay muted loop playsinline src="data:{mime};base64,'
            f'{base64.b64encode(p.read_bytes()).decode()}"></video>')


first = load("speed-preview.json", {})
second = load("speed-preview-keep24.json")
speed = second or first   # the bars and the per-track table show the latest run
mod = load("modgraph.json", {})
facts = load("facts.json", {})
S = speed.get("summary", {})
ms = lambda v: "—" if v is None else f"{round(v):,} ms"  # noqa: E731


def runs_table():
    """Each `vta speed` run over his Preview as one row, so the KEEP 8 → 24 change reads as a before/after."""
    rows = [(facts.get("run1_label", "15:55, KEEP 8"), first, facts.get("run1_load", "—"))]
    if second:
        rows.append((facts.get("run2_label", "KEEP 24"), second, facts.get("run2_load", "—")))
    out = []
    for label, run, loadavg in rows:
        s = run.get("summary", {})
        out.append(f"<tr><td>{esc(label)}</td><td class=num>{esc(loadavg)}</td><td class=num>{ms(s.get('cold_p50'))}</td>"
                   f"<td class=num><b>{ms(s.get('warm_p50'))}</b></td><td class=num>{ms(s.get('open_ms'))}</td>"
                   f"<td class=num>{ms(s.get('p95'))}</td><td class=num>{ms(s.get('max'))}</td>"
                   f"<td class=num>{esc(s.get('requests_per_open'))}</td><td class=num>{esc(s.get('opens'))}</td></tr>")
    return ("<div class=scroll><table><tr><th>Run (his Preview)</th><th class=num>Load (24 cores)</th><th class=num>First open</th>"
            "<th class=num>Opened again</th><th class=num>All opens (median)</th><th class=num>p95</th><th class=num>Slowest</th>"
            "<th class=num>Requests / open</th><th class=num>Opens</th></tr>" + "".join(out) + "</table></div>")


def speed_rows():
    rows = sorted(speed.get("per_track", []), key=lambda r: -(r.get("cold") or 0))
    out = []
    for r in rows:
        later = r.get("warm")
        out.append(f"<tr><td>{esc(r['title'])}</td><td>{esc(r.get('kind'))}</td><td class=num>{ms(r.get('cold'))}</td>"
                   f"<td class=num>{ms(later)}</td><td class=num>{esc(r.get('failed') or 0)}</td></tr>")
    return "".join(out)


def bars():
    """Each track's first open as a horizontal bar, the 400 ms S1.6 line and the 100 ms target marked."""
    rows = sorted([r for r in speed.get("per_track", []) if r.get("cold") is not None], key=lambda r: -r["cold"])
    if not rows:
        return ""
    top = max(1000, max(r["cold"] for r in rows) * 1.08)
    w, bar, gap, left = 760, 16, 6, 250
    h = len(rows) * (bar + gap) + 30
    x = lambda v: left + (w - left - 70) * v / top  # noqa: E731
    out = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="first open per track">']
    for v, label in ((100, "100 ms target"), (400, "400 ms (S1.6)")):
        out.append(f'<line x1="{x(v):.0f}" y1="4" x2="{x(v):.0f}" y2="{h - 18}" class="lim"/>'
                   f'<text x="{x(v) + 3:.0f}" y="{h - 5}" class="lt">{label}</text>')
    for i, r in enumerate(rows):
        y = 6 + i * (bar + gap)
        cls = "b slow" if r["cold"] > 1000 else "b mid" if r["cold"] > 400 else "b ok"
        out.append(f'<text x="{left - 8}" y="{y + bar * 0.75:.0f}" class="lab" text-anchor="end">{esc(r["title"][:34])}</text>'
                   f'<rect x="{left}" y="{y}" width="{max(1, x(r["cold"]) - left):.0f}" height="{bar}" rx="2" class="{cls}"/>'
                   f'<text x="{x(r["cold"]) + 5:.0f}" y="{y + bar * 0.75:.0f}" class="val">{round(r["cold"]):,} ms</text>')
    out.append("</svg>")
    return "".join(out)


def geo_table(prefix):
    g = load(f"{prefix}-geometry-dark.json") or load(f"{prefix}-geometry-light.json") or {}
    rows = g.get("rows", [])
    parents = [r for r in rows if r["kids"]]
    shown = sum(1 for r in parents if r["chevron_visible_at_rest"])
    right = [r["dot_from_right"] for r in rows if r["dot_from_right"] is not None]
    return (f"{len(rows)} rows measured; parents with a chevron visible at rest: <b>{shown} of {len(parents)}</b>; "
            f"status dot's distance from the row's right end: median <b>{statistics.median(right) if right else '—'} px</b>")


done = "".join(f"<li>{x}</li>" for x in facts.get("done", []))
decided = "".join(f"<li>{x}</li>" for x in facts.get("decided", []))
left_ = "".join(f"<li>{x}</li>" for x in facts.get("left", []))
notdone = "".join(f"<li>{x}</li>" for x in facts.get("not_done", []))

PAGE = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Vibe Tracks: chevron left, speed why</title>
<style>
:root {{ --bg:#fff; --ink:#1d1d1f; --ink2:#555; --line:#e4e4e7; --card:#fafafa; --ok:#2f9e44; --mid:#e8a33d; --slow:#d9480f; --acc:#2563eb; }}
@media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) {{ --bg:#18181b; --ink:#ececf1; --ink2:#a1a1aa; --line:#2e2e33; --card:#1f1f23; }} }}
:root[data-theme="dark"] {{ --bg:#18181b; --ink:#ececf1; --ink2:#a1a1aa; --line:#2e2e33; --card:#1f1f23; }}
body {{ background:var(--bg); color:var(--ink); font:15px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif; margin:0; }}
main {{ max-width:980px; margin:0 auto; padding:28px 16px 80px; }}
h1 {{ font-size:24px; margin:0 0 6px; }} h2 {{ font-size:18px; margin:34px 0 8px; border-top:1px solid var(--line); padding-top:22px; }}
.verdict {{ font-size:17px; font-weight:600; }} .sub {{ color:var(--ink2); }}
.kpis {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:10px; margin:16px 0; }}
.kpi {{ background:var(--card); border:1px solid var(--line); border-radius:10px; padding:10px 12px; }}
.kpi b {{ display:block; font-size:22px; font-variant-numeric:tabular-nums; }} .kpi span {{ color:var(--ink2); font-size:13px; }}
.pair {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(210px,1fr)); gap:14px; align-items:start; }}
/* WHY narrow: the captures are a 290 px sidebar at 2x; drawn wider they blur and run 1500 px tall */
.pair figure img {{ max-width:290px; }} .hero {{ display:flex; gap:18px; align-items:flex-start; flex-wrap:wrap; }}
.hero video {{ width:292px; max-width:100%; }} .hero .heronote {{ flex:1; min-width:220px; }}
figure {{ margin:0; }} figure img, video {{ width:100%; border:1px solid var(--line); border-radius:8px; }} figcaption {{ color:var(--ink2); font-size:13px; margin-top:4px; }}
table {{ border-collapse:collapse; width:100%; font-size:13.5px; }} td,th {{ border-bottom:1px solid var(--line); padding:4px 6px; text-align:left; }} .num {{ text-align:right; font-variant-numeric:tabular-nums; }}
.scroll {{ overflow-x:auto; }} details {{ margin:8px 0; }}
svg {{ width:100%; height:auto; }} svg .lab, svg .val, svg .lt {{ font-size:11px; fill:var(--ink2); }} svg .lim {{ stroke:var(--ink2); stroke-dasharray:3 3; }}
svg .ok {{ fill:var(--ok); }} svg .mid {{ fill:var(--mid); }} svg .slow {{ fill:var(--slow); }}
code {{ font-size:13px; background:var(--card); padding:1px 4px; border-radius:4px; }} .missing {{ color:var(--slow); }}
</style></head><body><main>
<h1>Vibe Tracks: why tracks open slowly, the speed KPI, and the chevron on the left</h1>
<p class="verdict">{esc(facts.get("verdict", ""))}</p>
<p class="sub">{esc(facts.get("where", ""))}</p>

<h2>3 · The chevron is on the left, the status on the right</h2>
<p>Your note: <i>"Its not clear from the outside what has things where you can fold … swithc to like obisdan we show the vheron on the left side … and then on the right now we put the status icon"</i>. Before and after, your real tree, 1400×900, dark:</p>
<div class="hero">{video("hero.webm")}<div class="heronote"><b>The flow, recorded from the real app over your tree:</b> at rest every parent shows its ▾ on the left and every row its status on the right; hovering "Pick and Place Pipeline" puts ··· where its dot was; a click on its chevron folds it (▸, sub-tracks gone) without opening the track, and a second click unfolds it. The section names (Tracks, BAM) carry their own chevron after the label, from the Codex lane (51213f6).<br><br><details><summary>GIF fallback</summary>{img("hero.gif", "the same flow as a GIF")}</details></div></div>
<div class="pair">
<figure>{img("before-rest-dark.png", "before: dots on the left, no chevrons at rest")}<figcaption>Before (Preview at {esc(facts.get("before_sha"))}): every row leads with its dot, the chevron only on hover.</figcaption></figure>
<figure>{img("after-rest-dark.png", "after: chevrons on the left, dots on the right")}<figcaption>After ({esc(facts.get("after_sha"))}): parents show ▸/▾ at rest, the dot sits at the row's right end.</figcaption></figure>
<figure>{img("before-hover-dark.png", "before, a parent hovered")}<figcaption>Before, a parent hovered: the dot turns into the chevron.</figcaption></figure>
<figure>{img("after-hover-dark.png", "after, a parent hovered")}<figcaption>After, the same row hovered: ··· takes the dot's place, Claude's way.</figcaption></figure>
<figure>{img("after-rest-light.png", "after, light theme")}<figcaption>After, light.</figcaption></figure>
<figure>{img("after-folded-dark.png", "after, a parent folded")}<figcaption>After, a parent folded (▸).</figcaption></figure>
</div>
<p><b>Measured</b> (getBoundingClientRect, your tree): before: {geo_table("before")}. After: {geo_table("after")}.</p>

<h2>1 · Why opening a track is slow</h2>
<p>{esc(facts.get("speed_why", ""))}</p>
<div class="kpis">
<div class="kpi"><b>{ms(S.get("cold_p50"))}</b><span>first open of a track, median (your Preview, latest run)</span></div>
<div class="kpi"><b>{ms(S.get("warm_p50"))}</b><span>opening it again in the same page (was {ms(first.get("summary", {}).get("warm_p50"))} at 15:55)</span></div>
<div class="kpi"><b>{ms(S.get("p95"))}</b><span>p95 · slowest {ms(S.get("max"))}</span></div>
<div class="kpi"><b>{esc(mod.get("modules", "—"))} files · {esc(mod.get("depth", "—"))} deep</b><span>JavaScript modules one dashboard loads ({esc(round(mod.get("bytes", 0) / 1e6, 1))} MB, unbundled)</span></div>
</div>
<p class="sub">Each run: {esc(S.get("opens"))} opens, {esc(speed.get("rounds"))} rounds over the {esc(len(speed.get("tracks", [])))} track rows the sidebar shows, timed by <code>vta speed</code> (the ruler's own timer: the row's press to the box's content on screen), read-only, no writes sent.</p>
{runs_table()}
<p>{esc(facts.get("speed_compare", ""))}</p>
<p class="sub">Every track's first open in the latest run:</p>
{bars()}
<details><summary>Every track, first and later opens</summary><div class="scroll"><table><tr><th>Track</th><th>Kind</th><th class=num>First</th><th class=num>Later</th><th class=num>Not shown</th></tr>{speed_rows()}</table></div></details>

<h2>2 · The speed KPI</h2>
<p>{esc(facts.get("kpi", ""))}</p>

<h2>Done and proved</h2><ul>{done}</ul>
<h2>Decided for you (each with its undo)</h2><ul>{decided}</ul>
<h2>Left</h2><ul>{left_}</ul>
<h2>Deliberately not done</h2><ul>{notdone}</ul>
</main></body></html>"""

OUT.write_text(PAGE, encoding="utf-8")
print(OUT, f"{OUT.stat().st_size / 1e6:.2f} MB")
