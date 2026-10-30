/* Vibe Tracks · a track's iterations: the score chart and the Iterations tab (docs/peps/0019 §6, 2026-10-29).

   Zach, 2026-10-29: "So first tab is overview. And the first thing I want to see on the overview is these graphs that
   basically show me how this track is progressing", "We can switch what thoose top graphs are. ONe oculd be like % of
   spec that is passing. One could be its score on a weighted sum of some of the Kpi objectives" and "I guess I don't
   really care about activity... what I care about is iterations. and evaluation". The chart is Evo's (his reference
   image): one point per candidate, x its place in the search (a generation; parallel variants of one generation stack
   at the same x), y the shall % or the ruler's objective, kept filled green, discarded grey, failed hollow red, and the
   best so far as an orange step line.

   DATA (vt state's, PEP 0019 §5; nothing here scores, ranks or decides a verdict)
     tracks/<id>.json iterations   {items[] in time order: id G<gen>-<variant>, gen, variant, key, parent, t, commits,
                                   source, branch?, title?, by?, score {shall_pct, shall_passing, shall_total, objective,
                                   kpis, failing?}, verdict kept|discarded|failed, why, best_so_far}, best_so_far[] (the
                                   step line: {id, t, value, holder, shall_pct}), ruler {objective {kind, title, unit,
                                   direction, terms}, shall, should, hash, frozen_at}}; absent when the track has none
     tracks/<id>.json spec_score   the shall counts for the one-line answer beside the chart
     tracks/<id>.json kpis         a KPI's title and unit, for an objective that is one KPI (the ruler names no unit)

   PARTS
     VT.ui.scoreChart(props)   the chart, a pure part: HTML points over an SVG of percentages (preserveAspectRatio
                               none, strokes non-scaling), so it draws at any width with no measuring and a re-render
                               draws the same box (no layout shift on a live push). Points are buttons with one Tab stop
                               (arrows move along them); hover or focus shows the tooltip, a click opens the iteration.
     VT.iterations.overview    the Overview's lead section: the chart, the metric switch, the one-line answer.
     the Iterations tab        track.js's slot (VT.trackTabs): the chart, larger, the ruler in one line, filter chips by
                               verdict, and data-ui's table over the candidates, newest first, whose row opens data-ui's
                               side peek (docked or over the list, its edge dragged and the width remembered: data-ui
                               CONTRACT §11, §13) with the score per KPI term, the failing shalls named and the commits.

   The metric picked is remembered per track, per viewer (localStorage, a convenience). */
