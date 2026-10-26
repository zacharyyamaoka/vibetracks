// The home's real files, unchanged, in index.html's order. app.js (the boot and the 10 s poll) is left out on
// purpose: lib/home.js mounts pages per story instead.
// WHY side-effect imports work: every home file is a 'use strict' IIFE that publishes only through window.VT, so an
// ES-module import runs it exactly as index.html's classic <script> does. Keep that shape: a top-level declaration
// meant as a global would work on the page and break here (or the other way round). A story file may side-effect
// import a newer home file itself (`import '@home/x.js'`) before preview.js learns about it; nothing here assumes the
// list below is complete.
import '@home/tokens.css';
import '@home/home.css';
import '@home/pages.css';
import '@home/views.css';
import '@home/core.js';
import '@home/bundle.js';
import '@home/rename.js';
import '@home/sidebar.js';
import '@home/sync.js';
import '@home/views.js';
import '@home/review.js';
import '@home/project.js';
import '@home/track.js';
// The shared viz parts (not loaded by the home yet): the map engine's CSS, the viz tokens and styles, <vt-map>.
import 'maplibre-gl/dist/maplibre-gl.css';
import '@home/viz.css';
import '@home/vt-map.js';
import '@home/kpi-panel.js';
// WHY the worker URL is set here: MapLibre derives its worker from its own file's URL, which a bundler renames.
// The vanilla home (vendored files side by side) needs no such line.
import { setWorkerUrl } from 'maplibre-gl';
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url';
import React from 'react';
import { DocsContainer } from '@storybook/addon-docs/blocks';
import { UPDATE_GLOBALS, GLOBALS_UPDATED, SET_GLOBALS } from 'storybook/internal/core-events';
import './preview.css';
import { releaseClock, fixClock, fixtureSet, useFixture } from '../lib/home.js';
import { themeFor } from './theme.js';

setWorkerUrl(workerUrl);
// Every story starts over the committed owner bundle (PEP 0011), so a part that asks the page's data layer what the
// bundle allows (VT.B.can: the panel's Stop, the rename affordance) reads the owner's capabilities; page stories mount
// their own set over it.
useFixture(fixtureSet({ data: 'synthetic' }));
releaseClock();

/** The Theme toolbar drives html[data-theme] exactly as the home's own Settings › Theme does: 'system' removes the
 *  attribute, so tokens.css's prefers-color-scheme branch decides. */
function applyTheme(value) {
  const html = document.documentElement;
  if (value === 'light' || value === 'dark') html.dataset.theme = value;
  else delete html.dataset.theme;
}

/** Docs pages (Foundations and every component's Docs tab) in the same theme as the canvas, live. */
function ThemedDocs(props) {
  const { context } = props;
  const initial = () => { try { return context.store.userGlobals.get().theme; } catch (e) { return undefined; } };
  const [theme, setTheme] = React.useState(initial() || 'dark');
  React.useEffect(() => {
    const on = (payload) => { if (payload && payload.globals && payload.globals.theme) setTheme(payload.globals.theme); };
    const events = [UPDATE_GLOBALS, GLOBALS_UPDATED, SET_GLOBALS];
    events.forEach((e) => context.channel.on(e, on));
    return () => events.forEach((e) => context.channel.off(e, on));
  }, [context]);
  applyTheme(theme);
  return React.createElement(DocsContainer, Object.assign({}, props, { theme: themeFor(theme) }));
}

// The three widths every story is checked at: a phone, a tablet, Zach's desktop.
const VIEWPORTS = {
  phone: { name: 'Phone · 390', styles: { width: '390px', height: '844px' }, type: 'mobile' },
  tablet: { name: 'Tablet · 768', styles: { width: '768px', height: '1024px' }, type: 'tablet' },
  desktop: { name: 'Desktop · 1440', styles: { width: '1440px', height: '900px' }, type: 'desktop' },
};

export default {
  parameters: {
    layout: 'fullscreen',
    // Accessibility is a gate, not a report: axe violations fail `npm test`. A story may say 'todo' only with a reason.
    a11y: { test: 'error' },
    backgrounds: { disable: true },
    viewport: { options: VIEWPORTS },
    controls: { expanded: true, sort: 'requiredFirst' },
    docs: { container: ThemedDocs, toc: { headingSelector: 'h2, h3', title: 'On this page' } },
    options: {
      storySort: {
        order: [
          'Foundations', ['Introduction', 'Color', 'Typography', 'Spacing and radius', 'Elevation and motion', 'Status language', 'Data and fixtures', 'Writing a story'],
          'Components', 'Patterns', 'Pages', ['Home', 'Track', 'Project', 'Review'],
        ],
      },
    },
  },
  globalTypes: {
    theme: {
      description: 'Theme: html[data-theme], as the home\'s own Settings › Theme (system follows the OS)',
      toolbar: { title: 'Theme', icon: 'contrast', items: [{ value: 'system', title: 'System' }, { value: 'light', title: 'Light' }, { value: 'dark', title: 'Dark' }], dynamicTitle: true },
    },
    data: {
      description: 'Fixture set: real (captured read-only from Stable, local only; synthetic when this machine has none) or synthetic (committed)',
      toolbar: { title: 'Data', icon: 'database', items: [{ value: 'synthetic', title: 'Synthetic data' }, { value: 'real', title: 'Real capture' }], dynamicTitle: true },
    },
  },
  initialGlobals: { theme: 'dark', data: 'real' },
  decorators: [
    (story, ctx) => {
      applyTheme(ctx.globals.theme || 'dark');
      if (ctx.parameters.clock) fixClock(ctx.parameters.clock);
      else if (!ctx.parameters.home) releaseClock();
      return story();
    },
  ],
};
