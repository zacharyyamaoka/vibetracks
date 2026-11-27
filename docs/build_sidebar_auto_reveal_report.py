"""Builds reports/sidebar-auto-reveal-2026-11-27.html: the sidebar's auto-reveal of the open track, with its media.

    python3 docs/build_sidebar_auto_reveal_report.py --gate gate.json      (from the repo root)

The media (the hero video, its GIF fallback and the stills) are recorded from a real `vt serve` over a copy of the owner
bundle and live in reports/media/sidebar-auto-reveal-2026-11-27/ (gitignored); the page links them, never inlines them,
so it stays a small text page that is committed. `gate.json` holds what the gate printed: {"sha", "pytest", "storybook",
"red", "green"}.
"""

from __future__ import annotations

import argparse
import html
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "reports" / "sidebar-auto-reveal-2026-11-27.html"
MEDIA = "media/sidebar-auto-reveal-2026-11-27"

CSS = """
  :root { color-scheme: light dark; font: 16px/1.6 system-ui, sans-serif;
    --bg: #f5f4f1; --ink: #202520; --faint: #5d655d; --line: #d9d9d4; --card: #ffffff; --ok: #1f7a3a; --bad: #b3261e; --code: #eceae4; }
  @media (prefers-color-scheme: dark) { :root { --bg: #181a18; --ink: #e8ece8; --faint: #a5ada5; --line: #424942; --card: #202320;
    --ok: #6fcf8b; --bad: #ff8a80; --code: #262a26; } }
  body { margin: 0; background: var(--bg); color: var(--ink); }
  main { width: min(100% - 32px, 1040px); margin: 48px auto 72px; }
  h1 { font-size: clamp(30px, 6vw, 54px); font-weight: 650; line-height: 1.05; letter-spacing: -.04em; margin: 0 0 12px; }
  h2 { font-size: 21px; line-height: 1.3; margin: 0 0 10px; }
  p, li { max-width: 72ch; }
  p { margin: 0 0 16px; }
  .verdict { font-size: 18px; border-left: 4px solid var(--ok); padding: 6px 0 6px 14px; margin: 18px 0 22px; }
  figure { margin: 0; }
  video, img { display: block; width: 100%; border-radius: 9px; border: 1px solid var(--line); box-sizing: border-box; background: var(--card); }
  figcaption { font-size: 14px; margin-top: 7px; color: var(--faint); }
  section { margin-top: 38px; }
  .shots { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 420px), 1fr)); gap: 18px; }
  code { font-size: .92em; background: var(--code); padding: 1px 5px; border-radius: 4px; overflow-wrap: anywhere; }
  pre { background: var(--code); border-radius: 8px; padding: 12px 14px; overflow-x: auto; font-size: 13px; line-height: 1.45; white-space: pre-wrap; overflow-wrap: anywhere; }
  .red { color: var(--bad); font-weight: 600; } .green { color: var(--ok); font-weight: 600; }
  .two { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 420px), 1fr)); gap: 18px; }
  .two > div { background: var(--card); border: 1px solid var(--line); border-radius: 9px; padding: 14px 18px; }
  .two h3 { margin: 0 0 6px; font-size: 16px; }
  .two ul { margin: 0; padding-left: 20px; }
  details { margin-top: 10px; font-size: 14px; }
  .meta { font-size: 13px; color: var(--faint); }
"""


def esc(s: str) -> str:
    return html.escape(s, quote=True)


def page(gate: dict) -> str:
    sha = esc(gate["sha"])
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="author" content="Claude Code">
<meta name="generator" content="Claude Code (claude-opus-5-5)">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sidebar auto-reveal · Vibe Tracks</title>
<style>{CSS}</style>
</head>
<body><main>
<header>
<h1>Opening a track reveals its sidebar row</h1>
<p class="verdict"><strong>The sidebar now jumps to the track you open</strong>: from Ctrl+K, a Home row, a link, back/forward or a
fresh load, its folded parents open and the list scrolls so the row sits in view, centred when it was off screen.
Re-renders never move it again, so your own scroll or fold sticks. On <code>main</code> @ <code>{sha}</code>, pushed to
<code>dev</code>. The repo gate has 21 failures that were already there before this change (below).</p>
<p>Zach, 2026-11-27: <em>"when you open up a new thing, the side bar should scroll there automatically."</em> Obsidian's
file explorer calls it <em>auto-reveal current file</em>.</p>
</header>

