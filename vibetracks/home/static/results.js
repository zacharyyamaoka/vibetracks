/* VT.results · the track's standard Results tab: <vt-pivot> over its run table (2026-10-14; docs/peps/0006, "Tabs").

   Zach, Oct 14: "I like how you list it in the rung order, but ... rollups ... selectively expand ... sort"; "When I
   think about the unit of iteration ... model and environment, those certainly are two key dimensions". A track whose
   note says `vibe-kpi` gets this tab; the pivot itself is lane P's <vt-pivot> (static/pivot.js, Perspective 5.6.0).

   DATA
     GET ../kpi/runs?track= (every run, up to the route's cap) and ../kpi/facets?track= (VT.cards' cache), plus the
     catalog from ../kpi/doc?track= (the same cached document the Overview's KPI head reads). The catalog's KPIs map
     onto the pivot's ratio-of-sums KPIs (VT.results.kpis):
       aggregate ratio    {num, den, times}            -> Σnum / Σden × times (a weighted mean by den, exactly)
       aggregate quotient {num: kpi A, den: kpi B, k}  -> per run k × A / B; when A and B are ratios over the same
                          denominator this is Σ A.num / Σ B.num × k × A.times / B.times (lane P's sppm =
                          60 × Σsuccesses / Σcompute_s_sum); the pivot weights each run by the composite's denominator
       no aggregate       skipped, and named in the tab's footnote (a p95 cannot be recomputed from sums)
     Default rows: the model catalog's roll-up (model family) → model; columns: the environment catalog's roll-up
     (its tier) → environment; both in the catalogs' rung order (`order`).

   KEEP-ALIVE (docs/peps/0005, "Keep-alive"): the home re-renders its whole page every 10 s, which would destroy and
   rebuild Perspective. So the pivot lives in a VT.keep host (keep.js) laid over the slot this tab renders, never in
   the page itself. Data is replaced only when the run table's stamp (size and mtime, trackDoc.files.runs_stamp)
   changes; rows, columns, sort and the groups the user opened stay as they are. Leaving the tab hides the host; it
   never removes the pivot. */
