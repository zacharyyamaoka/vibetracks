"""A parent's fold chevron shows left of its title at rest (Obsidian), and every row's status sits at its right end (Claude).

WHY (Zach, Daily Note - Nov 25 2026, "Issues with vibe tracks", item 3): "Its not clear from the outside what has things
where you can fold afterwards ... one option here is to swithc to like obisdan we show the vheron on the left side ...
and then on the right now we put the status icon". Until then the chevron showed only on hover, in the status dot's
slot, so nothing at rest said which rows fold. vibetracks_agent ruler v4 (PEP 0004, S2.9) holds the same rule.

What must hold, measured in a browser over a real `vt serve` (getBoundingClientRect, computed styles, real pointer):
- at rest, a parent row shows a visible fold chevron left of its title; a leaf row shows nothing left of its title;
- a leaf's title starts where a parent's title starts at the same depth (the chevron's slot stays, empty);
- every row's status dot ends within 20 px of the row's right end (its 24 px cell), never left of the title;
- hovering a parent shows ··· in the dot's place and hides the dot;
- clicking the chevron folds the parent (its sub-track leaves the screen) without opening it.

Playwright comes from storybook/node_modules, or from the folder VT_PLAYWRIGHT_DIR names (one with node_modules/playwright).
Without one the test skips like its siblings, unless VT_REQUIRE_BROWSER=1: then it fails, so a check run in a bare
checkout can never pass without measuring (the Agent Activity box runs specs in a fresh worktree of main).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from vibetracks.core import boxes

from .test_boxes import GIT_ENV, make_box
from .test_vt_serve import Server

REPO = Path(__file__).resolve().parents[1]


def playwright_dir() -> Path | None:
    """The folder whose node_modules has a Playwright that launches a browser, or None."""
    for folder in (REPO / "storybook", Path(os.environ.get("VT_PLAYWRIGHT_DIR", "") or "/nonexistent")):
        if not shutil.which("node") or not (folder / "node_modules" / "playwright").is_dir():
            continue
        probe = subprocess.run(["node", "--input-type=module", "-e",
                                "import { createRequire } from 'node:module'; const r = createRequire(process.argv[1] + '/package.json');"
                                " const { chromium } = r('playwright'); const b = await chromium.launch(); await b.close();",
                                str(folder)], capture_output=True, text=True, timeout=60)
        if probe.returncode == 0:
            return folder
    return None


BROWSER = playwright_dir()
REQUIRED = os.environ.get("VT_REQUIRE_BROWSER") == "1"

SCRIPT = r"""
import { createRequire } from 'node:module';
const [where, base] = process.argv.slice(1);
const require = createRequire(where + '/package.json');
const { chromium } = require('playwright');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const browser = await chromium.launch();
const out = {};
try {
  const page = await browser.newPage({ viewport: { width: 1400, height: 900 } });
  await page.goto(base + '/');
  const rowSel = (id) => `[data-testid="vt-side-track"][data-track-id="${id}"]`;
  for (const id of ['parent_agent', 'child_agent', 'leaf_agent']) await page.locator(rowSel(id)).first().waitFor({ timeout: 20000 });
  await page.mouse.move(1380, 880);
  await sleep(400);
  const measure = (id) => page.evaluate((sel) => {
    const row = document.querySelector(sel);
    const rr = row.getBoundingClientRect();
    const title = row.querySelector('.t').getBoundingClientRect();
    const seen = (el) => { if (!el) return false; const r = el.getBoundingClientRect(); const cs = getComputedStyle(el);
      return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none' && parseFloat(cs.opacity) > 0.05; };
    // every visible control or glyph left of the title (the chevron's place)
    const left = [...row.querySelectorAll('*')].filter((el) => seen(el) && el.getBoundingClientRect().right <= title.left + 1
      && (el.getAttribute('role') === 'button' || el.tagName.toLowerCase() === 'svg'));
    // the status dot: a visible round mark 3-12 px
    const dots = [...row.querySelectorAll('*')].filter((el) => { if (!seen(el)) return false; const r = el.getBoundingClientRect();
      const cs = getComputedStyle(el); return r.width >= 3 && r.width <= 12 && Math.abs(r.width - r.height) <= 1.5
        && (parseFloat(cs.borderTopLeftRadius) >= r.width * 0.4 || el.tagName.toLowerCase() === 'circle'); });
    const dot = dots.length ? dots[dots.length - 1].getBoundingClientRect() : null;
    const more = row.querySelector('[data-act="rowmenu"]');
    const chev = row.querySelector('[data-act="treefold"]');
    return { titleLeft: title.left - rr.left, rowRight: rr.right, left: left.length,
      chevron: chev && seen(chev) ? (() => { const r = chev.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2, right: r.right }; })() : null,
      dot: dot ? { right: dot.right, left: dot.left, cx: dot.left + dot.width / 2, cy: dot.top + dot.height / 2 } : null,
      titleRight: title.right, more: more && seen(more) ? (() => { const r = more.getBoundingClientRect(); return { cx: r.left + r.width / 2, cy: r.top + r.height / 2 }; })() : null,
      depth: +row.dataset.depth || 0 };
  }, rowSel(id));
  out.rest = { parent: await measure('parent_agent'), child: await measure('child_agent'), leaf: await measure('leaf_agent') };
  const t = await page.locator(rowSel('parent_agent') + ' .t').first().boundingBox();
  await page.mouse.move(t.x + 20, t.y + t.height / 2, { steps: 4 });
  await sleep(400);
  out.hover = await measure('parent_agent');
  const before = page.url();
  const c = out.rest.parent.chevron;
  if (c) {
    await page.mouse.click(c.x, c.y);
    await sleep(600);
    out.childAfterFold = await page.locator(rowSel('child_agent')).count();
    out.urlAfterFold = page.url();
  }
  out.before = before;
} finally {
  await browser.close();
}
process.stdout.write(JSON.stringify(out));
"""


class ChevronLeftTest(unittest.TestCase):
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
        parent = make_box(self.root, "parent_agent", "Parent Agent")
        child = make_box(self.root, "child_agent", "Child Agent")
        leaf = make_box(self.root, "leaf_agent", "Leaf Agent")
        path = boxes.tree_path(self.server.config.vt_home)
        tree = boxes.read(path)
        tree, _ = boxes.apply(tree, "add", {"path": str(parent)})
        tree, _ = boxes.apply(tree, "add", {"path": str(child), "parent": "parent_agent"})
        tree, _ = boxes.apply(tree, "add", {"path": str(leaf)})
        boxes.write(path, tree)

    def test_the_chevron_is_left_at_rest_and_the_status_at_the_right_end(self) -> None:
        # WHY the real HOME: Playwright finds its browsers under ~/.cache/ms-playwright; the page writes nothing
        env = {**os.environ, **GIT_ENV}
        done = subprocess.run(["node", "--input-type=module", "-e", SCRIPT, str(BROWSER), f"http://127.0.0.1:{self.server.port}"],
                              capture_output=True, text=True, timeout=180, env=env)
        self.assertEqual(done.returncode, 0, done.stderr)
        seen = json.loads(done.stdout)
        parent, child, leaf = seen["rest"]["parent"], seen["rest"]["child"], seen["rest"]["leaf"]
        self.assertIsNotNone(parent["chevron"], f"at rest the parent shows no fold chevron: {parent}")
        self.assertLessEqual(parent["chevron"]["right"], parent["titleRight"], "the chevron is not left of the title")
        self.assertEqual(leaf["left"], 0, f"a leaf shows something left of its title: {leaf}")
        self.assertIsNone(leaf["chevron"], "a leaf shows a fold chevron")
        self.assertEqual(round(leaf["titleLeft"]), round(parent["titleLeft"]),
                         "a leaf's title does not start where a parent's title starts at the same depth")
        for name, row in (("parent", parent), ("child", child), ("leaf", leaf)):
            self.assertIsNotNone(row["dot"], f"the {name} row shows no status dot at rest")
            self.assertLessEqual(row["rowRight"] - row["dot"]["right"], 20, f"the {name} row's dot is not at its right end: {row}")
            self.assertGreater(row["dot"]["left"], row["titleRight"] - 1, f"the {name} row's dot is not right of its title")
        hover = seen["hover"]
        self.assertIsNotNone(hover["more"], "hovering the parent shows no ···")
        self.assertLessEqual(abs(hover["more"]["cx"] - parent["dot"]["cx"]), 6, f"··· is not in the dot's place: {hover} vs {parent}")
        self.assertTrue(hover["dot"] is None or abs(hover["dot"]["cx"] - parent["dot"]["cx"]) > 6,
                        f"the dot still shows under ··· on hover: {hover}")
        self.assertEqual(seen.get("childAfterFold"), 0, "the chevron click did not fold the parent")
        self.assertEqual(seen.get("urlAfterFold"), seen["before"], "the chevron click also opened the track")


if __name__ == "__main__":
    unittest.main()
