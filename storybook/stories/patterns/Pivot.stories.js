// <vt-pivot> (vibetracks/home/static/pivot.js): the facet × facet pivot over the raw run table, on Perspective.
// Plays are the acceptance: cells equal Σnum/Σden computed here by hand from the fixture; rung order by default;
// sort by value; collapsed to one row per group, one expanded; "—" for not measured, never 0; 390 px scrolls inside;
// maximize fills the view with frozen headers and row labels, Esc leaves it (after a card), and the hash restores it.
import { expect, userEvent, waitFor } from 'storybook/test';
import '@home/vendor/perspective/css/pro.css';
import '@home/cards.css';
import '@home/pivot.css';
import '@home/cards.js';
import '@home/pivot.js';
import serverWasm from '@home/vendor/perspective/wasm/perspective-server.wasm?url';
import runs from '../../fixtures/synthetic/pivot-runs.json';
import facetsFixture from '../../fixtures/synthetic/facets.json';
import { facetsWithUrls } from './_facets.js';

// WHY the engine is imported here: Vite must see the vendored files to serve their ../wasm siblings; the home loads
// the very same files from ../vendor (the /vendor mount) with import(). Same bytes, two hosts.
window.VT.pivot.engine.serverWasm = serverWasm;
window.VT.pivot.engine.load = () => Promise.all([
  import('@home/vendor/perspective/cdn/perspective.js'),
  import('@home/vendor/perspective/cdn/perspective-viewer.js'),
  import('@home/vendor/perspective/cdn/perspective-viewer-datagrid.js'),
]);

const FACETS = facetsWithUrls(facetsFixture);
const KPI_OPTIONS = ['sppm', 'success_rate', 'compute_mean_s'];
const DIMS = ['model.group,model', 'model', 'tier,env', 'env.group,env', 'env', 'tier', 'model.group', 'env,model', 'tier,seed', 'bench_version'];

export default {
  title: 'Patterns/Pivot',
  tags: ['autodocs'],
  parameters: { home: false, docs: { description: { component: 'A facet × facet pivot over the raw run table (docs/peps/0005). Engine: Perspective 5.6.0 (Apache-2.0), vendored. Each cell is Σnum / Σden over its runs (a weighted mean weighted by the denominator). Default order is the catalog rung order; collapsed to one row per family; sort by value; ⤢ (or f) maximizes with Perspective\'s field sidebar; Full screen uses the Fullscreen API.' } } },
  argTypes: {
    kpi: { control: 'select', options: KPI_OPTIONS, description: 'The KPI in every cell (ratio of sums)' },
    rows: { control: 'select', options: DIMS, description: 'Row hierarchy (comma-separated dims; <facet>.group is the catalog roll-up parent)' },
    columns: { control: 'select', options: DIMS, description: 'Column hierarchy' },
    sort: { control: 'inline-radio', options: ['order', 'desc', 'asc'], description: 'Rung order, or by value' },
    sortBy: { control: 'text', description: 'Column path to sort by, joined by | (empty: the row total)' },
    expanded: { control: 'boolean', description: 'Expand every group (default: collapsed to one row per top group)' },
    maximized: { control: 'boolean', description: 'The in-app maximized view' },
    width: { control: { type: 'range', min: 360, max: 1440, step: 10 }, description: 'Frame width (px)' },
    nullShare: { control: { type: 'range', min: 0, max: 0.98, step: 0.02 }, description: 'Share of runs dropped (more "not measured" cells)' },
  },
  args: { kpi: 'success_rate', rows: 'model.group,model', columns: 'tier,env', sort: 'order', sortBy: '', expanded: false, maximized: false, width: 1240, nullShare: 0 },
};

/** Every n-th run kept, deterministic: a sparse table with many not-measured cells. */
function thin(share) {
  if (!share) return runs;
  const keep = Math.max(1, Math.round(1 / (1 - share)));
  return runs.filter((_, i) => i % keep === 0);
}

