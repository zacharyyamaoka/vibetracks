/* Vibe Tracks home · the lagging/leading chart (B2, 2026-10-09): VT.ui.laggingLeadingChart puts a project's lagging
   north star over its tracks' leading KPIs on ONE shared date axis, so "did a track move before the goal did" reads
   straight down a week line. Nothing is filled in: a north star or KPI nobody measured says "unknown" and why, never 0.
   WHY only the component is left here: the project page is track.js's (a project is its top-level track, PEP 0008;
   docs/VIEWS.md, "Project page"), which registers VT.page('project') after this file; the B2 page that read
   GET project?id= and compose's `progress` was dead code and went at the bar (PEP 0011 §10.4). The chart stays a
   component, wired into the Overview when a producer writes the numbers (docs/VIEWS.md). */
(function () {
  'use strict';
  const VT = window.VT;
  const esc = VT.esc;
  const DAY = 86400000;

  const dayStart = (date) => new Date(String(date).slice(0, 10) + 'T00:00:00').getTime();
  const fmtNum = (v) => (typeof v === 'number' ? String(+v.toPrecision(6)) : String(v));
  const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

  function lastMeasured(kpi) {
    const pts = (kpi && kpi.series) || [];
    for (let i = pts.length - 1; i >= 0; i--) if (pts[i].measured !== false && pts[i].value != null) return pts[i];
    return null;
  }
  function kpiValue(kpi) {
    const pt = lastMeasured(kpi);
    if (!pt) return null;
    if (pt.of != null) return `${fmtNum(pt.value)} of ${fmtNum(pt.of)}`;
    return `${fmtNum(pt.value)}${kpi.unit ? ' ' + kpi.unit : ''}`;
  }

  // ------------------------------------------------------------------ the shared time axis
  function domain(doc, due, today) {
    const xs = [];
    // Only a reading that was taken places the axis: a dated point with no value is a gap, not a start.
    const add = (series) => (series || []).forEach((pt) => { if (pt.date && pt.measured !== false && pt.value != null) xs.push(dayStart(pt.date)); });
    (doc.leading || []).forEach((l) => { if (l.kpi) add(l.kpi.series); });
    if (doc.north_star && doc.north_star.kpi) add(doc.north_star.kpi.series);
    if (doc.days && doc.days.length) xs.push(dayStart(doc.days[0]));
    const last = doc.days && doc.days.length ? dayStart(doc.days[doc.days.length - 1]) + DAY : today;
    const x0 = xs.length ? Math.min(...xs) : last - 7 * DAY;
    const x1 = Math.max(today, last, due ? dayStart(due) + DAY : 0);
    return { x0, x1 };
  }
  function axis(dom, w, today) {
    const pad = 8;
    const X = (t) => pad + ((t - dom.x0) / (dom.x1 - dom.x0 || 1)) * (w - 2 * pad);
    const weeks = [];
    const d = new Date(dom.x0);
    d.setHours(0, 0, 0, 0);
    while (d.getDay() !== 1) d.setDate(d.getDate() + 1);
    for (; d.getTime() <= dom.x1; d.setDate(d.getDate() + 7)) weeks.push(d.getTime());
    return { X, weeks, w, today };
  }
  function frame(ax, h, dueT, inner, cls) {
    let s = `<svg class="pg-plot ${cls || ''}" width="${ax.w}" height="${h}" viewBox="0 0 ${ax.w} ${h}" aria-hidden="true">`;
    for (const t of ax.weeks) s += `<line class="pg-wk" x1="${ax.X(t).toFixed(1)}" x2="${ax.X(t).toFixed(1)}" y1="0" y2="${h}"/>`;
    const now = ax.X(ax.today).toFixed(1);
    s += `<line class="pg-today" x1="${now}" x2="${now}" y1="0" y2="${h}"/>`;
    if (dueT != null) s += `<line class="pg-due" x1="${ax.X(dueT).toFixed(1)}" x2="${ax.X(dueT).toFixed(1)}" y1="0" y2="${h}"/>`;
    return s + inner + '</svg>';
  }
  /** A series on its own range; a point with no date or no measured value breaks the line (a gap, never a zero). */
  function line(ax, series, h, opts) {
    opts = opts || {};
    const pts = (series || []).filter((p) => p.date && p.measured !== false && p.value != null && isFinite(p.value));
    if (!pts.length) return '';
    const ys = pts.map((p) => p.value).concat(opts.target != null ? [opts.target] : []);
    let y0 = Math.min(...ys), y1 = Math.max(...ys);
    if (y0 === y1) { y0 -= 1; y1 += 1; }
    const Y = (v) => h - 6 - ((v - y0) / (y1 - y0)) * (h - 12);
    let d = '', pen = false, dots = '';
    for (const p of series) {
      if (!p.date || p.measured === false || p.value == null || !isFinite(p.value)) { pen = false; continue; }
      const x = ax.X(dayStart(p.date) + DAY / 2).toFixed(1), y = Y(p.value).toFixed(1);
      d += `${pen ? 'L' : 'M'}${x} ${y} `; pen = true;
      dots += `<circle cx="${x}" cy="${y}" r="${opts.big ? 2.4 : 1.8}"><title>${esc((p.iteration ? p.iteration + ' · ' : '') + VT.fmtDate(p.date) + ': ' + fmtNum(p.value) + (p.of != null ? ' of ' + fmtNum(p.of) : ''))}</title></circle>`;
    }
    const tgt = opts.target != null ? `<line class="pg-target" x1="0" x2="${ax.w}" y1="${Y(opts.target).toFixed(1)}" y2="${Y(opts.target).toFixed(1)}"/>` : '';
    return `${tgt}<path class="pg-line${opts.big ? ' big' : ''}" d="${d}"/>${dots}`;
  }
  function bars(ax, daily, h) {
    let s = '';
    for (const d of daily || []) {
      if (!d.s) continue;
      const a = ax.X(dayStart(d.date)), b = ax.X(dayStart(d.date) + DAY);
      const bh = Math.max(1, Math.min(1, d.s / 86400) * (h - 8));
      s += `<rect class="pg-bar" x="${(a + 0.5).toFixed(1)}" y="${(h - 2 - bh).toFixed(1)}" width="${Math.max(1, b - a - 1).toFixed(1)}" height="${bh.toFixed(1)}"><title>${esc(VT.fmtDate(d.date) + ': ' + (d.s / 3600).toFixed(1) + ' h of agent work')}</title></rect>`;
    }
    return s;
  }
  function axisRow(ax, dueT) {
    const h = 22;
    const step = Math.max(1, Math.ceil(52 / Math.max(1, ax.X(DAY * 7) - ax.X(0))));
    let s = '';
    const now = ax.X(ax.today);
    const marks = [now].concat(dueT != null ? [ax.X(dueT)] : []);
    ax.weeks.forEach((t, i) => {
      const x = ax.X(t);
      if (i % step === 0 && marks.every((m) => Math.abs(m - x) > 44)) s += `<text class="pg-ax" x="${x.toFixed(1)}" y="15" text-anchor="middle">${esc(VT.fmtDate(new Date(t).toISOString()))}</text>`;
    });
    s += `<text class="pg-ax now" x="${now.toFixed(1)}" y="15" text-anchor="${now > ax.w - 30 ? 'end' : 'middle'}">today</text>`;
    if (dueT != null) s += `<text class="pg-ax due" x="${ax.X(dueT).toFixed(1)}" y="15" text-anchor="${ax.X(dueT) > ax.w - 40 ? 'end' : 'middle'}">due</text>`;
    return `<svg class="pg-plot" width="${ax.w}" height="${h}" viewBox="0 0 ${ax.w} ${h}" aria-hidden="true">${s}</svg>`;
  }

  // ------------------------------------------------------------------ the chart card
  function lagging(doc, ax, dueT, road) {   // doc: {north_star, project: {descriptor}}
    const ns = doc.north_star || {};
    const decl = ns.declared;
    const H = 72;
    let label = '', plot = '';
    if (!decl) {
      label = `<div class="pg-big unk-big">unknown</div><small class="unk pg-wrap">${esc(ns.unknown || 'no north star declared')} (${esc(doc.project.descriptor || 'no descriptor path')})</small>`;
      plot = frame(ax, H, null, `<line class="pg-none" x1="0" x2="${ax.w}" y1="${H / 2}" y2="${H / 2}"/>`);
    } else if (decl.kind === 'kpi') {
      const k = ns.kpi;
      if (!k) {
        label = `<div class="pg-big unk-big">unknown</div><small class="unk pg-wrap">${esc(ns.unknown || 'the KPI is not reported')}</small>`;
        plot = frame(ax, H, null, `<line class="pg-none" x1="0" x2="${ax.w}" y1="${H / 2}" y2="${H / 2}"/>`);
      } else {
        const v = kpiValue(k);
        label = `<div class="pg-sm">${esc(k.label)} <span class="faint">· from <a href="#/track/${encodeURIComponent(decl.track)}">${esc(decl.track)}</a></span></div>
          <div class="pg-big">${v ? esc(v) : '<span class="unk-big">not measured yet</span>'}</div>
          <small class="faint">${esc(k.target && k.target.label ? 'target ' + k.target.label : 'no target')}${k.status ? ' · ' + esc(k.status.word) : ''}</small>`;
        const tv = k.target && typeof k.target.value === 'number' ? k.target.value : null;
        plot = frame(ax, H, null, line(ax, k.series, H, { target: tv, big: true }) || `<line class="pg-none" x1="0" x2="${ax.w}" y1="${H / 2}" y2="${H / 2}"/>`);
      }
    } else {
      const track = decl.track;
      const m = road && road.data && road.data.summary ? road.data.summary.milestone : null;
      if (road && road.data && m) {
        const left = Math.ceil((dayStart(m.due) + DAY - ax.today) / DAY);
        label = `<div class="pg-sm">Milestone <span class="faint">· from <a href="#/track/${encodeURIComponent(track)}">${esc(track)}</a>'s roadmap</span></div>
          <div class="pg-big pg-wrap">${esc(m.title)}</div>
          <small class="faint">${m.due ? `due ${esc(VT.fmtDate(m.due))} · ${left >= 0 ? plural(left, 'day') + ' left' : plural(-left, 'day') + ' overdue'}` : 'no due date'}${m.state ? ' · ' + esc(m.state) : ''}</small>
          <small class="unk pg-wrap">not measured yet: no lagging measurement is recorded for this milestone, only its due date</small>`;
      } else if (road && road.data) {
        label = `<div class="pg-big unk-big">unknown</div><small class="unk pg-wrap">${esc(track)}'s roadmap declares no milestone</small>`;
      } else if (road && road.error) {
        label = `<div class="pg-big unk-big">unknown</div><small class="unk pg-wrap">milestone from ${esc(track)}'s roadmap: ${esc(road.error)}</small>`;
      } else {
        label = `<div class="pg-sm faint">Reading ${esc(track)}'s roadmap…</div>`;
      }
      plot = frame(ax, H, dueT, `<line class="pg-none" x1="0" x2="${ax.w}" y1="${H / 2}" y2="${H / 2}"/>`
        + (dueT != null ? `<text class="pg-ax due" x="${(ax.X(dueT) - 4).toFixed(1)}" y="14" text-anchor="end">${esc(VT.fmtDate(m && m.due))}</text>` : ''));
    }
    return `<div class="pg-crow lag" data-testid="vt-project-lagging"><div class="pg-lab"><div class="pg-h">North star <span class="faint">· lagging</span></div>${label}</div><div class="pg-pc" data-pgw="plot">${plot}</div></div>`;
  }
  function leadingRow(l, ax, dueT) {
    const H = 40;
    const dot = VT.ui.statusDot(l.dot || { kind: 'idle' });
    const name = `<a class="pg-tn" href="#/track/${encodeURIComponent(l.track)}">${dot}<span class="ell">${esc(l.title)}</span></a>`;
    let sub, inner;
    if (l.kpi) {
      const v = kpiValue(l.kpi);
      sub = `<small class="pg-k" title="${esc(l.kpi.note || '')}">${esc(l.kpi.label)} · <b>${v ? esc(v) : 'not measured yet'}</b>${l.kpi.target && l.kpi.target.label && !(lastMeasured(l.kpi) && lastMeasured(l.kpi).of != null) ? ` <span class="faint">· target ${esc(l.kpi.target.label)}</span>` : ''}</small>`;
      inner = line(ax, l.kpi.series, H) || `<line class="pg-none" x1="0" x2="${ax.w}" y1="${H / 2}" y2="${H / 2}"/>`;
    } else {
      const total = (l.worked_daily || []).reduce((a, d) => a + (d.s || 0), 0);
      sub = `<small class="unk" title="${esc(l.unknown || '')}">${esc(l.unknown || 'unknown')}</small><small class="pg-k faint">bars: agent hours/day, not a KPI · ${(total / 3600).toFixed(1)} h in 7 d</small>`;
      inner = bars(ax, l.worked_daily, H);
    }
    return `<div class="pg-crow" data-testid="vt-project-leading-row" data-track-id="${esc(l.track)}" data-state="${esc(l.state ? l.state.word : '')}"><div class="pg-lab">${name}${sub}</div><div class="pg-pc">${frame(ax, H, dueT, inner)}</div></div>`;
  }
  /**
   * @typedef {Object} LeadingRow projectDoc.leading[], plus the dot the page derived for its track
   * @property {string} track         the track id
   * @property {string} title
   * @property {{word: string}} [state]
   * @property {SoftKpi|null} [kpi]   its leading KPI (null: agent hours as bars instead)
   * @property {string} [unknown]     why there is no KPI
   * @property {{date: string, s: number}[]} [worked_daily]
   * @property {{kind: string, title?: string}} [dot] the track's status slot (VT.trackDot); idle when left out
   */
  /**
   * @typedef {Object} LaggingLeadingChartProps
   * @property {{declared: {kind: 'kpi'|'milestone', track: string, kpi?: string}|null, kpi?: SoftKpi|null,
   *   unknown?: string, roadmap?: string}} northStar projectDoc.north_star
   * @property {LeadingRow[]} leading   projectDoc.leading
   * @property {string[]} [days]        projectDoc.days: the window the axis spans at least
   * @property {string|null} [descriptor] projectDoc.project.descriptor (named when no north star is declared)
   * @property {{data: Object|null, error: string|null}|null} [roadmap] a milestone north star's roadmap document (the
   *   page reads it); null while it is read
   * @property {number} [today]         ms since the epoch: where "today" is drawn (Date.now() when left out)
   * @property {number} [width]         the plot width, px (the page measures it: data-pgw="plot")
   */
  /** One time axis for a whole project: the lagging north star on top, one row per track with its leading KPI (or its
   *  agent hours as bars) below; week lines, a blue line for today, a gap for a reading not taken.
   *  @param {LaggingLeadingChartProps} props */
  VT.ui.laggingLeadingChart = ({ northStar, leading = [], days = [], descriptor = null, roadmap = null, today = Date.now(), width = 640 } = {}) => {
    const doc = { north_star: northStar || {}, leading, days, project: { descriptor } };
    const decl = doc.north_star.declared;
    const road = decl && decl.kind === 'milestone' ? roadmap || {} : null;
    const m = road && road.data && road.data.summary ? road.data.summary.milestone : null;
    const due = m && m.due ? m.due : null;
    const dom = domain(doc, due, today);
    const ax = axis(dom, width, today);
    const dueT = due ? dayStart(due) + DAY / 2 : null;
    const rows = (doc.leading || []).map((l) => leadingRow(l, ax, dueT)).join('');
    return `<div class="pg-card pg-chart" data-testid="vt-project-chart">${lagging(doc, ax, dueT, road)}
      <div class="pg-crow head"><div class="pg-lab"><div class="pg-h">Track KPIs <span class="faint">· leading, each on its own range</span></div></div><div></div></div>
      ${rows || '<div class="pg-crow"><div class="pg-lab faint">No tracks in this project.</div><div></div></div>'}
      <div class="pg-crow axis"><div class="pg-lab"></div><div class="pg-pc">${axisRow(ax, dueT)}</div></div>
      <div class="pg-note">One time axis: week lines, the blue line is today${dueT != null ? ', the solid line the milestone due date' : ''}. A gap in a line is a reading that was not taken, never a zero.</div></div>`;
  };
})();
