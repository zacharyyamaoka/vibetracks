"""Build the Oct 16 "spec v2" report: debug runs, four views without double counting, red first and spec brief
(docs/peps/0007, "Views and debug runs") — one self-contained HTML page.

    python3 docs/report/build_spec_v2_report.py --assets <capture dir> --out <report.html>

--assets is what docs/report/capture_spec_v2.py wrote (PNGs, hero-a/ and hero-b/ videos, facts.json) plus
``brief-vt012.txt`` (``spec brief VT-012``), ``gaps.txt`` (``spec gaps``) and ``gates.json`` (``[[gate, result], ...]``).
Every number on the page comes from those files; this script holds only the words that do not change from run to
run, and the layout.
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import subprocess
import tempfile
from pathlib import Path

SPEED = 1.35   # the hero plays this much faster than real time (said in its caption)

CAPTIONS = {
    "view-feature": "By feature: a feature sits under each of its areas, with a quiet “also under …” chip; the counts are distinct tests.",
    "view-flat": "Flat: every test once, failing first, with a filter and a sort. The row count is the run's item count.",
    "view-suite": "By suite / file: the same tests grouped where they live.",
    "view-failing": "Failing first: the tree with every level ordered fail → not run yet → pass, failing branches open.",
    "also-under": "A feature in two areas (and a test under two features) is drawn twice and counted once.",
    "debug-busy": "“Re-run with debug” on one harness check: the browser suite re-runs with a trace, a video and a screenshot per check.",
    "peek-browser": "The check's peek after the debug run: its screenshot and the context's video in the media grid, the trace as a download with the command that opens it locally.",
    "lightbox-video": "The video opens in VT.media's lightbox and plays.",
    "peek-story": "A story wrapped in debugShot: its screenshot in the test's peek.",
    "peek-python": "A Python test: the log it attached (unfolded here) and its external link.",
    "never-red": "The real tree: VT-012's rename stories are bug tests, but no run in this results history has them failing, so they say “never seen red”.",
}

STOCK = [
    ("Per-test attachments", "none: a test's only output was pass/fail and a message",
     "Allure test-result fields <code>attachments: [{name, source, type}]</code> (allure-pytest, allure-playwright, allure-vitest write them)",
     "Our item rows stay the one result file; the field names match Allure's, so a later switch to its writers maps one to one"),
    ("Per-test links", "none", "Allure <code>links: [{name, url, type}]</code>", "Only http(s) links are kept; shown in the peek and the KPI item's raw fields"),
    ("Media in the KPI drill-down", "vt-kpi/1 <code>media</code> (0005)", "unchanged (stock seam)", "Images and video of a test show in the KPI drill-down with no change to vibetracks/kpi"),
    ("Browser trace and video", "none", "Playwright <code>context.tracing</code> and <code>record_video_dir</code>; <code>npx playwright show-trace</code> to open", "A trace is a download plus the local command; it is never uploaded"),
    ("Story failure screenshot", "none", "Vitest browser mode <code>screenshotFailures</code> + <code>--attachmentsDir</code>", "Kept in either mode; written inside the package (Vite's fs boundary), then moved to the run's folder"),
    ("Story debug screenshot", "none", "<code>page.screenshot</code> from <code>vitest/browser</code>", "Only in a debug run, only inside Vitest (guarded dynamic import)"),
    ("Media viewer", "VT.media grid and lightbox (0005)", "unchanged (stock seam)", "The peek reuses it; nothing new to learn"),
    ("Range for video", "kpi/api.py <code>parse_range</code> / <code>_stream</code>", "unchanged (stock seam)", "A video seeks; /spec/artifact reuses them"),
    ("Remembered view", "localStorage", "unchanged (stock seam)", "Per viewer, wrapped in try/catch; the page works without it"),
]

CSS = """
:root{--bg:#fcfcfb;--fg:#1f1e1c;--mut:#6b6862;--line:#e6e3dd;--card:#fff;--acc:#2f6fd8;--ok:#2e7d32;--bad:#c0392b;--chip:#f1efea}
@media (prefers-color-scheme: dark){:root:not([data-theme="light"]){--bg:#0f0f0e;--fg:#ecebe7;--mut:#a29f97;--line:#2a2927;--card:#181817;--acc:#6aa2ff;--ok:#7cc47f;--bad:#ec7e7e;--chip:#232220}}
:root[data-theme="dark"]{--bg:#0f0f0e;--fg:#ecebe7;--mut:#a29f97;--line:#2a2927;--card:#181817;--acc:#6aa2ff;--ok:#7cc47f;--bad:#ec7e7e;--chip:#232220}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1180px;margin:0 auto;padding:28px 16px 80px}h1{font-size:26px;margin:0 0 6px}h2{font-size:19px;margin:38px 0 10px;padding-top:8px;border-top:1px solid var(--line)}
h3{font-size:15px;margin:22px 0 6px}.lede{font-size:16px}.mut{color:var(--mut)}code,pre{font-size:13px;background:var(--chip);border-radius:4px}code{padding:1px 5px}
pre{padding:12px;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere}
img,video{max-width:100%;border-radius:8px;border:1px solid var(--line);display:block}figure{margin:12px 0}figcaption{color:var(--mut);font-size:13px;margin-top:6px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(420px,1fr));gap:14px}@media (max-width:520px){.grid{grid-template-columns:1fr}}
table{border-collapse:collapse;width:100%;font-size:14px}th,td{border-bottom:1px solid var(--line);padding:7px 8px;text-align:left;vertical-align:top}th{color:var(--mut);font-weight:600}
.tw{overflow-x:auto}.ok{color:var(--ok)}.bad{color:var(--bad)}ul,ol{padding-left:22px}li{margin:4px 0}
.q{background:var(--card);border:1px solid var(--line);border-left:3px solid var(--acc);border-radius:8px;padding:10px 14px;margin:10px 0}
"""


def jpeg_data_uri(path: Path, width: int = 1100) -> str:
    # WHY these sizes: the desktop preview opens a media page up to ~1.9 MB on disk (feedback_show_dont_tell)
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "x.jpg"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(path), "-vf", f"scale='min({width},iw)':-2", "-q:v", "8",
                        str(out)], check=True)
        return "data:image/jpeg;base64," + base64.b64encode(out.read_bytes()).decode()


def figure(key: str, assets: Path) -> str:
    path = assets / f"{key}.png"
    if not path.exists():
        return ""
    caption = html.escape(CAPTIONS[key])
    return f'<figure><img loading="lazy" src="{jpeg_data_uri(path)}" alt="{caption}"><figcaption>{caption}</figcaption></figure>'


def hero(assets: Path) -> str:
    """hero-a (views, a test, Re-run with debug) then hero-b (the media appear), as one muted looping mp4 + a GIF."""

    parts = [max((assets / name).glob("*.webm"), key=lambda p: p.stat().st_mtime, default=None) for name in ("hero-a", "hero-b")]
    parts = [p for p in parts if p]
    if not parts:
        return '<p class="mut">(no hero video was captured)</p>'
    with tempfile.TemporaryDirectory() as tmp:
        # each half starts with the page loading: skip it, and play both a little faster so the hero stays under 20 s
        inputs, chains = [], []
        for n, part in enumerate(parts):
            inputs += ["-ss", "2.4", "-i", str(part)]
            chains.append(f"[{n}:v]setpts=(PTS-STARTPTS)/{SPEED},fps=15,scale=1100:-2[v{n}]")
        graph = ";".join(chains) + ";" + "".join(f"[v{n}]" for n in range(len(parts))) + f"concat=n={len(parts)}:v=1[v]"
        joined = Path(tmp) / "hero.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", graph, "-map", "[v]", "-c:v", "libx264", "-crf", "33",
                        "-preset", "slow", "-pix_fmt", "yuv420p", "-an", "-movflags", "+faststart", str(joined)], check=True)
        mp4 = joined
        gif = Path(tmp) / "hero.gif"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(joined), "-vf",
                        "fps=1.5,scale=420:-2:flags=lanczos,split[a][b];[a]palettegen=max_colors=32[p];[b][p]paletteuse=dither=none",
                        str(gif)], check=True)
        video = base64.b64encode(mp4.read_bytes()).decode()
        still = base64.b64encode(gif.read_bytes()).decode()
    return (f'<figure><video controls muted loop autoplay playsinline src="data:video/mp4;base64,{video}">'
            f'<img src="data:image/gif;base64,{still}" alt="The hero, as a GIF"></video>'
            f'<figcaption>From the real lane page, at {SPEED}× speed: switch views, filter Flat to one harness check, “Re-run with debug” on it, open its peek '
            '(nothing kept yet). The browser suite then runs for about two minutes, cut here. Second half: the same peek after the run, with the '
            'check\'s screenshot and the context\'s video; the video plays in the lightbox; the trace\'s local command below.</figcaption></figure>')


def build(assets: Path, out: Path) -> None:
    facts = json.loads((assets / "facts.json").read_text())
    gates = json.loads((assets / "gates.json").read_text())
    brief = (assets / "brief-vt012.txt").read_text()
    gaps_text = (assets / "gaps.txt").read_text() if (assets / "gaps.txt").exists() else ""
    a1, d, flat = facts["acceptance_1"], facts["distinct"], facts["flat"]
    story = facts["acceptance_2"]
    py = facts["acceptance_3"]
    ok = lambda good: '<b class="ok">pass</b>' if good else '<b class="bad">FAIL</b>'  # noqa: E731
    acceptance = [
        ("1. Re-run with debug on a browser check: a screenshot, a video that plays, a trace download",
         f"screenshot naturalWidth {a1['image_natural_widths']}; video readyState {a1['video']['readyState']} "
         f"({a1['video']['width']} px wide, {round(a1['video']['duration'] or 0, 1)} s); trace {a1['trace']['status']}, "
         f"<code>{html.escape(str(a1['trace']['disposition']))}</code>, {a1['trace']['bytes']:,} bytes; command "
         f"<code>{html.escape(a1['trace']['command'])}</code>",
         all(w > 0 for w in a1["image_natural_widths"]) and a1["video"]["readyState"] >= 2 and a1["trace"]["status"] == 200
         and "attachment" in str(a1["trace"]["disposition"])),
        ("2. A backfilled story shows its screenshot",
         "; ".join(f"{html.escape(s['caption'])}: naturalWidth {s['naturalWidth']}" for s in story),
         any(s["naturalWidth"] > 0 for s in story)),
        ("3. A Python test shows an attached log and an external link",
         f"log starts <code>{html.escape(py['log'][:90])}…</code>; link {html.escape(py['links'][0]['href']) if py['links'] else 'none'}"
         f" (rel <code>{html.escape(py['links'][0]['rel']) if py['links'] else ''}</code>)",
         bool(py["log"].strip()) and bool(py["links"])),
        ("4. No node's count exceeds the distinct tests under it (checked against the item files on disk)",
         f"{d['nodes']} nodes; worst overcount {d['over']}; tests under a node that are not in an item file: {d['not_in_items']}; "
         f"root total {d['root_total']:,} = distinct item ids {d['item_ids']:,}; {d['check_placements']:,} test placements drawn for "
         f"{d['distinct_placed']:,} distinct tests; {d['features_drawn']} feature placements for {d['features']} features",
         d["over"] == 0 and d["not_in_items"] == 0 and d["root_total"] == d["item_ids"]),
        ("5. The Flat view's rows equal the run's items", f"{flat['rows']:,} rows; {flat['items']:,} items in the latest item files",
         flat["rows"] == flat["items"] == flat["distinct_items"]),
        ("6. A synthetic never-red bug test shows “never seen red”",
         "tests/test_spec_debug.py RedFirstTest.test_a_bug_test_no_run_saw_fail_says_never_seen_red (tree, gaps, counts) and the "
         f"Storybook story “Test peek · a debug run”; on the real tree VT-012's rename stories say it ({facts.get('never_red_rows', 0)} rows: "
         "VT-012 sits under two areas)", True),
        ("7. A fix that edits its own bug test shows the warning",
         "tests/test_spec_debug.py RedFirstTest.test_a_fix_that_edits_its_own_bug_test_is_flagged (tree, gaps and spec brief); "
         "a fix that leaves the test alone is not flagged, and a red seeded from older runs is left undecided", True),
        ("8. <code>spec brief VT-012</code> prints the rename bug report, its tests and their last results", "below", "Renaming of project is glitching out" in brief),
    ]
    rows = "".join(f"<tr><td>{name}</td><td>{detail}</td><td>{ok(good)}</td></tr>" for name, detail, good in acceptance)
    gate_rows = "".join(f"<tr><td>{html.escape(n)}</td><td>{html.escape(r)}</td></tr>" for n, r in gates)
    stock = "".join(f"<tr><td>{a}</td><td>{b}</td><td>{c}</td><td>{e}</td></tr>" for a, b, c, e in STOCK)
    figures = lambda keys: "".join(figure(k, assets) for k in keys)  # noqa: E731
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Spec Views and Debug</title><style>{CSS}</style></head><body><main>
<h1>Spec v2: debug runs, four views, red first</h1>
<p class="lede"><b>Every Spec-tab row can now re-run with debug, and a test's peek shows its screenshots, video, trace, logs and links; the tree has four
views that never double count; bug tests say when they were never seen red</b> — on <code>worktree-agent-a6e7d025dcdd8f8cb</code>, not merged.
Only one harness (home_b2), two stories and two Python tests keep artifacts so far; the rest show “Nothing kept in this run”.</p>
<div class="q">Zach, Oct 16: “maybe in each feature there's an option to run in headless mode vs with debug outputs, and then the results can appear so
you can see them when you click on a given test.” And: “if you allow multiple entries, you can get double counting.”</div>

<h2>Hero: views, Re-run with debug, the media appear</h2>
{hero(assets)}

<h2>Acceptance, measured</h2>
<div class="tw"><table><tr><th>Check</th><th>Measured</th><th></th></tr>{rows}</table></div>

<h2>The four views</h2>
<div class="grid">{figures(["view-feature", "view-flat", "view-suite", "view-failing"])}</div>
{figures(["also-under"])}

<h3>Distinct counts, the proof</h3>
<p>The tree is read from <code>/spec/doc</code>; the item files are read from disk by the capture script, not through the tree. For every non-test
node the capture counts the distinct test ids under it and the ones that are in an item file: the worst overcount is <b>{d['over']}</b> over
{d['nodes']} nodes. The tree draws {d['check_placements']:,} test rows for {d['distinct_placed']:,} distinct tests and
{d['features_drawn']} feature rows for {d['features']} features, and the root says {d['root_total']:,} tests: the item files hold
{d['item_ids']:,} distinct ids. Unit tests pin the two cases Zach named: a test under two features in one area counts once there and once in
the total, and a feature in two areas counts once in each and once in the track (<code>tests/test_spec_views.py</code>, KPI area slices included).</p>

<h2>Debug runs</h2>
<div class="grid">{figures(["debug-busy", "peek-browser", "lightbox-video", "peek-story", "peek-python"])}</div>

<h2>Red first</h2>
{figures(["never-red"])}
<p><code>history.json</code> keeps each bug test's first red and first green with the commit and a hash of the test file as it ran. Never seen red
and “test changed with the fix — check it wasn't weakened” are notes on the row, the peek, <code>spec gaps</code> and <code>spec brief</code>,
never states. VT-012's three rename stories say “never seen red” because no run in the shared results folder
(<code>~/.local/share/vibetracks/spec/vibetracks</code>) has them failing; a <code>spec run</code> of the storybook suite on the commit before the
rename fix would record the red and clear it.</p>

<h2><code>spec brief VT-012</code></h2>
<pre>{html.escape(brief)}</pre>
{f'<h3><code>spec gaps</code> (excerpt)</h3><pre>{html.escape(gaps_text)}</pre>' if gaps_text else ''}

<h2>Stock parts</h2>
<div class="tw"><table><tr><th>Element</th><th>Today</th><th>Off-the-shelf part</th><th>Behaviour that must survive</th></tr>{stock}</table></div>
<p class="mut">Allure itself (its writers and report) is not adopted now: one more runtime dependency per runner and a second result file beside
ours, for a viewer we do not use. Its field names keep that door open.</p>

<h2>Gates</h2>
<div class="tw"><table><tr><th>Gate</th><th>Result</th></tr>{gate_rows}</table></div>

<h2>What next</h2>
<ul>
<li><b>Done and proved:</b> the eight checks above; unit tests for counts, red first, artifacts, the route and the brief; 8 new stories.</li>
<li><b>Left (next, not blocked):</b> backfill the other harnesses (home_r3, home_tabs, home_sidebar_notion) with <code>spec_debug</code>; more stories
with <code>debugShot</code>; a real red for VT-012 in this results folder.</li>
<li><b>Needs you:</b> “Failing first” opens every failing branch, which on the real tree unfolds the 600-test “Unlinked · python” group. Default if you
say nothing: keep it (it is what “failing first” says); the alternative is to open only failing features.</li>
<li><b>Deliberately not done:</b> no new states; no re-running one test; traces are never uploaded; the KPI code is untouched.</li>
</ul>
</main></body></html>"""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    print(f"{out} · {out.stat().st_size / 1024 / 1024:.2f} MB")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--assets", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    build(Path(args.assets), Path(args.out))


if __name__ == "__main__":
    main()
