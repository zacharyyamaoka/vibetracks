// PEP 0018, 0020: a track's Feedback tab. Zach, 2026-10-29: "lets please add a tab for Feedback. In there is like a table:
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
import '@home/media.css';
import '@home/media.js';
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
  beforeEach: () => { const undo = cleanup(); return () => { undo(); window.VT.feedback.reset(); delete window.VT.B.attachHook; }; },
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
    await expect(open).toBe(12);   // 15 rows: 2 positive, 1 closed (fixtures/feedback/make_feedback.py with the issues table)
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
    // a producer's row: its words and its ± are editable too (an override, as `vt feedback edit` does), never its withdrawal
    const producer = rowOf(canvasElement, 'checkout:one-click-pay');
    await expect(producer.querySelector('[data-testid="vt-fb-pol"]').tagName).toBe('BUTTON');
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
    // the toggle sends the other polarity
    accept();
    await userEvent.click(plus);
    const sent = await until(() => writes()[0], 'the polarity write');
    await expect(sent.body).toEqual({ track: TRACK, id: 'fb-0000a002', polarity: 'negative' });
  },
};

/** Two plain boxes: no hint anywhere (PEP 0020), and a row of pictures alone is a row. */
export const TwoBoxes = {
  name: 'Two boxes · no hint, words or pictures or both',
  render,
  play: async ({ canvasElement }) => {
    const t = await table(canvasElement);
    await expect(t.querySelector('[data-testid="vt-fb-desired-hint"]')).toBeNull();
    await expect(canvasElement.textContent).not.toContain('desired?');
    await expect(t.querySelector('[data-testid="vt-fb-add-desired"]').placeholder).toBe('Desired');
    const pictures = rowOf(t, 'fb-0000a007');
    await expect(pictures.querySelector('[data-testid="vt-fb-cell-observed"]').textContent).toBe('—');
    await expect(pictures.querySelectorAll('.fb-observed .vt-media-tile').length).toBe(1);
    // one file, two rows: both draw the same url, the space holds one copy
    const url = (r, box) => rowOf(t, r).querySelector(`.fb-${box} img`).getAttribute('src');
    await expect(url('fb-0000a002', 'desired')).toBe(url('fb-0000a005', 'observed'));
    // a thumbnail opens full size, and a click on it never opens the cell's editor
    await userEvent.click(pictures.querySelector('.vt-media-tile'));
    const big = await until(() => document.querySelector('dialog.vt-media-lightbox img, dialog img'), 'the full-size image');
    await expect(big.getAttribute('src')).toBe(url('fb-0000a007', 'observed'));
    await expect(canvasElement.querySelector('[data-testid="vt-fb-edit"]')).toBeNull();
    await userEvent.keyboard('{Escape}');
  },
};

/** A real paste: a ClipboardEvent holding a File, into the Observed box. The file goes to act/attach, the thumbnail shows
 *  in that box, the words stay, and Add sends the name beside the words. */
export const PasteAnImage = {
  name: 'Paste · an image into a box, the row names the stored file',
  render,
  play: async ({ canvasElement }) => {
    const t = await table(canvasElement);
    accept();
    const files = acceptFiles();
    const box = t.querySelector('[data-testid="vt-fb-add-observed"]');
    await userEvent.type(box, 'The total flickers');
    const event = paste(box, screenshot());
    await expect(event.defaultPrevented).toBe(true);
    await until(() => files.length === 1, 'the file sent to act/attach');
    await expect(files[0]).toEqual({ track: TRACK, name: 'Screenshot.png', type: 'image/png', size: PNG.length });
    const draft = await until(() => canvasElement.querySelector('[data-fb-box="add"][data-box="observed"] .fb-draft img'), 'the thumbnail in the box');
    await expect(draft.getAttribute('src')).toContain(NAME);
    await expect(canvasElement.querySelector('[data-testid="vt-fb-add-observed"]').value).toBe('The total flickers');
    await expect(canvasElement.querySelector('[data-fb-box="add"][data-box="desired"] .fb-draft')).toBeNull();
    await userEvent.click(canvasElement.querySelector('[data-testid="vt-fb-add-save"]'));
    const sent = await until(() => writes()[0], 'the act/feedback write');
    await expect(sent.body).toEqual({ track: TRACK, polarity: 'negative', observed: 'The total flickers', desired: '', observed_media: [NAME] });
    const row = await until(() => rowOf(canvasElement, 'fb-1234abcd'), 'the new row');
    await expect(row.querySelectorAll('.fb-observed .vt-media-tile').length).toBe(1);
    // the box is empty again, the draft's picture gone with it
    await expect(canvasElement.querySelector('[data-fb-box="add"] .fb-draft')).toBeNull();
  },
};

