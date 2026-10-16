"""Build the Oct 16 review report: the Notion-style sidebar, three project models, the rename fix — one HTML page.

    python3 docs/report/build_sidebar_notion_report.py --assets <capture dir> --out <report dir>/index.html

The captures (screenshots of the real home, the hero video, Zach's own reference screenshots) show BAM data, so they
never enter this public repo: they are read from --assets, inlined into the page (stills as WebP, the video as MP4),
and the GIF fallback is copied beside it, all in the main checkout's gitignored reports/media/. This script holds only
the words and the layout.

--assets holds: hero.mp4, hero.gif, shots/<name>.png (sidebar captures), before/<name>.png (the base commit), ref/<name>.png
(Zach's Notion, status-dot and Storybook screenshots from the Oct 16 daily note).
"""

from __future__ import annotations

import argparse
import base64
import html
import io
import shutil
from pathlib import Path

from PIL import Image

E = html.escape

# key -> (path under --assets, caption)
SHOTS = {
    "calm": ("shots/calm-row.png", "At rest: each row leads with its status dot, Claude Code's 26 px row and 13 px type."),
    "hover": ("shots/hover-row.png", "Hovered: the same slot shows the fold chevron (the dot steps aside), and ··· appears on the right."),
    "nosub": ("shots/no-subtracks.png", "Every row unfolds, like a Notion page; one with nothing below says so."),
    "menu": ("shots/menu.png", "··· holds only actions that work today: Rename (the fenced inline rename), Open in Clank (when the track has a dashboard), Copy note path."),
    "v1": ("shots/v1-1440-dark.png", "V1 · Every row is a track"),
    "v2": ("shots/v2-1440-dark.png", "V2 · Projects are sections"),
    "v3": ("shots/v3-1440-dark.png", "V3 · V1 + a Needs-you shelf"),
    "full": ("shots/v1-1440-dark-full.png", "The whole page at 1440, V1 applied: the switch sits bottom-right, above where the Stable/Preview chip goes."),
    "phone": ("shots/v1-390-light.png", "390 px, light, the drawer open (V1): nothing scrolls sideways; the temporary switch sits under the open drawer."),
    "today": ("before/sidebar-today-dark.png", "Before (main, 76f9f0c): project headers with 'N folders', the fold caret after the name."),
    "bug_before": ("before/rename-project-before.png", "Before, reproduced headless on main: double-click 'BAM Robotics'. The input is 10 px wide and the project's tracks are laid out on top of it."),
    "bug_after_v1": ("shots/rename-after-v1.png", "After, V1: the project row becomes its own input, the tracks stay 28 px below."),
    "bug_after_v2": ("shots/rename-after-v2.png", "After, V2: the header's input in its own row."),
    "ref_zach_bug": ("ref/rename-bug-zach.png", "Zach's screenshot, Oct 16 07:45: 'Renaming of project is glitching out'."),
    "ref_row": ("ref/notion-row-hover.png", "Notion, hovered: the chevron in the leading slot, + and ··· on the right."),
    "ref_dots": ("ref/vt-dots.png", "Vibe Tracks' status dots, which replace Notion's page icons."),
    "ref_tree": ("ref/notion-tree.png", "Notion's tree: nested pages one step in, long titles ellipsized."),
    "ref_tree_long": ("ref/notion-sidebar.png", "Notion's sidebar: Favorites on top, then the tree."),
    "ref_sb": ("ref/storybook-sidebar.png", "Storybook's sidebar, the other reference: chevrons lead every row."),
}

