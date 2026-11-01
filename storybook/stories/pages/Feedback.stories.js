// PEP 0018, 0020, 0021: a track's Feedback tab, one <data-views> sheet over a dataset and feedback.base. Zach, 2026-10-30: "lets make
// this the last time I design a data UI". The data is storybook/fixtures/bundle-feedback, vt state over fixtures/feedback (the issues
// space with a person's and an agent's rows, an edit, a withdrawn row and an override; make_feedback.py's table). Each play MEASURES
// what data-ui drew against that state.json and reads the act/* body the page sent; a story never sends a write (lib/home.js).
// Synthetic data only.
import { expect, userEvent } from 'storybook/test';
import { page, until, HOME } from '../_shared/page.js';
import { fetchLog } from '../../lib/home.js';
import { PAGE } from '../_shared/layers.js';
import { cleanup } from '../patterns/_tabs.js';
import '@home/tabs.css';
import '@home/feedback.css';
import '@home/media.css';
import '@home/media.js';
import '@home/feedback.js';

window.VT_KIT_BASE = new URL('/vendor/data-ui/', location.href).href;
window.VT_FEEDBACK_BASE = new URL('/home-static/feedback.base', location.href).href;

const TRACK = 't-shop';
const items = () => window.VT.doc.issues.items.filter((x) => x.track === TRACK || (x.tracks || []).includes(TRACK));
const negative = (x) => x.polarity === 'negative' || (x.filed_as !== 'person' && x.polarity !== 'positive');
const writes = () => fetchLog.filter((c) => c.method === 'POST');
const sheet = () => window.VT.feedback.element(TRACK);
const rowOf = (id) => sheet().querySelector(`tbody tr[data-id="${CSS.escape(id)}"]`);
const cell = (id, col) => rowOf(id).querySelector(`td[data-col="${col}"]`);
const add = (name) => sheet().querySelector(`tr.dv-addrow [name="${name}"]`);
const editor = () => sheet().querySelector('.dv-celledit');
/** data-ui's Sheet (CONTRACT §46): the side panel a markdown cell edits in, once it is open. */
const panel = () => sheet().querySelector('.dv-cellsheet:not([hidden]) textarea');
const drawnIds = () => [...sheet().querySelectorAll('tbody tr[data-id]')].map((r) => r.dataset.id);
const render = (args, ctx) => {
  window.VT.feedback.reset();
  return page(ctx, () => ({ route: { name: 'track', id: TRACK, query: { tab: 'feedback' } } }));
};
/** The sheet once data-ui drew this track's rows. */
const drawn = () => until(() => { const el = sheet(); return el && el.model && el.querySelector('tbody tr[data-id]') ? el : null; }, 'the sheet drawn', 20000);
const open = async (id) => {
  await userEvent.hover(cell(id, 'title'));
  await userEvent.click(cell(id, 'title').querySelector('[data-row-open]'));
  return until(() => sheet().querySelector('.dv-peek:not([hidden]) [data-testid="vt-fb-page"]'), 'the row\'s page');
};
const tab = async (name) => {
  const t = await until(() => [...sheet().querySelectorAll('.dv-tab')].find((b) => b.dataset.name === name), `the ${name} tab`);
  await userEvent.click(t);
  await until(() => sheet().origin.name === name, `${name} open`);
};
/** A write the page sends is accepted here, as vt serve would (202, the row's id), and logged. */
function accept(issue = 'fb-1234abcd') {
  window.VT.B.actHook = (verb, body) => {
    fetchLog.push({ url: `act/${verb}`, method: 'POST', body });
    return Promise.resolve({ ok: true, status: 202, body: { ok: true, record: 'page-story', type: 'feedback', track: TRACK, item: 't-shop.1', ...(body.id ? {} : { issue }) } });
  };
}
/** A real 1x1 PNG file: what a screenshot on the clipboard is to the page. */
const PNG = Uint8Array.from(atob('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNg+M8AAAMBAQAY3Y2wAAAAAElFTkSuQmCC'), (c) => c.charCodeAt(0));
const NAME = '7c36483b937f722bc8a8052eb61978bc.png';
const screenshot = () => new File([PNG], 'Screenshot.png', { type: 'image/png' });
/** act/attach as vt serve answers it: the file stored once, its name and ref; the bytes it was sent are logged. */
function acceptFiles() {
  const sent = [];
  window.VT.B.attachHook = async (track, file) => {
    sent.push({ track, name: file.name, type: file.type, size: file.size });
    return { ok: true, status: 201, body: { ok: true, name: NAME, kind: 'image', ref: `f/demo/self/attachments/${NAME}`, size: file.size, embed: `![[../attachments/${NAME}]]` } };
  };
  return sent;
}
/** A paste the way the browser fires it: a real ClipboardEvent whose DataTransfer holds a real File. */
function paste(el, file) {
  const data = new DataTransfer();
  data.items.add(file);
  const event = new ClipboardEvent('paste', { clipboardData: data, bubbles: true, cancelable: true });
  el.focus();
  el.dispatchEvent(event);
  return event;
}

