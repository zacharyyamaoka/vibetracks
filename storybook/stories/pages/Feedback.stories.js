// PEP 0018: a track's Feedback tab. Zach, 2026-10-29: "lets please add a tab for Feedback. In there is like a table:
// Positive/Negative, Observed, Desired." and "just saying something is bad is not enough. you need to say how it should
// be different". The data is storybook/fixtures/bundle-feedback, vt state over fixtures/feedback (the issues space with
// a person's and an agent's rows, an edit, a withdrawn row and an override; make_feedback.py's table). Each play
// MEASURES what was drawn against that state.json (rows, their order, the counts, the ± colours, the place a new row
// lands) and reads the act/feedback body the page sent; a story never sends a write (lib/home.js). Synthetic data only.
import { expect, userEvent } from 'storybook/test';
import { page, until, HOME } from '../_shared/page.js';
import { fetchLog } from '../../lib/home.js';
import { PAGE } from '../_shared/layers.js';
import { cleanup } from '../patterns/_tabs.js';
import '@home/tabs.css';
import '@home/feedback.css';
import '@home/feedback.js';

const TRACK = 't-shop';
const box = (el) => el.getBoundingClientRect();
const items = () => window.VT.doc.issues.items.filter((x) => x.track === TRACK);
const negative = (x) => x.polarity !== 'positive';
const rows = (root) => [...root.querySelectorAll('[data-testid="vt-fb-row"]')];
const rowOf = (root, id) => root.querySelector(`[data-testid="vt-fb-row"][data-id="${CSS.escape(id)}"]`);
const writes = () => fetchLog.filter((c) => c.method === 'POST');
/** The track page on its Feedback tab, this viewer's typing and sent rows forgotten. */
const render = (args, ctx) => {
  window.VT.feedback.reset();
  return page(ctx, () => ({ route: { name: 'track', id: TRACK, query: { tab: 'feedback' } } }));
};
/** A write the page sends is accepted here, as vt serve would (202, the row's id), and logged. */
function accept(issue = 'fb-1234abcd') {
  window.VT.B.actHook = (verb, body) => {
    fetchLog.push({ url: `act/${verb}`, method: 'POST', body });
    return Promise.resolve({ ok: true, status: 202, body: { ok: true, record: 'page-story', type: 'feedback', track: TRACK, ...(body.id ? {} : { issue }) } });
  };
}
/** The table once the page has settled: the track file's late render and track.js's resize redraw replace the page's
 *  nodes, so a play acts only on a table that stayed the same node for 400 ms. */
function table(root) {
  let last = null, since = 0;
  return until(() => {
    const t = root.querySelector('[data-testid="vt-fb-table"]');
    if (t !== last) { last = t; since = performance.now(); return null; }
    return t && performance.now() - since > 400 ? t : null;
  }, 'the feedback table, settled', 15000);
}

export default {
  title: 'Pages/Feedback',
  tags: ['autodocs'],
  parameters: { ...PAGE.parameters, ...HOME, data: 'feedback', docs: { ...HOME.docs, description: { component: 'PEP 0018, a track\'s Feedback tab: one table of Positive/Negative, Observed and Desired, newest first, with vt state\'s proof · work words, where each row came from and when. A person adds a row at the top and edits any cell in place (Enter saves, Escape cancels); a negative row with no desired state asks for it. Producers\' issues are rows too.' } } },
  beforeEach: () => { const undo = cleanup(); return () => { undo(); window.VT.feedback.reset(); }; },
};

/** The tab: on the track's tab bar with its muted count (the open negatives), every row of the track newest first,
 *  each with vt state's words; a withdrawn row is gone, an edit shows its latest words. */
