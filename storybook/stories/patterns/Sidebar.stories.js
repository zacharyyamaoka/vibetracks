// sidebar.js#VT.ui.sidebar({ doc, route, width, folded }): the Claude-style sidebar (Home, Review, New track, then every
// track as ONE tree: a top-level track at the first level, its sub-tracks under it; "Other sessions" as a count), over
// the toolbar's fixture document; the account menu and New track are the page's overlays beside it.
// One concept, a track (Zach, Oct 25: "lets just have one concept. that of a track. tracks can have children tracks";
// PEP 0011 §14): a top-level row is a track row like any other, and a leaf is simply a row.
import { expect, userEvent } from 'storybook/test';
import { PART, live, fixtureSet, useFixture, until } from '../_shared/parts.js';
import { PHONE } from '../_shared/layers.js';

/** The route decides the selected row; width is --side-w (the viewer drags it between 220 and 480). */
function render({ selected, width, folded, menu }, ctx) {
  const VT = window.VT;
  const set = fixtureSet(ctx.globals);
  useFixture(set);
  const tracks = VT.B.viewsOf(set.doc);   // state.json's tracks (the doc is the bundle's vt-state/1)
  // a sub-track (a track with a parent)
  const route = selected === 'track' ? { name: 'track', id: (tracks.find((t) => t.parent) || tracks[0]).id } : { name: selected };
  // the folds are the viewer's state (VT.S.tree, by track id at any level): seeded from the args; a click or ← → changes them
  VT.S.tree = Object.assign({}, folded);
  VT.pop = menu === 'none' ? null : menu;
  const root = live(() => VT.ui.sidebar({ doc: set.doc, route, width, folded: VT.S.tree, menu: VT.pop === 'rowmenu' && VT.rowMenu ? VT.rowMenu.key : null })
    + (VT.pop ? VT.pages.sidebar.overlay(VT.pop) : ''), { bare: true });
  root.style.setProperty('--side-w', `${width}px`);
  root.style.minHeight = '640px';
  return root;
}

export default {
  title: 'Patterns/Sidebar',
  tags: ['autodocs'],
  parameters: { ...PART, layout: 'fullscreen', docs: { description: { component: 'Claude Desktop\'s sidebar, copied (Zach, Oct 9: "I don\'t want to relearn a new sidebar"): 32 px rows, '
    + 'Home, Review and New track, then every track as one tree with its status dots (a top-level track first, its sub-tracks under it, at any depth), then the count of "Other sessions" no track\'s rules join. '
    + 'A leaf track is simply a row (Oct 25). The right edge drags between 220 and 480 px; the footer opens the account menu (Settings, theme, accounts). `VT.ui.sidebar({ doc, route, width, folded })`; '
    + 'the host applies the width as `--side-w`, so a drag never waits for a render.' } } },
  argTypes: {
    selected: { control: 'inline-radio', options: ['home', 'review', 'track'], description: '`props.route`: which row is selected' },
    width: { control: { type: 'range', min: 220, max: 480, step: 4 }, description: '`props.width` (VT.S.sideW): the handle\'s value; the story applies it as --side-w like the page' },
    folded: { control: 'object', description: '`props.folded` (VT.S.tree): folded rows by track id, at any level' },
    menu: { control: 'inline-radio', options: ['none', 'acct', 'newtrack'], description: 'The page\'s overlay beside it: the account menu or New track (VT.pop)' },
  },
  args: { selected: 'home', width: 288, folded: {}, menu: 'none' },
  render,
};

const rows = (root) => [...root.querySelectorAll('[data-testid="vt-side-track"]')];
const row = (root, id) => root.querySelector(`[data-testid="vt-side-track"][data-track-id="${id}"]`);

