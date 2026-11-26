"""Builds reports/media/goals-ixd-mxd-2026-11-25.html: Zach's Nov 25 goals / Iteration x Dataset / Model x Dataset
feedback, four lanes, one page. Screenshots are the lanes' own captures (real box + his Preview), re-encoded as JPEG."""
import base64, io
from pathlib import Path
from PIL import Image

BB = Path("/home/bam/blackbox_agent/reports/media")
TTA = Path("/home/bam/trajectory_tracking_agent/reports/media")
OUT = Path("/home/bam/vibetracks/reports/media/goals-ixd-mxd-2026-11-25.html")

def img(p, w=1400):
    im = Image.open(p).convert("RGB")
    if im.width > w:
        im = im.resize((w, round(im.height * w / im.width)))
    b = io.BytesIO(); im.save(b, "JPEG", quality=72)
    return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()

def fig(p, cap):
    return f'<figure><img src="{img(p)}" alt="{cap}"><figcaption>{cap}</figcaption></figure>'

G = BB / "goals-round3-2026-11-25"; I = BB / "iteration-x-dataset-2026-11-25"; M = TTA / "mxd-all-datasets-2026-11-25"
sections = [
 ("1 · Goals round 3: one card per goal, a full page, three lines",
  "<p>blackbox-agent 0.1.25 (lab <code>1afe2d3</code>, <code>65307f3</code>), in Vibe Tracks since <code>0022f01</code>. "
  "<b>Cards</b> are one per goal: a tracker per target, with its gates and specs as ticks. <b>Open full page ↗</b> goes to <code>#goals?goal=G1&amp;full=1</code>. "
  "<b>Linear</b> (dashed grey) runs straight from the value at set to the target at the due date. <b>Planned</b> (violet) is built from the ideas' <code>- By:</code> and <code>- Expect:</code> lines, and a faint copy shows the plan as it stood at set. <b>Actual</b> is orange. "
  "Ideas with no <code>- Goal:</code> line are never refused, so the 8 amber lines are gone. The Timeline opens on every goal's span (data-ui 57bfaf6).</p>",
  [(G/"preview-vibetracks-goals-cards.png","Your Preview: the Trajectory Tracking track's Goals tab, one card per goal. G2 and G3 (BAM FB, pendulum) have no readings yet."),
   (G/"cards-light.png","The real box: G1 met, with its two targets inside one card"),
   (G/"fixture-by-full-page-dark.png","Full page on the fixture, where ideas carry - By: lines: linear, planned (stepped by each idea) and actual, plus gates, roadmap and odds")]),
 ("2 · Iteration × Dataset on the Iterations tab",
  "<p>blackbox-agent 0.1.27 (lab <code>4f28eeb</code>), in Vibe Tracks since <code>1d53d02</code>. It took the proposal default <b>B2 One rail, more view tabs</b>; B3 \"The pivot is the list\" is still pickable. "
  "The new views are <b>× Dataset</b>, <b>× Dataset · by family</b>, <b>Progress by dataset</b> and <b>Task rows</b>. The rail gains Dataset, Split, Task kind, Speed and Model. "
  "The new data is read generically from every scorecard. Today the scorecards only hold ur5e_alone workspace/v2, so that is the one dataset here.</p>",
  [(I/"preview-02-x-dataset.png","Your Preview: Iterations › × Dataset (rows = iterations, columns = split › dataset › task kind)"),
   (I/"preview-03-progress-by-dataset.png","Your Preview: Progress by dataset, dev and holdout as separate lines")]),
 ("3 · Model × Dataset: every measured dataset, column filters",
  "<p>trajectory_tracking_agent <code>f9b372a</code>. The \"new dataset\" was the <b>30-pick portal conveyor cycle</b>, run at ×0.1–×1.0. The unchanged controller scores about 4.98 mm; the G1 mount-aware one 0.129 mm at ×1.0. "
  "Seven off-ruler groups now sit beside ruler v1's dev and holdout: the speed study, G1's dev and holdout sweeps, the conveyor, and W3's loaded checks. Off-ruler groups are never ranked and never pooled with dev or holdout. "
  "The rail's <b>Ruler, Dataset, Split, Speed fraction and Task kind</b> facets act on columns. Under the default fold, P5's conveyor cell is the median of both controllers (about 2.56 mm); unfold it to see each.</p>",
  [(M/"04-vibetracks-preview-model-x-dataset.png","Your Preview: 9 column groups and the column facets"),
   (M/"02b-leaderboard-conveyor-both-controllers.png","Dataset = conveyor: both controllers by speed")]),
]
body = ""
for h, p, figs in sections:
    body += f"<section><h2>{h}</h2>{p}" + "".join(fig(a, b) for a, b in figs) + "</section>"