export const Tab = {
  name: 'Tab · every row newest first, the open negatives counted',
  render,
  play: async ({ canvasElement }) => {
    const t = await table(canvasElement);
    const tab = canvasElement.querySelector('.pg-tabs [data-id="feedback"]');
    await expect(tab.getAttribute('aria-selected')).toBe('true');
    const open = items().filter((x) => negative(x) && x.proof.state !== 'closed').length;
    await expect(open).toBe(10);   // 13 rows: 2 positive, 1 closed (fixtures/feedback/make_feedback.py with the issues table)
    await expect(tab.querySelector('.faint').textContent).toBe(String(open));
    const want = items().slice().sort((a, b) => Date.parse(b.reported) - Date.parse(a.reported) || (a.id < b.id ? -1 : 1)).map((x) => x.id);
    await expect(rows(t).map((r) => r.dataset.id)).toEqual(want);
    // each row's status is vt state's two words, never one the page made
    for (const x of items()) {
      const status = rowOf(t, x.id).querySelector('[data-testid="vt-fb-status"]').textContent;
      await expect(status).toBe(`${window.VT.feedback.rowsOf(window.VT.doc, TRACK).find((r) => r.id === x.id).status}`);
      await expect(status.split(' · ').length).toBe(2);
    }
    await expect(rowOf(t, 'fb-0000a004')).toBeNull();
    await expect(rowOf(t, 'fb-0000a003').querySelector('[data-testid="vt-fb-cell-desired"]').textContent).toBe('Name what failed, and the one thing to try next.');
    // the person's override of a producer's row shows its desired, and the row stays the producer's
    const over = rowOf(t, 'onboarding:too-many-steps');
    await expect(over.dataset.person).toBe('0');
    await expect(over.querySelector('[data-testid="vt-fb-cell-desired"]').textContent).toBe('Three steps at most: email, password, done.');
    // long text wraps inside its cell: the table never scrolls the page sideways
    await expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(window.innerWidth);
  },
};

/** Adding a negative with its desired state: Enter in Desired sends one act/feedback, and the row shows at once at the
 *  top of the list, marked saving, while the Add row stays exactly where it was. */
export const AddNegative = {
  name: 'Add · a negative with its desired state, no page jump',
  render,
  play: async ({ canvasElement }) => {
    const t = await table(canvasElement);
    accept();
    const add = t.querySelector('[data-testid="vt-fb-add"]');
    const top = box(add).top;
    await userEvent.click(t.querySelector('[data-testid="vt-fb-add-observed"]'));
    await userEvent.type(t.querySelector('[data-testid="vt-fb-add-observed"]'), 'The total flickers while the cart loads.');
    await userEvent.keyboard('{Enter}');            // Enter in Observed moves to Desired
    await expect(document.activeElement.dataset.testid).toBe('vt-fb-add-desired');
    await userEvent.type(document.activeElement, 'Show the total once, when it is final.');
    await userEvent.keyboard('{Enter}');
    const sent = await until(() => writes()[0], 'the act/feedback write');
    await expect(sent.url).toBe('act/feedback');
    await expect(sent.body).toEqual({ track: TRACK, polarity: 'negative', observed: 'The total flickers while the cart loads.', desired: 'Show the total once, when it is final.' });
    const row = await until(() => rowOf(canvasElement, 'fb-1234abcd'), 'the new row');
    await expect(rows(canvasElement)[0]).toBe(row);
    await expect(row.querySelector('[data-testid="vt-fb-saving"]')).not.toBeNull();
    await expect(row.dataset.polarity).toBe('negative');
    await expect(Math.abs(box(canvasElement.querySelector('[data-testid="vt-fb-add"]')).top - top)).toBeLessThanOrEqual(0.5);
    // the Add row is empty again and ready for the next one
    await expect(canvasElement.querySelector('[data-testid="vt-fb-add-observed"]').value).toBe('');
  },
};

/** Editing in place: a click opens the cell with its words, Enter sends only what changed; Escape cancels and sends
 *  nothing. */
export const EditInPlace = {
  name: 'Edit in place · Enter saves, Escape cancels',
  render,
  play: async ({ canvasElement }) => {
    const t = await table(canvasElement);
    accept();
    // Escape: nothing sent, the words as they were
    const observed = rowOf(t, 'fb-0000a002').querySelector('[data-testid="vt-fb-cell-observed"]');
    const before = observed.textContent;
    await userEvent.click(observed);
    const input = await until(() => canvasElement.querySelector('[data-testid="vt-fb-edit"]'), 'the cell editor');
    await expect(input.value).toBe(before);
    await userEvent.type(input, ' Typo');
    await userEvent.keyboard('{Escape}');
    await until(() => !canvasElement.querySelector('[data-testid="vt-fb-edit"]'), 'the editor closed');
    await expect(writes().length).toBe(0);
    await expect(rowOf(canvasElement, 'fb-0000a002').querySelector('[data-testid="vt-fb-cell-observed"]').textContent).toBe(before);
    // Enter: the desired of the row that had none
    await userEvent.click(rowOf(canvasElement, 'fb-0000a001').querySelector('[data-testid="vt-fb-cell-desired"]'));
    const desired = await until(() => canvasElement.querySelector('[data-testid="vt-fb-edit"]'), 'the desired editor');
    await expect(desired.value).toBe('');
    await userEvent.type(desired, 'Keep the button in view on a 390 px screen.');
    await userEvent.keyboard('{Enter}');
    const sent = await until(() => writes()[0], 'the edit write');
    await expect(sent.body).toEqual({ track: TRACK, id: 'fb-0000a001', desired: 'Keep the button in view on a 390 px screen.' });
    const cell = rowOf(canvasElement, 'fb-0000a001').querySelector('[data-testid="vt-fb-cell-desired"]');
    await expect(cell.textContent).toBe('Keep the button in view on a 390 px screen.');
    // a producer's row: its desired is editable too (an override), its ± is not a toggle
    const producer = rowOf(canvasElement, 'checkout:one-click-pay');
    await expect(producer.querySelector('[data-testid="vt-fb-pol"]').tagName).toBe('SPAN');
    await expect(producer.querySelector('[data-testid="vt-fb-cell-desired"]').tagName).toBe('BUTTON');
    await expect(producer.querySelector('[data-testid="vt-fb-withdraw"]')).toBeNull();
  },
};