export default {
  title: 'Pages/Feedback',
  tags: ['autodocs'],
  parameters: { ...PAGE.parameters, ...HOME, data: 'feedback', docs: { ...HOME.docs, description: { component: 'PEP 0021, a track\'s Feedback tab: one data-ui sheet over a dataset and feedback.base: cells edit in place, media cells, the add row, drag to resize and reorder, the view tabs, a row as a page. Every write goes through the page\'s store to act/feedback, act/attach, act/relation, act/spec and act/base.' } } },
  beforeEach: () => { const undo = cleanup(); return () => { undo(); window.VT.feedback.reset(); delete window.VT.B.attachHook; delete window.VT.B.actHook; }; },
};

/** The tab: on the track's tab bar with its muted count (the open negatives), the rows newest first, each with vt state's words; a
 *  withdrawn row is off the Table, an edit shows its latest words. */
export const Tab = {
  name: 'Tab · one sheet, newest first, the open negatives counted',
  render,
  play: async ({ canvasElement }) => {
    const el = await drawn();
    const t = canvasElement.querySelector('.pg-tabs [data-id="feedback"]');
    await expect(t.getAttribute('aria-selected')).toBe('true');
    const openN = items().filter((x) => negative(x) && x.proof.state !== 'closed').length;
    await expect(openN).toBe(11);
    await expect(t.querySelector('.faint').textContent).toBe(String(openN));
    // the Table's rows, by the row model: vt state's words, never ones the page made
    await expect(el.model.rows.map((r) => r.row).slice().sort()).toEqual(items().map((x) => x.id).sort());
    await expect(el.model.rows.map((r) => r.added.value)).toEqual(el.model.rows.map((r) => r.added.value).slice().sort().reverse());
    for (const r of el.model.rows) await expect(r.status.value).toBe(window.VT.feedback.rowsOf(window.VT.doc, TRACK).find((x) => x.id === r.row).status);
    await expect(el.model.rows.some((r) => r.row === 'fb-0000a004')).toBe(false);
    await expect(el.row('fb-0000a003').desired).toBe('Name what failed, and the one thing to try next.');
    await expect(el.row('onboarding:too-many-steps').desired).toBe('Three steps at most: email, password, done.');
    await expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(window.innerWidth);
  },
};

/** Add: Enter walks the boxes and files from the last; one act/feedback; the row shows at once at the top, the add row in place. */
export const AddNegative = {
  name: 'Add · words in two boxes, no page jump',
  render,
  play: async () => {
    const el = await drawn();
    accept();
    const top = add('observed').getBoundingClientRect().top;
    await userEvent.click(add('observed'));
    await userEvent.type(add('observed'), 'The total flickers while the cart loads.');
    await userEvent.keyboard('{Enter}');
    await expect(document.activeElement).toBe(add('desired'));
    await userEvent.type(add('desired'), 'Show the total once, when it is final.');
    await userEvent.click(sheet().querySelector('[data-add-go]'));
    const sent = await until(() => writes()[0], 'the act/feedback write');
    await expect(sent.url).toBe('act/feedback');
    await expect(sent.body).toEqual({ track: TRACK, polarity: 'negative', observed: 'The total flickers while the cart loads.', desired: 'Show the total once, when it is final.' });
    await until(() => el.row('fb-1234abcd'), 'the new row');
    await until(() => el.model.rows[0].row === 'fb-1234abcd', 'the new row on top');
    await expect(el.row('fb-1234abcd').status.value).toBe('saving…');
    await expect(Math.abs(add('observed').getBoundingClientRect().top - top)).toBeLessThanOrEqual(0.5);
    await expect(add('observed').value).toBe('');
  },
};

/** A markdown cell is two-way: compact, and a click edits its raw text in the Sheet, a side panel that follows the cell you click and saves as you
 *  type (Zach, 2026-10-31). Opening it, and moving it to another row, send nothing; typing sends only that section, and the text it started from. */
