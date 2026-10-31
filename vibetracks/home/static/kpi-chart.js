/* Vibe Tracks · KPI progress chart and drill-down (2026-10-14; docs/peps/0005 "Runs in, KPIs out").
   Zach, Oct 14: "the top level KPIs its like weights and biases and stuff its just graphs this can be standard across
   everything" · "I would like the option to drill down if I click the KPI chart ... see what runs, items etc are
   associated with the different points" · "It really gives you this feeling like you are iteratively improving".

   One renderer for every track whose note says `vibe-kpi` (its document assembled from the bundle, below; a track file
   that names no producer catalog has none, and the Overview says "not measured"). Three parts:

   - VT.kpi.section(track): the track Overview's KPI head, a string part (it survives the 10 s re-render): the L0 tile,
     larger, with a small progress chart (plain SVG, the ruckig pattern), and the L1 tiles beside it. A click opens the
     side peek (vt-peek.js) at that KPI.
   - <vt-kpi-progress>: the island. "How we got here" (bam_ruckig's report, renderHistory()) on Apache ECharts 6.1
     (vendor/echarts, loaded lazily): one panel per KPI stacked on a shared x (run order or time), a marker per point,
     shape by lane (circle, square, triangle, diamond), filled = measured / sealed, hollow = estimate / stand-in (or the
     catalog's marks.hollow_by: ruckig's quick tier), a thin line joining a lane's points, the latest point in blue
     with its value at the right, gates and targets as dashed reference lines, the oracle (labels.role "reference") as
     a dotted reference line and never a mark, a bench_version change as a separator, events in two label rows placed by
     measured width, out-of-range points as "↑ value" at the panel top (catalog display.clip), log scale where
     declared, a crosshair tooltip listing every panel, drag-to-zoom and a slider. It keeps its ECharts instance and
     its zoom across data updates and redraws only when the data, the options, the theme or the width changed.
   - <vt-kpi-drilldown>: the peek's KPI view: Track › KPI › point › run › item, each level one crumb (the hash holds the
     stack, so Back and refresh work). KPI: the focused KPI's panel alone (Oct 27), presets 7 d / 30 d / all, run
     order ↔ time, slice-by facet (a breakdown table), "Compare with…" (one more KPI's panel under it on the shared x),
     the formula line, then what helps read that one KPI: its latest distribution (a point's `hist`), the KPIs under it
     beside it, agent hours per day against it (a per-day KPI), the runs behind its latest reading, and a table of
     every point drawn. Point: value, CI, n, status, commit, champion, event, and exactly its source.run_ids
     (GET ../kpi/runs). Run: its items (GET ../kpi/items) with media thumbnails (VT.media.thumbs when lane M's viewer
     is loaded, else plain links). Item: its media, fields and the producer's own deep link (catalog links.item).

   Truthful rendering: null is "not measured", never 0; authored text is escaped, never clipped without an ellipsis
   and its full value on hover. Model and env values are wrapped as <span data-entity="model:…"> for the hover cards.

   Lane K2 (docs/peps/0005, "Addendum (lane K2)"), from real grasping data:
   - The y-domain is the measured points plus the gates, target and static reference_lines within 3× their span; the
     oracle never stretches it (grasping's computes in tens of seconds against sub-second data). A line outside the domain is an edge label
     ("↑ oracle 40 s"). The oracle line follows the catalog's reference.primary model, says "ceiling (oracle)" only
     when reference.is_bound, sits at its latest value and steps only where that model's value changed.
   - A run strip under each panel (the doc's activity): every finished run a small mark, shape by lane, hollow when
     not counted; a click or a brush across it lists those runs in the peek (Track › KPI › runs › run › item). Drawn
     only when the runs are not already the points (ruckig's are).
   - "Moving slices" in the peek: vt state's kpis[].moving (the counted slice series that moved over 7 d, ranked by vt
     state, never here); one click slices by it.
   - The doc is polled with If-None-Match: an unchanged doc is a 304 with no body.

   VT-076, Zach (Oct 23): "we should support multiple lines in a KPI tracker... like I imagine right now putting these
   3 lines in one chart... so more compact than 3". A KPI whose catalog says lines_by (vt state writes kpis[].lines:
   each line's latest, best, 7-day change, trend and points) is ONE panel with one line per value: the same axis, unit,
   better-direction, gates and target; a line's colour and marker shape follow its place in vt state's order, so a new
   platform never repaints the others; a small legend names each line with its latest; the drill-down's table keeps
   each line's latest and trend; a line with no number draws nothing and reads "not measured". Nothing is grouped or
   computed here (P6): the points drawn are vt state's, matched back to the producer's own rows only to open them. A
   KPI without lines_by is drawn exactly as before. */