function render(args) {
  const frame = document.createElement('div');
  frame.className = 'sb-pad';
  frame.style.maxWidth = `${args.width}px`;
  frame.style.boxSizing = 'border-box';
  frame.dataset.testid = 'pivot-frame';
  const el = document.createElement('vt-pivot');
  el.setAttribute('kpi', args.kpi);
  el.setAttribute('rows', args.rows);
  el.setAttribute('columns', args.columns);
  if (args.sort && args.sort !== 'order') el.setAttribute('sort', args.sort);
  if (args.sortBy) el.setAttribute('sort-by', args.sortBy);
  if (args.expanded) el.setAttribute('expand', 'all');
  if (args.maximized) el.setAttribute('maximized', '');
  el.data = { runs: thin(args.nullShare), facets: FACETS };
  frame.appendChild(el);
  frame.insertAdjacentHTML('beforeend', '<div class="sb-fixture">fixture: synthetic (pivot-runs.json, 3,000 runs)</div>');
  return frame;
}

// ------------------------------------------------------------------ helpers the plays share
const grid = (el) => el.viewer.querySelector('perspective-viewer-datagrid').shadowRoot.querySelector('regular-table');
async function ready(canvas) {
  const el = canvas.querySelector('vt-pivot');
  await waitFor(() => expect(el.dataset.state).toBe('ready'), { timeout: 20000 });
  await waitFor(() => expect(grid(el).querySelector('tbody td[data-col]')).not.toBeNull(), { timeout: 5000 });
  await quiet(el);
  return el;
}
/** Resolves once the grid has not changed for three frames running. WHY: the datagrid draws in batches (a column at a
    time, awaiting the view between them), and a resize after the first draw starts another; a play that reads the
    grid mid-draw sees cells its paint has not reached (Oct 14, under load ~45: a sorted cell missing, 8 of 17 rows). */
function quiet(el) {
  const table = grid(el);
  return new Promise((resolve) => {
    let still = 0;
    const seen = new MutationObserver(() => { still = 0; });
    seen.observe(table, { subtree: true, childList: true, attributes: true, characterData: true });
    const tick = () => { if (++still >= 3) { seen.disconnect(); resolve(); } else requestAnimationFrame(tick); };
    requestAnimationFrame(tick);
  });
}
/** Runs an action and resolves once the draw it causes has finished and the grid has settled (vt-pivot-drawn, then
    quiet): the pivot's own signal, never a guess at how long a draw takes on a busy machine. */
async function after(el, action) {
  const done = drawn(el);
  await action();
  await done;
  await quiet(el);
}
const bodyLabels = (el) => [...grid(el).querySelectorAll('tbody tr')].map((tr) => {
  const th = [...tr.querySelectorAll('th')].pop();
  return th ? th.textContent.trim() : '';
});
const cell = (el, row, col) => grid(el).querySelector(`td[data-row="${row}"][data-col="${col}"]`);
const group = (id) => FACETS.model[id] && FACETS.model[id].group;
const FAMILIES = [...new Set(Object.values(FACETS.model).map((m) => m.group))];
/** Σ over the runs matching a predicate, computed here from the fixture (independent of pivot.js). */
function sum(pred) {
  const out = { successes: 0, attempts: 0, compute: 0, n: 0 };
  for (const r of runs) if (pred(r)) { out.successes += r.metrics.successes; out.attempts += r.metrics.attempts; out.compute += r.metrics.compute_s_sum; out.n += 1; }
  return out;
}
const pct = (x) => `${(x * 100).toFixed(1)}%`;
const drawn = (el) => new Promise((resolve) => el.addEventListener('vt-pivot-drawn', resolve, { once: true }));
const pause = (ms) => new Promise((r) => setTimeout(r, ms));
// WHY axe skips Perspective's settings panel in the maximized stories: it is the vendor's own DOM (ul > div lists,
// controls it renders and re-renders itself); pivot.js names its unlabeled controls (_labelSidebar), and everything of
// ours, the grid included, stays under axe at 'error'.
const VENDOR_SIDEBAR = { a11y: { context: { exclude: [{ fromShadowDom: ['perspective-viewer', '#settings_panel'] }] } } };

function leaveMaximized(el) {
  if (el.maximized) el.maximize(false);
  if (location.hash.includes('pivot=')) history.replaceState(null, '', location.pathname + location.search);
}

