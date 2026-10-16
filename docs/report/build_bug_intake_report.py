"""Build the Oct 16 bug-intake report: bugs in the feature tree (docs/peps/0007, "Bugs") — one self-contained HTML page.

    python3 docs/report/build_bug_intake_report.py --assets <capture dir> --out <report.html>

--assets holds the captures (``red-tab.png``, ``red-check-peek.png``, ``green-tab.png``, ``green-check-peek.png``,
``syn-feature-peek.png``), the two ``spec gaps`` outputs (``gaps-real.txt``, ``gaps-synthetic.txt``) and ``facts.json``
(the red and green shas, the gate counts). The skill's procedure is read from the skill file itself, so the report
cannot drift from it. This script holds only the words that do not change from run to run, and the layout.
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import re
import subprocess
import tempfile
from pathlib import Path

SKILL = Path(__file__).resolve().parents[2] / "agent/claude/vibetracks/SKILL.md"

CAPTIONS = {
    "red-tab": "Red, on the scratch commit: the project header's rename branch leaves its row open. VT-012 is red with \"1 bug · 1 still failing\"; its three regression checks carry a bug glyph, one fails, and the area and the track turn red with it.",
    "green-tab": "Green, on the lane's commit: the same three checks, the same glyph, \"1 bug · 0 still failing\". Nothing turned a new colour; a bug is still pass or fail.",
    "red-check-peek": "Red, the failing check's peek: it leads with the report in Zach's words and where he said it, then the purpose, then Fail, file:line, the message and the run's sha.",
    "green-check-peek": "Green, the same check's peek: the report stays on top forever; the run line now names the fixing commit.",
    "syn-feature-peek": "A bug reported but not reproduced yet (synthetic fixture): the feature's peek lists it under \"Reported, no failing test yet\" with the line that writes its failing test. The tests below carry their reports.",
}

CSS = """
:root{--bg:#fcfcfb;--fg:#1f1e1c;--mut:#6b6862;--line:#e6e3dd;--card:#fff;--acc:#2f6fd8;--ok:#2e7d32;--bad:#c0392b;--chip:#f1efea}
@media (prefers-color-scheme: dark){:root:not([data-theme="light"]){--bg:#0f0f0e;--fg:#ecebe7;--mut:#a29f97;--line:#2a2927;--card:#181817;--acc:#6aa2ff;--ok:#7cc47f;--bad:#ec7e7e;--chip:#232220}}
:root[data-theme="dark"]{--bg:#0f0f0e;--fg:#ecebe7;--mut:#a29f97;--line:#2a2927;--card:#181817;--acc:#6aa2ff;--ok:#7cc47f;--bad:#ec7e7e;--chip:#232220}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1180px;margin:0 auto;padding:28px 16px 80px}h1{font-size:26px;margin:0 0 6px}h2{font-size:19px;margin:38px 0 10px;padding-top:8px;border-top:1px solid var(--line)}
h3{font-size:15px;margin:22px 0 6px}.lede{font-size:16px}.mut{color:var(--mut)}code,pre{font-size:13px;background:var(--chip);border-radius:4px}code{padding:1px 5px}
pre{padding:12px;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere}
img{max-width:100%;border-radius:8px;border:1px solid var(--line);display:block}figure{margin:12px 0}figcaption{color:var(--mut);font-size:13px;margin-top:6px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(420px,1fr));gap:14px}@media (max-width:520px){.grid{grid-template-columns:1fr}}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:14px}@media (max-width:760px){.pair{grid-template-columns:1fr}}
table{border-collapse:collapse;width:100%;font-size:14px}th,td{border-bottom:1px solid var(--line);padding:7px 8px;text-align:left;vertical-align:top}th{color:var(--mut);font-weight:600}
.tw{overflow-x:auto}.ok{color:var(--ok)}.bad{color:var(--bad)}ul,ol{padding-left:22px}li{margin:4px 0}
.q{background:var(--card);border:1px solid var(--line);border-left:3px solid var(--acc);border-radius:8px;padding:10px 14px;margin:10px 0}
.sha{font:13px/1 ui-monospace,monospace;background:var(--chip);border-radius:4px;padding:2px 6px}
"""


def jpeg_data_uri(path: Path, width: int = 1280) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "x.jpg"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(path), "-vf", f"scale='min({width},iw)':-2", "-q:v", "6",
                        str(out)], check=True)
        return "data:image/jpeg;base64," + base64.b64encode(out.read_bytes()).decode()


def figure(key: str, assets: Path) -> str:
    path = assets / f"{key}.png"
    if not path.exists():
        return ""
    caption = html.escape(CAPTIONS[key])
    return f'<figure><img loading="lazy" src="{jpeg_data_uri(path)}" alt="{caption}"><figcaption>{caption}</figcaption></figure>'


def procedure() -> str:
    text = SKILL.read_text(encoding="utf-8")
    found = re.search(r"^## When Zach reports a bug\n(.*?)(?=^## )", text, re.S | re.M)
    return html.escape(found.group(1).strip()) if found else "(the skill has no bug section)"


def build(assets: Path, out: Path) -> None:
    facts = json.loads((assets / "facts.json").read_text())
    red, green = facts["red_sha"], facts["green_sha"]
    gates = "".join(f"<tr><td>{html.escape(name)}</td><td>{html.escape(result)}</td></tr>" for name, result in facts["gates"])
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Bug Intake</title><style>{CSS}</style></head><body><main>
<h1>Bugs in the feature tree</h1>
<p class="lede"><b>A reported bug is now a failing test first, tied to the feature it breaks, and the test stays as a regression guard</b>
 — on <code>claude/vibetracks-bug-intake</code>, not merged. The first worked example is this morning's rename bug, VT-012: red on
 <span class="sha">{html.escape(red[:7])}</span>, green on <span class="sha">{html.escape(green[:7])}</span>.</p>
<div class="q">Zach, Oct 16: "bugs, through what they define doesn't work, end up defining what we DO want it to look like ... make sure that if I report bugs we are dealing with them in the right way."</div>

<h2>The rename bug: red, then green</h2>
<p class="mut">Daily Note Oct 16, "# Bottom Up": "Renaming of project is glitching out". The sidebar lane had already written failing-first stories; they are now tagged as regression checks for VT-012 with that report and its source. Red is a scratch branch (<span class="sha">{html.escape(red[:7])}</span>) with only the fix undone (the project header's rename branch leaves <code>.sgh-row</code> open); the lane's commit is green. <code>spec run --suite storybook</code> on each: {html.escape(facts['red_counts'])} red, {html.escape(facts['green_counts'])} green.</p>
<div class="pair">{figure('red-tab', assets)}{figure('green-tab', assets)}</div>
<div class="pair">{figure('red-check-peek', assets)}{figure('green-check-peek', assets)}</div>

<h2>Reported, not reproduced yet</h2>
<p>No tracker: when a bug cannot be reproduced yet, the skill writes this callout in the affected feature note's body, with his words and a source link, and says what is missing. <code>spec gaps</code> lists it until a regression check on that feature carries the same words.</p>
<pre>{html.escape(facts['callout'])}</pre>
<div class="grid">{figure('syn-feature-peek', assets)}</div>
<h3><code>spec gaps</code> on a synthetic fixture with one reported, unguarded bug</h3><pre>{html.escape((assets / 'gaps-synthetic.txt').read_text())}</pre>
<h3><code>spec gaps</code> on this repo (the rename bug is guarded, so nothing is listed)</h3><pre>{html.escape(chr(10).join((assets / 'gaps-real.txt').read_text().splitlines()[-4:]))}</pre>

<h2>The skill's procedure (read from <code>agent/claude/vibetracks/SKILL.md</code>)</h2>
<pre>{procedure()}</pre>

<h2>How a regression check is marked</h2>
<pre>@proves("VT-012", purpose="A project header in rename mode keeps the tree out of its 26 px row",
        bug="Renaming of project is glitching out", reported="2026-10-16", source="chat")

parameters: {{ proves: {{ 'VT-012': {{ purpose: '…', bug: '…', reported: '2026-10-16', source: '…' }} }} }}</pre>
<p>It adds no state and no colour: a regression check is pass or fail. <code>bug</code> requires <code>reported</code> and <code>source</code>; the mark refuses without them. A feature says "N bugs · M still failing" (distinct reports: one report guarded by three checks counts once). Decision record: the "Bugs" addendum in <code>docs/peps/0007</code>.</p>

<h2>Gates</h2><div class="tw"><table><tr><th>Gate</th><th>Result</th></tr>{gates}</table></div>

<h2>Decision surface</h2>
<ul>
<li><b>Done and proved:</b> marks and validation, the tree and peek, the callout and <code>spec gaps</code>, the skill procedure, PEP addendum; the rename bug red → green with both shas above.</li>
<li><b>Left:</b> browser harnesses' <code>PROVES</code> have no bug form yet (a harness check's name is its purpose; add <code>bug</code> when a harness guards a report).</li>
<li><b>Needs you:</b> whether a callout's words must equal a check's <code>bug=</code> (my default: yes, ignoring case, spacing, quote marks and a final full stop; the match is per feature).</li>
<li><b>Deliberately not done:</b> no tracker, no new colour, no FR text; <code>sidebar.js</code> untouched on the lane (the red proof is one commit on a scratch branch, <code>scratch/bug-intake-red-proof</code>, there to be deleted); nothing merged or pushed.</li>
</ul>
</main></body></html>"""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    build(args.assets, args.out)
    print(f"{args.out} {args.out.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
