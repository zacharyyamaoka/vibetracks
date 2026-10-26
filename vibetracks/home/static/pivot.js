/* <vt-pivot> · a facet × facet pivot over the raw run table (lane P, 2026-10-14; docs/peps/0005).

   Zach, Oct 14: "I would like more control over this pivot table ... show rollups ... collapse all the dimensions to
   one, and then it rolls up, and then I can selectively expand certain groups ... sort in descending/ascending order
   of values ... I feel like I am kind of having to reinvent the wheel here". "I don't like how the pivot table takes so
   long to load." And: "a button that could make it expand to full screen so it feels more like google docs, with a
   frozen top bar, and side bars etc."

   ENGINE (the stock part): Perspective 5.6.0 (Apache-2.0; @perspective-dev/*, formerly @finos/perspective), vendored
   under static/vendor/perspective and served by the /vendor mount (vibetracks/home/vendor.py). Its WebAssembly engine
   groups, splits, filters, sorts and aggregates; its datagrid (regular-table) draws the tree with stock collapse /
   expand, frozen headers and row labels, and virtual scrolling; its settings panel is the field sidebar when the pivot
   is maximized. This file maps the run table onto it, draws a calm toolbar, and paints cells and headers (formats,
   "—", data-entity for the hover cards). The host may replace the loader: VT.pivot.engine.load = () => Promise<[
   perspective, viewer, datagrid modules]> and VT.pivot.engine.serverWasm = <url> (Storybook imports the same vendored
   files through Vite).

   CONTRACT
     Data:      el.data = {runs: [vt-run/1], facets?: {facet: {id: vt-facet-catalog/1 entry}}, kpis?: [KPI], labels?}
                or attribute track="<id>": GET ../kpi/runs?track= and ../kpi/facets?track= (via VT.cards when loaded).
     KPI:       {id, title, unit, num, den, times, decimals, percent?, direction} — a ratio of sums, Σnum/Σden × times.
     Attributes (the view state; a host may mirror them to its URL):
                kpi="sppm|success_rate|compute_mean_s"   rows="model.group,model"   columns="tier,env"
                sort="order|desc|asc"   sort-by="<column path joined by |>" (empty: the row total)
                expand="all" (absent: collapsed to one row per top group, the default)
                filter='[["tier","in",["T0","T1"]]]' (Perspective filter clauses, JSON)
                maximized (the in-app full view; also in the URL hash as pivot=<id or "max">)   max-height (px, 560)
                A facet with a catalog also offers "<facet>.group" (the catalog's roll-up parent: model -> family).
     Events:    vt-pivot-change {kpi, rows, columns, sort, sortBy, expanded, filter, maximized} on a user change;
                vt-pivot-drawn {ms, first, toggle?} after each draw (a view change, or a group opened or closed).
     State:     data-state loading|ready|error|empty; el.whenReady(); el.timings {engine, table, first, last} (ms);
                el.viewer (the <perspective-viewer>); el.maximize(on), el.fullscreen(on).
     Keys:      f (pointer over or focus in the pivot) maximizes / restores; Esc closes the innermost layer: the hover
                card (cards.js), then true full screen, then the maximized view.

   SEMANTICS (bound by docs/peps/0005)
     - A cell is Σnum / Σden × times over its runs: every run carries its own ratio, and Perspective aggregates it as a
       WEIGHTED MEAN weighted by the denominator, which is exactly Σnum/Σden (the Pivot stories check hand sums).
     - Missing is null, never 0: a cell with no runs reads "—" and says "not measured" on hover.
     - Default order is the rung order: each catalog entry's `order`; a group sorts by its first member (min order).
     - Sorting by value is by the row's roll-up (all columns) or by one column (click its header), within each group
       level. Rows without a value stay last both ways (WHY: "lowest first" must not open on not-measured rows).
     - Collapsed by default to one row per top group (WHY: Zach, "collapse all the dimensions to one ... then I can
       selectively expand certain groups"); a group's toggle expands just that group (stock datagrid). */
