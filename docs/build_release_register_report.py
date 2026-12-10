"""Builds the review page for the release register (PEP 0034, Zach's Daily Note Dec 10 2026: "Add release register to vibe tracks — Do
it 1 note per release, so we can view in obsidian base as backdoor").

    python3 -I docs/build_release_register_report.py /home/bam/vibetracks/reports/media/release-register

Reads from that folder: the captures 01-06 (headless Chrome over `vt serve --bundle <scratch> --no-tick` on lane ports 4391/4392),
hero.mp4 (the page's Add release, recorded), cli-transcript.txt and facts.json (shas, gate counts, measurements, written by the session).
Writes ``reports/release-register-2026-12-10.html`` with every image and the video inlined, so it opens offline. The GIF fallback is
linked, not inlined (it is 1.7 MB).
"""
import base64
import html
import json
import sys
from pathlib import Path

M = Path(sys.argv[1])
OUT = M.parent.parent / "release-register-2026-12-10.html"
esc = lambda s: html.escape("" if s is None else str(s))  # noqa: E731
facts = json.loads((M / "facts.json").read_text(encoding="utf-8"))


def img(name: str, alt: str) -> str:
    p = M / name
    if not p.exists():
        return f'<div class="missing">missing capture: {esc(name)}</div>'
    return f'<img src="data:image/png;base64,{base64.b64encode(p.read_bytes()).decode()}" alt="{esc(alt)}" loading="lazy">'


def video(name: str) -> str:
    p = M / name
    return (f'<video controls autoplay muted loop playsinline src="data:video/mp4;base64,{base64.b64encode(p.read_bytes()).decode()}"></video>'
            if p.exists() else '<div class="missing">missing hero.mp4</div>')


def fig(name: str, caption: str) -> str:
    return f"<figure>{img(name, caption)}<figcaption>{esc(caption)}</figcaption></figure>"


