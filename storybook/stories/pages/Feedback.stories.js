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
const items = () => window.VT.doc.issues.items.filter((x) => x.track === TRACK);
const negative = (x) => x.polarity !== 'positive';
const writes = () => fetchLog.filter((c) => c.method === 'POST');
const sheet = () => window.VT.feedback.element(TRACK);
const rowOf = (id) => sheet().querySelector(`tbody tr[data-id="${CSS.escape(`${TRACK}/${id}`)}"]`);
const cell = (id, col) => rowOf(id).querySelector(`td[data-col="${col}"]`);
const add = (name) => sheet().querySelector(`tr.dv-addrow [name="${name}"]`);
const editor = () => sheet().querySelector('.dv-celledit');
const drawnIds = () => [...sheet().querySelectorAll('tbody tr[data-id]')].map((r) => r.dataset.id.split('/')[1]);
const render = (args, ctx) => {
  window.VT.feedback.reset();
  return page(ctx, () => ({ route: { name: 'track', id: TRACK, query: { tab: 'feedback' } } }));
};
/** The sheet once data-ui drew this track's rows. */
const drawn = () => until(() => { const el = sheet(); return el && el.model && el.querySelector('tbody tr[data-id]') ? el : null; }, 'the sheet drawn', 20000);
const open = async (id) => {
  await userEvent.hover(cell(id, 'observed'));
  await userEvent.click(cell(id, 'observed').querySelector('[data-row-open]'));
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
    return { ok: true, status: 201, body: { ok: true, name: NAME, kind: 'image', ref: `f/demo/self/attachments/${NAME}`, size: file.size } };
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
    await expect(openN).toBe(12);
    await expect(t.querySelector('.faint').textContent).toBe(String(openN));
    // the Table's rows, by the row model: vt state's words, never ones the page made
    const want = items().slice().sort((a, b) => Date.parse(b.reported) - Date.parse(a.reported) || (a.id < b.id ? -1 : 1)).map((x) => x.id);
    await expect(el.model.rows.map((r) => r.row).slice().sort()).toEqual(want.slice().sort());
    await expect(el.model.rows.map((r) => r.filed.value)).toEqual(el.model.rows.map((r) => r.filed.value).slice().sort().reverse());
    for (const r of el.model.rows) await expect(r.status.value).toBe(window.VT.feedback.rowsOf(window.VT.doc, TRACK).find((x) => x.id === r.row).status);
    await expect(el.model.rows.some((r) => r.row === 'fb-0000a004')).toBe(false);
    await expect(el.row(`${TRACK}/fb-0000a003`).desired.value).toBe('Name what failed, and the one thing to try next.');
    await expect(el.row(`${TRACK}/onboarding:too-many-steps`).desired.value).toBe('Three steps at most: email, password, done.');
    await expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(window.innerWidth);
  },
};

/** Add: Enter walks the boxes and files from the last; one act/feedback; the row shows at once at the top, the add row in place. */
export const AddNegative = {
  name: 'Add · a negative with its desired state, no page jump',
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
    await userEvent.keyboard('{Enter}');
    const sent = await until(() => writes()[0], 'the act/feedback write');
    await expect(sent.url).toBe('act/feedback');
    await expect(sent.body).toEqual({ track: TRACK, polarity: 'negative', observed: 'The total flickers while the cart loads.', desired: 'Show the total once, when it is final.' });
    await until(() => el.row(`${TRACK}/fb-1234abcd`), 'the new row');
    await until(() => el.model.rows[0].row === 'fb-1234abcd', 'the new row on top');
    await expect(el.row(`${TRACK}/fb-1234abcd`).status.value).toBe('saving…');
    await expect(Math.abs(add('observed').getBoundingClientRect().top - top)).toBeLessThanOrEqual(0.5);
    await expect(add('observed').value).toBe('');
  },
};