(function () {
  'use strict';
  const VT = (window.VT = window.VT || {});
  const SCRIPT = document.currentScript && document.currentScript.src;
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const SEP = '\u0001';
  let TABLES = 0;

  /** The KPIs a run table of attempts / successes / compute_s_sum supports (grasp-bench's vt-run/1 metrics). */
  const KPIS = [
    { id: 'sppm', title: 'SPPM', long: 'Successful picks per minute', unit: 'picks/min', num: 'successes', den: 'compute_s_sum', times: 60, decimals: 1, direction: 'higher', numLabel: 'successes', denLabel: 's compute' },
    { id: 'success_rate', title: 'Success rate', long: 'Grasp success rate', unit: '%', num: 'successes', den: 'attempts', times: 1, decimals: 1, percent: true, direction: 'higher', numLabel: 'successes', denLabel: 'attempts' },
    { id: 'compute_mean_s', title: 'Compute time', long: 'Compute seconds per attempt', unit: 's', num: 'compute_s_sum', den: 'attempts', times: 1, decimals: 2, direction: 'lower', numLabel: 's compute', denLabel: 'attempts' },
  ];
  /** The measure when no KPI the pivot was given can fill a cell: a count of the runs in each cell, from rows.
      WHY (Zach's P6, V-02): a track whose catalog declares no aggregate (rig, kincal) threw on an undefined KPI and its
      runs could not be viewed at all; the browser computes no KPI value, but it may count the rows it was given. */
  const COUNT = { id: 'Runs', title: 'Runs', long: 'Runs', unit: '', count: true, num: null, den: null, times: 1, decimals: 0, direction: 'higher' };
  /** The row dim when the runs carry no facet at all: the run itself (each row one run, the total row all of them). */
  const RUN_DIM = 'run_id';
  const LABELS = { model: 'Model', env: 'Environment', tier: 'Tier', bench_version: 'Bench version', object_class: 'Object class', seed: 'Seed',
    'model.group': 'Model family', 'env.group': 'Environment group', [RUN_DIM]: 'Run' };

  // ------------------------------------------------------------------ the engine (loaded once per page)
  const engine = {
    /** Where the vendored files are served: ../../vendor/perspective/ next to this script (the /vendor mount). */
    base: null,
    /** Host override: () => Promise<[perspective, viewer, datagrid]> modules. */
    load: null,
    /** Host override: the URL of perspective-server.wasm (default: <base>wasm/perspective-server.wasm). */
    serverWasm: null,
    _ready: null,
  };
  function vendorBase() {
    if (engine.base) return String(engine.base);
    return SCRIPT ? new URL('../../vendor/perspective/', SCRIPT).href : new URL('../vendor/perspective/', document.baseURI).href;
  }
  engine.ready = function ready() {
    if (engine._ready) return engine._ready;
    let load = engine.load;
    if (!load) {
      const base = vendorBase();
      if (!document.querySelector('link[data-vt-perspective-css]')) {
        const link = document.createElement('link');
        link.rel = 'stylesheet';
        link.href = base + 'css/pro.css';
        link.dataset.vtPerspectiveCss = '';
        document.head.appendChild(link);
      }
      load = () => Promise.all(['perspective.js', 'perspective-viewer.js', 'perspective-viewer-datagrid.js']
        .map((name) => import(/* @vite-ignore */ base + 'cdn/' + name)));
    }
    const wasm = engine.serverWasm ? String(engine.serverWasm) : vendorBase() + 'wasm/perspective-server.wasm';
    engine._ready = load().then(([perspective]) => {
      const psp = perspective.default || perspective;
      // WHY an explicit server wasm: the CDN build looks for it in its npm folder layout (../../../server/dist/wasm),
      // and dist/ is gitignored in this repo; the vendored copy is flat (cdn/, wasm/, css/).
      psp.init_server(fetch(wasm));
      return psp.worker();
    });
    engine._ready.catch(() => { engine._ready = null; });
    return engine._ready;
  };

  // ------------------------------------------------------------------ run table -> columns
  const facetOf = (dim) => dim.replace(/\.group$/, '');
  const isGroup = (dim) => /\.group$/.test(dim);
  const orderCol = (dim) => `${facetOf(dim)}.order`;

  /** The facets the runs carry, the catalog-derived group dims, and Perspective columns + schema for them. Metric
      columns keep their own names (they are real, useful columns in the field sidebar) unless a facet or KPI has it. */
  function shape(runs, facets, kpis) {
    const facetNames = [], metricNames = [];
    const seenF = new Set(), seenM = new Set();
    for (const run of runs) {
      for (const key of Object.keys(run.facets || {})) if (!seenF.has(key)) { seenF.add(key); facetNames.push(key); }
      for (const key of Object.keys(run.metrics || {})) if (!seenM.has(key)) { seenM.add(key); metricNames.push(key); }
    }
    // no facet at all: the run is the one dim, so the total row still sums every run (a one-run producer: facets {})
    const runDim = !facetNames.length;
    if (runDim) facetNames.push(RUN_DIM);
    const catalogs = facetNames.filter((f) => facets && facets[f] && Object.keys(facets[f]).length);
    let usable = kpis.filter((k) => !k.count && seenM.has(k.num) && seenM.has(k.den));
    if (!usable.length) usable = [Object.assign({}, COUNT, { id: facetNames.includes(COUNT.id) || seenM.has(COUNT.id) ? 'Runs (count)' : COUNT.id })];
    const taken = new Set([...facetNames, ...usable.map((k) => k.id), ...catalogs.map((f) => `${f}.group`), ...catalogs.map(orderCol)]);
    const metric = {};
    for (const m of metricNames) metric[m] = taken.has(m) ? `metric:${m}` : m;
    const schema = {}, cols = {};
    for (const f of facetNames) { schema[f] = 'string'; cols[f] = new Array(runs.length); }
    for (const f of catalogs) {
      schema[`${f}.group`] = 'string'; cols[`${f}.group`] = new Array(runs.length);
      schema[orderCol(f)] = 'float'; cols[orderCol(f)] = new Array(runs.length);
    }
    for (const m of metricNames) { schema[metric[m]] = 'float'; cols[metric[m]] = new Array(runs.length); }
    for (const k of usable) { schema[k.id] = 'float'; cols[k.id] = new Array(runs.length); }
    const num = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : null);
    runs.forEach((run, i) => {
      const fv = run.facets || {}, mv = run.metrics || {};
      for (const f of facetNames) cols[f][i] = runDim && f === RUN_DIM ? String(run.run_id) : fv[f] == null ? null : String(fv[f]);
      for (const f of catalogs) {
        const entry = fv[f] == null ? null : facets[f][String(fv[f])];
        cols[`${f}.group`][i] = entry && entry.group != null ? String(entry.group) : null;
        // WHY a large order for unknown ids: an id missing from the catalog still shows, after the known rungs.
        cols[orderCol(f)][i] = entry && typeof entry.order === 'number' ? entry.order : 1e9;
      }
      for (const m of metricNames) cols[metric[m]][i] = num(mv[m]);
      for (const k of usable) {
        if (k.count) { cols[k.id][i] = 1; continue; }   // one run is one run; summed per cell (config)
        const n = num(mv[k.num]), d = num(mv[k.den]);
        cols[k.id][i] = n != null && d != null && d > 0 ? (k.times || 1) * n / d : null;
      }
    });
    const dims = facetNames.slice();
    for (const f of catalogs) dims.push(`${f}.group`);
    return { schema, cols, facetNames, catalogs, dims, kpis: usable, metric, runDim };
  }

  /** A run's value for a dim or column, as the table holds it (for the hover sums and the filter). */
  function valueOf(run, dim, facets, metric) {
    const fv = run.facets || {};
    if (dim === RUN_DIM && !Object.prototype.hasOwnProperty.call(fv, RUN_DIM)) return String(run.run_id);
    if (Object.prototype.hasOwnProperty.call(fv, dim)) return fv[dim] == null ? null : String(fv[dim]);
    if (isGroup(dim)) {
      const f = facetOf(dim), raw = fv[f];
      const entry = raw == null || !facets || !facets[f] ? null : facets[f][String(raw)];
      return entry && entry.group != null ? String(entry.group) : null;
    }
    const m = metric && Object.keys(metric).find((k) => metric[k] === dim);
    return m ? (run.metrics || {})[m] : undefined;
  }

  /** Does a run pass Perspective filter clauses? (Mirrors the engine for the operators the sidebar offers on these
      columns; an operator this does not know passes, so the hover's run count can only over-count, and says so.) */
  function passes(run, filter, facets, metric) {
    for (const [col, op, value] of filter || []) {
      const v = valueOf(run, col, facets, metric);
      if (v === undefined) continue;
      switch (op) {
        case '==': if (v != value) return false; break;   // eslint-disable-line eqeqeq
        case '!=': if (v == value) return false; break;   // eslint-disable-line eqeqeq
        case 'in': if (!(value || []).map(String).includes(String(v))) return false; break;
        case 'not in': if ((value || []).map(String).includes(String(v))) return false; break;
        case '>': if (!(v > value)) return false; break;
        case '>=': if (!(v >= value)) return false; break;
        case '<': if (!(v < value)) return false; break;
        case '<=': if (!(v <= value)) return false; break;
        case 'is null': if (v != null) return false; break;
        case 'is not null': if (v == null) return false; break;
        case 'contains': if (!String(v).includes(String(value))) return false; break;
        default: break;
      }
    }
    return true;
  }

  /** Σnum, Σden and n runs per (row path prefix, column path prefix): what a cell's hover says. */
  function sums(runs, facets, rows, columns, kpi, filter, metric) {
    const out = new Map();
    for (const run of runs) {
      if (filter && filter.length && !passes(run, filter, facets, metric)) continue;
      const mv = run.metrics || {};
      const n = mv[kpi.num], d = mv[kpi.den];
      const rv = rows.map((dim) => valueOf(run, dim, facets, metric)), cv = columns.map((dim) => valueOf(run, dim, facets, metric));
      for (let i = 0; i <= rv.length; i++) {
        for (let j = 0; j <= cv.length; j++) {
          const key = rv.slice(0, i).join(SEP) + '\u0002' + cv.slice(0, j).join(SEP);
          let s = out.get(key);
          if (!s) { s = { n: 0, num: 0, den: 0 }; out.set(key, s); }
          s.n += 1;
          if (typeof n === 'number' && typeof d === 'number' && d > 0) { s.num += n; s.den += d; }
        }
      }
    }
    return out;
  }

  const quote = (s) => `'${String(s).replace(/\\/g, '\\\\').replace(/'/g, "\\'")}'`;
  const fmtSum = (v) => (Math.abs(v - Math.round(v)) < 1e-9 ? Math.round(v).toLocaleString('en-US') : v.toLocaleString('en-US', { maximumFractionDigits: 1 }));

  /** A KPI value as the page prints it (the precision the tests compare at). */
  function format(kpi, value) {
    if (value == null || !Number.isFinite(value)) return '—';
    if (kpi.count) return Math.round(value).toLocaleString('en-US');
    if (!kpi.percent) return value.toFixed(kpi.decimals);
    // a share strictly between 0 and 1 never prints as 0 % or 100 % (round 5: render truthfully)
    let d = kpi.decimals;
    const p = Math.abs(value) * 100;
    while (d < 6 && p !== 0 && p !== 100 && [0, 100].includes(Number(p.toFixed(d)))) d += 1;
    return `${(value * 100).toFixed(d)}%`;
  }
  /** A cell's text: format(), but a count-like value past 10,000 is written with an SI suffix to 3 significant digits
      ("3.05 M", "12.8 k") and one below it with grouping ("1,234.5"). Percentages and times stay as format() writes them.
      WHY (dispatcher, Oct 14): SPPM on a trivial env is in the millions (compute time near 0), true but unreadable as
      "3051436.54"; the exact value stays one hover away in the cell's title. */
  const SI = [[1e12, 'T'], [1e9, 'G'], [1e6, 'M'], [1e3, 'k']];
  function compact(kpi, value) {
    if (value == null || !Number.isFinite(value) || kpi.percent || kpi.unit === 's' || kpi.unit === 'ms') return format(kpi, value);
    const a = Math.abs(value);
    if (a < 1e4) return value.toLocaleString('en-US', { minimumFractionDigits: kpi.decimals, maximumFractionDigits: kpi.decimals });
    const [base, suffix] = SI.find(([b]) => a >= b);
    let n = +(value / base).toPrecision(3);
    if (Math.abs(n) >= 1000 && base < 1e12) return compact(kpi, Math.sign(value) * 1000 * base);   // 999.96 k -> 1.00 M
    const digits = Math.abs(n) >= 100 ? 0 : Math.abs(n) >= 10 ? 1 : 2;
    return `${n.toFixed(digits)} ${suffix}`;
  }

  function parseFilter(raw) {
    if (!raw) return [];
    try { const f = JSON.parse(raw); return Array.isArray(f) ? f.filter((c) => Array.isArray(c) && c.length >= 2) : []; } catch (e) { return []; }
  }
  const same = (a, b) => JSON.stringify(a || []) === JSON.stringify(b || []);

  // ------------------------------------------------------------------ the URL hash: pivot=<key> while maximized
  function hashParams() {
    const raw = location.hash.slice(1);
    const at = raw.indexOf('?');
    return { path: at < 0 ? raw : raw.slice(0, at), params: new URLSearchParams(at < 0 ? '' : raw.slice(at + 1)) };
  }
  function writeHash(key, on) {
    const { path, params } = hashParams();
    if (on) params.set('pivot', key); else if (params.get('pivot') === key) params.delete('pivot'); else return;
    const qs = params.toString();
    // WHY replaceState: a hashchange would make the home re-render the page (and this pivot) from scratch.
    history.replaceState(history.state, '', `${location.pathname}${location.search}#${path}${qs ? '?' + qs : ''}`);
  }

  // ------------------------------------------------------------------ the element
  const GRID_CSS = `
    regular-table thead tr.vtp-leaf { visibility: collapse; }
    regular-table thead tr.vtp-leaf th { height: 0 !important; padding-top: 0 !important; padding-bottom: 0 !important; line-height: 0 !important; border-bottom-width: 0 !important; overflow: hidden; }
    regular-table thead tr.vtp-leaf th > * { position: absolute !important; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
    regular-table td.vtp-null { color: var(--vtp-muted); }
    regular-table thead th { color: var(--vtp-ink-2); }
    regular-table th[data-entity] { cursor: help; text-decoration: underline dotted; text-decoration-color: var(--vtp-line); text-underline-offset: 3px; }
    regular-table th[data-entity]:focus-visible { outline: 2px solid var(--vtp-accent); outline-offset: -2px; }
    regular-table thead th.vtp-sortable { cursor: pointer; }
    regular-table thead th.vtp-sortable:hover { color: var(--vtp-ink); background: var(--vtp-hover); }
    regular-table thead th[data-sorted]::after { content: var(--vtp-arrow); margin-left: 4px; color: var(--vtp-accent); }
    regular-table thead th[data-sorted="desc"] { --vtp-arrow: "↓"; }
    regular-table thead th[data-sorted="asc"] { --vtp-arrow: "↑"; }
    regular-table tbody tr.vtp-total th, regular-table tbody tr.vtp-total td { font-weight: 600; }
    regular-table .vtp-corner { display: block; text-align: left; font-weight: 400; color: var(--vtp-muted); overflow: hidden; text-overflow: ellipsis; }
    regular-table .vtp-corner-col { text-align: right; }
    regular-table .vtp-sr { position: absolute !important; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
  `;
  // WHY hide the panel title bar: Perspective 5 frames every plugin as a workspace panel ("untitled" + row counts);
  // here there is one grid and the toolbar above already says what it is.
  // (!important: the viewer's own adopted stylesheet comes after this one in its shadow root's cascade.)
  const VIEWER_CSS = `regular-layout-frame::part(titlebar) { display: none !important; }`;

  class VtPivot extends HTMLElement {
    static get observedAttributes() { return ['kpi', 'rows', 'columns', 'sort', 'sort-by', 'expand', 'filter', 'track', 'maximized']; }

    constructor() {
      super();
      this._data = null;
      this._shape = null;
      this._sums = null;
      this._ready = new Promise((resolve) => { this._resolveReady = resolve; });
      this._expanded = new Set();   // row paths the user opened while collapsed
      this._gen = 0;
      this._settings = true;        // the field sidebar, while maximized
      this.timings = {};
      this._onKey = (event) => this._key(event);
      this._onFull = () => this._fullChanged();
    }

    whenReady() { return this._ready; }
    get viewer() { return this._viewer || null; }
    get data() { return this._data; }
    set data(value) { this._data = value || null; this._shape = null; this._sums = null; if (this.isConnected) this._boot(); }

    get kpi() { return this.getAttribute('kpi') || 'sppm'; }
    get rows() { return this._dims('rows'); }
    get columns() { return this._dims('columns'); }
    get sort() { const s = this.getAttribute('sort'); return s === 'desc' || s === 'asc' ? s : 'order'; }
    get sortBy() { const s = this.getAttribute('sort-by'); return s ? s.split('|') : null; }
    get collapsed() { return this.getAttribute('expand') !== 'all'; }
    get filter() { return parseFilter(this.getAttribute('filter')); }
    get maximized() { return this.hasAttribute('maximized'); }
    get key() { return this.id || 'max'; }

    connectedCallback() {
      this._t0 = performance.now();
      this.timings = {};
      this.dataset.state = 'loading';
      if (!this._built) this._build();
      window.addEventListener('keydown', this._onKey);
      document.addEventListener('fullscreenchange', this._onFull);
      // a link (or a reload) with pivot=<key> in the hash opens maximized
      if (hashParams().params.get('pivot') === this.key && !this.maximized) { this._applying = true; this.setAttribute('maximized', ''); this._applying = false; }
      this._chrome();
      engine.ready().then(() => { this.timings.engine = Math.round(performance.now() - this._t0); }, () => {});
      this._boot();
    }

    disconnectedCallback() {
      this._gen++;
      window.removeEventListener('keydown', this._onKey);
      document.removeEventListener('fullscreenchange', this._onFull);
      document.documentElement.classList.remove('vtp-locked');
      const table = this._table;
      this._table = null;
      this._hooked = null;
      // WHY after the work in flight: deleting a viewer mid-restore leaves Perspective's worker asking for a view it has
      // already dropped (an unhandled "Couldn't find key")
      const busy = Promise.all([this._pump, this._running].map((w) => Promise.resolve(w).catch(() => {})));
      const viewer = this._viewer;
      this._viewer = null;
      busy.then(async () => {
        try { if (viewer) await viewer.delete(); } catch (e) { /* already gone */ }
        try { if (table) await table.delete(); } catch (e) { /* already gone */ }
        if (viewer && viewer.parentNode && !this.isConnected) viewer.remove();
      });
    }

    attributeChangedCallback(name, before, after) {
      if (before === after || this._applying) return;
      if (name === 'maximized') { this._chrome(); if (this._viewer) this._apply(); return; }
      if (!this._viewer) return;
      if (name === 'track') { this._data = null; this._boot(); return; }
      this._apply();
    }

    // ---------------------------------------------------------------- DOM
    _build() {
      this._built = true;
      this.classList.add('vtp');
      this.innerHTML = `<div class="vtp-bar" role="toolbar" aria-label="Pivot controls">
          <label class="vtp-field"><span>KPI</span><select data-ctl="kpi"></select></label>
          <label class="vtp-field"><span>Rows</span><select data-ctl="rows"></select></label>
          <label class="vtp-field"><span>Columns</span><select data-ctl="columns"></select></label>
          <label class="vtp-field"><span>Sort</span><select data-ctl="sort">
            <option value="order">Rung order</option><option value="desc">Highest first</option><option value="asc">Lowest first</option></select></label>
          <span class="vtp-chip" data-ctl="sortby" hidden></span>
          <span class="vtp-chip" data-ctl="filtered" hidden></span>
          <span class="vtp-gap"></span>
          <button type="button" class="vtp-btn" data-act="collapse">Collapse all</button>
          <button type="button" class="vtp-btn" data-act="expand">Expand all</button>
          <span class="vtp-meta" data-ctl="meta" aria-live="polite"></span>
          <button type="button" class="vtp-btn vtp-max-only" data-act="fields" aria-pressed="true">Fields</button>
          <button type="button" class="vtp-btn vtp-max-only" data-act="fullscreen" title="True full screen (Esc leaves)">Full screen</button>
          <button type="button" class="vtp-icon" data-act="maximize" data-testid="vt-pivot-maximize"></button>
        </div>
        <div class="vtp-formula" data-ctl="formula"></div>
        <div class="vtp-box" data-ctl="grid"><div class="vtp-msg">Loading the pivot…</div></div>`;
      this._grid = this.querySelector('[data-ctl="grid"]');
      this.addEventListener('change', (event) => {
        const ctl = event.target.getAttribute && event.target.getAttribute('data-ctl');
        if (!ctl) return;
        const value = event.target.value;
        if (ctl === 'kpi') this._set({ kpi: value });
        else if (ctl === 'rows') { this._expanded.clear(); this._set({ rows: value }); }
        else if (ctl === 'columns') this._set({ columns: value, 'sort-by': null });
        else if (ctl === 'sort') this._set({ sort: value === 'order' ? null : value, 'sort-by': value === 'order' ? null : this.getAttribute('sort-by') });
      });
      this.addEventListener('click', (event) => {
        const act = event.target.closest && event.target.closest('[data-act]');
        if (!act || !this.contains(act)) return;
        const what = act.getAttribute('data-act');
        if (what === 'collapse') { this._expanded.clear(); this._set({ expand: null }); }
        else if (what === 'expand') { this._expanded.clear(); this._set({ expand: 'all' }); }
        else if (what === 'clear-sortby') this._set({ 'sort-by': null });
        else if (what === 'clear-filter') this._set({ filter: null });
        else if (what === 'maximize') this.maximize(!this.maximized);
        else if (what === 'fullscreen') this.fullscreen(document.fullscreenElement !== this);
        else if (what === 'fields') { this._settings = !this._settings; this._apply(); }
      });
      this.addEventListener('pointerenter', () => { this._hovered = true; });
      this.addEventListener('pointerleave', () => { this._hovered = false; });
    }

    /** The maximize button, the page lock and the hash follow the maximized attribute. */
    _chrome() {
      if (!this._built) return;
      const on = this.maximized;
      const btn = this.querySelector('[data-act="maximize"]');
      if (btn) {
        btn.innerHTML = on ? '<span aria-hidden="true">✕</span>' : '<span aria-hidden="true">⤢</span>';
        btn.setAttribute('aria-label', on ? 'Back to the page (Esc)' : 'Expand the pivot (f)');
        btn.title = on ? 'Back to the page (Esc)' : 'Expand (f)';
      }
      const fields = this.querySelector('[data-act="fields"]');
      if (fields) fields.setAttribute('aria-pressed', String(this._settings));
      document.documentElement.classList.toggle('vtp-locked', on);
      writeHash(this.key, on);
      if (!on && this._fitted) this._grid.style.height = this._fitted + 'px';
      if (on) this._grid.style.height = '';
    }

    /** The in-app maximize: the pivot fills the viewport; the toolbar is its frozen top bar, Perspective's settings
        panel its field sidebar. The view state (rows, columns, sort, filter, expansion) is the element's own, so it
        carries in and out unchanged. */
    maximize(on) {
      if (on === this.maximized) return;
      if (!on && document.fullscreenElement === this) document.exitFullscreen().catch(() => {});
      this._set({ maximized: on ? '' : null });
      this._chrome();
    }

    /** True full screen (the Fullscreen API) on this element; needs a user gesture. Maximizes too, so leaving full
        screen lands in the maximized view (Esc order: card, full screen, maximize). */
    async fullscreen(on) {
      if (!on) { if (document.fullscreenElement === this) await document.exitFullscreen().catch(() => {}); return; }
      if (!this.maximized) this.maximize(true);
      try {
        await this.requestFullscreen({ navigationUI: 'hide' });
        // WHY lock Escape: in full screen the browser takes Esc for itself, which would skip the card; with the lock the
        // page sees Esc first (a held Esc still leaves full screen, the browser's own escape hatch).
        if (navigator.keyboard && navigator.keyboard.lock) navigator.keyboard.lock(['Escape']).catch(() => {});
      } catch (e) { /* refused (no gesture, or not allowed): stay maximized */ }
    }

    _fullChanged() {
      const full = document.fullscreenElement === this;
      this.toggleAttribute('data-fullscreen', full);
      if (!full && navigator.keyboard && navigator.keyboard.unlock) navigator.keyboard.unlock();
      if (VT.cards) VT.cards.hide();
      const btn = this.querySelector('[data-act="fullscreen"]');
      if (btn) btn.textContent = full ? 'Exit full screen' : 'Full screen';
    }

    _key(event) {
      if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey) return;
      if (event.key === 'Escape') {
        if (document.fullscreenElement === this) { event.preventDefault(); document.exitFullscreen().catch(() => {}); return; }
        if (this.maximized) { event.preventDefault(); this.maximize(false); }
        return;
      }
      if (event.key !== 'f' && event.key !== 'F') return;
      const target = event.composedPath ? event.composedPath()[0] : event.target;
      if (target && target.nodeType === 1 && (target.isContentEditable || /^(INPUT|SELECT|TEXTAREA)$/.test(target.tagName))) return;
      const inside = this._hovered || this.contains(document.activeElement);
      if (!inside) return;
      event.preventDefault();
      event.stopPropagation();
      this.maximize(!this.maximized);
    }

    _dims(which) {
      const raw = this.getAttribute(which);
      const shape = this._shape;
      if (raw != null) {
        const list = raw.split(',').map((s) => s.trim()).filter(Boolean);
        if (list.length && (!shape || list.every((d) => shape.dims.includes(d)))) return list;
      }
      return which === 'rows' ? this._defaultRows() : this._defaultColumns();
    }
    _defaultRows() {
      const s = this._shape;
      if (!s) return ['model'];
      if (s.catalogs.includes('model')) return ['model.group', 'model'];
      return [s.facetNames.includes('model') ? 'model' : s.facetNames[0]];
    }
    _defaultColumns() {
      const s = this._shape;
      if (!s) return ['env'];
      if (s.facetNames.includes('tier') && s.facetNames.includes('env')) return ['tier', 'env'];
      if (s.catalogs.includes('env')) return ['env.group', 'env'];
      // one facet only (or none): no column split, never the row dim twice or an undefined one
      const other = s.facetNames.find((f) => f !== this._defaultRows().slice(-1)[0]);
      return other ? [other] : [];
    }
    label(dim) {
      const extra = this._data && this._data.labels;
      if (extra && extra[dim]) return extra[dim];
      if (LABELS[dim]) return LABELS[dim];
      const base = facetOf(dim).replace(/[_.]/g, ' ');
      return (base.charAt(0).toUpperCase() + base.slice(1)) + (isGroup(dim) ? ' group' : '');
    }
    /** The hierarchies the pickers offer: group -> facet for catalog facets, tier -> env, every facet alone, every
        pair of facets, each group alone. The field sidebar (maximized) composes anything else. */
    _paths() {
      const s = this._shape;
      const out = [], seen = new Set();
      const add = (p) => { const k = p.join(','); if (!seen.has(k)) { seen.add(k); out.push(p); } };
      for (const f of s.catalogs) add([`${f}.group`, f]);
      if (s.facetNames.includes('tier') && s.facetNames.includes('env')) add(['tier', 'env']);
      for (const f of s.facetNames) add([f]);
      for (const f of s.catalogs) add([`${f}.group`]);
      for (const a of s.facetNames) for (const b of s.facetNames) if (a !== b) add([a, b]);
      return out;
    }
    _set(changes) {
      this._applying = true;
      for (const [name, value] of Object.entries(changes)) {
        if (value == null) this.removeAttribute(name); else this.setAttribute(name, value);
      }
      this._applying = false;
      this.dispatchEvent(new CustomEvent('vt-pivot-change', { bubbles: true, detail: { kpi: this.kpi, rows: this.rows, columns: this.columns,
        sort: this.sort, sortBy: this.sortBy, expanded: !this.collapsed, filter: this.filter, maximized: this.maximized } }));
      return this._apply();
    }

    _toolbar() {
      const s = this._shape;
      const pick = (ctl, options, value) => {
        const el = this.querySelector(`[data-ctl="${ctl}"]`);
        if (!options.some(([v]) => v === value)) options = [[value, value ? value.split(',').map((d) => this.label(d)).join(' → ') : 'none'], ...options];
        el.innerHTML = options.map(([v, label]) => `<option value="${esc(v)}"${v === value ? ' selected' : ''}>${esc(label)}</option>`).join('');
      };
      const kpi = this._kpi();
      pick('kpi', s.kpis.map((k) => [k.id, k.count ? `${k.title} (count, from rows)` : `${k.title}${k.unit && !k.percent ? ` (${k.unit})` : ''}`]), kpi.id);
      const paths = this._paths();
      const opt = (exclude) => paths.filter((p) => !p.some((d) => exclude.includes(facetOf(d)))).map((p) => [p.join(','), p.map((d) => this.label(d)).join(' → ')]);
      pick('rows', opt(this.columns.map(facetOf)), this.rows.join(','));
      pick('columns', opt(this.rows.map(facetOf)), this.columns.join(','));
      this.querySelector('[data-ctl="sort"]').value = this.sort;
      const by = this.sortBy;
      const chip = this.querySelector('[data-ctl="sortby"]');
      chip.hidden = !(by && this.sort !== 'order');
      chip.innerHTML = by ? `by ${esc(by.join(' · '))} <button type="button" class="vtp-x" data-act="clear-sortby" aria-label="Sort by the row total instead">×</button>` : '';
      const filter = this.filter;
      const fchip = this.querySelector('[data-ctl="filtered"]');
      fchip.hidden = !filter.length;
      fchip.title = filter.map(([c, op, v]) => `${c} ${op} ${Array.isArray(v) ? v.join(', ') : v == null ? '' : v}`).join('\n');
      fchip.innerHTML = filter.length ? `${filter.length} filter${filter.length > 1 ? 's' : ''} <button type="button" class="vtp-x" data-act="clear-filter" aria-label="Clear the filters">×</button>` : '';
      const all = this._data.runs.length;
      const shown = filter.length ? this._data.runs.filter((r) => passes(r, filter, this._data.facets, s.metric)).length : all;
      const runs = (n) => `${n.toLocaleString('en-US')} run${n === 1 ? '' : 's'}`;
      this.querySelector('[data-ctl="meta"]').textContent = filter.length ? `${shown.toLocaleString('en-US')} of ${runs(all)}` : runs(all);
      const times = kpi.times && kpi.times !== 1 ? `${kpi.times} × ` : '';
      this.querySelector('[data-ctl="formula"]').textContent = kpi.count
        ? 'Runs: a count of runs in each cell, from rows (no KPI here declares an aggregate to pivot)'
        : `${kpi.long || kpi.title}${kpi.unit ? ` (${kpi.unit})` : ''} = ${times}Σ${kpi.num} / Σ${kpi.den} over the runs in each cell`;
      const fields = this.querySelector('[data-act="fields"]');
      if (fields) fields.setAttribute('aria-pressed', String(this._settings));
    }

    _kpi() {
      const list = this._shape.kpis;
      return list.find((k) => k.id === this.kpi) || list[0];
    }

    // ---------------------------------------------------------------- data + engine
    /** With a `track` attribute: that track's run rows and facets as the bundle carries them (kpi-chart.js assembles
     *  them from the track file's refs; the computing /kpi routes are retired, PEP 0011 §6). */
    async _fetchData(track) {
      if (!(VT.kpi && VT.kpi.whenLoaded)) throw new Error('the KPI view is not loaded');
      const e = await VT.kpi.whenLoaded(track);
      if (!e || !e.data) throw new Error((e && e.error) || `no run rows for ${track} in this bundle`);
      const facets = VT.cards ? await VT.cards.load(track) : {};
      return { runs: e.data.runs || [], facets: facets || {} };
    }

    async _boot() {
      const gen = ++this._gen;
      try {
        if (!this._data) {
          const track = this.getAttribute('track');
          if (!track) return;   // no data yet: stays "loading" until el.data is set
          const data = await this._fetchData(track);
          if (gen !== this._gen) return;
          this._data = data;
        }
        const data = this._data;
        const track = this.getAttribute('track');
        if (data.facets && VT.cards) VT.cards.provide(data.facets, track || undefined);
        if (track) this.setAttribute('data-entity-track', track); else this.removeAttribute('data-entity-track');
        const runs = data.runs || [];
        if (!runs.length) {
          this.dataset.state = 'empty';
          this._grid.innerHTML = '<div class="vtp-msg">No runs recorded yet: nothing to pivot.</div>';
          this._resolveReady(this);
          return;
        }
        this._shape = shape(runs, data.facets || {}, data.kpis || KPIS);
        const worker = await engine.ready();
        if (gen !== this._gen) return;
        const name = `vt-pivot-${++TABLES}`;
        const table = await worker.table(this._shape.schema, { name });
        await table.update(this._shape.cols);
        if (gen !== this._gen) { table.delete(); return; }
        this.timings.table = Math.round(performance.now() - this._t0);
        const old = this._table;
        this._table = table;
        this._tableName = name;
        if (!this._viewer) {
          this._grid.textContent = '';
          const viewer = document.createElement('perspective-viewer');
          viewer.className = 'vtp-viewer';
          this._grid.appendChild(viewer);
          this._viewer = viewer;
          viewer.addEventListener('perspective-config-update', () => this._fromSidebar());
          if (viewer.shadowRoot) {
            let queued = false;
            new MutationObserver(() => {
              if (queued) return;
              queued = true;
              requestAnimationFrame(() => { queued = false; this._labelSidebar(); });
            }).observe(viewer.shadowRoot, { childList: true, subtree: true });
          }
        }
        // WHY load and restore together: restoring first means the very first draw is already the pivot, not a
        // flat 3,000-row table that is then replaced (half the cold time, measured).
        const loaded = this._viewer.load(worker);
        await this._apply(true, loaded);
        if (old) old.delete().catch(() => {});
        if (gen !== this._gen) return;
        this.dataset.state = 'ready';
        this._resolveReady(this);
      } catch (error) {
        if (gen !== this._gen) return;
        console.error('vt-pivot', error);
        this.dataset.state = 'error';
        this._grid.innerHTML = `<div class="vtp-msg vtp-err">The pivot could not be drawn: ${esc(error && error.message || error)}</div>`;
        this._resolveReady(this);
      }
    }

    /** The Perspective view config for the current attributes. */
    config() {
      const kpi = this._kpi();
      const rows = this.rows, columns = this.columns;
      const den = this._shape.metric[kpi.den];
      // a count sums its ones; a ratio of sums is a weighted mean by its denominator (exactly Σnum/Σden)
      const agg = kpi.count ? 'sum' : ['weighted mean', [den]];
      const aggregates = { [kpi.id]: agg };
      const sort = [];
      const expressions = {};
      if (this.sort !== 'order') {
        // WHY a negated key sorted desc for "lowest first": Perspective sorts null lowest, so a plain asc would put
        // every not-measured row on top. -value desc is value asc with the nulls still last.
        const sign = this.sort === 'asc' ? '-1 * ' : '';
        const by = this.sortBy;
        let key = kpi.id;
        if (by && by.length && by.length <= columns.length) {
          const test = by.map((v, i) => `"${columns[i]}" == ${quote(v)}`).join(' and ');
          key = 'sort key';
          expressions[key] = `${sign}(if (${test}) { "${kpi.id}" } else { float(null) })`;
        } else if (sign) {
          key = 'sort key';
          expressions[key] = `${sign}"${kpi.id}"`;
        }
        if (key !== kpi.id) aggregates[key] = agg;
        sort.push([key, 'desc']);
      }
      // rung order, outer dim first: min(order) of each catalog dim (a group sorts by its first member)
      for (const [dims, dir] of [[rows, 'asc'], [columns, 'col asc']]) {
        for (const dim of dims) {
          const col = orderCol(dim);
          if (!this._shape.catalogs.includes(facetOf(dim)) || sort.some(([c, d]) => c === col && d === dir)) continue;
          sort.push([col, dir]);
          aggregates[col] = 'min';
        }
      }
      return { table: this._tableName, plugin: 'Datagrid', settings: this.maximized && this._settings, group_by: rows, split_by: columns,
        columns: [kpi.id], aggregates, sort, expressions, filter: this.filter, theme: 'Pro Light' };
    }

    /** Applies run one at a time and coalesce: a change made while one is drawing waits, and only the newest waiting
        one runs. WHY: overlapping restore()s make Perspective delete a view the other is still drawing from. */
    _apply(first, loaded) {
      if (first) return (this._running = this._applyNow(true, loaded).finally(() => { this._running = null; }));
      this._dirty = true;
      if (this._pump) return this._pump;
      this._pump = (async () => {
        try {
          while (this._dirty) {
            if (this._running) { await this._running.catch(() => {}); continue; }
            this._dirty = false;
            this._running = this._applyNow(false);
            try { await this._running; } catch (error) { console.error('vt-pivot', error); } finally { this._running = null; }
          }
        } finally { this._pump = null; }
      })();
      return this._pump;
    }

    async _applyNow(first, loaded) {
      if (!this._viewer || !this._shape) return;
      const started = performance.now();
      const token = (this._applyToken = (this._applyToken || 0) + 1);
      this._toolbar();
      const config = this.config();
      this._restored = config;
      const viewer = this._viewer;
      await Promise.all([viewer.restore(config), loaded]);
      if (token !== this._applyToken || viewer !== this._viewer) return;
      let plugin;
      try { plugin = await viewer.getPlugin('Datagrid'); } catch (error) { if (viewer === this._viewer) throw error; }
      if (viewer !== this._viewer || !plugin) return;
      this._hook(plugin);
      await this._sizeLabels(plugin, config.group_by, config.split_by).catch(() => false);
      try {
        await this._depth(plugin, config.group_by.length, token);
      } catch (error) {
        if (token === this._applyToken && viewer === this._viewer) throw error;
        return;   // a newer apply (or a disconnect) replaced the view under us
      }
      if (first) this.timings.first = Math.round(performance.now() - this._t0);
      this.timings.last = Math.round(performance.now() - started);
      this.dispatchEvent(new CustomEvent('vt-pivot-drawn', { detail: { ms: this.timings.last, first: !!first } }));
    }

    /** The field sidebar (Perspective's settings panel, while maximized) changed the view: take its rows, columns,
        filter and KPI as the element's own state, so they carry back to the embedded pivot. */
    async _fromSidebar() {
      if (!this._viewer || !this._restored || this._syncing) return;
      this._syncing = true;
      try {
        let saved = null;
        try { saved = await this._viewer.save(); } catch (e) { return; }   // a view mid-replacement has no table yet
        if (!saved) return;
        const mine = this._restored;
        const changes = {};
        if (saved.group_by && saved.group_by.length && !same(saved.group_by, mine.group_by)) changes.rows = saved.group_by.join(',');
        if (saved.split_by && saved.split_by.length && !same(saved.split_by, mine.split_by)) changes.columns = saved.split_by.join(',');
        if (saved.filter && !same(saved.filter, mine.filter)) changes.filter = saved.filter.length ? JSON.stringify(saved.filter) : null;
        const kpi = (saved.columns || []).find((c) => this._shape.kpis.some((k) => k.id === c));
        if (kpi && kpi !== mine.columns[0]) changes.kpi = kpi;
        if (Object.keys(changes).length) {
          if (changes.columns) changes['sort-by'] = null;
          await this._set(changes);
        }
      } finally { this._syncing = false; }
    }

    /** WHY: Perspective's settings panel (the field sidebar) ships inputs and selects with no accessible name and a
        scrolling list keyboard users cannot reach; axe fails them at 'error'. Name them from what they show. */
    _labelSidebar() {
      const root = this._viewer && this._viewer.shadowRoot;
      if (!root) return;
      for (const el of root.querySelectorAll('input:not([aria-label]), select:not([aria-label]), textarea:not([aria-label])')) {
        if (el.labels && el.labels.length) continue;
        const name = el.getAttribute('placeholder') || el.getAttribute('title') || String(el.id || el.className || el.tagName).replace(/[_-]+/g, ' ').replace(/\b(selector|input|noselect)\b/g, '').trim();
        el.setAttribute('aria-label', name || 'setting');
      }
      for (const el of root.querySelectorAll('.scrollable:not([tabindex])')) el.tabIndex = 0;
    }

    /** Collapsed: the top groups only, then the groups the user opened again (so a KPI switch keeps them); else every
        level open. Also the draw that runs the paint listener. WHY these calls: they are the datagrid's own shift-click
        handler (set_depth, then refresh its row count and draw); restore() alone keeps an unchanged view's depth. */
    async _depth(plugin, levels, token) {
      const view = await this._viewer.getView();
      await view.set_depth(this.collapsed ? 0 : Math.max(0, levels - 1));
      if (this.collapsed && this._expanded.size) {
        const paths = (await view.to_columns({ start_col: 0, end_col: 0 }))['__ROW_PATH__'] || [];
        for (let i = paths.length - 1; i >= 0; i--) if (this._expanded.has(paths[i].map(String).join(SEP))) await view.expand(i);
      }
      if (token !== this._applyToken) return;
      const model = plugin.model;
      if (model && model._view === view) {
        model._num_rows = await view.num_rows();
        model._num_columns = await view.num_columns();
        await plugin.regular_table.draw();
      } else await plugin.draw(view);
    }

    /** Column widths, measured from the labels. WHY: the datagrid sizes a column from the cells that sit in it alone.
        Every tree label spans to the last row-header column, so a roll-up row ("Point transformer") was cut to nothing
        when collapsed; and the data columns were sized by their numbers, which cut every environment id to "t0/…".
        The last row-header column (size key = the number of row dims) gets the widest row label; every data column the
        widest leaf column label (capped; longer ones keep the ellipsis and show in full on hover). A column the user
        resized keeps its width until the rows or columns change. */
    async _sizeLabels(plugin, rows, columns) {
      const table = plugin.regular_table;
      if (!table || !table.saveColumnSizes) return false;
      const key = rows.join(',') + '|' + columns.join(',');
      if (!this._labelWidths) this._labelWidths = new Map();
      let widths = this._labelWidths.get(key);
      if (!widths) {
        const ctx = (this._measure || (this._measure = document.createElement('canvas').getContext('2d')));
        const cs = getComputedStyle(table);
        const widest = (font, values) => { ctx.font = `${font} ${cs.fontSize} ${cs.fontFamily}`; return Math.max(0, ...values.map((v) => ctx.measureText(String(v)).width)); };
        const distinct = (dim) => [...new Set(this._shape.cols[dim] || [])].filter((v) => v != null);
        const label = widest(600, ['All runs', ...rows.flatMap(distinct)]);
        const leaf = columns.length ? widest(400, distinct(columns[columns.length - 1])) : 0;
        widths = { label: Math.min(320, Math.ceil(label + 30)), data: Math.max(52, Math.min(120, Math.ceil(leaf + 18))) };
        this._labelWidths.set(key, widths);
      }
      const sizes = this._sizedFor === key ? table.saveColumnSizes() || {} : {};
      const before = JSON.stringify(sizes);
      sizes[rows.length] = widths.label;
      const n = await (await this._viewer.getView()).num_columns();
      for (let i = 0; i < n; i++) if (sizes[rows.length + 1 + i] == null) sizes[rows.length + 1 + i] = widths.data;
      this._sizedFor = key;
      if (JSON.stringify(sizes) === before) return false;
      table.restoreColumnSizes(sizes);
      return true;
    }

    /** Once per datagrid: a style listener that formats cells and tags headers, and header clicks that sort. */
    _hook(plugin) {
      const table = plugin.regular_table;
      if (!table || table === this._hooked) return false;
      this._hooked = table;
      const root = table.getRootNode();
      if (root && root !== document && !root.querySelector('style[data-vtp]')) {
        const style = document.createElement('style');
        style.dataset.vtp = '';
        style.textContent = GRID_CSS;
        root.appendChild(style);
      }
      const vroot = this._viewer && this._viewer.shadowRoot;
      if (vroot && !vroot.querySelector('style[data-vtp]')) {
        const style = document.createElement('style');
        style.dataset.vtp = '';
        style.textContent = VIEWER_CSS;
        vroot.appendChild(style);
      }
      table.addStyleListener(() => this._paint(table, plugin));
      // capture: runs before the datagrid's own mousedown (its sort / column-settings on a header)
      table.addEventListener('mousedown', (event) => this._down(table, plugin, event), true);
      table.addEventListener('keydown', (event) => {
        if (event.key !== 'Enter' && event.key !== ' ') return;
        const th = event.target.closest && event.target.closest('thead th.vtp-sortable');
        if (th) { event.preventDefault(); this._sortColumn(th); }
      }, true);
      return true;
    }

    _down(table, plugin, event) {
      if (event.button !== 0) return;
      const th = event.target.closest && event.target.closest('th');
      if (!th) return;
      if (th.closest('thead')) {
        if (event.target.closest('.rt-column-resize')) return;   // the stock column resize handle
        event.stopImmediatePropagation();
        event.preventDefault();
        if (th.classList.contains('vtp-sortable')) this._sortColumn(th);
        return;
      }
      // a tree toggle (shift-click stays the datagrid's own: a whole level at once)
      if (!th.classList.contains('psp-tree-label') || event.shiftKey) return;
      const meta = table.getMeta(th);
      const model = plugin.model;
      const id = meta && model && model._ids && model._ids[meta.y - (meta.y0 || 0)];
      if (!Array.isArray(id) || !id.length || !model._view) return;
      event.stopImmediatePropagation();
      event.preventDefault();
      this._toggle(table, model, meta.y, id, this._isOpen(model, meta.y, id.length));
    }

    /** Is the group row at y open? Its next row is one level deeper. WHY not the datagrid's own class: on the last
        row of a view it marks a closed group as open, so its toggle would collapse an already-collapsed group. */
    _isOpen(model, y, depth) {
      const next = model._ids && model._ids[y + 1 - (this._y0 || 0)];
      if (y + 1 >= (model._num_rows || 0)) return false;
      return Array.isArray(next) ? next.length > depth : null;
    }

    async _toggle(table, model, y, id, open) {
      const view = model._view;
      try { await this._toggleIn(table, model, view, y, id, open); } catch (error) { if (model._view === view) throw error; }
    }

    async _toggleIn(table, model, view, y, id, open) {
      if (open === null) open = (await view.to_columns({ start_row: y + 1, end_row: y + 2, start_col: 0, end_col: 0 })).__ROW_PATH__?.[0]?.length > id.length;
      if (open) await view.collapse(y); else await view.expand(y);
      // remember which groups the user opened, so a later re-render (another KPI, a sort) keeps them
      const key = id.map((v) => (v == null ? '' : String(v))).join(SEP);
      if (open) this._expanded.delete(key); else if (this.collapsed) this._expanded.add(key);
      model._num_rows = await view.num_rows();
      model._num_columns = await view.num_columns();
      await table.draw();
      // a group opened or closed is a draw like any other: the same event, so a host (or a test) can wait on it
      this.dispatchEvent(new CustomEvent('vt-pivot-drawn', { detail: { ms: null, first: false, toggle: true } }));
    }

    _sortColumn(th) {
      const path = th.dataset.path ? th.dataset.path.split(SEP) : null;
      if (!path) return;
      const current = (this.sortBy || []).join(SEP) === path.join(SEP);
      // cycle: highest first -> lowest first -> rung order
      const next = !current || this.sort === 'order' ? 'desc' : this.sort === 'desc' ? 'asc' : 'order';
      this._set({ sort: next === 'order' ? null : next, 'sort-by': next === 'order' ? null : path.join('|') });
    }

    // ---------------------------------------------------------------- painting (every draw, visible cells only)
    _paint(table, plugin) {
      const shape = this._shape;
      if (!shape) return;
      // WHY the datagrid's own config and not the attributes: a draw can still be of the previous config while a new
      // one is being restored; painting must describe what is on screen.
      const cfg = (plugin.model && plugin.model._config) || {};
      const rows = cfg.group_by || this.rows, columns = cfg.split_by || this.columns;
      const kpi = shape.kpis.find((k) => (cfg.columns || []).includes(k.id)) || this._kpi();
      const filter = cfg.filter || this.filter;
      const sumsKey = JSON.stringify([rows, columns, kpi.id, filter]);
      if (!this._sums || this._sumsKey !== sumsKey) {
        this._sums = sums(this._data.runs, this._data.facets || {}, rows, columns, kpi, filter, shape.metric);
        this._sumsKey = sumsKey;
      }
      const totals = this._sums;
      const facets = this._data.facets || {};
      const by = (this.sortBy || []).join(SEP);
      // WHY a group header can wear a card too (dispatcher, Oct 14: hovering the collapsed "M2.hill" row showed nothing):
      // a catalog may carry a facet of its own groups ("model.group"), and a family named after its lead model
      // ("M2.hill") is that model's entry (cards.js looks a "<facet>.group:" entity up in the facet itself when the
      // group facet has none). The prefix stays "<facet>.group": a "model:" header means a model row is showing
      // in the collapsed view. Anything else stays a plain header.
      const entityOf = (dim, value) => {
        if (value == null || dim == null) return null;
        const f = facetOf(dim);
        if (!isGroup(dim)) return facets[f] && facets[f][value] ? `${f}:${value}` : null;
        return (facets[dim] && facets[dim][value]) || (facets[f] && facets[f][value]) ? `${dim}:${value}` : null;
      };
      const setEntity = (th, dim, value) => {
        const e = entityOf(dim, value);
        if (e) { th.setAttribute('data-entity', e); th.tabIndex = 0; th.removeAttribute('title'); }
        else { th.removeAttribute('data-entity'); th.removeAttribute('tabindex'); if (value != null) th.title = String(value); }
      };
      // column headers (meta.column_header_y is the header row; the corner cells have no x)
      for (const th of table.querySelectorAll('thead th')) {
        const meta = table.getMeta(th);
        if (!meta) continue;
        const y = meta.column_header_y;
        // the KPI-name row (and the column-menu row the datagrid adds under the field sidebar): folded to zero height,
        // not removed (WHY: the datagrid sets every column's width on it); its text is for screen readers only
        if (y >= columns.length && columns.length && cfg.columns && cfg.columns.length === 1) {
          th.parentElement.classList.add('vtp-leaf');
          const span = th.firstElementChild;
          const x = meta.row_header_x;
          const text = meta.x == null ? (x ? this.label(rows[x - 1] || rows[rows.length - 1]) : 'Total') : kpi.title;
          if (span && span.textContent !== text) span.textContent = text;
          continue;
        }
        if (meta.x == null) {   // the corner: the column dim of this header row; the last one also names the row dims
          th.classList.remove('vtp-sortable');
          if (!columns.length) {
            // no column split (a run table with one facet, or none): the one header row names the row dims, once
            // visibly; the other corner cells name theirs for screen readers only (an empty <th> is unlabelled)
            const x = meta.row_header_x || 0;
            const text = x ? this.label(rows[x - 1] || rows[rows.length - 1]) : rows.map((d) => this.label(d)).join(' → ');
            th.innerHTML = `<span class="${x ? 'vtp-sr' : 'vtp-corner'}">${esc(text)}</span>`;
          } else if (y === columns.length - 1) th.innerHTML = `<span class="vtp-corner">${esc(rows.map((d) => this.label(d)).join(' → '))}</span>`;
          else if (y < columns.length) th.innerHTML = `<span class="vtp-corner vtp-corner-col">${esc(this.label(columns[y]))}</span>`;
          continue;
        }
        if (!Array.isArray(meta.column_header) || y >= columns.length) { th.classList.remove('vtp-sortable'); th.removeAttribute('data-sorted'); continue; }
        const path = meta.column_header.slice(0, y + 1).map((v) => (v == null ? '' : String(v)));
        th.dataset.path = path.join(SEP);
        th.classList.add('vtp-sortable');
        const sorted = this.sort !== 'order' && by === th.dataset.path;
        if (sorted) th.setAttribute('data-sorted', this.sort); else th.removeAttribute('data-sorted');
        th.setAttribute('aria-sort', sorted ? (this.sort === 'desc' ? 'descending' : 'ascending') : 'none');
        setEntity(th, columns[y], path[y]);
      }
      // row headers and cells. The row's path is the datagrid's own row id (__ID__ of a grouped view is its path).
      const ids = (plugin.model && plugin.model._ids) || [];
      for (const tr of table.querySelectorAll('tbody tr')) {
        const first = tr.firstElementChild && table.getMeta(tr.firstElementChild);
        if (!first) continue;
        const id = ids[first.y - (first.y0 || 0)];
        const path = Array.isArray(id) ? id.map((v) => (v == null ? '' : String(v))) : [];
        const depth = path.length;
        tr.classList.toggle('vtp-total', depth === 0);
        for (const cell of tr.children) {
          const meta = table.getMeta(cell);
          if (!meta) continue;
          if (cell.tagName === 'TH') {
            if (meta.row_header_x !== depth) {   // an indent / spacer cell: no header semantics (it has no text)
              cell.removeAttribute('data-entity'); cell.removeAttribute('tabindex'); cell.removeAttribute('aria-expanded'); delete cell.dataset.row;
              if (!cell.textContent.trim()) cell.setAttribute('role', 'none'); else cell.removeAttribute('role');
              continue;
            }
            cell.removeAttribute('role');
            cell.dataset.row = path.join(' › ');
            if (cell.classList.contains('psp-tree-label')) {
              this._y0 = first.y0 || 0;
              const open = this._isOpen(plugin.model, first.y, depth);
              if (open !== null) { cell.classList.toggle('psp-tree-label-collapse', open); cell.classList.toggle('psp-tree-label-expand', !open); }
              cell.setAttribute('aria-expanded', String(open !== false && cell.classList.contains('psp-tree-label-collapse')));
            } else cell.removeAttribute('aria-expanded');
            if (depth === 0) { cell.textContent = 'All runs'; cell.removeAttribute('data-entity'); cell.removeAttribute('tabindex'); continue; }
            setEntity(cell, rows[depth - 1], path[depth - 1]);
            continue;
          }
          if (!Array.isArray(meta.column_header) || meta.column_header[columns.length] !== kpi.id) continue;
          const colPath = meta.column_header.slice(0, columns.length).map((v) => (v == null ? '' : String(v)));
          const value = typeof meta.user === 'number' && Number.isFinite(meta.user) ? meta.user : null;
          const s = totals.get(path.join(SEP) + '\u0002' + colPath.join(SEP));
          cell.textContent = compact(kpi, value);
          cell.classList.toggle('vtp-null', value == null);
          const where = `${depth ? path.join(' · ') : 'all runs'} × ${colPath.join(' · ')}`;
          if (kpi.count) {
            cell.title = value == null ? `no runs (${where})` : `${format(kpi, value)} run${value === 1 ? '' : 's'}, counted from rows (${where})`;
          } else if (value == null) {
            cell.title = s && s.n ? `not measured: ${s.n} run${s.n === 1 ? '' : 's'} here but no ${kpi.den} (${where})` : `not measured: no runs (${where})`;
          } else if (s) {
            const times = kpi.times && kpi.times !== 1 ? `${kpi.times} × ` : '';
            cell.title = `${kpi.title} ${format(kpi, value)} = ${times}${fmtSum(s.num)} ${kpi.numLabel || kpi.num} / ${fmtSum(s.den)} ${kpi.denLabel || kpi.den} · ${s.n.toLocaleString('en-US')} run${s.n === 1 ? '' : 's'} (${where})`;
          } else cell.title = `${kpi.title} ${format(kpi, value)} (${where})`;
          cell.dataset.n = s ? String(s.n) : '0';
          cell.dataset.row = path.join(' › ');
          cell.dataset.col = colPath.join(' › ');
        }
      }
      this._fit(table, plugin);
    }

    /** Embedded, the box is as tall as its rows (up to max-height, 560 px), so a collapsed roll-up is not a short table
        in a tall empty frame; the datagrid scrolls inside the box, never the page. Maximized, it fills the view. */
    _fit(table, plugin) {
      if (this.maximized) return;
      const rows = plugin.model && plugin.model._num_rows;
      const head = table.querySelector('thead');
      const row = table.querySelector('tbody tr');
      if (!rows || !head || !row) return;
      const max = Number(this.getAttribute('max-height')) || 560;
      const top = table.getBoundingClientRect().top - this._grid.getBoundingClientRect().top;
      const want = Math.min(max, Math.ceil(Math.max(0, top) + head.offsetHeight + rows * row.offsetHeight + 18));
      if (Math.abs((this._fitted || 0) - want) > 1) { this._fitted = want; this._grid.style.height = want + 'px'; }
    }
  }

  if (!customElements.get('vt-pivot')) customElements.define('vt-pivot', VtPivot);
  VT.pivot = { engine, KPIS, format, compact, shape, sums, passes, preload: () => engine.ready() };
})();