/** Default: model family → model by tier → environment, every group open, in rung order. */
export const RungOrder = {
  name: 'Default · rung order',
  args: { expanded: true },
  render,
  play: async ({ canvasElement }) => {
    const el = await ready(canvasElement);
    // rung order: the catalog's `order`, not the alphabet (conv-* would lead alphabetically)
    const models = bodyLabels(el).filter((t) => FACETS.model[t]);
    await expect(models.slice(0, 5)).toEqual(['heur-a', 'heur-b', 'heur-c', 'conv-s', 'conv-m']);
    const envs = [...grid(el).querySelectorAll('thead th[data-entity^="env:"]')].map((th) => th.textContent.trim());
    await expect(envs.slice(0, 5)).toEqual(['t0/single-box', 't0/two-boxes', 't0/cylinder', 't0/flat-card', 't0/mug']);
    await expect(bodyLabels(el)[0]).toBe('All runs');

    // correctness: three cells and two roll-up rows (plus the all-runs row), Σsuccesses / Σattempts by hand
    const cases = [
      ['Conv net › conv-m', 'T0 › t0/mug', (r) => r.facets.model === 'conv-m' && r.facets.env === 't0/mug'],
      ['Heuristic › heur-a', 'T1 › t1/bin-5', (r) => r.facets.model === 'heur-a' && r.facets.env === 't1/bin-5'],
      ['Diffusion › diff-l', 'T0 › t0/cylinder', (r) => r.facets.model === 'diff-l' && r.facets.env === 't0/cylinder'],
      ['Conv net', 'T0 › t0/single-box', (r) => group(r.facets.model) === 'Conv net' && r.facets.env === 't0/single-box'],   // roll-up row
      ['Diffusion', 'T1 › t1/bin-10', (r) => group(r.facets.model) === 'Diffusion' && r.facets.env === 't1/bin-10'],     // roll-up row
      ['', 'T0 › t0/two-boxes', (r) => r.facets.env === 't0/two-boxes'],                                                  // the all-runs row
    ];
    for (const [row, col, pred] of cases) {
      const s = sum(pred);
      await expect(s.n).toBeGreaterThan(0);
      const td = cell(el, row, col);
      await expect(td, `${row} × ${col}`).not.toBeNull();
      await expect(td.textContent).toBe(pct(s.successes / s.attempts));
      await expect(td.dataset.n).toBe(String(s.n));
      await expect(td.title).toContain(`${s.n} run`);
    }
    // the same cell under the two other KPIs: 60 Σs / Σcompute, and Σcompute / Σattempts
    const s = sum(cases[0][2]);
    await after(el, () => el.setAttribute('kpi', 'sppm'));
    await waitFor(() => expect(cell(el, cases[0][0], cases[0][1]).textContent).toBe((60 * s.successes / s.compute).toFixed(1)));
    await after(el, () => el.setAttribute('kpi', 'compute_mean_s'));
    await waitFor(() => expect(cell(el, cases[0][0], cases[0][1]).textContent).toBe((s.compute / s.attempts).toFixed(2)));
  },
};

/** Sorted by value, highest first: models (flat) by their T1 success rate; a header click re-sorts. */
export const SortedDesc = {
  name: 'Sorted · highest first',
  args: { rows: 'model', sort: 'desc', sortBy: 'T1' },
  render,
  play: async ({ canvasElement }) => {
    const el = await ready(canvasElement);
    const rate = (id) => { const s = sum((r) => r.facets.model === id && r.facets.tier === 'T1'); return s.attempts ? s.successes / s.attempts : null; };
    const ranked = Object.keys(FACETS.model).filter((id) => rate(id) != null).sort((a, b) => rate(b) - rate(a));
    const labels = bodyLabels(el).slice(1);
    await expect(labels[0]).toBe(ranked[0]);   // the max value first
    await expect(labels.slice(0, ranked.length)).toEqual(ranked);
    await expect(cell(el, ranked[0], 'T1 › t1/bin-5')).not.toBeNull();
    await expect(grid(el).querySelector('thead th[data-sorted="desc"]').textContent.trim()).toBe('T1');
    // a click on another column header sorts by it (highest first), a second click flips it
    await after(el, () => userEvent.click(grid(el).querySelector('thead th[data-entity="env:t0/mug"]')));
    await waitFor(() => expect(el.getAttribute('sort-by')).toBe('T0|t0/mug'));
    const mugRate = (id) => { const m = sum((r) => r.facets.model === id && r.facets.env === 't0/mug'); return m.attempts ? m.successes / m.attempts : -1; };
    const best = Object.keys(FACETS.model).sort((a, b) => mugRate(b) - mugRate(a))[0];
    await waitFor(() => expect(bodyLabels(el)[1]).toBe(best));
    await after(el, () => userEvent.click(grid(el).querySelector('thead th[data-entity="env:t0/mug"]')));
    await waitFor(() => expect(el.getAttribute('sort')).toBe('asc'));
  },
};