VARIANTS = [
    ("v1", "V1 · Every row is a track", "default",
     "A project is a top-level row with a track's anatomy: its dot, a hover chevron, ···, its name a little heavier. It has no "
     "state of its own, so its dot is its tracks' worst own dot, and its tooltip says “rolled up from N tracks (worst: …)”. "
     "The title opens the project page; the chevron folds it. No section headers, no “N folders”.",
     "Projects become top-level track notes later: a project is a track with children (vibe-parent), its folders move into that "
     "note. Today it is mapped in the view only; the descriptors in workspace/projects/ are untouched."),
    ("v2", "V2 · Projects are sections", "",
     "A project is a quiet section header like Notion's “Teamspaces” / “Private”: a small muted label, no dot, no roll-up. Click "
     "it (or its hover chevron) to fold the section; ··· holds Open project page, Rename and Copy project file path. The folder "
     "count moved into the header's tooltip.",
     "Projects stay what they are: descriptors (a name and its folders) that group tracks and never roll up. Tracks nest by "
     "vibe-parent beneath."),
    ("v3", "V3 · V1 + a Needs-you shelf", "",
     "V1's tree, plus a Notion-Favorites-style shelf on top that lists only the tracks whose derived state needs you, oldest wait "
     "first, with their age. The first glance answers “what needs me”.",
     "V1's model plus a view over derived state; no data. It overlaps the Review row's count, so picking it may mean folding "
     "Review into the shelf later."),
]

STOCK_OPTIONS = [
    # criterion, weight, (a), (b), (c)
    ("Custom row: dot ↔ chevron in one slot, hover actions", "5",
     "yes: the row is our own markup", "partly: the expand button sits in shadow DOM ahead of the label; the dot must be pushed into "
     "it through ::part overrides, and a leaf has no expand button at all", "yes: a row renderer"),
    ("Keyboard + ARIA tree", "4", "yes: already WAI-ARIA's tree pattern (measured by home_nested)", "yes, built in", "yes, built in"),
    ("Keep-alive across the 10 s whole-page re-render", "5",
     "yes: fold state lives in VT.S, the row is a string", "re-created every poll; Lit renders its shadow DOM a frame later",
     "the React root would remount every poll unless the sidebar leaves app.js's render loop: a rewrite of the page shell"),
    ("Claude Code typography and density", "4", "unchanged", "override Web Awesome's tokens and parts", "unchanged (we render the rows)"),
    ("Footprint (measured, esbuild --minify)", "3", "+20.7 KB source, +6.0 KB gzip (sidebar.js, rename.js, home.css, core.js: all three models, the menu, their comments)",
     "148 KB min / 38 KB gzip (tree + tree-item + Lit)", "331 KB min / 99 KB gzip (React 19.3.1, react-dom, react-arborist, react-dnd) and a build step for a no-bundler page"),
    ("Drag to reparent, later", "1", "hand-built (HTML5 drag on rows); the fenced vibe-parent write is the real work either way",
     "not built in", "built in (react-dnd)"),
]

STOCK_MAP = [
    ("Tree rows: nesting, indent, roll-up pip", "sidebar.js treeOf / trackRow (lane N, N2)", "kept: the same vanilla code", "26 px rows, 13 px type, 14 px per level, a dot is the track's own state"),
    ("Disclosure and keys", "sidebar.js keydown (WAI-ARIA tree view pattern)", "WAI-ARIA APG “Tree View” (a spec, no library); extended to project rows", "← → fold and unfold, ↑ ↓ move, Enter opens, focus kept across the poll"),
    ("Chevron in the dot's slot, ··· on hover", "a caret after the name", "Notion's row convention, copied; no library", "same x and y as the dot (±1 px); the title opens, the chevron folds"),
    ("Row menu", "none", "the page's own .menu popover (acctmenu's)", "only actions that work today"),
    ("Fold state", "VT.S.tree / VT.S.side in localStorage", "unchanged (stock seam), plus VT.S.leaf for opened leaves", "survives the poll and a reload"),
    ("Rename", "rename.js, fenced writes", "unchanged (stock seam); ··· › Rename calls the same start()", "Esc sends nothing; a stale revision is refused"),
    ("Variant switch", "none", "a native <select>, outside the re-rendered root", "remembered (localStorage, try/catch), never under the Stable/Preview chip"),
]

