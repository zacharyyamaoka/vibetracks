"""Build the Oct 20 "panel" report: test results, live output and processes in three docks (docs/peps/0007,
"Processes") — one self-contained HTML page.

    python3 docs/report/build_bottom_panel_report.py --assets <capture dir> --gates <gates.json> --out <report.html> --lane "branch <name> @ <sha>"

--assets is what docs/report/capture_bottom_panel.py wrote (stills, ``video-<variant>.webm``, ``facts.json``,
``moments.json``); --gates is a JSON list ``[[gate, result, ok], ...]`` of the gate runs. Every number on the page comes from those files;
this script holds only the words that do not change from run to run, and the layout.
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import subprocess
import tempfile
from pathlib import Path

#: The hero's cuts from V1's video: (moment, seconds before it, seconds after it, what it shows).
HERO = [("rerun", 0.2, 2.8, "Re-run on Python tests: the panel slides up on Test results"),
        ("output", 0.0, 4.0, "Output: the run's log streams in"),
        ("results", 0.0, 1.8, "the run ends: failing tests first"),
        ("peek", 0.0, 2.6, "a failing test opens its peek"),
        ("processes", 0.0, 1.6, "Processes"),
        ("stop", 0.2, 3.4, "Stop on a second run: cancelled")]
CLIPS = {"side": [("rerun", 0.0, 3.2), ("peek", -0.4, 2.4), ("stop", 0.2, 3.4)],
         "pill": [("rerun-quiet", 0.0, 2.6), ("rerun", 0.0, 2.8), ("stop", 0.2, 3.2)]}
NAMES = {"panel": "V1 · VS Code panel", "side": "V2 · Claude side panel", "pill": "V3 · Status pill"}

CSS = """
:root{--bg:#fcfcfb;--fg:#1f1e1c;--mut:#6b6862;--line:#e6e3dd;--card:#fff;--acc:#2f6fd8;--ok:#2e7d32;--bad:#c0392b;--chip:#f1efea}
@media (prefers-color-scheme: dark){:root:not([data-theme="light"]){--bg:#0f0f0e;--fg:#ecebe7;--mut:#a29f97;--line:#2a2927;--card:#181817;--acc:#6aa2ff;--ok:#7cc47f;--bad:#ec7e7e;--chip:#232220}}
:root[data-theme="dark"]{--bg:#0f0f0e;--fg:#ecebe7;--mut:#a29f97;--line:#2a2927;--card:#181817;--acc:#6aa2ff;--ok:#7cc47f;--bad:#ec7e7e;--chip:#232220}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1180px;margin:0 auto;padding:28px 16px 80px}h1{font-size:26px;margin:0 0 6px}h2{font-size:19px;margin:38px 0 10px;padding-top:8px;border-top:1px solid var(--line)}
h3{font-size:15px;margin:22px 0 6px}.lede{font-size:16px}.mut{color:var(--mut)}code,pre{font-size:13px;background:var(--chip);border-radius:4px}code{padding:1px 5px}
img,video{max-width:100%;border-radius:8px;border:1px solid var(--line);display:block}figure{margin:12px 0}figcaption{color:var(--mut);font-size:13px;margin-top:6px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(340px,1fr));gap:14px}.grid3{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
@media (max-width:820px){.grid3{grid-template-columns:1fr}}@media (max-width:520px){.grid{grid-template-columns:1fr}}
table{border-collapse:collapse;width:100%;font-size:14px}th,td{border-bottom:1px solid var(--line);padding:7px 8px;text-align:left;vertical-align:top}th{color:var(--mut);font-weight:600}
.tw{overflow-x:auto}.ok{color:var(--ok)}.bad{color:var(--bad)}ul,ol{padding-left:22px}li{margin:4px 0}
.q{background:var(--card);border:1px solid var(--line);border-left:3px solid var(--acc);border-radius:8px;padding:10px 14px;margin:10px 0}
.pick{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px}.pick h3{margin-top:0}
.phones{display:grid;grid-template-columns:repeat(3,minmax(0,220px));gap:12px}@media (max-width:720px){.phones{grid-template-columns:repeat(2,minmax(0,1fr))}}
"""


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


def jpeg(path: Path, width: int = 1000, quality: int = 9) -> str:
    # WHY these sizes: the page carries its own media (it opens offline); stills are JPEG at ~1000 px
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "x.jpg"
        ffmpeg("-i", str(path), "-vf", f"scale='min({width},iw)':-2", "-q:v", str(quality), str(out))
        return "data:image/jpeg;base64," + base64.b64encode(out.read_bytes()).decode()


def still(assets: Path, name: str, caption: str, width: int = 1000) -> str:
    path = assets / f"{name}.png"
    if not path.exists():
        return f'<p class="mut">(no still {html.escape(name)})</p>'
    return f'<figure><img src="{jpeg(path, width)}" alt="{html.escape(caption)}"><figcaption>{html.escape(caption)}</figcaption></figure>'


def cut(video: Path, spans: list[tuple[float, float]], width: int) -> tuple[str, str, float]:
    """The spans of ``video`` joined into one muted mp4 (and a GIF fallback): base64 of each, and its length."""

    with tempfile.TemporaryDirectory() as tmp:
        inputs, chains = [], []
        for n, (start, end) in enumerate(spans):
            inputs += ["-ss", f"{max(0.0, start):.2f}", "-t", f"{end - max(0.0, start):.2f}", "-i", str(video)]
            chains.append(f"[{n}:v]setpts=PTS-STARTPTS,fps=15,scale={width}:-2[v{n}]")
        graph = ";".join(chains) + ";" + "".join(f"[v{n}]" for n in range(len(spans))) + f"concat=n={len(spans)}:v=1[v]"
        mp4 = Path(tmp) / "x.mp4"
        ffmpeg(*inputs, "-filter_complex", graph, "-map", "[v]", "-c:v", "libx264", "-crf", "32", "-preset", "slow",
               "-pix_fmt", "yuv420p", "-an", "-movflags", "+faststart", str(mp4))
        gif = Path(tmp) / "x.gif"
        ffmpeg("-i", str(mp4), "-vf", "fps=1.2,scale=420:-2:flags=lanczos,split[a][b];[a]palettegen=max_colors=32[p];[b][p]paletteuse=dither=none", str(gif))
        length = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(mp4)],
                                      capture_output=True, text=True, check=True).stdout.strip() or 0)
        return base64.b64encode(mp4.read_bytes()).decode(), base64.b64encode(gif.read_bytes()).decode(), length


def video(assets: Path, variant: str, cuts: list, caption: str, width: int) -> str:
    moments = json.loads((assets / "moments.json").read_text()).get(variant, {})
    source = assets / f"video-{variant}.webm"
    spans = [(moments[c[0]] - c[1], moments[c[0]] + c[2]) for c in cuts if c[0] in moments]
    if not source.exists() or not spans:
        return f'<p class="mut">(no video for {html.escape(variant)})</p>'
    mp4, gif, length = cut(source, spans, width)
    return (f'<figure><video controls muted loop autoplay playsinline src="data:video/mp4;base64,{mp4}">'
            f'<img src="data:image/gif;base64,{gif}" alt="{html.escape(caption)}"></video>'
            f'<figcaption>{html.escape(caption)} · {length:.1f} s, real time, cut between moments (the waits for the suites are left out).</figcaption></figure>')


def yes(good) -> str:
    return '<b class="ok">pass</b>' if good else '<b class="bad">FAIL</b>'


def acceptance(facts: dict) -> str:
    rows = []
    for v in ("panel", "side", "pill"):
        f = facts.get(v)
        if not f:
            continue
        r = f["a1_rect"]
        place = (f"panel x {r['panel']['left']}–{r['panel']['right']} of {r['vw']}; main from {r['main']['left']}; sidebar to {r['side']['right']}"
                 if v == "panel" else f"docked right: x {r['panel']['left']}–{r['panel']['right']}, y {r['panel']['top']}–{r['panel']['bottom']}"
                 if v == "side" else f"pill at x {r['pill']['left']}, popover x {r['box']['left']}–{r['box']['right']} (main from {r['main']['left']})")
        extra = f"; never opened before, a run start left it closed ({html.escape(f['a1_quiet']['pill'])})" if v == "pill" else ""
        rows.append((v, "1 · Re-run shows it within 500 ms, Test results in front, over the main area",
                     f"{f['a1_ms']} ms, tab {f['a1_tab']}; {place}{extra}", f["a1_ok"]))
        if "a2" in f:
            a2 = f["a2"]
            rows.append((v, "2 · Output grows while it runs; the offset answers only new bytes",
                         f"log length {a2['log_chars']} at ~1.3 s steps; offset {a2['offset']['size']} → body from {a2['offset']['start']}, "
                         f"{a2['offset']['new_bytes']:,} new bytes, equal to the log's next stretch: {a2['offset']['only_new']}", a2["ok"]))
        if "a3" in f:
            a3 = f["a3"]
            c = a3["spec_run_counts"]
            rows.append((v, "3 · Test results = /spec/run counts, failing first; a failing test opens its peek",
                         f"panel “{html.escape(a3['panel_counts'])}”; /spec/run {c.get('passed')} passed, {c.get('failed')} failed; "
                         f"first rows {', '.join(a3['order_head'][:7])}; peek says {html.escape(a3['peek_state'])}", a3["ok"] and a3["failing_first"]))
        if "a4" in f:
            a4 = f["a4"]
            rows.append((v, "4 · Processes: final state and duration; a second run newest first",
                         f"{a4['first_row']['state']}, {html.escape(a4['first_row']['time'])}; rows now {', '.join(x[-6:] for x in a4['rows_now'][:3])} "
                         f"(second {a4['second_run'][-6:]}, first {a4['first_run'][-6:]})", a4["ok"]))
        a5 = f["a5"]
        rows.append((v, "5 · Stop ends it cancelled within 5 s; the partial log stays",
                     f"{a5['state']} in {a5['seconds']} s; log {a5['log_bytes']:,} bytes, says CANCELLED: {a5['log_says_cancelled']}; "
                     f"no result row: {a5['no_row']}", a5["within_5s"] and a5["log_says_cancelled"]))
        j = f["a6_ctrlj"]
        rows.append((v, "6 · Ctrl+J toggles", f"open {j['before']} → {j['after_one']} → {j['after_two']}", j["ok"]))
        if "a6_sash" in f:
            s = f["a6_sash"]
            rows.append((v, "6 · the sash resizes; the size survives a reload",
                         f"{'width' if v == 'side' else 'height'} {s['before']} → {s['after_drag']} px, after reload {s['after_reload']} (rect {s['rect_after_reload']})", s["ok"]))
        if "a6_max" in f:
            m = f["a6_max"]
            rows.append((v, "6 · maximize fills the main area",
                         f"panel x {m['panel']['left']}–{m['panel']['right']}, y {m['panel']['top']}–{m['panel']['bottom']}; main from x {m['main']['left']}", m["ok"]))
        e = f["a6_esc"]
        rows.append((v, "6 · Esc: the peek first, then the panel",
                     f"open with peek: panel {e['opened']['panel']}; Esc → peek closed, panel {e['after_esc_1']['panel']}; Esc → panel {e['after_esc_2']['panel']}", e["ok"]))
        k = f["a7"]
        rows.append((v, "7 · same node across a 10 s poll and a trip to another track",
                     f"after poll {k['same_node_after_poll']}; on {html.escape(str(k['other_track']))} {k['same_node_on_other_track']}; back {k['same_node_back']}", k["ok"]))
        if "a8" in f or "phone" in f:
            p = f.get("a8") or f["phone"]
            box = p.get("panel") or p.get("box")
            rows.append((v, "8 · 390 px: full width, no sideways scroll",
                         f"x {box['left']}–{box['right']} of {p['vw']}; page scroll width {p['scrollW']}", p["ok"]))
        rows.append((v, "9 · no console errors", f"{len(f['a9_errors'])} errors" + (f": {html.escape('; '.join(f['a9_errors'])[:300])}" if f["a9_errors"] else ""), f["a9_ok"]))
    body = "".join(f"<tr><td>{NAMES[v].split(' · ')[0]}</td><td>{what}</td><td>{how}</td><td>{yes(ok)}</td></tr>" for v, what, how, ok in rows)
    passed = sum(1 for *_, ok in rows if ok)
    return (f'<p>{passed} of {len(rows)} measured checks pass, from <code>docs/report/capture_bottom_panel.py</code> on the real Vibe Tracks track '
            f'(real spec runs on this lane).</p><div class="tw"><table><tr><th>Dock</th><th>Check</th><th>Measured</th><th></th></tr>{body}</table></div>')


def chips(facts: dict) -> str:
    rows = facts.get("chip") or {}
    if not rows:
        return ""
    body = "".join(f"<tr><td>{NAMES[k.split('@')[0]].split(' · ')[0]} @ {k.split('@')[1]}</td><td>{yes(v['proto_clear_of_chip'] and v['proto_inside'])}</td>"
                   f"<td>{'clear' if v['chip_clear_of_panel'] else 'over the panel’s bottom-right corner'}</td>"
                   f"<td class=\"mut\">drop-down {v['proto']}; chip {v['chip']}</td></tr>" for k, v in rows.items())
    return ('<h3>The Prototype drop-down and the Stable/Preview chip</h3><p>The real chip bundle mounted over a mocked status (as '
            '<code>tests/browser/home_sidebar_notion.py</code> does), every dock open, at 1280 and 390.</p>'
            f'<div class="tw"><table><tr><th>Dock</th><th>Drop-down clear of the chip, on screen</th><th>The chip vs the open panel</th><th>Rects</th></tr>{body}</table></div>')


STOCK = [
    ("Output rendering", "none (a run's log was a link to plain text)",
     "<b>ansi_up 6.0.6</b> (npm <code>ansi_up</code>, MIT), vendored unchanged at <code>static/vendor/ansi_up/</code> with its LICENSE; a <code>&lt;pre&gt;</code>",
     "ANSI colours mapped to the page's tokens (light and dark); HTML escaped; loaded lazily; stripped escapes if it cannot load. "
     "Rejected: <b>@xterm/xterm 6.0.0</b> (MIT) + addon-search: 489 KB for a terminal emulator a line log does not need"),
    ("Find in Output", "none", "the browser's <b>CSS Custom Highlight API</b> (<code>CSS.highlights</code>, <code>::highlight()</code>)",
     "Ctrl+F inside the panel; n of m; Enter / Shift+Enter; Esc closes the find first; the log's markup is never rewritten"),
    ("The sash", "none", "native <b>Pointer Events</b> with pointer capture (~40 lines); no split library",
     "Drag, arrow keys (Shift for 64 px), double-click resets; clamped; remembered (localStorage in try/catch)"),
    ("Incremental log", "<code>GET /spec/log</code> sent the last 512 KB each time",
     "HTTP byte offsets: <code>&amp;offset=</code> with <code>X-Log-Start</code> / <code>X-Log-Size</code>; a streaming <code>TextDecoder</code>",
     "Only new bytes per poll; a UTF-8 character split across reads decodes whole; a replaced file restarts from 0"),
    ("Stop", "none", "POSIX process groups: <code>os.killpg</code> SIGTERM, then SIGKILL; the runner's SIGTERM handler sets a flag",
     "The suite running is stopped, its partial log kept, no row written; the record says cancelled"),
    ("Process list", "none", "one JSON file per process (atomic <code>os.replace</code>), read by a GET mount", "A new runner kind appears without UI changes"),
    ("Tabs, dots, buttons", "home.css / spec.css", "unchanged (stock seam): the home's tokens and Claude's working dot", "Dark / light / pinned theme follow the page"),
    ("Test peek", "spec.js's check peek (0007) in VT.peek (0006)", "unchanged (stock seam)", "A test in the panel opens the same peek the Spec tree opens"),
]

VSCODE = [
    ("Where it sits", "Under the editor area, beside (not under) the side bar", "V1: across the main area; its left edge is the main area's, measured each render"),
    ("Title row", "35 px; tabs in small caps (PROBLEMS, OUTPUT, DEBUG CONSOLE, TERMINAL, PORTS); the active one underlined; count badges", "TEST RESULTS · OUTPUT · PROCESSES, 11 px caps, 1 px underline, badges (failing tests, channels, running)"),
    ("Right-hand actions", "Maximize Panel Size (a chevron up; down to restore), Close Panel (×)", "The same two, with VS Code's titles"),
    ("Resize", "A 4 px sash on the top edge, highlighted on hover", "The same, in the accent colour; arrow keys too"),
    ("Toggle", "Ctrl+J (⌘J), workbench.action.togglePanel", "Ctrl+J / ⌘J (the page takes it from Chrome's Downloads)"),
    ("Opens on a test run", "testing.openTesting = openOnTestStart: the Test Results view comes up when a run starts", "Re-run opens it on Test results; never takes the keyboard from a field"),
    ("Output", "A channel drop-down; Filter; Turn Auto Scrolling Off (a lock); Clear Output; Ctrl+F finds", "Channel per process; find; the lock; clear; scrolled up, it stops following"),
    ("Esc", "Closes the innermost widget first", "Lightbox, card, full screen, pivot, peek, popover, drawer, then the panel"),
]


def build(assets: Path, gates_file: Path, out: Path, lane: str) -> None:
    facts = json.loads((assets / "facts.json").read_text())
    gates = json.loads(gates_file.read_text())
    stock = "".join(f"<tr><td>{a}</td><td>{b}</td><td>{c}</td><td>{d}</td></tr>" for a, b, c, d in STOCK)
    vscode = "".join(f"<tr><td>{a}</td><td>{html.escape(b)}</td><td>{html.escape(c)}</td></tr>" for a, b, c in VSCODE)
    gate_rows = "".join(f"<tr><td>{html.escape(g)}</td><td>{html.escape(r)}</td><td>{yes(ok)}</td></tr>" for g, r, ok in gates)
    hero = video(assets, "panel", HERO, "V1 · VS Code panel on the real Vibe Tracks track: " + "; ".join(h[3] for h in HERO), 1100)
    clip2 = video(assets, "side", CLIPS["side"], "V2 · Claude side panel: Re-run, the peek opens on top, Stop in Background tasks", 900)
    clip3 = video(assets, "pill", CLIPS["pill"], "V3 · Status pill: a run before it was ever opened (the pill only), then after (it opens), then Stop", 900)
    compare = "".join(f'<div>{still(assets, f"{v}-{name}", f"{NAMES[v]}: {what}", 700)}</div>'
                      for v, name, what in (("panel", "results", "a failing run, failing first"), ("side", "results", "Results above, Background tasks below"),
                                            ("pill", "opened", "the popover over the pill")))
    phones = "".join(f'<div>{still(assets, f"{v}-phone", f"{NAMES[v]} at 390 px", 390)}</div>' for v in ("panel", "side", "pill"))
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Vibe Tracks panel</title><style>{CSS}</style></head><body><main>
<h1>Test results, output and processes in a panel</h1>
<p class="lede"><b>Re-run now opens a VS Code-style panel with the run's results, its live log and every process, with Stop.</b> Three docks over the
same contents, switchable live from the bottom-right <i>Prototype</i> drop-down: V1 VS Code panel (the default), V2 Claude side panel, V3 status pill.
On {html.escape(lane)}, not merged.</p>
<div class="q">Zach, Oct 20: “When I run tests, I think it would be cool if a bottom panel popped up like in an IDE that showed the results, and potentially
as you run different processes you would see them there.” Then: “Or possibly you use the side panel style of Claude... maybe you can make mockups for both
and other options.”</div>

<h2>Hero · V1, the VS Code panel</h2>
{hero}

<h2>The other two docks</h2>
<div class="grid"><div>{clip2}</div><div>{clip3}</div></div>

<h2>Side by side</h2>
<div class="grid3">{compare}</div>
<h3>At 390 px</h3>
<div class="phones">{phones}</div>

<h2>Pick one</h2>
<div class="grid">
<div class="pick"><h3>V1 · VS Code panel (default)</h3><ul><li>The reference you named: Ctrl+J, the sash, maximize, Output's channel, lock and clear work as they do there.</li>
<li>Full width for a log: test output rarely wraps.</li><li>Costs the bottom third while open; the page makes room above it.</li></ul></div>
<div class="pick"><h3>V2 · Claude side panel</h3><ul><li>Claude Desktop's look: Results · Output +, Background tasks with live elapsed time, a square stop and “N finished”.</li>
<li>The side peek opens on top of it and covers it fully (measured), so they never half-overlap; Esc returns to the panel as it was.</li>
<li>Narrower (≤ 45 % of the window): logs wrap; the page loses its right side while open.</li></ul></div>
<div class="pick"><h3>V3 · Status pill</h3><ul><li>The calmest: one line at the foot of the page (“Running · clank · 0:07”, “723 passed · 6 failed · 2 min ago”).</li>
<li>Opens a compact popover; a run start opens it only after you have opened it once.</li><li>Too small for reading a long log; best as the closed state of V1 or V2.</li></ul></div>
</div>
<p><b>My pick: V1</b>, because it's the reference you named and a log needs the width. V3's pill could become V1's closed state later. If you say nothing,
V1 stays the default and the drop-down stays until you choose.</p>

<h2>Acceptance, measured</h2>
{acceptance(facts)}
{chips(facts)}

<h2>VS Code's panel, and what is kept</h2>
<p class="mut">VS Code's panel described from its documented behaviour and default settings (no screenshot copied).</p>
<div class="tw"><table><tr><th></th><th>VS Code</th><th>Here</th></tr>{vscode}</table></div>
<div class="grid">{still(assets, "panel-output", "V1 · Output following a running log, its channel picker, find, the scroll lock and clear", 900)}
{still(assets, "panel-processes-two", "V1 · Processes: the second run listed first", 900)}
{still(assets, "panel-maximized", "V1 · maximized: the main area", 900)}
{still(assets, "side-peek", "V2 · the peek on top of the side panel, covering it", 900)}</div>

<h2>Stock parts</h2>
<div class="tw"><table><tr><th>Element</th><th>Today</th><th>Off-the-shelf part</th><th>Behaviour that must survive</th></tr>{stock}</table></div>

<h2>The backend contract (PEP 0007, “Processes”)</h2>
<ul><li><code>GET /processes</code> → <code>[{{id, kind, label, track, state, started_at, ended_at, log_url, results_url, cancel}}]</code>, newest first, from one JSON file
per process under <code>$VIBETRACKS_SPEC_HOME/_processes/</code>; a later runner appears by writing its own record.</li>
<li><code>GET /spec/log?track=&amp;process=&amp;offset=</code> only the new bytes (<code>X-Log-Start</code>, <code>X-Log-Size</code>); <code>GET /spec/results?track=&amp;process=</code> the run so far.</li>
<li><code>POST /spec-run {{track, action: "cancel"}}</code>: SIGTERM to the runner's group; 409 when idle; 403 from another site.</li></ul>

<h2>Gates</h2>
<div class="tw"><table><tr><th>Gate</th><th>Result</th><th></th></tr>{gate_rows}</table></div>

<h2>Needs you</h2>
<ul><li><b>Which dock?</b> Recommendation V1; default if you say nothing: V1, drop-down kept.</li>
<li><b>The Stable/Preview chip sits over the open panel's bottom-right corner</b> (V1 and V2, measured above). The lists leave 44 px at their foot so the
last row scrolls clear of it. The real fix is one line in <code>stable-preview.json</code>, which this lane does not own:
<code>"avoid": ["[data-testid=\\"shadcn-status-bar\\"]", "vt-panel[data-open=\\"1\\"][data-dock=\\"panel\\"]"]</code>; the chip then sits above V1, as the
drop-down does. V2 is full height, so “above” cannot apply to it; there the chip keeps covering the card's last row unless the switcher learns a left offset.</li></ul>
</main></body></html>"""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    print(f"{out} · {out.stat().st_size / 1e6:.2f} MB")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--assets", required=True)
    parser.add_argument("--gates", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--lane", required=True, help="where the work lives, e.g. branch <name> @ <sha>")
    args = parser.parse_args()
    build(Path(args.assets), Path(args.gates), Path(args.out), args.lane)


if __name__ == "__main__":
    main()