/** The default: one roll-up row per model family. */
export const CollapsedRollup = {
  name: 'Collapsed · roll-up (default)',
  render,
  play: async ({ canvasElement }) => {
    const el = await ready(canvasElement);
    await waitFor(() => expect(bodyLabels(el)).toEqual(['All runs', ...FAMILIES]));
    // a roll-up row is the family's Σ over all its models' runs
    const s = sum((r) => group(r.facets.model) === 'Point transformer' && r.facets.env === 't0/mug');
    await expect(cell(el, 'Point transformer', 'T0 › t0/mug').textContent).toBe(pct(s.successes / s.attempts));
  },
};

/** One family expanded inside the collapsed view: exactly that family's models appear, and stay on a KPI switch. */
export const OneGroupExpanded = {
  name: 'Collapsed · one family expanded',
  render,
  play: async ({ canvasElement }) => {
    const el = await ready(canvasElement);
    await waitFor(() => expect(bodyLabels(el)).toEqual(['All runs', ...FAMILIES]));
    const toggle = [...grid(el).querySelectorAll('tbody th.psp-tree-label')].find((th) => th.textContent.trim() === 'Diffusion');
    await expect(toggle.getAttribute('aria-expanded')).toBe('false');
    await after(el, () => userEvent.click(toggle));
    const diffusion = Object.values(FACETS.model).filter((m) => m.group === 'Diffusion').map((m) => m.id);
    await waitFor(() => expect(bodyLabels(el)).toEqual(['All runs', ...FAMILIES, ...diffusion]));
    await after(el, () => el.setAttribute('kpi', 'sppm'));
    await waitFor(() => expect(bodyLabels(el)).toEqual(['All runs', ...FAMILIES, ...diffusion]));
    await after(el, () => userEvent.click(canvasElement.querySelector('[data-act="expand"]')));
    await waitFor(() => expect(bodyLabels(el).length).toBe(1 + FAMILIES.length + Object.keys(FACETS.model).length));
    await after(el, () => userEvent.click(canvasElement.querySelector('[data-act="collapse"]')));
    await waitFor(() => expect(bodyLabels(el)).toEqual(['All runs', ...FAMILIES]));
  },
};

/** Sparse data: most cells not measured. They read "—" and say so on hover; never 0. */
export const ManyNulls = {
  name: 'Many not measured',
  args: { nullShare: 0.96, expanded: true },
  render,
  play: async ({ canvasElement }) => {
    const el = await ready(canvasElement);
    const cells = [...grid(el).querySelectorAll('tbody td[data-col]')];
    const empty = cells.filter((td) => td.textContent === '—');
    await expect(empty.length).toBeGreaterThan(cells.length / 3);
    for (const td of empty) {
      await expect(td.title).toMatch(/^not measured/);
      await expect(td.dataset.n).toBe('0');
    }
    await expect(cells.some((td) => /^0(\.0+)?%?$/.test(td.textContent))).toBe(false);
  },
};

