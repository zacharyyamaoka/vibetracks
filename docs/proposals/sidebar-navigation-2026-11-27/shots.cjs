#!/usr/bin/env node
/* Renders every walkthrough snapshot of the round's spec to PNG (headless Chrome), so the pictures are looked at
   before the gallery is handed over.  node shots.cjs <spec.json> <out dir> */
'use strict';
const fs = require('fs'), path = require('path');
const { chromium } = require('/home/bam/vibetracks/storybook/node_modules/playwright');
(async () => {
  const [specPath, out] = process.argv.slice(2);
  const spec = JSON.parse(fs.readFileSync(specPath, 'utf8'));
  fs.mkdirSync(out, { recursive: true });
  const browser = await chromium.launch({ executablePath: '/usr/bin/google-chrome', headless: true });
  const page = await browser.newPage({ viewport: { width: 1220, height: 760 }, deviceScaleFactor: 1 });
  const errors = [];
  page.on('pageerror', (e) => errors.push(String(e)));
  for (const v of spec.variants) {
    for (const st of v.story.steps) {
      await page.setContent(`<body style="margin:0;background:#111"><div class="prototype" data-story-state="${st.state}">${v.preview}</div></body>`);
      const tgt = await page.evaluate((sel) => { const t = document.querySelector(sel); if (!t) return null; t.classList.add('story-target'); const r = t.getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height }; }, st.target);
      await page.screenshot({ path: path.join(out, `${v.id}-${st.state}.png`), clip: { x: 0, y: 0, width: 1200, height: 740 } });
      console.log(v.id, st.state, st.label, 'target', tgt ? `${Math.round(tgt.x)},${Math.round(tgt.y)} ${Math.round(tgt.w)}x${Math.round(tgt.h)}` : 'MISSING');
    }
  }
  await browser.close();
  if (errors.length) { console.log('page errors', errors); process.exit(1); }
})();
