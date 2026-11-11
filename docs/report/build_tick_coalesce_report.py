"""Builds reports/tick-coalesce-2026-11-11.html: the vt serve tick no longer burns a core under an agent-event stream.

    python3 /home/bam/vibetracks/docs/report/build_tick_coalesce_report.py

The numbers are the ones measured on 2026-11-11 (see the report's Method section); they are constants here because
the sandboxes they came from were temporary.
"""

from __future__ import annotations

import html
from pathlib import Path

OUT = Path("/home/bam/vibetracks/reports/tick-coalesce-2026-11-11.html")

CPU = [  # (label, % of one core, note)
    ("Live Stable, before (old code)", 77, "pid 43617, 139.4 CPU-s in 180 s"),
    ("Sandbox, old code (main 7d8338c)", 90, "270.9 CPU-s in 300 s"),
    ("Sandbox, new code (this change)", 38, "115.1 CPU-s in 300 s"),
]
PASS = [("Warm state pass, before", 15.4, "14.2 / 16.5 s, two warm passes"), ("Warm state pass, after", 5.9, "5.7 / 6.2 s")]

OLD_LOG = """\
12:28:38 ingest +5 pending, 0 flushed, 0 record(s) · apply done · state done · sync done
12:28:48 ingest +5 pending, 0 flushed, 0 record(s) · apply done · state done
12:29:14 ingest +5 pending, 0 flushed, 0 record(s) · apply done · state done · sync done
12:29:24 ingest +5 pending, 0 flushed, 0 record(s) · apply done · state done
12:29:34 ingest +5 pending, 35 flushed, 0 record(s) · apply done · state done
12:29:48 ingest +5 pending, 0 flushed, 0 record(s) · apply done · state done · sync done"""
NEW_LOG = """\
12:29:12 ingest +5 pending, 0 flushed, 0 record(s) · state deferred (agent events only; computed within 30 s)
12:29:32 ingest +5 pending, 35 flushed, 0 record(s) · apply done · state done
12:29:43 ingest +5 pending, 0 flushed, 0 record(s) · state deferred (agent events only; computed within 30 s) · sync done
12:29:53 ingest +5 pending, 0 flushed, 0 record(s) · state deferred (agent events only; computed within 30 s)
12:30:03 ingest +5 pending, 0 flushed, 0 record(s) · apply done · state done
12:30:13 ingest +5 pending, 0 flushed, 0 record(s) · state deferred (agent events only; computed within 30 s) · sync done"""

TRIGGERS = [
    ("First pass after start", "now", "unchanged"),
    ("Watcher wake (a file vt state reads changed: producer point, note, peer copy, spool)", "now", "unchanged"),
    ("Feedback note saved (PEP 0023 notes watcher)", "patched in ~1 s, then a full pass", "unchanged"),
    ("Hand edit to a raw file (absorb / adopt, PEP 0020)", "now", "now, and it no longer depends on ingest seeing it"),
    ("Spooled record: CLI verb, page click, claim, remember", "now", "unchanged"),
    ("Urgent event: ask.open, ask.close, session.end, error turn.end", "now", "unchanged (ingest counts urgent_added)"),
    ("Agent events only: beats, turns, their flush, the live copy", "every pass (~10 s)", "at most every 30 s"),
    ("Nothing new", "every 60 s", "unchanged"),
]

PROFILE = [  # cumulative seconds under cProfile, one warm pass on the real data
    ("rules.gate_points (scan whole series per gate)", 10.3, 0.0),
    ("issue_rows / guard_at / records._rows (file re-reads)", 6.2, 3.7),
    ("Reader.day_files (78k event lines, validation cached)", 4.7, 1.8),
    ("fold_sessions", 4.0, 1.3),
    ("compute total (profiled)", 39.3, 11.4),
]


def bars(rows: list[tuple[str, float, str]], unit: str, top: float) -> str:
    width, row_h, label_w = 720, 34, 270
    out = [f'<svg viewBox="0 0 {width} {row_h * len(rows) + 8}" role="img" class="chart">']
    for i, (label, value, note) in enumerate(rows):
        y = 4 + i * row_h
        w = (width - label_w - 150) * value / top
        cls = "bar new" if "after" in label or "new" in label else "bar"
        out.append(f'<text x="0" y="{y + 20}" class="lbl">{html.escape(label)}</text>')
        out.append(f'<rect x="{label_w}" y="{y + 6}" width="{w:.1f}" height="20" rx="3" class="{cls}"/>')
        out.append(f'<text x="{label_w + w + 8:.1f}" y="{y + 21}" class="val">{value:g}{unit}'
                   f' <tspan class="note">{html.escape(note)}</tspan></text>')
    out.append("</svg>")
    return "".join(out)


def table(head: list[str], rows: list[tuple]) -> str:
    th = "".join(f"<th>{html.escape(h)}</th>" for h in head)
    body = "".join("<tr>" + "".join(f"<td>{html.escape(str(c))}</td>" for c in row) + "</tr>" for row in rows)
    return f"<table><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table>"


