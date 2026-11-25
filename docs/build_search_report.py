#!/usr/bin/env python3
"""Build the search palette's review page (PEP 0031) from what the verification run saved, into one self-contained file:

    python3 /home/bam/vibetracks/docs/build_search_report.py [--media DIR] [--out FILE]

Reads DIR (default /home/bam/vibetracks/reports/media/search-2026-11-25): the screenshots (*.png), the hero recording
(hero.webm, hero.gif, hero-poster.jpg; stills as .webp beside their .png), timing.json (keystroke -> rows, in-page) and verify.json; and tools/search_bench/
results-2026-11-25.json for the matcher bench. Writes FILE (default /home/bam/vibetracks/reports/media/
search-2026-11-25.html: it inlines media, so it lives in the gitignored reports/media/).
"""

from __future__ import annotations

import argparse
import base64
import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MEDIA = Path("/home/bam/vibetracks/reports/media/search-2026-11-25")
OUT = Path("/home/bam/vibetracks/reports/media/search-2026-11-25.html")

SHOTS = [
    ("01-sidebar-search-row.webp", "The sidebar's Search row", "Claude's row: the magnifier, \"Search\", and \"Ctrl+K\" at its right end, "
     "below New track and above the tracks."),
    ("02-palette-empty.webp", "Ctrl+K on a track", "The empty palette: the open track's tabs, then the tracks opened last."),
    ("03-ruler-v1.webp", "\"ruler v1\", the open track first", "Zach's own case on his 49 boxes: every place the open track's files say it, "
     "its file and line, the match bold, then every other track's."),
    ("04-landed-on-spec.webp", "Enter on the first place", "S2.11's line opens Vibe Tracks Agent on its Spec tab (the box has no SOURCES.md, so a "
     "note's own page would be empty; the tab lists it)."),
]


def data_uri(path: Path, kind: str) -> str:
    return f"data:{kind};base64,{base64.b64encode(path.read_bytes()).decode('ascii')}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--media", type=Path, default=MEDIA)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    media = args.media
    esc = html.escape
    bench = json.loads((ROOT / "tools" / "search_bench" / "results-2026-11-25.json").read_text(encoding="utf-8"))
    timing = json.loads((media / "timing.json").read_text(encoding="utf-8")) if (media / "timing.json").is_file() else None
    verify = json.loads((media / "verify.json").read_text(encoding="utf-8")) if (media / "verify.json").is_file() else None

    hero = ""
    if (media / "hero.webm").is_file():
        poster = f' poster="{data_uri(media / "hero-poster.jpg", "image/jpeg")}"' if (media / "hero-poster.jpg").is_file() else ""
        fallback = f'<img src="{data_uri(media / "hero.gif", "image/gif")}" alt="The palette in use">' if (media / "hero.gif").is_file() else ""
        hero = (f'<figure class="hero"><video autoplay muted loop playsinline controls{poster}>'
                f'<source src="{data_uri(media / "hero.webm", "video/webm")}" type="video/webm">{fallback}</video>'
                '<figcaption>Recorded from the real app (vt serve on this branch over his real tree, a throwaway HOME): Ctrl+K on '
                'Vibe Tracks Agent, "ruler v1" typed, ↓ and Enter onto a place.</figcaption></figure>')

    rows = "".join(
        f"<tr{' class=pick' if name == 'MiniSearch' else ''}><td>{esc(name)}</td><td>{r['build_ms']:.0f} ms</td><td>{r['p50_ms']:.2f} ms</td>"
        f"<td>{r['p95_ms']:.1f} ms</td><td>{r['max_ms']:.1f} ms</td><td>{r['hit1']} / 30</td><td>{r['hit5']} / 30</td><td>{r['mrr']:.3f}</td></tr>"
        for name, r in sorted(bench["results"].items(), key=lambda kv: -kv[1]["mrr"]))
    if timing:
        t = timing
        times = (f"<tr><td>vt serve's answer (in the response)</td><td>{t['server']['p50']} ms</td><td>{t['server']['p90']} ms</td><td>{t['server']['max']} ms</td></tr>"
                 f"<tr><td>keystroke → quick-switch rows on screen</td><td>{t['quick']['p50']} ms</td><td>{t['quick']['p90']} ms</td><td>{t['quick']['max']} ms</td></tr>"
                 f"<tr><td>keystroke → full-text rows on screen</td><td>{t['text']['p50']} ms</td><td>{t['text']['p90']} ms</td><td>{t['text']['max']} ms</td></tr>")
        typed = {s["q"] for s in t["samples"]}
        queries = sorted(q for q in typed if not any(o != q and o.startswith(q) for o in typed))
        timing_note = (f"{t['keystrokes']} keystrokes over {len(queries)} queries ({esc(', '.join(queries))}) typed at 110 ms a key, "
                       f"{t['answered']} full-text answers drawn; in-page <code>performance.now()</code>, measured {esc(t['when'])}.")
    else:
        times, timing_note = "", "No timing run saved."
    ruler = ""
    junit = media / "ruler-v3-S2.11-junit.xml"
    if junit.is_file():
        import xml.etree.ElementTree as ET  # noqa: PLC0415
        cases = [c for c in ET.parse(junit).getroot().iter("testcase") if c.get("name", "").startswith("S2.11")]
        ok = [c for c in cases if c.find("failure") is None and c.find("error") is None]
        ruler = (f"<p><b>{len(ok)} of {len(cases)}</b> of the Vibe Tracks Agent's ruler v3 S2.11 checks pass against this branch "
                 "(<code>ruler/stage.py run --seed 1 --only S2.11</code>: its own fixture of boxes, real keys and pointer):</p><ul class=checks>"
                 + "".join(f"<li class={'ok' if c in ok else 'bad'}>{'✓' if c in ok else '✗'} {esc(c.get('name'))}</li>" for c in cases) + "</ul>")
    gate = json.loads((media / "gate.json").read_text(encoding="utf-8")) if (media / "gate.json").is_file() else None
    gate_html = "".join(f"<li>{esc(line)}</li>" for line in gate["lines"]) if gate else ""
    checks = ""
    if verify:
        checks = "".join(f"<li class={'ok' if c['pass'] else 'bad'}>{'✓' if c['pass'] else '✗'} {esc(k)}</li>" for k, c in verify["checks"].items())
    shots = "".join(
        f'<figure><img src="{data_uri(media / f, "image/webp")}" alt="{esc(title)}"><figcaption><b>{esc(title)}.</b> {esc(cap)}</figcaption></figure>'
        for f, title, cap in SHOTS if (media / f).is_file())

    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Vibe Tracks search</title>
