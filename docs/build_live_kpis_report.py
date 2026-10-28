"""PEP 0015's report: live KPIs, producer freshness, charts read like a system monitor.

    python3 docs/build_live_kpis_report.py [--media DIR] [--gate "pytest: N passed" --gate "storybook: …"]

Writes DIR/index.html (default: the main checkout's reports/media/vibetracks-live-kpis-2026-10-28/). The media sit
beside it as files, never data: URIs, and are captured from the real page over the owner's data (read-only), so they
stay out of git (reports/media is ignored); this builder holds no figure of its own. A file the page names that is not
in DIR is listed as missing at the top, never silently dropped.
"""

from __future__ import annotations

import argparse
import html
from pathlib import Path

DEFAULT = Path("/home/bam/vibetracks/reports/media/vibetracks-live-kpis-2026-10-28")

#: (file, caption) per figure, in reading order; a section groups them
SECTIONS = [
    ("Live: the running value lands, the age ticks", "The drill-in of blocked agent minutes while today's running value "
     "is written (what-if: one partial line appended to a scratch copy of the producer folder, value from the "
     "producer's own latest.json). The page picks it up on its 10 s poll, the hollow point moves, and \"updated N s "
     "ago\" ticks every second without a redraw.",
     [("hero.mp4", "hero video (muted loop)"), ("after-drill-live.png", "the frame at the end of the clip: crosshair with the exact value and its UTC day")]),
    ("Before and after: the Overview", "Before, the hero's history had the reading's order on its x (1, 2, 3). After, "
     "it is time to now, with ranges, a now line, the producer's freshness, and the gap since the last write shaded "
     "when vt state calls it late or stale.",
     [("before-overview.png", "before (main @ 2b4b600)"), ("after-overview.png", "after: native parity reads \"stale · updated 5 d ago · expected daily\"; the stale producer is a need (\"Needs you · 2\")")]),
    ("Before and after: the blocked-minutes drill-in", "Before, the latest was \"Oct 26, 05:00 PM\" (a UTC day shown in "
     "Vancouver time) and the newest point was always yesterday's. After, UTC days say so, today's running value is "
     "hollow at the end of a dashed segment, and the run-order chart with gates follows under \"Every reading\".",
     [("before-drill.png", "before"), ("after-drill.png", "after: 7 d, today so far")]),
    ("Every row says when it was updated", "Each KPI row carries \"updated N ago\" under vt state's freshness, amber "
     "only when late or stale; a running value says \"today so far · HH:MM\" under its number. Bad moves already "
     "emits the running value on the real data; blocked minutes shows the what-if's.",
     [("after-rows.png", "the Overview's rows")]),
    ("The axis at each range", "Ticks are hours under two days, day names under two weeks, dates beyond.",
     [("after-drill-24h.png", "24 h"), ("after-drill-30d.png", "30 d"), ("after-hover.png", "the hero, hovered: crosshair")]),
    ("A stale producer", "Native parity's converter last wrote on Oct 23. With a daily cadence declared it reads stale and "
     "raises a need on the track; without one it reads \"updated 5 d ago\" in calm grey (unknown: a run-driven bench "
     "has no pace to break).",
     [("after-drill-parity.png", "native parity drill-in")]),
]


def figure(media: Path, name: str, caption: str, missing: list[str]) -> str:
    if not (media / name).is_file():
        missing.append(name)
        return f'<figure class="missing"><div class="ph">{html.escape(name)} not captured</div><figcaption>{html.escape(caption)}</figcaption></figure>'
    ref = html.escape(name)
    if name.endswith(".mp4"):
        gif = name[:-4] + ".gif"
        fallback = f'<img src="{html.escape(gif)}" alt="{html.escape(caption)}">' if (media / gif).is_file() else ""
        body = f'<video src="{ref}" autoplay muted loop playsinline controls>{fallback}</video>'
    else:
        body = f'<a href="{ref}"><img src="{ref}" alt="{html.escape(caption)}" loading="lazy"></a>'
    return f"<figure>{body}<figcaption>{html.escape(caption)}</figcaption></figure>"


