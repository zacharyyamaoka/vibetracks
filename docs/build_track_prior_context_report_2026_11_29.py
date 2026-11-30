#!/usr/bin/env python3
"""Build reports/track-prior-context-2026-11-29.html: a track page shows the chats that built the track.

    python3 /home/bam/vibetracks/docs/build_track_prior_context_report_2026_11_29.py

The screenshots and the hero video come from docs/capture_track_prior_context_2026_11_29.mjs, run against a real
vt serve on the Hardware Interface track, into reports/media/track-prior-context-2026-11-29/ (git ignores media/). The
page links them relatively, so it opens from the main checkout's reports/.
"""

from __future__ import annotations

import html
import pathlib

ROOT = pathlib.Path("/home/bam/vibetracks")
OUT = ROOT / "reports" / "track-prior-context-2026-11-29.html"
MEDIA = "media/track-prior-context-2026-11-29"

FEEDBACK = [
    ("fb-071ab47f", "I am frusterating that I go onto the track but its not clear to me the prior context and stuff ths is bad...!!!!!"),
    ("fb-abcf1a5d", "I was hoping to see my old transcripts in the track so I could read through and get old context"),
    ("fb-821f62f9", "generally I am just not seeing the contet I want to see on the track."),
]

FIGURES = [
    ("0-track-opens.png", "The track opens on its Overview, as before (vt serve on :4391, the real tree and activity)."),
    ("1-overview-earlier-chats.png", "Below the gates: <b>Session transcripts</b>, led by the prior-context line, one row per chat "
     "(title, his first ask, started, last active, turns, archive)."),
    ("2-transcript-open.png", "One click on the row opens the chat's vault export in the stock reader, with a Day picker for "
     "a chat that ran over several days."),
    ("2b-transcript-full.png", "⤢ reads it full screen (data-ui's own control); Esc steps back."),
]


