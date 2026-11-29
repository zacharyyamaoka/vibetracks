// Captures the Analysis tab's full-screen reading (⤢) from a real built box site, for
// reports/fullscreen-read-2026-11-29.html (docs/build_fullscreen_read_report_2026_11_29.py).
//   node docs/capture_fullscreen_read_2026_11_29.mjs <site url, e.g. http://127.0.0.1:4392/v30/> <out dir>
// WHY the Markdown note for the stills: the HTML report is a sandboxed iframe, which headless screenshots paint
// (unlike the desktop pane), but the note is the case Zach screenshotted.
import { createRequire } from 'node:module';
const require = createRequire(new URL('../storybook/package.json', import.meta.url));
const { chromium } = require('playwright');

const [site, out] = process.argv.slice(2);
const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 1600, height: 1000 }, colorScheme: 'dark',
  recordVideo: { dir: out, size: { width: 1600, height: 1000 } } });
const page = await ctx.newPage();
const pause = (ms) => page.waitForTimeout(ms);
await page.goto(new URL('dashboard/#analysis', site).href);
await page.waitForSelector('data-views .dv-cards-card');
await pause(800);
await page.locator('data-views .dv-cards-card', { hasText: 'New Track Report' }).first().click();
await page.waitForSelector('.dv-peek [data-page-full]');
await pause(1200);
await page.screenshot({ path: `${out}/1-side-panel-report.png` });
await page.locator('[data-page-full]').click();
await pause(1500);
await page.screenshot({ path: `${out}/2-full-report.png` });
const frame = await page.locator('.dv-peek iframe').boundingBox();
await page.getByRole('button', { name: 'Show Markdown' }).click();
await pause(1500);
await page.screenshot({ path: `${out}/3-full-note.png` });
const note = await page.evaluate(() => { const r = document.querySelector('.dv-peek').getBoundingClientRect(); return { w: r.width, h: r.height }; });
await page.mouse.wheel(0, 700);
await pause(1200);
await page.keyboard.press('Escape');
await pause(1200);
await page.screenshot({ path: `${out}/4-esc-back-to-panel.png` });
const back = await page.evaluate(() => ({ full: document.querySelector('data-views').classList.contains('dv-page-full'), open: !document.querySelector('.dv-peek').hidden, w: document.querySelector('.dv-peek').getBoundingClientRect().width }));
await page.keyboard.press('Escape');
await pause(800);
const closed = await page.evaluate(() => document.querySelector('.dv-peek').hidden);
await ctx.close();
await browser.close();
console.log(JSON.stringify({ frame, note, back, closed }));
