"""A track note's README and custom tabs (docs/peps/0006, "Tabs" and "README"): the registry's checks and the
``/trackfile`` route (vibetracks/home/trackfile.py).

    python3 -m unittest tests/test_home_trackfile.py      (from the repo root)

What is pinned here:
- ``vibe-readme`` is one absolute ``.md`` path; ``vibe-tabs`` is at most six ``{title, path}`` with a 1-40 character
  title and an absolute ``.html`` path; a refused entry is left out and named, the others still show;
- a work-track note carries them (``WorkTrack.readme`` / ``.tabs``), and its refusals are registry problems;
- the route serves only what the note declares, addressed by index (never by a path): the README as text/markdown, a
  tab as text/html with a ``sandbox`` CSP; an undeclared index, an unknown track and a missing file answer 404; a file
  over its cap (README 256 KB, tab 8 MB) answers 413; a malformed query 400; anything but GET 501;
- the track document's ``files`` block (detail.page_files): links, sizes, the problems naming the note, ``kpi``.

Sanitising the README is the page's (readme.js: stock marked + DOMPurify); tests/browser/home_tabs.py measures it.
Fixtures: B1's frozen workspace (tests/fixtures/home/) copied to a temp dir with synthetic notes (public repo).
tests/browser/home_tabs.py serves the same workspace (``make_workspace``).
"""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from clank.backend import mounts
from vibetracks.dashboard import registry
from vibetracks.home import detail, trackfile

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "home"
KPI = Path(__file__).resolve().parent / "fixtures" / "kpi" / "synthetic"
PROJECT = "Tabs Lab"
README = """# Tabs lab: where the fixture stands

*Synthetic README for the tabs lane.* It has **bold**, a [link out](https://example.org) and a [relative link](notes.md).

## A table

| Model | Success | Time |
|---|---|---|
| conv-m | 51.0% | 2.1 s |
| ptx-l | 52.4% | 0.93 s |

## Some code

```python
print("hello")
```

<script>window.__readmeInjected = true</script>
<img src="x" onerror="window.__readmeInjected = true">

- one
- two
"""
HELLO = """<!doctype html><meta charset="utf-8"><title>Hello tab</title>
<h1 id="hello">Hello from a custom tab</h1>
<p id="probe">probing…</p>
<script>
  let reached = 'no';
  try { reached = parent.document ? 'yes' : 'no'; } catch (e) { reached = 'blocked'; }
  let stored = 'no';
  try { localStorage.setItem('x', '1'); stored = 'yes'; } catch (e) { stored = 'blocked'; }
  document.getElementById('probe').textContent = `scripts run · parent ${reached} · storage ${stored} · origin ${self.origin}`;
</script>
"""


def note(track_id: str, title: str, extra: str = "", marker: str = "activity") -> str:
    lines = ["---", f"vibe-track: {marker}", f"vibe-id: {track_id}", f"vibe-title: {json.dumps(title)}", "vibe-status: running",
             "vibe-priority: 1", "vibe-owner: fixture", f"vibe-project: {PROJECT}", "vibe-sessions:", "  branches: [claude/t-busy-*]"]
    if extra:
        lines.append(extra.rstrip("\n"))
    return "\n".join(lines) + f"\n---\n\n# {title}\n\nSynthetic tabs fixture.\n"


def make_workspace(root: Path) -> Path:
    """The fixture account, /proc and workspace under ``root``; the track notes replaced by the tabs set:

    - tabs-lab: a README (headings, a table, code, an injection attempt), two custom tabs (a page whose script probes
      its sandbox, and a 9 MB page), and vibe-kpi on the synthetic KPI producer (the Results tab);
    - tabs-bad: a relative README, a 41-character tab title, a relative tab path, a .txt tab and eight tabs;
    - tabs-gone: a README and a tab that do not exist; tabs-plain: nothing declared.
    """

    for name in ("claude-fixa", "proc", "workspace"):
        shutil.copytree(FIXTURES / name, root / name)
    files = root / "files"
    files.mkdir()
    (files / "README.md").write_text(README, encoding="utf-8")
    (files / "hello.html").write_text(HELLO, encoding="utf-8")
    (files / "big.html").write_bytes(b"<!doctype html><p>big</p>" + b" " * (9 * 1024 * 1024))
    kpi = root / "kpi"
    shutil.copytree(KPI, kpi)
    tracks = root / "workspace" / "tracks"
    for old in tracks.glob("*.md"):
        old.unlink()
    many = "\n".join(f"  - {{title: Tab {i}, path: {files / 'hello.html'}}}" for i in range(8))
    notes = {
        "tabs-lab": note("tabs-lab", "Tabs lab", f"vibe-readme: {files / 'README.md'}\nvibe-kpi: {kpi}\nvibe-tabs:\n"
                         f"  - {{title: Hello tab, path: {files / 'hello.html'}}}\n  - {{title: Too big, path: {files / 'big.html'}}}"),
        "tabs-bad": note("tabs-bad", "Tabs bad", "vibe-readme: files/README.md\nvibe-tabs:\n"
                         f"  - {{title: {'x' * 41}, path: {files / 'hello.html'}}}\n  - {{title: Relative, path: hello.html}}\n"
                         f"  - {{title: Text, path: {files / 'README.md'}.txt}}\n" + many),
        "tabs-gone": note("tabs-gone", "Tabs gone", f"vibe-readme: {files / 'nope.md'}\nvibe-tabs:\n  - {{title: Gone, path: {files / 'nope.html'}}}"),
        "tabs-plain": note("tabs-plain", "Tabs plain"),
        "tabs-work": note("tabs-work", "Tabs work", f"vibe-adapter: fixture\nvibe-sources: []\nvibe-readme: {files / 'README.md'}\n"
                          "vibe-tabs:\n  - {title: Bad, path: rel.html}", marker="worktrack"),
    }
    for track_id, text in notes.items():
        (tracks / f"{track_id}.md").write_text(text, encoding="utf-8")
    projects = root / "workspace" / "projects"
    projects.mkdir(exist_ok=True)
    (projects / "tabs-lab.vibetrack").write_text(
        f'vibetracks:\n  version: 1\n  kind: project\n  name: "{PROJECT}"\n  roots: ["/home/fix/tabs"]\n', encoding="utf-8")
    return root / "workspace"


class TrackFilesTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.workspace = make_workspace(self.root)
        self.files = self.root / "files"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def get(self, **query: str):
        return trackfile.handle("GET", "", {k: [v] for k, v in query.items()}, {}, space=self.workspace)

    # -------------------------------------------------------------------------------------------- the registry's checks

    def test_track_files_accepts_absolute_paths_and_short_titles(self) -> None:
        readme, tabs, problems = registry.track_files("/abs/README.md", [{"title": "Pivot", "path": "/abs/p.html"}])
        self.assertEqual((readme, tabs, problems), ("/abs/README.md", [{"title": "Pivot", "path": "/abs/p.html"}], []))
        self.assertEqual(registry.track_files(None, None), (None, [], []))
        self.assertEqual(registry.track_files("", []), (None, [], []))

    def test_track_files_refuses_and_names_each_bad_entry(self) -> None:
        readme, tabs, problems = registry.track_files("README.md", [
            {"title": "x" * 41, "path": "/a.html"}, {"title": "Rel", "path": "a.html"}, {"title": "Up", "path": "/a/../b.html"},
            {"title": "Txt", "path": "/a.txt"}, {"title": "", "path": "/a.html"}, {"title": "Two\nlines", "path": "/a.html"},
            "not a mapping", {"title": "Ok", "path": "/ok.html"}])
        self.assertIsNone(readme)
        self.assertEqual(tabs, [{"title": "Ok", "path": "/ok.html"}])
        self.assertEqual(len(problems), 8, problems)
        self.assertIn("vibe-readme", problems[0])
        self.assertTrue(all(p.startswith("vibe-tabs[") for p in problems[1:]), problems)
        self.assertIn("at most 40", problems[1])
        self.assertEqual(registry.track_files("/r.txt", None)[0], None)
        self.assertIn("must be a list", registry.track_files(None, {"title": "x"})[2][0])

    def test_at_most_six_custom_tabs(self) -> None:
        _, tabs, problems = registry.track_files(None, [{"title": f"T{i}", "path": f"/t{i}.html"} for i in range(8)])
        self.assertEqual([t["title"] for t in tabs], [f"T{i}" for i in range(6)])
        self.assertEqual(len(problems), 2)
        self.assertTrue(all("at most 6" in p for p in problems), problems)

    def test_a_work_track_note_carries_them_and_its_refusals_are_problems(self) -> None:
        read = registry.read_registry(self.workspace)
        work = read.by_id("tabs-work")
        self.assertEqual(work.readme, str(self.files / "README.md"))
        self.assertEqual(work.tabs, [])
        self.assertTrue(any(p["path"] == "tabs-work.md" and "vibe-tabs[0]" in p["error"] for p in read.problems), read.problems)

    # -------------------------------------------------------------------------------------------- the route

    def test_mounted(self) -> None:
        self.assertIn(("/trackfile", "vibetracks.home.trackfile:handle"), [tuple(m) for m in mounts.MOUNTS])

    def test_serves_the_declared_readme_as_markdown(self) -> None:
        status, headers, chunks = self.get(track="tabs-lab", kind="readme")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "text/markdown; charset=utf-8")
        self.assertEqual(b"".join(chunks).decode("utf-8"), README)
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")

    def test_serves_a_declared_tab_by_index_sandboxed(self) -> None:
        status, headers, chunks = self.get(track="tabs-lab", kind="tab", i="0")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "text/html; charset=utf-8")
        self.assertEqual(b"".join(chunks).decode("utf-8"), HELLO)
        self.assertEqual(headers["Content-Security-Policy"], "sandbox allow-scripts")
        self.assertEqual(headers["Content-Length"], str(len(HELLO.encode("utf-8"))))

    def test_undeclared_index_unknown_track_and_missing_files_are_404(self) -> None:
        self.assertEqual(self.get(track="tabs-lab", kind="tab", i="2")[0], 404)
        self.assertEqual(self.get(track="tabs-plain", kind="tab", i="0")[0], 404)
        self.assertEqual(self.get(track="tabs-plain", kind="readme")[0], 404)
        self.assertEqual(self.get(track="nobody", kind="readme")[0], 404)
        self.assertEqual(self.get(track="tabs-gone", kind="readme")[0], 404)
        self.assertEqual(self.get(track="tabs-gone", kind="tab", i="0")[0], 404)
        # the refused entries of tabs-bad are not slots: nothing of it is served
        self.assertEqual(self.get(track="tabs-bad", kind="readme")[0], 404)
        self.assertEqual(self.get(track="tabs-bad", kind="tab", i="0")[0], 200, "its first valid tab is slot 0")
        self.assertEqual(self.get(track="tabs-bad", kind="tab", i="6")[0], 404, "six tabs at most")

    def test_a_path_in_the_query_reaches_nothing(self) -> None:
        status, _, chunks = trackfile.handle("GET", "", {"track": ["tabs-lab"], "kind": ["tab"], "i": ["0"], "path": ["/etc/passwd"]},
                                             {}, space=self.workspace)
        self.assertEqual((status, b"".join(chunks).decode("utf-8")), (200, HELLO), "path is ignored: only the slot counts")
        for bad in ("-1", "x", "", "0x1", "1.0"):
            self.assertEqual(self.get(track="tabs-lab", kind="tab", i=bad)[0], 400, bad)
        self.assertEqual(self.get(track="tabs-lab", kind="file")[0], 400)
        self.assertEqual(self.get(kind="readme")[0], 400)
        self.assertEqual(trackfile.handle("GET", "/../../etc/passwd", {"track": ["tabs-lab"], "kind": ["readme"]}, {}, space=self.workspace)[0], 404)
        self.assertEqual(trackfile.handle("POST", "", {}, {}, space=self.workspace)[0], 501)

    def test_files_over_their_cap_are_refused(self) -> None:
        status, _, chunks = self.get(track="tabs-lab", kind="tab", i="1")
        self.assertEqual(status, 413)
        self.assertIn("8388608", b"".join(chunks).decode("utf-8"))
        (self.files / "README.md").write_bytes(b"#" * (256 * 1024 + 1))
        self.assertEqual(self.get(track="tabs-lab", kind="readme")[0], 413)
        (self.files / "README.md").write_bytes(b"#" * (256 * 1024))
        self.assertEqual(self.get(track="tabs-lab", kind="readme")[0], 200, "exactly the cap is served")

    def test_a_note_edit_changes_what_is_served(self) -> None:
        self.assertEqual(self.get(track="tabs-plain", kind="readme")[0], 404)
        path = self.workspace / "tracks" / "tabs-plain.md"
        path.write_text(path.read_text(encoding="utf-8").replace("vibe-owner: fixture", f"vibe-owner: fixture\nvibe-readme: {self.files / 'README.md'}"),
                        encoding="utf-8")
        self.assertEqual(self.get(track="tabs-plain", kind="readme")[0], 200)

    # -------------------------------------------------------------------------------------------- the track document

    def test_page_files_links_sizes_problems_and_kpi(self) -> None:
        lab = detail.page_files({"id": "tabs-lab", "provenance": {"note": str(self.workspace / "tracks" / "tabs-lab.md")}})
        self.assertEqual(lab["readme"]["href"], "../trackfile?track=tabs-lab&kind=readme")
        self.assertEqual(lab["readme"]["bytes"], len(README.encode("utf-8")))
        self.assertFalse(lab["readme"]["missing"] or lab["readme"]["too_big"])
        self.assertEqual([(t["i"], t["title"], t["href"], t["too_big"]) for t in lab["tabs"]],
                         [(0, "Hello tab", "../trackfile?track=tabs-lab&kind=tab&i=0", False),
                          (1, "Too big", "../trackfile?track=tabs-lab&kind=tab&i=1", True)])
        self.assertTrue(lab["kpi"])
        self.assertRegex(lab["runs_stamp"], r"^[0-9a-f]+-[0-9a-f]+$")
        self.assertEqual(lab["problems"], [])
        bad = detail.page_files({"id": "tabs-bad", "provenance": {"note": str(self.workspace / "tracks" / "tabs-bad.md")}})
        self.assertIsNone(bad["readme"])
        self.assertEqual(len(bad["tabs"]), 6)
        self.assertTrue(bad["problems"] and all(p.startswith("tabs-bad.md: ") for p in bad["problems"]), bad["problems"])
        self.assertFalse(bad["kpi"])
        gone = detail.page_files({"id": "tabs-gone", "provenance": {"note": str(self.workspace / "tracks" / "tabs-gone.md")}})
        self.assertTrue(gone["readme"]["missing"] and gone["tabs"][0]["missing"])
        plain = detail.page_files({"id": "tabs-plain", "provenance": {"note": str(self.workspace / "tracks" / "tabs-plain.md")}})
        self.assertEqual((plain["readme"], plain["tabs"], plain["kpi"], plain["runs_stamp"]), (None, [], False, None))


if __name__ == "__main__":
    unittest.main()