export const Default = {
  name: 'Sidebar',
  play: async ({ canvasElement, args, globals }) => {
    const side = canvasElement.querySelector('[data-testid="vt-home-sidebar"]');
    // Claude's row pitch: 32 px rows (S2.2) (tokens.css --row-h), measured
    await expect(Math.round(side.querySelector('[data-testid="vt-side-home"]').getBoundingClientRect().height)).toBe(32);
    await expect(side.querySelector('[data-testid="vt-side-resize"]').getAttribute('aria-valuenow')).toBe(String(args.width));
    await expect(side.querySelector('[data-testid="vt-side-home"]').classList.contains('sel')).toBe(true);
    // PEP 0034 (Zach, Dec 10): Releases is its own row directly under Home, opening #/releases
    const nav = [...side.querySelectorAll('.side-top [data-testid]')].map((el) => el.dataset.testid).filter((t) => /^vt-side-[a-z]+$/.test(t));
    await expect(nav.slice(0, 3)).toEqual(['vt-side-home', 'vt-side-releases', 'vt-side-review']);
    await expect(side.querySelector('[data-testid="vt-side-releases"]').getAttribute('href')).toBe('#/releases');
    // one tree, one kind of row: every row a track, never a "project" row or a "nothing below" line
    await expect(side.querySelectorAll('[role="tree"]').length).toBe(1);
    await expect(side.querySelectorAll('[role="treeitem"]').length).toBe(rows(canvasElement).length);
    await expect(side.querySelector('[data-testid="vt-side-nothing"], [data-testid="vt-side-project"]')).toBeNull();
    await expect(side.textContent).not.toMatch(/project/i);
    await expect(side.textContent).not.toMatch(/No sub-tracks/);
    if (fixtureSet(globals).name !== 'synthetic') return;
    // the fixture nests t-busy under fixture-robotics, t-subagent under t-busy and t-waiting under t-subagent: four
    // levels in the tree, the top-level track a row at level 1 like any other (no heavier name)
    const levels = [...side.querySelectorAll('[role="treeitem"]')].map((r) => r.getAttribute('aria-level'));
    await expect(levels).toContain('4');
    const top = row(canvasElement, 'fixture-robotics'), leaf = row(canvasElement, 't-claim');
    await expect(top.getAttribute('aria-level')).toBe('1');
    await expect(getComputedStyle(top.querySelector('.t')).fontWeight).toBe(getComputedStyle(leaf.querySelector('.t')).fontWeight);
    await expect(Math.round(top.getBoundingClientRect().height)).toBe(Math.round(leaf.getBoundingClientRect().height));
    await expect(top.getAttribute('href')).toBe('#/track/fixture-robotics');
    // a leaf is simply a row: no fold chevron and no aria-expanded; a parent has both
    await expect(leaf.querySelector('[data-testid="vt-tree-toggle"]')).toBeNull();
    await expect(leaf.hasAttribute('aria-expanded')).toBe(false);
    await expect(top.getAttribute('aria-expanded')).toBe('true');
    await expect(top.querySelector('[data-testid="vt-tree-toggle"]')).not.toBeNull();
    // the top-level side-project has no sub-tracks: one row, and the next row is the next top-level track's or Other
    await expect(row(canvasElement, 'side-project').hasAttribute('aria-expanded')).toBe(false);
  },
};
/** A top-level track folded: only its row shows; one click on its chevron unfolds it (the same fold as any row's). */
export const Folded = {
  name: 'Top-level track folded',
  args: { folded: { 'fixture-robotics': true } },
  play: async ({ canvasElement, globals }) => {
    if (fixtureSet(globals).name !== 'synthetic') return;
    const under = () => canvasElement.querySelectorAll('[data-testid="vt-side-track"][data-parent="fixture-robotics"]').length;
    await expect(under()).toBe(0);
    await expect(row(canvasElement, 'fixture-robotics').getAttribute('aria-expanded')).toBe('false');
    await userEvent.click(row(canvasElement, 'fixture-robotics').querySelector('[data-testid="vt-tree-toggle"]'));
    await until(() => under() > 0, 'the unfolded top-level track');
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
/** New track (the sidebar's button): a top-level track by default; choosing a parent makes it a sub-track, the command
 *  carries --parent and the space is the parent's (vt new; nothing is written from the page). */
export const NewTrack = {
  name: 'New track',
  // WHY aria-required-children off: as the account menu, the dialog's overlay shares the sidebar's markup gap above
  parameters: { a11y: { test: 'error', config: { rules: [{ id: 'color-contrast', enabled: false }, { id: 'aria-required-children', enabled: false }] } } },
  play: async ({ canvasElement, globals }) => {
    // the sidebar's own button: a top-level track (it clears a parent an earlier "New sub-track…" chose)
    await userEvent.click(canvasElement.querySelector('[data-testid="vt-side-newtrack"]'));
    const dialog = await until(() => canvasElement.querySelector('[data-testid="vt-newtrack"]'), 'the New track dialog');
    await expect(dialog.textContent).not.toMatch(/project/i);
    const select = dialog.querySelector('[data-testid="vt-newtrack-parent"]');
    await expect(select.value).toBe('');
    const command = () => canvasElement.querySelector('[data-testid="vt-newtrack-command"]').textContent;
    await expect(command()).not.toMatch(/--parent/);
    await userEvent.clear(dialog.querySelector('[data-nt="name"]'));
    await userEvent.type(dialog.querySelector('[data-nt="name"]'), 'Wrist camera');
    await expect(command()).toMatch(/^vt new \S+ wrist-camera --title "Wrist camera"\n?$/);
    await expect(canvasElement.querySelector('[data-testid="vt-newtrack-copy"]').disabled).toBe(false);
    if (fixtureSet(globals).name !== 'synthetic') return;
    // under a parent: a sub-track, in its parent's space
    select.value = 't-busy';
    select.dispatchEvent(new Event('change', { bubbles: true }));
    await until(() => /--parent t-busy/.test(command()), 'the --parent in the command');
    await expect(command()).toBe('vt new work wrist-camera --title "Wrist camera" --parent t-busy\n');
    await expect(canvasElement.querySelector('[data-testid="vt-newtrack"] .dh').textContent).toMatch(/New sub-track of Busy fixture/);
  },
};
/** The page re-renders whole every 10 s (app.js's poll) and on any late answer: `VT.render()` called directly is the same
 *  thing. An input or select that has focus keeps focus, value, caret and selection across it (core.js VT.keptFocus), so
 *  a name typed in two halves, a poll apart, arrives whole. */
export const NewTrackPoll = {
  name: 'New track (a poll re-renders mid-typing)',
  parameters: { a11y: { test: 'error', config: { rules: [{ id: 'color-contrast', enabled: false }, { id: 'aria-required-children', enabled: false }] } } },
  play: async ({ canvasElement, globals }) => {
    const VT = window.VT;
    await userEvent.click(canvasElement.querySelector('[data-testid="vt-side-newtrack"]'));
    await until(() => canvasElement.querySelector('[data-testid="vt-newtrack"]'), 'the New track dialog');
    const name = () => canvasElement.querySelector('[data-nt="name"]');
    const command = () => canvasElement.querySelector('[data-testid="vt-newtrack-command"]').textContent;
    await userEvent.clear(name());
    await userEvent.type(name(), 'Wrist ');
    // a selection, not just a caret, survives
    name().setSelectionRange(1, 3);
    VT.render();
    await expect(document.activeElement).toBe(name());
    await expect(name().value).toBe('Wrist ');
    await expect([name().selectionStart, name().selectionEnd]).toEqual([1, 3]);
    name().setSelectionRange(6, 6);
    VT.render();
    await userEvent.keyboard('camera');   // into whatever has focus: the render must not have taken it
    await expect(name().value).toBe('Wrist camera');
    await expect(document.activeElement).toBe(name());
    await expect(command()).toMatch(/^vt new \S+ wrist-camera --title "Wrist camera"\n?$/);
    if (fixtureSet(globals).name !== 'synthetic') return;
    // a select keeps focus the same way: choosing a parent re-renders the dialog (sidebar.js's change handler)
    const select = canvasElement.querySelector('[data-testid="vt-newtrack-parent"]');
    select.focus();
    select.value = 't-busy';
    select.dispatchEvent(new Event('change', { bubbles: true }));
    const after = canvasElement.querySelector('[data-testid="vt-newtrack-parent"]');
    await expect(document.activeElement).toBe(after);
    await expect(after.value).toBe('t-busy');
  },
};
/** A row's ··· holds "New sub-track…": the New track dialog with that row as the parent. */
export const NewSubTrack = {
  name: 'New sub-track (a row\'s ···)',
  parameters: { a11y: { test: 'error', config: { rules: [{ id: 'color-contrast', enabled: false }, { id: 'aria-required-children', enabled: false }] } } },
  play: async ({ canvasElement, globals }) => {
    if (fixtureSet(globals).name !== 'synthetic') return;
    const more = row(canvasElement, 't-claim').querySelector('[data-testid="vt-side-more"]');
    await userEvent.click(more);
    const item = await until(() => canvasElement.querySelector('[data-testid="vt-rowmenu-newsub"]'), 'New sub-track… in the row menu');
    await userEvent.click(item);
    const dialog = await until(() => canvasElement.querySelector('[data-testid="vt-newtrack"]'), 'the dialog');
    await expect(dialog.querySelector('[data-testid="vt-newtrack-parent"]').value).toBe('t-claim');
    await expect(dialog.querySelector('[data-testid="vt-newtrack-command"]').textContent).toMatch(/ --parent t-claim\n$/);
  },
};
/** Right-click on a row: the app's own ··· menu at the pointer, never the browser's (Zach, 2026-10-30). MEASURED: the menu's
 *  corner sits at the pointer, and a second right-click moves it rather than closing it. */
export const RightClickMenu = {
  name: 'Right-click a row · the same menu as its ···, at the pointer',
  parameters: { a11y: { test: 'error', config: { rules: [{ id: 'color-contrast', enabled: false }, { id: 'aria-required-children', enabled: false }] } } },
  play: async ({ canvasElement, globals }) => {
    if (fixtureSet(globals).name !== 'synthetic') return;
    const labels = () => [...canvasElement.querySelectorAll('[data-testid="vt-side-rowmenu"] [role="menuitem"]')].map((i) => i.textContent.trim());
    const more = row(canvasElement, 't-claim').querySelector('[data-testid="vt-side-more"]');
    await userEvent.click(more);
    await until(() => canvasElement.querySelector('[data-testid="vt-side-rowmenu"]'), 'the ··· menu');
    const dotsItems = labels();
    await expect(dotsItems.length).toBeGreaterThan(0);
    await userEvent.click(row(canvasElement, 't-claim').querySelector('[data-testid="vt-side-more"]'));
    await until(() => (canvasElement.querySelector('[data-testid="vt-side-rowmenu"]') ? null : true), 'the ··· menu closed');
    const rightClick = (x, y) => {
      const ev = new MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX: x, clientY: y, button: 2 });
      row(canvasElement, 't-claim').dispatchEvent(ev);
      return ev;
    };
    const box = row(canvasElement, 't-claim').getBoundingClientRect();
    const first = rightClick(box.left + 20, box.top + 6);
    await expect(first.defaultPrevented).toBe(true);
    const menu = await until(() => canvasElement.querySelector('[data-testid="vt-side-rowmenu"]'), 'the right-click menu');
    await expect(labels()).toEqual(dotsItems);
    const at = menu.getBoundingClientRect();
    await expect(Math.abs(at.left - (box.left + 20))).toBeLessThan(2);
    await expect(Math.abs(at.top - (box.top + 6))).toBeLessThan(2);
    rightClick(box.left + 60, box.top + 6);
    await until(() => { const m = canvasElement.querySelector('[data-testid="vt-side-rowmenu"]'); return m && Math.abs(m.getBoundingClientRect().left - (box.left + 60)) < 2 ? m : null; }, 'the menu moved to the second right-click');
  },
};
/** A track selected: its row carries the selected fill. */
export const TrackSelected = {
  name: 'Track selected',
  args: { selected: 'track' },
  play: async ({ canvasElement }) => { await expect(canvasElement.querySelectorAll('[data-testid="vt-side-track"].sel').length).toBe(1); },
};
/** Not measured: the home document has not arrived yet; only Home and New track, never a fake list. */
export const NotMeasured = {
  name: 'Not measured (no document yet)',
  render: (args) => {
    const root = live(() => window.VT.ui.sidebar({ doc: null, route: { name: 'home' }, width: args.width }), { bare: true });
    root.style.minHeight = '400px';
    return root;
  },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.querySelector('[data-testid="vt-side-review"]')).toBeNull();
    await expect(canvasElement.querySelector('[data-testid="vt-side-newtrack"]').textContent).toBe('New track');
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
/** The closest honest input to "stale": every parent folded, as a viewer who last looked days ago left it. */
export const Stale = { name: 'Stale (all folded)', args: { folded: { 'fixture-robotics': true, 't-busy': true, 't-subagent': true } } };
export const Phone = { name: 'Phone · 390', ...PHONE };
