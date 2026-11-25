"""A row menu that opens under a resting pointer opens no submenu until the pointer moves (PEP 0027 §2).

WHY (2026-11-25): near the bottom of the window the row menu is placed up (it is kept on screen), so it can open on top
of the ··· button the pointer just clicked. The browser then reports the item under the still pointer as hovered, and
the menu's first item, Open in, opened its submenu by itself: the menu Zach clicked showed "Browser tab, Cursor" beside
it, and a letter typed next (Z for Pause) went to the wrong menu. It showed once the search row pushed the tracks down a
row (vibetracks_agent ruler v3, S2.3 "Z pauses the track": "no Pause item on the active track …: Browser tab, Cursor").
Claude's menus (Radix) open a submenu on the pointer's movement over its item, not on the item appearing under it.

What must hold, in a browser (Playwright from storybook/node_modules, skipped where it is not installed):
- the menu opened over the resting pointer shows no submenu while the pointer stays still;
- moving the pointer onto Open in still opens its submenu (hovering works as before).
"""

from __future__ import annotations

import unittest

from .test_box_dashboard_first import Served, playwright_ready
from .test_box_frames_kept import COMMON, run

MENU = COMMON + r"""
const browser = await chromium.launch();
const out = {};
try {
  // the window sized from where the row's ··· button is, so the menu (kept on screen: placed up to 400 px above the
  // bottom) opens with its first item, Open in, right under the pointer that clicked ···
  const page = await browser.newPage({ viewport: { width: 1200, height: 900 } });
  await page.goto(base + '/');
  await row(page, 'readme_agent').waitFor({ timeout: 20000 });
  await row(page, 'readme_agent').hover();
  let more = row(page, 'readme_agent').locator('[data-act="rowmenu"]').first();
  let b = await more.boundingBox();
  await page.setViewportSize({ width: 1200, height: Math.round(b.y + b.height / 2 + 400 - 14) });
  await sleep(300);
  await row(page, 'readme_agent').hover();
  more = row(page, 'readme_agent').locator('[data-act="rowmenu"]').first();
  b = await more.boundingBox();
  const at = { x: b.x + b.width / 2, y: b.y + b.height / 2 };
  await page.mouse.click(at.x, at.y);
  await page.locator('[data-testid="vt-side-rowmenu"]').first().waitFor({ timeout: 5000 });
  await sleep(500);
  const still = await page.evaluate(({ x, y }) => {
    const el = document.elementFromPoint(x, y);
    const sub = document.querySelector('[data-testid="vt-box-openin"]');
    return {
      underPointer: el ? (el.closest('[data-testid="vt-side-rowmenu"] .mi') || {}).textContent || null : null,
      submenu: !!(sub && sub.getBoundingClientRect().width > 0),
    };
  }, at);
  out.still = still;
  // now move onto Open in, as a person does: its submenu opens
  const openIn = page.locator('[data-testid="vt-side-rowmenu"] .mi', { hasText: 'Open in' }).first();
  const o = await openIn.boundingBox();
  await page.mouse.move(o.x + 10, o.y + o.height / 2, { steps: 4 });
  await sleep(300);
  out.moved = await page.evaluate(() => { const s = document.querySelector('[data-testid="vt-box-openin"]'); return !!(s && s.getBoundingClientRect().width > 0); });
} finally {
  await browser.close();
}
process.stdout.write(JSON.stringify(out));
"""


@unittest.skipUnless(playwright_ready(), "no Playwright with a browser in storybook/node_modules")
class RestingPointerTest(Served):
    def test_a_menu_opened_over_the_still_pointer_opens_no_submenu_until_it_moves(self) -> None:
        seen = run(MENU, self.server, self.package)
        still = seen["still"]
        self.assertIn("Open in", still["underPointer"] or "", f"the scene did not happen: Open in is not under the pointer {still}")
        self.assertFalse(still["submenu"], f"a submenu opened with the pointer still, over {still['underPointer']!r}")
        self.assertTrue(seen["moved"], "moving onto Open in no longer opens its submenu")


if __name__ == "__main__":
    unittest.main()
