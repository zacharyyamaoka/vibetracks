"""Builds the self-contained review page for Zach's Nov 25 2026 ask: BAM / Personal sections, and a clearer nested sidebar.

    python3 -I docs/build_sidebar_sections_report.py /home/bam/vibetracks/reports/media/sidebar-sections-2026-11-25

Reads the captures, text trees and measurements in that folder (made by the session that built branch
vt/sidebar-clarity and its follow-up vt/tracks-header) and writes <folder>.html beside it, every image and the video inlined. WHY in reports/media/:
the page inlines its captures, and Zach's rule puts such pages in the gitignored media folder.
"""
import base64, html, json, sys
from pathlib import Path

M = Path(sys.argv[1])
OUT = M.with_suffix(".html")


def data(name: str) -> str:
    p = M / name
    mime = {".webp": "image/webp", ".png": "image/png", ".mp4": "video/mp4", ".gif": "image/gif"}[p.suffix]
    return f"data:{mime};base64,{base64.b64encode(p.read_bytes()).decode()}"


def img(name: str, alt: str, cls: str = "") -> str:
    return f'<img class="{cls}" src="{data(name)}" alt="{html.escape(alt)}" loading="lazy">'


def tree(name: str) -> str:
    return html.escape((M / name).read_text(encoding="utf-8"))


meas = json.loads((M / "variant-measurements.json").read_text(encoding="utf-8"))
hero = (M / "hero.mp4").exists()

PROPOSALS = [
    ("p1-who-its-for", "1 · Who it's for", False,
     "Keep today's tree exactly as the dispatcher drew it; only give each top-level row a section.",
     "Unchanged: today's edges (some mean \"part of\", some only \"under the company\").",
     "By who it's built for: robot code (Robot SDK, Like Keras, Robot Viz, BT Flow) stays in BAM where it is today; "
     "agent tooling (Vibe Tracks, Blackbox Agent, Agent Activity, Claude Party, GPU Activity) is Personal.",
     "0 moves, 14 section picks", "sections-p1.webp"),
    ("p2-pilot-path", "2 · Pilot path first", True,
     "The company agent's subtree is exactly what its 12-step revenue ladder needs now (the pilot cell by Dec 6, then "
     "the first customer); everything else in BAM sits below it, by horizon.",
     "\"The child's number feeds the parent's\": the ladder ← pick-and-place, pick rate, unattended hours, accuracy, "
     "parts, customer data; Robot SDK ← its own packages.",
     "Robot platform stays in BAM, below the pilot, as one Robot SDK subtree (C++, Like Keras, Reach, Sim to Real, "
     "Viz, BT Flow). Agent tooling heads Personal: it keeps both sections' tracks moving.",
     "12 re-parents, 19 section picks", "sections-p2.webp"),
    ("p3-by-layer", "3 · By layer", False,
     "Each top-level row heads a layer (business, the cell, robot stack, hardware, operations, research; in "
     "Personal: memory, app parts, design tools, apps).",
     "\"Belongs to the layer its head names\": some heads are a stretch (Kinematic Calibration under Robot Parts, "
     "AGI Flywheel under Robot Brain, Folder Sync and Keyword Search under Data UI).",
     "Agent tooling sits above both sections in the unsectioned list, whose \"Tracks\" header is drawn anyway; the "
     "robot platform is BAM's robot-stack layer.",
     "19 re-parents, 13 section picks", "sections-p3.webp"),
]

CRITERIA = [("The first screen shows what matters now: the pilot by Dec 6, then revenue", 35),
            ("Every parent → child line means one thing, true today", 25),
            ("Scannable: few top-level rows per section, never more than 6 deep", 20),
            ("A new track has an obvious home", 10),
            ("Few moves from today's tree", 10)]
SCORES = {"p1-who-its-for": [2, 5, 2, 3, 5], "p2-pilot-path": [5, 4, 4, 4, 2], "p3-by-layer": [2, 3, 4, 5, 1]}

