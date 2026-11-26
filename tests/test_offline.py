"""Vibe Tracks works with no internet connection: the source and the box folders are all it needs.

WHY (Zach, 2026-11-25, fb-8d8171c2): "I want vibe tracks to kinda be like a self cotnained application. Ok here is like a
grequirement Vibetracks show work with no internet connection! all you n eed is the vibetracks source and the folders for
the tracks."

What must hold, in a browser over a real `vt serve` with every request to a host other than loopback aborted (the
browser's own "internet disconnected" error):
- Home, Review and Feedback draw, and a package box opens on its stock Blackbox dashboard (built offline by the vendored
  blackbox_agent) with the box's own title in it, then its landing;
- not one request leaves loopback on the way: no CDN script, font or stylesheet, no GitHub or Pages URL, no telemetry.
  A link to GitHub a person may click is fine; a request the page makes by itself is not.
And without a browser: the page's own index.html names only its own files.

Playwright comes from storybook/node_modules, or from the folder VT_PLAYWRIGHT_DIR names; without one the browser test
skips like its siblings, unless VT_REQUIRE_BROWSER=1.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from vibetracks.core import box_sites, boxes

from .test_box_sites import make_package_box
from .test_boxes import GIT_ENV, git, make_box
from .test_sidebar_chevron_left import BROWSER, REQUIRED
from .test_vt_serve import Server

REPO = Path(__file__).resolve().parents[1]
INDEX = REPO / "vibetracks" / "home" / "static" / "index.html"

SCRIPT = r"""
import { createRequire } from 'node:module';
const [where, base] = process.argv.slice(1);
const require = createRequire(where + '/package.json');
const { chromium } = require('playwright');
const LOOPBACK = new Set(['127.0.0.1', 'localhost', '[::1]']);
const browser = await chromium.launch();
const out = { external: [], steps: {} };
try {
  const ctx = await browser.newContext({ viewport: { width: 1400, height: 900 } });
  // WHY abort and not just record: a page that waits on the internet must show it here, as it would on a plane
  await ctx.route('**/*', (route) => {
    const url = route.request().url();
    if (LOOPBACK.has(new URL(url).hostname)) return route.continue();
    out.external.push(url);
    return route.abort('internetdisconnected');
  });
  const page = await ctx.newPage();
  await page.goto(base + '/');
  await page.locator('[data-testid="vt-side-track"][data-track-id="served_agent"]').first().waitFor({ timeout: 30000 });
  out.steps.home = true;
  for (const [r, name] of [['review', 'review'], ['feedback', 'issues']]) {
    await page.evaluate((h) => { location.hash = h; }, '#/' + r);
    await page.waitForFunction((n) => document.querySelector('[data-testid="vt-home"]')?.dataset.route === n, name, { timeout: 15000 });
    await page.waitForTimeout(800);
    out.steps[r] = true;
  }
  await page.evaluate(() => { location.hash = '#/track/served_agent'; });
  const dash = async () => {
    const end = Date.now() + 60000;
    while (Date.now() < end) {
      for (const f of page.frames()) {
        if (!/\/box\/served_agent\/dashboard\//.test(f.url())) continue;
        const text = await f.evaluate(() => { const m = document.querySelector('main[data-view]'); return m && m.children.length ? document.body.innerText : ''; }).catch(() => '');
        if (text) return text;
      }
      await page.waitForTimeout(200);
    }
    return '';
  };
  out.steps.dashboard = await dash();
  await page.evaluate(() => { location.hash = '#/track/served_agent/landing'; });
  const end = Date.now() + 20000;
  while (Date.now() < end && !out.steps.landing) {
    for (const f of page.frames()) {
      if (/\/box\/served_agent\/(index\.html)?(\?.*)?$/.test(f.url())) out.steps.landing = await f.evaluate(() => document.body.innerText).catch(() => '');
    }
    await page.waitForTimeout(200);
  }
  await page.waitForTimeout(1500);
} finally {
  await browser.close();
}
process.stdout.write(JSON.stringify(out));
"""


class PageNamesOnlyItsOwnFilesTest(unittest.TestCase):
    def test_index_html_loads_nothing_from_another_host(self) -> None:
        html = INDEX.read_text(encoding="utf-8")
        urls = re.findall(r"""(?:src|href)\s*=\s*["']([^"']+)["']""", html)
        self.assertTrue(urls, "index.html names no files at all")
        remote = [u for u in urls if re.match(r"^(?:[a-z][a-z0-9+.-]*:)?//", u, re.I)]
        self.assertEqual(remote, [], "the page loads files from another host")


class OfflineTest(unittest.TestCase):
    def setUp(self) -> None:
        if BROWSER is None:
            if REQUIRED:
                self.fail("VT_REQUIRE_BROWSER=1 and no Playwright that launches a browser (storybook/node_modules or VT_PLAYWRIGHT_DIR)")
            self.skipTest("no Playwright with a browser in storybook/node_modules or VT_PLAYWRIGHT_DIR")
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.server = Server(self.root, {"edit": True, "rename": True})
        self.addCleanup(self.server.close)
        self.addCleanup(box_sites.wait, 120)
        self.box = make_package_box(self.root, "served_agent", "Served Agent", status="running")
        files = make_box(self.root, "files_agent", "Files Agent")
        path = boxes.tree_path(self.server.config.vt_home)
        tree = boxes.read(path)
        for box in (self.box, files):
            tree, _ = boxes.apply(tree, "add", {"path": str(box)})
        boxes.write(path, tree)

    def built(self) -> None:
        sha = git(self.box, "rev-parse", "HEAD")
        self.server.request("GET", "/box/served_agent/")
        end = time.monotonic() + 120
        while time.monotonic() < end:
            _, _, body = self.server.request("GET", "/tree.json")
            row = next(t for t in json.loads(body)["tracks"] if t["id"] == "served_agent")
            if row["site_version"] == sha and row.get("site_default") == "dashboard/":
                return
            time.sleep(0.2)
        self.fail(f"the package box did not build its stock dashboard offline: {row}")

    def test_home_and_a_track_draw_with_every_external_request_aborted(self) -> None:
        self.built()
        env = {**os.environ, **GIT_ENV}
        done = subprocess.run(["node", "--input-type=module", "-e", SCRIPT, str(BROWSER), f"http://127.0.0.1:{self.server.port}"],
                              capture_output=True, text=True, timeout=240, env=env)
        self.assertEqual(done.returncode, 0, done.stderr)
        seen = json.loads(done.stdout)
        steps = seen["steps"]
        self.assertTrue(steps.get("home") and steps.get("review") and steps.get("feedback"), f"a page did not draw: {steps}")
        self.assertIn("Served Agent", steps.get("dashboard") or "", "the track did not open on its stock dashboard")
        self.assertIn("Served Agent", steps.get("landing") or "", "the track's landing did not draw")
        self.assertEqual(seen["external"], [], "Vibe Tracks asked for something off this machine")


if __name__ == "__main__":
    unittest.main()
