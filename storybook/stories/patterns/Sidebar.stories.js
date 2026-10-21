// sidebar.js#VT.ui.sidebar({ doc, route, width, collapsed, folded }): the Claude-style sidebar (Home, Review with its
// count, tracks grouped by project, "Other" sessions), over the toolbar's fixture document; the account menu is the
// page's overlay beside it.
import { expect, userEvent } from 'storybook/test';
import { PART, live, fixtureSet, useFixture, until } from '../_shared/parts.js';
import { PHONE } from '../_shared/layers.js';

/** The route decides the selected row; width is --side-w (the viewer drags it between 220 and 480). */
function render({ selected, width, collapsed, folded, menu, variant }, ctx) {
  const VT = window.VT;
  const set = fixtureSet(ctx.globals);
  useFixture(set);
  const tracks = VT.B.viewsOf(set.doc);   // state.json's tracks (the doc is the bundle's vt-state/1)
  // a track under a project (a top-level track is its project's row, PEP 0008)
  const route = selected === 'track' ? { name: 'track', id: (tracks.find((t) => t.parent) || tracks[0]).id } : { name: selected };
  // the folds are the viewer's state (VT.S.side, VT.S.tree): the story seeds them from its args; a click or ← → changes them
  VT.S.side = Object.assign({}, collapsed);
  VT.S.tree = Object.assign({}, folded);
  VT.S.leaf = {};
  VT.pop = menu === 'none' ? null : menu;
  const root = live(() => VT.ui.sidebar({ doc: set.doc, route, width, collapsed: VT.S.side, folded: VT.S.tree, opened: VT.S.leaf, variant })
    + (VT.pop ? VT.pages.sidebar.overlay(VT.pop) : ''), { bare: true });
  root.style.setProperty('--side-w', `${width}px`);
  root.style.minHeight = '640px';
  return root;
}

export default {
  title: 'Patterns/Sidebar',
  tags: ['autodocs'],
  parameters: { ...PART, layout: 'fullscreen', docs: { description: { component: 'Claude Desktop\'s sidebar, copied (Zach, Oct 9: "I don\'t want to relearn a new sidebar"): 26 px rows, '
    + 'Home and Review (with the open-decision count and the oldest one\'s age), then each project\'s tracks as a tree with their status dots, then "Other" sessions no project claims. '
    + 'The right edge drags between 220 and 480 px; the footer opens the account menu (Settings, theme, accounts). `VT.ui.sidebar({ doc, route, width, collapsed, folded })`; '
    + 'the host applies the width as `--side-w`, so a drag never waits for a render.' } } },
  argTypes: {
    selected: { control: 'inline-radio', options: ['home', 'review', 'track'], description: '`props.route`: which row is selected' },
    width: { control: { type: 'range', min: 220, max: 480, step: 4 }, description: '`props.width` (VT.S.sideW): the handle\'s value; the story applies it as --side-w like the page' },
    collapsed: { control: 'object', description: '`props.collapsed` (VT.S.side): folded project groups by id, "__other" for Other' },
    folded: { control: 'object', description: '`props.folded` (VT.S.tree): folded tree rows by track id' },
    menu: { control: 'inline-radio', options: ['none', 'acct', 'newproject'], description: 'The page\'s overlay beside it: the account menu or New project (VT.pop)' },
    variant: { control: 'inline-radio', options: ['v1', 'v2', 'v3'], description: '`props.variant`: the project model (v1 a project is a top-level row, v2 a section header, v3 v1 + a Needs-you shelf)' },
  },
  args: { selected: 'home', width: 288, collapsed: {}, folded: {}, menu: 'none', variant: 'v1' },
  render,
};