VARIANTS = [
    ("today", "Today", "14 px steps, no lines (Claude has no depth; Notion's row)", False),
    ("notion", "Wider steps, no lines", "Notion and Linear: no guide lines. 18 px steps, and the hover or selected "
     "fill steps in with the row, so a row's shape says its depth. Costs width: titles cut off one level sooner.", False),
    ("hover", "Lines on hover", "VS Code's default and GitHub's tree: faint 1 px guides fade in while the pointer or "
     "focus is in the sidebar, and are gone at rest.", False),
    ("guides", "Faint lines + your branch", "Obsidian's always-on 1 px guides at 12 %, plus VS Code's active guide: "
     "the branch down to the selected row at 40 %, and its ancestors' titles in full ink.", True),
    ("trail", "Your branch only", "Quiet like Linear: no lines at rest, only the selected row's branch and its "
     "ancestors' titles.", False),
]

RESEARCH = [
    ("Notion", "about 18 px (a third-party measurement; Notion publishes no CSS)", "None. A 2026-Q1 design write-up "
     "saw none; the help center names none", "a toggle on every page with children; hovering a row shows a \"+\" for "
     "a new sub-page", "none known", "https://www.notion.com/help/navigate-with-the-sidebar"),
    ("Linear", "indent only (sub-teams nest up to 5 levels since Apr 9 2026)", "None documented. The 2026 refresh "
     "went quieter: muted inactive text, smaller icons, stray dividers removed", "teams expand and collapse "
     "(alt-click does all)", "none documented", "https://linear.app/changelog/2026-04-09-multi-level-sub-teams"),
    ("VS Code", "8 px default (4 to 40)", "1 px; on hover by default, or always or never; inactive at 40 %", "chevron "
     "left of the icon, turned -90° when closed; sticky parent rows on scroll", "yes: the selected row's parent chain "
     "gets the full-strength guide", "https://github.com/microsoft/vscode"),
    ("Obsidian", "about 17 px (12 margin + 4 padding + 1 line)", "always on, 1 px at 12 %", "chevron, fainter when "
     "closed", "none (selected row: accent fill at 15 %)", "https://docs.obsidian.md/Reference/CSS+variables/Components/Indentation+guides"),
    ("GitHub (Primer TreeView)", "8 px (12 px on touch)", "hidden until the tree is hovered or focused; always on "
     "touch", "chevron column before the icon", "none (a 4 × 24 px accent bar marks the selected row)", "https://primer.style/components/tree-view"),
]


def score(name: str) -> float:
    return sum(w * s for (_, w), s in zip(CRITERIA, SCORES[name])) / 100


def esc(s: str) -> str:
    return html.escape(s)


m = meas
rows_meas = "".join(
    f"<tr><td>{esc(label)}</td><td class=num>{m[v]['top_row_h']}</td><td class=num>{m[v]['top_title_inset']}</td>"
    f"<td class=num>{m[v]['chevron_on_hover']:g} / {m[v]['dot_on_hover']:g}</td>"
    f"<td class=num>{'none' if m[v]['guide_left_px'] is None else str(m[v]['guide_left_px'] + 28) + ' px'}</td></tr>"
    for v, label, _, _ in VARIANTS)