(function (root) {
  'use strict';
  const VT = (root.VT = root.VT || {});
  const IT = (VT.iterations = VT.iterations || {});
  const VERDICT = { kept: 'Kept', discarded: 'Discarded', failed: 'Failed' };
  const FILTERS = [['all', 'All'], ['kept', 'Kept'], ['discarded', 'Discarded'], ['failed', 'Failed']];
  const num = (v) => typeof v === 'number' && isFinite(v);
  // a sha as written when it is already short (12 or fewer), else its first 7, as git shows one
  const short = (sha) => { const t = String(sha || ''); return t.length > 12 ? t.slice(0, 7) : t; };

  /** A number as the chart and the answer say it: integers above 100, else at most two decimals, trailing zeros off. */
  function fmt(v) {
    if (!num(v)) return '—';
    if (Math.abs(v) >= 100) return String(Math.round(v));
    return String(Math.round(v * 100) / 100);
  }
  /** The ruler's objective with a unit: the ruler's own, else (an objective that is one KPI) the KPI's from the track
   *  file; the KPI's title too when the ruler's is its id. */
  function objectiveOf(block, kpis) {
    const o = block && block.ruler && block.ruler.objective;
    if (!o) return null;
    const one = o.kind === 'kpi' && (o.terms || []).length === 1 ? (kpis || []).find((k) => k && k.id === o.terms[0].id) : null;
    return {
      kind: o.kind, title: o.title || (one && one.title) || 'Objective', unit: o.unit || (one && one.unit) || null,
      direction: o.direction === 'minimize' ? 'minimize' : 'maximize', terms: o.terms || [], spec: o.spec || null,
    };
  }
  /** The metrics the y axis can show: the shall % always; the objective only when it is not the shall % itself. */
  function metricsOf(block, kpis) {
    const o = objectiveOf(block, kpis);
    const out = [{ id: 'shall', label: 'Shall %', title: 'Shalls passing', unit: '%', direction: 'maximize' }];
    if (o && o.kind !== 'shall_pct') out.push({ id: 'objective', label: 'Objective', title: o.title, unit: o.unit, direction: o.direction });
    return out;
  }
  /** The chart's model (pure; also runs under node): one point per iteration at its generation's x, the best-so-far
   *  steps (one per generation: the best after its last candidate), the y domain and its ticks. Nothing is computed
   *  but where to draw: every value, verdict and best is vt state's. */
  function chartModel(block, metric) {
    const items = (block && block.items) || [];
    const gens = [];
    for (const it of items) if (!gens.includes(it.gen)) gens.push(it.gen);
    const xOf = (gen) => gens.indexOf(gen);
    const yOf = (it) => (metric === 'objective' ? (it.score || {}).objective : (it.score || {}).shall_pct);
    const points = items.map((it, i) => ({ id: it.id, i, gen: it.gen, variant: it.variant, x: xOf(it.gen), y: num(yOf(it)) ? yOf(it) : null,
      verdict: it.verdict, t: it.t, why: it.why, commits: it.commits || [], title: it.title || null, key: it.key,
      shall: (it.score || {}).shall_pct, objective: (it.score || {}).objective }));
    // the step line: best_so_far[] is one entry per iteration in time order; a generation's x takes its last one
    const byId = new Map(items.map((it) => [it.id, it]));
    const lastOfGen = new Map();
    for (const b of (block && block.best_so_far) || []) {
      const it = byId.get(b.id);
      if (!it) continue;
      lastOfGen.set(it.gen, metric === 'objective' ? b.value : b.shall_pct);
    }
    const best = gens.map((g) => ({ x: xOf(g), y: num(lastOfGen.get(g)) ? lastOfGen.get(g) : null }));
    const holders = new Set(((block && block.best_so_far) || []).map((b) => b.holder).filter(Boolean));
    const ys = points.map((p) => p.y).concat(best.map((b) => b.y)).filter(num);
    let lo, hi;
    if (metric === 'shall') { lo = 0; hi = 100; } else if (!ys.length) { lo = 0; hi = 1; } else {
      lo = Math.min(...ys); hi = Math.max(...ys);
      const pad = (hi - lo) * 0.12 || Math.abs(hi) * 0.1 || 1;
      lo -= pad; hi += pad;
    }
    return { points, best, gens, holders, lo, hi, ticks: ticksOf(lo, hi, metric) };
  }
  /** Three or four round ticks inside [lo, hi]. */
  function ticksOf(lo, hi, metric) {
    if (metric === 'shall') return [0, 50, 100];
    const span = hi - lo;
    if (!(span > 0)) return [lo];
    const raw = span / 3, mag = Math.pow(10, Math.floor(Math.log10(raw)));
    const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) || raw;
    const out = [];
    for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) out.push(Math.round(v / step) * step);
    return out;
  }
  /** The one-line answer: who holds the best, its shall %, the objective with unit and direction; the spec's count. */
  function answerOf(block, spec, kpis) {
    const bests = (block && block.best_so_far) || [];
    const last = bests.length ? bests[bests.length - 1] : null;
    const o = objectiveOf(block, kpis);
    const s = spec || null;
    return {
      holder: last && last.holder ? last.holder : null,
      shallPct: last ? last.shall_pct : null,
      value: last ? last.value : null,
      objective: o,
      count: (block && block.items || []).length,
      spec: s ? { passing: s.shall_passing, total: s.shall_total, objectives: s.should_objectives, pct: s.shall_pct } : null,
    };
  }
  IT.objectiveOf = objectiveOf;
  IT.metricsOf = metricsOf;
  IT.chartModel = chartModel;
  IT.answerOf = answerOf;
  IT.VERDICT = VERDICT;
  IT.fmt = fmt;
  if (typeof module !== 'undefined' && module.exports) module.exports = { chartModel, metricsOf, objectiveOf, answerOf, fmt, VERDICT };
  if (typeof document === 'undefined') return;

  // ================================================================== the page (a browser only)
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const STORE = 'vt-iterations';
  const P = { metric: {} };
  try { Object.assign(P, JSON.parse(localStorage.getItem(STORE) || '{}') || {}); } catch (e) { /* private window */ }
  if (!P.metric || typeof P.metric !== 'object') P.metric = {};
  const savePrefs = () => { try { localStorage.setItem(STORE, JSON.stringify(P)); } catch (e) { /* this page only */ } };
  IT.prefs = P;
  const arrow = (direction) => (direction === 'minimize' ? '↓' : '↑');
  const better = (direction) => (direction === 'minimize' ? 'lower is better' : 'higher is better');
  const withUnit = (v, unit) => (num(v) ? `${fmt(v)}${unit ? (unit === '%' ? '%' : ` ${unit}`) : ''}` : '—');
  const fileOf = (t) => (VT.B && VT.B.track ? VT.B.track(t.id).data : null) || {};
  /** The metric this viewer picked for this track, if the track still offers it. */
  function metricFor(track, metrics) {
    const want = P.metric[track];
    return metrics.some((m) => m.id === want) ? want : 'shall';
  }

  // ------------------------------------------------------------------ the chart (a pure part)
  const PAD_X = 4;   // percent of the plot's width left free at each end, so an end point is never cut
  const xPct = (x, n) => (n <= 1 ? 50 : PAD_X + (x / (n - 1)) * (100 - 2 * PAD_X));
  const yPct = (y, lo, hi) => (hi === lo ? 50 : 100 - ((y - lo) / (hi - lo)) * 100);
  /** @param {{block: Object, metric?: string, metrics?: Object[], track?: string, size?: 'small'|'large', selected?: string|null}} props */
  VT.ui.scoreChart = ({ block = null, metric = 'shall', metrics = null, track = '', size = 'small', selected = null } = {}) => {
    const ms = metrics || [{ id: 'shall', label: 'Shall %', title: 'Shalls passing', unit: '%', direction: 'maximize' }];
    const m = ms.find((x) => x.id === metric) || ms[0];
    const model = chartModel(block, m.id);
    const n = model.gens.length;
    const drawn = model.points.filter((p) => p.y != null);
    const focusId = (drawn.find((p) => p.id === selected) || drawn[drawn.length - 1] || {}).id;
    const ticks = model.ticks.map((v) => `<span class="it-tick" style="top:${yPct(v, model.lo, model.hi).toFixed(2)}%">${esc(m.id === 'shall' ? `${fmt(v)}%` : fmt(v))}</span>`).join('');
    const grid = model.ticks.map((v) => { const y = yPct(v, model.lo, model.hi).toFixed(2); return `<line x1="0" x2="100" y1="${y}" y2="${y}" class="it-grid" vector-effect="non-scaling-stroke"/>`; }).join('');
    // the step: flat from one generation's x to the next, then up or down to the new best (Evo's)
    let d = '', prev = null;
    for (const b of model.best) {
      if (b.y == null) { prev = null; continue; }
      const x = xPct(b.x, n).toFixed(2), y = yPct(b.y, model.lo, model.hi).toFixed(2);
      if (prev == null) d += `M${x} ${y}`;
      else d += `H${x}V${y}`;
      prev = b;
    }
    if (d && n > 1) d += `H${(100 - PAD_X).toFixed(2)}`;
    const line = d ? `<path d="${d}" class="it-best" vector-effect="non-scaling-stroke" data-testid="vt-it-best"/>` : '';
    const spread = new Map();
    for (const p of model.points) spread.set(p.gen, Math.max(spread.get(p.gen) || 0, p.variant || 1));
    const pts = drawn.map((p) => {
      const holder = model.holders.has(p.id);
      const label = `${p.id}, ${VERDICT[p.verdict] || p.verdict}, ${m.id === 'shall' ? `${fmt(p.y)}% of shalls` : `${m.title} ${withUnit(p.y, m.unit)}`}`;
      // WHY a few px apart within a generation: parallel variants stand at their generation's x, but two with the same
      // score would hide each other
      const off = (p.variant - (spread.get(p.gen) + 1) / 2) * 12;
      return `<button type="button" class="it-pt ${esc(p.verdict)}${holder ? ' holder' : ''}${p.id === selected ? ' sel' : ''}" style="left:calc(${xPct(p.x, n).toFixed(2)}% + ${off}px);top:${yPct(p.y, model.lo, model.hi).toFixed(2)}%" `
        + `data-act="itopen" data-id="${esc(p.id)}" data-track="${esc(track)}" data-verdict="${esc(p.verdict)}" data-x="${p.x}" data-y="${p.y}" data-left="${xPct(p.x, n).toFixed(2)}" data-testid="vt-it-pt" `
        + `tabindex="${p.id === focusId ? 0 : -1}" aria-label="${esc(label)}"></button>`;
    }).join('');
    // the x axis: generation labels, at most about eight (the first and the last always), each at its x
    const every = Math.max(1, Math.ceil(n / 8));
    const xs = model.gens.map((g, i) => (i % every === 0 || i === n - 1 ? `<span class="it-gen" style="left:${xPct(i, n).toFixed(2)}%">G${esc(g)}</span>` : '')).join('');
    const axis = m.id === 'shall' ? 'Shalls passing, % (higher is better)' : `${m.title}${m.unit ? `, ${m.unit}` : ''} (${better(m.direction)})`;
    const seg = ms.length > 1 ? `<div class="seg it-seg" role="group" aria-label="What the chart shows" data-testid="vt-it-metric">${ms.map((x) => `<button type="button" class="${x.id === m.id ? 'on' : ''}" aria-pressed="${x.id === m.id}" data-act="itmetric" data-id="${x.id}" data-track="${esc(track)}" data-testid="vt-it-metric-${x.id}">${esc(x.label)}</button>`).join('')}</div>` : '';
    const legend = `<div class="it-legend" aria-hidden="true"><span><i class="lg best"></i>best so far</span><span><i class="lg kept"></i>kept</span><span><i class="lg discarded"></i>discarded</span><span><i class="lg failed"></i>failed</span></div>`;
    return `<div class="it-chart ${size}" data-testid="vt-it-chart" data-metric="${esc(m.id)}" data-track="${esc(track)}" data-size="${size}">
      <div class="it-top"><span class="it-axis" data-testid="vt-it-axis">${esc(axis)}</span>${seg}</div>
      <div class="it-plot"><div class="it-y" aria-hidden="true">${ticks}</div>
        <div class="it-area" role="group" aria-label="Score over iterations: ${drawn.length} points; arrows move between them, Enter opens one" data-testid="vt-it-area">
          <svg class="it-svg" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">${grid}${line}</svg>${pts}
          <div class="it-tip" role="tooltip" id="it-tip-${esc(track)}-${size}" data-testid="vt-it-tip" hidden></div></div></div>
      <div class="it-x" aria-hidden="true">${xs}</div>${legend}</div>`;
  };

  /** The tooltip's words for one iteration (the page fills the chart's one tooltip on hover or focus). */
  function tipHtml(it, ms) {
    if (!it) return '';
    const s = it.score || {};
    const o = ms.find((x) => x.id === 'objective');
    const commits = (it.commits || []).map(short).join(', ');
    return `<b>${esc(it.id)}</b> <span class="it-v ${esc(it.verdict)}">${esc(VERDICT[it.verdict] || it.verdict)}</span>${it.title ? `<div class="it-tt">${esc(it.title)}</div>` : ''}`
      + `<div>${esc(fmt(s.shall_pct))}% of shalls (${esc(s.shall_passing)} of ${esc(s.shall_total)})${o ? ` · ${esc(o.title)} ${esc(withUnit(s.objective, o.unit))}` : ''}</div>`
      + `<div class="faint">${esc(it.why || '')}</div>`
      + `<div class="faint">${commits ? `commits ${esc(commits)}` : esc(it.key || '')}${it.t ? ` · ${esc(it.t.replace('T', ' ').slice(0, 16))} UTC` : ''}</div>`;
  }
  function itemOf(trackId, id) {
    const d = VT.B && VT.B.track ? VT.B.track(trackId).data : null;
    return d && d.iterations ? (d.iterations.items || []).find((x) => x.id === id) || null : null;
  }
  /** Shows the chart's tooltip by point (hover or focus), placed beside it, flipped at the right edge. */
  function showTip(pt) {
    const chart = pt.closest('.it-chart');
    const tip = chart && chart.querySelector('.it-tip');
    if (!tip) return;
    const track = chart.dataset.track;
    const d = VT.B.track(track).data || {};
    const it = itemOf(track, pt.dataset.id);
    tip.innerHTML = tipHtml(it, metricsOf(d.iterations, d.kpis));
    tip.hidden = false;
    tip.dataset.id = pt.dataset.id;
    const left = parseFloat(pt.dataset.left), top = parseFloat(pt.style.top);
    tip.classList.toggle('flip', left > 60);
    tip.classList.toggle('below', top < 40);
    tip.style.left = `${left}%`;
    tip.style.top = `${top}%`;
    pt.setAttribute('aria-describedby', tip.id);
    IT.tip = { track, size: chart.dataset.size, id: pt.dataset.id };
  }
  function hideTip(pt) {
    const chart = pt.closest('.it-chart');
    const tip = chart && chart.querySelector('.it-tip');
    if (tip && tip.dataset.id === pt.dataset.id) { tip.hidden = true; IT.tip = null; }
    pt.removeAttribute('aria-describedby');
  }
  const ptOf = (el) => (el && el.closest ? el.closest('.it-pt') : null);
  document.addEventListener('mouseover', (ev) => { const p = ptOf(ev.target); if (p) showTip(p); });
  document.addEventListener('mouseout', (ev) => { const p = ptOf(ev.target); if (p && !p.contains(ev.relatedTarget) && document.activeElement !== p) hideTip(p); });
  document.addEventListener('focusin', (ev) => { const p = ptOf(ev.target); if (p) showTip(p); });
  document.addEventListener('focusout', (ev) => { const p = ptOf(ev.target); if (p) hideTip(p); });
  // the points are one Tab stop: arrows, Home and End move along them in time order (a roving tabindex)
  document.addEventListener('keydown', (ev) => {
    const p = ptOf(ev.target);
    if (!p || !['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Home', 'End'].includes(ev.key)) return;
    const list = [...p.parentNode.querySelectorAll('.it-pt')];
    const at = list.indexOf(p);
    const next = ev.key === 'Home' ? 0 : ev.key === 'End' ? list.length - 1
      : Math.max(0, Math.min(list.length - 1, at + (ev.key === 'ArrowRight' || ev.key === 'ArrowDown' ? 1 : -1)));
    ev.preventDefault(); ev.stopPropagation();
    list.forEach((b, i) => { b.tabIndex = i === next ? 0 : -1; });
    list[next].focus({ preventScroll: true });
  }, true);
  /** Before a whole-page re-render: the focused point, so after() can put focus (and the tooltip) back on it. */
  let held = null;
  function hold() {
    const a = document.activeElement;
    held = a && a.classList && a.classList.contains('it-pt') ? { id: a.dataset.id, size: (a.closest('.it-chart') || {}).dataset.size } : null;
  }
  function restore(main) {
    if (held) {
      const p = main.querySelector(`.it-chart[data-size="${held.size}"] .it-pt[data-id="${CSS.escape(held.id)}"]`);
      held = null;
      if (p) { p.parentNode.querySelectorAll('.it-pt').forEach((b) => { b.tabIndex = b === p ? 0 : -1; }); p.focus({ preventScroll: true }); return; }
    }
    if (IT.tip) {
      const p = main.querySelector(`.it-chart[data-size="${IT.tip.size}"] .it-pt[data-id="${CSS.escape(IT.tip.id)}"]`);
      if (p && p.matches(':hover')) showTip(p); else IT.tip = null;
    }
  }

  // ------------------------------------------------------------------ the Overview's lead section
  /** The answer beside the chart: "Best G6-2 · 57.1% of shalls · Chart draw time 205 ms ↓", then the spec's count. */
  function answerHtml(a) {
    const o = a.objective;
    const lead = a.holder
      ? `<b>Best ${esc(a.holder)}</b> · ${esc(fmt(a.shallPct))}% of shalls${o && o.kind !== 'shall_pct' ? ` · <span title="${esc(`${o.title}, ${better(o.direction)}`)}">${esc(o.title)} ${esc(withUnit(a.value, o.unit))} ${arrow(o.direction)}</span>` : ''}`
      : `<b>No candidate kept yet</b> · every iteration so far breaks a shall`;
    const s = a.spec;
    const spec = s && s.total != null ? `${esc(s.passing)} of ${esc(s.total)} shalls pass${s.objectives ? ` · ${esc(s.objectives)} objective${s.objectives === 1 ? '' : 's'}` : ''}` : '';
    return `<p class="it-answer" data-testid="vt-it-answer">${lead}</p>${spec ? `<p class="it-spec faint" data-testid="vt-it-spec">${spec} · ${esc(a.count)} iteration${a.count === 1 ? '' : 's'}</p>` : ''}`;
  }
  const HOW = 'No iterations yet. A track has them once it has a ruler: an active shall (<code>vt spec &lt;track&gt; add --shall …</code>) or an objective (<code>vt set &lt;track&gt; objective …</code>). Then each commit on main with a counted release run, each declared candidate (<code>vt iteration &lt;track&gt; add</code>) and each line a producer measures becomes one, scored under the ruler.';
  IT.HOW = HOW;
  /** The Overview's first section: the score chart and its answer, or one quiet line saying how iterations appear. */
  IT.overview = (t, d) => {
    const f = (d && d.file) || {};
    const block = f.iterations;
    if (!block || !(block.items || []).length) return `<p class="pg-p faint it-none" data-testid="vt-it-none">${HOW}</p>`;
    const metrics = metricsOf(block, f.kpis);
    const metric = metricFor(t.id, metrics);
    return `<section class="it-ov" data-testid="vt-it-overview" aria-label="Score over iterations">${answerHtml(answerOf(block, f.spec_score || t.spec_score, f.kpis))}`
      + `${VT.ui.scoreChart({ block, metric, metrics, track: t.id, size: 'small' })}</section>`;
  };

  // ------------------------------------------------------------------ the Iterations tab
  const KIT = () => window.VT_KIT_BASE || new URL('vendor/data-ui/', document.baseURI).href;
  const kit = { promise: null, core: null, failed: null, ready: false };
  function load() {
    if (kit.promise) return kit.promise;
    if (!document.querySelector('link[data-dui-css]')) {
      const link = document.createElement('link');
      link.rel = 'stylesheet'; link.href = `${KIT()}data-ui.css`; link.dataset.duiCss = '';
      document.head.appendChild(link);
    }
    kit.promise = import(/* @vite-ignore */ `${KIT()}data-ui.js`).then((core) => { kit.core = core; kit.ready = true; if (VT.render) VT.render(); })
      .catch((err) => { kit.failed = err && err.message ? err.message : String(err); if (VT.render) VT.render(); });
    return kit.promise;
  }
  IT.load = load;

  /** vt-dataui-iterations/1: one row per candidate, newest first, from the track file (pure). */
  function dataset(block, kpis, statements, filter) {
    const o = objectiveOf(block, kpis);
    const meta = new Map((kpis || []).map((k) => [k.id, k]));
    const items = ((block && block.items) || []).slice().reverse().filter((x) => !filter || filter === 'all' || x.verdict === filter);
    const termIds = [];
    for (const x of (block && block.items) || []) for (const k of Object.keys((x.score || {}).kpis || {})) if (!termIds.includes(k)) termIds.push(k);
    const rows = items.map((x) => {
      const s = x.score || {};
      const row = {
        id: x.id, name: x.id,
        verdict: VERDICT[x.verdict] || x.verdict,
        title: x.title || ((x.commits || []).length ? (x.commits || []).map(short).join(', ') : x.key),
        commits: (x.commits || []).map(short),
        shall: num(s.shall_pct) ? s.shall_pct : null,
        shall_count: `${s.shall_passing} of ${s.shall_total}`,
        objective: num(s.objective) ? s.objective : null,
        parent: x.parent || null,
        t: x.t,
        why: x.why,
        failing: (s.failing || []).map((id) => (statements[id] ? `${id} · ${statements[id]}` : id)),
        best: num(x.best_so_far) ? x.best_so_far : null,
        source: x.source,
        branch: x.branch || null,
        key: x.key,
        by: x.by ? x.by.name : null,
      };
      for (const k of termIds) row[`kpi_${k}`] = num((s.kpis || {})[k]) ? s.kpis[k] : null;
      return row;
    });
    const properties = {
      name: { type: 'text', displayName: 'Iteration' },
      verdict: { type: 'text', displayName: 'Verdict', colors: { Kept: 0, Discarded: 0, Failed: 8 } },
      title: { type: 'text', displayName: 'Candidate' },
      commits: { type: 'list', displayName: 'Commits' },
      shall: { type: 'number', displayName: 'Shall %' },
      shall_count: { type: 'text', displayName: 'Shalls passing' },
      objective: { type: 'number', displayName: o ? `${o.title}${o.unit ? ` (${o.unit})` : ''} ${arrow(o.direction)}` : 'Objective' },
      parent: { type: 'text', displayName: 'Parent' },
      t: { type: 'date', displayName: 'When' },
      why: { type: 'text', displayName: 'Why' },
      failing: { type: 'list', displayName: 'Failing shalls' },
      best: { type: 'number', displayName: 'Best so far' },
      source: { type: 'text', displayName: 'Source' },
      branch: { type: 'text', displayName: 'Branch' },
      key: { type: 'text', displayName: 'Key' },
      by: { type: 'text', displayName: 'Declared by' },
    };
    for (const k of termIds) {
      const m = meta.get(k);
      const term = o ? (o.terms || []).find((x) => x.id === k) : null;
      properties[`kpi_${k}`] = { type: 'number', displayName: `${m && m.title ? m.title : k}${m && m.unit ? ` (${m.unit})` : ''}${term ? ` · term ×${term.weight == null ? 1 : term.weight}` : ''}` };
    }
    return { id: 'vt-iterations', title: 'Iterations', titleProperty: 'name', properties, rows, termIds };
  }
  /** The table's view and its peek's sections (built here: the KPI terms differ per track). */
  function baseOf(termIds, properties) {
    return {
      // data-ui labels a column and a peek field by the .base's displayName (as issues.base does)
      properties: Object.fromEntries(Object.entries(properties).map(([k, p]) => [k, { displayName: p.displayName }])),
      open: { mode: 'side', splitAt: 1000 },
      views: [{
        type: 'table', name: 'Iterations',
        order: ['name', 'verdict', 'title', 'shall', 'objective', 'parent', 't', 'why'],
        columnSize: { name: 90, verdict: 110, title: 220, shall: 90, objective: 130, parent: 90, t: 150, why: 300 },
        display: { verdict: 'badge' },
        record: {
          sections: [
            { name: 'Verdict', properties: ['verdict', 'why', 'best'] },
            { name: 'Score', properties: ['shall', 'shall_count', 'objective'].concat(termIds.map((k) => `kpi_${k}`)) },
            { name: 'Failing shalls', properties: ['failing'] },
            { name: 'Candidate', properties: ['title', 'commits', 'branch', 'parent', 'source', 'key', 't', 'by'] },
          ],
        },
      }],
    };
  }
  IT.dataset = dataset;

  const part = { el: null, track: null, fed: null, filter: null, ask: null };
  /** The table's <data-views>, made once per track and kept (VT.keep): a live push re-renders the page whole, and the
   *  open peek, its width and the scroll must survive it. Fed again only when the track file or the filter changed. */
  function mount(t, d, filter, tries = 0) {
    if (!kit.ready || !VT.keep) return;
    const slot = `it:${t.id}`;
    if (!document.querySelector(`[data-keep-slot="${CSS.escape(slot)}"]`)) {
      if (tries < 30) requestAnimationFrame(() => mount(t, d, filter, tries + 1));
      return;
    }
    const block = d.file.iterations;
    if (!part.el || part.track !== t.id) {
      if (part.el && part.el.parentNode) part.el.parentNode.removeChild(part.el);
      const el = document.createElement('data-views');
      el.id = `vt-iterations-views`;
      el.setAttribute('no-url', '');
      el.setAttribute('frame', 'flush');
      el.className = 'vt-it-views';
      el.dataset.testid = 'vt-it-views';
      // the chart marks the open iteration: a redraw when the peek opens on another one
      el.addEventListener('data-views-open', (ev) => {
        const id = ev.detail && ev.detail.row ? ev.detail.row.id : null;
        const sel = document.querySelector('.it-chart.large .it-pt.sel');
        if ((sel ? sel.dataset.id : null) !== id && VT.render) VT.render();
      });
      part.el = el; part.track = t.id; part.fed = null;
    }
    if (part.fed !== block || part.filter !== filter) {
      const statements = Object.fromEntries((d.file.spec_items || []).map((x) => [x.id, x.statement]));
      const data = dataset(block, d.file.kpis, statements, filter);
      if (part.fed === null || part.terms !== data.termIds.join(',')) part.el.base = baseOf(data.termIds, data.properties);
      part.terms = data.termIds.join(',');
      part.el.data = data;
      part.fed = block; part.filter = filter;
    }
    const host = VT.keep.mount(slot, part.el, { mode: 'slot' });
    host.dataset.testid = 'vt-it-host';
    if (part.ask) openAsked(0);
  }
  /** Opens the iteration a click on a point (or a ?it= link) asked for, once the table has drawn its rows. */
  function openAsked(tries) {
    const el = part.el, id = part.ask;
    if (!el || !id) return;
    if (el.model && el.model.rows && el.row(id)) { part.ask = null; el.openPeek(id); return; }
    if (tries < 200) setTimeout(() => openAsked(tries + 1), 30);
  }
  IT.reset = () => { if (part.el && part.el.parentNode) part.el.parentNode.removeChild(part.el); Object.assign(part, { el: null, track: null, fed: null, filter: null, ask: null }); };
  IT.element = () => part.el;

  function rulerLine(block, kpis) {
    const r = block.ruler || {};
    const o = objectiveOf(block, kpis);
    const terms = o && o.kind !== 'shall_pct' && (o.terms || []).length
      ? ` (${o.terms.map((x) => `${x.id} ×${x.weight == null ? 1 : x.weight}, ${x.direction || o.direction}`).join('; ')})` : '';
    const day = typeof r.frozen_at === 'string' ? r.frozen_at.slice(0, 10) : '';
    return `<p class="pg-note it-ruler" data-testid="vt-it-ruler">Ruler: ${o ? `${esc(o.title)}, ${better(o.direction)}${esc(terms)}` : 'the shall %'}`
      + ` · ${(r.shall || []).length} shalls, ${(r.should || []).length} shoulds · every candidate scored under it${r.hash ? ` · hash <code>${esc(r.hash)}</code>` : ''}${day ? ` · frozen since ${esc(day)}` : ''}</p>`;
  }
  // ------------------------------------------------------------------ declaring a candidate (PEP 0019 G-4, PEP 0020)
  // The page's half of `vt iteration`: one act/iteration each, by the CLI's own rule set (records.iteration_plan). A verdict
  // stays computed: here a person says which commits are the candidate, never how it did.
  const D = (IT.declare = IT.declare || { open: false, editing: null, commits: '', title: '', branch: '', parent: '', variant: false });
  IT.resetDeclare = () => Object.assign(D, { open: false, editing: null, commits: '', title: '', branch: '', parent: '', variant: false });
  const canWrite = () => !!(VT.B && VT.B.can && VT.B.can('edit'));
  function declareForm() {
    const input = (name, label, hint) => `<input class="rq-in" data-it="${name}" data-testid="vt-it-form-${name}" aria-label="${label}" placeholder="${hint}" value="${esc(D[name])}">`;
    return `<div class="rq-form it-form" data-testid="vt-it-form">${input('commits', 'Commits', 'Commits, comma between: a1b2c3d, e4f5a6b')}${input('title', 'Title', 'What this candidate tries (optional)')}${input('branch', 'Branch', 'Branch (optional)')}${input('parent', 'Parent', 'Came from: G4-1, a commit or a key (optional)')}`
      + `${D.editing ? '' : `<label class="rq-formrow"><input type="checkbox" data-it="variant" data-testid="vt-it-form-variant"${D.variant ? ' checked' : ''}> Another variant of the newest generation</label>`}`
      + `<span class="rq-formrow"><button type="button" class="btn small" data-act="itsave" data-testid="vt-it-form-save">${D.editing ? 'Save' : 'Declare'}</button><button type="button" class="btn ghost small" data-act="itcancel" data-testid="vt-it-form-cancel">Cancel</button></span></div>`;
  }
  /** Candidates a person or an agent declared: each can be changed or withdrawn; one main counted by itself can't. */
  function declared(block) {
    const mine = (block && block.items || []).filter((x) => x.source === 'record');
    if (!mine.length) return '';
    return `<details class="rq-future it-declared" data-keep="it-declared" data-testid="vt-it-declared"><summary>Declared by hand <span class="faint">· ${mine.length}</span></summary>${mine.map((x) => `<div class="rq-gone" data-testid="vt-it-declared-row" data-key="${esc(x.key)}"><span class="rq-id">${esc(x.id)}</span> <span>${esc(x.title || (x.commits || []).join(', '))}</span> <button type="button" class="fb-attach" data-act="itedit" data-key="${esc(x.key)}" data-testid="vt-it-edit">Edit</button><button type="button" class="fb-attach" data-act="itwithdraw" data-key="${esc(x.key)}" data-testid="vt-it-withdraw">Withdraw</button></div>`).join('')}</details>`;
  }
  const declareBar = () => (!canWrite() ? '' : D.open ? declareForm() : '<div class="rq-addbar"><button type="button" class="btn small" data-act="itnew" data-testid="vt-it-new">Declare a candidate</button></div>');
  function tab(t, d, r) {
    const f = d.file || {};
    const block = f.iterations;
    if (!block || !(block.items || []).length) return `<div class="it-tab" data-testid="vt-it-tab"><p class="pg-p faint" data-testid="vt-it-empty">${HOW}</p>${declareBar()}</div>`;
    // a link may name an iteration (?it=G5-2, a point's click): taken once, then the URL forgets it
    if (r.query.it) {
      part.ask = r.query.it;
      delete r.query.it;
      try { history.replaceState(null, '', `#/track/${encodeURIComponent(t.id)}?tab=iterations${r.query.verdict ? `&verdict=${encodeURIComponent(r.query.verdict)}` : ''}`); } catch (e) { /* file:// */ }
    }
    const filter = FILTERS.some(([k]) => k === r.query.verdict) ? r.query.verdict : 'all';
    const metrics = metricsOf(block, f.kpis);
    const metric = metricFor(t.id, metrics);
    const n = (k) => (block.items || []).filter((x) => k === 'all' || x.verdict === k).length;
    const chips = FILTERS.map(([k, l]) => `<button type="button" class="pill ${filter === k ? 'on' : ''}" data-act="itfilter" data-id="${k}" data-testid="vt-it-filter" aria-pressed="${filter === k}">${k === 'all' ? '' : `<i class="lg ${k}" aria-hidden="true"></i>`}${l} <span class="faint">${n(k)}</span></button>`).join('');
    load();
    const table = kit.failed ? `<p class="pg-note" data-testid="vt-it-kit-error">The table could not load (${esc(kit.failed)}).</p>`
      : VT.keep ? VT.keep.slot(`it:${t.id}`, { mode: 'slot', cls: 'it-slot', testid: 'vt-it-slot' }) : '';
    return `<div class="it-tab" data-testid="vt-it-tab">${answerHtml(answerOf(block, f.spec_score || t.spec_score, f.kpis))}
      ${VT.ui.scoreChart({ block, metric, metrics, track: t.id, size: 'large', selected: part.el && part.el.peeked ? part.el.peeked.id : null })}
      ${rulerLine(block, f.kpis)}
      <div class="bar it-chips" data-testid="vt-it-chips">${chips}</div>${table}${declareBar()}${canWrite() ? declared(block) : ''}</div>`;
  }

  Object.assign(VT.actions || (VT.actions = {}), {
    /** A point: on the Iterations tab its peek opens; elsewhere the Iterations tab opens with it selected. */
    itopen(el) {
      const r = VT.route, id = el.dataset.id;
      if (!r || r.name !== 'track') return false;
      if (r.query.tab === 'iterations' && part.el && part.track === r.id) {
        part.ask = id; openAsked(0);
        return;
      }
      part.ask = id;
      r.query = Object.assign({}, r.query, { tab: 'iterations' });
      delete r.query.it;
      try { history.replaceState(null, '', `#/track/${encodeURIComponent(r.id)}?tab=iterations`); } catch (e) { /* file:// */ }
      window.scrollTo(0, 0);
      VT._keepScroll = true;
    },
    itmetric(el) {
      P.metric[el.dataset.track] = el.dataset.id;
      savePrefs();
    },
    itfilter(el) {
      const r = VT.route;
      r.query.verdict = el.dataset.id === 'all' ? '' : el.dataset.id;
      try { history.replaceState(null, '', `#/track/${encodeURIComponent(r.id)}?tab=iterations${r.query.verdict ? '&verdict=' + encodeURIComponent(r.query.verdict) : ''}`); } catch (e) { /* file:// */ }
    },
    itnew() { IT.resetDeclare(); D.open = true; },
    itcancel() { IT.resetDeclare(); },
    itedit(el) {
      const x = ((((VT.B.track(VT.route.id).data || {}).iterations) || {}).items || []).find((y) => y.key === el.dataset.key);
      if (!x) return false;
      IT.resetDeclare();
      Object.assign(D, { open: true, editing: x.key, commits: (x.commits || []).join(', '), title: x.title || '', branch: x.branch || '' });
    },
    itwithdraw(el) { writeCandidate({ action: 'withdraw', key: el.dataset.key }); return false; },
    itsave() {
      const body = { action: D.editing ? 'edit' : 'add' };
      if (D.editing) body.key = D.editing;
      if (D.commits.trim()) body.commits = [D.commits];
      for (const k of ['title', 'branch', 'parent']) if (D[k].trim()) body[k] = D[k];
      if (D.variant) body.variant = true;
      writeCandidate(body);
      return false;
    },
  });
  function writeCandidate(body) {
    const r = VT.route;
    if (!r || r.name !== 'track' || !canWrite()) return;
    VT.B.act('iteration', Object.assign({ track: r.id }, body)).then((answer) => {
      if (!answer.ok) { VT.toast(`Not saved: ${(answer.body && answer.body.error) || 'HTTP ' + answer.status}`); return; }
      IT.resetDeclare();
      if (VT.refresh) VT.refresh();
      VT.render();
    });
  }
  document.addEventListener('input', (ev) => { const k = ev.target && ev.target.dataset ? ev.target.dataset.it : null; if (k && k !== 'variant') D[k] = ev.target.value; });
  document.addEventListener('change', (ev) => { if (ev.target && ev.target.dataset && ev.target.dataset.it === 'variant') D.variant = ev.target.checked; });

  IT.hold = hold;
  IT.after = (main, t, d, tabName) => {
    if (tabName === 'iterations' && d && d.file && d.file.iterations && (d.file.iterations.items || []).length) {
      const r = VT.route;
      const filter = FILTERS.some(([k]) => k === r.query.verdict) ? r.query.verdict : 'all';
      mount(t, d, filter);
    }
    restore(main);
  };

  // ------------------------------------------------------------------ the tab (track.js's slot)
  VT.trackTabs = VT.trackTabs || [];
  VT.trackTabs.push({
    id: 'iterations',
    label: 'Iterations',
    // WHY every track (PEP 0019 §6): a track with none shows how iterations appear, where they will be
    when: () => true,
    note: (t, d) => { const n = ((d.file || {}).iterations || {}).items; return n && n.length ? String(n.length) : null; },
    render: (t, d, r) => tab(t, d, r),
    after: (main, t, d) => IT.after(main, t, d, 'iterations'),
  });
})(typeof window !== 'undefined' ? window : globalThis);