(function () {
  'use strict';
  const VT = (window.VT = window.VT || {});
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const DAY = 86400000;
  const SHAPES = ['circle', 'square', 'triangle', 'diamond'];
  const EC_SYMBOL = { circle: 'circle', square: 'rect', triangle: 'triangle', diamond: 'diamond' };
  const HOLLOW_STATUS = new Set(['estimate', 'stand-in']);
  const OPS = { '>=': '≥', '<=': '≤', '>': '>', '<': '<' };
  const ECHARTS_URL = 'static/vendor/echarts/echarts.common.min.js';
  const K = (VT.kpi = VT.kpi || {});

  // ================================================================== numbers, times, words
  const ms = (t) => { const v = Date.parse(t); return isNaN(v) ? null : v; };
  const num = (v) => typeof v === 'number' && isFinite(v);
  // WHY core.js's: the Home's headline and a parent's sub-track rows print the same numbers as the tiles, one way (V-12)
  const fmt = VT.fmtKpi;
  K.fmt = fmt;
  /** The fewest decimals (0–8) that write x exactly: 0.25 -> 2, 0.5 -> 1, 2 -> 0. */
  const decimalsOf = (x) => { for (let d = 0; d <= 8; d++) { const s = x * 10 ** d; if (Math.abs(s - Math.round(s)) < 1e-6 * Math.max(1, Math.abs(s))) return d; } return 8; };
  /** An axis tick's label, its decimals taken from the axis's tick step (V-05): a step of 0.5 writes 120.0, 120.5, 121.0,
   *  never fmt's "120, 121, 121" (0 decimals at 100 and above); a percent axis steps in points of the percent.
   *  Without the step (not laid out yet), the value's own decimals, at most 4. A value off the step's grid is the axis's
   *  own min or max (the panel's padding, never a tick ECharts labels: showMinLabel / showMaxLabel are off): ''. */
  K.tick = function tick(v, interval, kpi) {
    if (!num(v)) return '';
    const pct = !!(kpi && kpi.format === 'percent');
    const scale = pct ? 100 : 1;
    const step = num(interval) && interval > 0 ? interval : null;
    if (step != null) { const k = v / step; if (Math.abs(k - Math.round(k)) > 1e-6 * Math.max(1, Math.abs(k))) return ''; }
    const d = Math.min(6, step != null ? decimalsOf(step * scale) : Math.min(4, decimalsOf(v * scale)));
    const text = (v * scale).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
    return pct ? `${text} %` : text;
  };
  /** A KPI in minutes (time to signal) reads in its largest unit, its exact minutes in a title (round 5). */
  const isMinutes = (kpi) => !!(kpi && kpi.unit === 'min' && kpi.format !== 'percent');
  const withUnit = (v, kpi) => (num(v) && isMinutes(kpi) ? VT.fmtMinutes(v)
    : num(v) && kpi && kpi.unit && kpi.format !== 'percent' ? `${fmt(v, kpi)} ${kpi.unit}` : fmt(v, kpi));
  const signed = VT.signedKpi;
  K.signed = signed;
  const when = (t) => { const d = new Date(t); return isNaN(d) ? String(t || '') : d.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }); };
  const day = (t) => { const d = new Date(t); return isNaN(d) ? '' : d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' }); };
  const better = (kpi) => (kpi && (kpi.direction === 'lower' || kpi.direction === 'min') ? 'lower' : 'higher');
  const isRef = (p) => (p.labels || {}).role === 'reference';
  const whole = (p) => !p.slice || !Object.keys(p.slice).length;
  const entity = (facet, value) => (value == null ? '<span class="unk-big">none</span>'
    : `<span class="vtk-ent" data-entity="${esc(facet)}:${esc(value)}" title="${esc(value)}">${esc(value)}</span>`);
  const ENTITY_FACETS = new Set(['model', 'env']);
  const facetValue = (facet, value) => (ENTITY_FACETS.has(facet) ? entity(facet, value) : `<span title="${esc(value)}">${esc(value == null ? 'none' : value)}</span>`);

  // ================================================================== the doc, from the bundle (PEP 0011 §6)
  // The chart's document {catalog, series, summary, sources, activity} is assembled from what the bundle carries, never
  // fetched from a computing route (/kpi/doc is retired on vt serve):
  //   catalog.kpis  the track file's kpis[] (vt state already merged the vibe-kpi folders: first folder wins), each with
  //                 its display fields (format, display, reference, formula, …) looked up in the catalog of its folder;
  //   catalog.gates the track file's gates[], each with its bound from the first catalog that defines it;
  //   series        every folder's kpi_series.jsonl rows, unioned (series are unioned, PEP 0011 §2.1), as written;
  //   summary       the track file's kpis[] latest / best / change, as vt state computed them.
  // Nothing here computes a value: the chart draws points it was given (P6).
  K.docUrl = (trackId) => `tracks/${encodeURIComponent(trackId)}.json`;
  const docs = {};
  const refsOf = (f) => ((f && f.refs && f.refs.kpi) || []).filter((k) => k && k.catalog);
  /** Whether a track file names any producer catalog: no catalog, no KPI chart (the 404 of the old route). */
  K.has = (f) => refsOf(f).length > 0;
  async function assemble(f) {
    const refs = refsOf(f);
    const read = await Promise.all(refs.map(async (k) => {
      // WHY skipped away from its machine (the owner's view online, PEP 0011b): a {local} or {repo, path} folder is read
      // on its own machine only, so online its files are never served; the chart still draws the other folders, and
      // this folder's KPIs keep the values vt state computed (the track file), without points (track.js says so)
      if (k.local_only && VT.B.online()) return { ref: k, catalog: {}, series: [], runs: [], away: true };
      const [catalog, series, runs] = await Promise.all([
        VT.B.text(k.catalog).then((t) => JSON.parse(t)),
        k.series ? VT.B.jsonl(k.series).catch(() => []) : Promise.resolve([]),
        k.runs ? VT.B.jsonl(k.runs).catch(() => []) : Promise.resolve([]),
      ]);
      return { ref: k, catalog: catalog || {}, series, runs };
    }));
    const byFolder = {};
    read.forEach((x) => { byFolder[x.ref.folder] = x; });
    const first = read[0] ? read[0].catalog : {};
    const findIn = (list, id) => { for (const x of read) { const hit = ((x.catalog[list]) || []).find((k) => k && k.id === id); if (hit) return hit; } return null; };
    const kpis = (f.kpis || []).map((k) => {
      const own = ((byFolder[k.folder] || {}).catalog || {}).kpis || [];
      const entry = own.find((c) => c && c.id === k.id) || findIn('kpis', k.id) || {};
      // headline_role: the track file's row carries the catalog's (PEP 0011 contract D); an older bundle's row does
      // not, and then the catalog entry's own field stands (the same value, read, never worked out here)
      const role = Object.prototype.hasOwnProperty.call(k, 'headline_role') ? k.headline_role : entry.headline_role;
      // WHY the folder's unit_of_iteration on each KPI (PEP 0014): the doc keeps only the first catalog's top-level
      // fields, and a per-day KPI read from another folder (ClaudeParty's blocked minutes) must still say it is per day
      const folderCat = (byFolder[k.folder] || {}).catalog || {};
      return Object.assign({ unit_of_iteration: typeof folderCat.unit_of_iteration === 'string' ? folderCat.unit_of_iteration : null }, entry, { id: k.id, title: k.title || entry.title || k.id, level: k.level, unit: k.unit != null ? k.unit : entry.unit,
        direction: k.direction || entry.direction, target: k.target != null ? k.target : entry.target, folder: k.folder, headline_role: role == null ? null : role,
        // PEP 0012 §2.2: vt state's group ("Tests": the spec producer's KPIs), drawn as its own head; null for the note's own
        group: typeof k.group === 'string' ? k.group : null });
    });
    // each gate with its bound from the catalog and vt state's verdict (pass, t) from the track file
    const gates = (f.gates || []).map((g) => Object.assign({}, findIn('gates', g.id) || {}, { id: g.id, title: g.title || g.id, order: g.order, due: g.due,
      milestone: g.milestone, pass: g.pass === true ? true : g.pass === false ? false : null, t: g.t || null,
      // VT-076: a gate on a lines KPI, read per line by vt state (its pass is the worst line's)
      lines: Array.isArray(g.lines) ? g.lines : null }));
    const summary = {};
    for (const k of f.kpis || []) {
      // WHY n and runs apart (V-01): n is the latest point's sample size (attempts, checks), runs is how many runs it was
      // computed from (vt state's latest.runs = its source.run_ids); a regression's tile said "computed from N runs"
      // with N its number of checks, all from one run. A bundle with no latest.runs shows no run count at all (null),
      // never n in its place.
      summary[k.id] = { latest: k.latest ? { t: k.latest.t, value: k.latest.value, status: k.latest.status, n: k.latest.n == null ? null : k.latest.n,
        runs: typeof k.latest.runs === 'number' ? k.latest.runs : null,
        // PEP 0015: today's running value, as vt state flagged it (partial, as of when the producer last updated it)
        ...(k.latest.partial === true ? { partial: true, as_of: typeof k.latest.as_of === 'string' ? k.latest.as_of : null } : {}) } : null,
        // PEP 0015: vt state's freshness of the KPI (its producer's last write against its cadence), as written
        ...(k.fresh && typeof k.fresh === 'object' ? { fresh: k.fresh } : {}),
        best: k.best == null ? null : { value: k.best }, change: k.change, trend: k.trend, slices: k.slices || null, omitted: k.omitted || 0,
        // the moving slices vt state ranked (K-08: kpis[].moving), shown as written; absent means none are shown
        moving: k.moving && Array.isArray(k.moving.slices) ? k.moving : null,
        // VT-076: the lines vt state wrote for a lines_by KPI, as written (null: a KPI drawn as before)
        lines_by: typeof k.lines_by === 'string' && Array.isArray(k.lines) ? k.lines_by : null,
        lines: typeof k.lines_by === 'string' && Array.isArray(k.lines) ? k.lines : null, lines_omitted: k.lines_omitted || 0 };
    }
    // PEP 0015: a running value's newer line replaces the older at its kpi, t, slice and role (vt state's rules.settle),
    // per folder as vt state reads each folder, so the chart draws exactly the points vt state counted
    const settle = (lines) => (VT.live && VT.live.settle ? VT.live.settle(lines) : lines);
    const series = read.flatMap((x) => settle(x.series.filter((p) => p && p.kpi)));
    // A run's media and the facet catalogs name files relative to their producer folder: joined onto its refs here.
    const runs = read.flatMap((x) => x.runs.filter((r) => r && r.run_id).map((r) => Object.assign({}, r, { folder: x.ref.folder, runsRef: x.ref.runs || x.ref.catalog,
      // `available`: the drill-down offers a run's items only when its row names an items file
      items: r.items ? Object.assign({ available: !!r.items.path }, r.items) : null,
      media: (r.media || []).map((m) => Object.assign({}, m, { url: m.url || VT.B.ref(VT.B.refJoin(x.ref.runs || x.ref.catalog, m.path)) })) })));
    const facets = {};
    for (const x of read) {
      for (const [facet, rel] of Object.entries(x.catalog.facet_catalogs || {})) if (!(facet in facets)) facets[facet] = VT.B.refJoin(x.ref.catalog, rel);
    }
    return { track: f.id, catalog: Object.assign({}, first, { kpis, gates, marks: first.marks }), series, summary, runs, facets,
      sources: refs.map((k) => ({ kind: 'vt-kpi/1', folder: k.folder, local_only: !!k.local_only })), activity: [], problems: [] };
  }
  /** The KPI document of a track, VT.load's entry shape, rebuilt when its track file changed. */
  K.load = (trackId) => {
    const e = docs[trackId] || (docs[trackId] = { data: null, error: null, at: 0, inflight: false, status: null, of: null });
    const te = VT.B ? VT.B.track(trackId) : null;
    const f = te && te.data;
    if (!f) { if (te && te.error) { e.error = te.error; e.status = 404; } return e; }
    if (!K.has(f)) { e.data = null; e.status = 404; e.error = 'this track names no producer folder'; e.of = f; return e; }
    if (e.of !== f && !e.inflight) {
      e.inflight = true;
      const of = f;
      assemble(f).then((doc) => { e.data = doc; e.error = null; e.status = 200; })
        .catch((err) => { e.error = err && err.message ? err.message : String(err); e.status = 500; })
        .finally(() => {
          e.inflight = false; e.of = of; e.at = Date.now();
          (e.waiters || []).splice(0).forEach((resolve) => resolve(e));
          if (VT.render) VT.render();
        });
    }
    return e;
  };
  /** Resolves with the track's KPI entry once its doc has been assembled (or failed): cards.js, results.js. */
  K.whenLoaded = (trackId) => new Promise((resolve) => {
    const t0 = Date.now();
    (function poll() {
      const e = K.load(trackId);
      if ((e.data || e.error) && !e.inflight) { resolve(e); return; }
      if (e.inflight) { (e.waiters || (e.waiters = [])).push(resolve); return; }
      // the track file is still on its way: ask again shortly (the file's arrival is what starts the assembly)
      if (Date.now() - t0 > 15000) { resolve(e); return; }
      setTimeout(poll, 100);
    })();
  });
  /** The precomputed slices of a KPI (the track file's kpis[].slices: vt state's, for the latest point). */
  K.slicesOf = (doc, id) => (doc && doc.summary && doc.summary[id] && doc.summary[id].slices) || null;
  // The Refresh action (VT.invalidate) reaches this cache as it reached VT.load's.
  if (typeof VT.invalidate === 'function' && !VT.invalidate.kpi) {
    const invalidate = VT.invalidate;
    VT.invalidate = Object.assign((prefix) => { invalidate(prefix); for (const k of Object.keys(docs)) docs[k].of = null; }, { kpi: true });
  }
  K.kpisOf = (doc) => (doc.catalog.kpis || []).filter((k) => k && k.id);
  K.byId = (doc) => { const o = {}; K.kpisOf(doc).forEach((k) => { o[k.id] = k; }); return o; };
  /** Whether /kpi/slice can recompute the KPI (its aggregate, and a quotient's two KPIs', exist): no 422 asked for. */
  K.hasAggregate = function hasAggregate(doc, id, depth) {
    const k = K.byId(doc)[id], a = k && k.aggregate;
    if (!a || (depth || 0) > 8) return false;
    if (a.op === 'ratio') return true;
    return a.op === 'quotient' && hasAggregate(doc, a.num, (depth || 0) + 1) && hasAggregate(doc, a.den, (depth || 0) + 1);
  };
  K.headline = (doc) => {
    const list = K.kpisOf(doc);
    const l0 = list.filter((k) => k.level === 0);
    const l1 = list.filter((k) => k.level === 1);
    // level 2 and deeper: the track file's own rows (contract D 4), listed in the drill-down, never on the headline
    const l2 = list.filter((k) => typeof k.level === 'number' && k.level >= 2);
    return { l0, l1, l2, panels: l0.concat(l1).map((k) => k.id) };
  };

  /** A point's slice in words: {deployment: "can12"} -> "deployment can12" (keys sorted). */
  const sliceName = (s) => Object.keys(s || {}).sort().map((k) => `${k} ${s[k]}`).join(', ');
  K.sliceName = sliceName;
  /** The points a KPI's panel draws, from the series rows it was given: its whole (unsliced) points; a KPI that has none
   *  (a level-2 KPI vt state reports by slice only, latest null) draws every slice's points instead, one lane per slice
   *  value (contract D 4). Reference points are never marks. Nothing is aggregated: each mark is a producer's point. */
  K.pointsOf = function pointsOf(doc, id) {
    const mine = (doc.series || []).filter((p) => p && p.kpi === id && !isRef(p));
    const wholes = mine.filter(whole);
    const lines = K.linesOf(doc, id);
    if (lines) return { sliced: !wholes.length, lines, points: wholes.concat(linePoints(doc, id, lines, mine)) };
    return wholes.length || !mine.length ? { sliced: false, points: wholes } : { sliced: true, points: mine };
  };
  /** VT-076: a lines KPI's lines as vt state wrote them (the track file's kpis[].lines), each with its slot (its place
   *  in vt state's order: the colour and the marker shape follow it, never its rank) and its name; null for a KPI
   *  drawn as before. */
  K.linesOf = (doc, id) => {
    const s = doc && doc.summary && doc.summary[id];
    if (!s || !s.lines_by || !Array.isArray(s.lines)) return null;
    return s.lines.map((l, slot) => Object.assign({}, l, { slot, name: String(l.value), facet: s.lines_by,
      points: Array.isArray(l.points) ? l.points : [] }));
  };
  /** The points of a KPI's lines, one mark per point vt state wrote, each the producer's own row when one is at that
   *  second with that slice (so a click opens it, with its runs), else the point as vt state wrote it. WHY matched by
   *  parsed second, never by string: vt state writes UTC "Z" at second precision while a series keeps its offset. */
  function linePoints(doc, id, lines, mine) {
    const sec = (t) => Math.floor((ms(t) || 0) / 1000);
    const rows = {};
    for (const p of mine) if (!whole(p)) rows[`${sliceName(p.slice)}|${sec(p.t)}`] = p;
    return lines.flatMap((l) => l.points.map((q) => {
      const slice = { [l.facet]: l.value };
      const row = rows[`${sliceName(slice)}|${sec(q.t)}`];
      return Object.assign({}, row || { kpi: id, t: q.t, status: q.status, slice }, { value: q.value, line: l.slot });
    }));
  }
  const LINE_SLOTS = 8;
  /** The light slots, used only when kpi-chart.css is not loaded (the stylesheet's tokens win). */
  const SERIES_FALLBACK = ['#2a78d6', '#eb6834', '#1baf7a', '#eda100', '#e87ba4', '#008300', '#6250d6', '#e34948'];
  /** A line's colour slot class (kpi-chart.css --vt-series-1..8) and its marker shape: both follow its slot. */
  const lineShape = (slot) => SHAPES[slot % SHAPES.length];
  /** vt state's latest for a KPI ({t, value, …}, the track file's kpis[].latest), or null: "not measured". */
  K.latestOf = (doc, id) => { const s = (doc && doc.summary && doc.summary[id]) || {}; return s.latest && s.latest.t ? s.latest : null; };
  /** Whether a point counts toward the headline: no headline_role declared, or the point's labels.role is it. */
  const countsFor = (kpi, p) => !(kpi && kpi.headline_role) || (p.labels || {}).role === kpi.headline_role;

  /** Everything a panel draws, from the doc: one shared x (builds), per-panel points, references, gates, events. */
  K.model = function model(doc, panelIds, opts) {
    opts = Object.assign({ window: 'all', x: 'run', focus: panelIds[0] }, opts || {});
    const kpis = K.byId(doc);
    const marks = doc.catalog.marks || {};
    const shapeBy = marks.shape_by || 'lane';
    const hollowBy = marks.hollow_by || null;
    const gates = (doc.catalog.gates || []).filter((g) => g && g.bound && num(g.bound.value));
    const byTime = (a, b) => (ms(a.t) || 0) - (ms(b.t) || 0);
    // whole points only (marks and references): what the oracle line and its history read
    const series = (doc.series || []).filter((p) => whole(p) && panelIds.includes(p.kpi)).slice().sort(byTime);
    const drawnOf = {};
    for (const id of panelIds) drawnOf[id] = K.pointsOf(doc, id);
    const marked = panelIds.flatMap((id) => drawnOf[id].points).sort(byTime);
    // a whole point's lane is its labels[shape_by]; a sliced-only KPI's lane is its slice (one lane per slice value)
    const laneOf = (p) => (!whole(p) ? sliceName(p.slice) : String((p.labels || {})[shapeBy] == null ? 'all' : p.labels[shapeBy]));
    const lanes = [];
    for (const p of marked) {
      if (p.line != null) continue;           // a line's point (VT-076) is drawn with its line, never as a lane
      const lane = laneOf(p);
      if (!lanes.includes(lane)) lanes.push(lane);
    }
    const shapeOf = (lane) => SHAPES[Math.max(0, lanes.indexOf(lane)) % SHAPES.length];
    const focusPts = marked.filter((p) => p.kpi === opts.focus);
    const latestMs = Math.max(...(focusPts.length ? focusPts : marked).map((p) => ms(p.t) || 0), 0);
    const cut = opts.window === '7d' ? latestMs - 7 * DAY : opts.window === '30d' ? latestMs - 30 * DAY : -Infinity;
    const inWin = (p) => (ms(p.t) || 0) >= cut;
    const builds = [...new Set(marked.filter(inWin).map((p) => p.t))].sort((a, b) => ms(a) - ms(b));
    const index = {};
    builds.forEach((t, i) => { index[t] = i; });
    const xOf = (t) => (opts.x === 'time' ? ms(t) : index[t]);
    const hollow = (p) => HOLLOW_STATUS.has(p.status) || !!(hollowBy && (hollowBy.values || []).includes((p.labels || {})[hollowBy.label]));
    const panels = panelIds.map((id) => {
      const kpi = kpis[id] || { id, title: id };
      const all = drawnOf[id].points;
      // WHY vt state's latest, never the last point drawn (contract D 3): state's latest is the newest HEADLINE point
      // (whole, measured, of the KPI's headline_role); the last drawn point may be a candidate, a lane run or a null.
      // Times are compared parsed: state writes UTC "Z" while a series keeps its own offset.
      const lt = K.latestOf(doc, id);
      const ltMs = lt ? ms(lt.t) : null;
      const at = ltMs == null ? [] : all.filter((p) => p.line == null && ms(p.t) === ltMs && countsFor(kpi, p));
      const last = at.find((p) => p.value === lt.value) || at[0] || null;
      // VT-076: each line's latest is vt state's (kpis[].lines[].latest), its last point by construction; parsed times
      const lines = drawnOf[id].lines || null;
      const lineLast = {};
      for (const l of lines || []) {
        if (!l.latest) continue;
        const hit = all.filter((p) => p.line === l.slot && ms(p.t) === ms(l.latest.t));
        lineLast[l.slot] = hit[hit.length - 1] || null;
      }
      const pts = all.filter(inWin).map((p) => {
        if (p.line != null) {
          // a line's point: counted by vt state (it wrote only those), its shape its line's
          return { p, t: p.t, x: xOf(p.t), b: index[p.t], v: num(p.value) ? p.value : null, lane: null, line: p.line, shape: lineShape(p.line),
            hollow: hollow(p), uncounted: null, latest: false, lineLatest: lineLast[p.line] === p };
        }
        const lane = laneOf(p);
        // a point of another role than the KPI's headline_role: drawn hollow grey, never counted, never "latest"
        const off = !countsFor(kpi, p);
        return { p, t: p.t, x: xOf(p.t), b: index[p.t], v: num(p.value) ? p.value : null, lane, shape: shapeOf(lane), hollow: hollow(p) || off,
          uncounted: off ? String((p.labels || {}).role == null ? 'no role' : p.labels.role) : null, latest: p === last };
      });
      const refAll = series.filter((p) => p.kpi === id && isRef(p) && num(p.value));
      const reference = kpi.reference || {};
      return {
        // kpiLines: VT-076's lines (never `lines`, which are the catalog's static reference_lines below)
        id, kpi, pts, refs: K.refLine(kpi, refAll), refAll, last, sliced: drawnOf[id].sliced, kpiLines: lines,
        // the roles drawn but not counted (the legend's "not counted (<role>)")
        uncounted: [...new Set(pts.filter((q) => q.uncounted).map((q) => q.uncounted))],
        bound: reference.is_bound === true,
        // WHY "oracle" unless the catalog says it bounds: grasping's oracle is slow, so on SPPM it is no ceiling (Zach's
        // producer, Oct 14: "this line is NOT an upper bound here").
        refWord: reference.is_bound === true ? 'ceiling (oracle)' : 'oracle',
        lines: (kpi.reference_lines || []).filter((l) => l && num(l.value)),
        gates: gates.filter((g) => g.applies_to === id),
        target: num(kpi.target) ? kpi.target : kpi.target && num(kpi.target.value) ? kpi.target.value : null,
        log: kpi.scale === 'log', clip: kpi.display && Array.isArray(kpi.display.clip) ? kpi.display.clip : null,
      };
    });
    // Events (labels.event) and bench changes, one per build, read from the focused KPI first.
    const atBuild = {};
    for (const p of marked) if (index[p.t] != null) (atBuild[p.t] = atBuild[p.t] || []).push(p);
    const order = (list) => list.slice().sort((a, b) => (a.kpi === opts.focus ? -1 : 0) - (b.kpi === opts.focus ? -1 : 0));
    const events = [], benches = [];
    let prevBench = null;
    builds.forEach((t, i) => {
      const here = order(atBuild[t] || []);
      const ev = here.find((p) => (p.labels || {}).event);
      if (ev) events.push({ t, x: xOf(t), b: i, label: String(ev.labels.event), latest: i === builds.length - 1 });
      // WHY whole-bench points only (marked is whole(p) && !isRef(p)): a {bench_version: …} slice (grasping's sealed
      // header reading) is a slice value, and the oracle is no build; neither may draw a bench separator (lane K2).
      const bench = (here.find((p) => whole(p) && (p.source || {}).bench_version) || {}).source;
      const v = bench ? bench.bench_version : null;
      if (v && prevBench && v !== prevBench) benches.push({ t, b: i, x: opts.x === 'time' ? xOf(t) : i - 0.5, label: `bench ${v}` });
      if (v) prevBench = v;
    });
    // The run strip (lane K2): every run with a time, unless the runs are already the points (ruckig: a run is a build).
    const pointMs = new Set(marked.map((p) => ms(p.t)));
    const activity = (doc.activity || []).filter((r) => r && ms(r.t) != null);
    const strip = activity.some((r) => !pointMs.has(ms(r.t)));
    const runLanes = lanes.slice();
    const runs = strip ? activity.filter(inWin).map((r) => {
      const lane = r.lane == null ? 'none' : String(r.lane);
      if (!runLanes.includes(lane)) runLanes.push(lane);
      return { id: r.run_id, t: r.t, lane, hollow: r.counted === false };
    }) : [];
    const B = builds.map(ms), runMs = runs.map((r) => ms(r.t));
    const span = [Math.min(...runMs, ...B), Math.max(...runMs, ...B)];
    runs.forEach((r, k) => { r.shape = SHAPES[runLanes.indexOf(r.lane) % SHAPES.length]; r.x = opts.x === 'time' ? runMs[k] : runX(runMs[k], B, span); });
    return { kpis, panels, builds, lanes, shapeOf, events, benches, opts, latestMs, cut, legend: marks.legend || null, strip, runs, runLanes };
  };

  /** A run's x in run order: its place by time between the neighbouring builds (before the first build and after the
   *  last, spread over the half step the axis keeps there). */
  function runX(v, B, [lo, hi]) {
    const n = B.length;
    if (!n) return hi === lo ? 0 : -0.45 + 0.9 * (v - lo) / (hi - lo);
    if (v <= B[0]) return B[0] === lo ? 0 : -0.45 * (B[0] - v) / (B[0] - lo);
    if (v >= B[n - 1]) return hi === B[n - 1] ? n - 1 : n - 1 + 0.45 * (v - B[n - 1]) / (hi - B[n - 1]);
    let i = 0;
    while (i < n - 2 && v >= B[i + 1]) i++;
    return i + (B[i + 1] === B[i] ? 0 : (v - B[i]) / (B[i + 1] - B[i]));
  }

  /** The reference line's points: the catalog's reference.primary model, else the latest point's model, so two oracles
   *  emitted at every build (grasping: M1.oracle_exact and M1.oracle) never zig-zag into one line. */
  K.refLine = function refLine(kpi, refs) {
    if (!refs.length) return [];
    const primary = kpi && kpi.reference && kpi.reference.primary;
    const model = primary && refs.some((p) => (p.labels || {}).model === primary) ? primary : (refs[refs.length - 1].labels || {}).model;
    return refs.filter((p) => (p.labels || {}).model === model);
  };

  /** A panel's y-domain before padding (lane K2): its measured points, then its gates, target and static reference lines
   *  within 3× the points' span of them (log panels measure in log space). The oracle never widens it: grasping's
   *  computes in tens of seconds against sub-second data, and a line outside the domain is an edge label instead. */
  K.domain = function domain(p) {
    const ok = (v) => num(v) && (!p.log || v > 0);
    const L = (v) => (p.log ? Math.log(v) : v);
    const vals = p.pts.map((q) => q.v).filter(ok);
    const extra = p.gates.map((g) => g.bound.value).concat(p.target != null ? [p.target] : [], p.lines.map((l) => l.value)).filter(ok);
    if (!vals.length) {
      const all = extra.concat(p.refs.length ? [p.refs[p.refs.length - 1].value] : []).filter(ok);
      return all.length ? { lo: Math.min(...all), hi: Math.max(...all) } : { lo: 0, hi: 1 };
    }
    let lo = Math.min(...vals), hi = Math.max(...vals);
    const span = L(hi) - L(lo) || Math.abs(L(hi)) * 0.1 || 1;
    const a = L(lo) - 3 * span, b = L(hi) + 3 * span;
    for (const v of extra) if (L(v) >= a && L(v) <= b) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
    return { lo, hi };
  };

  /** Whether a panel draws a share: a percent KPI whose drawn points, gates, target and static lines all lie in [0, 1]
   *  (a percent above 100 %, a speed-up say, is no share and keeps its own axis). */
  K.isShare = function isShare(p) {
    if (!p || !p.kpi || p.kpi.format !== 'percent' || p.log) return false;
    const inside = (v) => !num(v) || (v >= 0 && v <= 1);
    return p.pts.every((q) => inside(q.v)) && p.gates.every((g) => inside(g.bound.value)) && inside(p.target) && p.lines.every((l) => inside(l.value));
  };

  /** What a panel draws beside its points, given the drawn y range [ymin, ymax]: the oracle (its latest value, steps
   *  where it changed) and the static lines inside the range, and an edge label for each one outside it. */
  K.frameLines = function frameLines(p, ymin, ymax) {
    const inside = (v) => v >= ymin - 1e-12 && v <= ymax + 1e-12;
    const out = { ref: null, lines: [], edges: [], marks: [] };
    // Gates and the target (V-06): inside the drawn range one dashed line per VALUE, its label naming every line there
    // ("gate ≥ 90.0 % · target 90.0 %" where a gate and a target coincide, which drew two overprinted labels); outside it an
    // edge label, so a target off the data's axis is never invisible (a calibration's target below every point it has).
    const same = (a, b) => Math.abs(a - b) <= 1e-9 * Math.max(1, Math.abs(a), Math.abs(b));
    const groups = [];
    const add = (value, kind, text, edgeText) => {
      const g = groups.find((x) => same(x.value, value));
      if (!g) { groups.push({ value, kind, texts: [text], edgeTexts: [edgeText] }); return; }
      if (kind === 'gate') g.kind = 'gate';
      if (!g.texts.includes(text)) { g.texts.push(text); g.edgeTexts.push(edgeText); }
    };
    for (const g of p.gates || []) {
      const op = OPS[g.bound.op] || g.bound.op;
      add(g.bound.value, 'gate', `gate ${op} ${fmt(g.bound.value, p.kpi)}`, `gate ${op} ${withUnit(g.bound.value, p.kpi)}`);
    }
    if (p.target != null) add(p.target, 'target', `target ${fmt(p.target, p.kpi)}`, `target ${withUnit(p.target, p.kpi)}`);
    // a label's wordings, longest first: where the full words find no free spot (W-03) a shorter one is drawn, an explicit
    // ellipsis and the full text on hover (truthful rendering: never clipped silently), the value alone last
    const clip = (str, n) => (str.length > n ? `${str.slice(0, n - 1).trimEnd()}…` : str);
    const shorter = (label, value) => [...new Set([28, 18, 10].map((k) => `${clip(label, k)} · ${value}`))];
    for (const g of groups) {
      // withUnit: the words with their unit ("target 1 mm"), for a label with room for them (the mini chart, W-12)
      const arrow = g.value > ymax ? '↑' : '↓';
      if (inside(g.value)) {
        out.marks.push({ value: g.value, kind: g.kind, text: g.texts.join(' · '), withUnit: g.edgeTexts.join(' · '),
          words: [...new Set([g.texts.join(' · ')].concat(g.texts, [fmt(g.value, p.kpi)]))] });
      }
      else out.edges.push({ kind: g.kind, top: g.value > ymax, text: `${arrow} ${g.edgeTexts.join(' · ')}`, words: [`${arrow} ${g.edgeTexts.join(' · ')}`, `${arrow} ${g.texts.join(' · ')}`] });
    }
    const ref = p.refs[p.refs.length - 1];
    if (ref) {
      const text = `${p.refWord} ${withUnit(ref.value, p.kpi)}`;
      const arrow = ref.value > ymax ? '↑' : '↓';
      if (inside(ref.value)) out.ref = { value: ref.value, text };
      else out.edges.push({ kind: 'ref', top: ref.value > ymax, text: `${arrow} ${text}`, words: [`${arrow} ${text}`, `${arrow} ${p.refWord.replace(' (oracle)', '')} ${fmt(ref.value, p.kpi)}`] });
    }
    for (const l of p.lines) {
      const label = l.label || 'reference', value = withUnit(l.value, p.kpi);
      const text = `${label} · ${value}`;
      const arrow = l.value > ymax ? '↑' : '↓';
      if (inside(l.value)) out.lines.push({ value: l.value, text, label, words: [text].concat(shorter(label, value), [value]) });
      else out.edges.push({ kind: 'line', top: l.value > ymax, text: `${arrow} ${text}`, words: [`${arrow} ${text}`].concat(shorter(label, value).map((t) => `${arrow} ${t}`), [`${arrow} ${value}`]) });
    }
    return out;
  };

  /** Which end of a panel an edge label hangs at: the end with fewer marks under where the label would sit, the right
   *  on a tie (the gate and target labels sit at the left). Marks are {fx, fy}, fractions of the plot's width and
   *  height (fy 1 = the top); wide is the label's width as a fraction of the plot's. `avoid` is the latest point's
   *  label ({fx0, fx1, fy}): an end whose band it reaches loses outright (V-06: grasping's latest value overprinted the
   *  "oracle" edge label). */
  function edgeSide(marks, top, wide, avoid) {
    const near = (q) => (top ? q.fy > 0.8 : q.fy < 0.2);
    const reach = Math.min(0.5, (wide || 0.2) + 0.05);
    let left = marks.filter((q) => near(q) && q.fx < reach).length, right = marks.filter((q) => near(q) && q.fx > 1 - reach).length;
    if (avoid && near(avoid)) {
      if (avoid.fx0 < reach) left += 1000;
      if (avoid.fx1 > 1 - reach) right += 1000;
    }
    return left < right ? 'left' : 'right';
  }

  /** The reference's history for the tooltip: per model, each value it took and since when. */
  K.refHistory = function refHistory(p) {
    const byModel = {};
    for (const r of p.refAll) {
      const model = (r.labels || {}).model || 'oracle';
      const list = byModel[model] || (byModel[model] = []);
      if (!list.length || list[list.length - 1].value !== r.value) list.push({ value: r.value, t: r.t });
    }
    return Object.keys(byModel).map((model) => ({ model, steps: byModel[model] }));
  };

  /** The drill-down's "Table view: every point": ONE ROW PER POINT of the first KPI (ids[0], the focused one), newest
   *  first; each other KPI's point shares a row at the same instant (the one with the same labels first: one producer
   *  run writes them together), else it is a row of its own. WHY (polish W-04): rows keyed by time alone dropped every
   *  point that shared a time with another (grasping: a champion and a candidate at one t; fewer rows than points).
   *  Nothing is computed: the rows are the producer's points, grouped for reading. */
  K.tableRows = function tableRows(doc, ids) {
    const sortedLabels = (l) => JSON.stringify(Object.keys(l || {}).sort().map((k) => [k, l[k]]));
    const of = (id) => (doc.series || []).filter((p) => p && p.kpi === id && whole(p) && !isRef(p));
    const rows = of(ids[0]).map((p) => ({ [ids[0]]: p }));
    const atInstant = {};
    const file = (r, p) => { (atInstant[ms(p.t)] = atInstant[ms(p.t)] || []).push(r); };
    rows.forEach((r) => file(r, r[ids[0]]));
    for (const id of ids.slice(1)) {
      for (const p of of(id)) {
        const here = atInstant[ms(p.t)] || [];
        const lab = sortedLabels(p.labels);
        const free = here.find((r) => !r[id] && ids.some((k) => r[k] && sortedLabels(r[k].labels) === lab)) || here.find((r) => !r[id]);
        if (free) free[id] = p;
        else { const r = { [id]: p }; rows.push(r); file(r, p); }
      }
    }
    const t = (r) => ms((r[ids.find((id) => r[id])] || {}).t) || 0;
    // newest first; a tie keeps the producer's own order (a stable sort)
    return rows.map((r, i) => [r, i]).sort((a, b) => t(b[0]) - t(a[0]) || a[1] - b[1]).map(([r]) => r);
  };

  // ================================================================== the Overview's KPI head (a string part)
  function markerSvg(shape, x, y, cls) {
    if (shape === 'square') return `<rect x="${(x - 3.2).toFixed(1)}" y="${(y - 3.2).toFixed(1)}" width="6.4" height="6.4" class="${cls}"/>`;
    if (shape === 'triangle') return `<path d="M${x.toFixed(1)},${(y - 4.2).toFixed(1)}l4,7.2h-8z" class="${cls}"/>`;
    if (shape === 'diamond') return `<path d="M${x.toFixed(1)},${(y - 4.4).toFixed(1)}l4.4,4.4l-4.4,4.4l-4.4,-4.4z" class="${cls}"/>`;
    return `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="3.6" class="${cls}"/>`;
  }
  // ------------------------------------------------------------------ labels that never overprint (polish W-03)
  // WHY (Zach's bar, "the graphs are tracking"; round 2's provers): the latest value's label was drawn over the oracle's
  // label (grasping: the value and the word ran together), over the points logged after it (ruckig: four lane points
  // under the latest label), and a reference line's label over the marks it crossed (aruco-studio). Every label is now a
  // box placed at the first of its candidate spots that sits on no mark and no label already placed; a label that may be
  // left out (its line keeps its hover title) is, when no spot is free; one that must show takes the spot it overlaps
  // least. The measure is the browser's own boxes (Pages/Track · Polish (views), W-03).
  /** Whether two boxes {x0, y0, x1, y1} overlap. */
  const meets = (a, b) => a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1;
  /** The first candidate ({box, …}) inside `bounds` that meets none of `taken`; else, when `must`, the one meeting the
   *  fewest (flagged overlap); else null. */
  K.place = function place(cands, taken, bounds, must) {
    let best = null, fewest = Infinity;
    for (const c of cands) {
      const b = c.box;
      const out = bounds && (b.x0 < bounds.x0 || b.x1 > bounds.x1 || b.y0 < bounds.y0 || b.y1 > bounds.y1);
      const hits = taken.reduce((n, t) => n + (meets(b, t) ? 1 : 0), 0) + (out ? 1000 : 0);
      if (!hits) return c;
      if (hits < fewest) { fewest = hits; best = c; }
    }
    return must && best ? Object.assign({ overlap: true }, best) : null;
  };
  let measureCtx = null;
  /** A text's width in px in the page's own font (the same fallback the page renders with). */
  K.textWidth = function textWidth(text, px, weight) {
    if (!measureCtx) measureCtx = document.createElement('canvas').getContext('2d');
    const fam = (getComputedStyle(document.documentElement).getPropertyValue('--font') || '').trim() || 'system-ui, sans-serif';
    measureCtx.font = `${weight || 400} ${px}px ${fam}`;
    return measureCtx.measureText(String(text)).width;
  };
  /** An SVG text's box from its anchor (x, baseline y): the em box with room for ascent and descent, 1 px around. */
  function svgTextBox(text, x, y, px, weight, anchor) {
    const w = K.textWidth(text, px, weight);
    const x0 = anchor === 'end' ? x - w : anchor === 'middle' ? x - w / 2 : x;
    return { x0: x0 - 1, x1: x0 + w + 1, y0: y - px - 1, y1: y + px * 0.3 + 1 };
  }

  /** The small progress chart: the ruckig pattern in plain SVG (no library: it is redrawn on every poll). */
  K.miniSvg = function miniSvg(doc, kpiId, w, h) {
    const m = K.model(doc, [kpiId], { window: 'all', x: 'run', focus: kpiId });
    const panel = m.panels[0];
    const pts = panel.pts.filter((q) => q.v != null && (!panel.log || q.v > 0));
    const n = Math.max(1, m.builds.length);
    // a lines KPI's latest values are in its legend (VT-076), so no room is kept at the right for one label
    const pad = { l: 4, r: panel.kpiLines && !panel.last ? 10 : 52, t: 8, b: 6 };
    if (!pts.length) return `<svg class="vtk-mini-svg" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" role="img" aria-label="not measured yet"><text x="${w / 2}" y="${h / 2}" text-anchor="middle" class="vtk-t3">not measured yet</text></svg>`;
    let { lo, hi } = K.domain(panel);
    if (panel.clip) { hi = Math.min(hi, panel.clip[1]); lo = Math.min(lo, panel.clip[0]); }
    const L = (v) => (panel.log ? Math.log(Math.max(v, 1e-12)) : v);
    let a = L(lo), b = L(hi);
    if (a === b) { a -= 1; b += 1; }
    const span = b - a; a -= span * 0.08; b += span * 0.08;
    const X = (i) => pad.l + (n <= 1 ? 0.5 : i / (n - 1)) * (w - pad.l - pad.r);
    const Y = (v) => pad.t + (1 - (L(Math.min(v, hi)) - a) / (b - a)) * (h - pad.t - pad.b);
    const unL = (u) => (panel.log ? Math.exp(u) : u);
    const fl = K.frameLines(panel, unL(a), unL(b));
    // the marks are fixed: every label is placed around them (a marker is at most 8.8 px across; 1 px of air)
    const taken = pts.map((q) => ({ x0: X(q.b) - 5.4, x1: X(q.b) + 5.4, y0: Y(q.v) - 5.4, y1: Y(q.v) + 5.4 }));
    const bounds = { x0: 0, y0: 0, x1: w, y1: h };
    const texts = [];
    /** Places a label: cands are [x, baseline y, anchor, text?]; returns the spot (and keeps its box) or null. */
    const put = (text, px, weight, cands, must, attrs) => {
      const spot = K.place(cands.map(([x, y, anchor, t]) => ({ x, y, anchor, text: t || text, box: svgTextBox(t || text, x, y, px, weight, anchor) })), taken, bounds, must);
      if (!spot) return null;
      taken.push(spot.box);
      // a shorter wording keeps the full words on hover
      const full = spot.text !== text ? `<title>${esc(text)}</title>` : '';
      texts.push(`<text x="${spot.x.toFixed(1)}" y="${spot.y.toFixed(1)}"${spot.anchor !== 'start' ? ` text-anchor="${spot.anchor}"` : ''} ${attrs}>${full}${esc(spot.text)}</text>`);
      return spot;
    };
    const L0 = pad.l + 2, R0 = w - pad.r - 2, MID = (pad.l + w - pad.r) / 2, Q1 = (3 * pad.l + w - pad.r) / 4, Q3 = (pad.l + 3 * (w - pad.r)) / 4;
    /** The spots beside a horizontal line at y, each wording in turn: above or below it, at its ends, middle and quarters. */
    const along = (y, words) => words.flatMap((t) => [[L0, 'start'], [R0, 'end'], [MID, 'middle'], [Q1, 'middle'], [Q3, 'middle']]
      .flatMap(([x, anchor]) => [[x, y - 3, anchor, t], [x, y + 12, anchor, t]]));
    let lines = '';
    // 1. the latest value: the one label that must show; right of its mark first (the ruckig pattern)
    const last = pts.find((q) => q.latest);
    const lastText = last ? fmt(last.v, panel.kpi) : '';
    if (last) {
      const x = X(last.b), y = Y(last.v);
      put(lastText, 12, 600, [[x + 7, y + 4, 'start'], [x, y - 10, 'middle'], [x, y + 18, 'middle'], [x - 7, y + 4, 'end'], [x + 5, y - 9, 'start'],
        [x + 5, y + 17, 'start'], [x - 5, y - 9, 'end'], [x - 5, y + 17, 'end'], [x, y - 22, 'middle'], [x, y + 30, 'middle']], true,
      'class="vtk-t1" data-testid="vtk-mini-latest"');
    }
    // 2. a line outside the domain: an edge label hanging from the top (↑) or standing on the bottom (↓), like "↑ 1.56";
    //    it must show (an off-axis target is never invisible, V-06), at the end with fewer marks first
    const plotW = w - pad.l - pad.r, plotH = h - pad.t - pad.b;
    const fracs = pts.map((q) => ({ fx: (X(q.b) - pad.l) / plotW, fy: 1 - (Y(q.v) - pad.t) / plotH }));
    for (const e of fl.edges) {
      const side = edgeSide(fracs, e.top, K.textWidth(e.text, 11) / Math.max(1, plotW), null);
      const sides = side === 'left' ? ['left', 'right'] : ['right', 'left'];
      const at = { left: [L0, 'start'], right: [R0, 'end'], middle: [MID, 'middle'] };
      const cands = (e.words || [e.text]).flatMap((t) => [0, 1, 2].flatMap((k) => sides.concat(['middle']).map((sd) => [at[sd][0], e.top ? pad.t + 9 + 12 * k : h - pad.b - 3 - 12 * k, at[sd][1], t])));
      put(e.text, 11, 400, cands, true, `class="vtk-t3 vtk-edge" data-edge="${esc(e.kind)}"`);
    }
    // 3. the oracle: a dotted line at its latest value, its word in the right margin beside it (up or down a row when
    //    another label is there), left out when no row is free (the line's hover title keeps it)
    if (fl.ref) {
      const y = Y(fl.ref.value), x = w - pad.r + 4;
      lines += `<g><title>${esc(fl.ref.text)}</title><line x1="${pad.l}" x2="${w - pad.r}" y1="${y.toFixed(1)}" y2="${y.toFixed(1)}" class="vtk-ref"/></g>`;
      const word = panel.refWord.replace(' (oracle)', '');
      put(word, 11, 400, [[x, y + 3, 'start'], [x, y - 9, 'start'], [x, y + 15, 'start'], [x, y - 21, 'start'], [x, y + 27, 'start']], false, 'class="vtk-t3" data-label="ref"');
    }
    // 4. gates and the target: a dashed line each, labelled beside it with its unit ("target 1 mm", W-12) where there
    //    is room, else without the unit, else not at all (the line's hover title keeps it)
    for (const g of fl.marks) {
      const y = Y(g.value);
      lines += `<g><title>${esc(g.text)}</title><line x1="${pad.l}" x2="${w - pad.r}" y1="${y.toFixed(1)}" y2="${y.toFixed(1)}" class="vtk-gate" data-line="${g.kind}"/></g>`;
      put(g.withUnit, 11, 400, along(y, [g.withUnit].concat(g.words || [g.text])), false, `class="vtk-t3" data-label="${esc(g.kind)}"`);
    }
    // 5. the catalog's static reference lines: the same, its words first, the value alone if nothing else fits
    for (const l of fl.lines) {
      const y = Y(l.value);
      lines += `<g><title>${esc(l.text)}</title><line x1="${pad.l}" x2="${w - pad.r}" y1="${y.toFixed(1)}" y2="${y.toFixed(1)}" class="vtk-refline"/></g>`;
      put(l.text, 11, 400, along(y, l.words || [l.text]), false, 'class="vtk-t3" data-label="refline"');
    }
    let out = lines;
    for (const lane of m.lanes) {
      const line = pts.filter((q) => q.lane === lane).map((q) => `${X(q.b).toFixed(1)},${Y(q.v).toFixed(1)}`);
      if (line.length > 1) out += `<polyline points="${line.join(' ')}" class="vtk-lane"/>`;
    }
    // VT-076: one polyline per line, in its slot's colour; a line with one point is its marker alone
    for (const l of panel.kpiLines || []) {
      const line = pts.filter((q) => q.line === l.slot).map((q) => `${X(q.b).toFixed(1)},${Y(q.v).toFixed(1)}`);
      if (line.length > 1) out += `<polyline points="${line.join(' ')}" class="vtk-line ln-${l.slot % LINE_SLOTS}" data-line="${l.slot}" data-value="${esc(l.name)}" data-points="${line.length}"/>`;
    }
    for (const q of pts) {
      out += q.line != null
        ? markerSvg(q.shape, X(q.b), Y(q.v), `vtk-mk ln-${q.line % LINE_SLOTS}${q.hollow ? ' hollow' : ''}${q.lineLatest ? ' line-latest' : ''}`)
        : markerSvg(q.shape, X(q.b), Y(q.v), `vtk-mk${q.hollow ? ' hollow' : ''}${q.uncounted ? ' uncounted' : ''}${q.latest ? ' latest' : ''}`);
    }
    out += texts.join('');
    // WHY "latest not measured" when vt state has no latest: the tile beside it says "not measured", and a chart that
    // still named its last drawn point "latest" contradicted it (V-03: a track whose every point was an uncounted lane run)
    const counted = pts.filter((q) => !q.uncounted).length;
    const label = panel.kpiLines
      ? `${panel.kpi.title || kpiId}: one line per ${panel.kpiLines.length ? panel.kpiLines[0].facet : 'value'}; ${panel.kpiLines.map((l) => `${l.name} ${l.latest ? `latest ${fmt(l.latest.value, panel.kpi)}` : 'not measured'}`).join('; ')}`
      : `${panel.kpi.title || kpiId}: ${pts.length} points${counted < pts.length ? `, ${pts.length - counted} not counted (${panel.uncounted.join(', ')})` : ''}, latest ${last ? lastText : 'not measured'}`;
    return `<svg class="vtk-mini-svg" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" role="img" aria-label="${esc(label)}">${out}</svg>`;
  };

  /** vt state's change, said as what it is (V-07): kpis[].change is the 7-day change of the KPI's headline points
   *  (rules.improving), never "since the previous build". `from` is the value at the window's base when state gives
   *  one (the headline's answer.improving.from); without it the label says only "7 d". */
  function deltaHtml(s, kpi, from) {
    if (!s || !num(s.change)) return '';
    const base = num(from) ? ` (from ${fmt(from, kpi)})` : '';
    if (s.change === 0) return `<span class="vtk-delta" title="${esc(`no change over 7 d${base}`)}">no change <small>· 7 d</small></span>`;
    const good = (s.change > 0) === (better(kpi) === 'higher') ? ' up' : ' down';
    const change = isMinutes(kpi) ? `${s.change > 0 ? '+' : '−'}${VT.fmtMinutes(Math.abs(s.change))}` : signed(s.change, kpi);
    return `<span class="vtk-delta${good}" title="${esc(`change over 7 d${base}${isMinutes(kpi) ? ` (${VT.exactMinutes(s.change)})` : ''}`)}">${esc(change)} <small>· 7 d</small></span>`;
  }
  function tileValue(s, kpi) {
    const v = s && s.latest ? s.latest.value : null;
    if (!num(v)) return '<span class="unk-big">not measured</span>';
    const unit = kpi.unit && kpi.format !== 'percent' && !isMinutes(kpi) ? `<span class="vtk-unit">${esc(kpi.unit)}</span>` : '';
    const hollow = s.latest && HOLLOW_STATUS.has(s.latest.status) ? ` <span class="vtk-status" title="${esc(s.latest.status)}: a hollow mark">${esc(s.latest.status)}</span>` : '';
    if (isMinutes(kpi)) return `<b title="${esc(VT.exactMinutes(v))}" data-testid="vtk-minutes">${esc(VT.fmtMinutes(v))}</b>${hollow}`;
    return `<b>${esc(fmt(v, kpi))}</b>${unit}${hollow}`;
  }
  // ------------------------------------------------------------------ VT-076: a lines KPI's legend, spark and table
  /** A line's swatch: a 2 px segment and its marker shape, both in its slot's colour (identity is never colour alone:
   *  the shape and the name ride with it). */
  const lineSwatch = (slot) => `<svg class="vtk-sw" viewBox="0 0 22 14" width="22" height="14" aria-hidden="true"><line x1="1" x2="21" y1="7" y2="7" class="vtk-line ln-${slot % LINE_SLOTS}"/>${markerSvg(lineShape(slot), 11, 7.5, `vtk-mk ln-${slot % LINE_SLOTS}`)}</svg>`;
  /** A line's latest as the tiles write it, or "not measured" (null is never 0). */
  const lineValue = (l, kpi) => (l.latest && num(l.latest.value) ? `<b class="num">${esc(withUnit(l.latest.value, kpi))}</b>` : '<span class="unk">not measured</span>');
  /** The legend of a lines KPI: one entry per line, its swatch, its name and its latest (with vt state's 7-day change
   *  when `delta`), then "N more lines" when vt state left some out. */
  K.lineLegend = function lineLegend(doc, kpi, opts) {
    const lines = K.linesOf(doc, kpi.id) || [];
    const s = (doc.summary || {})[kpi.id] || {};
    const items = lines.map((l) => `<span class="vtk-li" data-testid="vtk-line-item" data-line="${l.slot}" data-value="${esc(l.name)}" data-measured="${l.latest ? 'true' : 'false'}" title="${esc(`${l.facet} ${l.name}: ${l.latest ? `${withUnit(l.latest.value, kpi)} at ${when(l.latest.t)}` : 'not measured'}${l.why ? ` · ${l.why}` : ''}`)}">`
      + `${lineSwatch(l.slot)}<span class="vtk-li-n ell">${esc(l.name)}</span>${lineValue(l, kpi)}${opts && opts.delta ? deltaHtml(l, kpi) : ''}</span>`).join('');
    const more = s.lines_omitted ? `<span class="faint" data-testid="vtk-lines-more">${esc(s.lines_omitted)} more line${s.lines_omitted === 1 ? '' : 's'}, not drawn</span>` : '';
    return `<span class="vtk-lines-legend${opts && opts.small ? ' sm' : ''}" data-testid="vtk-line-legend">${items}${more}</span>`;
  };
  /** A lines KPI's small chart for an L1 tile: one polyline per line in its slot's colour (plain SVG, redrawn on poll). */
  K.linesSpark = function linesSpark(doc, kpiId, w, h) {
    const lines = K.linesOf(doc, kpiId) || [];
    const all = lines.flatMap((l) => l.points.map((p) => ({ l, t: ms(p.t), v: p.value }))).filter((q) => num(q.v) && q.t != null);
    if (!all.length) return `<svg class="vtk-lspark" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" role="img" aria-label="not measured yet"></svg>`;
    const t0 = Math.min(...all.map((q) => q.t)), t1 = Math.max(...all.map((q) => q.t));
    let lo = Math.min(...all.map((q) => q.v)), hi = Math.max(...all.map((q) => q.v));
    if (lo === hi) { lo -= 1; hi += 1; }
    const X = (t) => 2 + (t1 === t0 ? 0.5 : (t - t0) / (t1 - t0)) * (w - 4);
    const Y = (v) => 2 + (1 - (v - lo) / (hi - lo)) * (h - 4);
    let out = '';
    for (const l of lines) {
      const pts = all.filter((q) => q.l === l);
      if (pts.length > 1) out += `<polyline points="${pts.map((q) => `${X(q.t).toFixed(1)},${Y(q.v).toFixed(1)}`).join(' ')}" class="vtk-line ln-${l.slot % LINE_SLOTS}" data-line="${l.slot}"/>`;
      if (pts.length) { const q = pts[pts.length - 1]; out += `<circle cx="${X(q.t).toFixed(1)}" cy="${Y(q.v).toFixed(1)}" r="2.4" class="vtk-mk ln-${l.slot % LINE_SLOTS}"/>`; }
    }
    return `<svg class="vtk-lspark" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" role="img" aria-label="${esc(lines.map((l) => `${l.name} ${l.latest ? fmt(l.latest.value) : 'not measured'}`).join('; '))}">${out}</svg>`;
  };
  /** The drill-down's table of a lines KPI (VT-076, "each series keeps its own latest and trend"): per line its latest,
   *  vt state's 7-day change and trend, its best, and the per-line verdict of each gate on this KPI. */
  K.linesTable = function linesTable(doc, kpi) {
    const lines = K.linesOf(doc, kpi.id) || [];
    const gates = (doc.catalog.gates || []).filter((g) => g.applies_to === kpi.id && Array.isArray(g.lines));
    const verdict = (g, l) => {
      const hit = g.lines.find((x) => String(x.value) === l.name);
      const p = hit ? hit.pass : null;
      // the mark always, the word beside it except on a phone (the cell's title keeps it); never colour alone
      const word = p === true ? 'pass' : p === false ? 'fail' : 'not evaluated';
      return `<td class="vtk-lv p-${p === true ? 'true' : p === false ? 'false' : 'null'}" data-testid="vtk-line-gate" title="${esc(`${g.title || g.id}: ${word} on ${l.name}`)}">${p === true ? '✓' : p === false ? '✗' : '○'}<span class="vtk-lv-w"> ${word}</span></td>`;
    };
    // WHY the 7 d and best columns fold away on a phone (kpi-chart.css): the line, its latest, its trend and each gate's
    // verdict are what the table is for, and at 390 px a sixth column pushed the verdict out of sight
    const rows = lines.map((l) => `<tr data-testid="vtk-line-row" data-line="${l.slot}" data-value="${esc(l.name)}"><td class="vtk-ln-cell">${lineSwatch(l.slot)}<span class="ell">${esc(l.name)}</span></td>`
      + `<td class="r num" data-testid="vtk-line-latest" title="${esc(l.latest ? `at ${when(l.latest.t)}` : 'no measurement')}">${l.latest ? esc(withUnit(l.latest.value, kpi)) : '<span class="unk">not measured</span>'}</td>`
      + `<td class="r num vtk-chg">${num(l.change) ? esc(signed(l.change, kpi)) : '<span class="faint">—</span>'}</td>`
      + `<td data-testid="vtk-line-trend" title="${esc(l.why || (l.latest ? '' : 'not measured'))}">${l.trend ? esc(l.trend) : `<span class="faint">${l.latest ? 'no trend' : '—'}</span>`}</td>`
      + `<td class="r num vtk-best">${num(l.best) ? esc(withUnit(l.best, kpi)) : '<span class="faint">—</span>'}</td>${gates.map((g) => verdict(g, l)).join('')}</tr>`).join('');
    const s = (doc.summary || {})[kpi.id] || {};
    return `<div class="vtk-scroll"><table class="vtk-tbl vtk-lines-tbl" data-testid="vtk-lines-table"><thead><tr><th>${esc(lines.length ? lines[0].facet : 'line')}</th><th class="r">latest</th><th class="r vtk-chg">7 d</th><th>trend</th><th class="r vtk-best">best</th>${gates.map((g) => `<th class="vtk-lv-h" title="${esc(g.title || g.id)}"><span class="vtk-lv-w">${esc(g.title || g.id)}</span><span class="vtk-lv-s">gate</span></th>`).join('')}</tr></thead><tbody>${rows}</tbody></table></div>`
      + (s.lines_omitted ? `<p class="faint">${esc(s.lines_omitted)} more line${s.lines_omitted === 1 ? '' : 's'} vt state did not draw (the eight-colour cap); the slices by ${esc(s.lines_by)} list them.</p>` : '');
  };

  /** A level-2 KPI as one button that opens its drill-down: its latest value, or how vt state slices it (contract D 4:
   *  a sliced-only KPI's latest is null and its rows carry slices). */
  function l2Button(doc, k, inPeek) {
    const s = (doc.summary || {})[k.id] || {};
    const by = s.slices ? Object.keys(s.slices) : [];
    const lines = K.linesOf(doc, k.id);
    const what = s.latest && num(s.latest.value) ? `${fmt(s.latest.value, k)}${k.unit && k.format !== 'percent' ? ' ' + k.unit : ''}`
      : lines ? `${lines.length} line${lines.length === 1 ? '' : 's'} by ${s.lines_by}`
      : by.length ? `by ${by.map((f) => `${f} (${(s.slices[f] || []).length})`).join(', ')}` : 'not measured';
    return `<button class="vtk-l2" ${inPeek ? 'data-vtk="focus"' : 'data-act="kpiopen"'} data-id="${esc(k.id)}" data-kpi-id="${esc(k.id)}" data-testid="vtk-l2" title="${esc((k.title || k.id) + (k.description ? '\n' + k.description : '') + '\nClick: open its drill-down')}">`
      + `<span class="ell">${esc(k.title || k.id)}</span><span class="faint num">${esc(what)}</span></button>`;
  }
  /** What the Overview's marks mean, in the words the drill-down's legend uses: the catalog's own legend for filled and
   *  hollow, then the roles drawn hollow grey because the headline does not count them. WHY (polish W-09): the footer
   *  said every hollow mark was "dirty tree (a claim)" while vibetracks' 34 hollow marks were lane runs, not counted;
   *  a claim and a point that is not counted are different things and are said apart. */
  function marksLegend(doc, lead) {
    const leg = (doc.catalog.marks || {}).legend || {};
    const roles = lead ? K.model(doc, [lead.id], { window: 'all', x: 'run', focus: lead.id }).panels[0].uncounted : [];
    return `Filled marks: ${esc(leg.filled || 'measured')}; hollow: ${esc(leg.hollow || 'estimates or stand-ins')}`
      + (roles.length ? `; hollow grey: <span data-testid="vtk-foot-uncounted">${roles.map((r) => `not counted (${esc(r)})`).join(', ')}</span>` : '');
  }
  /** The KPI head of the track Overview, or null when the track has no vibe-kpi (404) or it is still being read. */
  K.section = function section(t, width) {
    // PEP 0013 stage 1: the head is data-ui views over Vibe Tracks' dataset (static/dataui.js); this classic head
    // draws only when the vendored kit could not load (said in the foot), until stage 1 is promoted and it is removed
    if (VT.dui && VT.dui.section && !VT.dui.failed()) return VT.dui.section(t);
    const e = K.load(t.id);
    if (!e.data) {
      // (V-12) no "the adapter's tiles follow": under PEP 0011 nothing follows; the reason stands alone
      if (e.error && e.status !== 404) return { html: `<p class="pg-note" data-testid="vtk-error">The track's KPI producer could not be read: ${esc(e.error)}.</p>`, ok: false };
      return null;
    }
    const doc = e.data;
    // PEP 0012 §2.2: the note's own KPIs make the head; each group vt state names (the spec producer's "Tests") is a
    // head of its own under it, so main_green never stands in for the track's headline
    const view = (keep) => Object.assign({}, doc, { catalog: Object.assign({}, doc.catalog, { kpis: (doc.catalog.kpis || []).filter(keep) }) });
    const groups = [...new Set((doc.catalog.kpis || []).map((k) => k.group).filter(Boolean))];
    const own = headOf(view((k) => !k.group), t, width, null);
    const grouped = groups.map((g) => {
      const part = headOf(view((k) => k.group === g), t, width, g);
      const folder = ((doc.catalog.kpis || []).find((k) => k.group === g) || {}).folder || '';
      return part ? `<section class="vtk-group" data-testid="vtk-group" data-group="${esc(g)}"><div class="vtk-gt"><b>${esc(g)}</b><span class="faint">· ${g === 'Tests' ? 'from the spec producer' : 'a group'}${folder ? ` · <span title="${esc(folder)}">${esc(folder.split('/').pop())}</span>` : ''}</span></div>${part.html}</section>` : '';
    }).join('');
    if (!own && !grouped) return null;
    const lead = own ? own.lead : null;
    const h = K.headline(doc);
    // Gates (V-08): vt state's verdicts. Only the FAILING ones are chips here; the rung ladder below lists them in
    // order and folds the rest. WHY: a regression's per-check gates (one per check) made its Overview many screens tall.
    const allGates = doc.catalog.gates || [];
    const failing = allGates.filter((g) => g.pass === false);
    // VT-076: a gate read per line names the lines that fail (it reads as its worst line)
    const failingLines = (g) => (g.lines || []).filter((l) => l.pass === false).map((l) => String(l.value));
    const chips = failing.map((g) => `<span class="vtk-gatechip p-false" data-testid="vtk-gatechip" title="${esc((g.description || '') + (g.t ? '\nevaluated ' + when(g.t) : ''))}">✗ ${esc(g.title || g.id)}${failingLines(g).length ? ` <span class="faint">· ${esc(failingLines(g).join(', '))}</span>` : ''}</span>`).join('');
    const others = allGates.length - failing.length;
    const gword = (n) => `${n} gate${n === 1 ? '' : 's'}`;
    const more = failing.length ? (others ? `${others} more in the ladder below` : '') : `${gword(allGates.length)}, none failing: the ladder below lists them`;
    const gates = allGates.length ? `${chips}${more ? `<span class="vtk-gatemore faint" data-testid="vtk-gates-more">${esc(more)}</span>` : ''}` : '';
    const html = `${own ? own.html : ''}${grouped}${gates ? `<div class="vtk-gates" data-testid="vtk-gates">${gates}</div>` : ''}
      <p class="pg-note" data-testid="vtk-foot">Computed from the producer's runs, never entered (${esc((doc.sources || []).map((s) => s.kind).join(', ') || 'vt-kpi/1')}). ${marksLegend(doc, lead || (doc.catalog.kpis || [])[0])}; blue: the latest${h.l0.concat(h.l1).some((k) => K.linesOf(doc, k.id)) ? ', except on a chart of several lines, where each colour is one line, named in its legend, and its larger mark is its latest' : ''}. Click a chart to drill down.</p>`;
    return { html, ok: true, doc };
  };
  /** The failing gates as chips and the rest counted (V-08), as the classic head writes them; '' with no gate. */
  K.gateChips = function gateChips(doc) {
    const allGates = doc.catalog.gates || [];
    const failing = allGates.filter((g) => g.pass === false);
    const failingLines = (g) => (g.lines || []).filter((l) => l.pass === false).map((l) => String(l.value));
    const chips = failing.map((g) => `<span class="vtk-gatechip p-false" data-testid="vtk-gatechip" title="${esc((g.description || '') + (g.t ? '\nevaluated ' + when(g.t) : ''))}">✗ ${esc(g.title || g.id)}${failingLines(g).length ? ` <span class="faint">· ${esc(failingLines(g).join(', '))}</span>` : ''}</span>`).join('');
    const others = allGates.length - failing.length;
    const gword = (n) => `${n} gate${n === 1 ? '' : 's'}`;
    const more = failing.length ? (others ? `${others} more in the ladder below` : '') : `${gword(allGates.length)}, none failing: the ladder below lists them`;
    return allGates.length ? `<div class="vtk-gates" data-testid="vtk-gates">${chips}${more ? `<span class="vtk-gatemore faint" data-testid="vtk-gates-more">${esc(more)}</span>` : ''}</div>` : '';
  };
  /** The level-2 KPIs of the note's own head, folded, each opening its drill-down (V-04); '' with none. */
  K.l2Html = function l2Html(doc, t) {
    const l2s = K.headline(doc).l2.filter((k) => !k.group);
    return l2s.length ? `<details class="vtk-l2s" data-testid="vtk-l2s" data-keep="l2:${esc(t.id)}"><summary>${l2s.length} level-2 KPI${l2s.length === 1 ? '' : 's'}</summary><div class="vtk-l2list">${l2s.map((k) => l2Button(doc, k)).join('')}</div></details>` : '';
  };
  /** One head (the L0 tile with its chart, the L1 tiles, the folded L2s) over a doc whose catalog.kpis are one group's,
   *  or the note's own when `group` is null; null when it has no KPI. */
  function headOf(doc, t, width, group) {
    const h = K.headline(doc), sum = doc.summary || {};
    // WHY vt state's headline and never the first level-0 row (polish W-01): with two folders in vibe-kpi the first L0
    // is the first folder's, while vibe-headline may name another's (rig: the tile drew twin_gap while state, Home and
    // the note said stations_twinned). A headline read ` in <track>` is a descendant's KPI, not one of these; with no
    // headline in state the first L0 stands, as the PEP's default does.
    const hk = t.headline && !t.headline.track ? t.headline.kpi : null;
    const lead = (hk && K.byId(doc)[hk]) || h.l0[0] || h.l1[0];
    if (!lead) return null;
    const rest = h.l0.concat(h.l1).filter((k) => k !== lead);
    const l2s = h.l2.filter((k) => k !== lead);
    const ls = sum[lead.id] || {};
    // WHY latest.runs and never latest.n (V-01, contract D 1): n is the point's sample size (its checks), runs the
    // runs it was computed from (1); a bundle that does not carry runs shows no run count rather than a wrong one
    const lt = ls.latest || {};
    const runs = num(lt.runs) ? ` · computed from ${lt.runs} run${lt.runs === 1 ? '' : 's'}` : '';
    const sample = num(lt.n) ? ` · n = ${lt.n}` : '';
    const best = ls.best ? `best ${esc(fmt(ls.best.value, lead))}` : 'no best yet';
    // the 7-day base vt state gives for the headline KPI (answer.improving.from), for the L0 tile's change label
    const im = (t.answer && t.answer.improving) || {};
    const leadFrom = t.headline && t.headline.kpi === lead.id && !t.headline.track ? im.from : null;
    // WHY a floor of 140 px (round 3, kinsim): the chart is laid out at its tile's measured width so its labels keep
    // their pixel size; a 220 px floor above a narrower tile (beside the side panel at 1024 px) scaled the whole chart,
    // labels too, down to 0.62. Below 140 px the right margin the latest label needs would leave no plot.
    const w = Math.max(140, Math.min(560, Math.round(width || 420)));
    // VT-076: a lines KPI's tile answers with each line's latest (its legend) where a whole KPI shows one number; a
    // whole latest, when the producer also writes one, stays beside it
    const leadLines = K.linesOf(doc, lead.id);
    const measured = (leadLines || []).filter((l) => l.latest).length;
    const leadValue = leadLines && !num(lt.value) ? K.lineLegend(doc, lead, { delta: true })
      : `<span class="vtk-tv">${tileValue(ls, lead)} ${deltaHtml(ls, lead, leadFrom)}</span>${leadLines ? K.lineLegend(doc, lead, { delta: true }) : ''}`;
    const leadFoot = leadLines && !num(lt.value) ? `${leadLines.length} line${leadLines.length === 1 ? '' : 's'} by ${esc(ls.lines_by)} · ${measured} measured`
      : `${best}${runs}${sample}${lt.t ? ' · ' + esc(day(lt.t)) : ''}`;
    const l0 = `<button class="vtk-tile vtk-l0${num(lt.value) || measured ? '' : ' empty'}${leadLines ? ' vtk-lines' : ''}" data-act="kpiopen" data-id="${esc(lead.id)}" data-testid="vtk-l0" data-kpi-id="${esc(lead.id)}" title="${esc((lead.title || lead.id) + '\n' + (lead.description || '') + '\nClick: open the drill-down')}">
      <span class="vtk-tl"><span class="ell">${esc(lead.title || lead.id)}</span><span class="pg-tag" title="${esc(hk === lead.id ? 'the track\'s headline KPI (vt state\'s)' : group ? `the ${group} group's level-0 KPI: never the track's headline unless vibe-headline names it` : 'the first level-0 KPI: vt state names no headline here')}">L${esc(lead.level == null ? 0 : lead.level)}</span>${leadLines ? `<span class="faint">· one line per ${esc(ls.lines_by)}</span>` : ''}</span>
      ${leadValue}
      <span class="vtk-mini" data-testid="vtk-mini" data-pgw="vtkmini">${K.miniSvg(doc, lead.id, w, 150)}</span>
      <span class="vtk-tf"><span>${leadFoot}</span><span class="vtk-formula" title="${esc(lead.formula || '')}">${esc(lead.formula || '')}</span></span></button>`;
    const l1 = rest.map((k) => {
      const s = sum[k.id] || {};
      if (K.linesOf(doc, k.id) && !(s.latest && num(s.latest.value))) {
        return `<button class="vtk-tile vtk-l1 vtk-lines" data-act="kpiopen" data-id="${esc(k.id)}" data-testid="vtk-l1" data-kpi-id="${esc(k.id)}" title="${esc((k.title || k.id) + '\n' + (k.description || ''))}">
        <span class="vtk-tl"><span class="ell">${esc(k.title || k.id)}</span><span class="faint">· by ${esc(s.lines_by)}</span></span>
        ${K.lineLegend(doc, k, { small: true })}
        <span class="vtk-spark">${K.linesSpark(doc, k.id, 120, 26)}</span></button>`;
      }
      // the counted points only (a declared headline_role): a candidate or a lane run never draws the trend
      const pts = K.pointsOf(doc, k.id).points.filter((p) => whole(p) && countsFor(k, p));
      const spark = VT.ui && VT.ui.sparkline ? VT.ui.sparkline({ values: pts.map((p) => (num(p.value) ? p.value : null)), width: 120, height: 26 }) : '';
      return `<button class="vtk-tile vtk-l1" data-act="kpiopen" data-id="${esc(k.id)}" data-testid="vtk-l1" data-kpi-id="${esc(k.id)}" title="${esc((k.title || k.id) + '\n' + (k.description || ''))}">
        <span class="vtk-tl"><span class="ell">${esc(k.title || k.id)}</span></span>
        <span class="vtk-tv sm">${tileValue(s, k)} ${deltaHtml(s, k)}</span>
        <span class="vtk-spark">${spark}</span></button>`;
    }).join('');
    // Level 2 (V-04): the track file's own rows, one click away (calm: folded), each opening its drill-down
    const l2 = l2s.length ? `<details class="vtk-l2s" data-testid="vtk-l2s" data-keep="l2:${esc(t.id)}${group ? `:${esc(group)}` : ''}"><summary>${l2s.length} level-2 KPI${l2s.length === 1 ? '' : 's'}</summary><div class="vtk-l2list">${l2s.map((k) => l2Button(doc, k)).join('')}</div></details>` : '';
    return { html: `<div class="vtk-head" data-testid="vtk-head"${group ? ` data-group="${esc(group)}"` : ''}>${l0}<div class="vtk-l1s">${l1}${l2}</div></div>`, lead };
  }

  // ================================================================== ECharts, lazily
  let echartsPromise = null;
  K.echarts = function loadEcharts() {
    if (window.echarts) return Promise.resolve(window.echarts);
    if (!echartsPromise) {
      echartsPromise = new Promise((resolve, reject) => {
        const s = document.createElement('script');
        s.src = ECHARTS_URL;
        s.onload = () => (window.echarts ? resolve(window.echarts) : reject(new Error('echarts did not load')));
        s.onerror = () => { echartsPromise = null; reject(new Error(`could not load ${ECHARTS_URL}`)); };
        document.head.appendChild(s);
      });
    }
    return echartsPromise;
  };

  function theme(el) {
    const cs = getComputedStyle(el);
    const v = (name, fb) => (cs.getPropertyValue(name) || '').trim() || fb;
    return { ink: v('--ink', '#0b0b0b'), ink2: v('--ink-2', '#52514e'), ink3: v('--ink-3', '#898781'), line: v('--line', 'rgba(11,11,11,.1)'),
      alpha1: v('--alpha-1', 'rgba(11,11,11,.05)'), surface: v('--surface', '#fff'), page: v('--page', '#fcfcfb'), accent: v('--accent', '#2a78d6'),
      font: (cs.fontFamily || 'system-ui'),
      // VT-076: the lines' categorical slots (kpi-chart.css --vt-series-1..8, light and dark selected apart)
      series: SERIES_FALLBACK.map((fb, i) => v(`--vt-series-${i + 1}`, fb)) };
  }

  // ================================================================== <vt-kpi-progress>
  /* Properties: doc (vt-kpi-doc/1), options {panels: [kpi ids], focus, window: '7d'|'30d'|'all', x: 'run'|'time',
     focusHeight, panelHeight}. Methods: update(doc, options), resetZoom(). Events (bubbling): vtk-point {kpi, t, id},
     vtk-zoom {zoomed}. State for checks: data-state loading|ready|error, data-points (JSON: kpi -> points drawn),
     data-zoomed, el.chart (the ECharts instance), el.model. */
  class VtKpiProgress extends HTMLElement {
    constructor() {
      super();
      this._doc = null; this._opts = {}; this._key = ''; this._zoom = null; this.chart = null; this.model = null;
    }
    connectedCallback() {
      if (!this._host) {
        this._host = document.createElement('div');
        this._host.className = 'vtk-canvas';
        this.appendChild(this._host);
        this.dataset.state = 'loading';
        this._ro = new ResizeObserver(() => { if (this.chart && this._host.clientWidth > 0) this._draw(false); });
        this._ro.observe(this._host);
        this._mo = new MutationObserver(() => this._draw(false));
        this._mo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
        this._mq = window.matchMedia('(prefers-color-scheme: dark)');
        this._mqf = () => this._draw(false);
        this._mq.addEventListener('change', this._mqf);
        // the run strip (lane K2): capture-phase, so a press on a strip never reaches ECharts' drag-to-zoom
        this._host.addEventListener('pointerdown', (e) => this._stripDown(e), true);
        const inStrip = (e) => { const b = this._host.getBoundingClientRect(); return this._stripAt(e.clientX - b.left, e.clientY - b.top); };
        for (const type of ['mousedown', 'click', 'dblclick']) this._host.addEventListener(type, (e) => { if (inStrip(e) >= 0) e.stopPropagation(); }, true);
        this._host.addEventListener('pointermove', (e) => { const b = this._host.getBoundingClientRect(); this._hover = { g: this._stripAt(e.clientX - b.left, e.clientY - b.top), x: e.clientX - b.left }; }, true);
      }
      this._draw(false);
    }
    update(doc, opts) {
      this._doc = doc;
      const prev = this._opts;
      this._opts = Object.assign({}, opts || {});
      // A new window or x mode is a new frame: a zoom made in the old one would mean other points.
      if (prev.window !== this._opts.window || prev.x !== this._opts.x || prev.focus !== this._opts.focus) this._zoom = null;
      this._draw(false);
    }
    resetZoom() { this._zoom = null; this._draw(true); this.dispatchEvent(new CustomEvent('vtk-zoom', { bubbles: true, detail: { zoomed: false } })); }
    _draw(force) {
      if (!this._doc || !this.isConnected) return;
      const width = this._host.clientWidth;
      if (width <= 0) return;
      const th = theme(this);
      const key = JSON.stringify([this._doc.series.length, (this._doc.series[this._doc.series.length - 1] || {}).t, this._docStamp(), this._opts, th, width]);
      if (!force && key === this._key && this.chart) return;       // keep-alive: nothing changed, nothing redrawn
      K.echarts().then((echarts) => {
        if (!this.isConnected) return;
        if (!this.chart || this.chart.isDisposed()) {
          this.chart = echarts.init(this._host, null, { renderer: 'canvas' });
          this.chart.on('click', (p) => this._click(p));
          this.chart.on('datazoom', () => this._zoomed());
        }
        this._key = key;
        this._render(th, width);
      }).catch((err) => { this.dataset.state = 'error'; this._host.textContent = `The chart library could not load: ${err.message}`; });
    }
    _docStamp() {
      const s = this._doc.summary || {};
      // the run strip redraws when a run lands, even when no KPI point moved (lane K2)
      const act = this._doc.activity || [];
      return Object.keys(s).map((k) => `${k}:${s[k].latest ? s[k].latest.t + '=' + s[k].latest.value : ''}`).join('|') + `#${(this._doc.catalog.kpis || []).length}`
        + `#${act.length}@${(act[act.length - 1] || {}).t}`;
    }
    /** The y axis i's tick step as ECharts laid it out (read while it formats the labels), or null.
     *  WHY getConfig first: the vendored ECharts 6.1's interval scale has no getInterval() (5's API); its step is
     *  getConfig().interval. The WIP read only getInterval, got null every time, and fell back to each value's own
     *  decimals (one decimal beside none, and the padded ends with three or four). */
    _interval(i) {
      try {
        const ax = this.chart && this.chart.getModel().getComponent('yAxis', i);
        const sc = ax && ax.axis && ax.axis.scale;
        const iv = !sc ? null : typeof sc.getConfig === 'function' ? (sc.getConfig() || {}).interval
          : typeof sc.getInterval === 'function' ? sc.getInterval() : null;
        return num(iv) && iv > 0 ? iv : null;
      } catch (e) { return null; }
    }
    _render(th, width) {
      const o = Object.assign({ window: 'all', x: 'run' }, this._opts);
      const ids = (o.panels && o.panels.length ? o.panels : K.headline(this._doc).panels);
      o.focus = o.focus && ids.includes(o.focus) ? o.focus : ids[0];
      const ordered = [o.focus].concat(ids.filter((id) => id !== o.focus));
      const m = (this.model = K.model(this._doc, ordered, o));
      const narrow = width < 560;
      const band = 40, gap = 30, titleH = 20, sliderH = 38;
      // the run strip under each panel (lane K2): calm, 14 px, no labels beyond the legend
      const stripGap = 6, stripH = m.strip ? 14 : 0;
      const left = narrow ? 44 : 58;
      const focusH = o.focusHeight || 300, otherH = o.panelHeight || (narrow ? 120 : 140);
      const heights = m.panels.map((p, i) => (i === 0 ? focusH : otherH));
      let top = band;
      const tops = heights.map((h) => { const y = top + titleH; top = y + h + (m.strip ? stripGap + stripH : 0) + gap; return y; });
      const total = top - gap + sliderH + 6;
      this._host.style.height = total + 'px';
      this.chart.resize({ height: total, width });
      const P = m.panels.length;
      const xAll = m.panels.map((_, i) => i).concat(m.strip ? m.panels.map((_, i) => P + i) : []);
      const timeMode = o.x === 'time';
      const nB = m.builds.length;
      const runMs = m.runs.map((r) => ms(r.t));
      const tLo = Math.min(...m.builds.map(ms), ...runMs), tHi = Math.max(...m.builds.map(ms), ...runMs);
      const xMin = timeMode ? (isFinite(tLo) ? tLo - (narrow ? 6 : 3) * 3600000 : null) : -0.5;
      const xMax = timeMode ? (isFinite(tHi) ? tHi + 3 * 3600000 : null) : Math.max(0.5, nB - 0.5);
      const xAxisOf = (gridIndex, labels) => ({
        type: timeMode ? 'time' : 'value', gridIndex, min: xMin, max: xMax,
        axisLine: { show: labels, lineStyle: { color: th.line } }, axisTick: { show: false },
        splitLine: { show: false },
        axisLabel: { show: labels, color: th.ink3, fontFamily: th.font, fontSize: 11, hideOverlap: true,
          formatter: timeMode ? (v) => day(v) : (v) => (Number.isInteger(v) && m.builds[v] ? day(m.builds[v]) : '') },
        minInterval: timeMode ? undefined : 1,
        axisPointer: { show: true, type: 'line', snap: !m.strip || gridIndex < P, lineStyle: { color: th.ink2, width: 1 }, label: { show: false } },
      });
      // the date labels go under the bottom-most row: the last panel, or its strip
      const xAxis = m.panels.map((p, i) => xAxisOf(i, !m.strip && i === P - 1))
        .concat(m.strip ? m.panels.map((p, i) => xAxisOf(P + i, i === P - 1)) : []);
      const yAxis = m.panels.map((p, i) => {
        let { lo, hi } = K.domain(p);
        if (p.clip) { hi = Math.min(hi, p.clip[1]); lo = Math.min(lo, p.clip[0]); }
        if (p.log) return { type: 'log', gridIndex: i, logBase: 10, min: lo > 0 ? lo / 1.3 : undefined, max: hi * 1.3, axisLine: { show: false }, axisTick: { show: false },
          splitLine: { lineStyle: { color: th.line } }, axisLabel: { color: th.ink3, fontFamily: th.font, fontSize: 11, showMinLabel: false, showMaxLabel: false, formatter: (v) => fmt(v, p.kpi) } };
        const pad = (hi - lo) * 0.1 || Math.abs(hi) * 0.1 || 1;
        // WHY a count axis steps by whole units: a count of checks drew ticks at half a check (V-05)
        const counts = p.kpi.format !== 'percent' && p.pts.length > 0 && p.pts.every((q) => q.v == null || Number.isInteger(q.v));
        let min = p.clip ? lo - pad * 0.3 : lo - pad, max = p.clip ? p.clip[1] : hi + pad;
        // WHY a share's axis stays within 0–100 % (polish W-06): with every point at 100 % the padding drew "105 %" and
        // "110 %" on vibetracks' test-pass shares; a share never passes its bounds, so neither does its axis
        if (K.isShare(p)) { min = Math.max(0, min); max = Math.min(1, max); }
        return { type: 'value', gridIndex: i, scale: true, min, max,
          axisLine: { show: false }, axisTick: { show: false }, splitNumber: i === 0 ? 5 : 3, minInterval: counts ? 1 : undefined,
          splitLine: { lineStyle: { color: th.line } }, axisLabel: { color: th.ink3, fontFamily: th.font, fontSize: 11, showMinLabel: false, showMaxLabel: false,
            formatter: (v) => K.tick(v, this._interval(i), p.kpi) } };
      });
      if (m.strip) m.panels.forEach((p, i) => yAxis.push({ type: 'value', gridIndex: P + i, min: 0, max: 1, show: false }));
      // What each panel draws beside its points (K.frameLines), against the drawn y range; then the right margin is
      // wide enough for the oracle's end label (two lines when one would not fit).
      const ctx = (this._measure = this._measure || document.createElement('canvas').getContext('2d'));
      ctx.font = `11px ${th.font}`;
      const frames = m.panels.map((p, i) => {
        const ya = yAxis[i];
        const fl = K.frameLines(p, num(ya.min) ? ya.min : 0, ya.max);
        if (fl.ref) {
          const word = narrow ? p.refWord.replace(' (oracle)', '') : p.refWord;
          const value = withUnit(fl.ref.value, p.kpi);
          fl.endText = narrow ? word : ctx.measureText(`${word} ${value}`).width > 86 ? `${word}\n${value}` : `${word} ${value}`;
          fl.endW = Math.max(...fl.endText.split('\n').map((s) => ctx.measureText(s).width));
        }
        return fl;
      });
      // VT-076: each drawn line ends in its label ("linux 88.4 %"; on a phone the value only, the legend names it), and
      // the right margin is wide enough for the longest; at most four lines are labelled at their end (more read from
      // the legend and the table)
      const lineText = (p, l) => (narrow ? withUnit(l.latest.value, p.kpi) : `${l.name} ${withUnit(l.latest.value, p.kpi)}`);
      const labelled = (p) => (p.kpiLines || []).filter((l) => l.latest && p.pts.some((q) => q.line === l.slot && q.v != null));
      const endW = Math.max(0, ...m.panels.flatMap((p) => (labelled(p).length <= 4 ? labelled(p) : []).map((l) => ctx.measureText(lineText(p, l)).width + 14)));
      const frameW = Math.max(0, ...frames.map((f) => f.endW || 0)) + 12;
      const right = narrow ? Math.round(Math.max(52, Math.min(96, endW)))
        : endW ? Math.round(Math.max(96, Math.min(170, Math.max(endW, frameW)))) : Math.round(Math.max(96, Math.min(150, frameW)));
      const grid = m.panels.map((p, i) => ({ left, right, top: tops[i], height: heights[i], containLabel: false }))
        .concat(m.strip ? m.panels.map((p, i) => ({ left, right, top: tops[i] + heights[i] + stripGap, height: stripH, containLabel: false })) : []);
      const series = [];
      const counts = {};
      const edges = {};
      // what each panel's labels are placed among, read by _avoid once the chart is laid out (polish W-03)
      const lays = [];
      m.panels.forEach((p, i) => {
        const clipHi = p.clip ? p.clip[1] : null;
        const lastX = timeMode ? xMax : nB - 0.5;
        const firstX = timeMode ? xMin : -0.5;
        const fl = frames[i];
        // the frame series: reference lines (gates, target, the catalog's static lines) and bench separators
        const lines = [];
        const ya = yAxis[i];
        const lay = { i, firstX, lastX, yTop: ya.max, yBottom: num(ya.min) ? ya.min : ya.max, sliced: !!p.sliced, frame: null, gates: [], reflines: [],
          ref: null, edge: null, edges: [], lanes: [], lineSeries: [] };
        lays.push(lay);
        const frac = (v) => {
          const lo = ya.min, hi = ya.max;
          if (!num(lo) || !num(hi) || hi === lo) return 0.5;
          return p.log ? (Math.log(v) - Math.log(lo)) / (Math.log(hi) - Math.log(lo)) : (v - lo) / (hi - lo);
        };
        const where = (v) => (frac(v) > 0.82 ? 'insideStartBottom' : 'insideStartTop');
        // gates and the target: one line per value, its label naming every line there (K.frameLines, V-06)
        for (const g of fl.marks) {
          const gate = g.kind === 'gate';
          const datum = { name: g.kind, yAxis: g.value, lineStyle: { type: gate ? [4, 3] : [2, 3], color: gate ? th.ink2 : th.ink3, width: 1 },
            label: { show: true, position: where(g.value), formatter: g.text, color: gate ? th.ink2 : th.ink3, fontSize: 11, lineHeight: 13, distance: 5, fontFamily: th.font } };
          lay.gates.push({ index: lines.length, datum, text: g.text, words: g.words || [g.text], first: where(g.value) });
          lines.push(datum);
        }
        // a static reference line (catalog reference_lines): dash-dot, labelled at the end with fewer marks near it
        // (V-06: a reference line's label sat on three marks at the right), and never at the left when a gate or target
        // label sits within reach of it there
        const near = (f, fromLeft) => p.pts.filter((q) => q.v != null && Math.abs(frac(q.v) - f) < 0.12
          && (fromLeft ? (q.x - firstX) / ((lastX - firstX) || 1) < 0.35 : (q.x - firstX) / ((lastX - firstX) || 1) > 0.65)).length;
        for (const l of fl.lines) {
          const f = frac(l.value);
          const blocked = fl.marks.some((g) => Math.abs(frac(g.value) - f) < 0.1);
          const end = blocked || near(f, false) <= near(f, true);
          const first = `${end ? 'insideEnd' : 'insideStart'}${f > 0.82 ? 'Bottom' : 'Top'}`;
          const datum = { name: 'reference-line', yAxis: l.value, lineStyle: { type: [6, 3, 1, 3], color: th.ink3, width: 1 },
            label: { show: true, position: first, formatter: narrow ? fmt(l.value, p.kpi) : l.text, color: th.ink3, fontSize: 11, lineHeight: 13, distance: 5, fontFamily: th.font } };
          lay.reflines.push({ index: lines.length, datum, first, words: narrow ? [fmt(l.value, p.kpi)] : (l.words || [l.text]) });
          lines.push(datum);
        }
        // a bench_version change: a plain separator; its words ride the event row ("bench v2: harder clutter")
        for (const s of m.benches) lines.push({ xAxis: s.x, lineStyle: { type: 'solid', color: th.ink3, opacity: 0.45, width: 1 }, label: { show: false } });
        lay.frame = { id: `frame-${p.id}`, type: 'line', xAxisIndex: i, yAxisIndex: i, data: [], silent: true, symbol: 'none',
          markLine: { silent: true, symbol: 'none', animation: false, data: lines } };
        series.push(lay.frame);
        // the oracle: a dotted line at its latest value, stepping only where its value changed between builds; never a
        // mark. A change with no build after it (re-measured after the last one) is no step: the line keeps its latest
        // value across, and the tooltip holds the history.
        if (fl.ref) {
          const xAt = (t) => (timeMode ? Math.min(Math.max(ms(t), firstX), lastX)
            : (() => { const b = m.builds.findIndex((bt) => ms(bt) >= ms(t)); return b < 0 ? lastX : Math.max(-0.5, b - 0.5); })());
          let segs = [];
          for (const r of p.refs) {
            const prev = segs[segs.length - 1];
            if (prev && prev.value === r.value) continue;
            const x = prev ? xAt(r.t) : firstX;
            if (prev && x <= prev.x) prev.value = r.value;
            else segs.push({ value: r.value, x });
          }
          if (segs[segs.length - 1].x >= lastX) segs = [{ value: fl.ref.value, x: firstX }];
          const inDomain = (v) => v >= (num(ya.min) ? ya.min : -Infinity) && v <= ya.max;
          const data = [];
          segs.forEach((s, k) => {
            const v = inDomain(s.value) ? s.value : '-';
            data.push([s.x, v], [k + 1 < segs.length ? segs[k + 1].x : lastX, v]);
          });
          const refSeries = { id: `ref-${p.id}`, name: p.refWord, type: 'line', xAxisIndex: i, yAxisIndex: i, data, symbol: 'none', silent: true, connectNulls: false,
            lineStyle: { type: [1, 3], width: 1.5, color: th.ink2, cap: 'round' }, z: 1,
            endLabel: { show: true, formatter: () => fl.endText, color: th.ink2, fontSize: 11, lineHeight: 13, fontFamily: th.font, distance: 4 } };
          lay.ref = { series: refSeries, endText: fl.endText, endW: fl.endW };
          series.push(refSeries);
        }
        // a reference outside the domain: an edge label inside the panel's left end, "↑ oracle 40 s" hanging from the
        // top or "↓ oracle 1.4" standing on the bottom, the convention of the clipped points' "↑ value"
        if (fl.edges.length) {
          const marks = p.pts.filter((q) => q.v != null && (!p.log || q.v > 0)).map((q) => ({ fx: (q.x - firstX) / ((lastX - firstX) || 1), fy: frac(q.v) }));
          // the latest value's label (12 px, 8 px right of its mark): an edge label never sits on it (V-06)
          const lq = p.pts.find((q) => q.latest && q.v != null);
          const plotW = Math.max(1, width - left - right);
          const avoid = lq ? (() => { const fx0 = (lq.x - firstX) / ((lastX - firstX) || 1); ctx.font = `600 12px ${th.font}`; const wl = ctx.measureText(fmt(lq.v, p.kpi)).width; ctx.font = `11px ${th.font}`;
            return { fx0, fx1: fx0 + (8 + wl) / plotW, fy: frac(lq.v) }; })() : null;
          const stack = {};
          const data = fl.edges.map((e) => {
            const side = edgeSide(marks, e.top, ctx.measureText(e.text).width / plotW, avoid);
            const k = (stack[`${side}${e.top}`] = (stack[`${side}${e.top}`] || 0) + 1) - 1;
            return { value: [side === 'left' ? firstX : lastX, e.top ? ya.max : (num(ya.min) ? ya.min : ya.max)], edge: e.kind, side,
              label: { formatter: e.text, position: side === 'left' ? 'right' : 'left', align: side === 'left' ? 'left' : 'right',
                verticalAlign: e.top ? 'top' : 'bottom', offset: [0, e.top ? 3 + 14 * k : -3 - 14 * k] } };
          });
          lay.edge = { id: `edge-${p.id}`, type: 'scatter', xAxisIndex: i, yAxisIndex: i, data, symbolSize: 0, silent: true, clip: false, z: 4,
            label: { show: true, distance: 4, color: th.ink2, fontSize: 11, lineHeight: 13, fontFamily: th.font } };
          lay.edges = fl.edges;
          series.push(lay.edge);
          edges[p.id] = fl.edges.map((e) => e.text);
        }
        let drawn = 0;
        for (const lane of m.lanes) {
          const pts = p.pts.filter((q) => q.lane === lane && q.v != null && (!p.log || q.v > 0));
          if (!pts.length) continue;
          const data = pts.map((q) => {
            drawn++;
            const off = clipHi != null && q.v > clipHi;
            // the latest is the accent; a point of another role than headline_role is hollow grey (never counted)
            const color = q.latest ? th.accent : q.uncounted ? th.ink3 : th.ink2;
            const item = { value: [q.x, off ? clipHi : q.v], ref: Object.assign({ kpi: p.id, t: q.t }, whole(q.p) ? {} : { slice: sliceName(q.p.slice) }), symbol: off ? 'triangle' : EC_SYMBOL[q.shape], symbolSize: off ? 7 : (q.shape === 'circle' ? 8 : 8.5),
              symbolRotate: 0, itemStyle: q.hollow ? { color: th.surface, borderColor: color, borderWidth: q.uncounted ? 1.2 : 1.6 } : { color, borderColor: th.surface, borderWidth: 1 } };
            if (q.uncounted) item.uncounted = q.uncounted;
            if (off) item.itemStyle = { color: th.ink3, borderWidth: 0 };
            if (q.latest && !off) item.label = { show: true, position: 'right', distance: 8, formatter: fmt(q.v, p.kpi), color: th.ink, fontWeight: 600, fontSize: 12, lineHeight: 15, fontFamily: th.font };
            return item;
          });
          // a sliced-only KPI (V-04): each slice is its own lane, labelled with its slice at its last point
          const laneSeries = { id: `lane-${p.id}-${lane}`, name: lane, type: 'line', xAxisIndex: i, yAxisIndex: i, data, connectNulls: true, showAllSymbol: true,
            lineStyle: { width: 1.25, color: th.ink3, opacity: 0.6 }, emphasis: { scale: 1.5, focus: 'none' }, z: 3, animation: false,
            endLabel: p.sliced ? { show: true, formatter: Object.keys(pts[0].p.slice).sort().map((k) => pts[0].p.slice[k]).join(' · '), color: th.ink2, fontSize: 11, lineHeight: 13, fontFamily: th.font, distance: 6 } : undefined };
          lay.lanes.push(laneSeries);
          series.push(laneSeries);
        }
        // VT-076: one line per value, in its slot's colour and marker shape, 2 px; a line with no number draws nothing
        // (null is never 0: the legend and the table say "not measured")
        const ends = labelled(p).length <= 4;
        for (const l of p.kpiLines || []) {
          const pts = p.pts.filter((q) => q.line === l.slot && q.v != null && (!p.log || q.v > 0));
          if (!pts.length) continue;
          const color = th.series[l.slot % th.series.length];
          const data = pts.map((q) => {
            drawn++;
            const off = clipHi != null && q.v > clipHi;
            const item = { value: [q.x, off ? clipHi : q.v], ref: { kpi: p.id, t: q.t, slice: sliceName(q.p.slice) }, line: l.slot, symbol: off ? 'triangle' : EC_SYMBOL[q.shape],
              symbolSize: q.lineLatest ? 9 : 7, itemStyle: q.hollow ? { color: th.surface, borderColor: color, borderWidth: 1.6 } : { color, borderColor: th.surface, borderWidth: 1 } };
            if (q.lineLatest) item.lineLatest = true;
            return item;
          });
          series.push(lay.lineSeries[lay.lineSeries.push({ id: `line-${p.id}-${l.slot}`, name: l.name, type: 'line', xAxisIndex: i, yAxisIndex: i, data, connectNulls: true, showAllSymbol: true,
            // z 6: above the gate and target lines (ECharts draws a markLine at z 5), so they never cross a line's label
            lineStyle: { width: 2, color }, itemStyle: { color }, emphasis: { focus: 'series', scale: 1.4 }, z: 6, animation: false,
            // on the surface's colour, so a gate or target line through it never strikes the value out
            endLabel: ends && l.latest ? { show: true, formatter: lineText(p, l), color: th.ink2, fontSize: 11, fontFamily: th.font, distance: 6,
              backgroundColor: th.surface, padding: [1, 3], borderRadius: 3 } : undefined,
            labelLayout: { moveOverlap: 'shiftY' } }) - 1]);
        }
        counts[p.id] = drawn;
        // the run strip: one small mark per run, shape by lane, hollow when the producer did not count it
        if (m.strip) {
          for (const lane of m.runLanes) {
            const runs = m.runs.filter((r) => r.lane === lane);
            if (!runs.length) continue;
            series.push({ id: `strip-${p.id}-${lane}`, name: lane, type: 'scatter', xAxisIndex: P + i, yAxisIndex: P + i, z: 2, animation: false, cursor: 'pointer',
              symbol: EC_SYMBOL[runs[0].shape], symbolSize: 6, emphasis: { scale: 1.6 },
              data: runs.map((r) => ({ value: [r.x, 0.5], run: { id: r.id, t: r.t, lane: r.lane, hollow: r.hollow },
                itemStyle: r.hollow ? { color: th.surface, borderColor: th.ink3, borderWidth: 1.2 } : { color: th.ink3, borderWidth: 0 } })) });
          }
        }
        // Out of range (catalog display.clip): "↑ value" once per run of consecutive builds, as the ruckig report does;
        // a group too narrow for its words is labelled only when it is the first.
        if (clipHi != null) {
          const off = p.pts.filter((q) => q.v != null && q.v > clipHi).sort((a, b) => a.b - b.b);
          const groups = [];
          for (const q of off) {
            const g = groups[groups.length - 1];
            if (g && q.b - g.b1 <= 1) { g.b1 = q.b; g.max = Math.max(g.max, q.v); g.min = Math.min(g.min, q.v); g.x1 = q.x; }
            else groups.push({ b0: q.b, b1: q.b, x0: q.x, x1: q.x, max: q.v, min: q.v });
          }
          const perBuild = (width - left - right) / Math.max(1, nB);
          const labels = groups.map((g, k) => {
            const text = '↑ ' + (g.max - g.min < Math.abs(g.max) * 0.005 ? fmt(g.max, p.kpi) : `${fmt(g.min, p.kpi)}–${fmt(g.max, p.kpi)}`);
            const fits = (g.b1 - g.b0 + 1) * perBuild + 24 >= text.length * 6.5;
            return fits || k === 0 ? { value: [(g.x0 + g.x1) / 2, clipHi], label: { formatter: text } } : null;
          }).filter(Boolean);
          if (labels.length) series.push({ id: `off-${p.id}`, type: 'scatter', xAxisIndex: i, yAxisIndex: i, data: labels, symbolSize: 0, silent: true, z: 4,
            label: { show: true, position: 'bottom', distance: 10, color: th.ink2, fontSize: 11, fontFamily: th.font } });
        }
      });
      const zoom = this._zoomRange(m, timeMode);
      const option = {
        animation: false, backgroundColor: 'transparent', textStyle: { fontFamily: th.font },
        grid, xAxis, yAxis, series,
        axisPointer: { link: [{ xAxisIndex: xAll }], triggerTooltip: true },
        tooltip: { trigger: 'axis', confine: true, backgroundColor: th.surface, borderColor: th.line, padding: [6, 9],
          textStyle: { color: th.ink, fontFamily: th.font, fontSize: 12 }, extraCssText: 'box-shadow: 0 4px 18px rgba(0,0,0,.12); border-radius: 8px;',
          formatter: (params) => this._tip(params, m) },
        // WHY a toolbox with no visible icons: drag-to-zoom is the toolbox's dataZoom select, which exists only while the
        // toolbox does; its buttons stay out of sight (calm chrome) and Reset lives in the drill-down's controls.
        toolbox: { show: true, right: -100, top: -100, itemSize: 0, showTitle: false,
          feature: { dataZoom: { xAxisIndex: xAll, yAxisIndex: false, filterMode: 'none', brushStyle: { color: th.alpha1, borderColor: th.ink3, borderWidth: 1 } } } },
        dataZoom: [
          { type: 'inside', xAxisIndex: xAll, filterMode: 'none', zoomOnMouseWheel: false, moveOnMouseMove: false, moveOnMouseWheel: false, ...zoom },
          { type: 'slider', xAxisIndex: xAll, filterMode: 'none', height: 16, bottom: 8, left, right, borderColor: th.line, fillerColor: th.alpha1,
            backgroundColor: 'transparent', dataBackground: { lineStyle: { color: th.ink3, opacity: 0.4 }, areaStyle: { opacity: 0 } },
            handleStyle: { color: th.surface, borderColor: th.ink3 }, moveHandleSize: 0, showDetail: false, textStyle: { color: th.ink3 }, ...zoom },
        ],
      };
      this._titles = m.panels.map((p, i) => ({ id: `title-${i}`, type: 'text', left: narrow ? 0 : left, top: tops[i] - titleH + 2, silent: true,
        style: { text: (p.kpi.title || p.id) + (p.log ? ' (log)' : '') + (p.kpi.unit && p.kpi.format !== 'percent' && !String(p.kpi.title || '').includes(String(p.kpi.unit).replace(/^×\s*/, '')) ? ` · ${p.kpi.unit}` : '') + ` · ${better(p.kpi)} is better` + (p.kpiLines ? (narrow ? '' : ` · one line per ${p.kpiLines.length ? p.kpiLines[0].facet : 'value'}`) : p.sliced ? ' · one lane per slice' : '') + (counts[p.id] ? '' : ' · not measured in this window'),
          fill: i === 0 ? th.ink : th.ink2, font: `600 ${i === 0 ? 13 : 12}px ${th.font}` } }));
      this.chart.setOption(option, { notMerge: true });
      // WHY drag-to-zoom on by default: Zach asked to "change the time window"; a drag across the chart is the
      // shortest way, and the toolbox stays hidden (calm chrome). Reset is one button in the drill-down's controls.
      this.chart.dispatchAction({ type: 'takeGlobalCursor', key: 'dataZoomSelect', dataZoomSelectActive: true });
      this.dataset.state = 'ready';
      this.dataset.points = JSON.stringify(counts);
      // VT-076: per lines KPI, the lines drawn (a line with no number draws none)
      this.dataset.lines = JSON.stringify(Object.fromEntries(m.panels.filter((p) => p.kpiLines).map((p) => [p.id, series.filter((s) => s.id.startsWith(`line-${p.id}-`)).length])));
      this.dataset.runs = String(m.strip ? m.runs.length : 0);
      this.dataset.edges = JSON.stringify(edges);
      this.dataset.zoomed = this._zoom ? 'true' : 'false';
      this._tops = tops; this._th = th; this._narrow = narrow; this._left = left; this._right = right;
      this._strips = m.strip ? m.panels.map((_, i) => P + i) : [];
      this._lays = lays;
      this._avoid();
      this._placeLabels();
    }
    /** Places every label of every panel so that none sits on a mark or on another label (polish W-03; the mini chart's
     *  rule, K.place): first the oracle's end label, fixed beside its line in the right margin; then the edge labels
     *  (they must show: an off-axis line is never invisible), the latest value (it must show), the gate and target
     *  labels (they must show), the catalog's reference lines (shorter words, else left out: the legend names them),
     *  and a sliced KPI's lane names (moved up or down a row). Boxes are pixels, read after the chart is laid out, and
     *  again after a zoom. A box is a label's line box (ECharts centres the glyphs in it) with a pixel of air. */
    _avoid() {
      const ec = this.chart, lays = this._lays;
      if (!ec || !lays) return;
      const W = this._host.clientWidth;
      const patches = {};
      const patch = (s, fields) => { patches[s.id] = Object.assign(patches[s.id] || { id: s.id }, fields); };
      const lb = (x0, y0, w, h) => ({ x0: x0 - 1, y0: y0 - 1, x1: x0 + w + 1, y1: y0 + h + 1 });
      const POS = ['insideStartTop', 'insideStartBottom', 'insideEndTop', 'insideEndBottom', 'insideMiddleTop', 'insideMiddleBottom'];
      for (const lay of lays) {
        const i = lay.i;
        const rect = ec.getModel().getComponent('grid', i).coordinateSystem.getRect();
        const px = (v) => ec.convertToPixel({ xAxisIndex: i, yAxisIndex: i }, v);
        const inX = (x) => num(x) && x >= rect.x - 1 && x <= rect.x + rect.width + 1;
        const taken = [], centers = [];
        for (const s of lay.lanes.concat(lay.lineSeries)) {
          for (const d of s.data) {
            const [x, y] = px(d.value);
            if (!inX(x) || !num(y)) continue;
            const r = (d.symbolSize || 8) / 2 + 1;
            taken.push({ x0: x - r, x1: x + r, y0: y - r, y1: y + r });
            centers.push({ fx: (x - rect.x) / (rect.width || 1), fy: 1 - (y - rect.y) / (rect.height || 1) });
          }
        }
        const bounds = { x0: rect.x, y0: rect.y - 1, x1: W - 1, y1: rect.y + rect.height + 1 };
        // 1. the oracle's end label, beside the end of its dotted line
        if (lay.ref) {
          const d = lay.ref.series.data, end = d[d.length - 1];
          if (end && num(end[1])) {
            const [x, y] = px(end);
            const n = String(lay.ref.endText).split('\n').length;
            taken.push(lb(x + 4, y - 6.5 * n, lay.ref.endW || 0, 13 * n));
          }
        }
        // 2. the edge labels: the end with fewer marks first, then the other, then the middle; a row lower each time
        if (lay.edge) {
          const data = lay.edges.map((e) => {
            const pref = edgeSide(centers, e.top, K.textWidth(e.text, 11) / Math.max(1, rect.width), null);
            const sides = (pref === 'left' ? ['left', 'right'] : ['right', 'left']).concat(['middle']);
            const yv = e.top ? lay.yTop : lay.yBottom;
            const cands = [];
            for (const t of e.words || [e.text]) {
              const w = K.textWidth(t, 11);
              for (const k of [0, 1, 2]) {
                for (const sd of sides) {
                  const xv = sd === 'left' ? lay.firstX : sd === 'right' ? lay.lastX : (lay.firstX + lay.lastX) / 2;
                  const [ax, ay] = px([xv, yv]);
                  const x0 = sd === 'left' ? ax + 4 : sd === 'right' ? ax - 4 - w : ax - w / 2;
                  const y0 = e.top ? ay + 3 + 14 * k : ay - 3 - 14 * k - 13;
                  cands.push({ t, sd, k, xv, yv, box: lb(x0, y0, w, 13) });
                }
              }
            }
            const c = K.place(cands, taken, bounds, true);
            taken.push(c.box);
            return { value: [c.xv, c.yv], edge: e.kind, side: c.sd,
              label: { formatter: c.t, position: c.sd === 'right' ? 'left' : 'right', distance: c.sd === 'middle' ? 0 : 4,
                align: c.sd === 'left' ? 'left' : c.sd === 'right' ? 'right' : 'center', verticalAlign: e.top ? 'top' : 'bottom', offset: [0, e.top ? 3 + 14 * c.k : -3 - 14 * c.k] } };
          });
          patch(lay.edge, { data });
        }
        // 3. the latest value: right of its mark first, then above, below, left, a row up or down, further
        for (const s of lay.lanes) {
          const k = s.data.findIndex((d) => d.label && d.label.show);
          if (k < 0) continue;
          const d = s.data[k];
          const [cx, cy] = px(d.value);
          if (!inX(cx) || !num(cy)) continue;
          const w = K.textWidth(d.label.formatter, 12, 600), h = 15, r = (d.symbolSize || 8) / 2 + 1;
          const C = (position, distance, dy) => {
            const x0 = position === 'right' ? cx + r + distance : position === 'left' ? cx - r - distance - w : cx - w / 2;
            const y0 = (position === 'top' ? cy - r - distance - h : position === 'bottom' ? cy + r + distance : cy - h / 2) + (dy || 0);
            return { position, distance, offset: [0, dy || 0], box: lb(x0, y0, w, h) };
          };
          const c = K.place([C('right', 8), C('top', 6), C('bottom', 6), C('left', 8), C('right', 8, -14), C('right', 8, 14), C('left', 8, -14), C('left', 8, 14),
            C('top', 22), C('bottom', 22)], taken, bounds, true);
          taken.push(c.box);
          const data = s.data.slice();
          data[k] = Object.assign({}, d, { label: Object.assign({}, d.label, { position: c.position, distance: c.distance, offset: c.offset }) });
          patch(s, { data });
        }
        // 4. the gate and target labels, 5. the reference lines': inside the plot along their line, above or below it
        if (lay.frame && (lay.gates.length || lay.reflines.length)) {
          const at = (position, text, yPix) => {
            const w = K.textWidth(text, 11);
            const x0 = position.startsWith('insideStart') ? rect.x + 5 : position.startsWith('insideEnd') ? rect.x + rect.width - 5 - w : rect.x + rect.width / 2 - w / 2;
            return { position, text, box: lb(x0, position.endsWith('Top') ? yPix - 5 - 13 : yPix + 5, w, 13) };
          };
          const order = (first) => [first].concat(POS.filter((x) => x !== first));
          const ml = lay.frame.markLine.data.slice();
          for (const g of lay.gates) {
            const y = px([lay.firstX, g.datum.yAxis])[1];
            // the full words anywhere along the line first, then each line's own words, then the value alone (the legend
            // says what a dashed line is); one of them must show
            const c = K.place(g.words.flatMap((t) => order(g.first).map((pos) => at(pos, t, y))), taken, bounds, true);
            taken.push(c.box);
            ml[g.index] = Object.assign({}, g.datum, { label: Object.assign({}, g.datum.label, { position: c.position, formatter: c.text }) });
          }
          for (const l of lay.reflines) {
            const y = px([lay.firstX, l.datum.yAxis])[1];
            const c = K.place(l.words.flatMap((t) => order(l.first).map((pos) => at(pos, t, y))), taken, bounds, false);
            if (c) taken.push(c.box);
            ml[l.index] = Object.assign({}, l.datum, { label: Object.assign({}, l.datum.label, c ? { position: c.position, formatter: c.text } : { show: false }) });
          }
          patch(lay.frame, { markLine: { silent: true, symbol: 'none', animation: false, data: ml } });
        }
        // 6. a sliced KPI's lane names at their last points, up or down a row when another label or a mark is there; a
        //    name with no free row is left out (the legend under the chart names every lane, with its marker)
        if (lay.sliced) {
          for (const s of lay.lanes) {
            if (!s.endLabel || !s.endLabel.show || !s.data.length) continue;
            const [x, y] = px(s.data[s.data.length - 1].value);
            if (!inX(x) || !num(y)) continue;
            const w = K.textWidth(s.endLabel.formatter, 11);
            const c = K.place([0, -13, 13, -26, 26, -39, 39].map((dy) => ({ dy, box: lb(x + 6, y - 6.5 + dy, w, 13) })), taken, bounds, false);
            if (c) taken.push(c.box);
            patch(s, { endLabel: Object.assign({}, s.endLabel, c ? { offset: [0, c.dy] } : { show: false }) });
          }
        }
      }
      const list = Object.values(patches);
      if (list.length) ec.setOption({ series: list });
    }
    // ---------------------------------------------------------------- the run strip: click or brush (lane K2)
    /** The strip (grid index) under a host-relative point, with 3 px of slack, or -1. */
    _stripAt(x, y) {
      if (!this.chart || !this._strips || !this._strips.length) return -1;
      for (const g of this._strips) {
        const r = this.chart.getModel().getComponent('grid', g).coordinateSystem.getRect();
        if (x >= r.x - 3 && x <= r.x + r.width + 3 && y >= r.y - 3 && y <= r.y + r.height + 3) return g;
      }
      return -1;
    }
    /** The strip's runs with their pixel x, left to right (the same marks on every strip). */
    _stripRuns(g) {
      return (this.model ? this.model.runs : []).map((r) => ({ r, px: this.chart.convertToPixel({ xAxisIndex: g }, r.x) })).filter((q) => num(q.px));
    }
    /* WHY our own pointer handling on the strip: drag-to-zoom (the toolbox's dataZoom select) owns every drag on the
       canvas, and a brush across the strip must list runs instead of zooming. A pointerdown on a strip is stopped in
       the capture phase before ECharts sees it; elsewhere nothing changes. */
    _stripDown(ev) {
      if (ev.button !== 0) return;
      const box = this._host.getBoundingClientRect();
      const g = this._stripAt(ev.clientX - box.left, ev.clientY - box.top);
      if (g < 0) return;
      ev.stopPropagation(); ev.preventDefault();
      const rect = this.chart.getModel().getComponent('grid', g).coordinateSystem.getRect();
      const x0 = ev.clientX - box.left;
      const band = this._brush || (this._brush = Object.assign(document.createElement('div'), { className: 'vtk-brush' }));
      band.dataset.testid = 'vtk-brush';
      const place = (x1) => Object.assign(band.style, { left: Math.min(x0, x1) + 'px', width: Math.abs(x1 - x0) + 'px', top: (rect.y - 3) + 'px', height: (rect.height + 6) + 'px' });
      place(x0);
      this._host.appendChild(band);
      const move = (e) => place(Math.max(rect.x, Math.min(rect.x + rect.width, e.clientX - box.left)));
      const up = (e) => {
        window.removeEventListener('pointermove', move, true);
        window.removeEventListener('pointerup', up, true);
        band.remove();
        const x1 = Math.max(rect.x, Math.min(rect.x + rect.width, e.clientX - box.left));
        const runs = this._stripRuns(g);
        let picked;
        if (Math.abs(x1 - x0) < 4) {
          // a click: the one nearest mark within 6 px
          const near = runs.reduce((best, q) => (Math.abs(q.px - x0) < (best ? Math.abs(best.px - x0) : 6.01) ? q : best), null);
          picked = near ? [near.r] : [];
        } else {
          const [a, b] = [Math.min(x0, x1), Math.max(x0, x1)];
          picked = runs.filter((q) => q.px >= a && q.px <= b).map((q) => q.r);
        }
        if (!picked.length) return;
        const t = picked.map((r) => ms(r.t));
        const detail = picked.length === 1 ? { ids: [picked[0].id] }
          : { ids: picked.map((r) => r.id), from: picked[t.indexOf(Math.min(...t))].t, to: picked[t.indexOf(Math.max(...t))].t };
        this.dispatchEvent(new CustomEvent('vtk-runs', { bubbles: true, detail }));
      };
      window.addEventListener('pointermove', move, true);
      window.addEventListener('pointerup', up, true);
    }
    _zoomRange(m, timeMode) {
      if (!this._zoom) return { start: 0, end: 100 };
      const toX = (t) => (timeMode ? t : (() => { const i = m.builds.findIndex((b) => ms(b) >= t); return i < 0 ? m.builds.length - 1 : i; })());
      const a = toX(this._zoom[0]), b = toX(this._zoom[1]);
      return { startValue: timeMode ? a : a - 0.5, endValue: timeMode ? b : b + 0.5 };
    }
    _zoomed() {
      const dz = (this.chart.getOption().dataZoom || [])[0];
      if (!dz || !this.model) return;
      const full = (dz.start == null || dz.start <= 0.001) && (dz.end == null || dz.end >= 99.999);
      if (full) this._zoom = null;
      else {
        const timeMode = this.model.opts.x === 'time';
        const b = this.model.builds;
        const at = (x) => (timeMode ? x : ms(b[Math.max(0, Math.min(b.length - 1, Math.round(x)))]));
        const lo = at(timeMode ? dz.startValue : Math.ceil(dz.startValue)), hi = at(timeMode ? dz.endValue : Math.floor(dz.endValue));
        this._zoom = [lo, Math.max(lo, hi)];
      }
      this.dataset.zoomed = this._zoom ? 'true' : 'false';
      // a zoom moves every mark: the labels are placed again among them (W-03)
      this._avoid();
      this._placeLabels();
      this.dispatchEvent(new CustomEvent('vtk-zoom', { bubbles: true, detail: { zoomed: !!this._zoom } }));
    }
    /** Event labels in two rows across the top, placed by measured width; the latest build's first, then newest to
     *  oldest; a label with no room in either row is dropped (it stays in the table view). */
    _placeLabels() {
      const m = this.model, th = this._th;
      if (!m || !this.chart || this._placing) return;
      this._placing = true;
      try {
        const ctx = (this._measure = this._measure || document.createElement('canvas').getContext('2d'));
        ctx.font = `11px ${th.font}`;
        const W = this._host.clientWidth;
        const rows = [12, 27].map(() => []);
        const els = [];
        const order = m.events.map((e, k) => k).sort((a, b) => (m.events[b].latest ? 1 : 0) - (m.events[a].latest ? 1 : 0) || b - a);
        const [x0, x1] = [this._left, W - this._right];
        for (const k of order) {
          const ev = m.events[k];
          const px = this.chart.convertToPixel({ xAxisIndex: 0 }, ev.x);
          if (!num(px) || px < x0 - 2 || px > x1 + 2) continue;
          const w = ctx.measureText(ev.label).width;
          const cx = Math.max(w / 2 + 2, Math.min(W - 2 - w / 2, px));
          const a = cx - w / 2 - 4, b = cx + w / 2 + 4;
          const row = rows.findIndex((spans) => !spans.some((s) => a < s[1] && b > s[0]));
          if (row < 0) continue;
          rows[row].push([a, b]);
          els.push({ type: 'text', id: `ev-${k}`, x: cx, y: row === 0 ? 6 : 21, silent: false,
            style: { text: ev.label, fill: ev.latest ? th.ink : th.ink2, font: `11px ${th.font}`, textAlign: 'center' }, tooltip: { show: false } },
          { type: 'line', id: `evl-${k}`, silent: true, shape: { x1: px, y1: row === 0 ? 19 : 34, x2: px, y2: 38 }, style: { stroke: th.line, lineWidth: 1 } });
        }
        this.chart.setOption({ graphic: { elements: (this._titles || []).concat(els) } }, { replaceMerge: ['graphic'] });
        this.dataset.events = String(els.length / 2);
      } finally { this._placing = false; }
    }
    _tip(params, m) {
      // over a run strip: the run nearest the pointer
      if (this._hover && this._hover.g >= 0 && this.chart) {
        const runs = this._stripRuns(this._hover.g);
        const near = runs.reduce((best, q) => (!best || Math.abs(q.px - this._hover.x) < Math.abs(best.px - this._hover.x) ? q : best), null);
        if (!near) return '';
        const r = near.r;
        return `<div class="vtk-tip"><div class="vtk-tip-h">${esc(when(r.t))}</div><div class="vtk-tip-row"><b>run</b><span>${esc(r.id)}</span></div>
          <div class="vtk-tip-m">${esc(r.lane)}${r.hollow ? ' · not counted' : ''}</div><div class="vtk-tip-m">click a run, or drag across the strip, to list runs</div></div>`;
      }
      const first = (params || []).find((p) => p.data && p.data.ref) || (params || []).find((p) => !(p.data && p.data.run)) || (params || [])[0];
      if (!first) return '';
      let t = first.data && first.data.ref ? first.data.ref.t : null;
      if (!t) {
        const x = Array.isArray(first.value) ? first.value[0] : first.axisValue;
        t = m.opts.x === 'time' ? m.builds.reduce((best, b) => (Math.abs(ms(b) - x) < Math.abs(ms(best) - x) ? b : best), m.builds[0]) : m.builds[Math.round(x)];
      }
      if (!t) return '';
      const rows = m.panels.map((p) => {
        if (p.kpiLines) {
          // VT-076: each line with a point at this time, named; a whole point too when the producer writes one
          const at = p.pts.filter((x) => x.t === t && (x.line != null || x.lane != null));
          if (at.length) return at.map((x) => `<div class="vtk-tip-row"><b>${esc(fmt(x.v, p.kpi))}</b><span>${esc(p.kpi.title || p.id)}${x.line != null ? ` · ${esc(p.kpiLines[x.line] ? p.kpiLines[x.line].name : '')}` : ''}</span></div>`).join('');
        }
        const q = p.pts.find((x) => x.t === t);
        // the reference's full history: per model, each value and since when (the line shows only the latest)
        const hist = p.refAll.length ? `<div class="vtk-tip-m vtk-tip-ref">${esc(p.refWord)}: ${K.refHistory(p).map((h) => `${esc(h.model)} ${h.steps.map((s) => `${esc(fmt(s.value, p.kpi))} since ${esc(day(s.t))}`).join(' → ')}`).join(' · ')}</div>` : '';
        return `<div class="vtk-tip-row"><b>${esc(q ? fmt(q.v, p.kpi) : '—')}</b><span>${esc(p.kpi.title || p.id)}</span></div>${hist}`;
      }).join('');
      const any = m.panels.map((p) => p.pts.find((x) => x.t === t)).find(Boolean);
      const lab = any ? any.p.labels || {} : {};
      const src = any ? any.p.source || {} : {};
      const meta = [lab.model, lab.lane, lab.tier || (any ? any.p.status : ''), src.code_sha, src.bench_version].filter(Boolean).map(esc).join(' · ');
      return `<div class="vtk-tip"><div class="vtk-tip-h">${esc(when(t))}${lab.event ? ' · ' + esc(lab.event) : ''}</div>${rows}<div class="vtk-tip-m">${meta}</div><div class="vtk-tip-m">click a point to open it</div></div>`;
    }
    _click(p) {
      if (!p || !p.data || !p.data.ref) return;
      // a sliced point names its slice too ("kpi@t|deployment can12"): several slices share one time
      const r = p.data.ref;
      this.dispatchEvent(new CustomEvent('vtk-point', { bubbles: true, detail: Object.assign({ id: `${r.kpi}@${r.t}${r.slice ? '|' + r.slice : ''}` }, r) }));
    }
  }
  if (!customElements.get('vt-kpi-progress')) customElements.define('vt-kpi-progress', VtKpiProgress);

  // ================================================================== the drill-down's questions, answered from the bundle
  // The old /kpi/runs, /kpi/slice and /kpi/items routes computed on request; under PEP 0011 the page answers them from
  // what the bundle carries: runs by SELECTING rows of the runs file (by id, or by a time range), slices from the track
  // file's precomputed kpis[].slices (the latest point only: "N more" when capped), items only when the bundle has them.
  function answer(doc, path, q) {
    if (path === 'runs') {
      const all = (doc && doc.runs) || [];
      let list;
      if (q.ids) { const want = new Set(String(q.ids).split(',')); list = all.filter((r) => want.has(String(r.run_id))); }
      else if (q.from || q.to) { const a = ms(q.from), b = ms(q.to); list = all.filter((r) => { const t = ms(r.t); return t != null && (a == null || t >= a) && (b == null || t <= b); }); }
      else list = all;
      return { status: 200, data: { track: doc.track, runs: list, total: list.length } };
    }
    if (path === 'slice') {
      const s = K.slicesOf(doc, q.kpi);
      if (q.by && s && s[q.by]) {
        const omitted = (doc.summary[q.kpi] || {}).omitted || 0;
        return { status: 200, data: { track: doc.track, kpi: q.kpi, by: q.by, rows: s[q.by], basis: `vt state's slices of the latest point${omitted ? ` (${omitted} more not shown)` : ''}`, whole: null } };
      }
      return { status: 404, error: q.by ? `the bundle holds no ${q.by} slices for this point (vt state precomputes the latest point's)` : 'the bundle carries no per-point recomputation' };
    }
    if (path === 'items') return itemsOf(doc, q.run);
    return { status: 404, error: `no ${path} in the bundle` };
  }
  // A run's items: the producer's items file the run names (vt-run/1 items.path, relative to its producer folder),
  // read once through its bundle ref; or items a host handed in with the doc (Storybook).
  const itemFiles = {};
  function itemsOf(doc, runId) {
    if (doc.items && doc.items[runId]) { const items = doc.items[runId]; return { status: 200, data: { run: runId, total: items.length, offset: 0, items } }; }
    const run = (doc.runs || []).find((r) => String(r.run_id) === String(runId));
    const rel = run && run.items && run.items.path;
    const ref = rel && run.runsRef ? VT.B.refJoin(run.runsRef, rel) : null;
    if (!ref) return { status: 404, error: 'the producer records no items file for this run' };
    let f = itemFiles[ref];
    if (!f) {
      f = itemFiles[ref] = { data: null, error: null, inflight: true };
      f.promise = VT.B.jsonl(ref).then((rows) => {
        f.data = rows.map((row) => Object.assign({}, row, { raw: row,
          media: (row.media || []).map((m) => Object.assign({}, m, { url: m.url || VT.B.ref(VT.B.refJoin(run.runsRef, m.path)) })) }));
      }).catch((err) => { f.error = err && err.message ? err.message : String(err); }).finally(() => { f.inflight = false; });
    }
    if (f.inflight) return { status: null, inflight: true, promise: f.promise };
    if (f.error) return { status: 404, error: f.error };
    return { status: 200, data: { run: runId, total: f.data.length, offset: 0, items: f.data } };
  }
  /** An answer from the doc in hand (selection is cheap; nothing is cached, so a new bundle answers anew): the doc the
   *  drill-down was shown with (K.shown), else the track's. While a doc or a file is still being read the entry says
   *  so, and its promise settles only when it arrives (never at once: an immediate resolve would re-ask forever). */
  K.shown = {};
  const pending = new Promise(() => {});
  function getJson(key) {
    const entry = { data: null, error: null, inflight: false, status: null, at: Date.now(), promise: pending };
    const m = /^bundle:([a-z]+):([^?]*)\?(.*)$/.exec(key);
    if (!m) { entry.error = `not a bundle question: ${key}`; entry.status = 400; return entry; }
    const [, path, raw, qs] = m;
    const track = decodeURIComponent(raw);
    let doc = K.shown[track] || null;
    if (!doc) {
      const docEntry = K.load(track);
      // the doc's arrival re-renders the page, and the peek shows the drill-down again with it: nothing to wire here
      if (!docEntry.data) { entry.inflight = !docEntry.error; entry.error = docEntry.error; return entry; }
      doc = docEntry.data;
    }
    const a = answer(doc, path, Object.fromEntries(new URLSearchParams(qs)));
    entry.status = a.status; entry.data = a.data || null; entry.error = a.error || null;
    if (a.inflight) { entry.inflight = true; entry.promise = a.promise; }
    return entry;
  }
  K.getJson = getJson;

  const thumbsHtml = (list) => {
    const media = (list || []).filter((m) => m && m.url);
    if (!media.length) return '';
    if (VT.media && typeof VT.media.thumbs === 'function') return VT.media.thumbs(media);
    // WHY a plain fallback and no lightbox here: the lightbox is lane M's (VT.media); without it a thumbnail opens the file.
    return `<div class="vtk-thumbs">${media.map((m) => (m.kind === 'image'
      ? `<a class="vtk-thumb" href="${esc(m.url)}" target="_blank" rel="noopener" title="${esc(m.caption || '')}"><img src="${esc(m.url)}" alt="${esc(m.caption || 'item image')}" decoding="async"></a>`
      : `<a class="vtk-filelink" href="${esc(m.url)}" target="_blank" rel="noopener">${esc(m.caption || m.kind || 'file')}</a>`)).join('')}</div>`;
  };

  // ================================================================== <vt-kpi-drilldown>
  const PRESETS = [['7d', '7 d'], ['30d', '30 d'], ['all', 'All']];
  const FRESH = () => ({ window: 'all', x: 'run', by: '', byValue: '', compare: '' });
  /** A point's `hist` as a producer writes it (edges: n + 1 numbers, counts: n), or null when it is not one. */
  const histOf = (p) => {
    const h = p && p.hist;
    return h && Array.isArray(h.edges) && Array.isArray(h.counts) && h.counts.length && h.edges.length === h.counts.length + 1
      && h.edges.every(num) && h.counts.every(num) ? h : null;
  };
  /** The point whose `hist` a point's page draws: its own, else a sibling's at the same time. WHY: a lines KPI carries
   *  it on one line's point (ClaudeParty's live timings, on p50), and a p95 point has the same samples behind it. */
  const histPoint = (doc, p) => (!p ? null : histOf(p) ? p
    : ((doc && doc.series) || []).find((q) => q && q.kpi === p.kpi && q.t === p.t && !isRef(q) && histOf(q)) || null);
  /** A local calendar day "2026-10-03" as a Date at local noon (new Date("2026-10-03") is UTC midnight: the day before
   *  west of Greenwich). */
  const localDay = (s) => { const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(s || '')); return m ? new Date(+m[1], +m[2] - 1, +m[3], 12) : null; };
  const utcDay = (t) => { const v = ms(t); return v == null ? null : new Date(v).toISOString().slice(0, 10); };
  const levelOrder = (k) => (typeof k.level === 'number' ? k.level : 99);
  /** The breakdown's readings (the last ones the KPIs share) and the latest reading's runs listed at most. */
  const KIDS_MAX = 12, RUNS_MAX = 10;
  /** A histogram's heading, its chart host and its caption: the window it covers, how many samples it holds (said as
   *  the bins' counts plus those under and over its edges) and what the catalog says it is of. */
  function histBlock(p, kpi, title) {
    const h = p.hist, n = h.counts.length, spec = kpi.histogram || {};
    const inBins = h.counts.reduce((a, c) => a + c, 0);
    const under = num(h.under) ? h.under : null, over = num(h.over) ? h.over : null;
    const total = inBins + (under || 0) + (over || 0);
    const edge = (v) => withUnit(v, kpi);
    // WHY "not recorded" and "at least": an absent under / over is not measured, never 0 (P6)
    const parts = [`${inBins} in the ${n} bin${n === 1 ? '' : 's'}`, under == null ? `under ${edge(h.edges[0])} not recorded` : `${under} under ${edge(h.edges[0])}`,
      over == null ? `over ${edge(h.edges[n])} not recorded` : `${over} over ${edge(h.edges[n])}`];
    const span = h.from && h.to ? `${when(h.from)} – ${when(h.to)}` : h.from ? `from ${when(h.from)}` : h.to ? `to ${when(h.to)}` : 'window not recorded';
    return `<h3 class="vtk-h3">${esc(title)} <span class="faint">· ${esc(when(p.t))}${whole(p) ? '' : ` · ${esc(sliceName(p.slice))}`}</span></h3>
      <div class="vtk-ec vtk-ec-hist" data-testid="vtk-hist"></div>
      <p class="faint vtk-cap" data-testid="vtk-hist-caption">${esc(span)} · ${under == null || over == null ? 'at least ' : ''}${esc(total)} samples (${esc(parts.join(' + '))})${spec.of ? ` · ${esc(spec.of)}` : ''}</p>`;
  }
  /** The producer's histogram as ECharts options: one rectangle per bin over its edges, each `marks` entry a labelled
   *  vertical line at its value, a log x when the catalog says so (histogram.scale, else scale) and every edge is above
   *  0. WHY markArea rectangles: the vendored common build has no custom series, and a bar's width cannot follow
   *  uneven or log bins. A hidden scatter at each bin's middle gives the y extent and the tooltip. Nothing is binned
   *  here: the counts are the producer's (P6). */
  function histOption(h, kpi, th) {
    const spec = kpi.histogram || {};
    const n = h.counts.length;
    const log = (spec.scale === 'log' || (!spec.scale && kpi.scale === 'log')) && h.edges[0] > 0;
    const marks = Object.entries(h.marks || {}).filter(([, v]) => num(v) && (!log || v > 0));
    const vals = h.edges.concat(marks.map(([, v]) => v));
    const mid = (i) => (log ? Math.sqrt(h.edges[i] * h.edges[i + 1]) : (h.edges[i] + h.edges[i + 1]) / 2);
    const axisLabel = { color: th.ink3, fontSize: 11, hideOverlap: true };
    return {
      animation: false, textStyle: { fontFamily: th.font },
      grid: { left: 48, right: 18, top: 28, bottom: 28 },
      tooltip: { trigger: 'item', formatter: (q) => { const i = q.data && q.data.bin; return i == null ? '' : `${esc(withUnit(h.edges[i], kpi))} – ${esc(withUnit(h.edges[i + 1], kpi))}: ${esc(h.counts[i])}`; } },
      xAxis: { type: log ? 'log' : 'value', logBase: 10, min: Math.min(...vals), max: Math.max(...vals), splitLine: { show: false },
        axisLine: { lineStyle: { color: th.line } }, axisLabel: Object.assign({ formatter: (v) => fmt(v, kpi) }, axisLabel) },
      yAxis: { type: 'value', minInterval: 1, name: 'count', nameTextStyle: { color: th.ink3, fontSize: 11 }, splitLine: { lineStyle: { color: th.line } }, axisLabel },
      series: [{ id: 'hist-bins', type: 'scatter', symbolSize: 12, itemStyle: { opacity: 0 }, data: h.counts.map((c, i) => ({ value: [mid(i), c], bin: i })),
        markArea: { silent: true, itemStyle: { color: th.accent, opacity: 0.35, borderColor: th.accent, borderWidth: 1 },
          data: h.counts.map((c, i) => [{ xAxis: h.edges[i], yAxis: 0 }, { xAxis: h.edges[i + 1], yAxis: c }]) },
        markLine: { silent: true, symbol: 'none', animation: false, lineStyle: { color: th.ink, type: 'dashed', width: 1 },
          label: { position: 'end', color: th.ink2, fontSize: 11, formatter: (q) => q.name },
          data: marks.map(([name, v]) => ({ name: `${name} ${withUnit(v, kpi)}`, xAxis: v, mark: name })) } }],
    };
  }
  class VtKpiDrilldown extends HTMLElement {
    constructor() {
      super();
      this.state = FRESH();
      this.track = null; this.stack = []; this.doc = null;
      this._ecs = {};
    }
    connectedCallback() {
      if (this._built) return;
      this._built = true;
      // WHY the live chart first (Zach, 2026-10-28: "These graphs should feel like system monitor ... real time"): the
      // KPI on a real time axis to now, with its running value and freshness (kpi-live.js); every reading in run order,
      // with gates and lanes, follows under its own heading
      this.innerHTML = `<div class="vtk-dd-kpi" data-level="kpi"><div class="vtk-dd-head"></div><vt-kpi-live class="vtk-live" data-testid="vtk-live"></vt-kpi-live>
        <h3 class="vtk-h3 vtk-every">Every reading <span class="faint">· run order or time, gates, targets and lanes</span></h3><div class="vtk-controls"></div><div class="vtk-moving" data-testid="vtk-moving"></div>
        <vt-kpi-progress data-testid="vtk-progress"></vt-kpi-progress><div class="vtk-legend"></div><div class="vtk-break"></div>
        <div class="vtk-dd-hist"></div><div class="vtk-dd-kids"></div><div class="vtk-dd-usage"></div><div class="vtk-dd-runs" data-testid="vtk-latest-runs"></div>
        <div class="vtk-table"></div><div class="vtk-dd-l2" data-testid="vtk-dd-l2"></div></div>
        <div class="vtk-dd-deep" data-level="deep" hidden></div>`;
      this.progress = this.querySelector('vt-kpi-progress');
      // the drill-down's own small charts follow its width (the peek is resizable)
      this._ro = new ResizeObserver(() => { for (const c of Object.values(this._ecs)) if (c && !c.isDisposed()) c.resize(); });
      this._ro.observe(this);
      this.addEventListener('vtk-point', (ev) => VT.peek.push({ type: 'point', id: ev.detail.id }));
      // the run strip: one run by its id, a brushed range by its first and last time ("from~to", /kpi/runs?from=&to=)
      this.addEventListener('vtk-runs', (ev) => VT.peek.push({ type: 'runs', id: ev.detail.from ? `${ev.detail.from}~${ev.detail.to}` : ev.detail.ids.join(',') }));
      this.addEventListener('vtk-zoom', () => this._controls());
      this.addEventListener('click', (ev) => this._onClick(ev));
      this.addEventListener('keydown', (ev) => { if (ev.key === 'Enter' && ev.target.matches('tr[data-vtk]')) this._onClick(ev); });
      this.addEventListener('change', (ev) => {
        const sel = ev.target.closest('[data-vtk="by"]');
        if (sel) { this.state.by = sel.value; this.state.byValue = ''; this._key = ''; this.show(this.track, this.stack, this.doc); }
        const cmp = ev.target.closest('[data-vtk="compare"]');
        if (cmp) { this.state.compare = cmp.value; this._key = ''; this.show(this.track, this.stack, this.doc); }
      });
    }
    /** New data or a new stack: redraw only what changed (the chart decides for itself). */
    show(trackId, stack, doc) {
      // Keep-alive: the peek calls this after every page render (10 s); nothing changed means nothing is redrawn, so
      // an open <select>, a scrolled table or a hovered row survives the poll.
      // PEP 0015: the focused KPI's latest and freshness too: a running value's newer line replaces the older at the same
      // t (settled), so the series' length and last t stay put while the value, its as_of and the last write move
      const focusSum = doc && stack[0] ? (doc.summary || {})[stack[0].id] || {} : {};
      const docKey = doc ? `${doc.series.length}|${(doc.series[doc.series.length - 1] || {}).t}|${Object.keys(doc.summary || {}).length}|${(doc.activity || []).length}|${JSON.stringify([focusSum.latest, focusSum.fresh])}` : 'none';
      const key = JSON.stringify([trackId, stack, this.state, docKey]);
      if (key === this._key) return;
      this._key = key;
      const sameTrack = this.track === trackId;
      this.track = trackId; this.stack = stack; this.doc = doc;
      if (doc) K.shown[trackId] = doc;   // the drill-down's questions are answered from the doc it shows (getJson)
      const kpiId = stack[0] && stack[0].id;
      if (!sameTrack) this.state = FRESH();
      const deep = stack.length > 1;
      this.querySelector('.vtk-dd-kpi').hidden = deep;
      this.querySelector('.vtk-dd-deep').hidden = !deep;
      this.dataset.level = (stack[stack.length - 1] || {}).type || 'kpi';
      if (!doc) { this.querySelector('.vtk-dd-head').innerHTML = '<p class="faint">Reading the KPIs…</p>'; return; }
      if (!K.byId(doc)[kpiId]) { this.querySelector('.vtk-dd-head').innerHTML = `<div class="banner">No KPI "${esc(kpiId)}" in this track's catalog.</div>`; return; }
      this._head(); this._controls(); this._moving();
      const live = this.querySelector('vt-kpi-live');
      if (live && typeof live.show === 'function') live.show(doc, kpiId, { height: 260 });
      this.progress.update(doc, { panels: this.panels(), focus: kpiId, window: this.state.window, x: this.state.x });
      this._legend();
      if (!deep) { this._break(); this._hist(); this._kids(); this._usage(); this._latestRuns(); this._table(); this._level2(); }
      else this._deep();
    }
    /** What the chart draws: the focused KPI alone, and the one KPI picked in "Compare with…" under it.
     *  WHY one panel (Zach, Oct 27): "I feel the drill in should really focus on just that one and help me add more
     *  information there"; it drew every other L0/L1 KPI of the track under the focused one. */
    panels() {
      const id = this.stack[0].id, other = this.state.compare;
      return other && other !== id && K.byId(this.doc)[other] ? [id, other] : [id];
    }
    /** An ECharts chart of the drill-down's own in host (a fresh div each draw), its instance on host.chart for checks;
     *  the slot's previous instance is disposed first. No host: the slot is only cleared. */
    _ec(slot, host, option) {
      const old = this._ecs[slot];
      if (old && !old.isDisposed()) old.dispose();
      this._ecs[slot] = null;
      if (!host) return;
      host.dataset.state = 'loading';
      K.echarts().then((echarts) => {
        if (!host.isConnected) return;
        const c = echarts.init(host, null, { renderer: 'canvas' });
        this._ecs[slot] = c; host.chart = c;
        c.setOption(option, { notMerge: true });
        host.dataset.state = 'ready';
      }).catch((err) => { host.dataset.state = 'error'; host.textContent = `The chart library could not load: ${err.message}`; });
    }
    /** The KPI's window cut, as the chart computes it (K.model): 7 / 30 days before its latest point, or none. */
    _cut() { return K.model(this.doc, [this.stack[0].id], { window: this.state.window, focus: this.stack[0].id }).cut; }
    /** The producer's slice series of this KPI (lane K2): {key, slice, facet, value, points} per distinct slice, its
     *  non-reference points inside the window, oldest first. */
    _sliceSeries() {
      const id = this.stack[0].id, cut = this._cut();
      const groups = {};
      for (const p of this.doc.series || []) {
        if (p.kpi !== id || whole(p) || isRef(p) || !num(p.value) || (ms(p.t) || 0) < cut) continue;
        const keys = Object.keys(p.slice).sort();
        const key = JSON.stringify(keys.map((k) => [k, p.slice[k]]));
        (groups[key] = groups[key] || { key, slice: p.slice, facet: keys[0], value: p.slice[keys[0]], points: [] }).points.push(p);
      }
      return Object.values(groups).map((g) => { g.points.sort((a, b) => (ms(a.t) || 0) - (ms(b.t) || 0)); return g; });
    }
    /** "Moving slices": vt state's kpis[].moving as written (its order, its numbers), five shown and the rest one click
     *  away; a click slices by that facet and value. Nothing is ranked or subtracted here.
     *  WHY vt state's and never the rows' (polish W-05, P6): the browser took first → last per slice series from the rows
     *  and ranked them itself, mixing roles the headline does not count (aruco-studio: a browser-measured Oct 20 point
     *  against a Pyodide stand-in today). vt state ranks the counted slice points over its 7-day window (largest relative
     *  change first: slices of one KPI live on scales orders of magnitude apart). No field, no list: never a fallback. */
    _moving() {
      const host = this.querySelector('.vtk-moving');
      const kpi = this.kpi();
      const mv = ((this.doc.summary || {})[kpi.id] || {}).moving;
      // VT-076: a lines KPI's slices are its lines, whose 7-day change vt state already wrote into the lines table
      if (!mv || !mv.slices.length || K.linesOf(this.doc, kpi.id)) { host.dataset.count = '0'; host.innerHTML = ''; return; }
      const list = mv.slices;
      host.dataset.count = String(list.length);
      const item = (g) => {
        const name = sliceName(g.slice);
        const on = this.state.by === g.facet && String(this.state.byValue) === String(g.value);
        return `<button class="vtk-mv${on ? ' on' : ''}" data-vtk="slice" data-facet="${esc(g.facet)}" data-value="${esc(g.value)}" data-testid="vtk-moving-item" data-change="${esc(g.change)}" aria-pressed="${on}"
          title="${esc(`${name}: ${g.points} point${g.points === 1 ? '' : 's'} counted in the last ${mv.window_d} d, ${fmt(g.from, kpi)} on ${when(g.from_t)} → ${fmt(g.to, kpi)} on ${when(g.to_t)} (vt state's). Click: slice by ${g.facet}`)}">${esc(name)}${g.model ? ` · ${esc(g.model)}` : ''} <span class="num">${esc(fmt(g.from, kpi))} → ${esc(withUnit(g.to, kpi))}</span></button>`;
      };
      const more = list.slice(5);
      const omitted = mv.omitted ? `<span class="faint" data-testid="vtk-moving-omitted">${esc(mv.omitted)} more vt state did not list</span>` : '';
      host.innerHTML = `<span class="faint" title="${esc(`vt state's: the counted slice points that moved over the last ${mv.window_d} d, largest relative change first`)}">Moving slices · ${esc(mv.window_d)} d</span>${list.slice(0, 5).map(item).join('')}${more.length ? `<details class="vtk-mv-more"><summary>${more.length} more</summary>${more.map(item).join('')}</details>` : ''}${omitted}`;
    }
    kpi() { return K.byId(this.doc)[this.stack[0].id]; }
    /** The focused KPI's drawn points: its whole points, or every slice's for a sliced-only KPI (K.pointsOf). */
    points() { return K.pointsOf(this.doc, this.stack[0].id).points; }
    _q(path, params) {
      // a question to the bundle (getJson above), never a URL: the computing /kpi routes are retired (PEP 0011 §6)
      return `bundle:${path}:${encodeURIComponent(this.track)}?${new URLSearchParams(params || {}).toString()}`;
    }
    _later(entry) { if (entry.inflight && entry.promise && !entry._wired) { entry._wired = true; entry.promise.then(() => this.isConnected && this._refresh()); } return entry; }
    _refresh() { if (this.stack.length > 1) this._deep(); else { this._head(); this._break(); } }
    _redraw() { this._key = ''; this.show(this.track, this.stack, this.doc); }
    _formula(kpi, ids, latest) {
      // the latest point's run count is vt state's (latest.runs) when the bundle carries it; a point opened by hand
      // names its own source.run_ids, which are listed right under it
      const count = latest && num(latest.runs) ? latest.runs : ids ? ids.length : 0;
      if (!count) return `<span class="faint">${esc(kpi.formula || '')}</span>`;
      const n = `computed from ${count} run${count === 1 ? '' : 's'}`;
      if (!ids || !ids.length) return `${n} <span class="faint">· ${esc(kpi.formula || '')}</span>`;
      if (!K.hasAggregate(this.doc, kpi.id)) return `${n} <span class="faint">· ${esc(kpi.formula || '')} (as the producer emitted it: no aggregate to recompute)</span>`;
      const e = this._later(getJson(this._q('slice', { kpi: kpi.id, ids: ids.join(',') })));
      if (e.status === 422) return `${n} <span class="faint">· ${esc(kpi.formula || '')} (shown as the producer emitted it: no aggregate)</span>`;
      if (!e.data) return `${n} <span class="faint">· ${esc(kpi.formula || '')}</span>`;
      const w = e.data.whole || {}, parts = w.parts || {};
      const byId = K.byId(this.doc);
      let expr = '';
      if (parts.op === 'quotient') {
        const a = byId[parts.num_kpi], b = byId[parts.den_kpi];
        expr = `${parts.times !== 1 ? fmt(parts.times) + ' × ' : ''}${withUnit(parts.num, a)} / ${withUnit(parts.den, b)}`;
      } else if (parts.op === 'ratio' && parts.strata) {
        const s = Object.keys(parts.strata);
        expr = `mean of ${s.length} ${esc(parts.stratify_by)} ratio${s.length === 1 ? '' : 's'} (${s.map((k) => fmt(parts.strata[k], kpi)).join(', ')})`;
      } else if (parts.op === 'ratio') expr = `${fmt(parts.num)} / ${fmt(parts.den)}${parts.times !== 1 ? ' × ' + fmt(parts.times) : ''}`;
      return `${n}: ${esc(expr)} = <b>${esc(withUnit(w.kpi_value, kpi))}</b> <span class="faint">· ${esc(kpi.formula || '')}</span>`;
    }
    /** The series point vt state's latest names (parsed times, the KPI's headline_role), or null when latest is null. */
    _latestPoint() {
      const kpi = this.kpi(), lt = K.latestOf(this.doc, kpi.id);
      if (!lt) return null;
      const at = this.points().filter((p) => ms(p.t) === ms(lt.t) && countsFor(kpi, p));
      return at.find((p) => p.value === lt.value) || at[0] || null;
    }
    _head() {
      const kpi = this.kpi(), s = (this.doc.summary || {})[kpi.id] || {};
      // WHY state's latest (contract D 3): "latest <time>" is vt state's latest point, never the last point drawn, which
      // may be a null (a drill-down read "not measured · latest <that null's date>") or a point of another role
      const lt = K.latestOf(this.doc, kpi.id), last = this._latestPoint();
      const sliced = K.pointsOf(this.doc, kpi.id).sliced;
      const ref = s.reference;
      const refWord = kpi.reference && kpi.reference.is_bound === true ? 'ceiling (oracle)' : 'oracle';
      const by = s.slices ? Object.keys(s.slices) : [];
      const lines = K.linesOf(this.doc, kpi.id);
      // VT-076: a lines KPI with no whole value says how it is drawn; its table below keeps each line's latest and trend
      const value = !lt && lines ? `<span class="faint vtk-dd-lines">one line per ${esc(s.lines_by)}: ${lines.length} line${lines.length === 1 ? '' : 's'}, ${lines.filter((l) => l.latest).length} measured</span>`
        : !lt && sliced ? `<span class="unk-big">not measured as a whole</span> <span class="faint">· drawn by ${esc(by.length ? by.join(', ') : 'slice')}, one lane per value</span>` : `${tileValue(s, kpi)} ${deltaHtml(s, kpi)}`;
      this.querySelector('.vtk-dd-head').innerHTML = `<div class="vtk-dd-title"><h2>${esc(kpi.title || kpi.id)}</h2><span class="pg-tag">L${esc(kpi.level)}</span><span class="faint">${esc(better(kpi))} is better</span></div>
        <div class="vtk-dd-value"><span class="vtk-tv">${value}</span><span class="faint">${s.best ? 'best ' + esc(withUnit(s.best.value, kpi)) : ''}${ref ? ` · ${refWord} ` + esc(withUnit(ref.value, kpi)) : ''}${lt ? ' · latest ' + esc(kpi.unit_of_iteration === 'day' && VT.live ? VT.live.when(ms(lt.t), true) : when(lt.t)) + (lt.partial ? ' · today so far (its 7-day change is over finished days)' : '') : ''}</span></div>
        ${lines ? K.linesTable(this.doc, kpi) : ''}
        <p class="vtk-formula-line" data-testid="vtk-formula">${this._formula(kpi, last && last.source ? last.source.run_ids : null, lt)}</p>
        ${kpi.description ? `<p class="faint vtk-desc">${esc(kpi.description)}</p>` : ''}`;
    }
    _controls() {
      const kpi = this.kpi();
      // the facets /kpi/slice recomputes by, then those only the producer's own slices carry (grasping's bench_version:
      // its sealed header reading is a slice value, lane K2)
      // the facets vt state precomputed slices by (the track file's kpis[].slices), then those only the producer's own
      // slices carry
      const facets = Object.keys(K.slicesOf(this.doc, kpi.id) || {});
      for (const g of this._sliceSeries()) if (!facets.includes(g.facet)) facets.push(g.facet);
      const zoomed = this.progress.dataset.zoomed === 'true';
      // "Compare with…": this track's other KPIs, L0, then L1, then L2, by title; none picked by default
      const others = K.kpisOf(this.doc).filter((k) => k.id !== kpi.id)
        .sort((a, b) => levelOrder(a) - levelOrder(b) || String(a.title || a.id).localeCompare(String(b.title || b.id)));
      const cmp = this.panels()[1] || '';
      this.querySelector('.vtk-controls').innerHTML = `<span class="seg" role="group" aria-label="Time window">${PRESETS.map(([k, label]) => `<button class="${this.state.window === k ? 'on' : ''}" data-vtk="window" data-id="${k}" aria-pressed="${this.state.window === k}" data-testid="vtk-window-${k}">${label}</button>`).join('')}</span>
        <span class="seg" role="group" aria-label="x axis"><button class="${this.state.x === 'run' ? 'on' : ''}" data-vtk="x" data-id="run" aria-pressed="${this.state.x === 'run'}" data-testid="vtk-x-run">Run order</button><button class="${this.state.x === 'time' ? 'on' : ''}" data-vtk="x" data-id="time" aria-pressed="${this.state.x === 'time'}" data-testid="vtk-x-time">Time</button></span>
        ${facets.length ? `<label class="vtk-by">Slice by <select data-vtk="by" data-testid="vtk-by"><option value="">none</option>${facets.map((f) => `<option value="${esc(f)}"${this.state.by === f ? ' selected' : ''}>${esc(f)}</option>`).join('')}</select></label>` : ''}
        ${others.length ? `<label class="vtk-by">Compare with <select data-vtk="compare" data-testid="vtk-compare"><option value="">none</option>${others.map((k) => `<option value="${esc(k.id)}"${cmp === k.id ? ' selected' : ''}>${esc(k.title || k.id)}${typeof k.level === 'number' ? ` (L${esc(k.level)})` : ''}</option>`).join('')}</select></label>` : ''}
        <button class="btn small${zoomed ? '' : ' vtk-hide'}" data-vtk="reset" data-testid="vtk-reset">Reset zoom</button>
        <span class="faint vtk-hint">drag across the chart to zoom</span>`;
    }
    _legend() {
      const id = this.stack[0].id;
      // only what is drawn: the focused panel and the compared one
      const m = K.model(this.doc, this.panels(), { window: this.state.window, x: this.state.x, focus: id });
      const lanes = m.strip ? m.runLanes : m.lanes;
      const leg = (this.doc.catalog.marks || {}).legend || {};
      const sw = (shape, cls) => `<svg viewBox="0 0 14 14" width="14" height="14" aria-hidden="true">${markerSvg(shape, 7, 7.5, cls)}</svg>`;
      const line = (cls) => `<svg viewBox="0 0 18 14" width="18" height="14" aria-hidden="true"><line x1="0" x2="18" y1="7" y2="7" class="${cls}"/></svg>`;
      const focus = m.panels[0];
      const refWord = focus && focus.refAll.length ? focus.refWord : m.panels.some((p) => p.refAll.length) ? 'oracle' : null;
      // the roles drawn but never counted toward the headline (contract D 3): hollow grey, said in the legend
      const off = [...new Set(m.panels.flatMap((p) => p.uncounted))];
      // VT-076: each line once, by its slot (two lines KPIs whose slots name the same values share one entry); when two
      // panels give one slot different names, each panel's lines are listed under its title
      const withLines = m.panels.filter((p) => p.kpiLines && p.kpiLines.length);
      const slots = {};
      let clash = false;
      for (const p of withLines) for (const l of p.kpiLines) { if (slots[l.slot] != null && slots[l.slot] !== l.name) clash = true; if (slots[l.slot] == null) slots[l.slot] = l.name; }
      const unmeasured = new Set(focus && focus.kpiLines ? focus.kpiLines.filter((l) => !l.latest).map((l) => l.slot) : []);
      const lineItem = (slot, name, prefix) => `<span data-testid="vtk-legend-line" data-line="${slot}" data-value="${esc(name)}">${lineSwatch(slot)}${esc(prefix || '')}${esc(name)}${!prefix && unmeasured.has(slot) ? ' <span class="faint">not measured</span>' : ''}</span>`;
      const lineItems = clash ? withLines.flatMap((p) => p.kpiLines.map((l) => lineItem(l.slot, l.name, `${p.kpi.title || p.id}: `)))
        : Object.keys(slots).map(Number).sort((a, b) => a - b).map((slot) => lineItem(slot, slots[slot]));
      this.querySelector('.vtk-legend').innerHTML = lineItems.join('') + lanes.map((l, i) => `<span>${sw(SHAPES[i % 4], 'vtk-mk')}${esc(l)}</span>`).join('')
        + `<span>${sw('circle', 'vtk-mk')}${esc(leg.filled || 'measured')}</span><span>${sw('circle', 'vtk-mk hollow')}${esc(leg.hollow || 'estimate / stand-in')}</span><span>${sw('circle', 'vtk-mk latest')}latest</span>`
        + off.map((r) => `<span data-testid="vtk-legend-uncounted">${sw('circle', 'vtk-mk hollow uncounted')}not counted (${esc(r)})</span>`).join('')
        + `<span>${line('vtk-gate')}gate / target</span>`
        + (m.panels.some((p) => p.lines.length) ? `<span data-testid="vtk-legend-refline">${line('vtk-refline')}reference line</span>` : '')
        + (refWord ? `<span data-testid="vtk-legend-oracle">${line('vtk-ref')}${esc(refWord)}</span>` : '')
        + (m.strip ? `<span data-testid="vtk-legend-runs"><svg viewBox="0 0 22 14" width="22" height="14" aria-hidden="true"><rect x="2" y="4.5" width="5" height="5" class="vtk-run"/><rect x="13" y="4.5" width="5" height="5" class="vtk-run hollow"/></svg>runs under each chart, hollow: not counted</span>` : '');
    }
    /** The breakdown table: the KPI recomputed per facet value on the latest point's runs (/kpi/slice). */
    _break(pointIds, host) {
      host = host || this.querySelector('.vtk-break');
      const kpi = this.kpi(), by = this.state.by;
      if (!by) { host.innerHTML = ''; return; }
      // the producer's own slices of this facet (lane K2): the only breakdown for a facet the runs do not carry
      // (bench_version) or a KPI with no aggregate, and the selected value's series under the recomputed table
      const emitted = this._sliceSeries().filter((g) => g.facet === by && Object.keys(g.slice).length === 1);
      const chosen = this.state.byValue != null && this.state.byValue !== '' ? String(this.state.byValue) : null;
      const pick = chosen == null ? null : emitted.find((g) => String(g.value) === chosen);
      const series = pick ? `<h3 class="vtk-h3">${esc(by)} ${esc(pick.value)} <span class="faint">· as the producer emitted it, ${pick.points.length} point${pick.points.length === 1 ? '' : 's'} in this window</span></h3>
        <div class="vtk-scroll"><table class="vtk-tbl" data-testid="vtk-slice-series"><thead><tr><th>when</th><th>model</th><th>status</th><th class="r">${esc(kpi.title)}</th></tr></thead>
        <tbody>${pick.points.slice().reverse().map((p) => `<tr><td class="num">${esc(when(p.t))}</td><td>${(p.labels || {}).model ? entity('model', p.labels.model) : '<span class="faint">—</span>'}</td><td>${esc(p.status || '')}</td><td class="r num">${esc(withUnit(p.value, kpi))}</td></tr>`).join('')}</tbody></table></div>` : '';
      // WHY precomputed and never recomputed here: the browser computes no KPI value (P6); vt state writes the latest
      // point's slices into the track file (PEP 0011 §2.6, "Precomputed slices")
      const recompute = !!(K.slicesOf(this.doc, kpi.id) || {})[by];
      if (!recompute) {
        if (!emitted.length) { host.innerHTML = `<p class="pg-note">${esc(kpi.title)} has no aggregate: it can only be shown on the slices its producer emitted, and none is by ${esc(by)} in this window.</p>`; return; }
        host.innerHTML = `<h3 class="vtk-h3">${esc(kpi.title)} by ${esc(by)} <span class="faint">· ${emitted.length} value${emitted.length === 1 ? '' : 's'}, as the producer emitted them (latest in this window)</span></h3>
          <div class="vtk-scroll"><table class="vtk-tbl vtk-click" data-testid="vtk-breakdown"><thead><tr><th>${esc(by)}</th><th class="r">${esc(kpi.title)}</th><th>model</th><th class="r">points</th></tr></thead>
          <tbody>${emitted.map((g) => { const p = g.points[g.points.length - 1]; const on = chosen === String(g.value);
            return `<tr data-testid="vtk-breakdown-row" data-vtk="slice" data-facet="${esc(by)}" data-value="${esc(g.value)}" data-kpi-value="${esc(p.value)}"${on ? ' class="vtk-sel" data-selected="true"' : ''} tabindex="0"><td>${facetValue(by, g.value)}</td><td class="r num">${esc(withUnit(p.value, kpi))}</td><td>${(p.labels || {}).model ? entity('model', p.labels.model) : ''}</td><td class="r num">${g.points.length}</td></tr>`; }).join('')}</tbody></table></div>${series}`;
        return;
      }
      const pts = this.points(), last = pts[pts.length - 1];
      const latestIds = last && last.source ? last.source.run_ids || [] : [];
      if (pointIds && JSON.stringify(pointIds) !== JSON.stringify(latestIds)) {
        host.innerHTML = '<p class="pg-note">vt state precomputes the slices of the latest point only; this point\'s are not in the bundle.</p>' + series;
        return;
      }
      const ids = latestIds;
      const e = this._later(getJson(this._q('slice', { kpi: kpi.id, by })));
      if (e.status === 422) { host.innerHTML = `<p class="pg-note">${esc(kpi.title)} has no aggregate: it can only be shown on the slices its producer emitted.</p>` + series; return; }
      if (!e.data) { host.innerHTML = (e.error ? `<div class="banner">${esc(e.error)}</div>` : '<p class="faint">Slicing…</p>') + series; return; }
      // The oracle per slice value, when the producer emitted one for this facet (the catalog's primary model first).
      const refs = {};
      const primary = kpi.reference && kpi.reference.primary;
      (this.doc.series || []).filter((p) => p.kpi === kpi.id && isRef(p) && p.slice && p.slice[by] != null)
        .forEach((p) => { if (!primary || (p.labels || {}).model === primary || !(p.slice[by] in refs)) refs[p.slice[by]] = p.value; });
      const hasRef = Object.keys(refs).length > 0;
      const rows = e.data.rows || [];
      host.innerHTML = `<h3 class="vtk-h3">${esc(kpi.title)} by ${esc(by)} <span class="faint">· ${rows.length} value${rows.length === 1 ? '' : 's'}, from ${esc(e.data.basis)} of ${ids.length} run${ids.length === 1 ? '' : 's'}${pointIds ? '' : ' (the latest point)'}${chosen != null && !rows.some((r) => String(r.value) === chosen) ? ` · ${esc(chosen)} is not among them` : ''}</span></h3>
        <div class="vtk-scroll"><table class="vtk-tbl" data-testid="vtk-breakdown"><thead><tr><th>${esc(by)}</th><th class="r">${esc(kpi.title)}</th>${hasRef ? '<th class="r">oracle</th>' : ''}<th class="r">runs</th></tr></thead>
        <tbody>${rows.map((r) => `<tr data-testid="vtk-breakdown-row" data-value="${esc(r.value)}" data-kpi-value="${esc(r.kpi_value)}"${chosen === String(r.value) ? ' class="vtk-sel" data-selected="true"' : ''}><td>${facetValue(by, r.value)}</td><td class="r num">${esc(withUnit(r.kpi_value, kpi))}</td>${hasRef ? `<td class="r num">${refs[r.value] != null ? esc(withUnit(refs[r.value], kpi)) : '<span class="faint">—</span>'}</td>` : ''}<td class="r num">${esc(r.n_runs)}</td></tr>`).join('')}</tbody></table></div>${series}`;
    }
    /** Distribution: the histogram on the focused KPI's newest point that carries one (a producer's `hist`; real
     *  producers write it on each p50 point of a lines_by stat KPI). No point carries one: nothing is drawn. */
    _hist() {
      const host = this.querySelector('.vtk-dd-hist');
      const kpi = this.kpi();
      const p = (this.doc.series || []).filter((q) => q && q.kpi === kpi.id && !isRef(q) && histOf(q))
        .reduce((a, q) => (!a || (ms(q.t) || 0) >= (ms(a.t) || 0) ? q : a), null);
      host.innerHTML = p ? histBlock(p, kpi, 'Distribution of the newest reading that carries one') : '';
      this._ec('hist', p ? host.querySelector('[data-testid="vtk-hist"]') : null, p ? histOption(p.hist, kpi, theme(this)) : null);
    }
    /** Breakdown: the KPIs under the focused one (catalog `parent`) in its unit, beside it at the readings they share
     *  with it (whole points at the same instant), one group of bars per reading.
     *  WHY side by side and never stacked: the page cannot know the children are disjoint parts of the parent (P6). */
    _kids() {
      const host = this.querySelector('.vtk-dd-kids');
      const kpi = this.kpi(), cut = this._cut();
      const unitOf = (k) => (k.unit == null ? '' : String(k.unit));
      // a KPI's counted whole values by parsed instant (the first one at an instant: one producer run writes one)
      const at = (k) => {
        const o = new Map();
        for (const p of this.doc.series || []) if (p && p.kpi === k.id && whole(p) && !isRef(p) && num(p.value) && countsFor(k, p) && !o.has(ms(p.t))) o.set(ms(p.t), p.value);
        return o;
      };
      const mine = at(kpi);
      const times = [...mine.keys()].filter((t) => t != null && t >= cut).sort((a, b) => a - b);
      const kids = K.kpisOf(this.doc).filter((k) => k.parent === kpi.id && k.id !== kpi.id && unitOf(k) === unitOf(kpi))
        .map((k) => ({ k, at: at(k) })).filter((c) => times.some((t) => c.at.has(t)));
      const shared = times.filter((t) => kids.some((c) => c.at.has(t))).slice(-KIDS_MAX);
      if (!kids.length || !shared.length) { host.innerHTML = ''; this._ec('kids', null); return; }
      const th = theme(this);
      const all = [{ k: kpi, at: mine }].concat(kids);
      const unit = unitOf(kpi);
      host.innerHTML = `<h3 class="vtk-h3">${esc(kpi.title || kpi.id)} beside the KPIs under it <span class="faint">· ${kids.length} KPI${kids.length === 1 ? '' : 's'}${unit ? ` in ${esc(unit)}` : ''}, at the last ${shared.length} reading${shared.length === 1 ? '' : 's'} they share in this window; side by side, never stacked: the page cannot know they add up</span></h3>
        <div class="vtk-ec vtk-ec-kids" data-testid="vtk-breakdown-chart"></div>`;
      this._ec('kids', host.querySelector('[data-testid="vtk-breakdown-chart"]'), {
        animation: false, textStyle: { fontFamily: th.font }, color: th.series,
        grid: { left: 52, right: 14, top: 34, bottom: 28 },
        legend: { top: 0, left: 0, itemWidth: 12, itemHeight: 10, textStyle: { color: th.ink2, fontSize: 11 } },
        tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, valueFormatter: (v) => (num(v) ? withUnit(v, kpi) : 'not measured') },
        xAxis: { type: 'category', data: shared.map((t) => when(t)), axisTick: { show: false }, axisLine: { lineStyle: { color: th.line } },
          axisLabel: { color: th.ink3, fontSize: 11, hideOverlap: true } },
        yAxis: { type: 'value', splitLine: { lineStyle: { color: th.line } }, axisLabel: { color: th.ink3, fontSize: 11, formatter: (v) => fmt(v, kpi) } },
        series: all.map((c) => ({ id: `kid-${c.k.id}`, name: c.k.title || c.k.id, type: 'bar', barGap: '8%', barMaxWidth: 26,
          data: shared.map((t) => (c.at.has(t) ? c.at.get(t) : null)) })),
      });
    }
    /** Agent time vs the KPI: for a KPI read once a day (catalog unit_of_iteration "day"), vt state's worked_daily
     *  (seconds of agent work per local calendar day, the track file's last 7 days) as bars, the KPI's newest counted
     *  point of each UTC day as a line on its own axis. A day with no point is a gap, never 0.
     *  WHY (Zach, Oct 27): "those graphs that showed like agent usage over the week etc... vs times when were blocked". */
    _usage() {
      const host = this.querySelector('.vtk-dd-usage');
      const kpi = this.kpi();
      // the KPI's own entry, else its catalog's (assemble keeps the first folder's top-level fields on doc.catalog)
      const per = kpi.unit_of_iteration || (this.doc.catalog || {}).unit_of_iteration;
      let days = null;
      try {
        const d = VT.B && typeof VT.trackDoc === 'function' ? VT.trackDoc(this.track) : null;
        days = d && Array.isArray(d.worked_daily) ? d.worked_daily.filter((r) => r && localDay(r.date)) : null;
      } catch (e) { days = null; }
      if (per !== 'day' || !days || !days.length) { host.innerHTML = ''; this._ec('usage', null); return; }
      const newest = {};
      for (const p of this.doc.series || []) {
        if (!p || p.kpi !== kpi.id || !whole(p) || isRef(p) || !countsFor(kpi, p)) continue;
        const d = utcDay(p.t);
        if (d && (!newest[d] || ms(p.t) >= ms(newest[d].t))) newest[d] = p;
      }
      const hours = days.map((r) => (num(r.s) ? r.s / 3600 : null));
      const vals = days.map((r) => (newest[r.date] && num(newest[r.date].value) ? newest[r.date].value : null));
      const th = theme(this);
      host.innerHTML = `<h3 class="vtk-h3">Agent time vs ${esc(kpi.title || kpi.id)} <span class="faint">· the last ${days.length} day${days.length === 1 ? '' : 's'}</span></h3>
        <div class="vtk-ec vtk-ec-usage" data-testid="vtk-usage"></div>
        <p class="faint vtk-cap" data-testid="vtk-usage-caption">Agent hours are vt state's worked_daily, by local calendar day; ${esc(kpi.title || kpi.id)} is its newest counted point on each UTC day. A day with no point is a gap, never 0.</p>`;
      this._ec('usage', host.querySelector('[data-testid="vtk-usage"]'), {
        animation: false, textStyle: { fontFamily: th.font }, color: [th.ink3, th.accent],
        // the legend on its own line above the axis names (they overprinted at 34 px)
        grid: { left: 44, right: 52, top: 50, bottom: 28 },
        legend: { top: 0, left: 0, itemWidth: 12, itemHeight: 10, textStyle: { color: th.ink2, fontSize: 11 } },
        tooltip: { trigger: 'axis', formatter: (list) => list.map((q) => `${esc(q.seriesName)}: ${num(q.value) ? esc(q.seriesIndex === 0 ? `${fmt(q.value)} h` : withUnit(q.value, kpi)) : 'not measured'}`).join('<br>') },
        xAxis: { type: 'category', data: days.map((r) => day(localDay(r.date))), axisTick: { show: false }, axisLine: { lineStyle: { color: th.line } },
          axisLabel: { color: th.ink3, fontSize: 11 } },
        yAxis: [
          { type: 'value', name: 'agent h', nameTextStyle: { color: th.ink3, fontSize: 11 }, splitLine: { lineStyle: { color: th.line } }, axisLabel: { color: th.ink3, fontSize: 11 } },
          { type: 'value', name: kpi.unit || '', scale: true, position: 'right', nameTextStyle: { color: th.ink3, fontSize: 11 }, splitLine: { show: false },
            axisLabel: { color: th.ink3, fontSize: 11, formatter: (v) => fmt(v, kpi) } },
        ],
        series: [
          { id: 'usage-hours', type: 'bar', name: "agent hours (vt state's, not a KPI)", data: hours, barMaxWidth: 28 },
          { id: 'usage-kpi', type: 'line', name: kpi.title || kpi.id, yAxisIndex: 1, data: vals, connectNulls: false, symbol: 'circle', symbolSize: 6, lineStyle: { width: 2 } },
        ],
      });
    }
    /** The runs behind the latest reading: vt state's latest point's source.run_ids, as the runs file has them, in the
     *  clickable run table (a row opens the run, then its items); RUNS_MAX rows, then how many more. */
    _latestRuns() {
      const host = this.querySelector('.vtk-dd-runs');
      const kpi = this.kpi(), last = this._latestPoint();
      const ids = last && last.source && Array.isArray(last.source.run_ids) ? last.source.run_ids.map(String) : [];
      // WHY nothing for a Tests KPI: its point is computed over the test history window, not over runs (_pointView)
      if (kpi.group === 'Tests' || !ids.length || !(this.doc.runs || []).length) { host.innerHTML = ''; return; }
      const e = getJson(this._q('runs', { ids: ids.join(',') }));
      const found = e.data ? e.data.runs || [] : [];
      if (!found.length) { host.innerHTML = ''; return; }
      const shown = found.slice(0, RUNS_MAX);
      host.innerHTML = `<h3 class="vtk-h3">Runs behind the latest reading <span class="faint">· ${esc(when(last.t))}: ${found.length} of its ${ids.length} source.run_ids, as the runs file has them</span></h3>
        ${this._runTable({ data: { runs: shown, total: shown.length } }, '')}${found.length > shown.length ? `<p class="faint" data-testid="vtk-latest-runs-more">${found.length - shown.length} more</p>` : ''}`;
    }
    /** The track file's level-2 KPIs (contract D 4), listed under the focused chart: one click focuses one. */
    _level2() {
      const host = this.querySelector('.vtk-dd-l2');
      // WHY only the focused KPI's own when the catalogs say which KPI sits under which (`parent`; Zach, Oct 27: "the
      // drill in should really focus on just that one"): ClaudeParty's drill-down listed all 92 of the track's level-2
      // KPIs under its blocked minutes. Without parents (an older catalog) the level-2 list stays as it was (V-04).
      const kpis = K.kpisOf(this.doc), focus = this.kpi();
      if (kpis.some((k) => typeof k.parent === 'string' && k.parent)) {
        // a level-2 KPI that names no parent sits under the track's headline (V-04: it stays one click from there)
        const t = VT.findTrack ? VT.findTrack(this.track) : null;
        const head = t && t.headline && !t.headline.track ? t.headline.kpi : (K.headline(this.doc).l0[0] || {}).id;
        const kids = kpis.filter((k) => k.parent === focus.id || (focus.id === head && !k.parent && typeof k.level === 'number' && k.level >= 2));
        host.innerHTML = kids.length ? `<h3 class="vtk-h3">Under ${esc(focus.title || focus.id)} <span class="faint">· the ${kids.length} KPI${kids.length === 1 ? '' : 's'} its producer reports below it; click one to chart it</span></h3><div class="vtk-l2list" data-testid="vtk-kids">${kids.map((k) => l2Button(this.doc, k, true)).join('')}</div>` : '';
        return;
      }
      const h = K.headline(this.doc);
      host.innerHTML = h.l2.length ? `<h3 class="vtk-h3">Level 2 <span class="faint">· ${h.l2.length} KPI${h.l2.length === 1 ? '' : 's'} the producer reports below the headline; click one to chart it</span></h3><div class="vtk-l2list">${h.l2.map((k) => l2Button(this.doc, k, true)).join('')}</div>` : '';
    }
    _table() {
      const host = this.querySelector('.vtk-table');
      // WHY "not measured" for a point that names no run (round 3, kinsim; P6): every rungs_green row read "runs 0"
      // because its points carry no run_ids; absent is not zero. A list's length is shown as the producer gave it.
      const runsCell = (p) => { const ids = (p.source || {}).run_ids; return Array.isArray(ids) && ids.length ? esc(ids.length) : '<span class="unk">not measured</span>'; };
      const byId = K.byId(this.doc);
      const open = host.querySelector('details') && host.querySelector('details').open;
      const focus = this.kpi();
      const drawnPts = K.pointsOf(this.doc, focus.id);
      if (drawnPts.sliced) {
        // a sliced-only KPI: one row per producer point, its slice beside it (nothing summed)
        const rows = drawnPts.points.slice().sort((a, b) => (ms(b.t) || 0) - (ms(a.t) || 0));
        host.innerHTML = `<details class="pg-detail"${open ? ' open' : ''}><summary>Table view: every point (${rows.length})</summary><div class="vtk-scroll"><table class="vtk-tbl"><thead><tr><th>when</th><th>slice</th><th>status</th><th class="r">${esc(focus.title || focus.id)}</th><th class="r">runs</th></tr></thead><tbody>
          ${rows.map((p) => `<tr><td class="num">${esc(when(p.t))}</td><td>${esc(sliceName(p.slice))}</td><td>${esc(p.status || '')}</td><td class="r num">${esc(withUnit(p.value, focus))}</td><td class="r num">${runsCell(p)}</td></tr>`).join('')}</tbody></table></div></details>`;
        return;
      }
      // a column per KPI drawn (the focused one, and the compared one): never the track's other KPIs
      const ids = this.panels();
      const rows = K.tableRows(this.doc, ids);
      const cell = (p, id) => (!p ? '<span class="faint">—</span>' : num(p.value) ? esc(fmt(p.value, byId[id])) : '<span class="unk">not measured</span>');
      host.innerHTML = `<details class="pg-detail"${open ? ' open' : ''}><summary>Table view: every point (${rows.length})</summary><div class="vtk-scroll"><table class="vtk-tbl"><thead><tr><th>when</th><th>lane</th><th>status</th>${ids.map((id) => `<th class="r">${esc((byId[id] || {}).title || id)}</th>`).join('')}<th class="r">runs</th><th>event</th></tr></thead><tbody>
        ${rows.map((row) => { const p = row[ids[0]] || ids.map((id) => row[id]).find(Boolean) || {}; const lab = p.labels || {};
          return `<tr><td class="num">${esc(when(p.t))}</td><td>${esc(lab.lane || '')}</td><td>${esc(p.status || '')}${lab.tier ? ' · ' + esc(lab.tier) : ''}${lab.role ? ' · ' + esc(lab.role) : ''}</td>${ids.map((id) => `<td class="r num">${cell(row[id], id)}</td>`).join('')}<td class="r num">${runsCell(p)}</td><td>${esc(lab.event || '')}</td></tr>`; }).join('')}</tbody></table></div></details>`;
    }
    // ---------------------------------------------------------------- the deeper levels
    _deep() {
      const host = this.querySelector('.vtk-dd-deep');
      const seg = this.stack[this.stack.length - 1];
      if (seg.type === 'point') host.innerHTML = this._pointView(seg.id);
      else if (seg.type === 'runs') host.innerHTML = this._runsView(seg.id);
      else if (seg.type === 'run') host.innerHTML = this._runView(seg.id);
      else if (seg.type === 'item') host.innerHTML = this._itemView(this.stack[this.stack.length - 2].id, seg.id);
      else host.innerHTML = `<div class="banner">Unknown drill level "${esc(seg.type)}".</div>`;
      // a point with a histogram (`hist`, its own or a sibling's at the same time) draws it under its card
      const p = seg.type === 'point' ? this._pointOf(seg.id) : null;
      const shown = histPoint(this.doc, p);
      const hh = shown ? host.querySelector('[data-testid="vtk-hist"]') : null;
      this._ec('phist', hh, hh ? histOption(shown.hist, K.byId(this.doc)[p.kpi] || { id: p.kpi, title: p.kpi }, theme(this)) : null);
      if (seg.type === 'point' && this.state.by) this._break(this._pointOf(seg.id) ? this._pointOf(seg.id).source.run_ids : [], host.querySelector('.vtk-break'));
    }
    _pointOf(id) {
      const at = String(id).indexOf('@');
      const kpi = at < 0 ? this.stack[0].id : id.slice(0, at);
      let t = at < 0 ? id : id.slice(at + 1), slice = null;
      const bar = t.indexOf('|');
      if (bar >= 0) { slice = t.slice(bar + 1); t = t.slice(0, bar); }
      // "kpi@t|<slice>": a sliced point (a sliced-only KPI's lanes share their times)
      return (this.doc.series || []).find((p) => p.kpi === kpi && p.t === t && !isRef(p) && (slice == null ? whole(p) : !whole(p) && sliceName(p.slice) === slice)) || null;
    }
    _pointView(id) {
      const p = this._pointOf(id);
      if (!p) return `<div class="banner">No point ${esc(id)} in the series any more.</div>`;
      const kpi = K.byId(this.doc)[p.kpi] || { id: p.kpi, title: p.kpi };
      const lab = p.labels || {}, src = p.source || {};
      const ids = src.run_ids || [];
      const kv = [
        ['value', `<b>${esc(withUnit(p.value, kpi))}</b>`], ['CI', p.ci ? esc(p.ci.map((v) => fmt(v, kpi)).join(' – ')) : '<span class="faint">none reported</span>'],
        ['n', p.n != null ? esc(p.n) : '<span class="faint">unknown</span>'], ['status', `${esc(p.status || 'unknown')}${HOLLOW_STATUS.has(p.status) ? ' <span class="faint">(a hollow mark)</span>' : ''}`],
        ['when', esc(when(p.t))], ['commit', src.code_sha ? `<code>${esc(src.code_sha)}</code>${src.branch ? ' · ' + esc(src.branch) : ''}` : '<span class="faint">unknown</span>'],
        ['model', lab.model ? entity('model', lab.model) + (lab.role ? ` <span class="faint">· ${esc(lab.role)}</span>` : '') : '<span class="faint">none</span>'],
        ['lane', esc(lab.lane || 'none')], ['tier', esc(lab.tier || 'none')], ['bench', esc(src.bench_version || 'none')], ['event', lab.event ? esc(lab.event) : '<span class="faint">none</span>'],
      ].concat(whole(p) ? [] : [['slice', esc(sliceName(p.slice))]])
        .concat(countsFor(kpi, p) ? [] : [['counted', `<span class="faint">no: its role is ${esc(lab.role || 'none')}, the headline counts ${esc(kpi.headline_role)} only</span>`]])
        .map(([k, v]) => `<span class="faint">${k}</span><span>${v}</span>`).join('');
      const head = `<div class="vtk-card" data-testid="vtk-point"><div class="vtk-dd-title"><h2>${esc(kpi.title || kpi.id)} · ${esc(when(p.t))}</h2></div>
        <div class="pg-kvl vtk-kv">${kv}</div><p class="vtk-formula-line">${this._formula(kpi, ids)}</p></div>${histPoint(this.doc, p) ? histBlock(histPoint(this.doc, p), kpi, 'Its distribution') : ''}`;
      if (kpi.group === 'Tests') {
        // WHY not runs (round 5): a Tests point is computed over the test history window, not over runs this page lists
        // (the spec runs stay out of the KPI refs, so the Results tab stays clean); it names that window's newest commit
        // and opens the History view, where every cell behind it is
        const track = (this.doc && this.doc.track) || '';
        return `${head}<h3 class="vtk-h3">The window behind this point <span class="faint">· the test history, not a run list</span></h3>
          <div class="vtk-card vtk-window" data-testid="vtk-point-window"><p>Computed over the release branch's newest first-parent commits, up to
          ${src.code_sha ? `<code data-testid="vtk-point-sha" title="${esc(src.code_sha)}">${esc(String(src.code_sha).slice(0, 7))}</code>` : '<span class="faint">a commit the point does not name</span>'}${kpi.formula ? ` · <span class="faint">${esc(kpi.formula)}</span>` : ''}.</p>
          <p><a href="#/track/${encodeURIComponent(track)}?tab=spec&view=history" data-testid="vtk-point-history">Open the Spec tab's History view</a> <span class="faint">· every test at every commit in that window</span></p></div>`;
      }
      const runs = ids.length ? this._later(getJson(this._q('runs', { ids: ids.join(',') }))) : null;
      const table = ids.length ? this._runTable(runs, 'Reading its runs…') : '<p class="faint">This point names no runs.</p>';
      return `${head}
        <h3 class="vtk-h3">Runs behind this point <span class="faint">· exactly its source.run_ids (${ids.length})</span></h3>${table}<div class="vtk-break"></div>`;
    }
    /** A /kpi/runs answer as the clickable run table (a row opens the run and its items). */
    _runTable(runs, reading) {
      if (!runs.data) return runs.error ? `<div class="banner">${esc(runs.error)}</div>` : `<p class="faint">${esc(reading)}</p>`;
      const list = runs.data.runs || [];
      const facetKeys = [...new Set(list.flatMap((r) => Object.keys(r.facets || {})))].slice(0, 4);
      const metricKeys = [...new Set(list.flatMap((r) => Object.keys(r.metrics || {})))].slice(0, 4);
      return `<div class="vtk-scroll"><table class="vtk-tbl vtk-click" data-testid="vtk-runs"><thead><tr><th>run</th><th>when</th>${facetKeys.map((f) => `<th>${esc(f)}</th>`).join('')}${metricKeys.map((k) => `<th class="r">${esc(k)}</th>`).join('')}<th class="r">items</th></tr></thead><tbody>
        ${list.map((r) => `<tr data-vtk="run" data-id="${esc(r.run_id)}" data-testid="vtk-run-row" data-run-id="${esc(r.run_id)}" tabindex="0"><td><button class="vtk-link" data-vtk="run" data-id="${esc(r.run_id)}" title="${esc(r.run_id)}">${esc(r.run_id)}</button></td><td class="num">${esc(when(r.t))}</td>${facetKeys.map((f) => `<td>${facetValue(f, (r.facets || {})[f])}</td>`).join('')}${metricKeys.map((k) => `<td class="r num">${esc(num((r.metrics || {})[k]) ? fmt(r.metrics[k]) : (r.metrics || {})[k] == null ? '—' : r.metrics[k])}</td>`).join('')}<td class="r num">${esc(r.items && r.items.n != null ? r.items.n : '—')}</td></tr>`).join('')}</tbody></table></div>
        ${runs.data.total > list.length ? `<p class="faint">${list.length} of ${esc(runs.data.total)} runs shown.</p>` : ''}`;
    }
    /** Runs picked on the strip (lane K2): "a,b" by id, or "from~to" (a brush) by time, both ends included. */
    _runsView(id) {
      const range = String(id).split('~');
      const query = range.length === 2 ? { from: range[0], to: range[1] } : { ids: id };
      const runs = this._later(getJson(this._q('runs', query)));
      const n = runs.data ? runs.data.total : range.length === 2 ? null : String(id).split(',').length;
      const what = range.length === 2 ? `from ${when(range[0])} to ${when(range[1])}` : n === 1 ? 'the run you picked' : 'the runs you picked';
      return `<div class="vtk-card" data-testid="vtk-runs-picked"><div class="vtk-dd-title"><h2>${n == null ? 'Runs' : `${esc(n)} run${n === 1 ? '' : 's'}`}</h2><span class="faint">${esc(what)}, on the run strip</span></div></div>
        <h3 class="vtk-h3">Runs <span class="faint">· open one for its items</span></h3>${this._runTable(runs, 'Reading the runs…')}`;
    }
    _runView(runId) {
      const e = this._later(getJson(this._q('runs', { ids: runId })));
      const run = e.data && (e.data.runs || [])[0];
      if (!run) return e.error ? `<div class="banner">${esc(e.error)}</div>` : e.data ? `<div class="banner">No run ${esc(runId)}.</div>` : '<p class="faint">Reading the run…</p>';
      const facets = Object.entries(run.facets || {}).map(([k, v]) => `<span class="faint">${esc(k)}</span><span>${facetValue(k, v)}</span>`).join('');
      const metrics = Object.entries(run.metrics || {}).map(([k, v]) => `<span class="faint">${esc(k)}</span><span class="num">${esc(num(v) ? fmt(v) : v == null ? '—' : v)}</span>`).join('');
      const items = this._later(getJson(this._q('items', { run: runId, limit: 200 })));
      let list;
      if (!run.items || !run.items.available) list = '<p class="faint">The producer records no items for this run.</p>';
      else if (!items.data) list = items.error ? `<div class="banner">${esc(items.error)}</div>` : '<p class="faint">Reading its items…</p>';
      else {
        const rows = items.data.items || [];
        const fk = [...new Set(rows.flatMap((i) => Object.keys(i.facets || {})))].slice(0, 3);
        list = `<div class="vtk-scroll"><table class="vtk-tbl vtk-click vtk-items" data-testid="vtk-items"><thead><tr><th><span class="vtk-sr">image</span></th><th>item</th><th>result</th><th class="r">compute</th>${fk.map((f) => `<th>${esc(f)}</th>`).join('')}<th>failure</th></tr></thead><tbody>
          ${rows.map((i) => `<tr data-vtk="item" data-id="${esc(i.item_id)}" data-testid="vtk-item-row" tabindex="0"><td class="vtk-tcell">${i.media && i.media.length ? thumbsHtml(i.media.slice(0, 1)) : ''}</td><td><button class="vtk-link" data-vtk="item" data-id="${esc(i.item_id)}">${esc(i.item_id)}</button></td>
            <td>${i.success === true ? '<span class="vtk-ok">✓ success</span>' : i.success === false ? '<span class="vtk-bad">✗ fail</span>' : '<span class="faint">—</span>'}</td><td class="r num">${i.compute_s != null ? esc(fmt(i.compute_s)) + ' s' : '<span class="faint">—</span>'}</td>
            ${fk.map((f) => `<td>${facetValue(f, (i.facets || {})[f])}</td>`).join('')}<td>${esc(i.failure_mode || '')}</td></tr>`).join('')}</tbody></table></div>
          ${items.data.total > rows.length ? `<p class="faint">${rows.length} of ${items.data.total} items shown.</p>` : ''}`;
      }
      // The Evidence Card's blocks (evidence.js; docs/VIEWS.md, "Side peek"): distribution, failure Pareto, worst cases
      // and the raw row, read from this run's item rows; the run's own head above is its headline
      const firstImage = (i) => { const m = (i.media || []).find((x) => x && x.url && (x.kind === 'image' || /\.(png|jpe?g|webp|gif)$/i.test(x.url))); return m ? `<img class="ev-thumb" src="${esc(m.url)}" alt="" loading="lazy" decoding="async">` : ''; };
      const evidence = VT.ui && VT.ui.evidenceBlocks && run.items && run.items.available
        ? `<h3 class="vtk-h3">Evidence <span class="faint">· from this run's rows</span></h3>${VT.ui.evidenceBlocks({ items: items.data ? items.data.items || [] : items.error ? [] : null, run: Object.assign({}, run, { media: undefined }), thumb: firstImage })}` : '';
      return `<div class="vtk-card" data-testid="vtk-run"><div class="vtk-dd-title"><h2 title="${esc(run.run_id)}">${esc(run.run_id)}</h2>${run.link ? `<a class="openag" href="${esc(run.link)}" target="_blank" rel="noopener">open in the producer's viewer</a>` : ''}</div>
        <div class="vtk-kvs"><div class="pg-kvl vtk-kv"><span class="faint">when</span><span>${esc(when(run.t))}</span>${facets}</div><div class="pg-kvl vtk-kv">${metrics}</div></div>${thumbsHtml(run.media)}</div>
        ${evidence}<h3 class="vtk-h3">Items <span class="faint">· ${items.data ? esc(items.data.total) : '…'}</span></h3>${list}`;
    }
    _itemView(runId, itemId) {
      const items = this._later(getJson(this._q('items', { run: runId, limit: 200 })));
      if (!items.data) return items.error ? `<div class="banner">${esc(items.error)}</div>` : '<p class="faint">Reading the item…</p>';
      const i = (items.data.items || []).find((x) => String(x.item_id) === String(itemId));
      if (!i) return `<div class="banner">No item ${esc(itemId)} in run ${esc(runId)}.</div>`;
      const facets = Object.entries(i.facets || {}).map(([k, v]) => `<span class="faint">${esc(k)}</span><span>${facetValue(k, v)}</span>`).join('');
      return `<div class="vtk-card" data-testid="vtk-item"><div class="vtk-dd-title"><h2>item ${esc(i.item_id)} <span class="faint">· ${esc(runId)}</span></h2>${i.link ? `<a class="openag" href="${esc(i.link)}" target="_blank" rel="noopener" data-testid="vtk-item-link">open in the producer's viewer</a>` : ''}</div>
        <div class="pg-kvl vtk-kv"><span class="faint">result</span><span>${i.success === true ? '<span class="vtk-ok">✓ success</span>' : i.success === false ? '<span class="vtk-bad">✗ fail</span>' : '<span class="faint">not recorded</span>'}</span>
        <span class="faint">compute</span><span>${i.compute_s != null ? esc(fmt(i.compute_s)) + ' s' : '<span class="faint">not recorded</span>'}</span>${facets}
        <span class="faint">failure</span><span>${esc(i.failure_mode || 'none')}</span></div>
        <div class="vtk-big">${thumbsHtml(i.media)}</div>
        <details class="pg-detail"><summary>The producer's own fields</summary><pre class="pg-pre vtk-raw">${esc(JSON.stringify(i.raw, null, 1))}</pre></details></div>`;
    }
    _onClick(ev) {
      const b = ev.target.closest('[data-vtk]');
      if (!b || !this.contains(b) || b.tagName === 'SELECT') return;
      const kind = b.dataset.vtk;
      if (kind === 'window' || kind === 'x') {
        this.state[kind] = b.dataset.id;
        this._redraw();
      } else if (kind === 'slice') {
        // a moving slice or an emitted row: slice by its facet, that value picked (a second click on it clears)
        const same = this.state.by === b.dataset.facet && String(this.state.byValue) === b.dataset.value;
        this.state.by = b.dataset.facet; this.state.byValue = same ? '' : b.dataset.value;
        this._redraw();
      } else if (kind === 'focus') {
        // another KPI of this track (a level-2 row): the peek opens at it, as a click on its tile would
        ev.stopPropagation();
        if (VT.peek) VT.peek.open([{ type: 'kpi', id: b.dataset.id }]);
      } else if (kind === 'reset') this.progress.resetZoom();
      else if (kind === 'run' || kind === 'item') {
        if (ev.target.closest('a[href]')) return;      // a thumbnail opens its file (or lane M's lightbox)
        ev.stopPropagation();
        VT.peek.push({ type: kind, id: b.dataset.id });
      }
    }
  }
  if (!customElements.get('vt-kpi-drilldown')) customElements.define('vt-kpi-drilldown', VtKpiDrilldown);
  K.drilldowns = {};

  // ================================================================== the peek view: Track › KPI › point › run › item
  if (VT.peek) {
    VT.peek.register('kpi', {
      available: (stack, ctx) => ctx.route && ctx.route.name === 'track' && !!ctx.route.id,
      crumbs(stack, ctx) {
        const trackId = ctx.route.id;
        const t = VT.findTrack ? VT.findTrack(trackId) : null;
        const e = K.load(trackId);
        const byId = e.data ? K.byId(e.data) : {};
        return [(t && t.title) || trackId].concat(stack.map((s) => {
          if (s.type === 'kpi') return (byId[s.id] && byId[s.id].title) || s.id;
          if (s.type === 'point') {
            const at = s.id.indexOf('@'), rest = at < 0 ? s.id : s.id.slice(at + 1), bar = rest.indexOf('|');
            return bar < 0 ? when(rest) : `${when(rest.slice(0, bar))} · ${rest.slice(bar + 1)}`;
          }
          if (s.type === 'runs') {
            const range = s.id.split('~');
            if (range.length === 2) return `runs ${when(range[0])} – ${when(range[1])}`;
            const n = s.id.split(',').length;
            return n === 1 ? `run ${s.id}` : `${n} runs`;
          }
          if (s.type === 'run') return `run ${s.id}`;
          if (s.type === 'item') return `item ${s.id}`;
          return s.id;
        }));
      },
      mount(body, stack, ctx) {
        const trackId = ctx.route.id;
        let el = K.drilldowns[trackId];
        if (!el) { el = K.drilldowns[trackId] = document.createElement('vt-kpi-drilldown'); el.dataset.testid = 'vtk-drilldown'; }
        if (el.parentNode !== body) body.replaceChildren(el);
        const e = K.load(trackId);
        el.show(trackId, stack, e.data || null);
      },
    });
  }
  VT.actions = VT.actions || {};
  VT.actions.kpiopen = (el) => { VT.peek.open([{ type: 'kpi', id: el.dataset.id }], false); return false; };
})();