/** 390 px: the page does not scroll sideways; the pivot scrolls inside its own box. */
export const Narrow = {
  name: '390 px',
  args: { width: 390 },
  render,
  play: async ({ canvasElement }) => {
    const el = await ready(canvasElement);
    const frame = canvasElement.querySelector('[data-testid="pivot-frame"]');
    await expect(frame.scrollWidth).toBeLessThanOrEqual(390);
    await expect(el.getBoundingClientRect().width).toBeLessThanOrEqual(390);
    const scroller = grid(el);
    await expect(scroller.scrollWidth).toBeGreaterThan(scroller.clientWidth);   // the grid itself scrolls
  },
};

/** Hovering a model header shows its card (title + image); Esc hides it. */
export const HeaderCard = {
  name: 'Header hover card',
  args: { expanded: true },
  render,
  play: async ({ canvasElement }) => {
    const el = await ready(canvasElement);
    const th = grid(el).querySelector('tbody th[data-entity="model:conv-m"]');
    await expect(th).not.toBeNull();
    await userEvent.hover(th);
    await pause(400);
    const card = document.querySelector('[data-testid="vt-hover-card"]');
    await waitFor(() => expect(card.hidden).toBe(false));
    await expect(card.textContent).toContain('Conv M');
    // the image's own decode, not a time budget (a busy machine fetches and decodes it late)
    await card.querySelector('img').decode().catch(() => {});
    await expect(card.querySelector('img').naturalWidth).toBeGreaterThan(0);
    await userEvent.keyboard('{Escape}');
    await expect(card.hidden).toBe(true);
    await userEvent.unhover(th);
  },
};

/** A catalog of the model families themselves (the `model.group` facet a producer may declare beside its models). */
const GROUP_FACETS = { ...FACETS, 'model.group': Object.fromEntries(FAMILIES.map((f) => [f, { title: `${f} family`, summary: `Every ${f.toLowerCase()} model on the bench, rolled up.`, image: null, page: null }])) };
/** Resolves when the hover card shows for `entity` (a MutationObserver on the card, no time budget). */
function cardFor(entity) {
  const shown = () => document.querySelector(`[data-testid="vt-hover-card"]:not([hidden])[data-for="${entity}"]`);
  return new Promise((resolve) => {
    if (shown()) return resolve(shown());
    const seen = new MutationObserver(() => { if (shown()) { seen.disconnect(); resolve(shown()); } });
    seen.observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ['hidden', 'data-for'] });
  });
}
/** Only a mousemove reaches the header, no mouseover: what Chromium sends when the pointer crosses from one header
    cell to the next inside the datagrid's shadow tree (seen on the real Results pivot, Oct 14). */
function glide(th) {
  const r = th.getBoundingClientRect();
  th.dispatchEvent(new MouseEvent('mousemove', { bubbles: true, composed: true, clientX: r.left + 8, clientY: r.top + r.height / 2 }));
}

/** Collapsed: an environment column header and a model-family row header each wear a hover card, and the card follows
    the pointer from header to header even when the browser sends no mouseover between them. */
export const CollapsedHeaderCards = {
  name: 'Header hover cards · collapsed',
  args: { rows: 'model.group,model', columns: 'tier,env', expanded: false },
  render: (args) => {
    const frame = render(args);
    frame.querySelector('vt-pivot').data = { runs: thin(args.nullShare), facets: GROUP_FACETS };
    return frame;
  },
  play: async ({ canvasElement }) => {
    const el = await ready(canvasElement);
    const card = () => document.querySelector('[data-testid="vt-hover-card"]:not([hidden])');
    const env = grid(el).querySelector('thead th[data-entity^="env:"]');
    const family = grid(el).querySelector('tbody th[data-entity="model.group:Conv net"]');
    await expect(env).not.toBeNull();
    await expect(family).not.toBeNull();
    // the 300 ms show delay is the card's own (the live check times it on real data: under 600 ms); here only the path
    // is under test: one mousemove, no mouseover, shows the card for the header under the pointer
    const delay = window.VT.cards.delay;
    window.VT.cards.delay = 0;
    try {
      for (const th of [env, family]) {
        const shown = cardFor(th.getAttribute('data-entity'));
        glide(th);
        await shown;
      }
    } finally { window.VT.cards.delay = delay; }
    await expect(card().textContent).toContain('Conv net family');
    // a family named after a model with no group entry of its own reads that model's entry (real grasping: "M2.hill")
    await expect(window.VT.cards.lookup('model.group:conv-m').title).toBe(FACETS.model['conv-m'].title);
    await userEvent.keyboard('{Escape}');
    await expect(card()).toBeNull();
  },
};