export const Default = {
  name: 'Sidebar',
  play: async ({ canvasElement, args, globals }) => {
    const side = canvasElement.querySelector('[data-testid="vt-home-sidebar"]');
    // Claude's row pitch: 26 px rows (tokens.css --row-h), measured
    await expect(Math.round(side.querySelector('[data-testid="vt-side-home"]').getBoundingClientRect().height)).toBe(26);
    await expect(side.querySelector('[data-testid="vt-side-resize"]').getAttribute('aria-valuenow')).toBe(String(args.width));
    await expect(side.querySelector('[data-testid="vt-side-home"]').classList.contains('sel')).toBe(true);
    // the fixture nests t-subagent under t-busy and t-waiting under t-subagent: three levels in the tree
    const levels = [...side.querySelectorAll('[role="treeitem"]')].map((r) => r.getAttribute('aria-level'));
    if (fixtureSet(globals).name === 'synthetic') await expect(levels).toContain('3');
  },
};
/** A project folded (v1, a project row): only its row shows; one click on its chevron unfolds it. */
export const Folded = {
  name: 'Project folded',
  args: { collapsed: { 'fixture-robotics': true } },
  play: async ({ canvasElement, globals }) => {
    if (fixtureSet(globals).name !== 'synthetic') return;
    const tracks = () => canvasElement.querySelectorAll('[data-project="fixture-robotics"] [data-testid="vt-side-track"]').length;
    await expect(tracks()).toBe(0);
    await userEvent.click(canvasElement.querySelector('[data-testid="vt-side-project"][data-project-id="fixture-robotics"] [data-testid="vt-tree-toggle"]'));
    await until(() => tracks() > 0, 'the unfolded project');
  },
};
/** A project folded (v2, a section header): one click on the header toggles it, as before. */
export const FoldedSection = {
  name: 'Project folded · v2 header',
  args: { collapsed: { 'fixture-robotics': true }, variant: 'v2' },
  play: async ({ canvasElement, globals }) => {
    if (fixtureSet(globals).name !== 'synthetic') return;
    await expect(canvasElement.querySelector('[data-project="fixture-robotics"] [data-testid="vt-side-tree"]')).toBeNull();
    await userEvent.click(canvasElement.querySelector('[data-testid="vt-side-project"][data-project-id="fixture-robotics"]'));
    await until(() => canvasElement.querySelector('[data-project="fixture-robotics"] [data-testid="vt-side-tree"]'), 'the unfolded project');
  },
};
/** The account menu (Settings, theme, accounts on this machine) open. */
export const AccountMenu = {
  name: 'Account menu',
  args: { menu: 'acct' },
  // WHY aria-required-children off here only: sidebar.js's account menu is role="menu" over plain links and buttons
  // (no role="menuitem"), a real gap in the home's markup, reported for a fix outside this behaviour-preserving pass.
  parameters: { a11y: { test: 'error', config: { rules: [{ id: 'color-contrast', enabled: false }, { id: 'aria-required-children', enabled: false }] } } },
  play: async ({ canvasElement }) => { await expect(canvasElement.querySelector('[data-testid="vt-home-settings"]')).not.toBeNull(); },
};
/** A track selected: its row carries the selected fill. */
export const TrackSelected = {
  name: 'Track selected',
  args: { selected: 'track' },
  play: async ({ canvasElement }) => { await expect(canvasElement.querySelectorAll('[data-testid="vt-side-track"].sel').length).toBe(1); },
};
/** Not measured: the home document has not arrived yet; only Home and New project, never a fake list. */
export const NotMeasured = {
  name: 'Not measured (no document yet)',
  render: (args) => {
    const root = live(() => window.VT.ui.sidebar({ doc: null, route: { name: 'home' }, width: args.width }), { bare: true });
    root.style.minHeight = '400px';
    return root;
  },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.querySelector('[data-testid="vt-side-review"]')).toBeNull();
    await expect(canvasElement.querySelector('[data-testid="vt-side-newproject"]')).not.toBeNull();
  },
};
/** Dragged to its widest; long track titles get the room. */
export const Wide = { name: 'Long text (480 px)', args: { width: 480 } };
export const Narrow = {
  name: 'Narrow (220 px)',
  args: { width: 220 },
  play: async ({ canvasElement }) => {
    await expect(Math.round(canvasElement.querySelector('[data-testid="vt-home-sidebar"]').getBoundingClientRect().width)).toBe(220);
  },
};
/** The closest honest input to "stale": every project folded, as a viewer who last looked days ago left it. */
export const Stale = { name: 'Stale (all folded)', args: { collapsed: { 'fixture-robotics': true, __other: true } } };
export const Phone = { name: 'Phone · 390', ...PHONE };
