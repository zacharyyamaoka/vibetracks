#!/usr/bin/env python3
"""Build reports/fullscreen-read-2026-11-29.html: ⤢ reads an Analysis file full screen.

    python3 /home/bam/vibetracks/docs/build_fullscreen_read_report_2026_11_29.py

Media come from docs/capture_fullscreen_read_2026_11_29.mjs (reports/media/fullscreen-read-2026-11-29/, gitignored);
the page links them relatively, so it stays a small text page that is committed.
"""
from __future__ import annotations

import pathlib

ROOT = pathlib.Path("/home/bam/vibetracks")
OUT = ROOT / "reports" / "fullscreen-read-2026-11-29.html"
M = "media/fullscreen-read-2026-11-29"

PAGE = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Full-screen reading</title>
<style>
:root {{ --bg:#fff; --fg:#1b1b1b; --muted:#666; --rule:#e3e3e3; --accent:#2563eb; --card:#f6f6f6; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg:#141416; --fg:#e8e8e8; --muted:#9a9a9a; --rule:#2c2c30; --accent:#7aa2ff; --card:#1c1c20; }} }}
body {{ margin:0; background:var(--bg); color:var(--fg); font:15px/1.6 system-ui, sans-serif; }}
main {{ max-width:1100px; margin:0 auto; padding:28px 16px 64px; }}
h1 {{ font-size:26px; margin:0 0 6px; }} h2 {{ font-size:18px; margin:32px 0 8px; border-top:1px solid var(--rule); padding-top:18px; }}
.verdict {{ font-size:17px; }} .muted {{ color:var(--muted); }}
video, img {{ width:100%; border:1px solid var(--rule); border-radius:8px; display:block; }}
figure {{ margin:14px 0; }} figcaption {{ color:var(--muted); font-size:13px; margin-top:4px; }}
.grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(320px,1fr)); gap:14px; }}
code {{ background:var(--card); padding:1px 5px; border-radius:4px; font-size:13px; }}
table {{ border-collapse:collapse; width:100%; font-size:14px; }} td, th {{ border-bottom:1px solid var(--rule); padding:6px 8px; text-align:left; vertical-align:top; }}
</style></head><body><main>
<h1>Read Analysis files full screen</h1>
<p class="verdict"><b>Every file in a box's Analysis tab (and any record peek in data-ui) now has a ⤢ button that opens it full screen.</b>
HTML reports fill the window. Markdown notes stay in a centred column you can read. <kbd>Esc</kbd> takes you back to the side panel first, and a second <kbd>Esc</kbd> closes it.</p>
<p class="muted">Recorded from the real Hardware Interface Agent site, built with blackbox-agent 0.1.30 at 1600×1000.</p>

<figure><video autoplay muted loop playsinline controls poster="{M}/2-full-report.png"><source src="{M}/hero.mp4" type="video/mp4"><img src="{M}/hero.gif" alt="the flow as a GIF"></video>
<figcaption>Open the card → ⤢ → the report fills the screen → Show Markdown → scroll → Esc returns to the side panel.</figcaption></figure>

<h2>Before and after</h2>
<div class="grid">
<figure><img src="{M}/1-side-panel-report.png" alt="side panel"><figcaption>Before: the file is squeezed into the 540 px side panel. ⤢ now sits beside ✕.</figcaption></figure>
<figure><img src="{M}/2-full-report.png" alt="full report"><figcaption>After ⤢: the HTML report frame is 1552 × 820 px and ends at the bottom of the window.</figcaption></figure>
<figure><img src="{M}/3-full-note.png" alt="full note"><figcaption>Show Markdown while full screen: the note is centred in an 860 px column.</figcaption></figure>
<figure><img src="{M}/4-esc-back-to-panel.png" alt="esc"><figcaption>The first Esc goes back to the 540 px panel (measured). The second Esc closes it.</figcaption></figure>
</div>

<h2>What changed, and where</h2>
<table>
<tr><th>Repo</th><th>Commit</th><th>Change</th></tr>
<tr><td>data-ui</td><td><code>ec323b9</code></td><td>⤢ now shows on every record peek, not only on records with a page layout. Esc leaves full screen before it closes the peek. A <code>full=1</code> link opens any record full screen. (<code>open.js</code>, <code>data-views.js</code>)</td></tr>
<tr><td>data-ui</td><td><code>138fde2</code></td><td>When the host draws the page (an HTML report or a note), full screen uses the whole width instead of the 760 px record column. (<code>core.css</code>)</td></tr>
<tr><td>blackbox_agent</td><td><code>0254dce</code> · <code>a635f03</code> · <code>7108a32</code></td><td>The viewer now ships that data-ui build. In full screen, the report frame fills the window and the Markdown note is held to 860 px. Releases 0.1.28 → 0.1.30 were assembled locally and installed as the <code>blackbox</code> tool, so Vibe Tracks rebuilds every box site with them.</td></tr>
<tr><td>vibetracks</td><td>this commit</td><td>Vibe Tracks' own copy of data-ui moves to <code>138fde2</code>, so its other data screens get the same ⤢.</td></tr>
</table>

<h2>Proof</h2>
<ul>
<li>The capture script measured the report frame at <code>{{x:24, w:1552, h:820}}</code>, the full-screen peek at 1600 × 954, the panel after Esc at 540 px wide, and the peek closed after a second Esc.</li>
<li>data-ui: 1263 of 1264 unit tests pass. The one failure lints the <code>.base</code> files in the vault and was already failing before this change. blackbox: <code>test_package_build</code> and <code>test_analysis_lists_proposals</code> pass. Vibe Tracks: <code>test_dataui_contract</code> 17/17, plus the full gate.</li>
<li>Embedded in Vibe Tracks, the box page runs in an iframe, so full screen covers the track pane but not Vibe Tracks' own sidebar.</li>
</ul>
</main></body></html>
"""

OUT.write_text(PAGE, encoding="utf-8")
print(OUT)
