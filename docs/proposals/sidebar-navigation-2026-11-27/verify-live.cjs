#!/usr/bin/env node
/* Drives the live prototype of every mode with real clicks and keys (headless Chrome) and measures what moved.
   node verify-live.cjs <nav-proto.html>   — exit 1 on any failed check or page error. */
'use strict';
const { chromium } = require('/home/bam/vibetracks/storybook/node_modules/playwright');
const BI = 'backlash_identification_agent', GR = 'grasp_agent';
(async () => {
  const file = 'file://' + require('path').resolve(process.argv[2]);
  const browser = await chromium.launch({ executablePath: '/usr/bin/google-chrome', headless: true });
  const fails = [], log = (ok, mode, what, detail) => { console.log(`${ok ? 'PASS' : 'FAIL'} ${mode.padEnd(6)} ${what}${detail ? ' · ' + detail : ''}`); if (!ok) fails.push(`${mode}: ${what}`); };
  for (const mode of ['focus', 'filter', 'hoist', 'recent', 'path']) {
    const page = await browser.newPage({ viewport: { width: 1220, height: 760 } });
    const errs = []; page.on('pageerror', (e) => errs.push(String(e)));
    await page.goto(`${file}?v=${mode}`);
    const route = () => page.evaluate(() => window.proto.state.route);
    // a row is "in view" when its rect sits inside the sidebar list's rect
    const inView = (sel) => page.evaluate((sel) => { const el = document.querySelector(sel), l = document.querySelector('[data-list]'); if (!el) return null; const a = el.getBoundingClientRect(), b = l.getBoundingClientRect(); return a.top >= b.top - 0.5 && a.bottom <= b.bottom + 0.5; }, sel);
    const yOf = (sel) => page.evaluate((sel) => { const el = document.querySelector(sel); return el ? Math.round(el.getBoundingClientRect().top) : null; }, sel);
    const treeRows = () => page.evaluate(() => document.querySelectorAll('[data-list] .row:not(.flat)').length);
    const tree = (id) => `[data-list] .row:not(.flat)[data-id="${id}"]`;
    const search = async (q) => { await page.keyboard.press('Control+k'); await page.keyboard.type(q); await page.keyboard.press('Enter'); };

    if (mode !== 'filter') {
      await search('backlash ident');
      log(await route() === BI, mode, 'Ctrl+K · type · Enter opens Backlash Identification');
      if (mode === 'recent') log(await page.evaluate(() => document.querySelector('[data-list] .row.flat').dataset.id) === BI, mode, 'it leads Recent');
      else log(await inView(tree(BI)), mode, 'its sidebar row is in view after the open (the reveal)');
    }
    if (mode === 'focus') {
      log(await treeRows() === 38, mode, 'arriving from search folds the other branches', `${await treeRows()} rows of 71`);
      const y0 = await yOf(tree(GR));
      await page.click(`${tree(GR)} .t`);
      log(await route() === GR && await yOf(tree(GR)) === y0, mode, 'a sidebar click opens Grasp and nothing moves under the pointer', `y ${y0} → ${await yOf(tree(GR))}`);
      await page.click('[data-focus-toggle]');
      log(await page.evaluate(() => !window.proto.state.focusOn), mode, '◎ turns Auto-focus off');
    }
    if (mode === 'filter') {
      await page.keyboard.press('/'); await page.keyboard.type('grasp');
      log(await treeRows() === 3, mode, '/ and typing narrows the tree in place', `${await treeRows()} rows`);
      await page.keyboard.press('Enter');
      log(await route() === GR, mode, 'Enter opens the match');
      await page.focus('input[data-filter]'); await page.keyboard.press('Escape');
      log(await treeRows() === 71 && await inView(tree(GR)), mode, 'Esc brings the whole tree back, revealed at Grasp', `${await treeRows()} rows`);
    }
    if (mode === 'hoist') {
      await page.hover(tree('pick_and_place_pipeline_agent'));
      await page.click(`${tree('pick_and_place_pipeline_agent')} [data-hoist]`);
      log(await treeRows() === 9, mode, '⤢ zooms the sidebar into Pick and Place', `${await treeRows()} rows`);
      await page.click(`${tree(GR)} .t`);
      log(await route() === GR, mode, 'a click inside the zoom opens Grasp');
      await page.click('[data-up]');
      log(await page.evaluate(() => window.proto.state.hoist) === 'bam_robotics_agent', mode, '‹ goes up one level to BAM Robotics Agent');
      await search('like keras');
      log(await page.evaluate(() => window.proto.state.hoist) === 'robot_sdk_agent' && await inView(tree('like_keras_agent')), mode, 'search outside the zoom moves it to the track’s top-level agent');
    }
    if (mode === 'recent') {
      await search('grasp');
      const order0 = await page.evaluate(() => [...document.querySelectorAll('[data-list] .row.flat')].slice(0, 5).map((r) => r.dataset.id).join());
      const sel = `[data-list] .row.flat[data-id="${BI}"]`, y0 = await yOf(sel);
      await page.click(`${sel} .t`);
      const order1 = await page.evaluate(() => [...document.querySelectorAll('[data-list] .row.flat')].slice(0, 5).map((r) => r.dataset.id).join());
      log(await route() === BI && order0 === order1 && await yOf(sel) === y0, mode, 'a Recent click opens it and the shelf keeps its order and place');
    }
    if (mode === 'path') {
      await page.click('[data-menu="2"]');
      const n = await page.evaluate(() => document.querySelectorAll('.menu .mi').length);
      log(n === 6, mode, '▾ beside Trajectory Tracking lists its 6 siblings', `${n}`);
      await page.click(`.menu [data-id="m:${GR}"]`);
      log(await route() === GR, mode, 'a sibling in the menu opens it');
      await page.keyboard.press('Alt+ArrowLeft');
      log(await route() === BI, mode, 'Alt+← goes back');
      log(await inView(tree(BI)), mode, 'the sidebar follows (the reveal)');
    }
    log(!errs.length, mode, 'no page errors', errs.join(' | '));
    await page.close();
  }
  await browser.close();
  console.log(fails.length ? `\n${fails.length} FAILED` : '\nall checks passed');
  process.exit(fails.length ? 1 : 0);
})();
