"""A track's page shows fast when it is clicked (PEP 0028 §8.1).

Zach, 2026-11-25: "how fast the screens apper when you click them right now they take wayyyyy to long to load"; he
clicked a track and the main pane stayed blank white while it loaded. Every click built the box's frame anew: 94-112
requests and 2.5-5 MB per open, 0.9-7.6 s from the click to the dashboard on his Preview.

What must hold, in a browser (Playwright from storybook/node_modules, skipped where it is not installed):
- each box opened keeps its frame: opened again, it is shown at once, as it was left (the same page, its tab), with no
  request for its site; Back and Forward between two boxes show each as it was; the address and history are as before
  (the row's click is the one entry);
- a kept box's frame follows the box while it is not shown (S1.4): a new commit reloads it in place, unseen, with no
  history entry, and opening the box then shows the new commit on the tab it was on;
- at most ``VT.boxes.KEEP`` frames are kept, the least recently opened going first;
- a box's site starts loading on the press of its row (mousedown), before the click; the press alone moves nothing on
  screen, and a press on the row's own ··· menu loads nothing;
- no blank pane while a box loads: the last box's page stays on screen exactly as it was, under a thin moving line,
  until the new one has drawn itself; opened from Home (no box to keep), the pane says "Opening <name>…" in the page's
  own colours; the address and sidebar move at once.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from vibetracks.core import box_sites
from vibetracks.core.boxes import tree_path

from .test_box_dashboard_first import STORYBOOK, Served, add_to_tree, playwright_ready
from .test_boxes import GIT_ENV, make_box

COMMON = r"""
import { createRequire } from 'node:module';
import { execFileSync } from 'node:child_process';
const [storybook, base, box, gitEnv] = process.argv.slice(1);
const require = createRequire(storybook + '/package.json');
const { chromium } = require('playwright');
const git = (...args) => execFileSync('git', ['-C', box, ...args], { env: JSON.parse(gitEnv), encoding: 'utf-8' }).trim();
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const urlOf = (f) => { try { return new URL(f.url()); } catch (e) { return null; } };
const address = (page) => decodeURIComponent(new URL(page.url()).hash);
/** The box page on screen: the one whose host frame is the element at the pane's centre. */
async function shown(page) {
  for (const f of page.frames()) {
    const u = urlOf(f);
    if (!u || !u.pathname.startsWith('/box/') || !f.parentFrame()) continue;
    try {
      const el = await f.parentFrame().frameElement();
      if (await el.evaluate((e) => { const r = e.getBoundingClientRect(); return r.width > 0 && document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2) === e; })) return { frame: f, url: u };
    } catch (e) { /* between two pages */ }
  }
  return null;
}
/** Wait until the box page on screen is at `path` and, when asked, shows `text` (or, for 'ready', the dashboard says so). */
async function until(page, path, text, ms = 20000) {
  const end = Date.now() + ms;
  let s = null;
  while (Date.now() < end) {
    s = await shown(page);
    if (s && s.url.pathname === path) {
      if (!text) return { ok: true, at: path };
      try {
        const ok = text === 'ready' ? await s.frame.evaluate(() => !!(window.__dash && window.__dash.ready)) : await s.frame.locator(`text=${text}`).first().isVisible();
        if (ok) return { ok: true, at: path };
      } catch (e) { /* loading */ }
    }
    await sleep(25);
  }
  return { ok: false, at: s ? s.url.pathname : null };
}
const row = (page, id) => page.locator(`[data-testid="vt-side-track"][data-track-id="${id}"]`).first();
"""

KEPT = COMMON + r"""
const browser = await chromium.launch();
const out = {};
try {
  const page = await browser.newPage({ viewport: { width: 1400, height: 900 } });
  const asked = [];
  page.on('request', (r) => asked.push(r.url()));
  await page.goto(`${base}/#/track/served_agent`);
  out.open = await until(page, '/box/served_agent/dashboard/', 'ready');
  await (await shown(page)).frame.evaluate(() => { window.__vtKept = 'served'; location.hash = 'spec'; });
  await sleep(300);
  await row(page, 'files_agent').click();
  out.files = await until(page, '/box/files_agent/', 'site of files_agent');
  await (await shown(page)).frame.evaluate(() => { window.__vtKept = 'files'; });
  const before = await page.evaluate(() => history.length);
  asked.length = 0;
  await row(page, 'served_agent').click();
  out.revisit = await until(page, '/box/served_agent/dashboard/', null, 5000);
  let s = await shown(page);
  out.revisit.kept = s && await s.frame.evaluate(() => window.__vtKept);
  out.revisit.hash = s && s.url.hash;
  out.revisit.asked = asked.filter((u) => u.includes('/box/served_agent/') || u.includes('/static/box-frame.html')).length;
  out.revisit.history = (await page.evaluate(() => history.length)) - before;
  out.revisit.address = address(page);
  await page.evaluate(() => history.back());
  out.back = await until(page, '/box/files_agent/', null, 5000);
  s = await shown(page);
  out.back.kept = s && await s.frame.evaluate(() => window.__vtKept);
  out.back.address = address(page);
  await page.evaluate(() => history.forward());
  out.forward = await until(page, '/box/served_agent/dashboard/', null, 5000);
  s = await shown(page);
  out.forward.kept = s && await s.frame.evaluate(() => window.__vtKept);
  out.forward.address = address(page);
  // S1.4 for a parked frame: files_agent on screen, a new commit to served_agent reloads its kept frame in place
  await row(page, 'files_agent').click();
  await until(page, '/box/files_agent/');
  const length = await page.evaluate(() => history.length);
  git('commit', '-q', '--allow-empty', '-m', 'live');
  const sha = git('rev-parse', 'HEAD');
  out.liveParked = { ok: false };
  for (const end = Date.now() + 60000; Date.now() < end; await sleep(150)) {
    const f = page.frames().find((x) => { const u = urlOf(x); return u && u.pathname === '/box/served_agent/dashboard/' && u.searchParams.get('v') === sha; });
    if (f) {
      s = await shown(page);
      out.liveParked = { ok: true, shown: s && s.url.pathname, hash: urlOf(f).hash, history: (await page.evaluate(() => history.length)) - length };
      break;
    }
  }
  await sleep(500);
  await row(page, 'served_agent').click();
  out.liveOpened = await until(page, '/box/served_agent/dashboard/', 'ready');
  s = await shown(page);
  out.liveOpened.v = s && s.url.searchParams.get('v') === sha;
  out.liveOpened.hash = s && s.url.hash;
} finally {
  await browser.close();
}
process.stdout.write(JSON.stringify(out));
"""

PRESS = COMMON + r"""
const browser = await chromium.launch();
const out = {};
try {
  const page = await browser.newPage({ viewport: { width: 1400, height: 900 } });
  const asked = [];
  page.on('request', (r) => asked.push(r.url()));
  await page.goto(`${base}/#/track/served_agent`);
  out.open = await until(page, '/box/served_agent/dashboard/', 'ready');
  const b = await row(page, 'files_agent').boundingBox();
  await page.mouse.move(b.x + 30, b.y + b.height / 2);
  asked.length = 0;
  await page.mouse.down();
  await sleep(400);
  out.pressed = { asked: asked.filter((u) => u.includes('/box/files_agent/') || decodeURIComponent(u).includes('src=/box/files_agent/')).length,
                  address: address(page) };
  await page.mouse.up();
  out.clicked = await until(page, '/box/files_agent/', 'site of files_agent');
  out.clicked.address = address(page);
  // a press on the row's own ··· menu loads nothing
  const r2 = await row(page, 'dashfiles_agent').boundingBox();
  await page.mouse.move(r2.x + 30, r2.y + r2.height / 2);
  await sleep(200);
  const more = row(page, 'dashfiles_agent').locator('[data-act="rowmenu"]').first();
  asked.length = 0;
  const mb = await more.boundingBox();
  if (mb) { await page.mouse.move(mb.x + mb.width / 2, mb.y + mb.height / 2); await page.mouse.down(); await sleep(300); await page.mouse.up(); }
  out.menu = { found: !!mb, asked: asked.filter((u) => decodeURIComponent(u).includes('/box/dashfiles_agent/')).length };
} finally {
  await browser.close();
}
process.stdout.write(JSON.stringify(out));
"""

WAKE = COMMON + r"""
import { renameSync } from 'node:fs';
const [upgradeSource, upgradeDestination] = process.argv.slice(5);
const browser = await chromium.launch();
const out = {};
try {
  const page = await browser.newPage({ viewport: { width: 1400, height: 900 } });
  const asked = [];
  page.on('request', (r) => {
    const path = new URL(r.url()).pathname;
    if (path.startsWith('/box/') || path === '/static/box-frame.html') asked.push(path);
  });
  const target = 'served_agent', files = 'files_agent', active = 'dashfiles_agent';
  const dashboard = `/box/${target}/dashboard/`;
  await page.goto(`${base}/#/track/${target}`);
  out.open = await until(page, dashboard, 'ready');
  await page.evaluate((id) => {
    const host = document.querySelector(`#vt-boxpane > iframe[data-box="${id}"]`);
    window.__upgradeHost = host;
    const observe = (event) => {
      if (event.source !== host.contentWindow || event.data?.vt !== 'box-frame' || !event.data.href?.endsWith('#spec')) return;
      window.removeEventListener('message', observe);
      window.__shownSpec = true;
    };
    window.addEventListener('message', observe);
  }, target);
  await (await shown(page)).frame.evaluate(() => { location.hash = 'spec'; });
  await page.waitForFunction(() => window.__shownSpec);
  const oldLength = await page.evaluate(() => history.length);
  renameSync(upgradeSource, upgradeDestination);
  out.upgrade = await until(page, dashboard, 'New builder', 10000);
  if (!out.upgrade.ok) throw new Error(`The open dashboard did not adopt the published artifact: ${JSON.stringify(out.upgrade)}`);
  const upgraded = await shown(page);
  out.upgrade.version = upgraded?.url.searchParams.get('v');
  out.upgrade.tab = upgraded?.url.hash;
  out.upgrade.history = (await page.evaluate(() => history.length)) - oldLength;
  out.upgrade.sameHost = await page.evaluate((id) => window.__upgradeHost ===
    document.querySelector(`#vt-boxpane > iframe[data-box="${id}"]`), target);
  await upgraded.frame.waitForFunction(() => !!window.__dash?.ready);
  await upgraded.frame.evaluate(() => { window.__vtKeptTab = 'spec'; });
  await row(page, files).click();
  out.files = await until(page, `/box/${files}/`, 'site of files_agent');
  await row(page, active).click();
  out.active = await until(page, `/box/${active}/dashboard/`, 'dashboard of dashfiles_agent');

  const inspect = () => page.evaluate((id) => {
    const frames = [...document.querySelectorAll('#vt-boxpane > iframe')];
    const wanted = frames.find((frame) => frame.dataset.box === id);
    const visible = frames.find((frame) => frame.dataset.frame === 'shown');
    const rect = visible?.getBoundingClientRect();
    return { loading: frames.filter((frame) => frame.dataset.frame === 'loading').map((frame) => frame.dataset.box),
      target: wanted?.dataset.frame, hidden: getComputedStyle(wanted).visibility === 'hidden', inert: wanted.inert,
      aria: wanted.getAttribute('aria-hidden'), shown: visible?.dataset.box,
      hit: document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2)?.dataset.box,
      address: decodeURIComponent(location.hash) };
  }, target);
  const moveTo = async (link) => {
    const rect = await link.boundingBox();
    await page.mouse.move(rect.x + 90, rect.y + rect.height / 2);
  };
  const press = async (link) => { await moveTo(link); await page.mouse.down(); };
  const home = page.locator('[data-testid="vt-side-home"]');
  const targetRow = row(page, target);
  asked.length = 0;
  await press(targetRow);
  out.press = await inspect();
  const screenshot = await page.locator('#vt-boxpane').screenshot();
  out.stillHeld = await inspect();
  await moveTo(home);
  await page.mouse.up();
  out.canceled = await inspect();
  out.samePixels = screenshot.equals(await page.locator('#vt-boxpane').screenshot());

  await targetRow.evaluate((link) => link.addEventListener('click', (event) => event.preventDefault(), { once: true }));
  await press(targetRow);
  await page.mouse.up();
  await page.waitForFunction((id) => document.querySelector(`#vt-boxpane > iframe[data-box="${id}"]`).dataset.frame === 'parked', target);
  out.prevented = await inspect();

  await press(targetRow);
  await page.evaluate((id) => { location.hash = `#/track/${id}`; }, files);
  out.superseded = await until(page, `/box/${files}/`, 'site of files_agent');
  out.superseded.state = await inspect();
  await moveTo(home);
  await page.mouse.up();

  await press(row(page, files));
  out.samePage = await inspect();
  await page.mouse.up();

  await targetRow.focus();
  await targetRow.press('Enter');
  out.keyboard = await until(page, dashboard, 'ready');
  const shownTab = await shown(page);
  out.keyboard.tab = shownTab?.url.hash;
  out.keyboard.retained = await shownTab?.frame.evaluate(() => window.__vtKeptTab);
  out.keyboard.address = address(page);

  await row(page, files).click();
  await until(page, `/box/${files}/`, 'site of files_agent');
  const layout = () => page.evaluate(() => {
    const sidebar = document.querySelector('aside.side').getBoundingClientRect();
    const main = document.querySelector('#vt-home > main').getBoundingClientRect();
    const pane = document.querySelector('#vt-boxpane').getBoundingClientRect();
    return { width: sidebar.width, main: main.left, pane: pane.left, stored: VT.S.sideW };
  });
  out.widthBeforeDrag = (await layout()).width;
  const handle = await page.getByTestId('vt-side-resize').boundingBox();
  await page.mouse.move(handle.x + handle.width / 2, handle.y + 110);
  await page.mouse.down();
  await page.mouse.move(handle.x + handle.width / 2 + 60, handle.y + 110, { steps: 4 });
  await page.mouse.up();
  out.widthAfterDrag = await layout();
  await page.evaluate(() => { window.__vtKeptShell = [document.querySelector('aside.side'), document.querySelector('#vt-home > main')]; });
  const length = await page.evaluate(() => history.length);
  await press(targetRow);
  out.beforeClick = await inspect();
  await page.mouse.up();
  out.mouse = await until(page, dashboard, 'ready');
  out.mouse.state = await inspect();
  out.mouse.tab = (await shown(page))?.url.hash;
  out.mouse.history = (await page.evaluate(() => history.length)) - length;
  out.mouse.shell = await page.evaluate(() => window.__vtKeptShell.map((node) => node.isConnected));
  out.mouse.layout = await layout();
  await page.evaluate(() => history.back());
  out.back = await until(page, `/box/${files}/`, 'site of files_agent');
  out.back.state = await inspect();
  await page.evaluate(() => history.forward());
  out.forward = await until(page, dashboard, 'ready');
  out.forward.tab = (await shown(page))?.url.hash;
  out.asked = [...asked];

  const newTab = page.context().waitForEvent('page');
  await row(page, files).click({ modifiers: ['Control'] });
  const alternate = await newTab;
  await alternate.waitForURL((url) => url.hash === '#/track/files_agent');
  out.modifier = { original: address(page), alternate: address(alternate) };
  await alternate.close();
  await page.reload();
  out.reload = await until(page, dashboard, 'ready');
  out.reload.layout = await layout();
} finally {
  await browser.close();
}
process.stdout.write(JSON.stringify(out));
"""

LIVE_SIDEBAR = COMMON + r"""
import { readFileSync, renameSync, writeFileSync } from 'node:fs';
const [file, treePath] = process.argv.slice(5);
const target = 'files_agent', other = 'dashfiles_agent';
const browser = await chromium.launch();
const out = {};
const replace = (path, value) => {
  writeFileSync(`${path}.tmp`, value);
  renameSync(`${path}.tmp`, path);
};
try {
  const page = await browser.newPage({ viewport: { width: 1400, height: 420 } });
  await page.goto(`${base}/#/track/${other}`);
  out.first = await until(page, `/box/${other}/dashboard/`, 'dashboard of dashfiles_agent');
  await row(page, target).click();
  out.cold = await until(page, `/box/${target}/`, 'site of files_agent');
  await row(page, other).click();
  out.other = await until(page, `/box/${other}/dashboard/`, 'dashboard of dashfiles_agent');
  await page.evaluate(() => { window.__previousMain = document.querySelector('#vt-home > main'); });
  await row(page, target).click();
  out.warm = await until(page, `/box/${target}/`, 'site of files_agent');
  out.before = await row(page, target).evaluate((link) => {
    link.focus({ preventScroll: true });
    const scroller = link.closest('.side-list');
    scroller.scrollTop = 40;
    window.__keptScroller = scroller;
    return { scroll: scroller.scrollTop, history: history.length,
      mounted: window.__previousMain === document.querySelector('#vt-home > main') };
  });

  const marker = 'Fixture site changed without a new sidebar row';
  replace(file, `<!doctype html><h1>Files Agent</h1><p>${marker}</p>\n`);
  out.live = await until(page, `/box/${target}/`, marker, 5000);
  out.after = await row(page, target).evaluate((link) => {
    const scroller = link.closest('.side-list');
    return { scroll: scroller.scrollTop, history: history.length, mounted: scroller === window.__keptScroller,
      selected: link.classList.contains('sel'), focused: document.activeElement === link };
  });

  const tree = JSON.parse(readFileSync(treePath, 'utf8'));
  const renamed = 'Files Agent With A New Name';
  tree.tracks.find((entry) => entry.id === target).label = renamed;
  replace(treePath, JSON.stringify(tree));
  await row(page, target).getByText(renamed, { exact: true }).waitFor({ timeout: 7000 });
  out.changed = await row(page, target).evaluate((link) => {
    const scroller = link.closest('.side-list');
    return { scroll: scroller.scrollTop, selected: link.classList.contains('sel') };
  });
} finally {
  await browser.close();
}
process.stdout.write(JSON.stringify(out));
"""

HOLD = COMMON + r"""
const browser = await chromium.launch();
const out = {};
try {
  const context = await browser.newContext({ viewport: { width: 1400, height: 900 } });
  // files_agent's page answers 1.5 s late: what does the pane show meanwhile?
  let slow = true;
  await context.route((u) => slow && u.pathname.startsWith('/box/files_agent/'), async (route) => { await sleep(1500); await route.continue(); });
  const page = await context.newPage();
  const pane = async () => { const r = await page.locator('[data-testid="vt-box-pane"]').boundingBox(); return { x: r.x, y: r.y + 4, width: r.width, height: r.height - 4 }; };
  const wait = () => page.evaluate(() => { const w = document.querySelector('[data-testid="vt-box-wait"]'); return w ? { shown: !w.hidden && getComputedStyle(w).display !== 'none', alone: w.classList.contains('alone'), text: w.innerText.trim() } : null; });
  // from a box: the last page stays exactly as it was until the new one has drawn
  await page.goto(`${base}/#/track/dashfiles_agent`);
  out.open = await until(page, '/box/dashfiles_agent/dashboard/', 'dashboard of dashfiles_agent');
  await sleep(500);
  const before = (await page.screenshot({ clip: await pane() })).toString('base64');
  await row(page, 'files_agent').click();
  out.held = [];
  for (const ms of [250, 800]) {
    await sleep(ms === 250 ? 250 : 550);
    out.held.push({ ms, same: (await page.screenshot({ clip: await pane() })).toString('base64') === before, wait: await wait(), address: address(page) });
  }
  out.after = await until(page, '/box/files_agent/', 'site of files_agent');
  out.afterWait = await wait();
  // from Home: no box to keep, so the pane says which box is opening, in the page's colours
  await page.goto(`${base}/#/`);
  await page.reload();
  await page.waitForSelector('[data-testid="vt-side-track"]');
  await sleep(500);
  await row(page, 'files_agent').click();
  await sleep(400);
  out.alone = await wait();
  out.aloneFrame = await shown(page);
  out.aloneFrame = out.aloneFrame && out.aloneFrame.url.pathname;
  out.alone2 = await until(page, '/box/files_agent/', 'site of files_agent');
  out.alone2.wait = await wait();
} finally {
  await browser.close();
}
process.stdout.write(JSON.stringify(out));
"""

CAP = COMMON + r"""
const ids = JSON.parse(process.argv[5]);
const memory = JSON.parse(process.argv[6]);
const browser = await chromium.launch();
const out = { opened: [] };
try {
  const page = await browser.newPage({ viewport: { width: 1400, height: 900 } });
  await page.addInitScript((memory) => Object.defineProperty(navigator, 'deviceMemory', { value: memory }), memory);
  const asked = [];
  page.on('request', (request) => asked.push(new URL(request.url()).pathname));
  await page.goto(`${base}/#/`);
  await page.waitForSelector('[data-testid="vt-side-track"]');
  async function open(id) {
    await row(page, id).click();
    return { id, ...(await until(page, `/box/${id}/`, `site of ${id}`)) };
  }
  if (memory === 8) {
    const working = ids.slice(0, 18);
    for (const id of working) out.opened.push(await open(id));
    asked.length = 0;
    for (const id of working) out.opened.push(await open(id));
    out.revisitRequests = asked.filter((path) => path.startsWith('/box/') || path === '/static/box-frame.html');
  }
  for (const id of ids) out.opened.push(await open(id));
  out.keep = await page.evaluate(() => window.VT.boxes.KEEP);
  out.frames = await page.evaluate(() => [...document.querySelectorAll('#vt-boxpane iframe')].map((f) => f.dataset.box));
} finally {
  await browser.close();
}
process.stdout.write(JSON.stringify(out));
"""


def run(script: str, server, package, *extra: str) -> dict:
    env = {**GIT_ENV, "HOME": str(package.parent)}
    out = subprocess.run(["node", "--input-type=module", "-e", script, str(STORYBOOK), f"http://127.0.0.1:{server.port}",
                          str(package), json.dumps(env), *extra], capture_output=True, text=True, timeout=240)
    if out.returncode != 0:
        raise AssertionError(out.stderr)
    return json.loads(out.stdout)


@unittest.skipUnless(playwright_ready(), "no Playwright with a browser in storybook/node_modules")
class KeptFrameTest(Served):
    def test_a_box_opened_again_is_shown_as_it_was_left(self) -> None:
        self.build()
        seen = run(KEPT, self.server, self.package)
        for step in ("open", "files", "revisit", "back", "forward", "liveOpened"):
            self.assertTrue(seen[step]["ok"], f"{step}: {seen[step]}")
        revisit = seen["revisit"]
        self.assertEqual(revisit["kept"], "served", f"the box's page was loaded anew, not kept: {revisit}")
        self.assertEqual(revisit["hash"], "#spec", "kept on the tab it was left on")
        self.assertEqual(revisit["asked"], 0, f"opening a kept box asks for nothing of its site: {revisit}")
        self.assertEqual(revisit["history"], 1, "the row's click is the one entry")
        self.assertEqual(revisit["address"], "#/track/served_agent")
        self.assertEqual((seen["back"]["kept"], seen["back"]["address"]), ("files", "#/track/files_agent"), seen["back"])
        self.assertEqual((seen["forward"]["kept"], seen["forward"]["address"]), ("served", "#/track/served_agent"),
                         seen["forward"])

    def test_a_kept_box_follows_a_new_commit_while_it_is_not_shown(self) -> None:
        self.build()
        seen = run(KEPT, self.server, self.package)
        live = seen["liveParked"]
        self.assertTrue(live["ok"], f"the parked frame did not reload on the new commit: {live}")
        self.assertEqual(live["shown"], "/box/files_agent/", "the box on screen stays on screen")
        self.assertEqual(live["history"], 0, "a live reload adds no history entry")
        self.assertEqual(live["hash"], "#spec", "the reload keeps the tab it was on")
        opened = seen["liveOpened"]
        self.assertTrue(opened["v"], f"opened again, the box shows the new commit: {opened}")
        self.assertEqual(opened["hash"], "#spec")

    def test_a_live_site_update_keeps_the_sidebar_after_a_ready_switch(self) -> None:
        extra = [make_box(self.root, f"extra_{number:02d}_agent", f"Extra {number:02d} Agent") for number in range(12)]
        add_to_tree(self.server, *extra)
        seen = run(LIVE_SIDEBAR, self.server, self.package, str(self.files / "site" / "index.html"),
                   str(tree_path(self.server.config.vt_home)))
        for step in ("first", "cold", "other", "warm", "live"):
            self.assertTrue(seen[step]["ok"], f"{step}: {seen[step]}")
        self.assertTrue(seen["before"]["mounted"], "the revisit must exercise the kept shell")
        self.assertEqual(seen["before"]["scroll"], 40)
        self.assertEqual(seen["after"], {"scroll": 40, "history": seen["before"]["history"], "mounted": True,
                                         "selected": True, "focused": True})
        self.assertEqual(seen["changed"], {"scroll": 40, "selected": True})


@unittest.skipUnless(playwright_ready(), "no Playwright with a browser in storybook/node_modules")
class PressTest(Served):
    def test_a_box_starts_loading_on_the_press_not_the_click(self) -> None:
        self.build()
        seen = run(PRESS, self.server, self.package)
        self.assertTrue(seen["open"]["ok"], seen["open"])
        pressed = seen["pressed"]
        self.assertGreater(pressed["asked"], 0, f"nothing of files_agent's site was asked for while the button was down: {pressed}")
        self.assertEqual(pressed["address"], "#/track/served_agent", "the press alone moves nothing on screen")
        self.assertTrue(seen["clicked"]["ok"], seen["clicked"])
        self.assertEqual(seen["clicked"]["address"], "#/track/files_agent")
        self.assertTrue(seen["menu"]["found"], "the row's ··· button was found")
        self.assertEqual(seen["menu"]["asked"], 0, "a press on a row's own ··· menu loads nothing")

    def test_a_ready_box_wakes_invisibly_and_canceled_presses_park_it(self) -> None:
        original = self.build()
        initial_build = original["site_build"]
        cache = box_sites.box_dir(box_sites.root(self.server.config.vt_home), self.package)
        staged = cache / ".tmp-wake-upgrade"
        upgraded = cache / f"{initial_build['built']}+999.0.0"
        shutil.copytree(cache / initial_build["cache_key"], staged)
        manifest = staged / "blackbox-build.json"
        payload = json.loads(manifest.read_bytes())
        payload["package"] = "blackbox-agent 999.0.0"
        manifest.write_text(json.dumps(payload), encoding="utf-8")
        index = staged / "dashboard" / "index.html"
        html = index.read_text(encoding="utf-8")
        index.write_text(html.replace("</body>", '<p id="wake-upgrade-marker">New builder</p></body>'), encoding="utf-8")
        seen = run(WAKE, self.server, self.package, str(staged), str(upgraded))
        for step in ("open", "files", "active", "superseded", "keyboard", "mouse", "back", "forward", "reload"):
            self.assertTrue(seen[step]["ok"], seen[step])
        self.assertEqual(seen["upgrade"], {"ok": True, "at": "/box/served_agent/dashboard/", "version": upgraded.name,
                                           "tab": "#spec", "history": 0, "sameHost": True})
        current = self.track("served_agent")
        self.assertEqual(current["site_build"]["built"], initial_build["built"])
        self.assertEqual(current["site_version"], upgraded.name)
        for step in ("press", "stillHeld"):
            state = seen[step]
            self.assertEqual(state["loading"], ["served_agent"], state)
            self.assertTrue(state["hidden"] and state["inert"], state)
            self.assertEqual(state["aria"], "true")
            self.assertEqual((state["shown"], state["hit"], state["address"]), (
                "dashfiles_agent", "dashfiles_agent", "#/track/dashfiles_agent"))
        for state in (seen["canceled"], seen["prevented"], seen["superseded"]["state"], seen["samePage"]):
            self.assertEqual(state["loading"], [], state)
            self.assertEqual(state["target"], "parked", state)
        self.assertEqual(seen["canceled"]["address"], "#/track/dashfiles_agent")
        self.assertEqual(seen["prevented"]["address"], "#/track/dashfiles_agent")
        self.assertEqual(seen["superseded"]["state"]["address"], "#/track/files_agent")
        self.assertEqual(seen["samePage"]["address"], "#/track/files_agent")
        self.assertTrue(seen["samePixels"], "waking or canceling must leave the visible pane pixel-stable")
        self.assertEqual(seen["keyboard"]["address"], "#/track/served_agent")
        self.assertEqual((seen["keyboard"]["tab"], seen["keyboard"]["retained"]), ("#spec", "spec"))
        self.assertEqual(seen["beforeClick"]["loading"], ["served_agent"])
        self.assertEqual(seen["beforeClick"]["shown"], "files_agent")
        self.assertEqual(seen["mouse"]["state"]["shown"], "served_agent")
        self.assertEqual(seen["mouse"]["state"]["loading"], [])
        self.assertEqual(seen["mouse"]["tab"], "#spec")
        self.assertEqual(seen["mouse"]["history"], 1)
        self.assertEqual(seen["mouse"]["shell"], [True, True], "a ready switch keeps the sidebar and main mounted")
        self.assertEqual(seen["back"]["state"]["target"], "parked", "a fast commit consumes its awake frame")
        self.assertEqual(seen["forward"]["tab"], "#spec")
        self.assertEqual(seen["modifier"], {"original": "#/track/served_agent", "alternate": "#/track/files_agent"})
        resized = seen["widthAfterDrag"]
        self.assertAlmostEqual(resized["width"], seen["widthBeforeDrag"] + 60, delta=1)
        self.assertEqual(resized["stored"], resized["width"])
        self.assertAlmostEqual(resized["main"], resized["pane"], delta=1)
        self.assertEqual(seen["mouse"]["layout"], resized)
        self.assertEqual(seen["reload"]["layout"], resized)
        self.assertEqual(seen["asked"], [], "waking a ready box must not reload it")


@unittest.skipUnless(playwright_ready(), "no Playwright with a browser in storybook/node_modules")
class NoBlankPaneTest(Served):
    def test_the_last_page_stays_until_the_new_one_has_drawn(self) -> None:
        seen = run(HOLD, self.server, self.package)
        self.assertTrue(seen["open"]["ok"], seen["open"])
        for held in seen["held"]:
            self.assertTrue(held["same"], f"the pane changed before the new box had drawn (white or half-drawn): {held}")
            self.assertTrue(held["wait"] and held["wait"]["shown"] and not held["wait"]["alone"],
                            f"the line over the kept page shows that a box is opening: {held}")
            self.assertEqual(held["address"], "#/track/files_agent", "the address and sidebar move at once")
        self.assertTrue(seen["after"]["ok"], seen["after"])
        self.assertFalse(seen["afterWait"]["shown"], "the line goes once the new box is on screen")

    def test_from_home_the_pane_says_which_box_is_opening(self) -> None:
        seen = run(HOLD, self.server, self.package)
        alone = seen["alone"]
        self.assertTrue(alone and alone["shown"] and alone["alone"], f"no quiet placeholder while it loads: {alone}")
        self.assertEqual(alone["text"], "Opening Files Agent…")
        self.assertIsNone(seen["aloneFrame"], "no half-drawn box page on screen meanwhile")
        self.assertTrue(seen["alone2"]["ok"], seen["alone2"])
        self.assertFalse(seen["alone2"]["wait"]["shown"])


@unittest.skipUnless(playwright_ready(), "no Playwright with a browser in storybook/node_modules")
class KeptFrameCapTest(Served):
    def assert_cache_behavior(self, count: int, memory: int) -> dict:
        extra = [make_box(self.root, f"extra_{n:02d}_agent", f"Extra {n:02d} Agent") for n in range(count)]
        add_to_tree(self.server, *extra)
        ids = [folder.name for folder in extra]
        seen = run(CAP, self.server, self.package, json.dumps(ids), json.dumps(memory))
        for step in seen["opened"]:
            self.assertTrue(step["ok"], step)
        keep = seen["keep"]
        self.assertIsInstance(keep, int)
        self.assertLess(keep, len(ids), "the test opens more boxes than are kept")
        self.assertEqual(sorted(seen["frames"]), sorted(ids[-keep:]), f"the {keep} most recently opened are kept")
        return seen

    def test_a_desktop_working_set_reopens_without_loading_and_stays_bounded(self) -> None:
        seen = self.assert_cache_behavior(26, 8)
        self.assertEqual(seen["revisitRequests"], [], "opening a working set again asks for none of its sites")

    def test_a_low_memory_device_keeps_a_smaller_cache(self) -> None:
        seen = self.assert_cache_behavior(10, 4)
        self.assertEqual(seen["keep"], 8)


if __name__ == "__main__":
    unittest.main()