/** Maximized: fills the view, field sidebar open, headers and row labels frozen while the body scrolls. */
export const Maximized = {
  name: 'Maximized · frozen headers',
  args: { rows: 'env,model', columns: 'tier,seed', expanded: true, maximized: true },
  parameters: VENDOR_SIDEBAR,
  render,
  play: async ({ canvasElement }) => {
    const el = await ready(canvasElement);
    try {
      const box = el.getBoundingClientRect();
      await expect(box.width).toBeGreaterThanOrEqual(0.98 * window.innerWidth);
      await expect(box.height).toBeGreaterThanOrEqual(0.98 * window.innerHeight);
      await expect(location.hash).toContain('pivot=max');
      await waitFor(async () => expect((await el.viewer.save()).settings).toBe(true));   // the field sidebar
      const table = grid(el);
      const header = () => table.querySelector('thead tr').getBoundingClientRect().top;
      // a model row's label (depth 2: "env › model"), compared with another model row's label after the scroll
      const label = () => [...table.querySelectorAll('tbody th[data-row]')].find((th) => th.dataset.row.split(' › ').length === 2).getBoundingClientRect().left;
      const [top0, left0] = [header(), label()];
      table.scrollTop = 2000;
      table.scrollLeft = 2000;
      await pause(250);
      await expect(table.scrollTop).toBeGreaterThanOrEqual(2000);
      await expect(table.scrollLeft).toBeGreaterThan(0);
      await expect(Math.abs(header() - top0)).toBeLessThanOrEqual(1);
      await expect(Math.abs(label() - left0)).toBeLessThanOrEqual(1);
      // Esc leaves the maximized view (no card showing)
      await userEvent.keyboard('{Escape}');
      await waitFor(() => expect(el.maximized).toBe(false));
      await expect(location.hash).not.toContain('pivot=');
    } finally { leaveMaximized(el); }
  },
};

/** Esc order: the card first, then the maximized view. And f toggles maximize while the pointer is over the pivot. */
export const EscOrder = {
  name: 'Maximized · Esc order and f',
  args: { expanded: true },
  parameters: VENDOR_SIDEBAR,
  render,
  play: async ({ canvasElement }) => {
    const el = await ready(canvasElement);
    try {
      await userEvent.hover(el.querySelector('.vtp-bar'));
      await userEvent.keyboard('f');
      await waitFor(() => expect(el.maximized).toBe(true));
      await drawn(el).catch(() => {});
      const th = grid(el).querySelector('tbody th[data-entity="model:conv-m"]');
      await userEvent.hover(th);
      await pause(400);
      const card = document.querySelector('[data-testid="vt-hover-card"]');
      await waitFor(() => expect(card.hidden).toBe(false));
      await userEvent.keyboard('{Escape}');
      await expect(card.hidden).toBe(true);
      await expect(el.maximized).toBe(true);   // the card took that Esc
      await userEvent.keyboard('{Escape}');
      await waitFor(() => expect(el.maximized).toBe(false));
    } finally { leaveMaximized(el); }
  },
};

/** A link (or reload) with pivot=max in the hash opens the pivot maximized, with its view state. */
export const FromHash = {
  name: 'Maximized · restored from the hash',
  args: { sort: 'desc' },
  parameters: VENDOR_SIDEBAR,
  render: (args) => {
    history.replaceState(null, '', `${location.pathname}${location.search}#/track/fixture?pivot=max`);
    return render(args);
  },
  play: async ({ canvasElement }) => {
    const el = await ready(canvasElement);
    try {
      await expect(el.maximized).toBe(true);
      await expect(el.getBoundingClientRect().width).toBeGreaterThanOrEqual(0.98 * window.innerWidth);
      await expect(el.sort).toBe('desc');
      await userEvent.click(el.querySelector('[data-act="maximize"]'));
      await waitFor(() => expect(el.maximized).toBe(false));
      await expect(location.hash).toBe('#/track/fixture');
      await expect(el.sort).toBe('desc');   // the view state carried out
    } finally { leaveMaximized(el); }
  },
};

