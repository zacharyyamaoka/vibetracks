// The manager (sidebar, toolbar, panels): branded "Vibe Tracks", in the home's dark or light colours. The chrome
// follows the Theme toolbar, so system / light / dark switch the whole window, not only the canvas.
import { addons } from 'storybook/manager-api';
import { GLOBALS_UPDATED, SET_GLOBALS } from 'storybook/internal/core-events';
import { themeFor } from './theme.js';

addons.setConfig({
  theme: themeFor('dark'),
  panelPosition: 'bottom',
  sidebar: { showRoots: true },
  // Accessibility and controls are the panels a reviewer needs; the rest stay one click away.
  selectedPanel: 'storybook/controls/panel',
});

addons.register('vibetracks/theme', (api) => {
  let last = null;
  const apply = (globals) => {
    const value = (globals && globals.theme) || 'dark';
    if (value === last) return;
    last = value;
    api.setOptions({ theme: themeFor(value) });
  };
  api.on(SET_GLOBALS, ({ globals }) => apply(globals));
  api.on(GLOBALS_UPDATED, ({ globals }) => apply(globals));
  // 'system' re-reads the OS when it changes, like the home
  if (typeof matchMedia === 'function') {
    matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => {
      if (last === 'system') { last = null; apply({ theme: 'system' }); }
    });
  }
});
