// `npm test`: every story renders in headless Chromium, every play function runs, and axe runs at 'error'.
// The browser is Playwright's cached chromium (PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 at install).
import { defineConfig } from 'vitest/config';
import { storybookTest } from '@storybook/addon-vitest/vitest-plugin';
import { playwright } from '@vitest/browser-playwright';

// WHY a name per project: two projects with one unnamed instance of the same browser collide on "storybook (chromium)".
const browser = (name) => ({ enabled: true, headless: true, provider: playwright(), instances: [{ browser: 'chromium', name, viewport: { width: 1280, height: 800 } }] });

export default defineConfig({
  test: {
    projects: [{
      extends: true,
      plugins: [storybookTest({ configDir: '.storybook', tags: { include: ['test'], exclude: ['serial'] } })],
      test: { name: 'storybook', testTimeout: 30000, browser: browser('storybook') },
    }, {
      // WHY a second project, run after the first and one file at a time: MapRealInput's plays drive Chromium's own
      // mouse over CDP, and on a Mac the full parallel run starved "Period slider · a 20-step real drag follows the
      // pointer" past its 30 s (it passes alone and with --no-file-parallelism; Mac tester, 2026-10-25). The stories
      // that need this carry the 'serial' tag; the timeout stays at 30 s.
      extends: true,
      plugins: [storybookTest({ configDir: '.storybook', tags: { include: ['serial'] } })],
      test: { name: 'storybook-serial', testTimeout: 30000, fileParallelism: false, sequence: { groupOrder: 2 }, browser: browser('storybook-serial') },
    }],
  },
});