parts = []
parts.append(f"""<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Sidebar sections and depth</title>
<style>
:root{{--bg:#fbfaf8;--fg:#1b1a18;--fg2:#55534e;--fg3:#8a877f;--line:#e4e1da;--card:#fff;--acc:#2a78d6;--ok:#2f8a4c;--chip:#eef4fc}}
@media (prefers-color-scheme:dark){{:root{{--bg:#161615;--fg:#f0efec;--fg2:#c3c2b7;--fg3:#8a877f;--line:#2f2e2b;--card:#1f1f1e;--acc:#6da7ec;--ok:#6cc58a;--chip:#1d2a3a}}}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--fg);font:15px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}}
main{{max-width:1180px;margin:0 auto;padding:28px 16px 80px}}h1{{font-size:26px;margin:0 0 6px}}h2{{font-size:20px;margin:40px 0 8px;padding-top:14px;border-top:1px solid var(--line)}}
h3{{font-size:16px;margin:18px 0 6px}}p{{margin:6px 0}}.lead{{font-size:17px}}.muted{{color:var(--fg2)}}.small{{font-size:13px;color:var(--fg3)}}
code,pre{{font:13px/1.45 ui-monospace,SFMono-Regular,Menlo,monospace}}code{{background:var(--chip);padding:1px 5px;border-radius:4px;overflow-wrap:anywhere}}.tw{{overflow-x:auto}}
pre{{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px 12px;overflow:auto;tab-size:3;margin:0}}
.grid3{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px}}.grid5{{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:10px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px}}.card.pick{{border:2px solid var(--ok)}}
.badge{{display:inline-block;font-size:12px;font-weight:650;padding:1px 8px;border-radius:10px;background:var(--ok);color:#fff;vertical-align:2px;margin-left:6px}}
img{{max-width:100%;display:block;border-radius:6px}}img.shot{{width:100%;border:1px solid var(--line)}}
table{{border-collapse:collapse;width:100%;font-size:14px}}th,td{{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line);vertical-align:top}}th{{color:var(--fg2);font-weight:600}}
td.num,th.num{{text-align:right;font-variant-numeric:tabular-nums}}ul{{margin:6px 0;padding-left:20px}}li{{margin:3px 0}}
.verdict{{font-size:18px;font-weight:650}}figure{{margin:0}}figcaption{{font-size:13px;color:var(--fg2);margin-top:6px}}
video{{width:100%;max-width:760px;border-radius:8px;border:1px solid var(--line);display:block}}
.k{{display:inline-block;min-width:22px;text-align:center;font-weight:650}}
@media (max-width:860px){{.grid3,.grid5{{grid-template-columns:1fr}}}}
</style></head><body><main>
<h1>Vibe Tracks: BAM / Personal sections, and a clearer nested sidebar</h1>
<p class=small>Nov 25 2026 · for Zach's two asks in the Nov 25 daily note · on <code>main</code>: the variants @ <code>2f0db64</code>, the Tracks-header follow-up @ <code>cf45c4c</code></p>
<p class=verdict>Your real tree now has the two sections, BAM and Personal, organized pilot path first (proposal 2). The depth
variants are on main, live in Preview (<code>http://127.0.0.1:4396/</code>) behind a bottom-right switch. My pick, faint lines plus your branch, is its default.</p>
<ul>
<li><b>Sections:</b> three different organizations below, each a screenshot from a throwaway copy of the app plus a plain-text tree in your format. Undo the applied one, run this yourself:
<code>cp /home/bam/.vibetracks/tree.before-sections-2026-11-25.json /home/bam/.vibetracks/tree.json</code> (any tree change made since is lost too).</li>
<li><b>Your question:</b> do Notion and Linear draw the eye lines? <b>No.</b> Neither does; both use indent alone. VS Code, Obsidian and GitHub draw them. VS Code also darkens the line of the branch you're in, and that's the idea I recommend.</li>
<li><b>Found on the way, now fixed:</b> with every track in a section, an empty <i>Tracks</i> header sat above BAM. It's gone; BAM's header now carries the view button (section 3 below).</li>
</ul>
""")
if hero:
    parts.append(f"""<figure><video src="{data('hero.mp4')}" autoplay muted loop playsinline controls></video>
<figcaption>The switch in the running page (a throwaway server over a copy of your tree): the five variants, then the recommended one with a hover (the chevron takes the dot's place) and a click on another row (the highlight follows the selection). The blue caption is added for this video only.
GIF fallback: <code>/home/bam/vibetracks/reports/media/sidebar-sections-2026-11-25/hero.gif</code></figcaption></figure>""")

# ---------------------------------------------------------------- sections
parts.append("<h2>1 · Two sections: three ways to organize them</h2>")
parts.append("<p class=muted>Every track is accounted for in each proposal (49 of 49). A section holds the top-level rows you put in it, and each one brings its whole subtree.</p>")
parts.append('<h3>What \"good\" means here</h3><table><tr><th>Criterion</th><th class=num>Weight</th>'
             + "".join(f"<th class=num>{p[1].split('· ')[1]}</th>" for p in PROPOSALS) + "</tr>")