/** A positive row: a green +, a person's own, its ± a toggle; a negative's red − beside it. */
export const PositiveRow = {
  name: 'Positive · a green +, a negative a red −',
  render,
  play: async ({ canvasElement }) => {
    const t = await table(canvasElement);
    const pos = rowOf(t, 'fb-0000a002'), neg = rowOf(t, 'fb-0000a003');
    await expect(pos.dataset.polarity).toBe('positive');
    const plus = pos.querySelector('[data-testid="vt-fb-pol"]'), minus = neg.querySelector('[data-testid="vt-fb-pol"]');
    await expect([plus.textContent, minus.textContent]).toEqual(['+', '−']);
    const ink = (name) => { const probe = document.createElement('span'); probe.style.color = `var(${name})`; t.append(probe); const c = getComputedStyle(probe).color; probe.remove(); return c; };
    await expect(getComputedStyle(plus).color).toBe(ink('--success-ink'));
    await expect(getComputedStyle(minus).color).toBe(ink('--danger-ink'));
    await expect(plus.getAttribute('aria-label')).toContain('Positive');
    // a positive row with its desired (what to keep) asks for nothing
    await expect(pos.querySelector('[data-testid="vt-fb-desired-hint"]')).toBeNull();
    // the toggle sends the other polarity
    accept();
    await userEvent.click(plus);
    const sent = await until(() => writes()[0], 'the polarity write');
    await expect(sent.body).toEqual({ track: TRACK, id: 'fb-0000a002', polarity: 'negative' });
  },
};

/** "desired?": a negative row with no desired state says so, quietly in amber; no other row does. */
export const DesiredHint = {
  name: 'desired? · a negative row with no desired state',
  render,
  play: async ({ canvasElement }) => {
    const t = await table(canvasElement);
    const hinted = [...t.querySelectorAll('[data-testid="vt-fb-desired-hint"]')].map((h) => h.closest('[data-testid="vt-fb-row"]').dataset.id);
    const want = window.VT.feedback.rowsOf(window.VT.doc, TRACK).filter((r) => r.polarity === 'negative' && !r.desired.trim()).map((r) => r.id);
    await expect(hinted).toEqual(want);
    await expect(hinted).toContain('fb-0000a001');
    const hint = rowOf(t, 'fb-0000a001').querySelector('[data-testid="vt-fb-desired-hint"]');
    await expect(hint.textContent).toBe('desired?');
    const ink = (() => { const probe = document.createElement('span'); probe.style.color = 'var(--warn-ink)'; t.append(probe); const c = getComputedStyle(probe).color; probe.remove(); return c; })();
    await expect(getComputedStyle(hint).color).toBe(ink);
  },
};

/** The filters: All · Negative · Positive · Open, each with its count, each showing exactly its rows. */
export const Filters = {
  name: 'Filters · All, Negative, Positive, Open',
  render,
  play: async ({ canvasElement }) => {
    await table(canvasElement);
    const chip = (name) => [...canvasElement.querySelectorAll('[data-testid="vt-fb-filter"]')].find((b) => b.textContent.trim().startsWith(name));
    const cases = [['Negative', (x) => negative(x)], ['Positive', (x) => !negative(x)], ['Open', (x) => x.proof.state !== 'closed'], ['All', () => true]];
    for (const [name, test] of cases) {
      await userEvent.click(chip(name));
      await until(() => chip(name).getAttribute('aria-pressed') === 'true', `${name} pressed`);
      const want = items().filter(test).map((x) => x.id).sort();
      await expect(rows(canvasElement).map((r) => r.dataset.id).sort()).toEqual(want);
      await expect(chip(name).querySelector('.faint').textContent).toBe(String(want.length));
    }
    await expect(items().filter((x) => !negative(x)).length).toBe(2);
  },
};
