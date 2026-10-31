/* Vibe Tracks on data-ui (docs/peps/0013): the track page's data screens as data-ui views over Vibe Tracks' datasets.

   Zach, 2026-10-26: "data-ui will continue to update… but at least the back end of data-ui, the dataset and .base,
   should be fairly fixed. What we are adding is all just add-on on top!" So the seam is two files per screen, both
   Vibe Tracks': the DATASET this module builds (from the bundle, exactly what the page already reads; nothing is
   computed that vt state did not compute) and the .BASE file beside it (static/track-kpis.base). The kit that draws
   them is vendored whole (static/vendor/data-ui, tools/vendor_data_ui.py) and replaced whole; it is never patched.

   Stage 1, the KPI head of a track's Overview (PEP 0013 §4):
     VT.dui.kpiDataset(doc, track)  -> the vt-dataui-kpis/1 dataset (pure; also runs under node for the tests)
     VT.dui.section(track)          -> {html, ok, doc} | null, the head's HTML (kept slots; VT.kpi.section calls it)
     VT.dui.after(main, track)      -> after a render: each <data-views> into its kept host, fed when the doc moved

   The dataset, row by row (one row = one reading of one card; the contract is PEP 0013 §2 and
   tests/test_dataui_contract.py):
     id, track, section ("own", or vt state's group: "Tests"), order (1 … N within the card: the history's x), card (1, 2, … in the head's order; its label is the
     KPI's title through properties.card.labels), kpi, label, level, role ("lead" for the headline's readings, else
     "driver"), line (a VT-076 line's value, else null), t (ISO time), value (a rich cell: {value, unit, basis, n, asOf,
     source, note, why}), v (the same number, plain, for the history chart), better ("higher" | "lower"), base_7d (on
     the card's newest row only: the value 7 days ago that vt state's change is from), mark ("filled" | "hollow", the
     producer catalog's own rule: marks.hollow_by and the estimate statuses), trust, lane, sha, event, target.
   Rules it keeps, each from the classic head (kpi-chart.js headOf), so the numbers mean what they meant:
     - the card's number is vt state's latest (contract D 3), never the newest row drawn: readings newer than it (a
       candidate, a lane run) are left out of the card, and the newest row carries vt state's own value;
     - the delta is vt state's 7-day change (V-07), as value − base_7d, never "since the previous reading";
     - "computed from N runs" is latest.runs, never latest.n (V-01); n is said on hover;
     - a reading that is not measured is "—" with its reason, never 0; a null is a gap in the history;
     - a percent KPI (catalog format: percent, a share in [0, 1]) is written in percent with unit "%" (the share,
       exact, on hover), so a change reads in points, as before;
     - float noise is not a stored digit: x is written as Number(x.toPrecision(12)) (0.1 + 0.2 -> 0.3). */