for i, (c, w) in enumerate(CRITERIA):
    parts.append(f"<tr><td>{esc(c)}</td><td class=num>{w} %</td>" + "".join(f"<td class=num>{SCORES[p[0]][i]} / 5</td>" for p in PROPOSALS) + "</tr>")
parts.append("<tr><th>Weighted</th><th></th>" + "".join(f"<th class=num>{score(p[0]):.2f}</th>" for p in PROPOSALS) + "</tr></table>")
parts.append('<p class=small>Scores are my reading, against your BAM plan (finish the pilot cell by Dec 6; revenue is the KPI) and the BAM Robotics Agent\'s own objective (its 12-step first-revenue ladder, 1 of 12 today).</p>')

parts.append('<div class=grid3>')
for name, title, applied, why, edges, shared, moves, shot in PROPOSALS:
    parts.append(f'<div class="card{" pick" if applied else ""}"><h3 style="margin-top:0">{esc(title)}{"<span class=badge>Applied</span>" if applied else ""}</h3>'
                 f'<p>{esc(why)}</p><p class=small><b>A line means:</b> {esc(edges)}</p><p class=small><b>Shared infrastructure:</b> {esc(shared)}</p>'
                 f'<p class=small><b>From today:</b> {esc(moves)}</p></div>')
parts.append('</div><h3>In the app</h3><p class=muted>Each sorted in a throwaway <code>vt serve</code> (scratch home, the real boxes), dark theme, the whole sidebar.</p><div class=grid3>')
for name, title, applied, *_ , shot in PROPOSALS:
    parts.append(f'<figure>{img(shot, title + " in the app", "shot")}<figcaption>{esc(title)}{" · applied" if applied else ""}</figcaption></figure>')
parts.append('</div><h3>As plain text</h3><div class=grid3>')
for name, title, applied, *_ in PROPOSALS:
    parts.append(f'<figure><pre>{tree(name + ".txt")}</pre><figcaption>{esc(title)}</figcaption></figure>')
parts.append('</div>')
parts.append("""<h3>Why proposal 2</h3><ul>
<li>It's the only one where the first rows you see are the pilot: pick and place with detection and the hyperspectral oracle, then pick rate, unattended hours, accuracy, parts and the customer data. Those are what move the ladder from 1 of 12.</li>
<li>A line means one thing: <i>feeds the parent's number</i>. Two lines are new and are my reading: RobotDx under Robot Activity (hardware health feeds uptime) and Tycoon CRM under the company (the ladder's customer steps need its data; it used to sit under WasteTycoon). Datasheet Extractor under Robot Parts was already there: someone moved it at 12:30, while I was working.</li>
<li>WasteTycoon's five-level facility design chain, the robot platform and the research tracks (Robot Brain, AGI Flywheel) sit below, in BAM. They're all real BAM work, just not the next two weeks.</li>
</ul>""")

parts.append(f"""<h3>Your real sidebar now</h3><div class=grid3><figure>{img("real-sidebar.webp", "your real sidebar after the change", "shot")}
<figcaption>Your own bundle, served read-only (<code>--no-tick</code>) by the lane's code, with the recommended depth variant and Hyperspectral Oracle selected. Same 49 tracks; the empty <i>Tracks</i> header sits above BAM.</figcaption></figure>
<div style="grid-column:span 2"><p class=muted>Applied with the CLI (<code>vt tree section-add BAM</code>, <code>section-add Personal</code>, 49 × <code>vt tree move</code> in depth-first order, 19 × <code>vt tree section</code>), then checked: parents, sibling order and sections equal proposal 2, field for field. The tree as it was is at <code>/home/bam/.vibetracks/tree.before-sections-2026-11-25.json</code>.</p></div></div>""")

# ---------------------------------------------------------------- clarity
parts.append("<h2>2 · A clearer nested sidebar</h2>")
parts.append("<h3>What Notion, Linear and others do</h3><table><tr><th>App</th><th>Indent per level</th><th>Guide lines</th><th>Disclosure</th><th>Where-am-I cue</th></tr>")
for app_, ind, guide, disc, anc, url in RESEARCH:
    parts.append(f'<tr><td><a href="{url}">{esc(app_)}</a></td><td>{esc(ind)}</td><td>{esc(guide)}</td><td>{esc(disc)}</td><td>{esc(anc)}</td></tr>')