// ------------------------------------------------------------------ V-02: a catalog with no aggregate KPI
// WHY these two: a rig-like track whose catalog declares no KPI with an aggregate (results.js passes kpis: []) threw
// "Cannot read properties of undefined (reading 'id')" in _toolbar, so a real track's runs could not be viewed. The pivot
// still pivots the rows it was given, by a count of runs labelled "from rows"; never a grasp-bench KPI it was not given.
const RIG_RUNS = Array.from({ length: 30 }, (_, i) => ({
  schema: 'vt-run/1', run_id: `syn-${i}`, t: new Date(Date.parse('2026-07-28T10:00:00Z') + i * 3600000).toISOString(),
  facets: { deployment: ['bench-a', 'bench-b', 'arm-c'][i % 3], backend: i % 4 ? 'sim' : 'hardware' },
  metrics: { real_runs: i % 4 ? 0 : 2, sim_runs: 5 },
}));
const renderNoAggregate = (runsIn) => (args) => {
  const frame = document.createElement('div');
  frame.className = 'sb-pad';
  frame.style.maxWidth = `${args.width}px`;
  const el = document.createElement('vt-pivot');
  // the Results tab's own attributes (results.js makePivot): rows and columns this run table does not carry
  el.setAttribute('rows', 'model.group,model');
  el.setAttribute('columns', 'env.group,env');
  el.data = { runs: runsIn, facets: {}, kpis: [] };
  frame.appendChild(el);
  frame.insertAdjacentHTML('beforeend', `<div class="sb-fixture">fixture: synthetic (${runsIn.length} runs, no aggregate KPI)</div>`);
  return frame;
};
/** No KPI declares an aggregate: the pivot counts runs per cell, from rows; no error element is drawn. */
export const NoAggregate = {
  name: 'No aggregate KPI · counts runs',
  render: renderNoAggregate(RIG_RUNS),
  play: async ({ canvasElement }) => {
    const el = canvasElement.querySelector('vt-pivot');
    await waitFor(() => expect(['ready', 'error']).toContain(el.dataset.state), { timeout: 20000 });
    // measured, not DOM presence: no error box takes any room
    const err = canvasElement.querySelector('.vtp-err');
    await expect(err ? err.getBoundingClientRect().height : 0).toBe(0);
    await expect(el.dataset.state).toBe('ready');
    await waitFor(() => expect(grid(el).querySelector('tbody td[data-col]')).not.toBeNull(), { timeout: 5000 });
    await quiet(el);
    await expect(canvasElement.querySelector('[data-ctl="meta"]').textContent).toBe('30 runs');
    await expect(canvasElement.querySelector('[data-ctl="formula"]').textContent).toMatch(/count of runs.*from rows/i);
    // the all-runs row: each column's count equals the runs counted here by hand from the fixture
    const td = grid(el).querySelector('tbody tr.vtp-total td[data-col="sim"]');
    await expect(td).not.toBeNull();
    await expect(td.textContent).toBe(String(RIG_RUNS.filter((r) => r.facets.backend === 'sim').length));
  },
};
/** No facets at all (a one-run producer): the pivot still draws, one row per run, and says "1 run". */
export const NoFacets = {
  name: 'No aggregate KPI · no facets',
  render: renderNoAggregate([{ schema: 'vt-run/1', run_id: 'only-run', t: '2026-10-08T20:15:25Z', facets: {}, metrics: { rows: 348 } }]),
  play: async ({ canvasElement }) => {
    const el = canvasElement.querySelector('vt-pivot');
    await waitFor(() => expect(['ready', 'error']).toContain(el.dataset.state), { timeout: 20000 });
    const err = canvasElement.querySelector('.vtp-err');
    await expect(err ? err.getBoundingClientRect().height : 0).toBe(0);
    await expect(el.dataset.state).toBe('ready');
    await expect(canvasElement.querySelector('[data-ctl="meta"]').textContent).toBe('1 run');
  },
};
