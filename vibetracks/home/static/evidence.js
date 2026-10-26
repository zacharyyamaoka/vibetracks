/* VT.ui.evidenceBlocks · the Oct 10 Evidence Card, merged into the side peek's run level (docs/VIEWS.md, "Side peek":
   "the Evidence Card's blocks (headline, slices, distribution, failure Pareto, worst cases, trend, raw) become its run
   and item levels"). The KPI level already carries the headline, the trend (the progress chart) and the slices (vt
   state's precomputed slices); a run adds the blocks below, read from the run's own item rows.

   FROM ROWS, never a KPI: the distribution and the failure Pareto are a pivot of the rows the producer's items file
   gives (PEP 0011 §6: "it may pivot rows it was given … labelled 'from rows'"), so each block says how many rows it
   read. Nothing here becomes a headline, a state word or a needs count, and a missing field is said, never filled.
   Overview first, then detail on demand (Shneiderman), over Ishikawa's quality tools: the order is the Evidence Card's. */
(function () {
  'use strict';
  const VT = (window.VT = window.VT || {});
  VT.ui = VT.ui || {};
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const num = (v) => typeof v === 'number' && isFinite(v);
  const fmt = (v) => (num(v) ? String(+v.toPrecision(4)) : String(v));
  const BINS = 8;

  /** A histogram of one numeric field over the rows: BINS equal bins between its min and max, as an SVG. */
  function histogram(values, unit) {
    const lo = Math.min(...values), hi = Math.max(...values);
    const width = hi - lo || 1;
    const counts = new Array(BINS).fill(0);
    for (const v of values) counts[Math.min(BINS - 1, Math.floor(((v - lo) / width) * BINS))] += 1;
    const top = Math.max(...counts), W = 240, H = 64, bw = W / BINS;
    const bars = counts.map((c, i) => {
      const h = c ? Math.max(2, (c / top) * (H - 14)) : 0;
      const a = lo + (i * width) / BINS, b = lo + ((i + 1) * width) / BINS;
      return `<g data-bin="${i}" data-count="${c}"><title>${esc(`${fmt(a)}–${fmt(b)}${unit ? ' ' + unit : ''}: ${c} row${c === 1 ? '' : 's'}`)}</title><rect class="ev-bar" x="${(i * bw + 1).toFixed(1)}" y="${(H - 12 - h).toFixed(1)}" width="${(bw - 2).toFixed(1)}" height="${h.toFixed(1)}" rx="1.5"/></g>`;
    }).join('');
    return `<svg class="ev-hist" data-testid="ev-hist" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(`distribution of ${values.length} rows from ${fmt(lo)} to ${fmt(hi)}`)}">${bars}
      <text class="ev-ax" x="0" y="${H - 1}">${esc(fmt(lo))}</text><text class="ev-ax" x="${W}" y="${H - 1}" text-anchor="end">${esc(fmt(hi))}${unit ? ' ' + esc(unit) : ''}</text></svg>`;
  }

  /**
   * @typedef {Object} EvidenceBlocksProps
   * @property {Object[]|null} items the run's item rows as its producer wrote them ({item_id, success, compute_s,
   *   failure_mode, facets, media}); null while the items file is read
   * @property {Object} [run]          the run row itself (its own fields, shown raw)
   * @property {string} [field='compute_s'] the numeric field the distribution reads
   * @property {string} [unit='s']     its unit
   * @property {function(Object): string} [thumb] an item's first media as a thumbnail (the peek's own), or ''
   */
  /** The run level's Evidence Card blocks: the distribution of one numeric field, the failure Pareto (failures by
   *  their mode, most first, with the running share), the worst cases (failures first, then the slowest; each opens its
   *  item), and the run's raw row. Every block says how many rows it read. @param {EvidenceBlocksProps} props */
  VT.ui.evidenceBlocks = ({ items = null, run = null, field = 'compute_s', unit = 's', thumb = null } = {}) => {
    if (items == null) return '<p class="faint" data-testid="ev-blocks" data-state="reading">Reading the run\'s rows…</p>';
    const rows = items.filter(Boolean);
    const blocks = [];
    // distribution
    const values = rows.map((r) => r[field]).filter(num);
    blocks.push(`<section class="ev-b" data-testid="ev-distribution"><h4>Distribution <span class="faint">· ${esc(field)}, from rows (${values.length} of ${rows.length})</span></h4>
      ${values.length >= 2 ? histogram(values, unit) : `<p class="unk">not measured: ${values.length ? 'one row has' : 'no row has'} a ${esc(field)}</p>`}</section>`);
    // failure Pareto
    const failed = rows.filter((r) => r.success === false || (r.failure_mode != null && r.failure_mode !== ''));
    const by = new Map();
    for (const r of failed) { const k = r.failure_mode == null || r.failure_mode === '' ? 'no mode recorded' : String(r.failure_mode); by.set(k, (by.get(k) || 0) + 1); }
    const pareto = [...by.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
    let run_ = 0;
    const known = rows.some((r) => r.success === true || r.success === false);
    blocks.push(`<section class="ev-b" data-testid="ev-pareto"><h4>Failure Pareto <span class="faint">· by failure mode, from rows (${failed.length} failed of ${rows.length})</span></h4>
      ${pareto.length ? `<div class="ev-par">${pareto.map(([mode, n]) => {
        run_ += n;
        // the running share never reads 100 % before the last failure is counted (round 5: render truthfully)
        const share = Math.round((n / failed.length) * 100), part = run_ / failed.length;
        const cum = (part * 100).toFixed(VT.pctDigits ? VT.pctDigits(part, 0) : 0);
        return `<div class="ev-pr" data-testid="ev-pareto-row" data-mode="${esc(mode)}" data-count="${n}"><span class="ell">${esc(mode)}</span><span class="ev-pbar"><b style="width:${share}%"></b></span><span class="num">${n}</span><span class="faint num" title="the running share of failures">${cum} %</span></div>`;
      }).join('')}</div>` : `<p class="${known ? 'faint' : 'unk'}">${known ? 'No failures in these rows.' : 'not measured: the rows record no success or failure'}</p>`}</section>`);
    // worst cases: failures first, then the slowest
    const worst = rows.slice().sort((a, b) => (a.success === false ? 0 : 1) - (b.success === false ? 0 : 1) || (num(b[field]) ? b[field] : -Infinity) - (num(a[field]) ? a[field] : -Infinity)).slice(0, 6);
    blocks.push(`<section class="ev-b" data-testid="ev-worst"><h4>Worst cases <span class="faint">· failures first, then the slowest; open one for its item</span></h4>
      <div class="ev-worst">${worst.map((r) => `<button class="ev-case" data-vtk="item" data-id="${esc(r.item_id)}" data-testid="ev-case" data-item-id="${esc(r.item_id)}">
        ${thumb ? thumb(r) : ''}<span class="ev-cid">${esc(r.item_id)}</span><small>${r.success === false ? `<span class="vtk-bad">✗ ${esc(r.failure_mode || 'fail')}</span>` : r.success === true ? '<span class="vtk-ok">✓</span>' : '<span class="faint">—</span>'}${num(r[field]) ? ` · ${esc(fmt(r[field]))} ${esc(unit)}` : ''}</small></button>`).join('') || '<p class="faint">No rows.</p>'}</div></section>`);
    // raw
    if (run) blocks.push(`<details class="pg-detail ev-raw" data-testid="ev-raw"><summary>The run's raw row</summary><pre class="pg-pre vtk-raw">${esc(JSON.stringify(run, (k, v) => (k === 'url' || k === 'runsRef' ? undefined : v), 1))}</pre></details>`);
    return `<div class="ev-blocks" data-testid="ev-blocks" data-state="ready">${blocks.join('')}</div>`;
  };
})();