def build(media: Path, gates: list[str], facts: list[str]) -> str:
    missing: list[str] = []
    parts = []
    for title, text, figs in SECTIONS:
        parts.append(f'<section><h2>{html.escape(title)}</h2><p>{html.escape(text)}</p><div class="grid">'
                     + "".join(figure(media, n, c, missing) for n, c in figs) + "</div></section>")
    warn = f'<p class="warn">Missing media: {html.escape(", ".join(missing))}</p>' if missing else ""
    gate = "".join(f"<li>{html.escape(g)}</li>" for g in gates) or "<li>not given to the builder</li>"
    fact = "".join(f"<li>{html.escape(f)}</li>" for f in facts)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Live KPIs</title><style>
:root {{ --page:#fcfcfb; --surface:#fff; --ink:#0b0b0b; --ink2:#52514e; --ink3:#898781; --line:rgba(11,11,11,.1); --warn:#734500; }}
@media (prefers-color-scheme: dark) {{ :root {{ --page:#0d0d0d; --surface:#1a1a1a; --ink:#f0efec; --ink2:#c3c2b7; --ink3:#898781; --line:#252525; --warn:#db9300; }} }}
body {{ margin:0; background:var(--page); color:var(--ink); font:15px/1.5 system-ui, sans-serif; }}
main {{ max-width:1180px; margin:0 auto; padding:28px 16px 64px; }}
h1 {{ font-size:26px; margin:0 0 6px; }} h2 {{ font-size:18px; margin:36px 0 6px; }} p {{ color:var(--ink2); max-width:80ch; }}
.verdict {{ font-size:17px; color:var(--ink); }} .warn {{ color:var(--warn); }}
.grid {{ display:grid; grid-template-columns:repeat(auto-fit, minmax(min(100%, 460px), 1fr)); gap:16px; }}
figure {{ margin:0; background:var(--surface); border:1px solid var(--line); border-radius:10px; padding:8px; }}
figure img, figure video {{ width:100%; height:auto; display:block; border-radius:6px; }}
figcaption {{ color:var(--ink3); font-size:13px; padding:6px 2px 0; }} .ph {{ padding:40px; text-align:center; color:var(--ink3); }}
ul {{ color:var(--ink2); }} code {{ font-size:13px; }}
</style></head><body><main>
<h1>Live KPIs</h1>
<p class="verdict"><b>KPIs now read like a system monitor:</b> today's running value, a time axis that ends at now, "updated N ago" ticking live, and a stale producer flagged as a need. Lane branch, not merged (PEP 0015, proposed).</p>
{warn}
<h2>What is proved</h2><ul>{gate}{fact}</ul>
{''.join(parts)}
<h2>Contract (PEP 0015)</h2><ul>
<li>A point with <code>labels.partial: true</code> and <code>labels.as_of</code> is today's running value; the last line for a kpi+t wins. vt state's <code>latest</code> carries <code>partial</code> and <code>as_of</code>; change, best and trend use finished points only.</li>
<li><code>cadence_s</code> on a catalog or a KPI; freshness late past min(2c, c + 2 h), stale past min(6c, c + 12 h); under <code>unit_of_iteration: day</code> without a cadence, stale past 36 h; otherwise unknown. File times are never read.</li>
<li>A stale producer is a core need: "&lt;title&gt; hasn't updated since &lt;date&gt; (expected daily)".</li></ul>
</main></body></html>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--media", type=Path, default=DEFAULT)
    parser.add_argument("--gate", action="append", default=[], help="a gate result line to show (repeatable)")
    parser.add_argument("--fact", action="append", default=[], help="a measured fact to show (repeatable)")
    args = parser.parse_args()
    args.media.mkdir(parents=True, exist_ok=True)
    out = args.media / "index.html"
    out.write_text(build(args.media, args.gate, args.fact), encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
