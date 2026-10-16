"""Build the Oct 16 review report: the feature tree (docs/peps/0007) — one self-contained HTML page.

    python3 docs/report/build_feature_tree_report.py --assets <capture dir> --out <report.html>

The captures (screenshots, the hero video and GIF), the tree as the page read it (``tree.json``), ``gaps.txt`` and the
measured numbers (``sections.json``) are read from --assets and inlined into a page written to the main checkout's
gitignored reports/media/. This script holds only the words that do not change from run to run, and the layout. The
mapping table is built from the tree itself: each linked test's purpose is the sentence its marker carries; the
"why the link holds" column comes from sections.json (a review note, never a requirement).
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import subprocess
import tempfile
from pathlib import Path

SHOTS = {
    "tree": ("spec-1440-dark.png", "The Spec tab on the Vibe Tracks track, 1440 dark: the head (tests passing, HEAD, one chip per suite with its last run), then area → feature, folded features with passed/total, \"No tests\" in words where nothing links."),
    "unfolded": ("unfolded.png", "VT-018 and VT-024 unfolded: under a feature, each test reads as its purpose, then its name, suite and file. A browser check is named in a sentence, so its name is its purpose."),
    "peek": ("a2-peek-check.png", "Click a test: the side peek leads with its purpose, then file:line, its result and the run it came from (HEAD sha), with the run's log one click away."),
    "feature_peek": ("feature-peek.png", "Click a feature: its own words (vibe-description, then its first paragraph), then each test with its purpose, pass or fail, and the sha it ran on."),
    "running": ("a3-running.png", "Re-run on VT-024: its suites run in the background; the head says what is running and for how long, every Re-run is disabled until it ends."),
    "red": ("a3-red.png", "On a scratch commit that breaks one marked story: VT-024 turns red, and so do its area and the track. The storybook chip now names the scratch commit."),
    "green": ("a3-green.png", "Back on the lane's commit, Re-run again: green, and the chip names the lane's commit."),
    "stale": ("stale.png", "After a commit that edits tests/test_edits.py: its test keeps its result and says \"ran on <sha>, before the latest change\"; nothing turns a third colour."),
    "kpi": ("a6-overview-kpi-head.png", "The track's Overview: checks_passing is the L0 KPI tile (a vt-kpi/1 producer), its drivers beside it, computed from the runs."),
    "drill": ("a6-drill-items.png", "Click the KPI → a point → its suite run: the failing tests are listed with their message, the drill-down 0005 gives every producer."),
    "phone": ("phone-390-light.png", "390 px, light: the same tree, Re-run always visible on touch, no sideways scroll."),
    "notests": ("notests.png", "A feature nothing links to says No tests, in words and a neutral dash."),
}

STOCK = [
    ("Per-test results from Python", "none (logs read by eye)", "unittest's own TextTestResult, subclassed (vibetracks/spec/unittest_json.py)",
     "the log is unittest's own; a failing subtest fails its test; setUpClass errors are red; the count equals 'Ran N'"),
    ("Per-story results", "none", "Vitest's stock json reporter beside its default one (--reporter=json --outputFile.json)",
     "each story's id maps back to its export; the count equals numTotalTests"),
    ("Linking a story to a feature", "none", "Storybook's stock story parameters (and tags for filtering)",
     "the purpose sentence sits on the story; a tag without parameters links with no purpose, shown as a gap"),
    ("Linking a browser check", "none", "a module-level PROVES literal read with ast; the harness's own --json",
     "nothing is imported or run to read it; a check's name is its purpose"),
    ("Result storage, KPI head, chart, drill-down, pivot", "a new store was proposed", "the vt-kpi/1 contract (docs/peps/0005), unchanged",
     "checks_passing is a KPI like SPPM: series, runs, items, the peek's runs and items, the Results pivot"),
    ("Proof at a commit", "a green claimed in words", "the projector's 'HEAD <sha>;' line (roadmap/projector/evaluate.py)",
     "every suite's log starts with it; the run row carries the sha; dirty says + dirty"),
    ("Side peek", "none", "<vt-peek> (docs/peps/0006)", "a feature or test opens in it; Back pops one level"),
    ("Tree row", "sidebar.js's tree (being rebuilt by another lane)", "the same Notion row anatomy, self-contained in spec.js",
     "dot, hover chevron that folds, title that opens, counts right; ← → fold"),
]

NOT = [
    "No requirement text anywhere but on a test: a marker's purpose is one sentence about what that test's assertions verify, beside the test.",
    "No FR notes, FR ids, FR-named tests or trace table. The tree is derived on every read from the feature notes Vibe Tracks already has and from the latest runs; delete the results directory and the next run rebuilds it.",
    "No state anyone types: pass, fail, not run yet and no tests come from runs; a feature's vibe-status is shown as written and never reinterpreted.",
    "No verified/validated badges and no stale colour: built, then dropped the same day on Zach's word (\"for now let's just say pass or fail the tests\").",
    "No command from a page or a note: Re-run sends ids; the note names suites by runner kind; the commands are fixed in vibetracks/spec/run.py.",
]

CSS = """
:root{--bg:#fcfcfb;--fg:#1f1e1c;--mut:#6b6862;--line:#e6e3dd;--card:#fff;--acc:#2f6fd8;--ok:#2e7d32;--bad:#c0392b;--chip:#f1efea}
@media (prefers-color-scheme: dark){:root:not([data-theme="light"]){--bg:#0f0f0e;--fg:#ecebe7;--mut:#a29f97;--line:#2a2927;--card:#181817;--acc:#6aa2ff;--ok:#7cc47f;--bad:#ec7e7e;--chip:#232220}}
:root[data-theme="dark"]{--bg:#0f0f0e;--fg:#ecebe7;--mut:#a29f97;--line:#2a2927;--card:#181817;--acc:#6aa2ff;--ok:#7cc47f;--bad:#ec7e7e;--chip:#232220}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1180px;margin:0 auto;padding:28px 16px 80px}h1{font-size:26px;margin:0 0 6px}h2{font-size:19px;margin:42px 0 10px;padding-top:8px;border-top:1px solid var(--line)}
h3{font-size:15px;margin:22px 0 6px}.lede{font-size:16px}.mut{color:var(--mut)}code,pre{font-size:13px;background:var(--chip);border-radius:4px}code{padding:1px 5px}
pre{padding:12px;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere}
video,img{max-width:100%;border-radius:8px;border:1px solid var(--line);display:block}figure{margin:12px 0}figcaption{color:var(--mut);font-size:13px;margin-top:6px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(340px,1fr));gap:14px}.hero{display:grid;grid-template-columns:2fr 1fr;gap:14px;align-items:start}
@media (max-width:760px){.hero{grid-template-columns:1fr}}
table{border-collapse:collapse;width:100%;font-size:14px}th,td{border-bottom:1px solid var(--line);padding:7px 8px;text-align:left;vertical-align:top}th{color:var(--mut);font-weight:600}
.tw{overflow-x:auto}.ok{color:var(--ok)}.bad{color:var(--bad)}ul{padding-left:20px}li{margin:4px 0}a{color:var(--acc)}
.q{background:var(--card);border:1px solid var(--line);border-left:3px solid var(--acc);border-radius:8px;padding:10px 14px;margin:10px 0}
.kv{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px}.kv div{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px 12px}
.kv b{display:block;font-size:22px}
"""


def jpeg_data_uri(path: Path, width: int = 1040) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "x.jpg"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(path), "-vf", f"scale='min({width},iw)':-2", "-q:v", "8",
                        str(out)], check=True)
        return "data:image/jpeg;base64," + base64.b64encode(out.read_bytes()).decode()


def figure(key: str, uris: dict[str, str]) -> str:
    if key not in uris:
        return ""
    _, caption = SHOTS[key]
    return (f'<figure><img loading="lazy" src="{uris[key]}" alt="{html.escape(caption)}">'
            f"<figcaption>{html.escape(caption)}</figcaption></figure>")


def walk(node: dict):
    yield node
    for child in node.get("children") or []:
        yield from walk(child)


def mapping(tree: dict, why: dict[str, str]) -> str:
    rows = []
    shown = None  # the why is said once per feature, then ″ (ditto)
    for node in walk(tree["root"]):
        if node.get("kind") != "feature":
            continue
        fid = node["feature"]["id"]
        for check in node["children"]:
            if check.get("kind") != "check":
                continue
            reason = (why.get(f"{fid}|{check.get('file')}") or why.get(fid) or "") if fid != shown else "″"
            shown = fid
            state = check.get("state")
            rows.append(f"<tr><td><b>{html.escape(fid)}</b><br><span class=mut>{html.escape(node['title'])}</span></td>"
                        f"<td><code>{html.escape(check.get('title') or '')}</code><br><span class=mut>{html.escape(str(check.get('file')))}"
                        f"{':' + str(check['line']) if check.get('line') else ''} · {html.escape(check.get('suite') or '')}</span></td>"
                        f"<td>{html.escape(check.get('purpose') or '(no purpose)')}</td>"
                        f"<td>{html.escape(reason)}</td><td class=\"{'ok' if state == 'pass' else 'bad' if state == 'fail' else 'mut'}\">{html.escape(state or '')}</td></tr>")
    return ("<div class=tw><table><tr><th>Feature</th><th>Test</th><th>Purpose (on the test)</th><th>Why the link holds</th>"
            f"<th>Last run</th></tr>{''.join(rows)}</table></div>")


def build(assets: Path, out: Path) -> None:
    sections = json.loads((assets / "sections.json").read_text())
    tree = json.loads((assets / "tree.json").read_text())
    uris = {key: jpeg_data_uri(assets / name) for key, (name, _) in SHOTS.items() if (assets / name).exists()}
    video = "data:video/mp4;base64," + base64.b64encode((assets / "hero.mp4").read_bytes()).decode()
    gif = "data:image/gif;base64," + base64.b64encode((assets / "hero.gif").read_bytes()).decode()
    gaps = html.escape((assets / "gaps.txt").read_text())
    stock = "".join(f"<tr><td>{html.escape(a)}</td><td>{html.escape(b)}</td><td>{html.escape(c)}</td><td>{html.escape(d)}</td></tr>"
                    for a, b, c, d in STOCK)
    numbers = "".join(f"<div><b>{html.escape(str(value))}</b><span class=mut>{html.escape(label)}</span></div>" for value, label in sections["numbers"])
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Feature Tree</title><style>{CSS}</style></head><body><main>
<h1>The feature tree</h1>
<p class="lede">{sections['verdict']}</p>
<div class="hero"><figure><video controls muted loop playsinline autoplay poster="{uris.get('tree', '')}" src="{video}">Your browser can't play this video; the GIF beside it shows the same flow.</video>
<figcaption>{html.escape(sections['hero'])}</figcaption></figure>
<figure><img src="{gif}" alt="The same flow as a GIF"><figcaption>The same flow as a GIF (smaller, for previews that do not play video).</figcaption></figure></div>
<h2>Measured</h2><div class="kv">{numbers}</div>{sections['acceptance']}
<h2>What you see</h2><div class="grid">{figure('tree', uris)}{figure('peek', uris)}</div>
<div class="grid">{figure('unfolded', uris)}{figure('feature_peek', uris)}</div><div class="grid">{figure('notests', uris)}</div>
<h3>One click: re-run, red, revert, green</h3><div class="grid">{figure('running', uris)}{figure('red', uris)}{figure('green', uris)}</div>
<h3>Stale is a note, not a colour</h3><div class="grid">{figure('stale', uris)}</div>
<h3>The same results as KPIs (vt-kpi/1)</h3><div class="grid">{figure('kpi', uris)}{figure('drill', uris)}</div>
<div class="grid">{figure('phone', uris)}</div>
<h2>How it works</h2>{sections['how']}
<h2>The backfill: which tests prove which features, and why</h2><p class="mut">{html.escape(sections['mapping_note'])}</p>{mapping(tree, sections['why'])}
<h2><code>spec gaps</code></h2><pre>{gaps}</pre>
<h2>Stock parts, not hand-rolled</h2><div class="tw"><table><tr><th>Element</th><th>Before</th><th>Off-the-shelf part</th><th>Behaviour that must survive</th></tr>{stock}</table></div>
<h2>What this is not</h2><ul>{''.join(f'<li>{html.escape(x)}</li>' for x in NOT)}</ul>
<h2>Decision surface</h2>{sections['decisions']}
</main></body></html>"""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    build(args.assets, args.out)
    print(f"{args.out} {args.out.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