export const EditInPlace = {
  name: 'Edit in place · the raw text in a side panel that follows the cell and saves as you type',
  render,
  play: async () => {
    const el = await drawn();
    accept();
    const before = el.row('fb-0000a002').observed;
    await userEvent.click(cell('fb-0000a002', 'observed'));
    const input = await until(panel, 'the side panel');
    await expect(input.value).toBe(before);
    await expect(cell('fb-0000a002', 'observed').classList.contains('dv-cs-on')).toBe(true);
    await expect(writes().length).toBe(0);
    // a click on a cell in another row moves the panel there, without closing it
    const shell = sheet().querySelector('.dv-cellsheet');
    await userEvent.click(cell('fb-0000a001', 'desired'));
    await until(() => panel() && panel().value === '', 'the panel on the other row');
    await expect(shell.hidden).toBe(false);
    await expect(cell('fb-0000a001', 'desired').classList.contains('dv-cs-on')).toBe(true);
    await expect(writes().length).toBe(0);
    await userEvent.type(panel(), 'Keep the button in view on a 390 px screen.');
    const sent = await until(() => writes()[0], 'the edit write', 8000);
    await expect(sent.body).toEqual({ id: 'fb-0000a001', desired: 'Keep the button in view on a 390 px screen.', was: { desired: '' } });
    await until(() => cell('fb-0000a001', 'desired').textContent.includes('Keep the button'), 'the edit shown');
    await userEvent.keyboard('{Escape}');
    await until(() => !panel(), 'the panel closed');
    // a producer's row keeps its producer: read here, and its panel offers no withdraw
    await expect(cell('fb-0000a003', 'status').classList.contains('dv-ed')).toBe(false);
    await open('checkout:one-click-pay');
    await expect(sheet().querySelector('.dv-peek [data-testid="vt-fb-withdraw"]')).toBeNull();
  },
};

/** ±: a green + and a red −, a click on either sends the other. */
export const PositiveRow = {
  name: 'Positive · a green +, a negative a red −, a click flips it',
  render,
  play: async () => {
    await drawn();
    const plus = cell('fb-0000a002', 'polarity').querySelector('.dv-badge'), minus = cell('fb-0000a003', 'polarity').querySelector('.dv-badge');
    await expect([plus.textContent, minus.textContent]).toEqual(['+', '−']);
    await expect([plus.classList.contains('dv-h3'), minus.classList.contains('dv-h8')]).toEqual([true, true]);
    accept();
    await userEvent.click(cell('fb-0000a002', 'polarity'));
    const sent = await until(() => writes()[0], 'the polarity write');
    await expect(sent.body).toEqual({ id: 'fb-0000a002', polarity: 'negative' });
  },
};

/** A section's embeds are small in its cell; a row of pictures alone is a row; a click shows the embed as written. */
export const SmallEmbeds = {
  name: 'Embeds · small in the cell, raw on a click',
  render,
  play: async () => {
    await drawn();
    const pictures = cell('fb-0000a007', 'observed');
    const img = await until(() => pictures.querySelector('.dv-sec-thumbs img'), 'the thumbnail');
    await expect(img.getBoundingClientRect().height).toBeLessThanOrEqual(36.5);
    await userEvent.click(pictures, { coords: { x: 2, y: 2 } });
    const input = await until(panel, 'the side panel');
    await expect(input.value).toBe(`![[../attachments/${NAME}]]`);
    await userEvent.keyboard('{Escape}');
    await expect(writes().length).toBe(0);
  },
};

/** A real paste into an open cell: the file goes to act/attach, and the text says the embed where the caret was. */
export const PasteAnImage = {
  name: 'Paste · an image into a cell, the note says the embed',
  render,
  play: async () => {
    await drawn();
    accept();
    const files = acceptFiles();
    await userEvent.click(cell('fb-0000a001', 'desired'));
    const input = await until(panel, 'the side panel');
    await userEvent.type(input, 'Like this');
    const event = paste(input, screenshot());
    await expect(event.defaultPrevented).toBe(true);
    await until(() => files.length === 1, 'the file sent to act/attach');
    await expect(files[0]).toEqual({ track: TRACK, name: 'Screenshot.png', type: 'image/png', size: PNG.length });
    await until(() => input.value.includes(`![[../attachments/${NAME}]]`), 'the embed in the text');
    const sent = await until(() => writes().find((w) => String(w.body.desired).includes(NAME)), 'the act/feedback write', 8000);
    await expect(sent.body.desired).toBe(`Like this\n\n![[../attachments/${NAME}]]`);
  },
};

