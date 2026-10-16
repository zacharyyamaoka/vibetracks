"""Writes the COMMITTED synthetic story fixtures: the home's own documents, built by the home's own code
(compose.build_home, detail.build_track, detail.build_project) over the committed test fixtures, exactly as
tests/test_home_detail.py builds them. No BAM loop data: the repo is public (real captures go to fixtures/real/,
which is gitignored; see capture_real.py).

    npm --prefix /home/bam/vibetracks/storybook run fixtures

On top of the test fixtures, three things the newer pages read (docs/peps/0005 "Nested tracks", 0006 "Tabs"):
t-subagent nests under t-busy and t-waiting under t-subagent (the home's tree and rollup, a track's sub-tracks);
t-claim declares a README, one custom tab and vibe-kpi on tests/fixtures/kpi/synthetic (its files block, the Results
tab). The README and the tab's HTML are written beside the documents as trackfile.<track>.json, which
storybook/lib/home.js serves for ../trackfile.

WHY paths are normalised: build_home runs over a temporary copy, so the documents carry this machine's temp folder
and home path; both are rewritten to /home/fix so a rebuild on another machine (or the Windows box) gives the same
bytes and no local path lands in the public repo.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
OUT = HERE.parent / "fixtures" / "synthetic"
sys.path[:0] = [str(REPO), str(REPO / "tests")]

from test_home_detail import FIXTURES, NOW, PROJECTION  # noqa: E402  (the test's own inputs, never a copy)
KPI = REPO / "tests" / "fixtures" / "kpi" / "synthetic"
# The files this script owns in OUT (the KPI, pivot, facet and project-KPI fixtures beside them come from the other
# make_*.py scripts and are left alone).
OWN = ("home.json", "project.*.json", "track.*.json", "trackfile.*.json")

README = """# Claim fixture: where the track stands

*Synthetic: written for the storybook fixtures, not by a loop.*

## The claim

One ruler, frozen before the wave: **rungs green or done** out of the roadmap's 62.

| Wave | Rungs | Audit |
|---|---|---|
| W1 | 5 | unsound |
| W2 | 8 | sound with fixes |

## Next