/** Editing in place: a click opens the cell with its words, Enter sends only what changed; Escape cancels and sends nothing. */
export const EditInPlace = {
  name: 'Edit in place · Enter saves, Escape cancels',
  render,
  play: async () => {
    const el = await drawn();
    accept();
    const before = el.row(`${TRACK}/fb-0000a002`).observed.value;
    await userEvent.click(cell('fb-0000a002', 'observed'));
    const input = await until(() => editor() && editor().querySelector('textarea'), 'the cell editor');
    await expect(input.value).toBe(before);
    await userEvent.type(input, ' Typo');
    await userEvent.keyboard('{Escape}');
    await until(() => !editor(), 'the editor closed');
    await expect(writes().length).toBe(0);
    await expect(cell('fb-0000a002', 'observed').querySelector('.dv-mc-text').textContent).toBe(before);
    await userEvent.click(cell('fb-0000a001', 'desired'));
    const desired = await until(() => editor() && editor().querySelector('textarea'), 'the desired editor');
    await expect(desired.value).toBe('');
    await userEvent.type(desired, 'Keep the button in view on a 390 px screen.');
    await userEvent.keyboard('{Enter}');
    const sent = await until(() => writes()[0], 'the edit write');
    await expect(sent.body).toEqual({ track: TRACK, id: 'fb-0000a001', desired: 'Keep the button in view on a 390 px screen.' });
    await until(() => cell('fb-0000a001', 'desired').textContent.includes('Keep the button'), 'the edit shown');
    // a producer's row: its words and its ± are editable too (an override), never its withdrawal
    await expect(cell('checkout:one-click-pay', 'observed').classList.contains('dv-ed')).toBe(true);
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
    await expect(sent.body).toEqual({ track: TRACK, id: 'fb-0000a002', polarity: 'negative' });
  },
};

/** Two plain boxes: no hint, a row of pictures alone is a row, one file on two rows draws one url, a thumbnail opens full size. */
export const TwoBoxes = {
  name: 'Two boxes · no hint, words or pictures or both',
  render,
  play: async ({ canvasElement }) => {
    await drawn();
    await expect(canvasElement.textContent).not.toContain('desired?');
    await expect(add('desired').placeholder).toBe('Desired');
    const pictures = cell('fb-0000a007', 'observed');
    await expect(pictures.querySelectorAll('.dv-mc-thumb').length).toBe(1);
    await expect(pictures.querySelector('.dv-mc-text')).toBeNull();
    const url = (id, box) => cell(id, box).querySelector('img').getAttribute('src');
    await expect(url('fb-0000a002', 'desired')).toBe(url('fb-0000a005', 'observed'));
    await userEvent.click(pictures.querySelector('.dv-mc-thumb'));
    const big = await until(() => document.querySelector('dialog.vt-lightbox img'), 'the full-size image');
    await expect(big.src).toBe(url('fb-0000a007', 'observed'));
    await expect(editor()).toBeNull();
    await userEvent.keyboard('{Escape}');
  },
};

/** A real paste into the add row's Observed: the file goes to act/attach, the thumbnail shows in that box, the words stay. */
export const PasteAnImage = {
  name: 'Paste · an image into a box, the row names the stored file',
  render,
  play: async () => {
    const el = await drawn();
    accept();
    const files = acceptFiles();
    await userEvent.type(add('observed'), 'The total flickers');
    const event = paste(add('observed'), screenshot());
    await expect(event.defaultPrevented).toBe(true);
    await until(() => files.length === 1, 'the file sent to act/attach');
    await expect(files[0]).toEqual({ track: TRACK, name: 'Screenshot.png', type: 'image/png', size: PNG.length });
    const draft = await until(() => sheet().querySelector('tr.dv-addrow [data-add-col="observed"] .dv-ed-thumb img'), 'the thumbnail in the box');
    await expect(draft.getAttribute('src')).toContain(NAME);
    await expect(add('observed').value).toBe('The total flickers');
    await expect(sheet().querySelector('tr.dv-addrow [data-add-col="desired"] .dv-ed-thumb')).toBeNull();
    await userEvent.click(sheet().querySelector('[data-add-go]'));
    const sent = await until(() => writes()[0], 'the act/feedback write');
    await expect(sent.body).toEqual({ track: TRACK, polarity: 'negative', observed: 'The total flickers', desired: '', observed_media: [NAME] });
    await until(() => el.row(`${TRACK}/fb-1234abcd`), 'the new row');
    await until(() => rowOf('fb-1234abcd') && cell('fb-1234abcd', 'observed').querySelectorAll('.dv-mc-thumb').length === 1, 'its thumbnail');
    await expect(sheet().querySelector('tr.dv-addrow .dv-ed-thumb')).toBeNull();
  },
};