(function () {
  'use strict';
  const VT = (window.VT = window.VT || {});
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const pivots = new Map();   // track id -> {el, stamp, loading, error, notes, skipped, total, shown}
  const KEY = (id) => `results:${id}`;

  // the track's KPI document, assembled from the bundle by kpi-chart.js (VT.kpi.load): the same one the Overview reads
  const kpiDoc = (id) => (VT.kpi && VT.kpi.load ? VT.kpi.load(id) : { data: null, error: 'the KPI view is not loaded' });

  // ------------------------------------------------------------------ catalog KPIs -> pivot KPIs
  const isPercent = (k) => k.format === 'percent' || (k.display && k.display.format === 'percent') || k.unit === '%' || k.unit === 'probability';
  function shapeKpi(k, num, den, times) {
    const pct = isPercent(k);
    const ms = !pct && k.display && k.display.format === 'milliseconds' && k.unit === 's';
    return { id: k.id, title: k.title || k.id, long: k.title || k.id, unit: pct ? '%' : ms ? 'ms' : (k.unit || ''),
      num, den, times: ms ? times * 1000 : times, decimals: pct ? 1 : ms ? 0 : (typeof k.decimals === 'number' ? k.decimals : 2),
      percent: pct, direction: k.direction || 'higher', numLabel: num, denLabel: den };
  }
  /** The pivot's KPIs from a vt-kpi catalog, plus what was skipped and what a cell cannot say (the footnote). */
  function kpis(catalog, runs) {
    const list = (catalog && catalog.kpis) || [];
    const byId = {};
    list.forEach((k) => { if (k && k.id) byId[k.id] = k; });
    const out = [], skipped = [], notes = [];
    const differ = (a, b) => (runs || []).filter((r) => { const m = r.metrics || {}; return m[a] !== m[b]; }).length;
    for (const k of list) {
      if (!k || !k.id) continue;
      const a = k.aggregate;
      if (!a) { skipped.push({ id: k.id, title: k.title || k.id, why: 'no aggregate (not computable from run sums)' }); continue; }
      if (a.op === 'ratio' && a.num && a.den) {
        out.push(shapeKpi(k, a.num, a.den, a.times || 1));
        if (a.stratify_by) notes.push(`${k.title || k.id}: a cell pools its runs (Σ / Σ); the catalog's equal weight per ${a.stratify_by} applies only to the headline, so a cell spanning several ${a.stratify_by}s can differ from it.`);
        continue;
      }
      const n = a.op === 'quotient' && byId[a.num] && byId[a.num].aggregate, d = a.op === 'quotient' && byId[a.den] && byId[a.den].aggregate;
      if (n && d && n.op === 'ratio' && d.op === 'ratio') {
        out.push(shapeKpi(k, n.num, d.num, (a.times || 1) * (n.times || 1) / (d.times || 1)));
        if (n.den !== d.den) {
          const off = differ(n.den, d.den);
          notes.push(`${k.title || k.id} = ${a.times || 1} × Σ${n.num} / Σ${d.num}: exact when ${n.den} equals ${d.den} on every run (${off ? `${off} run${off === 1 ? '' : 's'} differ` : 'it does on all of these runs'}).`);
        }
        continue;
      }
      skipped.push({ id: k.id, title: k.title || k.id, why: `aggregate ${a.op || '?'} the pivot cannot express` });
    }
    // a KPI over a metric no run carries cannot fill a cell: say so instead of drawing an empty pivot
    const carried = new Set((runs || []).flatMap((r) => Object.keys(r.metrics || {})));
    const usable = out.filter((k) => {
      const missing = [k.num, k.den].filter((m) => !carried.has(m));
      if (missing.length) skipped.push({ id: k.id, title: k.title, why: `the runs carry no ${missing.join(' or ')}` });
      return !missing.length;
    });
    return { kpis: usable, skipped, notes };
  }

  function makePivot(t) {
    const el = document.createElement('vt-pivot');
    el.id = `vt-results-${t.id}`;
    el.dataset.testid = 'vt-results-pivot';
    // WHY the catalogs' roll-ups and not the facet columns: they carry the rung order and the families
    // (models_catalog's group rolls M3.bandit and M3.dense up into one family; the env catalog's group is its tier).
    el.setAttribute('rows', 'model.group,model');
    el.setAttribute('columns', 'env.group,env');
    // WHY no track attribute: with one the pivot fetches the runs itself on connect; here the data comes from feed(),
    // once per run-table stamp. The host carries data-entity-track, so its hover cards read this track's catalog.
    return el;
  }
  function pivotFor(t) {
    let p = pivots.get(t.id);
    if (!p) {
      p = { el: makePivot(t), stamp: null, loading: false, error: null, notes: [], skipped: [], total: null, shown: null, pending: null, data: null };
      pivots.set(t.id, p);
    }
    return p;
  }

  /** The runs (the rows of the track's runs files, as the bundle carries them) and the facets, mapped once per KPI
   *  document (its stamp); the data waits in p.pending for apply(). WHY rows and not a route: /kpi/runs is retired on
   *  vt serve, and the pivot is the one place the page aggregates, over rows it was given, labelled "from rows" (P6). */
  function feed(t, p, stamp, doc) {
    if (p.loading || p.stamp === stamp) return;
    p.loading = true;
    const runsP = Promise.resolve({ runs: (doc && doc.runs) || [] });
    const facetsP = VT.cards ? VT.cards.load(t.id) : Promise.resolve({});
    Promise.all([runsP, facetsP]).then(([body, facets]) => {
      const runs = Array.isArray(body.runs) ? body.runs : [];
      const mapped = kpis(doc && doc.catalog, runs);
      p.notes = mapped.notes; p.skipped = mapped.skipped; p.total = body.total != null ? body.total : runs.length; p.shown = runs.length;
      p.error = null; p.stamp = stamp;
      // WHY "Tier": an environment catalog's roll-up is its tier (docs/peps/0006, decision 5: environment -> tier)
      // WHY the catalog's KPIs even when none can be pivoted (V-02): an empty list makes the pivot count runs, from
      // rows; leaving it out made the pivot fall back to grasp-bench's KPIs, which no other track's runs carry
      p.countOnly = !mapped.kpis.length;
      p.pending = { runs, facets: facets || {}, kpis: mapped.kpis, labels: { 'env.group': 'Tier' } };
    }).catch((err) => { p.error = err && err.message ? err.message : String(err); })
      .finally(() => { p.loading = false; if (VT.render) VT.render(); });
  }

  /** Hands the pivot its data, but only while its host is shown and on screen. WHY: Perspective 5 cannot draw into a
      box outside the viewport or display:none ("No View for panel") and stays broken after; a pivot that broke anyway
      (a tab switch during its first draw) is replaced by a fresh one with the same view state and data. */
  function apply(t, p, host) {
    if (p.el.dataset.state === 'error' && p.data) {
      const fresh = makePivot(t);
      for (const name of ['kpi', 'rows', 'columns', 'sort', 'sort-by', 'expand', 'filter']) {
        if (p.el.hasAttribute(name)) fresh.setAttribute(name, p.el.getAttribute(name));
      }
      p.el = fresh;
      p.pending = p.pending || p.data;
      host.replaceChildren(fresh);
    }
    if (p.seen) { p.seen.disconnect(); p.seen = null; }
    if (!p.pending) return;
    // a new observer on every render: its first callback says where the host is now (shown again in the same place
    // is no intersection change, so an old observer would never fire)
    const seen = (p.seen = new IntersectionObserver((entries) => {
      if (!entries.some((e) => e.isIntersecting) || host.hidden || !p.pending) return;
      seen.disconnect();
      p.seen = null;
      p.data = p.pending;
      p.pending = null;
      p.el.data = p.data;
    }));
    seen.observe(host);
  }

  /** The Results tab body: a placeholder the pivot is laid over, and the footnote. */
  function tab(t) {
    const e = kpiDoc(t.id);
    const p = pivotFor(t);
    if (!e.data && e.error) return `<div class="banner" data-testid="vt-results-error">The track's KPI producer could not be read: ${esc(e.error)}</div>`;
    const counted = p.total != null && p.shown != null && p.total > p.shown ? `<p class="pg-note">Showing the newest ${p.shown.toLocaleString('en-US')} of ${p.total.toLocaleString('en-US')} runs (the runs route's cap).</p>` : '';
    // WHY folded: the caveats are true and worth one click, not a paragraph under every glance (calm, progressive)
    const why = p.countOnly ? [`<li data-testid="vt-results-count-only">No KPI of this track declares an aggregate (a ratio of run sums), so no KPI is pivoted: each cell counts its runs, from rows. The KPIs themselves are on the Overview, computed by vt state.</li>`] : [];
    const items = why.concat(p.notes.map((n) => `<li>${esc(n)}</li>`), p.skipped.map((k) => `<li>Not in the pivot: ${esc(k.title)} (${esc(k.why)}).</li>`));
    const summary = [p.countOnly ? 'Why the cells count runs' : '', p.notes.length ? 'How a cell is computed' : '', p.skipped.length ? `${p.skipped.length} KPI${p.skipped.length === 1 ? '' : 's'} not in the pivot` : ''].filter(Boolean).join(' · ');
    const foot = items.length ? `<details class="pg-note vt-results-foot" data-testid="vt-results-foot"><summary>${summary}</summary><ul>${items.join('')}</ul></details>` : '';
    const msg = p.error ? `<div class="banner">The runs could not be read: ${esc(p.error)}</div>` : '';
    return `<p class="pg-p faint vt-results-lede">Every run of the track, pivoted <b data-testid="vt-results-from-rows">from rows</b>: rows roll up to model families, columns to tiers, both in rung order. A cell is computed here from the runs it holds; the headline KPIs come from vt state, never from this table. Click a group to open it, a column header to sort by it; ⤢ or <kbd>f</kbd> fills the window.</p>${msg}
      ${VT.keep.slot(KEY(t.id), { mode: 'host', cls: 'vt-results-slot', testid: 'vt-results-slot' })}${counted}${foot}`;
  }

  /** After the Results tab rendered: the pivot into its kept host over the slot, fed when the run table's stamp moved. */
  function after(t, d) {
    const e = kpiDoc(t.id);
    const p = pivotFor(t);
    if (e.data) feed(t, p, String(e.at), e.data);
    const host = VT.keep.mount(KEY(t.id), p.el, { mode: 'host' });
    host.setAttribute('data-entity-track', t.id);
    host.dataset.testid = 'vt-results-host';
    apply(t, p, host);
  }

  /** On the Overview of a track with a run table: warm the engine and the runs while the page is idle, so the first
      click on Results only builds the table. */
  function prefetch(t, d) {
    const files = (d && d.files) || {};
    if (!t || !files.kpi) return;
    const p = pivotFor(t);
    if (p.stamp || p.loading || p.prefetching) return;
    p.prefetching = true;
    const go = () => {
      p.prefetching = false;
      const e = kpiDoc(t.id);
      if (VT.pivot && VT.pivot.preload) VT.pivot.preload().catch(() => {});
      if (e.data) feed(t, p, String(e.at), e.data);
    };
    if (window.requestIdleCallback) window.requestIdleCallback(go, { timeout: 2000 }); else setTimeout(go, 800);
  }

  VT.results = { kpis, tab, after, prefetch, pivots };
})();