parts.append("</table><p class=small>VS Code, Obsidian and Primer numbers are from their source or CSS; the Notion and Linear rows are from their help pages and changelogs plus one third-party measurement, since neither publishes its sidebar's CSS. Claude's sidebar, the base (spec S2.2), has no depth at all. Folding with a chevron that replaces the status dot on hover is kept in every variant.</p>")

parts.append("<h3>Five variants, same crop</h3><p class=muted>Your real tree's shape (the BAM section after the change), Hyperspectral Oracle selected, pointer outside the sidebar. Left to right: from no lines to lines.</p><div class=grid5>")
order = ["today", "notion", "hover", "guides", "trail"]
for v in order:
    _, label, what, rec = next(x for x in VARIANTS if x[0] == v)
    parts.append(f'<figure class="{"card pick" if rec else ""}" style="{"padding:6px" if rec else ""}">{img(f"variant-{v}-rest.webp", label, "shot")}'
                 f'<figcaption><b>{esc(label)}</b>{"<span class=badge>Recommended</span>" if rec else ""}<br>{esc(what)}</figcaption></figure>')
parts.append("</div>")
parts.append(f"""<h3>Close-ups</h3><div class=grid3>
<figure>{img("variant-guides-hover.webp", "recommended, hovering Machine Cell", "shot")}<figcaption>Recommended, pointer on Machine Cell: the chevron takes the dot's place, ··· appears; the guides stay.</figcaption></figure>
<figure>{img("variant-hover-hover.webp", "lines on hover, hovering", "shot")}<figcaption>Lines on hover, with the pointer in the sidebar. At rest it looks like Today.</figcaption></figure>
<figure>{img("zoom-guides-deep.webp", "the five-level WasteTycoon chain, recommended", "shot")}<figcaption>The five-level WasteTycoon chain, full size: each line hangs under its parent's dot and ends at its last descendant.</figcaption></figure>
</div>
<figure style="margin-top:16px;max-width:640px">{img("light-guides-pair.webp", "recommended in light theme", "shot")}<figcaption>Light theme, recommended variant: the colours come from the page's own ink token, so both themes work.</figcaption></figure>
<figure style="margin-top:16px">{img("page-guides.webp", "the whole page with the switch", "shot")}<figcaption>The whole page: the switch sits bottom-right, above the release chip's corner, and remembers your pick.</figcaption></figure>
""")
parts.append(f"""<h3>Measured, every variant (headless Chromium, dark, 1400 × 1500)</h3>
<table><tr><th>Variant</th><th class=num>Top-level row height (S2.2: 32)</th><th class=num>Title inset (S2.2: 36)</th><th class=num>Hovered row: chevron / dot opacity</th><th class=num>Level-2 guide's centre (parent dot at {m['guides']['parent_dot_center_px']} px)</th></tr>{rows_meas}</table>
<p class=small>All five keep Claude's top-level geometry; only rows below the top level change. The guide's centre is its 1 px line's middle, 0.5 px from the parent's dot centre. The ancestors marked for the selected row: {', '.join(m['guides']['ancestors'])}. After a reload the switch still showed the last pick ({m['after_reload']['select']}). No page errors.</p>
<h3>Why faint lines plus your branch</h3><ul>
<li>Your tree goes six levels deep (WasteTycoon → Robot Hand HW). At 14 px a step, levels 4, 5 and 6 are hard to tell apart by position alone. Notion's answer (wider steps) runs out of width at level 6: titles get cut off.</li>
<li>Always-on faint lines show which rows share a parent at a glance. That's Obsidian's file explorer, which you already read all day, so there's nothing to relearn.</li>
<li>The bright branch, and the ancestors in full ink, answer \"where am I?\" from the root down. That's VS Code's one real ancestor cue.</li>
<li>Lines on hover are calmer at rest, but they hide the structure exactly when you glance at the sidebar without touching it.</li>
</ul>""")