transcript = (M / "cli-transcript.txt").read_text(encoding="utf-8")
gate = facts["gate"]
rows = "".join(f"<tr><td>{esc(k)}</td><td>{esc(v)}</td></tr>" for k, v in facts["measured"].items())
files = "".join(f"<li><code>{esc(f)}</code></li>" for f in facts["files"])
page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Release register</title>
<style>
:root {{ --ink:#1d1d1f; --ink2:#5b5b60; --line:#e3e3e6; --bg:#fbfbfa; --card:#fff; --ok:#1f7a4d; --okbg:#e7f4ec; --code:#f3f3f1; }}
@media (prefers-color-scheme: dark) {{ :root {{ --ink:#ececec; --ink2:#a5a5aa; --line:#34343a; --bg:#17171a; --card:#1f1f23; --ok:#6fd49b; --okbg:#173326; --code:#26262b; }} }}
body {{ margin:0; background:var(--bg); color:var(--ink); font:15px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; }}
main {{ max-width:1180px; margin:0 auto; padding:28px 16px 60px; }}
h1 {{ font-size:26px; margin:0 0 6px; }} h2 {{ font-size:19px; margin:34px 0 10px; }}
.verdict {{ background:var(--okbg); color:var(--ok); border-radius:10px; padding:12px 14px; font-weight:600; }}
.sub {{ color:var(--ink2); }}
figure {{ margin:14px 0; }} .nav img {{ width:auto; max-width:100%; }} figure img, video {{ width:100%; border:1px solid var(--line); border-radius:8px; background:var(--card); }}
figcaption {{ color:var(--ink2); font-size:13px; margin-top:4px; }}
.grid {{ display:grid; grid-template-columns:repeat(auto-fit, minmax(420px, 1fr)); gap:14px; }}
pre {{ background:var(--code); border-radius:8px; padding:12px; overflow:auto; font-size:12.5px; line-height:1.45; white-space:pre-wrap; }}
table {{ border-collapse:collapse; width:100%; font-size:14px; }} td {{ border-bottom:1px solid var(--line); padding:6px 8px; vertical-align:top; }}
code {{ background:var(--code); border-radius:4px; padding:0 4px; font-size:13px; }}
ul {{ padding-left:20px; }} .missing {{ color:#b3261e; }}
</style></head><body><main>
<h1>Release register in Vibe Tracks</h1>
<p class="verdict">{esc(facts["verdict"])}</p>
<p class="sub">Zach, Daily Note Dec 10 2026: "Add release register to vibe tracks — Do it 1 note per release, so we can view in obsidian base as
backdoor." One note per release in <code>/home/bam/zach_brain/vibetracks/releases/</code> (the format that already existed, unchanged);
Vibe Tracks reads them into Home › Releases, files new ones with <code>vt release add</code> or the page's Add release, and refuses to
re-release a version: a passed release is never edited, raising the bar is a new version. PEP: <code>docs/peps/0034-release-register.md</code>.</p>

<h2>Hero: Add release on the page, then the same version refused</h2>
{video("hero.mp4")}
<p class="sub">Recorded from <code>vt serve</code> over a scratch copy of the register (port 4392), so no note landed in the vault.
v0.2 is filed, shows in the table at once ({esc(facts["measured"]["new row on the page after the 202"])}), v0.1 loses its <em>latest</em>
badge, a second v0.2 is refused naming v0.3, and the new note opens read-only in the side panel.
GIF fallback: <code>reports/media/release-register/hero.gif</code>.</p>

<h2>The real register, in the real app</h2>
<p class="sub">Zach's two releases, read by <code>vt state --out &lt;scratch&gt;</code> over his real config and served by
<code>vt serve --bundle &lt;scratch&gt; --no-tick --port 4391</code>, driven in headless Chrome at 1400×900.</p>
<figure class="nav">{img("00-sidebar-nav-closeup.png", "The sidebar's top nav")}<figcaption>Close-up of the sidebar's top nav: Releases directly under Home, its tag icon, its count (2) on the right like Feedback's; selected while #/releases is open. Measured: {esc(facts["measured"]["sidebar nav, top to bottom"])}</figcaption></figure>
<div class="grid">
{fig("01-home-releases.png", "Sidebar › Releases (#/releases), also Home's third tab beside Feedback; newest first, latest per sub-assembly as a badge; the views are views/releases.base")}
{fig("02-release-panel.png", "A row opens its note read-only in Zach's Obsidian viewer, with Open in Obsidian (obsidian://open?vault=zach_brain&file=vibetracks/releases/…)")}
{fig("03-add-release-refused.png", "Add release on the real register with v0.1 again: 409, nothing written, the toast names --version v0.2")}
{fig("04-track-rig-releases.png", "The rig track gains a Releases tab (both notes say tracks: [rig]); tracks no release names get no tab")}
{fig("05-added-v0.2.png", "Scratch register after Add release v0.2: v0.1 is no longer latest; Latest only counts 2")}
{fig("06-new-note-panel.png", "The new v0.2 note in the panel: the same properties the Obsidian Base reads")}
</div>

<h2>Measured</h2>
<table>{rows}</table>

<h2>CLI transcript, including the refusal</h2>
<pre>{esc(transcript)}</pre>

<h2>Gate</h2>
<table>
<tr><td><code>python3 -m pytest -q tests</code> on this change</td><td>{esc(gate["mine"])}</td></tr>
<tr><td>the same suite on the base commit <code>{esc(facts["base"])}</code></td><td>{esc(gate["base"])}</td></tr>
<tr><td>new tests, <code>tests/test_release_notes.py</code></td><td>{esc(gate["new"])}</td></tr>
<tr><td><code>npm --prefix storybook test</code></td><td>{esc(gate["storybook"])}</td></tr>
</table>
<p class="sub">{esc(gate["note"])}</p>

<h2>Decided for you</h2>
<ul>{"".join(f"<li>{esc(d)}</li>" for d in facts["decided"])}</ul>
<h2>Not done, on purpose</h2>
<ul>{"".join(f"<li>{esc(d)}</li>" for d in facts["not_done"])}</ul>
<h2>Files</h2>
<ul>{files}</ul>
<p class="sub">Landed: {esc(facts["landed"])}</p>
</main></body></html>
"""
OUT.write_text(page, encoding="utf-8")
print(f"{OUT} ({OUT.stat().st_size // 1024} KB)")
