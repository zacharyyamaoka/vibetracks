// Captures a track's earlier chats on the real Vibe Tracks owner page, for reports/track-prior-context-2026-11-29.html
// (docs/build_track_prior_context_report_2026_11_29.py).
//   node docs/capture_track_prior_context_2026_11_29.mjs <vt serve url, e.g. http://127.0.0.1:4391/> <track id> <out dir>
// Opens #/track/<id> (the track as Zach opens it), finds the Overview's "Session transcripts" in the box frame, reads
// the prior-context line, opens the first chat in the stock reader and measures where each part sits.
import { createRequire } from 'node:module';
// WHY the override: a worktree has no storybook/node_modules; point it at the main checkout's (STORYBOOK=<dir>).
const require = createRequire(process.env.STORYBOOK ? `${process.env.STORYBOOK}/package.json`
  : new URL('../storybook/package.json', import.meta.url));
const { chromium } = require('playwright');

const [base, track, out] = process.argv.slice(2);
const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 1600, height: 1000 }, colorScheme: 'light',
  recordVideo: { dir: out, size: { width: 1600, height: 1000 } } });
const page = await ctx.newPage();
const pause = (ms) => page.waitForTimeout(ms);
await page.goto(new URL(`#/track/${encodeURIComponent(track)}`, base).href);
// The box page is two frames down (static/box-frame.html hosts /box/<id>/dashboard/).
let frame;
for (let i = 0; i < 120 && !frame; i++) {
  frame = page.frames().find((f) => f.url().includes(`/box/${track}/dashboard/`));
  if (!frame) await pause(500);
}
await frame.waitForSelector('bb-transcripts:not([hidden]) data-views', { timeout: 90000 });
await pause(1500);
await page.screenshot({ path: `${out}/0-track-opens.png` });
const section = frame.locator('bb-transcripts');
await section.scrollIntoViewIfNeeded();
await pause(1200);
await page.screenshot({ path: `${out}/1-overview-earlier-chats.png` });
const lead = await frame.locator('bb-transcripts .bb-transcripts-lead').innerText();
const box = await section.boundingBox();
const rows = await frame.locator('bb-transcripts data-views tbody tr').count();
await frame.locator('bb-transcripts data-views tbody tr').first().click();
await frame.waitForSelector('bb-transcripts .dv-peek .bb-transcript-tools a', { timeout: 30000 });
await frame.waitForFunction(() => (document.querySelector('bb-transcripts .dv-peek')?.innerText || '').includes('Zach'), null, { timeout: 30000 });
await pause(1500);
await page.screenshot({ path: `${out}/2-transcript-open.png` });
const peek = await frame.evaluate(() => {
  const p = document.querySelector('bb-transcripts .dv-peek');
  const r = p.getBoundingClientRect();
  const days = [...p.querySelectorAll('.bb-transcript-tools select option')].map((o) => o.textContent);
  return { w: Math.round(r.width), h: Math.round(r.height), days, text: p.innerText.slice(0, 400) };
});
// ⤢ reads it full screen (data-ui's own control); Esc steps back
await frame.locator('bb-transcripts [data-page-full]').click();
await pause(1500);
await frame.evaluate(() => { const b = document.querySelector('bb-transcripts .dv-peek .md-properties-block, bb-transcripts .dv-peek [class*="properties"]'); if (b) b.scrollIntoView(false); });
await page.mouse.wheel(0, 500);
await pause(1000);
await page.screenshot({ path: `${out}/2b-transcript-full.png` });
await page.keyboard.press('Escape');
await pause(800);
const select = frame.locator('bb-transcripts .dv-peek .bb-transcript-tools select');
if (await select.count()) {
  await select.selectOption({ index: 1 });
  await pause(1500);
  await page.screenshot({ path: `${out}/3-second-day.png` });
}
await ctx.close();
await browser.close();
console.log(JSON.stringify({ lead, rows, section: box && { y: Math.round(box.y), h: Math.round(box.height) }, peek }, null, 1));