/** A picture and nothing else is a row: both boxes optional, something in one of them. */
export const PictureAlone = {
  name: 'Paste · a picture alone, no words, in Desired',
  render,
  play: async () => {
    await drawn();
    accept();
    acceptFiles();
    await userEvent.click(sheet().querySelector('[data-add-go]'));
    await expect(writes().length).toBe(0);
    paste(add('desired'), screenshot());
    await until(() => sheet().querySelector('tr.dv-addrow [data-add-col="desired"] .dv-ed-thumb'), 'the thumbnail');
    await userEvent.click(sheet().querySelector('[data-add-go]'));
    const sent = await until(() => writes()[0], 'the write');
    await expect(sent.body).toEqual({ track: TRACK, polarity: 'negative', observed: '', desired: '', desired_media: [NAME] });
  },
};

/** A box's pictures: × in an open cell takes one away, and Enter sends the box's list. */
export const EditMedia = {
  name: 'Edit · remove a picture in an open cell',
  render,
  play: async () => {
    await drawn();
    accept();
    const files = acceptFiles();
    await userEvent.click(cell('fb-0000a005', 'desired'));
    await until(() => editor(), 'an editor');
    await userEvent.keyboard('{Escape}');
    await until(() => !editor(), 'closed');
    await userEvent.click(cell('fb-0000a005', 'observed'), { coords: { x: 2, y: 2 } });
    await until(() => editor() && editor().querySelectorAll('.dv-ed-thumb').length === 1, 'the editor with its picture');
    await userEvent.click(editor().querySelector('[data-unattach]'));
    await until(() => editor().querySelectorAll('.dv-ed-thumb').length === 0, 'the picture removed');
    await expect(files.length).toBe(0);
    await userEvent.keyboard('{Enter}');
    const sent = await until(() => writes()[0], 'the edit');
    await expect(sent.body).toEqual({ track: TRACK, id: 'fb-0000a005', observed: window.VT.feedback.rowsOf(window.VT.doc, TRACK).find((r) => r.id === 'fb-0000a005').observed, observed_media: [] });
  },
};

/** Repeats and conflicts, vt state's words on both sides, in the Marks column and on the row's page; the repeat rate under the sheet. */
export const Marks = {
  name: 'Marks · said twice, a repeat of, conflicts with, the repeat rate',
  render,
  play: async ({ canvasElement }) => {
    const el = await drawn();
    await expect(el.row(`${TRACK}/fb-0000a001`).marks).toContain('said 2 times');
    await expect(el.row(`${TRACK}/fb-0000a006`).marks).toContain('repeat of fb-0000a001');
    await expect(el.row(`${TRACK}/fb-0000a007`).marks).toContain('conflicts with fb-0000a002');
    await expect(el.row(`${TRACK}/fb-0000a002`).marks).toContain('conflicts with fb-0000a007');
    const page_ = await open('fb-0000a001');
    await expect(page_.querySelector('[data-testid="vt-fb-repeats"]').textContent).toBe('said 2 times');
    await expect(page_.querySelector('[data-testid="vt-fb-repeats"]').title).toContain('2026-10-09');
    const rate = window.VT.doc.issues.repeat_rate[TRACK];
    await expect(canvasElement.querySelector('[data-testid="vt-fb-rate"]').textContent).toContain(`${rate.pct} %`);
  },
};