<style>
:root {{ --bg: #fcfcfb; --ink: #141413; --ink2: #55544f; --line: #e3e2dc; --card: #fff; --ok: #2f7a4a; --bad: #b3261e; --pick: #eef4fd; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg: #141413; --ink: #f0efec; --ink2: #b0aea5; --line: #2c2c2a; --card: #1d1d1b; --ok: #6fbf8b; --bad: #ec7e7e; --pick: #1d2a3a; }} }}
body {{ margin: 0; background: var(--bg); color: var(--ink); font: 15px/1.55 system-ui, sans-serif; }}
main {{ max-width: 1100px; margin: 0 auto; padding: 28px 16px 64px; }}
h1 {{ font-size: 26px; margin: 0 0 6px; }} h2 {{ font-size: 18px; margin: 34px 0 10px; }}
.verdict {{ font-size: 17px; margin: 8px 0 18px; }} .muted {{ color: var(--ink2); }}
figure {{ margin: 18px 0; }} figure video {{ width: 100%; }} figure img {{ width: auto; max-width: 100%; }} figure img, figure video {{ border-radius: 10px; border: 1px solid var(--line); display: block; }}
figcaption {{ color: var(--ink2); font-size: 13.5px; margin-top: 6px; }}
table {{ border-collapse: collapse; width: 100%; font-size: 14px; background: var(--card); }}
th, td {{ border-bottom: 1px solid var(--line); padding: 7px 9px; text-align: left; font-variant-numeric: tabular-nums; }}
tr.pick td {{ background: var(--pick); font-weight: 600; }}
ul.checks {{ list-style: none; padding: 0; columns: 2; }} .ok {{ color: var(--ok); }} .bad {{ color: var(--bad); }}
code {{ font-size: 13px; }}
</style></head><body><main>
<h1>Search: a palette on Ctrl+K, Ctrl+O and Ctrl+P</h1>
<p class="verdict"><b>Typing "ruler v1" lists every place the open track's files say it, then every other track's; Enter opens the page that shows it.</b>
<span class="muted">On branch <code>vt/search</code>, not merged (the dispatcher lands it). A hit opens its page, not scrolled to its line (PEP 0031 §4).</span></p>
{hero}
<h2>What it looks like</h2>
{shots}
<h2>Speed, on his real tree (49 boxes, 1,602 files)</h2>
<table><tr><th>What</th><th>p50</th><th>p90</th><th>max</th></tr>{times}</table>
<p class="muted">{timing_note}</p>
<h2>The matcher: MiniSearch, by measurement</h2>
<p>{bench['items']} items from his boxes (tracks, dashboard tabs, files, headings), {bench['queries']} queries with a known target typed a key at a time.</p>
<table><tr><th>Library</th><th>Build</th><th>p50 / key</th><th>p95</th><th>max</th><th>Wanted item first</th><th>In top 5</th><th>MRR</th></tr>{rows}</table>
<p class="muted">Full text stays on vt serve (PhraseScan, stdlib): MiniSearch over every line would ship 4.8 MB and build for 1.2 s in the page, and its
token AND is not a phrase (1,619 lines for "ruler v1", 716 of which say it).</p>
<h2>Checks</h2>
{ruler}
<p>In the real app over his tree (Playwright, the scratch vt serve):</p>
<ul class="checks">{checks}</ul>
<p>The repo's gate:</p>
<ul>{gate_html}</ul>
<h2>The backend contract (one, with the Keyword Search Agent)</h2>
<p><code>index(docs)</code>, <code>search(query, k=20, scope=None) → [{{id, score, line?}}]</code>; a doc is one section of one file,
<code>{{id, scope, file, title, heading, line, text}}</code>. vt serve loads <code>VT_SEARCH_BACKEND</code> (default
<code>vibetracks.core.search:PhraseScan</code>). Spec: <code>docs/peps/0031-search-palette.md</code>.</p>
</main></body></html>
"""
    args.out.write_text(page, encoding="utf-8")
    print(f"wrote {args.out} ({args.out.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