1. Close the two audit findings.
2. Re-run the wave on the frozen ruler.
"""
TAB = """<!doctype html><meta charset="utf-8"><title>Wave notes</title>
<style>body{font:14px system-ui;margin:16px}</style>
<h1>Wave notes</h1><p>A track's own page, sandboxed: synthetic content for the storybook fixtures.</p>
"""


def nest_and_files(root: Path, workspace: Path) -> dict[str, dict]:
    """Nesting, a README, a tab and vibe-kpi in the copied workspace; returns trackfile bodies by track id."""
    tracks = workspace / "tracks"

    def add(track_id: str, lines: str) -> None:
        note = tracks / f"{track_id}.md"
        text = note.read_text(encoding="utf-8")
        note.write_text(text.replace("vibe-sessions:", f"{lines}\nvibe-sessions:", 1), encoding="utf-8")

    add("t-subagent", "vibe-parent: t-busy")
    add("t-waiting", "vibe-parent: t-subagent")
    files = root / "files"
    files.mkdir()
    (files / "README.md").write_text(README, encoding="utf-8")
    (files / "wave-notes.html").write_text(TAB, encoding="utf-8")
    kpi = root / "kpi"
    shutil.copytree(KPI, kpi)
    # every file time is the fixture clock's, so the files block (mtime, runs_stamp) is the same bytes on every rebuild
    for made in [files, *files.iterdir(), kpi, *kpi.rglob("*")]:
        os.utime(made, (NOW - 3600, NOW - 3600))
    add("t-claim", f"vibe-readme: {files / 'README.md'}\nvibe-kpi: {kpi}\nvibe-tabs:\n  - {{title: Wave notes, path: {files / 'wave-notes.html'}}}")
    return {"t-claim": {"readme": README, "tabs": [TAB]}}
from vibetracks.home import compose, detail  # noqa: E402
from vibetracks.home.compose import build_home  # noqa: E402


def normalise(text: str, tmp: Path) -> str:
    text = text.replace(str(tmp.resolve()), "/home/fix").replace(str(tmp), "/home/fix")
    home = os.path.expanduser("~")
    text = text.replace(home, "/home/fix")
    return re.sub(r"/tmp/tmp[\w-]+", "/home/fix", text)


def main() -> None:
    with tempfile.TemporaryDirectory() as name:
        root = Path(name)
        for part in ("claude-fixa", "proc", "workspace"):
            shutil.copytree(FIXTURES / part, root / part)
        workspace = root / "workspace"
        audits = root / "audits"
        audits.mkdir()
        # The same three audit rounds tests/test_home_detail.py writes, so the Auditor tab has every verdict tone.
        (audits / "2026-10-08-claim-r1.md").write_text("**UNSOUND - the ruler can be gamed.**\n\nDetail.\n", encoding="utf-8")
        (audits / "2026-10-08-claim-r1.log").write_text("OpenAI Codex v0.159\n--------\nmodel: gpt-6.1-sol\nprovider: openai\n"
                                                        "reasoning effort: xhigh\n", encoding="utf-8")
        (audits / "2026-10-08-claim-r1-prompt.md").write_text("# prompt\n", encoding="utf-8")
        (audits / "2026-10-08-claim-r2.md").write_text("SOUND WITH FIXES: two minor findings.\n", encoding="utf-8")
        for i, made in enumerate(sorted(audits.iterdir())):  # file times are the audit times: pin them to the clock
            os.utime(made, (NOW - 7200 + 600 * i, NOW - 7200 + 600 * i))
        note = workspace / "tracks" / "t-claim.md"
        text = note.read_text(encoding="utf-8")
        note.write_text(text.replace("vibe-sessions:", f'vibe-audits: ["{audits}/*-claim-*.md"]\nvibe-sessions:', 1), encoding="utf-8")
        bodies = nest_and_files(root, workspace)
        (workspace / "projects").mkdir(exist_ok=True)
        (workspace / "projects" / "fixture.vibetrack").write_text(
            "vibetracks:\n  version: 1\n  kind: project\n  name: Fixture Robotics\n  roots: [/home/fix]\n", encoding="utf-8")
        doc = build_home(workspace, claude_homes=[root / "claude-fixa"], proc_root=root / "proc", now=NOW,
                         projection=PROJECTION, needs={})
        last = compose.LAST[str(workspace.resolve())]
        files: dict[str, object] = {"home.json": doc}
        for project in doc["projects"]:
            page = detail.build_project(doc, last, project["id"])
            if page is not None:
                files[f"project.{project['id']}.json"] = page
            for track in project["tracks"]:
                page = detail.build_track(doc, last, track["id"])
                if page is not None:
                    files[f"track.{track['id']}.json"] = page
        for track_id, body in bodies.items():
            files[f"trackfile.{track_id}.json"] = body
        OUT.mkdir(parents=True, exist_ok=True)
        for pattern in OWN:
            for old in OUT.glob(pattern):
                old.unlink()
        for fname, body in files.items():
            text = normalise(json.dumps(body, indent=1, ensure_ascii=False), root)
            # timing_ms is how long this machine took; it would make every rebuild a diff.
            text = re.sub(r'"timing_ms": (\{[^}]*\}|[0-9.]+)', '"timing_ms": null', text)
            # A revision hashes the note's bytes, which hold the temp audit path: name each one by its order instead.
            revs: dict[str, str] = {}
            text = re.sub(r'"revision": "([0-9a-f]{16})"',
                          lambda m: f'"revision": "{revs.setdefault(m.group(1), f"fixture-rev-{len(revs) + 1}")}"', text)
            (OUT / fname).write_text(text + "\n", encoding="utf-8")
        print(f"{len(files)} synthetic fixtures -> {OUT}")
        print("projects:", [p["id"] for p in doc["projects"]], "states:", sorted({t["state"]["word"] for p in doc["projects"] for t in p["tracks"]}))
        print("nested:", {t["id"]: t["tree"]["parent"] for p in doc["projects"] for t in p["tracks"] if t.get("tree", {}).get("parent")},
              "files:", {k[6:-5]: bool(v.get("files", {}).get("readme")) for k, v in files.items() if k.startswith("track.")})


if __name__ == "__main__":
    main()