GATES = [
    ("python3 -m unittest discover -s tests", "652 ran · exactly the 6 known reds", "test_kinsim_burn_up_and_weighted, test_deleting_one_matching_rule_never_loses_the_session, RaceTest ×2, test_human_times_say_their_zone, test_live_grasping"),
    ("python3 -m unittest discover -s clank/backend", "39 ran · OK", ""),
    ("storybook npm test (default data)", "284 / 284", "274 before; +10 stories: fold vs open, focused row, menu open, three rename geometries, the three project models, the v2 header fold"),
    ("storybook npm test (VITE_VT_SB_DATA=synthetic)", "284 / 284", ""),
    ("tests/browser/home_sidebar_notion.py (new)", "43 / 43 real workspace · 43 / 43 nested workspace", "the acceptance list: slot swap, fold vs open, poll and reload, keys, ···, rename in all three variants, switch vs chip, 390"),
    ("tests/browser/home_r3.py (frozen)", "78 / 78 in V1, V2 and V3", "one V1 run read 76 / 78 on the track page's Agents tab (a live session ended mid-check); the rerun was 78 / 78"),
    ("tests/browser/home_tabs.py (frozen, real)", "47 / 49", "the same 2 FAILs on main 76f9f0c: “rows are collapsed to the model families” at 1440 and 390 (the Results pivot over today's runs; not the sidebar)"),
    ("tests/browser/home_nested.py (frozen, synthetic)", "V2 74 / 74 · V1 and V3 72 / 74", "V1/V3: “sidebar rows are tree items with their level · Charlie aria-level 4” at 1440 and 390: the project is the tree's level 1, so every track is one level deeper"),
    ("tests/browser/home_b2.py (frozen, real)", "V2 62 / 64 · V1 and V3 abort after 16", "V2: “each project header shows its folder count” (dark, light): the label Zach found confusing is gone. V1/V3: “group headers 12 px text-muted”, “each project header shows its folder count”, “clicking a project header collapses and restores it” (the click opens the project page instead), then an uncaught TimeoutError: the next step expects the home page"),
]

CSS = """
:root { color-scheme: light; --bg: #fcfcfb; --surface: #fff; --ink: #0b0b0b; --ink2: #52514e; --ink3: #898781; --line: rgba(11,11,11,.1);
  --accent: #2a78d6; --warn: #fab219; --ok: #2f7a4a; --bad: #8e2626; --chip: rgba(11,11,11,.05); }
@media (prefers-color-scheme: dark) { :root { color-scheme: dark; --bg: #0d0d0d; --surface: #161616; --ink: #f0efec; --ink2: #c3c2b7; --ink3: #898781;
  --line: #262626; --ok: #6fbf8b; --bad: #ec7e7e; --chip: rgba(255,255,255,.06); } }
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--ink); font: 15px/1.55 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
main { max-width: 1120px; margin: 0 auto; padding: 36px 24px 80px; }
h1 { font-size: 28px; line-height: 1.2; margin: 0 0 6px; letter-spacing: -.01em; }
h2 { font-size: 19px; margin: 48px 0 10px; padding-top: 14px; border-top: 1px solid var(--line); }
h3 { font-size: 15px; margin: 18px 0 6px; }
p, li { color: var(--ink2); } b, strong { color: var(--ink); }
.sub { color: var(--ink3); margin: 0 0 18px; }
.verdict { font-size: 17px; color: var(--ink); background: var(--surface); border: 1px solid var(--line); border-left: 3px solid var(--accent); border-radius: 8px; padding: 14px 16px; margin: 14px 0 20px; }
.verdict p { margin: 6px 0 0; font-size: 14px; }
code { font: 12.5px ui-monospace, SFMono-Regular, Menlo, monospace; background: var(--chip); padding: 1px 5px; border-radius: 4px; color: var(--ink); }
figure { margin: 0; } figcaption { color: var(--ink3); font-size: 13px; margin-top: 6px; }
img, video { max-width: 100%; height: auto; display: block; border-radius: 8px; border: 1px solid var(--line); background: #111; }
.hero video { width: 100%; max-height: none; }
.row figure img { max-height: 560px; width: auto; }
.row.three > figure img { max-height: 760px; }
.row { display: grid; gap: 18px; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); align-items: start; }
.row.two { grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); }
.var { background: var(--surface); border: 1px solid var(--line); border-radius: 10px; padding: 14px; }
.var h3 { margin-top: 0; display: flex; gap: 8px; align-items: center; }
.tag { font-size: 11px; font-weight: 600; color: #1a1200; background: var(--warn); border-radius: 10px; padding: 1px 7px; }
.var p { font-size: 13.5px; margin: 6px 0; }
.var .model { color: var(--ink); }
table { width: 100%; border-collapse: collapse; font-size: 13.5px; margin: 8px 0; }
th, td { text-align: left; vertical-align: top; padding: 8px 10px; border-bottom: 1px solid var(--line); }
th { color: var(--ink3); font-weight: 500; font-size: 12.5px; }
td { color: var(--ink2); } td:first-child { color: var(--ink); }
.scroll { overflow-x: auto; }
.pick td.win { color: var(--ok); }
.ref { opacity: .95; }
.ref img { background: #191919; }
.note { font-size: 13px; color: var(--ink3); }
ul.packet li { margin: 6px 0; }
.ok { color: var(--ok); } .bad { color: var(--bad); }
@media (max-width: 600px) { main { padding: 20px 16px 60px; } h1 { font-size: 23px; } }
"""


