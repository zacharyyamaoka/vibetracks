// decisions.js#VT.decisions.dataset(docs, opts): the Decisions tab's dataset (docs/peps/0014), drawn by the vendored
// data-ui kit with the tab's own .base, exactly as the page draws it. The data is the committed synthetic track file
// (scripts/make_decisions_fixture.py: vt state's rows over the frozen oracle's PEP headers, three memory entries and a
// report). Each play MEASURES what was drawn (rows read from the table, React Flow's own nodes and edges), never DOM
// presence alone, and holds it to the fixture's own fields, never to a second run of the dataset builder.
import { expect } from 'storybook/test';
import '@home/decisions.js';
import baseText from '@home/track-decisions.base?raw';
import doc from '../../fixtures/synthetic/decisions.vibetracks.json';
import { PART, until } from '../_shared/parts.js';
import { PHONE } from '../_shared/layers.js';

// WHY the kit by import: the page loads it from vt serve's /vendor mount (decisions.js DEC.load); Storybook has no such
// mount, and Vite serves the same vendored files from the home folder
const kit = import('@home/vendor/data-ui/data-ui.js');
const MEMORY = ['decision', 'dead_end', 'gotcha', 'convention'];

/** The same track file with `patch` applied (a story's variant). */
const variant = (patch) => Object.assign(JSON.parse(JSON.stringify(doc)), patch);

/** The page's <data-views> over a dataset: the .base parsed by the kit itself, no URL, the compact toolbar. */
function mount(data, view) {
  const root = document.createElement('div');
  root.className = 'vlm sb-part';
  root.dataset.testid = 'sb-frame';
  root.innerHTML = '<main class="main" data-area="track"><div class="page pg" style="margin:0;max-width:none"><div data-testid="sb-part"></div></div></main>';
  kit.then(async (k) => {
    await import('@home/vendor/data-ui/data-ui.css');
    const el = document.createElement('data-views');
    el.setAttribute('view', view || 'Newest first');
    el.setAttribute('toolbar', 'compact');
    el.setAttribute('no-url', '');
    el.className = 'vt-dec-views';
    el.style.setProperty('--data-height', '560px');
    el.baseText = baseText;
    el.base = k.parseBase(baseText);
    el.data = data;
    root.querySelector('[data-testid="sb-part"]').appendChild(el);
  });
  return root;
}
const dataOf = (file) => window.VT.decisions.dataset([file], { track: { id: file.id, title: 'Vibe Tracks' } });
/** The newest row by the fixture's own fields: the latest day, then the higher ref (the .base's two sort keys). */
function newest(file) {
  const rows = [...file.decisions.map((r) => ({ title: r.title, date: r.date, ref: r.ref })),
    ...file.memory.filter((m) => MEMORY.includes(m.kind)).map((m) => ({ title: m.text, date: m.ts.slice(0, 10), ref: null }))];
  return rows.sort((a, b) => (b.date || '').localeCompare(a.date || '') || (b.ref || '').localeCompare(a.ref || ''))[0];
}
const declared = (file) => file.decisions.reduce((a, r) => a + r.depends_on.length, 0)
  + file.memory.filter((m) => MEMORY.includes(m.kind)).reduce((a, m) => a + (m.builds_on || []).length + (m.supersedes ? 1 : 0), 0);

export default {
  title: 'Patterns/Decisions',
  tags: ['autodocs'],
  parameters: { ...PART, docs: { description: { component: 'The Decisions tab: a track\'s decision records (its note\'s vibe-decisions folder, read by vt state), '
    + 'the decisions, dead ends, gotchas and conventions in its memory, and its reports, as one data-ui dataset with three views: **Newest first** (a table), '
    + '**Tree** (React Flow) and **Map** (Mermaid, once data-ui reads `engine: mermaid`). An edge exists only where a record states it. `VT.decisions.dataset(docs, opts)`.' } } },
  argTypes: {
    file: { control: 'object', description: 'the track file (tracks/<id>.json): its `decisions`, `memory` and `refs.reports`', table: { type: { summary: 'TrackFile' } } },
    view: { control: 'select', options: ['Newest first', 'Tree', 'Map'], description: 'the .base view shown first' },
  },
  args: { file: doc, view: 'Newest first' },
  render: (args) => mount(dataOf(args.file), args.view),
};

export const Default = {
  name: 'Newest first',
  play: async ({ canvasElement, args }) => {
    const data = dataOf(args.file);
    // the dataset: one row per record, memory entry and report; relation lists exactly as the sources say them
    await expect(data.schema).toBe('vt-dataui-decisions/1');
    await expect(data.rows.length).toBe(args.file.decisions.length + 3 + 1);
    await expect(new Set(data.rows.map((r) => r.id)).size).toBe(data.rows.length);
    await expect(data.rows.reduce((a, r) => a + r.depends_on.length, 0)).toBe(declared(args.file));
    const dead = data.rows.find((r) => r.kind === 'dead_end');
    await expect(dead.depends_on).toEqual(['vibetracks:mem:rec-fixture-dec-0001']);
    const report = data.rows.find((r) => r.kind === 'report');
    await expect([report.title, report.date, report.ref, report.depends_on]).toEqual(['vibetracks-on-data-ui-2026-10-26.html', null, null, []]);
    // drawn: the table's first row is the newest
    // (the table is virtual: it draws the rows in view, so the count is read from its own status line)
    const first = await until(() => canvasElement.querySelector('data-views tr.dv-row[data-i="0"]'), 'the table rows');
    await expect(canvasElement.querySelector('data-views .dv-status').textContent).toContain(`${data.rows.length} of ${data.rows.length} rows`);
    await expect(first.querySelector('[data-col="title"]').textContent).toBe(newest(args.file).title);
  },
};

/** Tree: React Flow draws a node per row and an edge per declared dependency, no more. */
export const Tree = {
  args: { view: 'Tree' },
  play: async ({ canvasElement, args }) => {
    const nodes = await until(() => { const n = canvasElement.querySelectorAll('.react-flow__node'); return n.length ? n : null; }, 'the graph');
    await expect(nodes.length).toBe(args.file.decisions.length + 3 + 1);
    await expect(canvasElement.querySelectorAll('.react-flow__edge').length).toBe(declared(args.file));
    const box = canvasElement.querySelector('.react-flow').getBoundingClientRect();
    await expect(box.height > 300 && box.width > 300).toBe(true);
  },
};

/** No records declared, memory only: the decisions and dead ends alone, the decision's edges to records not shown. */
export const MemoryOnly = {
  name: 'Memory only',
  args: { file: variant({ decisions: [], refs: {} }) },
  play: async ({ canvasElement }) => {
    const rows = await until(() => { const r = canvasElement.querySelectorAll('data-views tr.dv-row[data-id]'); return r.length >= 3 ? r : null; }, 'the table rows');
    await expect([...rows].map((r) => r.querySelector('[data-col="kind"]').textContent)).toEqual(['gotcha', 'dead_end', 'decision']);
  },
};

export const Phone = {
  name: 'Phone · 390',
  ...PHONE,
  play: async ({ canvasElement }) => {
    await until(() => canvasElement.querySelector('data-views tr.dv-row[data-id]'), 'the table rows');
    const el = canvasElement.querySelector('data-views');
    await expect(el.getBoundingClientRect().width <= 400).toBe(true);
  },
};