/** Marking by hand on the row's page: a repeat is one act/relation; a redraw between the pick and the click keeps the pick. */
export const MarkByHand = {
  name: 'Marks · by hand, on the row\'s page',
  render,
  play: async () => {
    await drawn();
    accept();
    const page_ = await open('fb-0000a003');
    await userEvent.selectOptions(page_.querySelector('[data-testid="vt-fb-mark-repeat"]'), 'fb-0000a001');
    document.activeElement.blur();
    sheet().refreshPeek();
    await userEvent.click(await until(() => sheet().querySelector('[data-testid="vt-fb-mark-repeat-save"]'), 'the save'));
    const sent = await until(() => writes()[0], 'the relation');
    await expect(sent.url).toBe('act/relation');
    await expect(sent.body).toEqual({ track: TRACK, kind: 'repeat', a: 'fb-0000a003', b: 'fb-0000a001' });
  },
};

/** A row found in a transcript: its page says so, and its link opens that point; only a scheme a record may hold. */
export const TranscriptLink = {
  name: 'Link · a mined row opens that point in the transcript',
  render,
  play: async () => {
    await drawn();
    const page_ = await open('fb-0000a006');
    const link = page_.querySelector('[data-testid="vt-fb-link"]');
    await expect(link.tagName).toBe('A');
    await expect(link.textContent).toBe('transcript');
    await expect(link.getAttribute('href')).toMatch(/^obsidian:\/\/open\?/);
    await expect(link.title).toContain('^vt-0a1b2c3d');
    await expect(link.title).toContain('branch:vt/shop-*');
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
    await expect(sent.body).toEqual({ track: TRACK, id: 'fb-0000a004', withdrawn: false });
  },
};

/** The views: each tab says its count and shows exactly its rows; the file's eight are one click each. */
export const Views = {
  name: 'Views · Table, Negative, Positive, Open, Repeated, Unlinked, By spec item, Withdrawn',
  render,
  play: async () => {
    const el = await drawn();
    await expect([...el.querySelectorAll('.dv-tab')].map((b) => b.dataset.name)).toEqual(['Table', 'Negative', 'Positive', 'Open', 'Repeated', 'Unlinked', 'By spec item', 'Withdrawn']);
    const cases = [['Negative', negative], ['Positive', (x) => !negative(x)], ['Open', (x) => x.proof.state !== 'closed'], ['Unlinked', (x) => !x.became], ['Table', () => true]];
    for (const [name, test] of cases) {
      await tab(name);
      const want = items().filter(test).map((x) => x.id).sort();
      await until(() => el.model.rows.length === want.length, `${name} has ${want.length}`);
      await expect(el.model.rows.map((r) => r.row).sort()).toEqual(want);
      await expect(el.querySelector(`.dv-tab[data-name="${name}"] .dv-tabn`).textContent).toBe(String(want.length));
    }
  },
};

/** A row as a page (data-ui CONTRACT §38): the short properties on top, Observed and Desired under their headings, written in there. */
export const RowPage = {
  name: 'Page · a row opened: short rows, then Observed and Desired',
  render,
  play: async () => {
    await drawn();
    accept();
    await open('fb-0000a003');
    const peek = sheet().querySelector('.dv-peek');
    const heads = [...peek.querySelectorAll('h2.dv-page-h')].map((h) => h.textContent);
    await expect(heads).toEqual(['Observed', 'Desired']);
    await expect(peek.querySelector('table.dv-fields [data-p="observed"]')).toBeNull();
    const area = peek.querySelector('[data-page-sec="desired"] textarea');
    await userEvent.click(area);
    await userEvent.type(area, ' Now.');
    await userEvent.click(peek.querySelector('header'));
    const sent = await until(() => writes()[0], 'the edit');
    await expect(sent.body).toEqual({ track: TRACK, id: 'fb-0000a003', desired: 'Name what failed, and the one thing to try next. Now.' });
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
    await expect(sent.body.track).toBe(TRACK);
    await expect(sent.body.name).toBe('feedback');
    await expect((sent.body.text.match(/observed: 400/g) || []).length).toBe(8);
    await expect(sent.body.text).toContain('# Vibe Tracks · the Feedback tab');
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
