"""A track opens on its box's dashboard (PEP 0028 §8).

Zach, 2026-11-25: "In vibe tracks I like how when you go to the track it opens straight on the dashboard page."

What must hold:
- GET /tree.json says, per box, the page its track opens on (``site_default``): ``dashboard/`` when the site it serves has
  ``dashboard/index.html`` (a package box once built; a files box that commits one), else ``""``, the landing (a package
  box before its first build, a files box with no dashboard, a box with only a README);
- the address names the track and the page in it: ``#/track/<id>`` is the page it opens on, ``#/track/<id>/landing`` the
  landing, any other page of the box's site its own path (``#/track/<id>/comparison/``); a page and its address map both
  ways and back to the same page (static/boxpage.js, driven in node);
- vt serve serves the frame host (static/box-frame.html) on both loopback names, and it frames only a page of a box;
- in a browser (Playwright from storybook/node_modules, skipped where it is not installed): a package box opens on its
  dashboard; its site bar's name reaches the landing and the address follows without the frame or the page reloading;
  a reload keeps the landing; the landing's "Open the dashboard" goes back; Back and Forward move between the two with the
  address; the sidebar row opens the dashboard again; a new commit reloads the frame on the dashboard and its open tab
  (S1.4), with no history entry; a box without a dashboard opens on its landing; a README box on its README.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from urllib.parse import parse_qs, urlencode, urlsplit

from vibetracks.core import box_sites, boxes
from vibetracks.views import serve

from .test_box_sites import make_package_box
from .test_boxes import GIT_ENV, git, make_box
from .test_vt_serve import Server

REPO = Path(__file__).resolve().parents[1]
STATIC = REPO / "vibetracks" / "home" / "static"
STORYBOOK = REPO / "storybook"


def add_to_tree(server: Server, *folders: Path) -> None:
    path = boxes.tree_path(server.config.vt_home)
    tree = boxes.read(path)
    for folder in folders:
        tree, _ = boxes.apply(tree, "add", {"path": str(folder)})
    boxes.write(path, tree)


def with_dashboard(folder: Path, name: str) -> Path:
    """A files box that commits a dashboard of its own beside its landing."""

    (folder / "site" / "dashboard").mkdir(parents=True, exist_ok=True)
    (folder / "site" / "dashboard" / "index.html").write_text(f"<!doctype html><h1>Dashboard</h1><p>dashboard of {name}</p>\n",
                                                              encoding="utf-8")
    git(folder, "add", "-A")
    git(folder, "commit", "-q", "-m", "dashboard")
    return folder


class Served(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.server = Server(self.root, {"edit": True, "rename": True})
        self.addCleanup(self.server.close)
        self.addCleanup(box_sites.wait, 120)
        self.package = make_package_box(self.root, "served_agent", "Served Agent", status="running")
        self.files = make_box(self.root, "files_agent", "Files Agent")
        self.dashfiles = with_dashboard(make_box(self.root, "dashfiles_agent", "Dashfiles Agent"), "dashfiles_agent")
        self.readme = make_box(self.root, "readme_agent", "Readme Agent", site=False)
        add_to_tree(self.server, self.package, self.files, self.dashfiles, self.readme)

    def get(self, path: str, host: str | None = None):
        headers = {"Host": f"{host}:{self.server.port}"} if host else None
        return self.server.request("GET", path, headers=headers)

    def track(self, track: str) -> dict:
        status, _, body = self.get("/tree.json")
        self.assertEqual(status, 200, body)
        return next(t for t in json.loads(body)["tracks"] if t["id"] == track)

    def build(self) -> dict:
        sha = git(self.package, "rev-parse", "HEAD")
        self.get("/box/served_agent/")
        end = time.monotonic() + 120
        while time.monotonic() < end:
            row = self.track("served_agent")
            if row["site_version"] == sha:
                return row
            time.sleep(0.1)
        self.fail(f"served_agent was not built: {self.track('served_agent')}")


class DefaultPageTest(Served):
    def test_a_built_package_box_opens_on_its_dashboard(self) -> None:
        self.assertEqual(self.track("served_agent")["site_default"], "", "before its first build: the landing says it builds")
        row = self.build()
        self.assertEqual(row["site_default"], "dashboard/")
        self.assertEqual(self.get("/box/served_agent/dashboard/")[0], 200)

    def test_a_box_without_a_dashboard_opens_on_its_landing(self) -> None:
        self.assertEqual(self.track("files_agent")["site_default"], "")
        self.assertEqual(self.track("readme_agent")["site_default"], "")

    def test_a_files_box_with_its_own_dashboard_opens_on_it(self) -> None:
        self.assertEqual(self.track("dashfiles_agent")["site_default"], "dashboard/")

    def test_a_dashboard_added_later_moves_the_default(self) -> None:
        self.assertEqual(self.track("files_agent")["site_default"], "")
        with_dashboard(self.files, "files_agent")
        # PEP 0028 §10: a box's own change reaches tree.json within one look of the box watch and one ask (~2 s), no
        # longer on the very next read
        end = time.monotonic() + 10
        while time.monotonic() < end and self.track("files_agent")["site_default"] != "dashboard/":
            time.sleep(0.1)
        self.assertEqual(self.track("files_agent")["site_default"], "dashboard/")

    def test_the_frame_host_is_served_on_both_loopback_names(self) -> None:
        for host in ("127.0.0.1", "localhost"):
            status, headers, body = self.get("/static/box-frame.html", host=host)
            self.assertEqual(status, 200, host)
            self.assertTrue(headers["content-type"].startswith("text/html"))
            self.assertNotIn(b"vt-token", body, "the host page carries no token: it lives on the box's origin")


class PublishedDefaultTest(unittest.TestCase):
    root_url = "/box/served_agent/"
    landing = b'<main id="authored-landing">Authored landing</main>'
    overview = b'<main data-view="overview" id="published-overview">Stock Overview</main>'

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.folder = make_package_box(root, "served_agent", "Served Agent")
        self.vt_home = root / "vt"
        self.sites = box_sites.root(self.vt_home)
        self.ref = box_sites.head(self.folder)
        self.version = box_sites.site_builder()["version"]
        self.key = f"{self.ref}+{self.version}"
        self.box_dir = box_sites.box_dir(self.sites, self.folder)
        self.entry = {"folder": str(self.folder), "site_default": "", "site_version": None,
                      "site_build": {"kind": "package", "phase": "building", "cache_key": None}}
        self.handler = serve.make_handler(SimpleNamespace(
            config=SimpleNamespace(vt_home=self.vt_home), owner=lambda: True,
            tree=lambda: SimpleNamespace(track=lambda track: self.entry if track == "served_agent" else None),
        ))

    def get(self, url: str):
        parsed = urlsplit(url)
        path = parsed.path.removeprefix("/box/")
        handler = object.__new__(self.handler)
        handler.path, handler.headers = url, {}
        replies = []
        handler._send = lambda status, body, headers, head=False: replies.append((status, headers, body))
        handler._box(path, False, parse_qs(parsed.query))
        return replies[0]

    def publish(self, *, dashboard: bool = True, version: str | None = None, overview: bytes | None = None) -> str:
        # The cache is already readable while the catalog snapshot sent to the browser remains in `building`.
        version = version or self.version
        key = f"{self.ref}+{version}"
        stage = self.box_dir / ".staged"
        stage.mkdir(parents=True)
        (stage / "index.html").write_bytes(self.landing)
        (stage / "blackbox-build.json").write_text(json.dumps({"package": f"blackbox-agent {version}"}), encoding="utf-8")
        if dashboard:
            (stage / "dashboard").mkdir()
            (stage / "dashboard" / "index.html").write_bytes(overview if overview is not None else self.overview)
        stage.rename(self.box_dir / key)
        return key

    def test_first_bare_open_resolves_a_published_dashboard_ahead_of_the_catalog(self) -> None:
        self.publish()
        self.assertEqual(self.get(self.root_url)[2], self.landing)
        self.assertEqual(self.get(self.root_url + "index.html")[2], self.landing)
        status, headers, _ = self.get(self.root_url + "?__vt_default=1")
        canonical = self.root_url + "dashboard/?" + urlencode({"__vt_default": self.key})
        self.assertEqual(status, 307)
        self.assertEqual(headers["Location"], canonical)
        self.assertEqual(self.get(canonical)[2], self.overview)

    def test_selected_revision_cannot_resolve_to_other_overview_bytes(self) -> None:
        declared = self.root_url + "?__vt_default=1"
        older = self.publish(version="0.0.1", overview=b'<main id="old-overview">Old dashboard</main>')
        first = self.get(declared)[1]["Location"]
        self.entry["site_build"] = {"kind": "package", "phase": "built", "cache_key": older}
        self.publish()
        status, headers, _ = self.get(first)
        self.assertEqual((status, headers["Location"]), (307, declared))
        current = self.get(declared)[1]["Location"]
        self.assertNotEqual(current, first)
        self.assertEqual(self.get(current)[2], self.overview)

    def test_unresolved_package_keeps_building_failed_and_legacy_fallbacks(self) -> None:
        url = self.root_url + "?__vt_default=1"
        with mock.patch.object(box_sites, "ensure", return_value={"phase": "building", "head": self.ref}):
            self.assertIn(b'data-box-building="served_agent"', self.get(url)[2])
        with mock.patch.object(box_sites, "ensure", return_value={"phase": "failed", "error": "fixture failure"}):
            self.assertIn(b"fixture failure", self.get(url)[2])
        self.publish(dashboard=False)
        status, _, body = self.get(url)
        self.assertEqual((status, body), (200, self.landing))
        self.assertEqual(self.get(self.root_url + "dashboard/")[0], 404)


# ------------------------------------------------------------------------------------------------ the address, in node

ROUTES = r"""
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const P = require(process.argv[1]);
const cases = JSON.parse(process.argv[2]);
const out = cases.map(([fn, ...args]) => P[fn](...args));
process.stdout.write(JSON.stringify(out));
"""


def routes(*cases: list) -> list:
    out = subprocess.run(["node", "--input-type=module", "-e", ROUTES, str(STATIC / "boxpage.js"), json.dumps(cases)],
                         capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        raise AssertionError(out.stderr)
    return json.loads(out.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class AddressTest(unittest.TestCase):
    def test_the_route_names_the_page_a_track_shows(self) -> None:
        self.assertEqual(routes(["pathOf", "", "dashboard/"], ["pathOf", "landing", "dashboard/"], ["pathOf", "", ""],
                                ["pathOf", "landing", ""], ["pathOf", "comparison/", "dashboard/"]),
                         ["dashboard/", "", "", "", "comparison/"])

    def test_the_page_the_frame_is_on_names_the_route(self) -> None:
        self.assertEqual(routes(["pageOf", "dashboard/", "dashboard/"], ["pageOf", "dashboard/index.html", "dashboard/"],
                                ["pageOf", "", "dashboard/"], ["pageOf", "index.html", "dashboard/"], ["pageOf", "", ""],
                                ["pageOf", "index.html", ""], ["pageOf", "comparison/", "dashboard/"],
                                ["pageOf", "dashboard/", ""]),
                         ["", "", "landing", "landing", "", "", "comparison/", "dashboard/"])

    def test_every_page_comes_back_to_itself(self) -> None:
        pages = ["", "landing", "comparison/", "deployments/runs.html"]
        for home in ("dashboard/", ""):
            there = routes(*[["pathOf", page, home] for page in pages])
            back = routes(*[["pageOf", path, home] for path in there])
            again = routes(*[["pathOf", page, home] for page in back])
            self.assertEqual(again, there, home)

    def test_the_address_of_a_page(self) -> None:
        self.assertEqual(routes(["hashOf", "served_agent", ""], ["hashOf", "served_agent", "landing"],
                                ["hashOf", "served_agent", "comparison/"], ["hashOf", "a b", "x y/z.html"],
                                ["hashOf", "served_agent", "landing", "peek=kpi"]),
                         ["#/track/served_agent", "#/track/served_agent/landing", "#/track/served_agent/comparison/",
                          "#/track/a%20b/x%20y/z.html", "#/track/served_agent/landing?peek=kpi"])

    def test_the_frame_host_reports_a_box_page_and_nothing_else(self) -> None:
        self.assertEqual(routes(["at", "/box/served_agent/dashboard/?v=abc#spec"], ["at", "/box/served_agent/"],
                                ["at", "/box/served_agent/index.html?v=1"], ["at", "/box/a%20b/x%20y/"],
                                ["at", "/static/box-frame.html"], ["at", "/box/"]),
                         [{"box": "served_agent", "path": "dashboard/", "search": "", "hash": "#spec"},
                          {"box": "served_agent", "path": "", "search": "", "hash": ""},
                          {"box": "served_agent", "path": "", "search": "", "hash": ""},
                          {"box": "a b", "path": "x y/", "search": "", "hash": ""}, None, None])

    def test_only_the_internal_default_request_carries_the_selection(self) -> None:
        key = "9" * 40 + "+0.1.27.4"
        selection = f"/box/served_agent/dashboard/?{urlencode({'__vt_default': key, 'mode': 'full'})}#spec"
        self.assertEqual(routes(["hrefOf", "served_agent", "", None, None, True],
                                ["hrefOf", "served_agent", "", None, None], ["at", selection],
                                ["defaultKeyOf", selection], ["defaultKeyOf", "/box/served_agent/?__vt_default=1"],
                                ["defaultKeyOf", "/box/served_agent/dashboard/?v=" + key]),
                         ["/box/served_agent/?__vt_default=1", "/box/served_agent/",
                          {"box": "served_agent", "path": "dashboard/", "search": "?mode=full", "hash": "#spec"},
                          key, "", ""])


# ------------------------------------------------------------------------------------------------ in a browser

BROWSER = r"""
import { createRequire } from 'node:module';
import { execFileSync } from 'node:child_process';
const [storybook, base, box, gitEnv] = process.argv.slice(1);
const require = createRequire(storybook + '/package.json');
const { chromium } = require('playwright');
const git = (...args) => execFileSync('git', ['-C', box, ...args], { env: JSON.parse(gitEnv), encoding: 'utf-8' }).trim();
const browser = await chromium.launch();
const out = {};
try {
  const page = await browser.newPage({ viewport: { width: 1400, height: 900 } });
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  // a frame between two pages has no address yet ('')
  const urlOf = (f) => { try { return new URL(f.url()); } catch (e) { return null; } };
  // the box page on screen: each box opened keeps its frame (PEP 0028 §8.1), so it is the one whose host frame is the
  // element at the pane's centre (a kept one is parked out of the pane, a loading one is invisible)
  async function inner() {
    for (const f of page.frames()) {
      const u = urlOf(f);
      if (!u || !u.pathname.startsWith('/box/') || !f.parentFrame()) continue;
      try {
        const el = await f.parentFrame().frameElement();
        if (await el.evaluate((e) => { const r = e.getBoundingClientRect(); return r.width > 0 && document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2) === e; })) return u;
      } catch (e) { /* between two pages */ }
    }
    return null;
  }
  const where = async () => { const u = await inner(); return { frame: u ? u.pathname : null, address: decodeURIComponent(new URL(page.url()).hash) }; };
  const frameOf = (prefix) => {
    const f = page.frames().find((x) => { const u = urlOf(x); return u && u.pathname === prefix; });
    if (!f) throw new Error(`no frame at ${prefix}; so far ${JSON.stringify(out)}`);
    return f;
  };
  async function until(frame, address, text) {
    const end = Date.now() + 20000;
    let now = await where();
    while (Date.now() < end) {
      now = await where();
      if (now.frame === frame && now.address === address) {
        if (!text) return { ok: true, ...now };
        try { if (await frameOf(frame).locator(`text=${text}`).first().isVisible()) return { ok: true, ...now }; } catch (e) { /* loading */ }
      }
      await sleep(100);
    }
    return { ok: false, ...now };
  }
  await page.goto(`${base}/#/track/served_agent`);
  out.open = await until('/box/served_agent/dashboard/', '#/track/served_agent');
  await page.evaluate(() => { window.__vtMark = 'kept'; });
  const before = await page.evaluate(() => history.length);
  await frameOf('/box/served_agent/dashboard/').locator('.bbs-brand').first().click();
  out.brand = await until('/box/served_agent/index.html', '#/track/served_agent/landing');
  await frameOf('/box/served_agent/index.html').evaluate(() => { window.__vtInner = 'kept'; });
  await sleep(2500);    // two reads of tree.json and the page's re-renders: nothing may move the frame again
  out.brandKept = {
    ...(await where()),
    page: await page.evaluate(() => window.__vtMark),
    inner: await frameOf('/box/served_agent/index.html').evaluate(() => window.__vtInner),
    history: (await page.evaluate(() => history.length)) - before,
  };
  await page.reload();
  out.reload = await until('/box/served_agent/', '#/track/served_agent/landing');
  await frameOf('/box/served_agent/').locator('a[data-open-dashboard]').first().click();
  out.dashboard = await until('/box/served_agent/dashboard/', '#/track/served_agent');
  await page.evaluate(() => history.back());
  out.back = await until('/box/served_agent/', '#/track/served_agent/landing');
  await page.evaluate(() => history.forward());
  out.forward = await until('/box/served_agent/dashboard/', '#/track/served_agent');
  await page.evaluate(() => { location.hash = '#/track/served_agent/landing'; });
  out.typed = await until('/box/served_agent/', '#/track/served_agent/landing');
  await page.locator('[data-testid="vt-side-track"][data-track-id="served_agent"]').first().click();
  out.row = await until('/box/served_agent/dashboard/', '#/track/served_agent');
  // S1.4 on the dashboard: a new commit reloads the frame in place, on the dashboard and its open tab
  await frameOf('/box/served_agent/dashboard/').evaluate(() => { location.hash = 'spec'; });
  await sleep(300);
  const length = await page.evaluate(() => history.length);
  git('commit', '-q', '--allow-empty', '-m', 'live');
  const sha = git('rev-parse', 'HEAD');
  out.live = { ok: false };
  for (const end = Date.now() + 60000; Date.now() < end; await sleep(150)) {
    const u = await inner();
    if (u && u.pathname === '/box/served_agent/dashboard/' && u.searchParams.get('v') === sha) {
      out.live = { ok: true, ...(await where()), hash: u.hash, history: (await page.evaluate(() => history.length)) - length, page: await page.evaluate(() => window.__vtMark) };
      break;
    }
  }
  await page.locator('[data-testid="vt-side-track"][data-track-id="files_agent"]').first().click();
  out.files = await until('/box/files_agent/', '#/track/files_agent', 'site of files_agent');
  await page.locator('[data-testid="vt-side-track"][data-track-id="dashfiles_agent"]').first().click();
  out.dashfiles = await until('/box/dashfiles_agent/dashboard/', '#/track/dashfiles_agent', 'dashboard of dashfiles_agent');
  await page.locator('[data-testid="vt-side-track"][data-track-id="readme_agent"]').first().click();
  out.readme = await until('/box/readme_agent/', '#/track/readme_agent', 'README line of readme_agent.');
} finally {
  await browser.close();
}
process.stdout.write(JSON.stringify(out));
"""


def playwright_ready() -> bool:
    if not shutil.which("node") or not (STORYBOOK / "node_modules" / "playwright").is_dir():
        return False
    probe = subprocess.run(["node", "--input-type=module", "-e",
                            "import { createRequire } from 'node:module'; const r = createRequire(process.argv[1] + '/package.json');"
                            " const { chromium } = r('playwright'); const b = await chromium.launch(); await b.close();",
                            str(STORYBOOK)], capture_output=True, text=True, timeout=60)
    return probe.returncode == 0


@unittest.skipUnless(playwright_ready(), "no Playwright with a browser in storybook/node_modules")
class BrowserTest(Served):
    def test_a_track_opens_on_its_dashboard_and_the_address_follows_the_frame(self) -> None:
        self.build()
        env = {**GIT_ENV, "HOME": str(self.root)}
        out = subprocess.run(["node", "--input-type=module", "-e", BROWSER, str(STORYBOOK), f"http://127.0.0.1:{self.server.port}",
                              str(self.package), json.dumps(env)], capture_output=True, text=True, timeout=240)
        self.assertEqual(out.returncode, 0, out.stderr)
        seen = json.loads(out.stdout)
        for step in ("open", "brand", "reload", "dashboard", "back", "forward", "typed", "row", "live", "files", "dashfiles", "readme"):
            self.assertTrue(seen[step]["ok"], f"{step}: {seen[step]}")
        kept = seen["brandKept"]
        self.assertEqual((kept["page"], kept["inner"]), ("kept", "kept"), f"the page or the frame reloaded: {kept}")
        self.assertEqual(kept["history"], 1, "one entry, the frame's own; the address was replaced, not pushed")
        self.assertEqual((kept["frame"], kept["address"]), ("/box/served_agent/index.html", "#/track/served_agent/landing"))
        live = seen["live"]
        self.assertEqual((live["address"], live["hash"], live["history"]), ("#/track/served_agent", "#spec", 0),
                         f"a new commit reloads the dashboard in place, on its tab, with no history entry: {live}")


if __name__ == "__main__":
    unittest.main()