/** A picture and nothing else is a row: both boxes optional, something in one of them. */
export const PictureAlone = {
  name: 'Paste · a picture alone, no words, in Desired',
  render,
  play: async ({ canvasElement }) => {
    const t = await table(canvasElement);
    accept();
    acceptFiles();
    await userEvent.click(t.querySelector('[data-testid="vt-fb-add-save"]'));
    await expect(writes().length).toBe(0);          // nothing in either box: nothing sent
    paste(await until(() => canvasElement.querySelector('[data-testid="vt-fb-add-desired"]'), 'the box'), screenshot());
    await until(() => canvasElement.querySelector('[data-fb-box="add"][data-box="desired"] .fb-draft'), 'the thumbnail');
    await userEvent.click(canvasElement.querySelector('[data-testid="vt-fb-add-save"]'));
    const sent = await until(() => writes()[0], 'the write');
    await expect(sent.body).toEqual({ track: TRACK, polarity: 'negative', observed: '', desired: '', desired_media: [NAME] });
  },
};

/** Editing a box's pictures: a paste into an open cell adds one, × takes one away, and leaving sends the box's list. */
export const EditMedia = {
  name: 'Edit · add and remove a picture in an open cell',
  render,
  play: async ({ canvasElement }) => {
    const t = await table(canvasElement);
    accept();
    const files = acceptFiles();
    await userEvent.click(rowOf(t, 'fb-0000a005').querySelector('[data-testid="vt-fb-cell-observed"]'));
    const input = await until(() => canvasElement.querySelector('[data-testid="vt-fb-edit"]'), 'the editor');
    await expect(canvasElement.querySelectorAll('[data-fb-box="edit"] .fb-draft').length).toBe(1);
    await userEvent.click(canvasElement.querySelector('[data-fb-box="edit"] .fb-unattach'));
    await until(() => canvasElement.querySelectorAll('[data-fb-box="edit"] .fb-draft').length === 0, 'the picture removed');
    await expect(canvasElement.querySelector('[data-testid="vt-fb-edit"]')).not.toBeNull();  // × kept the cell open
    await expect(files.length).toBe(0);
    await userEvent.keyboard('{Enter}');
    const sent = await until(() => writes()[0], 'the edit');
    await expect(sent.body).toEqual({ track: TRACK, id: 'fb-0000a005', observed_media: [] });
    await expect(input).toBeDefined();
  },
};

/** Repeats and conflicts, vt state's words on both sides: the anchor says how many times, the later row names it, a conflict
 *  shows on both rows, and the head says the repeat rate. */
