// track.js + kpi-chart.js: words on the track page that misstated the data (the fix round's V-12), each measured on the
// real page over the committed synthetic bundle derived for the case: the needs banner's count ("5 open, 2 of them
// blocking", never "2 blocking · 5 open", which reads as seven) and "age unknown" when vt state's waiting.oldest is null;
// the header's "last activity (agent or producer)"; no "The adapter's tiles follow." when a producer cannot be read
// (nothing follows under PEP 0011); and an empty L0 tile that keeps its natural height beside a tall L1 column. Round 1
// found them on real tracks (rig, kincal, grasping, tycoon-crm); the data here is synthetic.
import { expect } from 'storybook/test';
import { page, derive, clone, until, HOME } from '../_shared/page.js';
import { PAGE } from '../_shared/layers.js';
import { cleanup } from '../patterns/_tabs.js';
import '@home/vendor/echarts/echarts.common.min.js';

const text = (el) => (el ? el.textContent.replace(/\s+/g, ' ').trim() : '');
/** The set with state.json and track files changed by fn({state, file}), as vt state would write them. */
function variant(set, note, fn) {
  const state = clone(set.get('state.json'));
  const files = {};
  const file = (id) => (files[`tracks/${id}.json`] = files[`tracks/${id}.json`] || clone(set.get(`tracks/${id}.json`)));
  fn({ state, file });
  return derive(set, Object.assign({ 'state.json': state }, files), note);
}
const byId = (state, id) => state.tracks.find((t) => t.id === id);
const track = (id) => (note, fn) => (args, ctx) => {
  if (window.VT.kpi && window.VT.kpi.drilldowns) delete window.VT.kpi.drilldowns[id];
  return page(ctx, (set) => ({ set: variant(set, note, fn), route: { name: 'track', id, query: {} } }));
};

export default {
  title: 'Pages/Track · Wording',
  tags: ['autodocs'],
  parameters: { ...PAGE.parameters, ...HOME, data: 'synthetic', docs: { ...HOME.docs, description: { component: 'The needs banner, the header\'s last activity, a producer that cannot be read and an empty L0 tile, each worded and sized as the data says.' } } },
  beforeEach: () => cleanup(),
};

/** 5 waiting, 2 of them blocking, none with a recorded ask time (kincal's case): the banner says it as one count and
 *  "age unknown", never no age at all. */
export const BannerAgeUnknown = {
  name: 'V-12 · 5 open, 2 of them blocking, age unknown',
  render: track('t-needs')('t-needs: 5 waiting, 2 blocking, oldest null', ({ state }) => {
    const t = byId(state, 't-needs');
    t.answer.waiting = Object.assign({}, t.answer.waiting, { count: 5, blocking: 2, oldest: null, why: '5 needs (2 blocking)' });
  }),
  play: async ({ canvasElement }) => {
    const banner = await until(() => canvasElement.querySelector('[data-testid="vt-track-needs"]'), 'the needs banner');
    await expect(text(banner)).toContain('Needs you · 5 open, 2 of them blocking');
    await expect(text(banner)).not.toMatch(/2 blocking · 5 open/);
    const age = banner.querySelector('[data-testid="vt-needs-age-unknown"]');
    await expect(text(age)).toBe('age unknown');
    await expect(age.getBoundingClientRect().width).toBeGreaterThan(0);
  },
};
/** With an oldest time, the banner shows its age and no "age unknown". */
export const BannerAge = {
  name: 'V-12 · an oldest time shows its age',
  render: track('t-needs')('as computed', () => {}),
  play: async ({ canvasElement }) => {
    const banner = await until(() => canvasElement.querySelector('[data-testid="vt-track-needs"]'), 'the needs banner');
    await expect(text(banner)).toContain('3 open, 1 of them blocking');
    await expect(banner.querySelector('[data-testid="vt-needs-age-unknown"]')).toBeNull();
    await expect(banner.querySelector('.age')).not.toBeNull();
  },
};
/** The header's time is vt state's moving.last_activity, the newest of agent time and producer writes. */
export const LastActivity = {
  name: 'V-12 · last activity (agent or producer)',
  render: track('t-claim')('as computed', () => {}),
  play: async ({ canvasElement }) => {
    const line = await until(() => canvasElement.querySelector('[data-testid="vt-track-last-activity"]'), 'the header line');
    await expect(text(line)).toMatch(/^last activity \(agent or producer\) /);
    await expect(text(canvasElement.querySelector('.pg-tsub'))).not.toContain('last action');
  },
};
/** A producer catalog that cannot be read: the reason stands alone; no "The adapter's tiles follow." (none follow). */
export const ProducerUnreadable = {
  name: 'V-12 · an unreadable producer says only why',
  // WHY t-needs (no producer of its own): the KPI document of a track the story file already drew stays cached (the
  // page keeps the last good copy on screen), so a fresh track shows the failed read itself
  render: track('t-needs')('t-needs: a vibe-kpi ref whose catalog is missing', ({ file }) => {
    file('t-needs').refs = Object.assign({}, file('t-needs').refs, { kpi: [{ folder: 'producers/gone', catalog: 'f/work/self/producers/gone/kpi_catalog.json',
      series: 'f/work/self/producers/gone/kpi_series.jsonl', runs: 'f/work/self/producers/gone/runs_table.jsonl', local_only: false }] });
  }),
  play: async ({ canvasElement }) => {
    const note = await until(() => canvasElement.querySelector('[data-testid="vtk-error"]'), 'the error note');
    await expect(text(note)).toMatch(/^The track's KPI producer could not be read: /);
    await expect(text(note)).not.toContain('tiles follow');
  },
};
/** An L0 KPI not measured yet beside eight L1 tiles (tycoon-crm's case): the L0 tile keeps its natural height, never
 *  stretched to the L1 column around its "not measured" chart. */
export const EmptyL0Height = {
  name: 'V-12 · an empty L0 tile keeps its height',
  render: track('t-claim')('t-claim: sppm latest null, 8 L1 KPIs', ({ file }) => {
    const f = file('t-claim');
    const lead = f.kpis.find((k) => k.id === 'sppm');
    lead.latest = null; lead.best = null; lead.change = null;
    const l1 = f.kpis.find((k) => k.level === 1);
    for (let i = 0; i < 6; i++) f.kpis.push(Object.assign(clone(l1), { id: `${l1.id}_copy${i}`, title: `${l1.title} · copy ${i}` }));
  }),
  play: async ({ canvasElement }) => {
    const l0 = await until(() => canvasElement.querySelector('[data-testid="vtk-l0"]'), 'the L0 tile');
    await until(() => canvasElement.querySelectorAll('[data-testid="vtk-l1"]').length >= 8, 'the L1 tiles');
    const tile = l0.getBoundingClientRect();
    const mini = l0.querySelector('[data-testid="vtk-mini"]').getBoundingClientRect();
    const column = canvasElement.querySelector('.vtk-l1s').getBoundingClientRect();
    await expect(column.height).toBeGreaterThan(tile.height + 100);
    // its own parts only: title, value line, chart, foot (at most ~130 px beyond the chart)
    await expect(tile.height).toBeLessThan(mini.height + 130);
  },
};