def img_uri(path: Path, max_w: int | None = None) -> str:
    im = Image.open(path)
    im = im.convert("RGB")
    if max_w and im.width > max_w:
        im = im.resize((max_w, round(im.height * max_w / im.width)), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "WEBP", quality=84, method=6)
    return "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--assets", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    a = ap.parse_args()
    out = a.out
    out.parent.mkdir(parents=True, exist_ok=True)
    uris = {k: img_uri(a.assets / p, 1600) for k, (p, _c) in SHOTS.items() if (a.assets / p).exists()}
    missing = [p for k, (p, _c) in SHOTS.items() if k not in uris]
    if missing:
        raise SystemExit(f"missing assets: {missing}")
    video = "data:video/mp4;base64," + base64.b64encode((a.assets / "hero.mp4").read_bytes()).decode()
    shutil.copyfile(a.assets / "hero.gif", out.parent / "hero.gif")

    def fig(key: str, cls: str = "") -> str:
        return f'<figure class="{cls}"><img src="{uris[key]}" alt="{E(SHOTS[key][1])}" loading="lazy"><figcaption>{E(SHOTS[key][1])}</figcaption></figure>'

    h = [f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'>"
         f"<title>Notion-style sidebar</title><style>{CSS}</style></head><body><main>"]
    h.append("<h1>A Notion-style sidebar, in three project models</h1>")
    h.append("<p class='sub'>Vibe Tracks home · Oct 16, 2026 · prototype in the real app, headless captures from the lane on :4491 (real workspace)</p>")
    h.append("<div class='verdict'><b>The row is Notion's now: the status dot and the fold chevron share one slot, the title opens and the chevron folds. "
             "Three project models switch live from a temporary drop-down bottom-right; V1 “every row is a track” is the default. The project "
             "rename glitch is fixed.</b><p>On the lane branch, not merged. Same document, no file-format change. The cost: V1 changes what three "
             "frozen checks assert about project headers (listed under Proof). V2 keeps them all except the “N folders” label you asked to drop.</p></div>")

    h.append("<h2>Hero: hover, fold, open, ···, switch</h2>")
    h.append(f"<figure class='hero'><video src='{video}' autoplay muted loop playsinline controls></video>"
             "<figcaption>18 s, recorded headless from the running page: hover “Sim to Real” (its dot becomes the chevron), click the chevron "
             "to fold and unfold (the page doesn't move), click “Grasping” to open it (it doesn't fold), open its ···, then switch V2 → V3 → V1. "
             "The arrow cursor is drawn by the recorder. <a href='hero.gif'>GIF fallback</a>.</figcaption></figure>")

    h.append("<h2>The row</h2>")
    h.append("<p>Notion's answer to “click to open vs click to fold”: the fold target is always the leading slot, the open target is always the title. "
             "Here the slot holds the track's own derived dot (plus the roll-up pip when a sub-track is worse) until you hover or focus it.</p>")
    h.append(f"<div class='row two'>{fig('ref_row', 'ref')}{fig('ref_dots', 'ref')}</div>")
    h.append(f"<div class='row two'>{fig('calm')}{fig('hover')}</div>")
    h.append(f"<div class='row two'>{fig('nosub')}{fig('menu')}</div>")
    h.append("<p class='note'>Measured on the page (getBoundingClientRect): the chevron's centre is the dot's centre (0 px apart); rows stay 26 px and 13 px "
             "in every variant; the chevron leaves <code>location.hash</code> alone, the title leaves the fold alone; the fold survives the 10 s poll and a reload; "
             "← → fold and unfold, Enter opens. No + on the row: creating a sub-track isn't built, so it isn't shown.</p>")

    h.append("<h2>Three project models, same data</h2>")
    h.append(f"<div class='row three'>{fig('v1')}{fig('v2')}{fig('v3')}</div>")
    h.append("<div class='row'>")
    for key, name, tag, what, model in VARIANTS:
        h.append(f"<div class='var'><h3>{E(name)}{' <span class=tag>default</span>' if tag else ''}</h3><p>{E(what)}</p>"
                 f"<p class='model'><b>Data model:</b> {E(model)}</p></div>")
    h.append("</div>")
    h.append(f"<div class='row two'>{fig('ref_tree_long', 'ref')}{fig('ref_tree', 'ref')}</div>")
    h.append(f"<div class='row two'>{fig('today')}{fig('ref_sb', 'ref')}</div>")
    h.append(f"<div class='row two'>{fig('full')}{fig('phone')}</div>")

    h.append("<h2>Pick one</h2>")
    h.append("<p><b>V1 is applied as the default</b> (your words: “unify … just have a Track … perhaps we call the top level tracks projects”). "
             "Switch with the drop-down bottom-right; the choice is remembered in this browser. What each pick commits you to:</p><ul class='packet'>"
             "<li><b>V1</b> → projects become top-level track notes later (a project is a track with children); the roll-up dot is already computed in the view. "
             "Three frozen header assertions in home_b2 and the aria-level one in home_nested get rewritten to match.</li>"
             "<li><b>V2</b> → projects stay descriptors that group tracks without rolling up (“a grouping of tracks, no?”). Passes every frozen check except the "
             "“N folders” label (and home_tabs' two failures, which main has too).</li>"
             "<li><b>V3</b> → V1 plus the shelf; the shelf is a view, so it can be added or dropped at any time. Worth deciding with Review: both answer “what needs me”.</li>"
             "</ul><p class='note'>If you say nothing, V1 stays the default and the switch stays until you pick; removing the losers is one commit.</p>")

    h.append("<h2>The rename glitch: found, fixed, pinned</h2>")
    h.append(f"<div class='row two'>{fig('ref_zach_bug', 'ref')}{fig('bug_before')}</div>")
    h.append(f"<div class='row two'>{fig('bug_after_v1')}{fig('bug_after_v2')}</div>")
    h.append("<p><b>Cause.</b> In <code>sidebar.js</code>, the project header's rename branch opened two <code>&lt;div&gt;</code>s and closed one. "
             "The browser closed the header row at the end of the group instead, so the project's whole track tree became children of the 26 px "
             "<code>display:flex</code> header row: the tracks were laid out side by side over the input, the input shrank to 10 px, “3 folders” "
             "was crushed beside it, and whichever track slid under your cursor showed its stale tooltip. Track rows were never affected (their rename "
             "branch was balanced); the page-title rename is an <code>&lt;h1&gt;</code> and was fine.</p>"
             "<p><b>Fix.</b> The header closes both divs; V1's project row renames as one balanced row; the row keeps its dot while it is an input; and "
             "a double-click on the chevron or ··· never starts a rename.</p>"
             "<p><b>Test.</b> Storybook <code>Patterns/Sidebar tree › Rename a project · v2 header</code> (and the V1 project and track cases) measures the input "
             "inside its own 26 px row, at least 100 px wide, the next row 28 px below. Undoing only the fix turns it red "
             "(<code>expected 59 to be greater than 100</code>); the new lane check repeats it on the real page in all three variants.</p>")

    h.append("<h2>Stock part: keep the vanilla tree</h2>")
    h.append("<p>You named react-arborist or a shadcn-style tree. The constraint that decides it: the home is plain JS served as static files, no bundler, "
             "and the whole page re-renders from the document every 10 s. Weighted criteria first, then the three options:</p>")
    h.append("<div class='scroll'><table class='pick'><tr><th>Criterion</th><th>Weight</th><th>(a) extend the vanilla tree <span class='ok'>· chosen</span></th>"
             "<th>(b) Web Awesome <code>&lt;wa-tree&gt;</code> 3.14.0 (MIT)</th><th>(c) react-arborist 4.0.1 (MIT), React island</th></tr>")
    for c, w, x, y, z in STOCK_OPTIONS:
        h.append(f"<tr><td>{E(c)}</td><td>{E(w)}</td><td class='win'>{E(x)}</td><td>{E(y)}</td><td>{E(z)}</td></tr>")
    h.append("</table></div>")
    h.append("<p><b>What the rejected ones would have cost.</b> (b): 38 KB gzip, ::part overrides to put the dot where its expander goes, a hand-built "
             "“every row unfolds” anyway, and a re-rendered tree on every poll. (c): 99 KB gzip as a vendored prebuilt bundle, a build step for a page "
             "that has none, and taking the sidebar out of app.js's render loop — a rewrite of the shell — to buy drag-to-reparent, whose real work "
             "(a fenced vibe-parent write) is the same in all three.</p>")
    h.append("<div class='scroll'><table><tr><th>Element</th><th>Today</th><th>Off-the-shelf part</th><th>Behaviour that must survive</th></tr>")
    for row in STOCK_MAP:
        h.append("<tr>" + "".join(f"<td>{E(x)}</td>" for x in row) + "</tr>")
    h.append("</table></div>")

    h.append("<h2>Proof</h2><div class='scroll'><table><tr><th>Gate</th><th>Result</th><th>Detail</th></tr>")
    for g, r, d in GATES:
        h.append(f"<tr><td><code>{E(g)}</code></td><td>{E(r)}</td><td>{E(d)}</td></tr>")
    h.append("</table></div>")
    h.append("<p class='note'>Frozen checks were not edited. V2 and V3 were measured by serving a scratch copy whose only change is the default variant.</p>")

    h.append("<h2>Not done, on purpose</h2><ul class='packet'>"
             "<li>No + on rows and no drag-to-reparent: both need a fenced write to <code>vibe-parent</code> that doesn't exist yet.</li>"
             "<li>No file-format change: V1's “project as a track” is mapped in the view; the descriptors stay.</li>"
             "<li>Touch has no hover: on a phone the chevron shows on focus, and a tap on the dot's slot folds the row. Discoverable enough for a prototype, not for good.</li>"
             "<li>The “Other” sessions keep Claude's header in every variant.</li></ul>")
    h.append("</main></body></html>")
    out.write_text("".join(h), encoding="utf-8")
    print(f"{out} · {out.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