(function (root) {
  'use strict';
  const VT = (root.VT = root.VT || {});
  const HOLLOW_STATUS = new Set(['estimate', 'stand-in']);
  const BASIS = { measured: 'measured', sealed: 'measured', estimate: 'estimate', 'stand-in': 'stand-in', claimed: 'claimed' };
  const num = (v) => typeof v === 'number' && isFinite(v);
  const ms = (t) => { const v = Date.parse(t); return isNaN(v) ? null : v; };
  /** x without binary float noise: 12 significant digits keep every digit a producer writes (they write ≤ 10). */
  const clean = (x) => (num(x) ? Number(x.toPrecision(12)) : x);
  const whole = (p) => !p.slice || !Object.keys(p.slice).length;
  const isRef = (p) => ((p.labels || {}).role === 'reference');
  const countsFor = (kpi, p) => !(kpi && kpi.headline_role) || (p.labels || {}).role === kpi.headline_role;
  const betterOf = (kpi) => (kpi && (kpi.direction === 'lower' || kpi.direction === 'min') ? 'lower' : 'higher');
  const pct = (kpi) => !!(kpi && kpi.format === 'percent');

  /** The head's cards of one section, in the classic head's order: the headline (vt state's, else the first L0, else
   *  the first L1), then the other L0 and L1 KPIs in the catalog's order. Level 2 stays a folded list (not a card). */
  function cardsOf(kpis, track, group) {
    const mine = kpis.filter((k) => (group ? k.group === group : !k.group));
    const l0 = mine.filter((k) => k.level === 0), l1 = mine.filter((k) => k.level === 1);
    const hk = track && track.headline && !track.headline.track ? track.headline.kpi : null;
    const lead = mine.find((k) => k.id === hk && (k.level === 0 || k.level === 1)) || l0[0] || l1[0];
    if (!lead) return [];
    return [lead].concat(l0.concat(l1).filter((k) => k !== lead));
  }

  /** The vt-dataui-kpis/1 dataset of a track's KPI head (docs/peps/0013 §2). `doc` is kpi-chart.js's assembled
   *  document ({catalog: {kpis, marks}, series, summary}); `track` is the state.json summary (its headline).
   *  `opts.only` (PEP 0014, the Overview's landing): exactly these KPIs, in this order, instead of the head's sections:
   *  [{id, role, extra}], each card's rows carrying `extra` (its layout group) as columns; without it, unchanged. */
  function kpiDataset(doc, track, opts) {
    const kpis = ((doc && doc.catalog && doc.catalog.kpis) || []).filter((k) => k && k.id);
    const marks = (doc && doc.catalog && doc.catalog.marks) || {};
    const hollowBy = marks.hollow_by || null;
    const summary = (doc && doc.summary) || {};
    const series = ((doc && doc.series) || []).filter((p) => p && p.kpi && !isRef(p));
    const groups = [...new Set(kpis.map((k) => k.group).filter((g) => typeof g === 'string' && g))];
    const sections = [[null, 'own']].concat(groups.map((g) => [g, g]));
    const rows = [], labels = {}, cards = [];
    const newest = series.reduce((a, p) => Math.max(a, ms(p.t) || 0), 0);
    const fallbackT = newest ? new Date(newest).toISOString() : null;
    let card = 0;
    const hollowOf = (p) => HOLLOW_STATUS.has(p.status) || !!(hollowBy && (hollowBy.values || []).includes((p.labels || {})[hollowBy.label]));
    const scale = (kpi, v) => (num(v) ? clean(pct(kpi) ? v * 100 : v) : null);
    const unitOf = (kpi) => (pct(kpi) ? '%' : kpi.unit === 'count' ? '' : kpi.unit || '');

    /** One card's rows: `points` are its readings (whole, counted, oldest first), `latest` vt state's. */
    function pushCard(kpi, section, role, label, line, points, latest, change, why, extra) {
      card += 1;
      labels[card] = label;
      cards.push({ card, kpi: kpi.id, section, label, line });
      const unit = unitOf(kpi);
      const latestMs = latest && latest.t ? ms(latest.t) : null;
      // WHY up to vt state's latest (contract D 3): the card says vt state's number; a newer row would replace it
      const kept = points.filter((p) => latestMs == null || (ms(p.t) || 0) <= latestMs);
      const base = Object.assign({
        track: track ? track.id : null, section, card, kpi: kpi.id, label, level: kpi.level == null ? null : kpi.level,
        role, line: line == null ? null : String(line), better: betterOf(kpi), target: num(kpi.target) ? scale(kpi, kpi.target) : null,
      }, extra || {});
      const out = kept.map((p, i) => {
        const v = scale(kpi, num(p.value) ? p.value : null);
        const labelsOf = p.labels || {};
        const src = p.source || {};
        const cell = { value: v, unit: unit || undefined, basis: BASIS[p.status] || undefined, asOf: p.t,
          source: [kpi.folder, src.code_sha].filter(Boolean).join(' · ') || undefined };
        if (v == null) cell.why = p.status === 'not_measured' ? `not measured${labelsOf.why ? `: ${labelsOf.why}` : ''}` : 'not measured';
        return Object.assign({}, base, {
          id: `${base.track}:${kpi.id}${line == null ? '' : `@${line}`}:${String(i).padStart(4, '0')}`,
          t: p.t, value: cell, v, base_7d: null, mark: hollowOf(p) ? 'hollow' : 'filled',
          trust: labelsOf.trust == null ? null : String(labelsOf.trust), lane: labelsOf.lane == null ? null : String(labelsOf.lane),
          sha: src.code_sha ? String(src.code_sha).slice(0, 8) : null, event: labelsOf.event == null ? null : String(labelsOf.event),
          _point: p,
        });
      });
      // the newest row IS vt state's latest: its value, status, runs and time, whatever the series row said
      let last = latestMs == null ? null : out.filter((r) => ms(r.t) === latestMs).pop() || null;
      if (latest && num(latest.value)) {
        if (!last) {
          last = Object.assign({}, base, { id: `${base.track}:${kpi.id}${line == null ? '' : `@${line}`}:latest`, t: latest.t, v: null,
            value: {}, base_7d: null, mark: HOLLOW_STATUS.has(latest.status) ? 'hollow' : 'filled', trust: null, lane: null, sha: null, event: null });
          out.push(last);
        }
        const v = scale(kpi, latest.value);
        const notes = [];
        if (num(latest.n)) notes.push(`n = ${latest.n} (the sample behind this reading)`);
        if (pct(kpi)) notes.push(`stored as ${clean(latest.value)} (a share)`);
        if (last.mark === 'hollow' && last.trust && hollowBy && hollowBy.label === 'trust') notes.push(`${last.trust}: ${(marks.legend || {}).hollow || 'read with care'}`);
        last.v = v;
        last.value = { value: v, unit: unit || undefined, basis: BASIS[latest.status] || undefined, asOf: latest.t,
          source: (last.value && last.value.source) || kpi.folder || undefined, note: notes.join('; ') || undefined };
        // WHY runs and never n (V-01): "computed from N runs" counts runs; a bundle without runs says no count at all
        if (num(latest.runs)) last.value.n = latest.runs;
        last.mark = HOLLOW_STATUS.has(latest.status) || last.mark === 'hollow' ? 'hollow' : 'filled';
        if (num(change)) last.base_7d = clean(v - scale(kpi, change));
        out.sort((a, b) => (ms(a.t) || 0) - (ms(b.t) || 0));
      } else {
        // not measured: one row, newest, "—" with its reason (never 0, never a blank)
        out.push(Object.assign({}, base, { id: `${base.track}:${kpi.id}${line == null ? '' : `@${line}`}:none`,
          t: (out.length ? out[out.length - 1].t : null) || fallbackT || '1970-01-01T00:00:00Z', v: null,
          value: { value: null, why: why || 'not measured: no reading yet' }, base_7d: null, mark: 'filled', trust: null, lane: null, sha: null, event: null }));
      }
      // `order`: the reading's place in the card's history, 1 … N (the history's x, as the classic chart's run order: a
      // quiet afternoon and a busy evening each get one step per reading, never a stretch of empty wall time)
      out.forEach((r, i) => { delete r._point; r.order = i + 1; rows.push(r); });
    }

    /** One KPI's cards: one, or one per line for a VT-076 lines KPI with no whole number. */
    function pushKpi(kpi, section, role, extra) {
      const s = summary[kpi.id] || {};
      const latest = s.latest && s.latest.t ? s.latest : null;
      const lines = s.lines_by && Array.isArray(s.lines) ? s.lines : null;
      if (lines && !(latest && num(latest.value))) {
        // VT-076: a lines KPI with no whole number is one card per line, each with its own latest and 7-day change
        for (const l of lines) {
          const pts = (Array.isArray(l.points) ? l.points : []).map((q) => ({ t: q.t, value: q.value, status: q.status || 'measured' }))
            .sort((a, b) => (ms(a.t) || 0) - (ms(b.t) || 0));
          pushCard(kpi, section, role, `${kpi.title || kpi.id} · ${l.value}`, l.value, pts,
            l.latest && l.latest.t ? Object.assign({ status: 'measured' }, l.latest) : null, l.change,
            l.why ? `not measured: ${l.why}` : `not measured on ${l.value}`, extra);
        }
        return;
      }
      const pts = series.filter((p) => p.kpi === kpi.id && whole(p) && countsFor(kpi, p)).slice()
        .sort((a, b) => (ms(a.t) || 0) - (ms(b.t) || 0));
      pushCard(kpi, section, role, kpi.title || kpi.id, null, pts, latest, s.change,
        lines ? `not measured as one number: ${lines.length} lines by ${s.lines_by}` : null, extra);
    }

    const only = opts && Array.isArray(opts.only) ? opts.only : null;
    if (only) {
      const byId = {};
      kpis.forEach((k) => { byId[k.id] = k; });
      for (const o of only) if (o && byId[o.id]) pushKpi(byId[o.id], 'own', o.role || 'row', o.extra || null);
    } else {
      for (const [group, section] of sections) {
        cardsOf(kpis, track, group).forEach((kpi, i) => pushKpi(kpi, section, i === 0 && !group ? 'lead' : 'driver', null));
      }
    }
    const extraProps = only ? {
      group: { type: 'text', displayName: 'Group', hidden: true },
      subgroup: { type: 'text', displayName: 'Sub-group', hidden: true },
      hero: { type: 'number', displayName: 'Hero', hidden: true },
    } : {};

    return {
      id: `vt-kpis:${track ? track.id : 'track'}`,
      title: `${(track && track.title) || 'Track'} · KPIs`,
      titleProperty: 'label',
      properties: Object.assign({}, extraProps, {
        card: { type: 'number', displayName: 'KPI', labels, hidden: true },
        label: { type: 'text', displayName: 'KPI' },
        section: { type: 'text', displayName: 'Section', hidden: true },
        kpi: { type: 'text', displayName: 'KPI id' },
        role: { type: 'text', displayName: 'Role', hidden: true },
        level: { type: 'number', displayName: 'Level' },
        line: { type: 'text', displayName: 'Line' },
        t: { type: 'date', displayName: 'When' },
        order: { type: 'number', displayName: 'Reading', hidden: true },
        value: { type: 'number', displayName: 'Value' },
        v: { type: 'number', displayName: 'Value (plain)', hidden: true },
        better: { type: 'text', displayName: 'Better' },
        base_7d: { type: 'number', displayName: '7 d ago' },
        mark: { type: 'text', displayName: 'Mark' },
        trust: { type: 'text', displayName: 'Machine' },
        lane: { type: 'text', displayName: 'Lane' },
        sha: { type: 'text', displayName: 'Commit' },
        event: { type: 'text', displayName: 'Event' },
        target: { type: 'number', displayName: 'Target', hidden: true },
        track: { type: 'text', displayName: 'Track', hidden: true },
      }),
      rows,
      // not part of data-ui's shape: the host's own index from a card to its KPI (a click opens Vibe Tracks' drill-down)
      cards,
    };
  }

  // ================================================================== PEP 0014: the Overview as a landing page
  // Zach, 2026-10-27: "The overview page should really almost feel like a landing page ... at a glance I kinda want to
  // be able to see like the important KPIs at the top ... Well I feel this entire overview page is almost just like 1
  // dataui dashboard". The KPI part of the Overview is one stock <data-dashboard> over two datasets built here, both
  // pure functions of the bundle: vt-dataui-kpis/1 (above, with `only`) for the hero and the cards, and
  // vt-dataui-kpi-rows/1 (below) for the grouped rows. The ARRANGEMENT is vt state's (the track file's kpi_layout,
  // PEP 0014 §2); a track whose note declares none is arranged as the classic head is (defaultLayout), so nothing here
  // ranks a KPI.

  const slug = (s) => String(s == null ? '' : s).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 40) || 'group';
  const entry = (id) => ({ id, title: null, note: null });

  /** A track with no vibe-kpi-layout, arranged as the classic head (PEP 0013 §2.2's card order, reshaped, never
   *  ranked): the head's lead as the hero; its own L0 and L1 KPIs in one group, each vt state group (Tests) its own;
   *  level 2 and deeper in Other. The same shape as vt state's kpi_layout, with source "default". */
  function defaultLayout(doc, track) {
    const kpis = ((doc && doc.catalog && doc.catalog.kpis) || []).filter((k) => k && k.id);
    const own = cardsOf(kpis, track, null);
    const groups = [];
    if (own.length) groups.push({ key: 'kpis', title: 'KPIs', note: null, kpis: own.map((k) => entry(k.id)), groups: [] });
    for (const g of [...new Set(kpis.map((k) => k.group).filter((x) => typeof x === 'string' && x))]) {
      const list = cardsOf(kpis, track, g);
      if (list.length) groups.push({ key: slug(g), title: g, note: g === 'Tests' ? 'from the spec producer' : null, kpis: list.map((k) => entry(k.id)), groups: [] });
    }
    const placed = new Set(groups.flatMap((g) => g.kpis.map((e) => e.id)));
    const rest = kpis.filter((k) => !placed.has(k.id));
    return { source: 'default', hero: own.length ? [own[0].id] : [], groups,
      other: { key: 'other', title: 'Other', count: rest.length,
        groups: rest.length ? [{ key: 'other/more', title: 'Level 2 and deeper', folder: null, kpis: rest.map((k) => entry(k.id)) }] : [] },
      problems: [] };
  }

  /** Every KPI the layout places, in reading order: [{entry, group, sub, otherGroup}] (groups, their sub-groups, then
   *  Other's sub-groups). The order IS the importance order the note (or the head) gave. */
  function placements(layout) {
    const out = [];
    for (const g of (layout && layout.groups) || []) {
      for (const e of g.kpis || []) out.push({ entry: e, group: g, sub: null });
      for (const s of g.groups || []) for (const e of s.kpis || []) out.push({ entry: e, group: g, sub: s });
    }
    const other = layout && layout.other;
    for (const s of (other && other.groups) || []) for (const e of s.kpis || []) out.push({ entry: e, group: other, sub: s, other: true });
    return out;
  }

  /** vt-dataui-kpi-rows/1 (PEP 0014 §3.2): the grouped rows, one row per header and per KPI, in reading order. A header
   *  row (kind "group" | "subgroup") carries its title and note; a KPI row its number as vt state wrote it (latest,
   *  the 7-day change, the target; a percent in percent as in vt-dataui-kpis/1), its spark (the counted whole points,
   *  oldest first, a null a gap), and for a VT-076 lines KPI each line's latest. A KPI the layout names that no
   *  producer writes is a row with `missing` and its why: "not measured yet", never 0. Nothing is computed that vt
   *  state did not (P6): the change is kpis[].change, the order is the layout's. */
  function kpiRowsDataset(doc, track, layout) {
    const kpis = ((doc && doc.catalog && doc.catalog.kpis) || []).filter((k) => k && k.id);
    const byId = {};
    kpis.forEach((k) => { byId[k.id] = k; });
    const summary = (doc && doc.summary) || {};
    const series = ((doc && doc.series) || []).filter((p) => p && p.kpi && !isRef(p));
    const tid = track ? track.id : 'track';
    const hero = new Set((layout && layout.hero) || []);
    const rows = [];
    const groupLabels = {}, subLabels = {};
    let rank = 0;
    const header = (kind, g, sub, other) => {
      const key = sub ? sub.key : g.key;
      rows.push({ id: `${tid}:${kind}:${key}`, kind, track: tid, kpi: null, label: (sub || g).title, note: (sub || g).note || null,
        group: g.key, subgroup: sub ? sub.key : null, other: !!other, rank: ++rank, hero: 0, missing: false, why: null, level: null,
        value: null, change: null, better: null, unit: null, target: null, spark: null, lines: null, folder: (sub && sub.folder) || null });
    };
    const kpiRow = (e, g, sub, other) => {
      const kpi = byId[e.id];
      const base = { id: `${tid}:kpi:${e.id}`, kind: 'kpi', track: tid, kpi: e.id, group: g.key, subgroup: sub ? sub.key : null,
        other: !!other, rank: ++rank, hero: hero.has(e.id) ? 1 : 0, note: e.note || null, entry_title: e.title || null };
      if (!kpi || e.missing) {
        rows.push(Object.assign(base, { label: e.title || e.id, missing: true, why: e.why || 'not measured yet: no producer of this track writes it',
          level: null, value: { value: null, why: 'not measured yet' }, change: null, better: null, unit: null, target: null, spark: null, lines: null, folder: null }));
        return;
      }
      const s = summary[kpi.id] || {};
      const unit = pct(kpi) ? '%' : kpi.unit === 'count' ? '' : kpi.unit || '';
      const scale = (v) => (num(v) ? clean(pct(kpi) ? v * 100 : v) : null);
      const latest = s.latest && s.latest.t ? s.latest : null;
      let value;
      if (latest && num(latest.value)) {
        value = { value: scale(latest.value), unit: unit || undefined, basis: BASIS[latest.status] || undefined, asOf: latest.t, source: kpi.folder || undefined };
        // PEP 0015: a running value says so beside its number, never passes for a finished day
        if (latest.partial) value.note = `today so far${latest.as_of && VT.live ? ` · as of ${VT.live.clock(latest.as_of)}` : ''}`;
        // WHY runs in the note and never as n (V-01): a row's hover writes a cell's n as "n = N", which reads as the
        // sample size; "computed from N runs" is latest.runs, said as such
        if (num(latest.runs) && !latest.partial) value.note = `computed from ${latest.runs} run${latest.runs === 1 ? '' : 's'}`;
      } else {
        const lines = s.lines_by && Array.isArray(s.lines) ? s.lines : null;
        value = { value: null, why: lines ? `one line per ${s.lines_by}` : 'not measured: no reading yet' };
      }
      const lines = s.lines_by && Array.isArray(s.lines) ? s.lines.map((l) => ({ name: String(l.value),
        value: l.latest && num(l.latest.value) ? scale(l.latest.value) : null, change: num(l.change) ? clean(pct(kpi) ? l.change * 100 : l.change) : null,
        spark: (Array.isArray(l.points) ? l.points : []).slice(-60).map((q) => (num(q.value) ? scale(q.value) : null)) })) : null;
      const pts = series.filter((p) => p.kpi === kpi.id && whole(p) && countsFor(kpi, p)).sort((a, b) => (ms(a.t) || 0) - (ms(b.t) || 0));
      const upto = latest ? ms(latest.t) : null;
      const spark = pts.filter((p) => upto == null || (ms(p.t) || 0) <= upto).slice(-60)
        .map((p) => ({ y: num(p.value) ? scale(p.value) : null, basis: BASIS[p.status] || undefined }));
      rows.push(Object.assign(base, { label: kpi.title || kpi.id, missing: false, why: null, level: kpi.level == null ? null : kpi.level,
        value, change: num(s.change) ? clean(pct(kpi) ? s.change * 100 : s.change) : null, better: betterOf(kpi), unit,
        target: num(kpi.target) ? scale(kpi.target) : null, spark: spark.length ? spark : null, lines, folder: kpi.folder || null,
        // PEP 0015: vt state's freshness and running value, for the row's "updated N ago" and "today so far"
        fresh: s.fresh || null, partial: !!(latest && latest.partial), as_of: latest && latest.partial ? latest.as_of || null : null }));
    };
    for (const g of (layout && layout.groups) || []) {
      groupLabels[g.key] = g.title;
      header('group', g, null, false);
      for (const e of g.kpis || []) kpiRow(e, g, null, false);
      for (const s of g.groups || []) {
        subLabels[s.key] = s.title;
        header('subgroup', g, s, false);
        for (const e of s.kpis || []) kpiRow(e, g, s, false);
      }
    }
    const other = layout && layout.other;
    if (other && other.count) {
      groupLabels[other.key] = other.title;
      header('group', other, null, true);
      for (const s of other.groups || []) {
        subLabels[s.key] = s.title;
        if ((other.groups || []).length > 1) header('subgroup', other, s, true);
        for (const e of s.kpis || []) kpiRow(e, other, s, true);
      }
    }
    return {
      id: `vt-kpi-rows:${tid}`, title: `${(track && track.title) || 'Track'} · KPI rows`, titleProperty: 'label',
      properties: {
        kind: { type: 'text', displayName: 'Kind', hidden: true }, label: { type: 'text', displayName: 'KPI' },
        group: { type: 'text', displayName: 'Group', labels: groupLabels }, subgroup: { type: 'text', displayName: 'Sub-group', labels: subLabels },
        rank: { type: 'number', displayName: 'Order', hidden: true }, hero: { type: 'number', displayName: 'Hero', hidden: true },
        value: { type: 'number', displayName: 'Now', digits: 3 }, change: { type: 'number', displayName: 'Change · 7 d', digits: 3 },
        target: { type: 'number', displayName: 'Target', digits: 3 }, spark: { type: 'list', displayName: 'History' },
        missing: { type: 'boolean', displayName: 'Not measured yet', hidden: true }, kpi: { type: 'text', displayName: 'KPI id', hidden: true },
      },
      rows,
    };
  }

  /** The layout's KPIs for vt-dataui-kpis/1's `only`: every placed KPI a producer writes (not Other's), each with its
   *  group, sub-group and whether it is a hero; role "hero" for the hero's. */
  function onlyOf(layout, withOther) {
    const hero = new Set((layout && layout.hero) || []);
    return placements(layout).filter((p) => (withOther || !p.other) && !p.entry.missing)
      .map((p) => ({ id: p.entry.id, role: hero.has(p.entry.id) ? 'hero' : 'row',
        extra: { group: p.group.key, subgroup: p.sub ? p.sub.key : null, hero: hero.has(p.entry.id) ? 1 : 0 } }));
  }

  /** The order a layout shows, as one string: group and sub-group titles and KPI ids in reading order (Other left out).
   *  Two layouts with one signature draw the same rows: what the page compares a pending drag against the bundle by. */
  function signature(layout) {
    const parts = [];
    for (const g of (layout && layout.groups) || []) {
      parts.push(`#${g.title}`);
      for (const e of g.kpis || []) parts.push(typeof e === 'string' ? e : e.id);
      for (const s of g.groups || []) {
        parts.push(`##${s.title}`);
        for (const e of s.kpis || []) parts.push(typeof e === 'string' ? e : e.id);
      }
    }
    return `${(layout && Array.isArray(layout.hero) ? layout.hero.length : layout && layout.hero != null ? layout.hero : 1)}|${parts.join('|')}`;
  }

  /** The note's vibe-kpi-layout value (vt-track/1) that the rows describe, in their order: what a drag saves. A row in
   *  Other is unlisted; a KPI row keeps the note's own title and note for it (a not-measured-yet name). */
  function layoutValue(rows, heroCount) {
    const groups = [];
    let g = null, s = null;
    for (const r of rows) {
      if (r.other) continue;
      if (r.kind === 'group') { g = { title: r.label }; if (r.note) g.note = r.note; g.kpis = []; groups.push(g); s = null; continue; }
      if (!g) continue;
      if (r.kind === 'subgroup') { s = { title: r.label }; if (r.note) s.note = r.note; s.kpis = []; (g.groups = g.groups || []).push(s); continue; }
      if (r.kind !== 'kpi') continue;
      const item = r.entry_title || r.note ? Object.assign({ id: r.kpi }, r.entry_title ? { title: r.entry_title } : {}, r.note ? { note: r.note } : {}) : r.kpi;
      (s || g).kpis.push(item);
    }
    for (const x of groups) {
      if (!x.kpis.length) delete x.kpis;
      for (const y of x.groups || []) if (!y.kpis.length) delete y.kpis;
    }
    const out = {};
    if (heroCount !== 1) out.hero = heroCount;
    out.groups = groups;
    return out;
  }

  /** The rows a row carries when it moves: a KPI alone; a sub-group with its KPIs; a group with everything to the next
   *  group. */
  function blockOf(rows, at) {
    const kind = rows[at].kind;
    let end = at + 1;
    if (kind === 'group') while (end < rows.length && rows[end].kind !== 'group') end++;
    else if (kind === 'subgroup') while (end < rows.length && rows[end].kind === 'kpi') end++;
    return end;
  }

  /** Moves row `id` (a KPI, or a header with the rows under it) to `target`: {before: <row id>}, {after: <row id>} or
   *  {into: <header row id>} (the end of that header's own KPIs). Returns the new rows (ranks renumbered), or null when
   *  the move changes nothing or makes no sense (a group lands only between groups; nothing lands above the first
   *  group; a header lands only outside Other). A KPI takes the group and sub-group of the header above where it lands;
   *  dropped in Other it leaves the layout. Pure: the rows view calls it on a drop, and the tests on fixtures. */
  function moveRows(rows, id, target) {
    const at = rows.findIndex((r) => r.id === id);
    if (at < 0 || !target) return null;
    const moving = rows[at];
    const end = blockOf(rows, at);
    const block = rows.slice(at, end).map((r) => Object.assign({}, r));
    const ref = target.before || target.after || target.into;
    if (!ref || block.some((r) => r.id === ref)) return null;
    const rest = rows.slice(0, at).concat(rows.slice(end));
    const ri = rest.findIndex((r) => r.id === ref);
    if (ri < 0) return null;
    let to;
    if (target.before) to = ri;
    else if (target.after) to = rest[ri].kind === 'kpi' || moving.kind === 'kpi' ? ri + 1 : blockOf(rest, ri);
    else {
      const head = rest[ri];
      if (head.kind === 'kpi') return null;
      to = ri + 1;
      while (to < rest.length && rest[to].kind === 'kpi') to++;
      if (moving.kind !== 'kpi') to = blockOf(rest, ri);
    }
    if (moving.kind === 'kpi') {
      let g = null, s = null;
      for (let i = to - 1; i >= 0; i--) {
        if (!s && !g && rest[i].kind === 'subgroup') s = rest[i];
        if (rest[i].kind === 'group') { g = rest[i]; break; }
      }
      if (!g) return null;
      Object.assign(block[0], { group: g.group, subgroup: s ? s.subgroup : null, other: !!g.other });
    } else {
      if (rest.some((r, i) => i < to && r.other) || (rest[to - 1] && rest[to - 1].other)) return null;   // never into Other
      if (moving.kind === 'group' && rest[to] && rest[to].kind !== 'group') return null;
      if (moving.kind === 'subgroup') {
        let g = null;
        for (let i = to - 1; i >= 0; i--) if (rest[i].kind === 'group') { g = rest[i]; break; }
        if (!g || (rest[to] && rest[to].kind === 'kpi')) return null;
        block.forEach((r) => { r.group = g.group; });
      }
    }
    const out = rest.slice(0, to).concat(block, rest.slice(to));
    if (out.map((r) => r.id).join('|') === rows.map((r) => r.id).join('|')) return null;
    return out.map((r, i) => Object.assign(r, { rank: i + 1 }));
  }

  /** The three landing layouts (Zach picks; V1 the default), each the same views over the same datasets. */
  const VARIANTS = {
    rows: 'V1 · Hero, then grouped rows',
    cards: 'V2 · Cards by group',
    split: 'V3 · Headline left, rows right',
  };
  const SPLIT = { min: 3, max: 8, def: 5 };

  /** The Overview's .base for one track and variant (pure): the template's views, placed on data-ui's 12-column grid.
   *    rows   the hero across, then one rows panel with every group (Other folded at its end);
   *    cards  the hero across, then one panel per group (the panel's title is the group's) drawing its KPIs as cards,
   *           its sub-groups inside it, two groups to a row; Other last, folded;
   *    split  the hero on the left (`split` of 12 columns, dragged and remembered by the page), the rows on the right.
   *  No hero (a layout with hero: 0, or no KPI): the rows or cards take the whole width. */
  function overviewBase(template, layout, variant, opts) {
    const views = (template && template.views) || [];
    const byName = (n) => views.find((v) => v.name === n);
    const hero = byName('Most important'), rowsV = byName('KPIs by area'), cards = byName('Cards'), otherV = byName('Not in a group');
    const out = { properties: (template && template.properties) || {}, datasets: (template && template.datasets) || {}, views: [],
      layout: { columns: 12, panels: [] } };
    const add = (view, panel) => { if (view && !out.views.includes(view)) out.views.push(view); if (view) out.layout.panels.push(Object.assign({ view: view.name, toolbar: 'none' }, panel)); };
    const hasHero = !!(layout && (layout.hero || []).length) && !!hero;
    const v = VARIANTS[variant] ? variant : 'rows';
    if (v === 'split') {
      const left = Math.max(SPLIT.min, Math.min(SPLIT.max, Math.round((opts && opts.split) || SPLIT.def)));
      if (hasHero) add(hero, { w: left });
      add(rowsV, { w: hasHero ? 12 - left : 12 });
      return out;
    }
    if (hasHero) add(hero, { w: 12 });
    if (v === 'rows' || !cards) { add(rowsV, { w: 12 }); return out; }
    const groups = (layout && layout.groups) || [];
    const taken = new Set(out.views.map((x) => x.name));
    groups.forEach((g) => {
      let name = g.title;
      for (let n = 2; taken.has(name); n++) name = `${g.title} (${n})`;
      taken.add(name);
      const size = (g.kpis || []).length + (g.groups || []).reduce((a, s) => a + (s.kpis || []).length, 0);
      add(Object.assign({}, cards, { name, filters: `group == ${JSON.stringify(g.key)}` }), { w: size > 4 || groups.length === 1 ? 12 : 6, title: g.title });
    });
    if (layout && layout.other && layout.other.count && otherV) add(otherV, { w: 12 });
    return out;
  }

  const DUI = (VT.dui = VT.dui || {});
  DUI.kpiDataset = kpiDataset;
  DUI.cardsOf = cardsOf;
  DUI.clean = clean;
  Object.assign(DUI, { defaultLayout, kpiRowsDataset, onlyOf, placements, signature, layoutValue, moveRows, slug, overviewBase,
    VARIANTS, SPLIT });
  if (typeof module === 'object' && module.exports) {
    module.exports = { kpiDataset, cardsOf, clean, defaultLayout, kpiRowsDataset, onlyOf, placements, signature, layoutValue,
      moveRows, slug, overviewBase, VARIANTS, SPLIT };
  }
  if (typeof document === 'undefined') return;

  // ================================================================== the page (a browser only)
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  // WHY the vendor mount (vibetracks/home/vendor.py), not static/: data-ui.js loads views/<type>.js beside itself,
  // so its folder layout must be kept; static/ serves one level only
  const KIT = () => VT.kitBase();
  const BASE_URL = 'static/track-kpis.base';
  const state = { kit: null, failed: null, baseText: null, base: null };
  /** Loads the vendored kit and the .base once; a failure is kept, and the classic head draws instead (said on the page). */
  DUI.load = function load() {
    if (state.kit) return state.kit;
    if (!document.querySelector('link[data-dui-css]')) {
      const link = document.createElement('link');
      link.rel = 'stylesheet'; link.href = `${KIT()}data-ui.css`; link.dataset.duiCss = '';
      document.head.appendChild(link);
    }
    state.kit = Promise.all([
      import(/* @vite-ignore */ new URL(`${KIT()}data-ui.js`, document.baseURI).href),
      import(/* @vite-ignore */ new URL(`${KIT()}views/kpi.js`, document.baseURI).href),
      fetch(BASE_URL, { cache: 'no-cache' }).then((r) => { if (!r.ok) throw new Error(`${BASE_URL}: HTTP ${r.status}`); return r.text(); }),
    ]).then(([kit, , text]) => {
      state.baseText = text;
      state.base = kit.parseBase ? kit.parseBase(text) : null;
      state.ready = true;
      if (VT.render) VT.render();
      return kit;
    }).catch((err) => {
      state.failed = err && err.message ? err.message : String(err);
      if (VT.render) VT.render();
      throw err;
    });
    state.kit.catch(() => {});
    return state.kit;
  };
  /** True once the kit could not load: the classic head stands in (kpi-chart.js). */
  DUI.failed = () => state.failed;
  DUI.ready = () => !!state.ready;

  const parts = new Map();   // track id -> {els: {view -> <data-views>}, stamp, data}
  const VIEWS = { own: 'KPIs', Tests: 'Tests' };
  const KEY = (id, view) => `dui:${view}:${id}`;

  /** The head's HTML for the track's KPI section: one kept slot per data-ui view (the cards of each section, then the
   *  headline's history), Vibe Tracks' own gate chips and level-2 list, and the foot saying what the marks mean. */
  DUI.section = function section(t, d) {
    if (state.failed || !VT.kpi || !VT.kpi.load) return null;
    DUI.load();
    const e = VT.kpi.load(t.id);
    if (!e.data) {
      if (e.error && e.status !== 404) return { html: `<p class="pg-note" data-testid="vtk-error">The track's KPI producer could not be read: ${esc(e.error)}.</p>`, ok: false };
      return null;
    }
    const doc = e.data;
    const data = dataOf(t, doc, e);
    const sections = [...new Set(data.cards.map((c) => c.section))];
    if (!sections.length) return null;
    const hasHistory = data.rows.some((r) => r.role === 'lead' && num(r.v));
    const slots = sections.map((s) => {
      const view = VIEWS[s] || null;
      if (!view) return '';
      const head = s === 'own' ? '' : `<div class="vtk-gt"><b>${esc(s)}</b><span class="faint">· ${s === 'Tests' ? 'from the spec producer' : 'a group'}</span></div>`;
      return `${head}${VT.keep.slot(KEY(t.id, view), { mode: 'host', cls: 'vt-dui-slot', testid: `vt-dui-slot-${view.toLowerCase()}` })}`;
    }).join('');
    const lead = data.cards.find((c) => c.section === 'own');
    const history = hasHistory && lead ? `<div class="vt-dui-hist-h faint" data-testid="vt-dui-history-title">History of <b>${esc(lead.label)}</b>, the headline · each mark one reading</div>${VT.keep.slot(KEY(t.id, 'History'), { mode: 'host', cls: 'vt-dui-slot vt-dui-hist', testid: 'vt-dui-slot-history' })}` : '';
    const leg = ((doc.catalog || {}).marks || {}).legend || {};
    const l2 = (VT.kpi.l2Html && VT.kpi.l2Html(doc, t)) || '';
    const gates = (VT.kpi.gateChips && VT.kpi.gateChips(doc)) || '';
    const html = `<div class="vt-dui" data-testid="vt-dui-head">${slots}${history}${l2}</div>${gates}
      <p class="pg-note" data-testid="vtk-foot">Computed from the producer's runs, never entered (${esc((doc.sources || []).map((s) => s.kind).join(', ') || 'vt-kpi/1')}); each card is vt state's latest and its 7-day change. Filled marks: ${esc(leg.filled || 'measured')}; hollow: ${esc(leg.hollow || 'estimates or stand-ins')}. Click a card for its drill-down. <span class="faint" title="${esc(`data-ui ${DUI.version || ''}`)}">Drawn by data-ui.</span></p>`;
    return { html, ok: true, doc };
  };

  /** The dataset of a track, rebuilt only when its KPI doc moved (the 10 s poll redraws the page, not the data). */
  function dataOf(t, doc, e) {
    let p = parts.get(t.id);
    if (!p) parts.set(t.id, (p = { els: {}, stamp: null, data: null }));
    const stamp = `${e.at}|${t.headline ? t.headline.t + ':' + t.headline.value : ''}`;
    if (p.stamp !== stamp || !p.data) { p.data = kpiDataset(doc, t); p.stamp = stamp; p.fed = {}; }
    return p.data;
  }

  /** After a render of the Overview: each view's <data-views> into its kept host (made once per track and view), fed
   *  the dataset when it changed. A click on a card opens Vibe Tracks' own drill-down (the side peek), as before. */
  DUI.after = function after(main, t) {
    if (!state.ready || !VT.keep) return;
    const p = parts.get(t.id);
    if (!p || !p.data) return;
    for (const view of ['KPIs', 'Tests', 'History']) {
      if (!document.querySelector(`[data-keep-slot="${CSS.escape(KEY(t.id, view))}"]`)) continue;
      let el = p.els[view];
      if (!el) {
        el = document.createElement('data-views');
        el.setAttribute('view', view);
        el.setAttribute('toolbar', 'none');
        el.setAttribute('no-url', '');
        el.setAttribute('frame', 'flush');
        el.setAttribute('data-resizable', 'off');
        el.className = `vt-dui-views vt-dui-${view.toLowerCase()}`;
        el.dataset.testid = `vt-dui-${view.toLowerCase()}`;
        el.baseText = state.baseText;
        if (state.base) el.base = state.base;
        intercept(el, t.id, view === 'History');
        p.els[view] = el;
      }
      if (p.fed[view] !== p.data) { el.data = p.data; p.fed[view] = p.data; }
      const host = VT.keep.mount(KEY(t.id, view), el, { mode: 'host' });
      host.dataset.testid = `vt-dui-host-${view.toLowerCase()}`;
      host.setAttribute('data-entity-track', t.id);
    }
  };

  /** A card's click (or Enter) opens the KPI's drill-down in Vibe Tracks' side peek, not data-ui's own peek: the
   *  drill-down (Track › KPI › point › run › item) is Vibe Tracks' until stage 2 moves it (PEP 0013 §4). */
  function intercept(el, trackId, history) {
    const go = (e) => {
      if (e.type === 'keydown' && e.key !== 'Enter' && e.key !== ' ') return;
      const p = parts.get(trackId);
      if (!p || !p.data) return;
      // the history's plot: the headline's drill-down, as the classic mini chart's click did
      const card = history ? null : e.target && e.target.closest && e.target.closest('data-kpi');
      if (!history && !card) return;
      if (history && !(e.target && e.target.closest && e.target.closest('canvas, svg'))) return;
      const c = history ? p.data.cards.find((x) => x.section === 'own') : p.data.cards.find((x) => String(x.card) === String(card.dataset.key));
      if (!c) return;
      e.stopPropagation();
      e.preventDefault();
      if (VT.peek && VT.peek.open) VT.peek.open([{ type: 'kpi', id: c.kpi }], false);
    };
    el.addEventListener('click', go, true);
    el.addEventListener('keydown', go, true);
  }
})(typeof window !== 'undefined' ? window : globalThis);