/** Repeats and conflicts are computed, shown read-only: nothing on the page writes one. */
export const Marks = {
  name: 'Repeats and conflicts · computed and read-only',
  render,
  play: async ({ canvasElement }) => {
    const el = await drawn();
    await expect(el.row('fb-0000a001').marks).toContain('said 2 times');
    await expect(el.row('fb-0000a006').marks).toContain('repeat of fb-0000a001');
    await expect(el.row('fb-0000a007').marks).toContain('conflicts with fb-0000a002');
    const page_ = await open('fb-0000a001');
    await expect(page_.querySelector('[data-testid="vt-fb-repeats"]').textContent).toBe('said 2 times');
    await expect(page_.querySelector('[data-testid="vt-fb-marker"]')).toBeNull();
    await expect(page_.querySelector('[data-testid="vt-fb-suggest-yes"]')).toBeNull();
    const rate = window.VT.doc.issues.repeat_rate[TRACK];
    await expect(canvasElement.querySelector('[data-testid="vt-fb-rate"]').textContent).toContain(`${rate.pct} %`);
  },
};

/** The way back: the Withdrawn view, its row's page, and Put back sends withdrawn: false. */
export const Restore = {
  name: 'Withdrawn · a row put back',
  render,
  play: async () => {
    const el = await drawn();
    accept();
    await tab('Withdrawn');
    await until(() => el.model.rows.length === 1, 'the one withdrawn row');
    await expect(el.model.rows[0].row).toBe('fb-0000a004');
    await userEvent.click(cell('fb-0000a004', 'status'));
    await userEvent.click(await until(() => sheet().querySelector('[data-testid="vt-fb-restore"]'), 'Put back'));
    const sent = await until(() => writes()[0], 'the write');
    await expect(sent.body).toEqual({ id: 'fb-0000a004', withdrawn: false });
  },
};

/** The views: each tab says its count and shows exactly its rows. */
export const Views = {
  name: 'Views · Table, Not sure, Negative, Positive, Open, Repeats, Conflicts, Unlinked, By spec item, Withdrawn, Board',
  render,
  play: async () => {
    const el = await drawn();
    await expect([...el.querySelectorAll('.dv-tab')].map((b) => b.dataset.name)).toEqual(['Table', 'Not sure', 'Negative', 'Positive', 'Open', 'Repeats', 'Conflicts', 'Unlinked', 'By spec item', 'Withdrawn', 'Board']);
    const cases = [['Negative', negative], ['Positive', (x) => x.polarity === 'positive'], ['Open', (x) => x.proof.state !== 'closed'], ['Unlinked', (x) => !x.became], ['Not sure', (x) => /^not sure\.?$/i.test((x.desired || '').trim())]];
    for (const [name, test] of cases) {
      await tab(name);
      const want = items().filter(test).map((x) => x.id).sort();
      await until(() => el.model.rows.length === want.length, `${name} has ${want.length}`);
      await expect(el.model.rows.map((r) => r.row).sort()).toEqual(want);
    }
  },
};

/** With no vt serve behind the page, a row opens as data-ui's own page: the short properties, then its sections. */
export const RowPage = {
  name: 'Page · a share or an export: the kit draws the row',
  render,
  play: async () => {
    await drawn();
    await open('fb-0000a003');
    const peek = sheet().querySelector('.dv-peek');
    await expect([...peek.querySelectorAll('h2.dv-page-h')].map((h) => h.textContent)).toEqual(['Observed', 'Desired', 'Why']);
    await expect(peek.querySelector('.fb-note')).toBeNull();
  },
};

/** The file is the sheet: a drag goes out as act/base, and a changed file in the bundle shows without a reload. */
export const TheFile = {
  name: 'The file · a drag writes it, a hand edit shows',
  render,
  play: async () => {
    const el = await drawn();
    accept();
    await expect(el.baseText).toContain('sharedColumns: true');
    el.setView({ columnSize: { ...el.view.columnSize, observed: 400 } });
    const sent = await until(() => writes().find((w) => w.url === 'act/base'), 'the write of the file');
    await expect(sent.body.name).toBe('feedback');
    await expect(sent.body.text).toContain('observed: 400');
    const hand = sent.body.text.replace(/observed: 400/g, 'observed: 280').replace('filters: type == "feedback"', 'defaultView: Open\nfilters: type == "feedback"');
    const t = window.VT.doc.tracks.find((x) => x.id === TRACK);
    window.VT.doc.views = { [t.space]: { feedback: { path: '/space/views/feedback.base', text: hand } } };
    window.VT.render();
    await until(() => el.origin.name === 'Open', 'the view the file names');
    await until(() => Math.abs(el.querySelector('thead th[data-col="observed"]').getBoundingClientRect().width - 280) <= 1, 'the width the file names');
    await expect(document.querySelector('[data-testid="vt-fb-base"]').textContent).toContain('views/feedback.base');
    window.VT.doc.views = { [t.space]: { feedback: { path: '/space/views/feedback.base', text: 'views: [' } } };
    window.VT.render();
    await until(() => document.querySelector('[data-testid="vt-fb-base-problem"]'), 'the problem said');
    await expect(el.origin.name).toBe('Open');
    delete window.VT.doc.views;
  },
};