def main() -> None:
    quotes = "".join(f"<li><code>{i}</code> “{html.escape(q)}”</li>" for i, q in FEEDBACK)
    figures = "".join(f'<figure><img src="{MEDIA}/{name}" alt="" loading="lazy"><figcaption>{cap}</figcaption></figure>'
                      for name, cap in FIGURES)
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Track prior context</title>
<style>
:root {{ --bg:#fff; --fg:#1d1d1f; --muted:#5f6368; --rule:#e3e3e3; --accent:#0e7c86; --code:#f4f4f4; }}
@media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) {{ --bg:#141414; --fg:#ececec; --muted:#a0a0a0;
  --rule:#2c2c2c; --accent:#4cc2c4; --code:#222; }} }}
body {{ background:var(--bg); color:var(--fg); font:16px/1.55 system-ui, sans-serif; margin:0; padding:24px 16px 64px; }}
main {{ max-width:1100px; margin:0 auto; }}
h1 {{ font-size:26px; margin:0 0 6px; }} h2 {{ font-size:19px; margin:32px 0 8px; border-top:1px solid var(--rule); padding-top:18px; }}
.verdict {{ font-size:17px; }} .muted {{ color:var(--muted); }}
code {{ background:var(--code); padding:1px 5px; border-radius:4px; font-size:14px; }}
video, img {{ width:100%; height:auto; border:1px solid var(--rule); border-radius:8px; }}
figure {{ margin:18px 0; }} figcaption {{ color:var(--muted); font-size:14px; margin-top:6px; }}
li {{ margin:4px 0; }} table {{ border-collapse:collapse; width:100%; font-size:14px; }}
td, th {{ border-bottom:1px solid var(--rule); padding:6px 8px; text-align:left; vertical-align:top; }}
</style></head><body><main>
<h1>A track now shows the chats that built it</h1>
<p class="verdict"><b>Opening the Hardware Interface track shows its earlier chat on the Overview, with a one-line prior
context; one click reads the transcript.</b> Vibe Tracks on <code>main</code>, blackbox-agent 0.1.31 (lab
<code>e22e99d</code>). Verified on a real <code>vt serve</code> over the live tree and activity, not on Stable or Preview.</p>

<video src="{MEDIA}/hero.webm" autoplay muted loop playsinline controls></video>
<p class="muted">The real owner page at 1600×1000: open the track, scroll to the earlier chats, open one, read it full screen,
switch day.</p>

<h2>What you said</h2><ul>{quotes}</ul>

<h2>Why you saw nothing</h2>
<ul>
<li><b>The reader existed but was never fed.</b> The box viewer's Agents tab already had a transcript table and reader
(data-ui views over the vault's <code>Sources/Chats</code> exports), but only for sessions a box lists by hand in a committed
<code>sources/transcripts.json</code>. 3 boxes ever did; Hardware Interface did not, so the section stayed hidden.</li>
<li><b>Vibe Tracks attributed zero chats to the track, ever.</b> The chat that made it (<code>fd6b38dc</code>) is a dispatcher whose
cwd is elsewhere; it worked in the box only through subagents, and subagents join their parent's track. The roster also
keeps a 7-day window.</li>
<li><b>Today's move broke the cwd rule.</b> 140 repos moved into <code>~/bam_ws/src/repos</code>; the rule matched only the
resolved path, while earlier sessions recorded <code>~/hardware_interface_agent</code>.</li>
</ul>

<h2>What changed</h2>
<table><tr><th>Part</th><th>Change</th><th>Stock part reused</th></tr>
<tr><td>Vibe Tracks: which chats</td><td><code>box_peers.chats</code>: every chat, all time, joined to the track or with it or a
subagent running in the box folder (both spellings of the path).</td><td>The activity fold the Agents roster already runs</td></tr>
<tr><td>Vibe Tracks: the archive</td><td><code>vt serve</code> answers <code>/box/&lt;track&gt;/data/local/transcripts/</code>
(<code>bb-transcripts/1</code>), merging the box's own catalog, and gives each chat his first own message as its summary.</td>
<td>blackbox's own resolver (<code>transcripts._archive</code>) and schema</td></tr>
<tr><td>blackbox viewer 0.1.31</td><td>On a Vibe Tracks track page it asks <code>vt serve</code>; the Overview lists the chats after the
gates, led by a prior-context line; new columns: He asked, Last active, Turns.</td><td><code>&lt;bb-transcripts&gt;</code>, data-ui views, the stock Markdown reader</td></tr>
</table>

<h2>Proof</h2>
{figures}
<ul>
<li>Spec <code>tests/test_track_prior_context.py</code>: 3 tests, red on <code>main</code> before (KeyError 'chats', 404, no
transcripts on the Overview), green after.</li>
<li>blackbox viewer: <code>viewer/tests/transcripts.test.mjs</code> (3) and the Overview order test; the 20 other red viewer tests
fail identically on the lab's previous tip (schema/ajv environment).</li>
</ul>

<h2>Decided for you</h2>
<ul>
<li>The chats sit <b>after the gates</b> on the Overview, not above the headline: your pick of Ticker, KPIs, gates stays first.
Undo: drop <code>transcripts</code> from <code>viewer/pages/site/overview.json</code>.</li>
<li>The summary is <b>your first own message</b> in each chat (peer relays and skill loads skipped), not a model-written
synopsis, so nothing on the page is invented.</li>
<li>Vibe Tracks' vendored blackbox copy (.27.16.10) is <b>not re-vendored</b>: this machine builds with the installed 0.1.31,
which Vibe Tracks prefers when it is newer.</li>
</ul>

<h2>Left</h2>
<ul>
<li>Hardware Interface lists <b>1 chat</b> (fd6b38dc and its 12 subagents folded in). The 5 other chats its hand-built History
page names never ran in the box; listing them takes one committed <code>sources/transcripts.json</code> in that box.</li>
<li>Stable and Preview show this after they restart on the new code and rebuild the box with 0.1.31. Preview currently shows
the box's README (<i>the build did not finish</i>): the box-cache fight after the repo move, already filed to vibetracks_agent.</li>
<li>Right after a restart, the list fills in once the first full activity pass ends (about 80 s here).</li>
</ul>
</main></body></html>
"""
    OUT.write_text(page, encoding="utf-8")
    print(OUT)


if __name__ == "__main__":
    main()
