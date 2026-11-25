"""Search (PEP 0031): the palette's backend over the boxes' own files, vt serve's two read-only routes, and the palette in a
browser.

Zach, 2026-11-25: "pleae support a search bar … bind it also to the hot keys ctrl K ctrl O and ctrk P for now … my goal is
to be abel to like quickly jump to any section in the app with that text. Priority should be given to the open vibe track.
My use case was that I wanted to see where else it spoke about like ruler v1 so I wanted to search the files for ruler v1."

What must hold:
- a box's files are its Markdown as git lists it (tracked and untracked, never ignored), without vendored copies, licence
  rolls or its built site/; a folder that is no repo is walked with build and cache folders left out;
- a file is its sections (a heading and what is under it; headings in fenced code are text), each the Keyword Search
  Agent's doc {id, scope, file, title, heading, line, text}, and says which page of a dashboard shows it;
- the default backend finds the phrase (case folded, any spaces between its words) once per matching line, the open
  track's places first, at most k sections; a backend named by VT_SEARCH_BACKEND replaces it, and one that does not load
  is said in the answer while the default answers;
- GET /search groups the places by track, the open track's first, each with its file, line and the line's match;
  GET /search/catalog lists every file and heading with its page, behind an ETag; a share bundle has neither;
- searching writes nothing: a box's files are byte for byte what they were;
- MiniSearch is vendored as PEP 0031 pins it, and the page loads it;
- in a browser (Playwright from storybook/node_modules, skipped where it is not installed): Ctrl+K, Ctrl+O and Ctrl+P open
  the palette with its input focused, from the page and from inside a box's frame; Escape closes it; the sidebar's Search
  row reads "Ctrl+K" at its right end, below New track and above the tracks, and a click opens it; "ruler v1" lists the
  open track's places first, then the others'; a hit names its file and line; Enter on a README hit of a box with no site
  opens that track with the line on screen; Enter on a spec hit of a linked box with a dashboard opens the spec's page.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from vibetracks.core import boxes, search

from .test_box_dashboard_first import STORYBOOK, add_to_tree, playwright_ready, with_dashboard
from .test_boxes import git, make_box
from .test_vt_serve import Server

REPO = Path(__file__).resolve().parents[1]
STATIC = REPO / "vibetracks" / "home" / "static"


def write(folder: Path, rel: str, text: str) -> Path:
    path = folder / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def commit(folder: Path) -> None:
    git(folder, "add", "-A")
    git(folder, "commit", "-q", "-m", "more")


def readme(name: str, title: str) -> str:
    # "ruler v1" on line 5 of every box's README, as the ruler's fixture has it; a marker line unique to the box on 7
    return f"# {title}\n\nA box for the search tests.\n\nThe acceptance run (ruler v1, seed 3).\n\nMarker line of {name} only.\n"


def tree_of(*folders: Path) -> list[dict]:
    tree = boxes.empty()
    for folder in folders:
        tree, _ = boxes.apply(tree, "add", {"path": str(folder)})
    return search.tracks_of(tree)


def digest(folder: Path) -> dict[str, str]:
    """Every file under the folder (its .git too) by content and mtime."""

    out = {}
    for path in sorted(folder.rglob("*")):
        if path.is_file():
            st = path.stat()
            out[path.relative_to(folder).as_posix()] = f"{hashlib.sha256(path.read_bytes()).hexdigest()}:{st.st_mtime_ns}"
    return out


class Boxes(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.alpha = make_box(self.root, "alpha_agent", "Alpha Agent")
        write(self.alpha, "README.md", readme("alpha_agent", "Alpha Agent"))
        write(self.alpha, "specs/S1.1-the-first.md", "---\nid: S1.1\nkind: shall\n---\n# S1.1 The first thing\n\n## Why\n\nBecause ruler v1 said so.\n")
        write(self.alpha, "feedback/2026-11-25-a-note.md", "---\nid: fb-note\n---\n# A note\n\nIt spoke of RULER   V1 too.\n")
        write(self.alpha, "ideas.md", "# Ideas\n\n- try ruler v1 again\n")
        write(self.alpha, "docs/peps/0001-x.md", "# PEP 0001\n\n```\n# not a heading: ruler v1\n```\n\n## Next\n\nruler v1, and again ruler v1\n")
        write(self.alpha, "SOURCES.md", "# Sources\n")
        write(self.alpha, ".gitignore", "outputs/\n")
        write(self.alpha, "outputs/generated.md", "# generated\n\nruler v1 in build output\n")
        write(self.alpha, "src/x/vendor/lib/README.md", "# vendored\n\nruler v1 vendored\n")
        write(self.alpha, "LICENSES.md", "# Licences\n\nruler v1 licence\n")
        write(self.alpha, "site/tabs/notes.md", "# A built tab\n\nruler v1 in the site\n")
        commit(self.alpha)
        write(self.alpha, "notes/untracked.md", "# Untracked\n\nruler v1, not yet committed\n")
        self.beta = make_box(self.root, "beta_agent", "Beta Agent")
        write(self.beta, "README.md", readme("beta_agent", "Beta Agent"))
        commit(self.beta)
        self.gamma = make_box(self.root, "gamma_agent", "Gamma Agent", site=False)
        write(self.gamma, "README.md", readme("gamma_agent", "Gamma Agent"))
        commit(self.gamma)


class FilesTest(Boxes):
    def test_a_box_s_files_are_its_markdown_as_git_lists_it(self) -> None:
        self.assertEqual(search.box_files(self.alpha), [
            "AGENTS.md", "OBJECTIVES.md", "README.md", "SOURCES.md", "docs/peps/0001-x.md", "feedback/2026-11-25-a-note.md",
            "ideas.md", "notes/untracked.md", "specs/O1.1.md", "specs/S1.1-the-first.md"])

    def test_a_folder_that_is_no_repo_is_walked_without_build_and_cache_folders(self) -> None:
        plain = self.root / "plain_agent"
        write(plain, "README.md", "# Plain\n")
        write(plain, "node_modules/x/README.md", "# dep\n")
        write(plain, "build/out.md", "# out\n")
        write(plain, ".hidden/n.md", "# hidden\n")
        write(plain, "docs/a.md", "# A\n")
        self.assertEqual(search.box_files(plain), ["README.md", "docs/a.md"])


class SectionsTest(unittest.TestCase):
    def test_a_file_is_its_sections_in_the_agent_s_doc_shape(self) -> None:
        text = "---\nid: S2.1\ntitle: Front\n---\n# S2.1 Top rows\n\nintro\n\n## Why\n\n```\n# fenced, not a heading\n```\n\n### Deeper\n\nend\n"
        docs, facts = search.sections("vt_agent", "specs/S2.1-top-rows.md", text)
        self.assertEqual([(d["line"], d["heading"]) for d in docs],
                         [(1, ""), (5, "S2.1 Top rows"), (9, "S2.1 Top rows > Why"), (15, "S2.1 Top rows > Why > Deeper")])
        self.assertEqual(docs[1], {"id": "vt_agent/specs/S2.1-top-rows.md#L5", "scope": "vt_agent", "file": "specs/S2.1-top-rows.md",
                                   "title": "S2.1 Top rows", "heading": "S2.1 Top rows", "line": 5, "text": "# S2.1 Top rows\n\nintro\n"})
        self.assertIn("# fenced, not a heading", docs[2]["text"])
        self.assertEqual(facts["where"], {"kind": "spec", "id": "S2.1"})
        self.assertEqual([h[2] for h in facts["headings"]], ["S2.1 Top rows", "Why", "Deeper"])

    def test_the_title_is_the_first_h1_else_the_front_matter_else_the_name(self) -> None:
        self.assertEqual(search.sections("b", "a.md", "---\ntitle: Front\n---\n## Two\n")[1]["title"], "Front")
        self.assertEqual(search.sections("b", "notes/a-b.md", "plain\n")[1]["title"], "a-b")

    def test_which_page_shows_a_file(self) -> None:
        cases = {
            "README.md": {"kind": "landing"}, "OBJECTIVES.md": {"kind": "objective"},
            "specs/S1.4-live.md": {"kind": "spec", "id": "S1.4"}, "specs/notes.md": {"kind": "tab", "tab": "spec"},
            "feedback/x.md": {"kind": "tab", "tab": "feedback"}, "ideas.md": {"kind": "tab", "tab": "ideas"},
            "REFERENCES.md": {"kind": "tab", "tab": "references"}, "NOTES.md": {"kind": "tab", "tab": "notes"},
            "notes/a.md": {"kind": "tab", "tab": "notes"}, "PROGRESS.md": {"kind": "tab", "tab": "analysis"},
            "docs/peps/0001.md": {"kind": "tab", "tab": "analysis"}, "AGENTS.md": {"kind": "file"},
        }
        for rel, want in cases.items():
            self.assertEqual(search.where(rel, {}), want, rel)
        self.assertEqual(search.where("feedback/x.md", {"id": "fb-x"}), {"kind": "feedback", "id": "fb-x"})
        self.assertEqual(search.where("specs/whatever.md", {"id": "S9.9"}), {"kind": "spec", "id": "S9.9"})


class PhraseScanTest(Boxes):
    def setUp(self) -> None:
        super().setUp()
        self.searcher = search.Search(backend=search.PhraseScan())
        self.tracks = tree_of(self.alpha, self.beta, self.gamma)

    def test_every_place_once_per_line_the_open_track_first(self) -> None:
        answer = self.searcher.answer(self.tracks, "ruler v1", track="beta_agent")
        self.assertEqual([g["track"] for g in answer["tracks"]], ["beta_agent", "alpha_agent", "gamma_agent"])
        self.assertTrue(answer["tracks"][0]["open"])
        alpha = {(h["file"], h["line"]) for h in answer["tracks"][1]["hits"]}
        self.assertEqual(alpha, {("README.md", 5), ("specs/S1.1-the-first.md", 9), ("feedback/2026-11-25-a-note.md", 6),
                                 ("ideas.md", 3), ("docs/peps/0001-x.md", 4), ("docs/peps/0001-x.md", 9),
                                 ("notes/untracked.md", 3)})
        self.assertEqual(answer["tracks"][1]["count"], 7, "one place per line: line 9 of the PEP says it twice")
        self.assertEqual(answer["places"], 9)
        self.assertFalse(answer["truncated"])

    def test_a_hit_names_its_file_line_heading_match_and_page(self) -> None:
        answer = self.searcher.answer(self.tracks, "RULER v1", track="alpha_agent")
        hit = next(h for h in answer["tracks"][0]["hits"] if h["file"].startswith("specs/S1.1"))
        self.assertEqual((hit["line"], hit["heading"], hit["where"]), (9, "S1.1 The first thing > Why", {"kind": "spec", "id": "S1.1"}))
        self.assertEqual(hit["text"][hit["ranges"][0][0]:hit["ranges"][0][1]], "ruler v1")
        self.assertTrue(answer["tracks"][0]["linked"], "alpha has a SOURCES.md: its notes have pages of their own")
        self.assertEqual(answer["tracks"][0]["hits"][0]["file"], "README.md", "the box's front page leads its places")
        note = next(h for h in answer["tracks"][0]["hits"] if h["file"].startswith("feedback/"))
        self.assertEqual(note["where"], {"kind": "feedback", "id": "fb-note"})
        self.assertEqual(note["text"][note["ranges"][0][0]:note["ranges"][0][1]], "RULER   V1", "any run of spaces, case folded")

    def test_a_long_line_is_cut_around_its_match_with_an_ellipsis_said(self) -> None:
        shown = search.shown_line("x" * 500 + " ruler v1 " + "y" * 500, "ruler v1")
        self.assertTrue(shown["cut_before"] and shown["cut_after"])
        self.assertLessEqual(len(shown["text"]), search.LINE_SHOWN)
        a, b = shown["ranges"][0]
        self.assertEqual(shown["text"][a:b], "ruler v1")

    def test_the_backend_contract_k_sections_and_repeated_ids(self) -> None:
        backend = search.PhraseScan()
        docs, _ = search.sections("t", "a.md", "# A\n\nruler v1\nruler v1\n\n# B\n\nruler v1\n")
        backend.index(docs)
        got = backend.search("ruler v1", k=1)
        self.assertEqual(got, [{"id": "t/a.md#L1", "score": 20, "line": 3}, {"id": "t/a.md#L1", "score": 20, "line": 4}])
        self.assertEqual(len(backend.search("ruler v1", k=20, hits=2)), 2)
        self.assertEqual(backend.search("   "), [])

    def test_k_reached_says_truncated(self) -> None:
        answer = self.searcher.answer(self.tracks, "ruler v1", track=None, k=2)
        self.assertTrue(answer["truncated"])
        self.assertIsNone(answer["track"])

    def test_searching_writes_nothing(self) -> None:
        before = {f: digest(f) for f in (self.alpha, self.beta, self.gamma)}
        self.searcher.answer(self.tracks, "ruler v1", track="alpha_agent")
        self.searcher.catalog(self.tracks)
        self.assertEqual({f: digest(f) for f in (self.alpha, self.beta, self.gamma)}, before)

    def test_a_changed_file_is_found_after_the_next_look(self) -> None:
        self.assertEqual(self.searcher.answer(self.tracks, "brand new words")["places"], 0)
        write(self.beta, "notes/new.md", "# New\n\nbrand new words\n")
        with mock.patch.object(search, "CHECK_S", 0.0), mock.patch.object(search, "RELIST_S", 0.0):
            self.searcher.answer(self.tracks, "brand new words")     # answers from the index, looks in the background
            end = time.monotonic() + 10
            while time.monotonic() < end and not self.searcher.answer(self.tracks, "brand new words")["places"]:
                time.sleep(0.05)
        self.assertEqual(self.searcher.answer(self.tracks, "brand new words")["places"], 1)

    def test_the_catalog_lists_files_and_headings_with_their_page(self) -> None:
        cat = self.searcher.catalog(self.tracks)
        spec = [i for i in cat["items"] if i["t"] == "alpha_agent" and i["f"] == "specs/S1.1-the-first.md"]
        self.assertEqual(spec, [{"t": "alpha_agent", "f": "specs/S1.1-the-first.md", "h": "S1.1 The first thing", "w": {"kind": "spec", "id": "S1.1"}},
                                {"t": "alpha_agent", "f": "specs/S1.1-the-first.md", "l": 7, "h": "Why", "w": {"kind": "spec", "id": "S1.1"}}])
        self.assertEqual(cat["linked"], {"alpha_agent": True})


class Fixed:
    """A backend as the Keyword Search Agent ships one: index(docs), search(query, k, scope)."""

    name = "Fixed"

    def index(self, docs):
        self.docs = docs

    def search(self, query, k=20, scope=None):
        return [{"id": self.docs[-1]["id"], "score": 1.0}]


def fixed() -> Fixed:
    return Fixed()


class BackendTest(Boxes):
    def test_vt_search_backend_names_the_backend(self) -> None:
        with mock.patch.dict(os.environ, {"VT_SEARCH_BACKEND": f"{__name__}:fixed"}):
            searcher = search.Search()
        answer = searcher.answer(tree_of(self.beta), "anything")
        self.assertEqual(answer["backend"], "Fixed")
        hit = answer["tracks"][0]["hits"][0]
        self.assertEqual(hit["line"], int(hit["id"].rsplit("#L", 1)[1]), "no line from the backend: the section's own")

    def test_a_backend_that_does_not_load_is_said_and_the_default_answers(self) -> None:
        with mock.patch.dict(os.environ, {"VT_SEARCH_BACKEND": "no_such_module:nothing"}):
            searcher = search.Search()
        answer = searcher.answer(tree_of(self.beta), "ruler v1")
        self.assertEqual(answer["backend"], "PhraseScan")
        self.assertIn("no_such_module", answer["backend_error"])
        self.assertEqual(answer["places"], 1)


class RouteTest(Boxes):
    def setUp(self) -> None:
        super().setUp()
        self.server = Server(self.root, {"edit": True})
        self.addCleanup(self.server.close)
        add_to_tree(self.server, self.alpha, self.beta, self.gamma)

    def test_get_search_groups_by_track_the_open_one_first(self) -> None:
        status, headers, body = self.server.request("GET", "/search?q=ruler%20v1&track=gamma_agent")
        self.assertEqual(status, 200, body)
        self.assertTrue(headers["content-type"].startswith("application/json"))
        answer = json.loads(body)
        self.assertEqual(answer["schema"], "vt-search/1")
        self.assertEqual([g["track"] for g in answer["tracks"]], ["gamma_agent", "alpha_agent", "beta_agent"])
        self.assertEqual(answer["tracks"][0]["hits"][0]["file"], "README.md")
        self.assertEqual(answer["tracks"][0]["hits"][0]["line"], 5)

    def test_the_catalog_has_an_etag(self) -> None:
        status, headers, body = self.server.request("GET", "/search/catalog")
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["schema"], "vt-search-catalog/1")
        again = self.server.request("GET", "/search/catalog", headers={"If-None-Match": headers["etag"]})
        self.assertEqual(again[0], 304)

    def test_a_bad_k_is_refused(self) -> None:
        self.assertEqual(self.server.request("GET", "/search?q=x&k=lots")[0], 400)


class ShareTest(unittest.TestCase):
    def test_a_share_bundle_has_no_search(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        server = Server(Path(folder.name), {"edit": False}, audience="share")
        self.addCleanup(server.close)
        for path in ("/search?q=x", "/search/catalog"):
            self.assertEqual(server.request("GET", path)[0], 404, path)


class VendorTest(unittest.TestCase):
    def test_minisearch_is_vendored_as_pinned(self) -> None:
        folder = STATIC / "vendor" / "minisearch"
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(manifest["files"]), ["LICENSE.txt", "index.js", "package.json"])
        for name, sha in manifest["files"].items():
            self.assertEqual(hashlib.sha256((folder / name).read_bytes()).hexdigest(), sha, name)
        vendor = json.loads((folder / "VENDOR.json").read_text(encoding="utf-8"))
        self.assertEqual((vendor["package"], vendor["version"]), ("minisearch", "7.2.0"))
        self.assertEqual(vendor["manifest_sha256"], hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest())
        self.assertEqual(json.loads((folder / "package.json").read_text(encoding="utf-8"))["license"], "MIT")

    def test_the_page_loads_it_and_the_palette(self) -> None:
        page = (STATIC / "index.html").read_text(encoding="utf-8")
        for tag in ('<script src="static/vendor/minisearch/index.js"></script>', '<script src="static/search.js"></script>',
                    '<link rel="stylesheet" href="static/search.css">'):
            self.assertIn(tag, page)
        self.assertLess(page.index("minisearch/index.js"), page.index("static/search.js"))
        self.assertLess(page.index("static/search.js"), page.index("static/sidebar.js"), "the sidebar's row asks VT.search")


# ------------------------------------------------------------------------------------------------ in a browser

BROWSER = r"""
import { createRequire } from 'node:module';
const [storybook, base] = process.argv.slice(1);
const require = createRequire(storybook + '/package.json');
const { chromium } = require('playwright');
const browser = await chromium.launch();
const out = {};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
try {
  const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
  const focused = () => page.evaluate(() => {
    const a = document.activeElement, r = a && a.getBoundingClientRect();
    return !!(a && a.dataset && a.dataset.testid === 'vt-search-input' && r.width > 0 && r.height > 0);
  });
  const shown = () => page.evaluate(() => { const el = document.getElementById('vt-search'); return !!el && !el.hidden; });
  async function until(fn, ms = 5000) { const end = Date.now() + ms; let v; while (Date.now() < end) { v = await fn(); if (v) return v; await sleep(60); } return v; }
  async function openWith(keys) {
    await page.evaluate(() => { const a = document.activeElement; if (a && a.blur) a.blur(); });
    await page.keyboard.press(keys);
    return until(focused, 1500);
  }
  async function typeQuery(q) {
    await page.keyboard.press('Control+a'); await page.keyboard.press('Backspace');
    await page.keyboard.type(q, { delay: 20 });
    return until(() => page.evaluate((q) => document.getElementById('vt-search').dataset.textQ === q, q), 6000);
  }
  const inner = (box) => page.frames().find((f) => { try { return new URL(f.url()).pathname.startsWith(`/box/${box}/`); } catch (e) { return false; } });

  await page.goto(`${base}/#/track/beta_agent`);
  await page.waitForSelector('[data-testid="vt-side-search"]', { timeout: 20000 });
  await until(() => inner('beta_agent'), 10000);
  await sleep(500);
  out.keys = {};
  for (const k of ['Control+k', 'Control+o', 'Control+p']) {
    const opened = await openWith(k);
    await page.keyboard.press('Escape');
    const closed = await until(async () => !(await shown()), 1500);
    out.keys[k] = { opened: !!opened, closed: !!closed };
  }
  out.row = await page.evaluate(() => {
    const r = document.querySelector('[data-testid="vt-side-search"]'), k = r.querySelector('.kbd-hint');
    const nt = document.querySelector('[data-testid="vt-side-newtrack"]'), first = document.querySelector('[data-testid="vt-side-track"]');
    const b = r.getBoundingClientRect(), kb = k.getBoundingClientRect();
    return { text: r.textContent.replace(/\s+/g, ' ').trim(), gap: b.right - kb.right, below: nt ? b.top > nt.getBoundingClientRect().top : null,
      above: first ? b.top < first.getBoundingClientRect().top : null };
  });
  await page.click('[data-testid="vt-side-search"]');
  out.rowOpens = !!(await until(focused, 1500));
  // "ruler v1": the open track's places first, then the others'
  out.ruler = await typeQuery('ruler v1');
  out.groups = await page.evaluate(() => [...document.querySelectorAll('[data-testid="vt-search-track"]')].map((g) => g.dataset.track));
  out.firstHit = await page.evaluate(() => { const r = document.querySelector('.pl-row.pl-hit'); return r ? r.innerText.replace(/\s+/g, ' ') : null; });
  out.samples = await page.evaluate(() => window.__vtSearch.samples);
  // a README line of the box with no site: Enter opens it, the line on screen in the main pane
  await typeQuery('Marker line of gamma_agent only');
  out.gammaHit = await page.evaluate(() => { const r = document.querySelector('.pl-row.sel'); return r ? { kind: r.dataset.kind, text: r.innerText.replace(/\s+/g, ' ') } : null; });
  await page.keyboard.press('Enter');
  out.gammaAddress = await until(async () => decodeURIComponent(new URL(page.url()).hash).startsWith('#/track/gamma_agent') && decodeURIComponent(new URL(page.url()).hash));
  out.gammaLine = await until(async () => {
    const f = inner('gamma_agent');
    if (!f) return null;
    try {
      const el = await f.$('text=Marker line of gamma_agent only.');
      if (!el) return null;
      const box = await el.boundingBox();
      return box && box.y >= 0 && box.y < 800 ? { y: Math.round(box.y) } : null;
    } catch (e) { return null; }
  }, 8000);
  // a spec of the linked box with a dashboard: Enter opens the spec's own page
  await openWith('Control+k');
  await typeQuery('Because ruler v1 said so');
  await page.keyboard.press('Enter');
  out.specFrame = await until(() => { const f = inner('alpha_agent'); return f && /#node=spec:S1\.1$/.test(decodeURIComponent(f.url())) ? decodeURIComponent(f.url()) : null; }, 8000);
  out.specAddress = decodeURIComponent(new URL(page.url()).hash);
  // the keys from inside the box's frame
  await sleep(500);
  // the frame on screen: the element at the pane's centre (each box opened keeps its frame, PEP 0028 §8.1; the parked
  // ones still have a width, out of the pane)
  const frameBox = await page.evaluate(() => { const p = document.getElementById('vt-boxpane').getBoundingClientRect(); const x = p.x + p.width / 2, y = p.y + p.height / 2; const el = document.elementFromPoint(x, y); return el && el.tagName === 'IFRAME' ? { x, y } : null; });
  if (!frameBox) throw new Error('no box frame at the pane centre');
  await page.mouse.click(frameBox.x, frameBox.y);
  await sleep(200);
  out.focusInFrame = await page.evaluate(() => document.activeElement && document.activeElement.tagName);
  await page.keyboard.press('Control+k');
  out.fromFrame = !!(await until(focused, 2000));
} finally {
  await browser.close();
}
process.stdout.write(JSON.stringify(out));
"""


@unittest.skipUnless(playwright_ready(), "no Playwright with a browser in storybook/node_modules")
class BrowserTest(Boxes):
    def test_the_palette_in_the_page(self) -> None:
        with_dashboard(self.alpha, "alpha_agent")
        server = Server(self.root, {"edit": True})
        self.addCleanup(server.close)
        add_to_tree(server, self.alpha, self.beta, self.gamma)
        out = subprocess.run(["node", "--input-type=module", "-e", BROWSER, str(STORYBOOK), f"http://127.0.0.1:{server.port}"],
                             capture_output=True, text=True, timeout=240)
        self.assertEqual(out.returncode, 0, out.stderr)
        seen = json.loads(out.stdout)
        for key, got in seen["keys"].items():
            self.assertEqual(got, {"opened": True, "closed": True}, key)
        row = seen["row"]
        self.assertIn("Search", row["text"])
        self.assertIn("Ctrl+K", row["text"])
        self.assertLessEqual(row["gap"], 32, row)
        self.assertTrue(row["below"] and row["above"], row)
        self.assertTrue(seen["rowOpens"])
        self.assertTrue(seen["ruler"], "the text answer for 'ruler v1' was drawn")
        self.assertEqual(seen["groups"][0], "beta_agent", seen["groups"])
        self.assertEqual(set(seen["groups"]), {"alpha_agent", "beta_agent", "gamma_agent"})
        self.assertRegex(seen["firstHit"], r"README\.md:5\b")
        self.assertTrue(any(isinstance(s.get("text_ms"), (int, float)) and s["text_ms"] > 0 for s in seen["samples"]), seen["samples"])
        self.assertEqual(seen["gammaHit"]["kind"], "hit", seen["gammaHit"])
        self.assertRegex(seen["gammaHit"]["text"], r"README\.md:7\b")
        self.assertEqual(seen["gammaAddress"], "#/track/gamma_agent/landing")
        self.assertTrue(seen["gammaLine"], "the README line is on screen in the main pane")
        self.assertTrue(seen["specFrame"], seen)
        self.assertEqual(seen["specAddress"], "#/track/alpha_agent")
        self.assertEqual(seen["focusInFrame"], "IFRAME")
        self.assertTrue(seen["fromFrame"], "Ctrl+K inside the box's frame opens the palette with its input focused")


if __name__ == "__main__":
    unittest.main()