# ---------------------------------------------------------------- follow-up
parts.append(f"""<h2>3 · Follow-up: no empty Tracks header</h2>
<p>With every track in a named section and nothing pinned (your tree now), the sidebar drew a <i>Tracks</i> header with
nothing under it, above BAM. It held the view button, so it couldn't simply go. Now the first section's header carries the
view button beside its ×, and a zero-height drop line keeps the tree's place: drag a track onto it and it leaves its
section, as under Pinned. Landed on main @ <code>cf45c4c</code>.</p>
<figure>{img("tracks-header-before-after.webp", "before and after: the empty Tracks header gone, BAM carries the view button", "shot")}
<figcaption>Your real tree, pointer in the sidebar so the header tools show. Left: main before (an empty <i>Tracks ⌄</i> with the view button). Right: after (BAM first, view button and × on its header). Measured in headless Chromium: BAM moves up 38 px, exactly one view button, all 56 rows still drag, no page errors.</figcaption></figure>
""")

# ---------------------------------------------------------------- decision surface
parts.append("""<h2>Where it stands</h2>
<h3>Done and checked</h3><ul>
<li>Three organizations, each rendered in a throwaway app (screenshots above) and written as a text tree. Each one accounts for all 49 tracks.</li>
<li>Proposal 2 applied to <code>~/.vibetracks/tree.json</code> with <code>vt tree section-add / move / section</code>: parents, order and sections match the proposal exactly; Robot Brain's pause is kept.</li>
<li><b>Gate, pytest: 2089 passed, 5 skipped, 1 failed</b> (<code>test_roadmap_api_r4 Y01</code>, red on main too). The first full run hit <i>No space left on device</i> in 91 tests: the machine's root disk was full (132 MB free of 915 GB, not from this work). Those 91 were rerun with their temp dir on <code>/dev/shm</code>: 90 passed, plus Y01. <b>Storybook, full suite on main plus this follow-up: 63 of 63 story files pass, 524 tests</b> (one process per file, because the whole suite in one process trips the machine's 6 % free-memory guard)</li>
<li>The Tracks-header follow-up (<code>cf45c4c</code>): a story written red first (<i>Sidebar over boxes › AllInSections</i>, which also drags a track back out to the tree), green after; the eight pytest files that read the sidebar code pass (84 tests).</li>
<li>Five depth variants plus the remembered switch, merged to main @ <code>2f0db64</code>: two new files (<code>sidebar-clarity.css</code>, <code>sidebar-clarity.js</code>) and two lines in <code>index.html</code>. They don't touch any other lane's files.</li>
</ul>
<h3>Decided for you (each one undoable)</h3><ul>
<li>Applied proposal 2. Undo, run yourself: <code>cp /home/bam/.vibetracks/tree.before-sections-2026-11-25.json /home/bam/.vibetracks/tree.json</code>. Or drag rows, or use ··· › Move to section.</li>
<li>Two new parent lines (RobotDx → Robot Activity, Tycoon CRM → BAM Robotics), and the platform tracks (Reach, Sim to Real, Viz, BT Flow) under Robot SDK. Undo one: <code>vt tree move &lt;id&gt; --parent &lt;old parent&gt;</code>.</li>
<li>The switch's default is the recommended variant. The pick lives in the page's own preferences (like the sidebar width), so it writes nothing and needs no verb. Once you pick, the pick moves into <code>home.css</code> and the switch goes.</li>
</ul>
<h3>Left</h3><ul>
<li>Pick a variant with the switch whenever you're in Preview; the pick then moves into <code>home.css</code> and the switch goes. Stable (4394) shows none of this until the next promote.</li>
</ul>
<h3>Deliberately not done</h3><ul>
<li>No sticky parent rows (VS Code's sticky scroll) and no dimmer text at depth: both change more than depth, and the second fights truthful rendering of titles.</li>
<li>Nothing started on ports 4394-4397, and no promote: Stable stays on its pinned release.</li>
</ul>
""")
parts.append("</main></body></html>")
# WHY the wrapper: at phone width a table scrolls inside itself instead of pushing the whole page sideways
OUT.write_text("".join(parts).replace("<table>", "<div class=tw><table>").replace("</table>", "</table></div>"), encoding="utf-8")
print(OUT, OUT.stat().st_size // 1024, "KB")