def main() -> None:
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Tick coalescing</title>
<style>
:root {{ --bg:#fff; --fg:#1d1d1f; --mute:#6e6e73; --line:#e5e5ea; --bar:#a1a1a6; --new:#2f9e44; --code:#f5f5f7; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg:#141416; --fg:#f2f2f7; --mute:#98989d; --line:#2c2c2e;
  --bar:#636366; --new:#51cf66; --code:#1c1c1e; }} }}
body {{ background:var(--bg); color:var(--fg); font:15px/1.5 system-ui, sans-serif; max-width:880px; margin:32px auto;
  padding:0 16px; }}
h1 {{ font-size:22px; margin:0 0 4px; }} h2 {{ font-size:17px; margin:28px 0 8px; }}
.verdict {{ font-size:16px; padding:12px 14px; border-left:3px solid var(--new); background:var(--code); }}
.mute {{ color:var(--mute); }} table {{ border-collapse:collapse; width:100%; font-size:14px; }}
td, th {{ border-bottom:1px solid var(--line); padding:6px 8px; text-align:left; vertical-align:top; }}
pre {{ background:var(--code); padding:10px 12px; overflow-x:auto; font-size:12.5px; border-radius:6px; }}
.chart {{ width:100%; height:auto; }} .bar {{ fill:var(--bar); }} .bar.new {{ fill:var(--new); }}
.lbl, .val {{ fill:var(--fg); font-size:13px; }} .note {{ fill:var(--mute); font-size:11.5px; }}
code {{ background:var(--code); padding:1px 4px; border-radius:4px; }}
</style></head><body>
<h1>The tick no longer burns a core under an agent-event stream</h1>
<p class="mute">Vibe Tracks · 2026-11-11 · lane <code>vt/tick-coalesce</code> merged to main (local; not pushed; Stable not promoted)</p>
<p class="verdict"><b>Under a steady stream of agent events, vt serve went from 90 % of a core to 38 %.</b> A pass whose
only news is agent events now recomputes at most every 30 s. Anything a person makes still recomputes in the pass that
finds it. A warm state pass is also ~2.6× faster (15 s → 6 s) because gates no longer scan the whole series.
The live Stable keeps its 77 % until someone presses <i>Make Preview Stable</i>.</p>

<h2>CPU of one vt serve, steady stream</h2>
{bars(CPU, " %", 100)}
<p class="mute">Sandbox: copies of the real spaces (zach, bam, bench-latency), feedback folder and ~/.vibetracks, no sync
credentials (<code>sync.json</code> said <code>signed_out</code>), one fake adapter emitting 5 new beats per 10 s poll.
Old and new ran side by side under the same load: 60 s warm-up, then 300 s measured from <code>/proc/&lt;pid&gt;/stat</code>.</p>

<h2>One warm state pass on the real data</h2>
{bars(PASS, " s", 18)}
{table(["Hotspot (cProfile, cumulative s)", "before", "after"], PROFILE)}
<p class="mute">The rest of the pass is now spread across re-reading and re-parsing files (records, day files,
producer folders). A per-file cache keyed on size and mtime would cut most of it, but it is a bigger change; it is
listed below as left.</p>

<h2>The tick log, same stream</h2>
<p><b>Before</b>: a full apply + state every pass.</p><pre>{html.escape(OLD_LOG)}</pre>
<p><b>After</b>: deferred passes between computes.</p><pre>{html.escape(NEW_LOG)}</pre>

<h2>What computes when</h2>
{table(["Trigger", "Before", "After"], TRIGGERS)}

<h2>Proof</h2>
<ul>
<li><code>tests/test_tick_coalesce.py</code>, committed red first (<code>cd32a60</code>): a steady stream computes at
t = 0, 30, 60 (it was 0, 10, 20, 30, 40). A record, an ask and a watcher wake each compute in their own pass, and a
plain stream pass in between is deferred.</li>
<li>Gate: <b>1885 passed, 1 skipped</b> (pytest, fixtures only). The storybook half was not run: it isn't installed
anywhere on this machine (no <code>node_modules</code>), and this change touches no page code.</li>
<li>Gate output unchanged: the real data computed with the KPI index and again with the full scan patched back in.
<b>444 gates, 0 gate/KPI/timeline leaves differ.</b> The 7 leaves that do differ are live-session fields, which also
differ between two runs of the same code.</li>
</ul>

<h2>Decided for you</h2>
<ul>
<li>The window is 30 s (<code>service.INGEST_STATE_EVERY_S</code>). At 60 s an agent-only stream would cost nothing
beyond the existing once-a-minute floor, but a session's working/idle status could then lag by up to a minute.
To undo it, change the constant.</li>
<li>Merged to main locally, not pushed: origin is public and main is already 348 commits ahead of it.
Undo: <code>git -C /home/bam/vibetracks revert -m 1 &lt;merge&gt;</code>.</li>
</ul>

<h2>Left</h2>
<ul>
<li><b>Promote to Stable</b>: the repo's CLAUDE.md says agents never run <code>sps promote</code> against the real
state, so this is the dock icon's <i>Make Preview Stable</i>. <i>Roll Stable Back</i> returns to release
<code>0ae502892b021c1f</code>.</li>
<li>Next hotspot: file re-reads in state (~6 s of the remaining pass under profiling).</li>
</ul>
</body></html>"""
    OUT.write_text(page, encoding="utf-8")
    print(OUT)


if __name__ == "__main__":
    main()
