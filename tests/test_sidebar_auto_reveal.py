"""Opening a track reveals its sidebar row, as Obsidian's file explorer does with "auto-reveal current file".

WHY (Zach, 2026-11-27): "Now that I have so many vibetrack agents I basically am using search to find them all …
Definitely I like the idea of when you open up a new thing, the side bar should scroll there automatically." His sidebar
holds 71 boxes nested up to five deep, far taller than the window, so a deep agent opened from Ctrl+K left the sidebar
wherever it was scrolled, often with the row folded away under its parents.

What must hold, measured in a browser over a real `vt serve` (getBoundingClientRect, real keys and clicks):
- a route to `#/track/<id>` by any path (the Search palette, a Home row, a link or the address, back/forward, the first
  load) unfolds every folded ancestor of that row, the folded sidebar section holding it included, and keeps those as
  ordinary folds; then the sidebar's own list scrolls so the row is fully inside it, centred when it was wholly out of
  view; the row is the selected one;
- the reveal never moves keyboard focus (a field outside the sidebar keeps it) and never scrolls the page;
- a click on a row already in view moves nothing;
- only the route change reveals: after a manual scroll and a manual fold, a re-render (VT.render, as the 10 s poll does
  with the push stream live; VT.refresh, as it does without; a box's own change redrawing the sidebar) keeps the list's
  scrollTop and the fold;
- a track the sidebar does not list (an archived box, Show Archived off) changes nothing: no filter flips, no fold
  opens, no scroll;
- it holds under every variant of the temporary "Sidebar depth" switch (sidebar-clarity.js), and in the plain tree of
  notes (no box listed).

Playwright comes from storybook/node_modules, or from the folder VT_PLAYWRIGHT_DIR names; without one the test skips like
its siblings, unless VT_REQUIRE_BROWSER=1.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from vibetracks.core import boxes

from .test_boxes import GIT_ENV, make_box
from .test_sidebar_chevron_left import BROWSER, REQUIRED
from .test_vt_serve import Server

#: The deep branch, as Zach's own (BAM Robotics Agent › Pick and Place Pipeline Agent › Trajectory Tracking Agent ›
#: Backlash Compensation › Backlash Identification), inside the section BAM, below a tree of fillers.
CHAIN = [("bam_robotics_agent", "BAM Robotics Agent"), ("pick_place_agent", "Pick and Place Pipeline Agent"),
         ("trajectory_tracking_agent", "Trajectory Tracking Agent"),
         ("backlash_compensation_agent", "Backlash Compensation"),
         ("backlash_identification_agent", "Backlash Identification")]
TARGET = CHAIN[-1][0]
ANCESTORS = [c[0] for c in CHAIN[:-1]]
HIDDEN = "archived_backlash_agent"
VARIANTS = ["guides", "trail", "hover", "notion", "today"]

COMMON = r"""
import { createRequire } from 'node:module';
import { promises as fs } from 'node:fs';
const [where, base, argsJson] = process.argv.slice(1);
const A = JSON.parse(argsJson);
const require = createRequire(where + '/package.json');
const { chromium } = require('playwright');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function until(fn, ms = 8000) { const end = Date.now() + ms; let v; while (Date.now() < end) { v = await fn(); if (v) return v; await sleep(60); } return v; }
const browser = await chromium.launch();
const out = {};
/** A fresh viewer: its own localStorage, seeded once with these preferences (VT.S, 'vt-home-ui-v1'). */
async function viewer(prefs) {
  const context = await browser.newContext({ viewport: { width: 1280, height: A.height || 640 } });
  await context.addInitScript((p) => {
    if (sessionStorage.getItem('vt-seeded')) return;
    sessionStorage.setItem('vt-seeded', '1');
    localStorage.setItem('vt-home-ui-v1', JSON.stringify(Object.assign({ v: 4 }, p)));
  }, prefs || {});
  return { context, page: await context.newPage() };
}
/** The row, the list and the page as the reader sees them. */
const look = (page, id) => page.evaluate(({ id, ancestors }) => {
  const list = document.querySelector('#vt-home > aside.side .side-list');
  const row = list && list.querySelector(`[data-testid="vt-side-track"][data-track-id="${CSS.escape(id)}"]`);
  const l = list ? list.getBoundingClientRect() : null, r = row ? row.getBoundingClientRect() : null;
  const a = document.activeElement;
  const S = JSON.parse(localStorage.getItem('vt-home-ui-v1') || '{}');
  return {
    row: !!row, sel: !!(row && row.classList.contains('sel')),
    inside: !!(row && r.top >= l.top - 0.5 && r.bottom <= l.bottom + 0.5 && r.height > 0),
    off: row ? Math.round(((r.top + r.bottom) / 2 - (l.top + l.bottom) / 2) * 10) / 10 : null,
    rowH: r ? r.height : null, scrollTop: list ? list.scrollTop : null,
    maxTop: list ? list.scrollHeight - list.clientHeight : null,
    pageY: window.scrollY, mainTop: (document.querySelector('main.main') || {}).scrollTop || 0,
    active: a ? (a.id || (a.dataset && a.dataset.testid) || a.tagName) : null,
    expanded: Object.fromEntries((ancestors || []).map((x) => {
      const el = document.querySelector(`#vt-home > aside.side [data-track-id="${CSS.escape(x)}"]`);
      return [x, el ? el.getAttribute('aria-expanded') : 'absent'];
    })),
    section: (() => { const b = document.querySelector('#vt-home > aside.side [data-box-heading="section:BAM"] button'); return b ? b.getAttribute('aria-expanded') : 'absent'; })(),
    stored: { tree: S.tree || {}, boxFold: S.boxFold || {}, boxArchived: !!S.boxArchived },
    hash: decodeURIComponent(location.hash),
  };
}, { id, ancestors: A.ancestors });
const ready = (page) => until(() => page.evaluate((first) => !!document.querySelector(`#vt-home > aside.side [data-track-id="${first}"]`) && document.getElementById('vt-home').dataset.ready === '1', A.first), 20000);
const opened = (page, id) => until(() => page.evaluate((id) => decodeURIComponent(location.hash).startsWith(`#/track/${id}`), id));
"""

BOX_SCRIPT = COMMON + r"""
try {
  const folds = { tree: { bam_robotics_agent: true, trajectory_tracking_agent: true }, boxFold: { 'section:BAM': true } };

  // 1. the Search palette: Ctrl+K, the deep agent's name, Enter
  {
    const { context, page } = await viewer(folds);
    await page.goto(base + '/#/');
    await ready(page);
    await sleep(300);
    const before = await look(page, A.target);
    await page.keyboard.press('Control+k');
    await until(() => page.evaluate(() => document.activeElement && document.activeElement.dataset.testid === 'vt-search-input'));
    await page.keyboard.type('Backlash Identification', { delay: 15 });
    await until(() => page.evaluate((id) => { const r = document.querySelector('#vt-search .pl-row.sel'); return r && r.dataset.track === id; }, A.target));
    await page.keyboard.press('Enter');
    await opened(page, A.target);
    await sleep(400);
    const after = await look(page, A.target);
    // a manual scroll back to the top, then every kind of re-render: nothing scrolls it again
    await page.evaluate(() => { document.querySelector('#vt-home > aside.side .side-list').scrollTop = 0; });
    await sleep(150);
    await page.evaluate(() => window.VT.render());
    await page.evaluate(() => window.VT.refresh(true));
    await sleep(300);
    // a box's own change redraws the sidebar (its row's dot), as the poll does
    const dotBefore = await page.evaluate(() => document.querySelector('[data-track-id="filler_01_agent"]').dataset.dot);
    await fs.writeFile(A.touch, JSON.stringify({ schema: 'ai-team-status/1', member: 'Filler 01 Agent', status: 'blocked', updated_t: 1763640100.0 }) + '\n');
    const redrawn = await until(() => page.evaluate((d) => document.querySelector('[data-track-id="filler_01_agent"]').dataset.dot !== d, dotBefore), 6000);
    await sleep(300);
    const afterPoll = await look(page, A.target);
    // a manual fold after the reveal: it stays folded through the re-renders
    await page.evaluate(() => { const l = document.querySelector('#vt-home > aside.side .side-list'); l.scrollTop = l.scrollHeight; });
    await sleep(100);
    const chevron = await page.$('#vt-home > aside.side [data-track-id="trajectory_tracking_agent"] [aria-expanded="true"] [data-act="treefold"], #vt-home > aside.side [data-track-id="trajectory_tracking_agent"][aria-expanded="true"] [data-act="treefold"]');
    if (chevron) await chevron.click();
    await sleep(200);
    const topAfterFold = await page.evaluate(() => document.querySelector('#vt-home > aside.side .side-list').scrollTop);
    await page.evaluate(() => window.VT.render());
    await page.evaluate(() => window.VT.refresh(true));
    await sleep(1500);
    const afterFold = await look(page, A.target);
    out.search = { before, after, afterPoll, redrawn: !!redrawn, afterFold, topAfterFold };
    await context.close();
  }

  // 2. a Home row: the section holding it folded
  {
    const { context, page } = await viewer({ boxFold: { 'section:BAM': true } });
    await page.goto(base + '/#/');
    await ready(page);
    // Home's table (data-ui, rollups.js): the row's own open link
    const homeRow = `#vt-home-views tr.dv-row a.dv-open-link[href$="#/track/${A.target}"]`;
    // WHY Active: Home opens on Overview, the top-level tracks only (fb-274c88ad); the target is a sub-track
    await page.locator('#vt-home-views [role="tab"]', { hasText: 'Active' }).first().click({ timeout: 10000 });
    await page.waitForSelector(homeRow, { timeout: 10000 });
    await sleep(300);
    const before = await look(page, A.target);
    await page.click(homeRow);
    await opened(page, A.target);
    await sleep(400);
    out.home = { before, after: await look(page, A.target) };
    await context.close();
  }

  // 3. the address (a link inside a page), with a field outside the sidebar holding the focus; then back/forward
  {
    const { context, page } = await viewer(folds);
    await page.goto(base + '/#/');
    await ready(page);
    await page.evaluate(() => { const i = document.createElement('input'); i.id = 'probe'; document.body.append(i); i.focus(); });
    await page.keyboard.type('typing');
    const before = await look(page, A.target);
    await page.evaluate((id) => { location.hash = `#/track/${id}`; }, A.target);
    await opened(page, A.target);
    await sleep(400);
    const viaHash = await look(page, A.target);
    await page.evaluate(() => { location.hash = '#/'; });
    await sleep(400);
    await page.evaluate(() => { document.querySelector('#vt-home > aside.side .side-list').scrollTop = 0; });
    await sleep(100);
    const home = await look(page, A.target);
    await page.evaluate(() => history.back());
    await opened(page, A.target);
    await sleep(400);
    const viaBack = await look(page, A.target);
    const probe = await page.evaluate(() => document.getElementById('probe').value);
    out.hash = { before, viaHash, home, viaBack, probe };
    await context.close();
  }

  // 4. a click on a row already in view moves nothing
  {
    const { context, page } = await viewer({});
    await page.goto(base + '/#/');
    await ready(page);
    await page.evaluate(() => { document.querySelector('#vt-home > aside.side .side-list').scrollTop = 90; });
    await sleep(150);
    const id = await page.evaluate(() => {
      const l = document.querySelector('#vt-home > aside.side .side-list'), lr = l.getBoundingClientRect();
      const rows = [...l.querySelectorAll('[data-testid="vt-side-track"]')].filter((r) => { const b = r.getBoundingClientRect(); return b.top > lr.top + 60 && b.bottom < lr.bottom - 60; });
      return rows.length ? rows[0].dataset.trackId : null;
    });
    const before = await page.evaluate(() => document.querySelector('#vt-home > aside.side .side-list').scrollTop);
    await page.click(`#vt-home > aside.side [data-testid="vt-side-track"][data-track-id="${id}"] .t`);
    await opened(page, id);
    await sleep(400);
    out.click = { id, before, after: await look(page, id) };
    await context.close();
  }

  // 5. the first load at a deep track, its parents folded
  {
    const { context, page } = await viewer(folds);
    await page.goto(base + `/#/track/${A.target}`);
    await ready(page);
    await until(async () => (await look(page, A.target)).inside, 8000);
    await sleep(300);
    out.boot = await look(page, A.target);
    await context.close();
  }

  // 6. a track the sidebar does not list (archived, Show Archived off): nothing changes
  {
    const { context, page } = await viewer({ tree: { trajectory_tracking_agent: true } });
    await page.goto(base + '/#/');
    await ready(page);
    await sleep(300);
    const before = await look(page, A.hidden);
    await page.evaluate((id) => { location.hash = `#/track/${id}`; }, A.hidden);
    await opened(page, A.hidden);
    await sleep(800);
    out.hidden = { before, after: await look(page, A.hidden) };
    await context.close();
  }

  // 7. every variant of the temporary Sidebar depth switch
  out.variants = {};
  for (const v of A.variants) {
    const { context, page } = await viewer(Object.assign({ sideClarity: v }, folds));
    await page.goto(base + '/#/');
    await ready(page);
    await page.evaluate((id) => { location.hash = `#/track/${id}`; }, A.target);
    await opened(page, A.target);
    await sleep(400);
    out.variants[v] = Object.assign(await look(page, A.target), { clarity: await page.evaluate(() => document.documentElement.dataset.clarity) });
    await context.close();
  }
} finally {
  await browser.close();
}
process.stdout.write(JSON.stringify(out));
"""

NOTES_SCRIPT = COMMON + r"""
try {
  const { context, page } = await viewer({ tree: { [A.ancestors[0]]: true, [A.ancestors[2]]: true } });
  await page.goto(base + '/#/');
  await ready(page);
  await sleep(300);
  const before = await look(page, A.target);
  await page.evaluate((id) => { location.hash = `#/track/${id}`; }, A.target);
  await opened(page, A.target);
  await sleep(500);
  out.notes = { before, after: await look(page, A.target) };
  await context.close();
} finally {
  await browser.close();
}
process.stdout.write(JSON.stringify(out));
"""


def run(script: str, port: int, args: dict) -> dict:
    # WHY the real HOME: Playwright finds its browsers under ~/.cache/ms-playwright; the page writes nothing
    env = {**os.environ, **GIT_ENV}
    done = subprocess.run(["node", "--input-type=module", "-e", script, str(BROWSER), f"http://127.0.0.1:{port}",
                           json.dumps(args)], capture_output=True, text=True, timeout=300, env=env)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class Browser(unittest.TestCase):
    def setUp(self) -> None:
        if BROWSER is None:
            if REQUIRED:
                self.fail("VT_REQUIRE_BROWSER=1 and no Playwright that launches a browser (storybook/node_modules or VT_PLAYWRIGHT_DIR)")
            self.skipTest("no Playwright with a browser in storybook/node_modules or VT_PLAYWRIGHT_DIR")
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def assert_revealed(self, seen: dict, what: str, *, centred: bool = False) -> None:
        self.assertTrue(seen["row"], f"{what}: the row is not in the sidebar: {seen}")
        self.assertTrue(seen["inside"], f"{what}: the row is not inside the sidebar's list: {seen}")
        self.assertTrue(seen["sel"], f"{what}: the row is not the selected one: {seen}")
        self.assertEqual(seen["pageY"], 0, f"{what}: the page itself scrolled: {seen}")
        if centred and seen["scrollTop"] < seen["maxTop"]:
            self.assertLessEqual(abs(seen["off"]), 4, f"{what}: a row wholly out of view was not centred: {seen}")


class BoxesRevealTest(Browser):
    def setUp(self) -> None:
        super().setUp()
        self.server = Server(self.root, {"edit": True, "rename": True})
        self.addCleanup(self.server.close)
        path = boxes.tree_path(self.server.config.vt_home)
        tree = boxes.read(path)
        tree, _ = boxes.apply(tree, "section-add", {"name": "BAM"})
        tree, _ = boxes.apply(tree, "section-add", {"name": "Personal"})
        # 22 fillers in the tree, the deep branch in BAM, 10 more in Personal: the target starts far below the fold and
        # can still sit at the list's centre
        for i in range(1, 23):
            tree, _ = boxes.apply(tree, "add", {"path": str(make_box(self.root, f"filler_{i:02d}_agent", f"Filler {i:02d} Agent"))})
        parent = None
        for name, title in CHAIN:
            tree, _ = boxes.apply(tree, "add", {"path": str(make_box(self.root, name, title)), **({"parent": parent} if parent else {})})
            parent = name
        tree, _ = boxes.apply(tree, "add", {"path": str(make_box(self.root, HIDDEN, "Archived Backlash Agent")),
                                            "parent": "trajectory_tracking_agent"})
        tree, _ = boxes.apply(tree, "archive", {"id": HIDDEN})
        tree, _ = boxes.apply(tree, "section", {"id": CHAIN[0][0], "name": "BAM"})
        for i in range(1, 11):
            tree, _ = boxes.apply(tree, "add", {"path": str(make_box(self.root, f"personal_{i:02d}_agent", f"Personal {i:02d} Agent"))})
            tree, _ = boxes.apply(tree, "section", {"id": f"personal_{i:02d}_agent", "name": "Personal"})
        boxes.write(path, tree)

    def test_opening_a_track_reveals_its_row(self) -> None:
        seen = run(BOX_SCRIPT, self.server.port, {"target": TARGET, "hidden": HIDDEN, "ancestors": ANCESTORS,
                                                  "first": "filler_01_agent", "variants": VARIANTS,
                                                  "touch": str(self.root / "filler_01_agent" / "status.json")})
        opened = {a: "true" for a in ANCESTORS}

        search = seen["search"]
        self.assertFalse(search["before"]["row"], f"the fixture's target must start folded away: {search['before']}")
        self.assert_revealed(search["after"], "Search", centred=True)
        self.assertEqual(search["after"]["expanded"], opened, "Search: an ancestor stayed folded")
        self.assertEqual(search["after"]["section"], "true", "Search: the section holding it stayed folded")
        self.assertEqual(search["after"]["stored"]["tree"], {}, "Search: the opened folds were not kept as ordinary folds")
        self.assertNotIn("section:BAM", search["after"]["stored"]["boxFold"], "Search: the section's fold was not kept open")
        self.assertEqual(search["after"]["active"], search["before"]["active"], "Search: the reveal moved the focus")
        self.assertTrue(search["redrawn"], "a box's change on disk did not redraw the sidebar (the fixture did not exercise it)")
        self.assertEqual(search["afterPoll"]["scrollTop"], 0, f"a re-render scrolled the list again after a manual scroll: {search['afterPoll']}")
        self.assertEqual(search["afterFold"]["expanded"]["trajectory_tracking_agent"], "false",
                         f"a re-render unfolded what was folded by hand after the reveal: {search['afterFold']}")
        self.assertFalse(search["afterFold"]["row"])
        self.assertEqual(search["afterFold"]["scrollTop"], search["topAfterFold"], "a re-render moved the list after a manual fold")

        home = seen["home"]
        self.assertEqual(home["before"]["section"], "false")
        self.assert_revealed(home["after"], "a Home row", centred=True)
        self.assertEqual(home["after"]["section"], "true", "a Home row: the section holding it stayed folded")
        self.assertEqual(home["after"]["active"], home["before"]["active"], "a Home row: the reveal moved the focus")

        via = seen["hash"]
        self.assert_revealed(via["viaHash"], "the address", centred=True)
        self.assertEqual(via["viaHash"]["expanded"], opened)
        self.assertEqual(via["viaHash"]["active"], "probe", "the address: the field outside the sidebar lost the focus")
        self.assertEqual(via["home"]["scrollTop"], 0)
        self.assert_revealed(via["viaBack"], "back", centred=True)
        self.assertEqual(via["viaBack"]["active"], "probe", "back: the field outside the sidebar lost the focus")
        self.assertEqual(via["probe"], "typing")

        click = seen["click"]
        self.assertIsNotNone(click["id"], "no row fully in view to click")
        self.assertEqual(click["after"]["scrollTop"], click["before"], f"a click on a row in view moved the list: {click}")
        self.assertTrue(click["after"]["sel"])

        boot = seen["boot"]
        self.assert_revealed(boot, "the first load", centred=True)
        self.assertEqual(boot["expanded"], opened)
        self.assertEqual(boot["section"], "true")

        hidden = seen["hidden"]
        self.assertFalse(hidden["after"]["row"], "an archived box was listed")
        self.assertFalse(hidden["after"]["stored"]["boxArchived"], "the reveal flipped Show Archived")
        self.assertEqual(hidden["after"]["stored"]["tree"], {"trajectory_tracking_agent": True}, "the reveal opened a fold for a row it does not list")
        self.assertEqual(hidden["after"]["scrollTop"], hidden["before"]["scrollTop"], "the reveal scrolled for a row it does not list")

        for v in VARIANTS:
            got = seen["variants"][v]
            self.assertEqual(got["clarity"], v)
            self.assert_revealed(got, f"the {v} variant", centred=True)
            self.assertEqual(got["expanded"], opened, f"the {v} variant")


class NotesRevealTest(Browser):
    """The plain tree of notes (no box listed): sidebar.js's own trackRows."""

    def setUp(self) -> None:
        super().setUp()
        self.server = Server(self.root, {"edit": True, "rename": True})
        self.addCleanup(self.server.close)
        state = self.server.bundle / "state.json"
        doc = json.loads(state.read_text(encoding="utf-8"))
        parents = {"t-claim": "t-subagent", "t-needs": "t-claim", "t-history-parent": "t-needs"}
        for t in doc["tracks"]:
            t["parent"] = parents.get(t["id"])
            t["children"] = [kid for kid, up in parents.items() if up == t["id"]]
        state.write_text(json.dumps(doc), encoding="utf-8")

    def test_opening_a_note_track_reveals_its_row(self) -> None:
        ancestors = ["t-subagent", "t-claim", "t-needs"]
        seen = run(NOTES_SCRIPT, self.server.port, {"target": "t-history-parent", "ancestors": ancestors,
                                                    "first": "side-project", "height": 400})
        notes = seen["notes"]
        self.assertFalse(notes["before"]["row"], f"the fixture's target must start folded away: {notes['before']}")
        self.assert_revealed(notes["after"], "a note track")
        self.assertEqual(notes["after"]["expanded"], {a: "true" for a in ancestors})
        self.assertEqual(notes["after"]["stored"]["tree"], {})


if __name__ == "__main__":
    unittest.main()
