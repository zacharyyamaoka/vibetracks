/* Vibe Tracks · the live KPI chart: a KPI read like a system monitor (2026-10-28).

   Zach, 2026-10-28, on ClaudeParty's track page: "I don't like these chart designs at all the X axis etc are not clear
   I already gave that feedback, but also the data is now stale!!!!. These graphs should feel like system monitor in
   that sense that they are like real time" and "why are the KPIs here not automatically updating?".

   <vt-kpi-live>: one KPI on a real time axis that ends at now.
   - The x axis is time with labelled ticks: hours under two days, day names under two weeks, dates beyond. A KPI its
     producer buckets by day (unit_of_iteration: day) is drawn in UTC days, as the producer counts them, and says so
     under the chart: a day stamped 00:00Z is never shown as "Oct 26, 5 PM" in Vancouver.
   - A "now" line at the right; ranges 1 h · 24 h · 7 d · 30 d · All, relative to now. Default 7 d; 24 h when the series
     is sub-daily (a cadence under a day, or three readings in the last 24 h): then it is drawn as a strip chart.
   - The running value (labels.partial, PEP 0015) is hollow at the end of a dashed segment, labelled "today so far · as
     of HH:MM".
   - "updated N s/min ago" ticks every second, from vt state's freshness (kpis[].fresh); amber only when vt state says
     late or stale (the calm-UI rule: no amber or red decoration otherwise), and the gap since the last write is shaded.
   - The y axis names its unit and starts at zero for counts and durations; a share stays within 0-100 %.
   - A crosshair with the exact value and time; redraws in place on the page's 10 s poll (one ECharts instance, no
     animation, the range kept).
   Nothing is computed here that vt state did not (P6): the points are the producer's rows (settled: the last line of a
   running value wins, VT.live.settle), the freshness is vt state's. Plain script; VT.kpi (kpi-chart.js) is read at call
   time, for its ECharts loader, its points and its number formatter. */