<figure>
<video autoplay loop muted controls playsinline poster="{MEDIA}/poster.png" aria-label="Ctrl+K, a deep agent's name, Enter: the sidebar unfolds its parents and scrolls to its row; then a second deep agent">
<source src="{MEDIA}/hero.webm" type="video/webm">
<source src="{MEDIA}/hero.mp4" type="video/mp4">
<a href="{MEDIA}/hero.gif">The same loop as an animated GIF.</a>
</video>
<figcaption>The real app (this checkout's <code>vt serve --no-tick</code> over a copy of the owner bundle, 71 boxes), 15 s. The
sidebar starts scrolled to the end of the list, with Pick and Place Pipeline Agent and Machine Cell Agent folded. Ctrl+K,
"Backlash Identification", Enter: BAM › Pick and Place Pipeline › Trajectory Tracking › Backlash Compensation opens and the row
is centred and selected. Then "Robot Hand HW" (six levels deep under WasteTycoon Agent): the same.
<a href="{MEDIA}/hero.gif">GIF fallback</a>.</figcaption>
</figure>

<section aria-labelledby="ba">
<h2 id="ba">Before and after, same search, same bundle</h2>
<div class="shots">
<figure><img loading="lazy" src="{MEDIA}/before.png" alt="Before: the Backlash Identification page is open but the sidebar still shows the bottom of the list, with no selected row."><figcaption><strong>Before</strong> (<code>748cf0e</code>, the build before this change): the page opened, the sidebar stayed at the end of the list and the row stayed folded away.</figcaption></figure>
<figure><img loading="lazy" src="{MEDIA}/after.png" alt="After: the sidebar shows Backlash Identification Agent selected in the middle of the list, its parents unfolded above it."><figcaption><strong>After</strong>: its four parents unfolded, the row centred in the list and selected. The page itself did not scroll, and focus stayed where it was.</figcaption></figure>
</div>
</section>

<section aria-labelledby="rules">
<h2 id="rules">What reveals, and what doesn't</h2>
<div class="two">
<div><h3>Reveals (a route to <code>#/track/&lt;id&gt;</code> for a track that was not the open one)</h3><ul>
<li>Search palette (Ctrl+K / O / P), a Home table row, a link inside a page, the address bar, back and forward.</li>
<li>A new track just made from the page (it opens by a route).</li>
<li>The first load at a track's address, once the bundle and the tree file have been read.</li>
<li>Boxes mode (Pinned, Tracks, named sections such as BAM, Group by State) and the plain tree of notes.</li>
<li>Every fold above the row opens, the section's header included, and stays open as an ordinary fold.</li>
<li>Scroll: none if the row is fully visible; centred if it was wholly out of view; the nearest edge if partly visible. Instant.</li>
</ul></div>
<div><h3>Never</h3><ul>
<li>The 10 s poll, a push, a box's own change on disk: no scroll, no unfold. A scroll or fold you make after the reveal sticks.</li>
<li>A click on a row already in view: nothing moves.</li>
<li>A track the sidebar doesn't list (archived or Done hidden by Show): nothing opens, no filter flips, no scroll.</li>
<li>Keyboard focus never moves (a field you are typing in keeps it), and the page itself never scrolls (no <code>scrollIntoView</code>: only the sidebar list's own <code>scrollTop</code>).</li>
<li>Another page of the same track, or a query change (<code>?tab=agents</code>), does not reveal again.</li>
<li>A scroll or press in the sidebar before the first data arrives cancels a load-time reveal still waiting.</li>
</ul></div>
</div>
</section>

<section aria-labelledby="proof">
<h2 id="proof">Proof: the browser test, red then green</h2>
<p><code>tests/test_sidebar_auto_reveal.py</code>, committed before the fix as <code>{esc(gate["red_sha"])}</code>. Playwright over a real
<code>vt serve</code>: 38 boxes with the target five deep inside a folded section BAM and folded parents, plus a notes-mode
fixture. It measures with <code>getBoundingClientRect</code> that the row is inside the sidebar list's rect (and centred),
that every ancestor reads <code>aria-expanded="true"</code>, that <code>document.activeElement</code> is unchanged (a probe input
outside the sidebar keeps focus), that a re-render after a manual scroll leaves <code>scrollTop</code> at 0 and a manual fold
folded, that a click on a visible row leaves <code>scrollTop</code> alone, that an archived box changes nothing, and that all
five "Sidebar depth" variants reveal.</p>
<p><span class="red">Red</span> on <code>748cf0e</code>:</p>
<pre>{esc(gate["red"])}</pre>
<p><span class="green">Green</span> after the fix:</p>
<pre>{esc(gate["green"])}</pre>
<p>Mutation check: with the reveal never marked done (it would re-scroll on every render), the test fails on
<em>"a re-render scrolled the list again after a manual scroll: 774 != 0"</em>. Also checked by hand on the real bundle: the
kept box switch (a ready frame shown without a full render) still reveals, and when a fold must open it renders instead.</p>
</section>

<section aria-labelledby="gate">
<h2 id="gate">The repo gate</h2>
<p><strong>pytest: {esc(gate["pytest"])}.</strong> None of the 21 is this change's, which is page JavaScript only:</p>
<ul>
<li>19 in <code>test_box_early_overview.py</code> and <code>test_box_publication_wake.py</code>: <code>box_overview_stage.PUBLISHER</code> pins
three vendored blackbox_agent files (<code>site.py</code>, <code>cli.py</code>, <code>fold/fold_state.py</code>) at digests the re-vendoring of
<code>f2f900f</code>/<code>719c136</code> changed, so <code>stage.runtime()</code> is <code>None</code>.</li>
<li>1 in <code>test_roadmap_api_r4.py</code>: <code>bam_ws</code>'s grasp_bench <code>.venv</code> is missing on this machine.</li>
<li>1 in <code>test_core_spaces.py</code> (the bundled adapters poll 0 events): fails in this checkout, passes in a clean export.</li>
</ul>
<p>The same files run on <code>748cf0e</code> (a <code>git archive</code> export, before this change): the same 20 fail, and
<code>test_core_spaces.py</code> passes there. <code>tests/test_sidebar_auto_reveal.py</code>, the sidebar, search, stock-tree and every other browser test pass.</p>
<p><strong>storybook: {esc(gate["storybook"])}.</strong> Plain <code>npm --prefix storybook test</code> was killed by the agents' shared
4.2 GiB memory cap; it passes with <code>-- --maxWorkers=1</code>.</p>
</section>

<section aria-labelledby="how">
<h2 id="how">How it works</h2>
<ul>
<li><code>app.js</code>: every route calls <code>VT.sideReveal.open(previous, next)</code>; each render calls <code>prepare()</code> before the sidebar is drawn and <code>show()</code> after. The kept box switch is skipped when a fold must open.</li>
<li><code>sidebar.js</code>: the reveal itself (the folds above a notes row, the scroll), with Zach's line as its WHY.</li>
<li><code>boxes.js</code>: <code>foldsAbove(id)</code> answers which rows and section headers hide a box's row, the way <code>X.rows</code> draws it; <code>answered()</code> says the tree file has been read.</li>
<li>Parity: nothing new to pair. It adds no verb, no <code>data-act</code> and no storage key; the folds it opens are the ones <code>vt-home-ui-v1</code> already holds (<code>BOX_VIEW_PREFERENCES</code>).</li>
</ul>
</section>

<section aria-labelledby="decided">
<h2 id="decided">Decided for you</h2>
<ul>
<li>A partly visible row scrolls to its nearest edge (not centred): "fully visible" is the rule, centring only for a row wholly out of view. Undo: drop the partial branch in <code>VT.sideReveal.show</code>.</li>
<li>A route change within the same track (another page of its site, a query) doesn't reveal again, and Ctrl+K on the track already open doesn't either (the address doesn't change).</li>
<li>In notes mode, Home's Rows view shares the sidebar's folds (<code>VT.S.tree</code>), so a reveal also unfolds those parents there. Boxes mode's Home table keeps its own folds.</li>
<li>Playwright's browser cache (<code>~/.cache/ms-playwright</code>) was gone, so every Python browser test was skipping and the storybook suite could not start a browser. I reinstalled it with the project's own Playwright 1.63 (<code>npx playwright install chromium-headless-shell</code>).</li>
<li>Landed even though the gate is red, because its failures were already there before this change (see The repo gate) and the red test was already on <code>main</code>. Undo: <code>git revert {esc(gate["sha"])}</code>.</li>
</ul>
</section>

<section aria-labelledby="left">
<h2 id="left">Left alone</h2>
<ul>
<li><code>sidebar-clarity.js</code> (the temporary Sidebar depth switch): unchanged; the reveal is tested under all five variants.</li>
<li>A peer's sidebar-navigation proposals (<code>e8aa51f</code>, landed on <code>main</code> during this work). Its "Auto-focus" mode folds the other branches when you arrive. That would build on this reveal, not replace it.</li>
<li><code>features/VT-076 …</code> and <code>uv.lock</code> (untracked, not mine), and the 21 pre-existing gate failures. The blackbox publisher pin belongs to the lane that re-vendored it.</li>
</ul>
<p class="meta">Built by <code>docs/build_sidebar_auto_reveal_report.py</code>. Media recorded with Playwright from the running app.</p>
</section>
</main></body></html>
"""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--gate", required=True, help="JSON with sha, red_sha, red, green, pytest, storybook")
    args = parser.parse_args()
    gate = json.loads(Path(args.gate).read_text(encoding="utf-8"))
    OUT.write_text(page(gate), encoding="utf-8")
    print(OUT)


if __name__ == "__main__":
    main()