export const Marks = {
  name: 'Marks · said twice, a repeat of, conflicts with, the repeat rate',
  render,
  play: async ({ canvasElement }) => {
    const t = await table(canvasElement);
    const anchor = rowOf(t, 'fb-0000a001');
    await expect(anchor.querySelector('[data-testid="vt-fb-repeats"]').textContent).toBe('said 2 times');
    await expect(anchor.querySelector('[data-testid="vt-fb-repeats"]').title).toContain('2026-10-09');
    const later = rowOf(t, 'fb-0000a006');
    await expect(later.querySelector('[data-testid="vt-fb-repeat-of"]').textContent).toBe('repeat of fb-0000a001');
    for (const [id, other] of [['fb-0000a007', 'fb-0000a002'], ['fb-0000a002', 'fb-0000a007']]) {
      await expect(rowOf(t, id).querySelector('[data-testid="vt-fb-conflict"]').textContent).toBe(`conflicts with ${other}`);
    }
    const rate = window.VT.doc.issues.repeat_rate[TRACK];
    const head = canvasElement.querySelector('[data-testid="vt-fb-rate"]');
    await expect(head.textContent).toContain(`${rate.pct} %`);
    await expect(head.textContent).toContain(`${rate.repeats} of ${rate.rows}`);
    await expect(rate.repeats).toBe(1);
  },
};

/** Marking by hand: Mark opens a row under the row; a repeat and a conflict are one act/relation each. */
export const MarkByHand = {
  name: 'Marks · by hand, a repeat and a conflict with a spec item',
  render,
  play: async ({ canvasElement }) => {
    const t = await table(canvasElement);
    accept();
    await userEvent.click(rowOf(t, 'fb-0000a003').querySelector('[data-testid="vt-fb-mark"]'));
    const marker = await until(() => canvasElement.querySelector('[data-testid="vt-fb-marker"]'), 'the marker');
    await userEvent.selectOptions(marker.querySelector('[data-testid="vt-fb-mark-repeat"]'), 'fb-0000a001');
    // WHY a redraw here: a push redraws the table between a pick and its click (found on the live page, where it lost the pick)
    document.activeElement.blur();
    window.VT.render();
    await userEvent.click(await until(() => canvasElement.querySelector('[data-testid="vt-fb-mark-repeat-save"]'), 'the save'));
    const sent = await until(() => writes()[0], 'the relation');
    await expect(sent.url).toBe('act/relation');
    await expect(sent.body).toEqual({ track: TRACK, kind: 'repeat', a: 'fb-0000a003', b: 'fb-0000a001' });
  },
};

/** A row found in a transcript: its source says so, and its link opens that point; only a scheme a record may hold. */
export const TranscriptLink = {
  name: 'Link · a mined row opens that point in the transcript',
  render,
  play: async ({ canvasElement }) => {
    const t = await table(canvasElement);
    const link = rowOf(t, 'fb-0000a006').querySelector('[data-testid="vt-fb-link"]');
    await expect(link.tagName).toBe('A');
    await expect(link.textContent).toBe('transcript');
    await expect(link.getAttribute('href')).toMatch(/^obsidian:\/\/open\?/);
    await expect(link.title).toContain('^vt-0a1b2c3d');
    await expect(link.title).toContain('branch:vt/shop-*');
    await expect(rowOf(t, 'fb-0000a001').querySelector('[data-testid="vt-fb-link"]')).toBeNull();
  },
};

/** The way back: a withdrawn row is one chip away, and Put back sends withdrawn: false. */
export const Restore = {
  name: 'Withdrawn · a row put back',
  render,
  play: async ({ canvasElement }) => {
    await table(canvasElement);
    accept();
    const chip = [...canvasElement.querySelectorAll('[data-testid="vt-fb-filter"]')].find((b) => b.textContent.trim().startsWith('Withdrawn'));
    await expect(chip.querySelector('.faint').textContent).toBe('1');
    await userEvent.click(chip);
    const button = await until(() => canvasElement.querySelector('[data-testid="vt-fb-restore"]'), 'Put back');
    await expect(canvasElement.querySelector('[data-testid="vt-fb-withdrawn-row"]').dataset.id).toBe('fb-0000a004');
    await userEvent.click(button);
    const sent = await until(() => writes()[0], 'the write');
    await expect(sent.body).toEqual({ track: TRACK, id: 'fb-0000a004', withdrawn: false });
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