(function () {
  'use strict';
  const VT = (window.VT = window.VT || {});
  const L = (VT.live = VT.live || {});
  const MIN = 60000, HOUR = 3600000, DAY = 86400000;
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const num = (v) => typeof v === 'number' && isFinite(v);
  const ms = (t) => { const v = Date.parse(t); return isNaN(v) ? null : v; };
  const WD = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
  const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const pad2 = (n) => String(n).padStart(2, '0');

  /** [key, label, span in ms (null: every reading)] */
  L.RANGES = [['1h', '1 h', HOUR], ['24h', '24 h', DAY], ['7d', '7 d', 7 * DAY], ['30d', '30 d', 30 * DAY], ['all', 'All', null]];
  L.now = () => Date.now();

  // ------------------------------------------------------------------ the running value (PEP 0015 §1)
  L.isPartial = (p) => !!(p && p.labels && p.labels.partial === true);
  L.asOf = (p) => (p && p.labels && typeof p.labels.as_of === 'string' ? p.labels.as_of : null);
  /** The series with each running value replaced by its newest line: for a key (kpi, instant, slice, role) with any
   *  partial line, only that key's last line stays, at its own position; other keys are untouched. The same rule as
   *  vt state's rules.settle, so the chart draws the points vt state counted. */
  L.settle = function settle(lines) {
    const keyOf = (p) => { const t = ms(p && p.t); return t == null ? null : JSON.stringify([p.kpi, t, p.slice && Object.keys(p.slice).length ? sortKeys(p.slice) : null, (p.labels || {}).role == null ? null : p.labels.role]); };
    const keys = lines.map(keyOf);
    const running = new Set();
    lines.forEach((p, i) => { if (keys[i] != null && L.isPartial(p)) running.add(keys[i]); });
    if (!running.size) return lines;
    const last = {};
    keys.forEach((k, i) => { if (running.has(k)) last[k] = i; });
    return lines.filter((p, i) => !running.has(keys[i]) || last[keys[i]] === i);
  };
  function sortKeys(o) { const out = {}; Object.keys(o).sort().forEach((k) => { out[k] = o[k]; }); return out; }

  // ------------------------------------------------------------------ words: ages, clocks, ticks
  /** "12 s ago", "3 min ago", "2 h ago", "3 d ago" (floored; "just now" under 5 s). */
  L.ago = function ago(t, now) {
    const at = typeof t === 'number' ? t : ms(t);
    if (at == null) return '';
    const s = Math.max(0, Math.floor(((now == null ? L.now() : now) - at) / 1000));
    if (s < 5) return 'just now';
    if (s < 60) return `${s} s ago`;
    if (s < 3600) return `${Math.floor(s / 60)} min ago`;
    if (s < 2 * 86400) return `${Math.floor(s / 3600)} h ago`;
    return `${Math.floor(s / 86400)} d ago`;
  };
  /** Local HH:MM of a time. */
  L.clock = (t) => { const d = new Date(typeof t === 'number' ? t : ms(t)); return isNaN(d) ? '' : `${pad2(d.getHours())}:${pad2(d.getMinutes())}`; };
  const parts = (v, utc) => { const d = new Date(v); return utc ? { y: d.getUTCFullYear(), mo: d.getUTCMonth(), d: d.getUTCDate(), wd: d.getUTCDay(), h: d.getUTCHours(), mi: d.getUTCMinutes() }
    : { y: d.getFullYear(), mo: d.getMonth(), d: d.getDate(), wd: d.getDay(), h: d.getHours(), mi: d.getMinutes() }; };
  /** An x tick's label for a visible span: hours under two days (a midnight names its day), day names under 16 days,
   *  dates beyond. WHY (Zach, Oct 28: "the X axis etc are not clear"): the hero's x was the reading's order, 1 2 3. */
  L.tick = function tick(v, span, utc) {
    const p = parts(v, utc);
    const midnight = p.h === 0 && p.mi === 0;
    if (span <= 2 * DAY) return midnight ? `${WD[p.wd]} ${p.d}` : `${pad2(p.h)}:${pad2(p.mi)}`;
    if (span <= 16 * DAY) return midnight ? `${WD[p.wd]} ${p.d}` : `${pad2(p.h)}:${pad2(p.mi)}`;
    return p.d === 1 && p.mo === 0 ? `${MON[p.mo]} ${p.y}` : `${MON[p.mo]} ${p.d}`;
  };
  /** A reading's time in a hover: "Tue Oct 28, 08:51", or for a day bucket "Tue Oct 27 (UTC day)". */
  L.when = function when(v, day) {
    const p = parts(v, !!day);
    return day ? `${WD[p.wd]} ${MON[p.mo]} ${p.d} (UTC day)` : `${WD[p.wd]} ${MON[p.mo]} ${p.d}, ${pad2(p.h)}:${pad2(p.mi)}`;
  };

  // ------------------------------------------------------------------ the frame
  /** Whether a KPI's history is sub-daily: at least three finished readings in the last 24 h. WHY the readings and
   *  never the producer's cadence: a per-day KPI written every 15 min (ClaudeParty's blocked minutes) is still one
   *  reading a day, and 24 h of it is one point. */
  L.subDaily = function subDaily(points, fresh, now) {
    const cut = (now == null ? L.now() : now) - DAY;
    return points.filter((p) => !L.isPartial(p) && (ms(p.t) || 0) >= cut).length >= 3;
  };
  L.defaultRange = (points, fresh, now) => (L.subDaily(points, fresh, now) ? '24h' : '7d');
  /** [lo, hi] of the x axis for a range: now minus the span to now (a little past it, so the now line shows); All
   *  starts at the first reading. */
  L.frame = function frame(range, points, now, utc) {
    const r = L.RANGES.find((x) => x[0] === range) || L.RANGES[2];
    const first = Math.min(...points.map((p) => ms(p.t)).filter(num), now);
    // WHY floored to a whole hour (under two days) or a whole day (beyond): the axis's first label is then a clock time
    // or a day name like every other, never "16:30" opening a week
    const raw = r[2] == null ? first : now - r[2];
    const lo = L.floor(raw, (r[2] == null ? now - first : r[2]) <= 2 * DAY ? HOUR : DAY, utc);
    const span = Math.max(HOUR, now - lo);
    return { lo, hi: Math.round((now + span * 0.03) / MIN) * MIN, span };
  };
  /** A time floored to a whole hour or a whole day (a UTC day or a local one). */
  L.floor = function floor(t, unit, utc) {
    const d = new Date(t);
    if (unit === HOUR) { d.setUTCMinutes(0, 0, 0); return d.getTime(); }
    if (utc) return Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate());
    return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  };
  const DURATION = new Set(['min', 'mins', 'minute', 'minutes', 's', 'sec', 'secs', 'second', 'seconds', 'ms', 'h', 'hr', 'hours', 'd', 'days']);
  /** Whether the y axis starts at zero: a count or a duration of non-negative readings (a y axis that does not lie). */
  L.zeroBased = function zeroBased(kpi, values) {
    if (!values.length || values.some((v) => v < 0)) return false;
    const unit = String((kpi && kpi.unit) || '').trim().toLowerCase();
    if (kpi && kpi.format === 'percent') return false;
    return !unit || unit === 'count' || DURATION.has(unit) || /^(#|n|runs?|incidents?|moves?|chats?|agents?|items?|tests?|checks?|errors?|sessions?)$/.test(unit);
  };
  /** The freshness words beside a KPI: {text, tone ('' | late | stale), title}. vt state's kpis[].fresh decides the
   *  tone; the page only ages the time it names. */
  L.freshWords = function freshWords(fresh, latest, now) {
    const t = (fresh && fresh.last_write) || (latest && (latest.as_of || latest.t)) || null;
    if (!t) return null;
    const state = fresh && (fresh.state === 'late' || fresh.state === 'stale') ? fresh.state : '';
    const c = fresh && num(fresh.cadence_s) ? fresh.cadence_s : null;
    const expect = c == null ? (state ? 'daily' : '') : c === 86400 ? 'daily' : c < 3600 ? `every ${Math.round(c / 60)} min` : `every ${Math.round(c / 3600)} h`;
    return { t, tone: state, pre: state ? `${state} · updated ` : 'updated ', post: state && expect ? ` · expected ${expect}` : '',
      text: `${state ? `${state} · ` : ''}updated ${L.ago(t, now)}${state && expect ? ` · expected ${expect}` : ''}`,
      title: `the producer last wrote at ${new Date(ms(t)).toLocaleString()}${expect ? ` (expected ${expect})` : ''}` };
  };
  /** The "updated N ago" span: its text ticks every second (L.tickAges), the element itself is never re-rendered. */
  L.agoHtml = function agoHtml(fresh, latest, extraClass) {
    const w = L.freshWords(fresh, latest);
    if (!w) return '';
    L.startTicking();
    return `<span class="vt-ago${extraClass ? ` ${extraClass}` : ''}" data-testid="vt-ago" data-vt-ago="${esc(w.t)}" data-pre="${esc(w.pre)}" data-post="${esc(w.post)}"${w.tone ? ` data-tone="${w.tone}"` : ''} title="${esc(w.title)}">${esc(w.text)}</span>`;
  };
  L.tickAges = function tickAges(root) {
    const now = L.now();
    for (const el of (root || document).querySelectorAll('[data-vt-ago]')) {
      const text = `${el.dataset.pre || ''}${L.ago(el.dataset.vtAgo, now)}${el.dataset.post || ''}`;
      if (el.textContent !== text) el.textContent = text;
    }
  };
  let ticker = null;
  L.startTicking = () => { if (!ticker && typeof setInterval === 'function') ticker = setInterval(() => L.tickAges(), 1000); };

  function theme(el) {
    const cs = getComputedStyle(el);
    const v = (name, fb) => (cs.getPropertyValue(name) || '').trim() || fb;
    return { ink: v('--ink', '#0b0b0b'), ink2: v('--ink-2', '#52514e'), ink3: v('--ink-3', '#898781'), line: v('--line', 'rgba(11,11,11,.1)'),
      surface: v('--surface', '#fff'), accent: v('--accent', '#2a78d6'), warn: v('--warn', '#fab219'), warnInk: v('--warn-ink', '#734500'),
      font: cs.fontFamily || 'system-ui', series: [1, 2, 3, 4, 5, 6, 7, 8].map((i) => v(`--vt-series-${i}`, ''))
        .map((c, i) => c || ['#2a78d6', '#eb6834', '#1baf7a', '#eda100', '#e87ba4', '#008300', '#6250d6', '#e34948'][i]) };
  }

  // ------------------------------------------------------------------ the model: what one chart draws
  /** {kpi, lines: [{name, slot, pts: [{x, v, p, partial}]}], latest, fresh, day, sub} from the KPI doc (kpi-chart.js
   *  assemble) for one KPI. A lines KPI (VT-076) is one series per line; otherwise one series of its whole points. */
  L.model = function model(doc, id, now) {
    const K = VT.kpi;
    const kpi = (K && K.byId(doc)[id]) || { id, title: id };
    const s = (doc.summary || {})[id] || {};
    const drawn = K ? K.pointsOf(doc, id) : { points: [] };
    const lines = K && K.linesOf ? K.linesOf(doc, id) : null;
    const toPt = (p) => ({ x: ms(p.t), v: num(p.value) ? p.value : null, p, partial: L.isPartial(p) });
    let out;
    if (lines && lines.length) {
      out = lines.map((l) => ({ name: l.name, slot: l.slot, pts: drawn.points.filter((p) => p.line === l.slot).map(toPt).filter((q) => q.x != null).sort((a, b) => a.x - b.x) }));
    } else {
      const counts = (p) => !(kpi.headline_role) || (p.labels || {}).role === kpi.headline_role;
      out = [{ name: kpi.title || id, slot: 0, pts: drawn.points.filter((p) => p.line == null && counts(p)).map(toPt).filter((q) => q.x != null).sort((a, b) => a.x - b.x) }];
    }
    const all = out.flatMap((l) => l.pts.map((q) => q.p));
    return { kpi, lines: out, latest: s.latest || null, fresh: s.fresh || null, day: kpi.unit_of_iteration === 'day',
      sub: kpi.unit_of_iteration !== 'day' && L.subDaily(all, s.fresh, now), points: all };
  };

  // ------------------------------------------------------------------ the ECharts option
  L.option = function option(m, range, now, th, opts) {
    opts = opts || {};
    const fmt = (v) => (VT.fmtKpi ? VT.fmtKpi(v, m.kpi) : String(v));
    const { lo, hi, span } = L.frame(range, m.points, now, m.day);
    const utc = m.day;
    const values = [];
    const many = m.lines.length > 1;
    const series = [];
    let partialLabelled = false;
    m.lines.forEach((l, i) => {
      // in the window, plus the reading just before it (so the line enters from the left edge)
      const before = l.pts.filter((q) => q.x < lo);
      const inside = l.pts.filter((q) => q.x >= lo);
      const pts = (before.length ? [before[before.length - 1]] : []).concat(inside);
      const solid = pts.filter((q) => !q.partial);
      const run = pts.filter((q) => q.partial);
      pts.forEach((q) => { if (q.v != null && q.x >= lo) values.push(q.v); });
      const color = many ? th.series[l.slot % th.series.length] : th.accent;
      const dense = solid.length > 48;
      const item = (q) => ({ value: [q.x, q.v], p: q.p, line: l.name });
      series.push({ type: 'line', name: l.name, id: `m:${l.slot}`, data: solid.map(item), showSymbol: !dense, symbol: 'circle', symbolSize: 6, connectNulls: false,
        lineStyle: { width: 2, color }, itemStyle: { color, borderColor: th.surface, borderWidth: 1 },
        areaStyle: m.sub && !many ? { color, opacity: 0.1 } : undefined, emphasis: { disabled: true }, z: 3 });
      // the running value: hollow, at the end of a dashed segment from the last finished reading
      const last = run[run.length - 1];
      if (last && last.v != null) {
        const from = solid.length ? solid[solid.length - 1] : null;
        // the full words ("today so far · as of HH:MM") are the legend's; on the plot a short tag, above the point in the
        // lower half and below it in the upper half, so it never sits on the x labels or on the line coming down to it
        const label = !partialLabelled ? 'today so far' : '';
        const top = Math.max(...l.pts.map((q) => (q.v == null ? -Infinity : q.v)));
        const where = last.v <= top / 2 ? 'top' : 'bottom';
        partialLabelled = true;
        series.push({ type: 'line', name: `${l.name} (today so far)`, id: `p:${l.slot}`, z: 4, emphasis: { disabled: true },
          data: (from ? [{ value: [from.x, from.v], symbol: 'none', p: from.p, line: l.name }] : []).concat([{ value: [last.x, last.v], p: last.p, line: l.name, partial: true,
            symbol: 'circle', symbolSize: 10, itemStyle: { color: th.surface, borderColor: color, borderWidth: 2 },
            label: { show: !!label, formatter: label, position: where, distance: 10, align: 'left', offset: [-6, 0], color: th.ink2, fontFamily: th.font, fontSize: 11 } }]),
          lineStyle: { width: 2, type: [5, 4], color }, itemStyle: { color: th.surface, borderColor: color, borderWidth: 2 }, showSymbol: true, symbol: 'none' });
      }
    });
    const zero = L.zeroBased(m.kpi, values);
    const share = VT.kpi && VT.kpi.isShare ? VT.kpi.isShare({ kpi: m.kpi, pts: values.map((v) => ({ v })), gates: [], lines: [], target: num(m.kpi.target) ? m.kpi.target : null }) : false;
    const target = num(m.kpi.target) ? m.kpi.target : null;
    const marks = [{ xAxis: now, label: { show: true, formatter: 'now', position: 'end', color: th.ink3, fontFamily: th.font, fontSize: 11 }, lineStyle: { color: th.ink3, type: 'solid', width: 1 } }];
    if (target != null) marks.push({ yAxis: target, label: { show: true, formatter: `target ${fmt(target)}`, position: 'insideEndTop', color: th.ink3, fontFamily: th.font, fontSize: 11 }, lineStyle: { color: th.ink3, type: [2, 3], width: 1 } });
    const lw = m.fresh && (m.fresh.state === 'late' || m.fresh.state === 'stale') ? ms(m.fresh.last_write) : null;
    const host = series[0] || { type: 'line', id: 'm:none', data: [] };
    if (!series.length) series.push(host);
    host.markLine = { silent: true, symbol: 'none', animation: false, data: marks };
    if (lw != null && lw < now) {
      host.markArea = { silent: true, animation: false, itemStyle: { color: th.warn, opacity: 0.08 },
        label: { show: true, position: 'insideTop', color: th.warnInk, fontFamily: th.font, fontSize: 11, formatter: `no update since ${L.when(lw, false)}` },
        data: [[{ xAxis: Math.max(lw, lo) }, { xAxis: now }]] };
    }
    const unitName = m.kpi.format === 'percent' ? '%' : (m.kpi.unit && m.kpi.unit !== 'count' ? m.kpi.unit : '');
    const axisText = { color: th.ink3, fontFamily: th.font, fontSize: 11 };
    return {
      animation: false, useUTC: utc, textStyle: { fontFamily: th.font },
      grid: { left: 8, right: opts.narrow ? 20 : 28, top: 30, bottom: 6, containLabel: true },
      xAxis: { type: 'time', min: lo, max: hi, minInterval: span <= 3 * HOUR ? 5 * MIN : span <= 2 * DAY ? HOUR : DAY, splitNumber: opts.narrow ? 4 : 7,
        axisLine: { lineStyle: { color: th.line } }, axisTick: { show: true, lineStyle: { color: th.line } },
        splitLine: { show: true, lineStyle: { color: th.line, opacity: 0.6 } },
        axisLabel: Object.assign({ formatter: (v) => L.tick(v, span, utc), hideOverlap: true, showMinLabel: false, showMaxLabel: false }, axisText),
        axisPointer: { label: { formatter: (p) => L.when(p.value, utc && span > 2 * DAY) } } },
      yAxis: { type: 'value', name: unitName, nameLocation: 'end', nameGap: 10, nameTextStyle: Object.assign({ align: 'left' }, axisText),
        min: zero || share ? 0 : undefined, max: share ? 1 : undefined, scale: !zero && !share, splitNumber: 4,
        axisLine: { show: false }, axisTick: { show: false }, splitLine: { lineStyle: { color: th.line } },
        axisLabel: Object.assign({ formatter: (v) => fmt(v) }, axisText), axisPointer: { label: { formatter: (p) => fmt(p.value) } } },
      tooltip: { trigger: 'axis', confine: true, backgroundColor: th.surface, borderColor: th.line, textStyle: { color: th.ink, fontFamily: th.font, fontSize: 12 },
        axisPointer: { type: 'cross', lineStyle: { color: th.ink3, width: 1 }, crossStyle: { color: th.ink3, width: 1 }, label: { backgroundColor: th.ink2, fontFamily: th.font, fontSize: 11 } },
        formatter: (params) => tipHtml(params, m, utc, fmt, th) },
      series,
    };
  };
  function tipHtml(params, m, utc, fmt, th) {
    const list = (Array.isArray(params) ? params : [params]).filter((x) => x && x.data && x.data.p);
    if (!list.length) return '';
    const seen = new Set();
    const rows = [];
    for (const x of list) {
      const key = `${x.data.line}@${x.data.value[0]}`;
      if (seen.has(key)) continue;
      seen.add(key);
      const p = x.data.p;
      const partial = L.isPartial(p);
      const v = num(x.data.value[1]) ? `<b>${esc(fmt(x.data.value[1]))}</b>${m.kpi.unit && m.kpi.format !== 'percent' && m.kpi.unit !== 'count' ? ` ${esc(m.kpi.unit)}` : ''}` : '<i>not measured</i>';
      const what = partial ? `today so far · as of ${esc(L.clock(L.asOf(p) || p.t))}` : esc(p.status || 'measured');
      rows.push(`<div class="vt-live-tip-r"><span class="vt-live-key" style="background:${esc(x.color)}"></span>${v} <span style="color:${esc(th.ink3)}">${m.lines.length > 1 ? `${esc(x.data.line)} · ` : ''}${what}</span></div>`);
    }
    const t = list[0].data.value[0];
    return `<div class="vt-live-tip"><div style="color:${esc(th.ink2)}">${esc(L.when(t, utc))}</div>${rows.join('')}</div>`;
  }

  // ------------------------------------------------------------------ <vt-kpi-live>
  /* el.show(doc, kpiId, {height, compact}): draws (or redraws in place) one KPI. State for checks: data-state
     (loading | ready | empty | error), data-range, data-points (readings drawn), data-partial (true when the running
     value is drawn), data-freshness; el.chart is the ECharts instance, el.option the last option set. */
  const ranges = {};                                  // the range picked per KPI, kept across re-renders
  class VtKpiLive extends HTMLElement {
    connectedCallback() {
      if (!this._built) {
        this._built = true;
        this.classList.add('vt-live');
        this.innerHTML = '<div class="vt-live-bar"><span class="seg vt-live-ranges" role="group" aria-label="Time range"></span><span class="vt-live-legend"></span><span class="vt-live-fresh"></span></div>'
          + '<div class="vt-live-plot"><div class="vt-live-canvas"></div><p class="vt-live-empty faint" hidden></p></div><p class="vt-live-cap faint"></p>';
        this.addEventListener('click', (ev) => {
          const b = ev.target.closest('[data-live-range]');
          if (!b) return;
          ev.stopPropagation();
          ranges[this._id] = b.dataset.liveRange;
          this._draw(true);
        });
        this._ro = new ResizeObserver(() => { if (this.chart && !this.chart.isDisposed()) this.chart.resize(); });
        this._ro.observe(this);
      }
      // the now line moves on its own between the page's polls
      if (!this._clock) this._clock = setInterval(() => this._draw(false), 30000);
      if (this._doc) this._draw(true);
    }
    disconnectedCallback() { clearInterval(this._clock); this._clock = null; }
    show(doc, id, opts) {
      this._doc = doc; this._id = id; this._opts = Object.assign({}, opts || {});
      this._draw(false);
    }
    get range() { return this._range; }
    _draw(force) {
      if (!this._doc || !this.isConnected) return;
      const now = L.now();
      const m = L.model(this._doc, this._id, now);
      const range = ranges[this._id] || (m.sub ? '24h' : '7d');
      this._range = range;
      this.dataset.range = range;
      const width = this.clientWidth || 600;
      // keep-alive: the same readings, range, freshness, width and minute draw nothing new (no flicker on the poll)
      const key = JSON.stringify([this._id, range, m.points.length, m.points.map((p) => p.t + ':' + p.value).slice(-3), m.fresh, Math.floor(now / 30000), width]);
      if (!force && key === this._key) return;
      this._key = key;
      this.querySelector('.vt-live-ranges').innerHTML = L.RANGES.map(([k, label]) => `<button type="button" class="${k === range ? 'on' : ''}" data-live-range="${k}" aria-pressed="${k === range}" data-testid="vt-live-range-${k}">${label}</button>`).join('');
      const fr = this.querySelector('.vt-live-fresh');
      const w = L.freshWords(m.fresh, m.latest, now);
      const html = L.agoHtml(m.fresh, m.latest);
      if (!w) fr.innerHTML = '';
      else if (!fr.firstChild || fr.firstChild.dataset.vtAgo !== w.t || (fr.firstChild.dataset.tone || '') !== w.tone) fr.innerHTML = html;
      this.dataset.freshness = (m.fresh && m.fresh.state) || 'unknown';
      const hasPartial = m.lines.some((l) => l.pts.some((q) => q.partial));
      const partialPt = hasPartial ? m.lines.flatMap((l) => l.pts.filter((q) => q.partial)).pop() : null;
      const partialAsOf = partialPt ? L.asOf(partialPt.p) || partialPt.p.t : null;
      this.dataset.partial = String(hasPartial);
      this.querySelector('.vt-live-legend').innerHTML = `<span><i class="vt-live-dot"></i>${m.sub ? 'reading' : m.day ? 'whole day' : 'reading'}</span>${hasPartial ? `<span data-testid="vt-live-partial"><i class="vt-live-dot hollow"></i><i class="vt-live-dash"></i>today so far · as of ${esc(L.clock(partialAsOf))}</span>` : ''}`;
      this.querySelector('.vt-live-cap').textContent = m.day ? 'x: days in UTC, as the producer counts them; now at the right edge'
        : `x: local time; now at the right edge${m.sub ? ' · a live strip of every reading' : ''}`;
      const { lo } = L.frame(range, m.points, now, m.day);
      const inWin = m.points.filter((p) => (ms(p.t) || 0) >= lo).length;
      this.dataset.points = String(inWin);
      const empty = this.querySelector('.vt-live-empty');
      const newest = Math.max(...m.points.map((p) => ms(p.t) || 0), 0);
      empty.hidden = inWin > 0;
      if (!inWin) empty.textContent = m.points.length ? `No reading in this range: the newest is ${L.ago(newest, now)} (${L.when(newest, m.day)}). Pick a longer range or All.` : 'Not measured yet: no reading.';
      const host = this.querySelector('.vt-live-canvas');
      host.style.height = `${this._opts.height || 220}px`;
      const th = theme(this);
      (VT.kpi && VT.kpi.echarts ? VT.kpi.echarts() : Promise.reject(new Error('kpi-chart.js is not loaded'))).then((echarts) => {
        if (!this.isConnected) return;
        if (!this.chart || this.chart.isDisposed()) this.chart = echarts.init(host, null, { renderer: 'canvas' });
        const opt = (this.option = L.option(m, range, now, th, { narrow: width < 520 }));
        // WHY replaceMerge on series: a range or a partial that comes and goes changes the series list; the rest of the
        // option merges in place, so the poll never re-creates the chart (no flicker, no lost hover)
        this.chart.setOption(opt, { replaceMerge: ['series'], lazyUpdate: false });
        this.dataset.state = inWin ? 'ready' : 'empty';
      }).catch((err) => { this.dataset.state = 'error'; host.textContent = `The chart could not load: ${err.message}`; });
    }
  }
  if (!customElements.get('vt-kpi-live')) customElements.define('vt-kpi-live', VtKpiLive);
  L.ranges = ranges;
}());