html = f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Goals, Iteration × Dataset, Model × Dataset</title><style>
:root{{--bg:#fff;--fg:#1d1d1f;--mut:#666;--card:#f5f5f7;--acc:#7c5cff}}
@media (prefers-color-scheme:dark){{:root{{--bg:#141416;--fg:#eee;--mut:#9a9a9a;--card:#1f1f23}}}}
body{{background:var(--bg);color:var(--fg);font:15px/1.55 system-ui,sans-serif;max-width:1100px;margin:0 auto;padding:24px 16px}}
h1{{font-size:24px}} h2{{font-size:19px;margin-top:36px}} code{{background:var(--card);padding:1px 4px;border-radius:4px}}
figure{{margin:16px 0}} img{{max-width:100%;border-radius:8px;border:1px solid #8884}} figcaption{{color:var(--mut);font-size:13px}}
.box{{background:var(--card);border-radius:10px;padding:12px 18px;margin:12px 0}} li{{margin:4px 0}}
</style></head><body>
<h1>Goals by goal, Iteration × Dataset, every dataset on Model × Dataset — live in Vibe Tracks Preview</h1>
<p>Zach's Nov 25 feedback on the Trajectory Tracking track, four lanes. <b>Stable is behind Preview: click Make Stable</b> on the bottom-right chip for the dock app to get this.</p>
<div class="box"><b>Done and proved</b><ul>
<li>Goals round 3: 5 specs in <code>blackbox_agent/tests/test_goals_round3.py</code> pass (rerun by the dispatcher). Node 262/262 and Storybook 504/504 in the lab.</li>
<li>Iteration × Dataset: <code>tests/test_iteration_x_dataset.py</code> passes (rerun). Lab Storybook 510/510, and Vibe Tracks pytest 2177/2178 (the failure is grasp_bench's missing venv).</li>
<li>Model × Dataset: 3 new specs in <code>trajectory_tracking_agent/tests/test_dropins.py</code> pass (rerun). Every off-ruler cell equals its source, bit for bit.</li>
<li>Offline: all 55 tracks were opened with internet requests blocked, and Vibe Tracks made 0 external requests. Two of the Trajectory Tracking box's own proposal pages loaded three.js from a CDN; it's bundled now (<code>5cd22bc</code>, not pushed). <code>vibetracks/tests/test_offline.py</code> holds it.</li>
<li>No <code>vibetracks.toml</code>: none exists, and nothing writes or reads one. A spec now pins it.</li></ul></div>
{body}
<div class="box"><b>Decided for you</b> (undo: a <code>git revert</code> of each named commit)<ul>
<li>B2 for Iteration × Dataset (88, co-leader B3) — <code>4f28eeb</code>.</li>
<li>Published blackbox-agent 0.1.25, 0.1.26 and 0.1.27 (you said yes). 0.1.27 is 0.1.26 under a new number, so box sites built from another session's unpublished local 0.1.26 rebuild. 0.1.24 removes the 0.1.18 site-cache service worker by default.</li>
<li>Goals: <code>- By:</code> under an idea with a <code>- Goal:</code> line. It takes a full date-time, or <code>21:30</code> = that time on the goal's set day. An idea with no By is placed at Effort × buffer and drawn hollow.</li></ul></div>
<div class="box"><b>Left</b><ul>
<li><b>Slow first open / dashboard first</b> (fb-73afe468, fb-ca5e83f6): Codex session 01a21510 owns it (branches <code>codex/local-stock-*</code>, 12.27 s → 5.50 s empty-cache first click so far). Not duplicated here.</li>
<li>Iterations shows one dataset until the box writes conveyor and speed results into its scorecards. Model × Dataset already shows them.</li>
<li>34 of 45 iterations have no family or model name, so they group under "—".</li>
<li>Vibe Tracks Storybook was OOM-killed on main (machine under 3 GB free), and needs one rerun.</li>
<li>Cross-check: Vibe Tracks' <code>test_core_spaces::BundledAdapterTest</code> failed in the main checkout during the Goals lane, and the cause wasn't found.</li>
<li>No hero video: these stills are from the real Preview, but no flow was recorded.</li></ul></div>
<div class="box"><b>Needs you</b><ul><li>The <code>v0</code> tag still points at 0.1.18: the permission system denied the force-push. Vibe Tracks is unaffected, since it bundles its own copy. Run it yourself if you want <code>uvx …@v0</code> to get 0.1.27: <code>git -C /home/bam/blackbox_agent/outputs/public push --force origin refs/tags/v0</code> (move the tag to v0.1.27 first).</li></ul></div>
</body></html>"""
OUT.write_text(html)
print(OUT, OUT.stat().st_size)
