/* Vibe Tracks home · Track page (docs/VIEWS.md, "The final set"): one track file (tracks/<id>.json, vt-state-track/1)
   beside state.json's summary. Standard tabs, the same on every track: Overview; Results (only with a producer folder:
   the pivot over its runs, results.js); Spec (only with vibe-spec: the feature tree, spec.js); Activity (vt state's
   timeline, with filter chips by kind); Agents (every session the join matched); Auditor (the claims of kind audit);
   Reports (only when the note declares vibe-reports). Then the note's own tabs (vibe-tabs): its HTML in a sandboxed
   iframe. The tab is in the URL (?tab=); the tab list is a keyboard tablist (arrows, Home, End).
   THE OVERVIEW, a landing page (PEP 0014, Oct 27; it replaces Oct 14's README-first order): "added by agent" when an agent
   added the track (Reject where the bundle grants edit; PEP 0011 §15) -> the hero (the README's
   lead, vt state's word and three answers; overview.js) -> KPIs (one data-ui dashboard arranged by vt state's
   kpi_layout: the most important large, then the groups as rows; a headline read in a sub-track; a CLAIMED column
   styled apart; the classic head where the dashboard cannot draw) -> README -> Define -> destination (no proposals: an
   agent's edit applies as a person's does, PEP 0011 §16) -> gates as
   a rung ladder by `order`, the next leg marked -> rules of the road and dead ends (memory, the tracks above first) ->
   sub-tracks. Define is the empty state: which parts of the contract are missing.
   ONE PAGE FOR EVERY TRACK (Zach, Oct 25: "Let the BAM robotics page looks different from the other tracks. Please get
   rid of that. for me lets just have one concept. that of a track. tracks can have children tracks"; PEP 0011 §14): a
   track with sub-tracks is laid out exactly as a leaf, in the same order, plus its Sub-tracks section.
   Nothing here computes a state word, a headline or a count (P6): a part shows the file's fields, renamed, and says
   "not measured" / "unknown" where the file carries none. */
(function () {
  'use strict';
  const VT = window.VT;
  const esc = VT.esc;
  const S = VT.S;
  const STANDARD = ['overview', 'results', 'spec', 'activity', 'agents', 'auditor', 'reports'];
  // WHY four tabs lead and the rest move under More (PEP 0019 §6; Zach, 2026-10-29: "I guess I don't really care about
  // activity... that could just be noise.. what I care about is iterations. and evaluation"): every other tab is still
  // one click away and still routed by ?tab=
  const TOP = ['overview', 'spec', 'feedback', 'iterations'];
  const W = { kcard: 200, vtkmini: 420 };   // the KPI card sparkline and the L0 mini chart widths, measured after each render
  const openAudits = new Set();             // audit rounds expanded on this visit (by file name)

  const fmtNum = (v) => (typeof v === 'number' ? String(+v.toPrecision(6)) : String(v));
  const plural = (n, word, many) => `${n} ${n === 1 ? word : many || word + 's'}`;

  // The audit body is text/plain, which VT.load (JSON) cannot read: the same cache shape, one level down.
  const texts = {};
  function loadText(url) {
    const e = texts[url] || (texts[url] = { data: null, error: null, inflight: false, at: 0 });
    if (!e.inflight && !e.at) {
      e.inflight = true;
      fetch(url, { cache: 'no-store' })
        .then(async (r) => { const body = await r.text(); if (!r.ok) throw new Error(body || `HTTP ${r.status}`); e.data = body; e.error = null; })
        .catch((err) => { e.error = err && err.message ? err.message : String(err); })
        .finally(() => { e.inflight = false; e.at = Date.now(); VT.render(); });
    }
    return e;
  }

  // ------------------------------------------------------------------ KPI words
  function lastMeasured(k) {
    const pts = k.series || [];
    for (let i = pts.length - 1; i >= 0; i--) if (pts[i].measured !== false && pts[i].value != null) return pts[i];
    return null;
  }
  const targetText = (k) => (k.target && k.target.label ? k.target.label : k.target && k.target.value != null ? `target ${fmtNum(k.target.value)}` : 'no target');
  function kTitle(k) {
    const pt = lastMeasured(k);
    return [k.label, pt ? `last measured ${pt.iteration || ''}${pt.date ? ' · ' + VT.fmtDate(pt.date) : ''}` : 'not measured yet',
      k.baseline ? `baseline ${k.baseline.label}: ${fmtNum(k.baseline.value)}` : null, k.note].filter(Boolean).join('\n');
  }
  const nsTag = '<span class="pg-tag" title="the track\'s north-star KPI">north star</span>';
  const northFirst = (list) => (list || []).slice().sort((a, b) => (b.north_star ? 1 : 0) - (a.north_star ? 1 : 0));

  // ------------------------------------------------------------------ patterns (VT.ui): props -> HTML string
  // The track page's parts (Storybook's Patterns layer). Pure functions of their props, like core.js's components:
  // the page reads the documents (and fetches the roadmap and the audit files) and passes what each part shows.
  /**
   * @typedef {Object} SoftKpi trackDoc.kpis.soft[] (and kpis.gates[], with `gate`)
   * @property {string} id
   * @property {string} label
   * @property {string|null} [unit]
   * @property {{value?: number, label?: string}|null} [target]
   * @property {{label: string, value: number}|null} [baseline]
   * @property {{word: string, tone?: 'warn'|null, stale?: string, core?: string, core_tone?: string}|null} [status]
   * @property {boolean} [north_star]
   * @property {'header'|'detail'} [level]
   * @property {string|null} [note]
   * @property {{iteration?: string, date?: string, value: number|null, of?: number|null, measured?: boolean}[]} [series]
   */
  /**
   * @typedef {Object} HardGatesProps
   * @property {(SoftKpi & {gate: {pass: boolean|null, why: string, value: number|null, of?: number|null, iteration?: string|null}})[]} gates
   *   trackDoc.kpis.gates[]: the backend's verdict on each gate's last reading
   */
  /** Each hard gate as a verdict: ✓ pass, ✗ fail or ○ unknown (never a guess), never averaged into the soft KPIs.
   *  One root element in every state (data-testid vt-gates). @param {HardGatesProps} props */
  VT.ui.hardGates = ({ gates } = {}) => {
    const list = northFirst(gates);
    if (!list.length) return '<p class="faint pg-p" data-testid="vt-gates">No hard gates reported.</p>';
    return `<div class="pg-card pg-gates" data-testid="vt-gates">${list.map((g) => {
      const v = g.gate || {};
      const pass = v.pass === true ? 'true' : v.pass === false ? 'false' : 'unknown';
      const mark = pass === 'true' ? '✓ pass' : pass === 'false' ? '✗ fail' : '○ unknown';
      const now = v.value != null ? `${fmtNum(v.value)}${v.of != null ? ' of ' + fmtNum(v.of) : g.unit ? ' ' + g.unit : ''}` : null;
      return `<div class="pg-gate" data-testid="vt-gate" data-kpi-id="${esc(g.id)}" data-pass="${pass}" title="${esc(kTitle(g))}">
        <span class="pg-gp p-${pass}">${mark}</span>
        <span class="pg-gl"><span class="t">${esc(g.label)}${g.north_star ? ' ' + nsTag : ''}</span><small class="faint">${esc(targetText(g))}</small></span>
        <span class="pg-gw"><span class="${pass === 'false' ? 'errword' : pass === 'unknown' ? 'unk' : ''}">${esc(v.why || 'unknown')}</span><small class="faint">${now ? 'now ' + esc(now) + (v.iteration ? ' · ' + esc(v.iteration) : '') : v.pass === undefined || v.why === 'not measured yet' ? 'no measured value' : 'no holder yet'}</small></span></div>`;
    }).join('')}</div>`;
  }

  // ------------------------------------------------------------------ roadmap: the rung ladder
  const RUNG_WORD = { green: 'green: proven', done: 'done: proven', claimed: 'claimed, not proven', partial: 'partial', missing: 'missing', stale: 'stale' };
  /**
   * @typedef {Object} RungLadderProps
   * @property {Object|null} roadmap the roadmap projector's document (GET ../roadmap/doc?track=): {title, axes[{id, title,
   *   order}], rungs[{id, axis, order, title, status, status_reason, frontier}], where[{axis, here, here_claimed, next}],
   *   summary{frontier[], milestone{title, due, state}, wave, phase, blockers[]}, counts{by_status}, warnings[], as_of,
   *   generated_at}; null while it is read, or when it could not be
   * @property {string|null} [error]  why it could not be read (null: still reading)
   * @property {number|null} [status] the HTTP status of that read (404: the track has no projector)
   * @property {{current?: string, next?: string, source?: string}|null} [rung] trackDoc.kpis.rung: the loop's own rung line
   */
  /** Where a track stands on its roadmap: per axis a square per rung by proven status, the frontier ringed; claimed is
   *  never drawn as proven. @param {RungLadderProps} props */
  VT.ui.rungLadder = ({ roadmap, error = null, status = null, rung = null } = {}) => {
    if (!roadmap) {
      if (!error) return '<p class="faint pg-p">Reading the roadmap…</p>';
      const line = rung ? `<div class="pg-kvl"><span class="faint">Current</span><span>${esc(rung.current || 'unknown')}</span><span class="faint">Next</span><span>${esc(rung.next || 'unknown')}</span><span class="faint">Source</span><span class="faint">${esc(rung.source || 'unknown')}</span></div>` : '';
      return `<div class="pg-card"><div class="pg-p">${status === 404 ? 'No roadmap projector for this track' : 'The roadmap could not be read'} <span class="faint">(${esc(error)})</span>.${rung ? ' The loop\'s own rung line:' : ''}</div>${line}</div>`;
    }
    const doc = roadmap;
    const axes = (doc.axes || []).slice().sort((a, b) => (a.order || 0) - (b.order || 0));
    const where = {};
    (doc.where || []).forEach((w) => { where[w.axis] = w; });
    const sum = doc.summary || {};
    const frontier = new Set(sum.frontier || []);
    const rows = axes.map((a) => {
      const rungs = (doc.rungs || []).filter((r) => r.axis === a.id).sort((x, y) => (x.order || 0) - (y.order || 0));
      const w = where[a.id] || {};
      const sq = rungs.map((r) => {
        const front = r.frontier || frontier.has(r.id);
        return `<i class="pg-rung s-${esc(r.status)}${front ? ' front' : ''}" data-testid="vt-rung" data-rung-id="${esc(r.id)}" data-status="${esc(r.status)}" title="${esc(`${r.id} · ${r.title} · ${RUNG_WORD[r.status] || r.status}${front ? ' · frontier' : ''}\n${r.status_reason || ''}`)}"></i>`;
      }).join('');
      const at = `${w.here ? `proven <b>${esc(w.here)}</b>` : 'proven <span class="faint">none</span>'}${w.here_claimed && w.here_claimed !== w.here ? ` · claimed ${esc(w.here_claimed)}` : ''}${w.next ? ` · next <b>${esc(w.next)}</b>` : ''}`;
      return `<div class="pg-axis"><div class="pg-an" title="${esc(a.id)}">${esc(a.title || a.id)}</div><div class="pg-rungs">${sq || '<span class="faint">no rungs</span>'}</div><div class="pg-aw">${at}</div></div>`;
    }).join('');
    const c = (doc.counts && doc.counts.by_status) || {};
    const legend = ['green', 'done', 'claimed', 'partial', 'missing', 'stale'].map((s) => `<span><i class="pg-rung s-${s}"></i>${RUNG_WORD[s]} ${c[s] != null ? c[s] : 0}</span>`).join('') + '<span><i class="pg-rung s-missing front"></i>frontier</span>';
    const m = sum.milestone;
    const meta = [
      sum.frontier && sum.frontier.length ? `<span class="faint">Frontier</span><span>${esc(sum.frontier.join(', '))}</span>` : '',
      `<span class="faint">Milestone</span><span>${m ? `<b>${esc(m.title)}</b>${m.due ? ' · due ' + esc(VT.fmtDate(m.due)) : ''}${m.state ? ' · ' + esc(m.state) : ''}` : '<span class="faint">none declared</span>'}</span>`,
      sum.wave != null || sum.phase ? `<span class="faint">Phase</span><span>${sum.wave != null ? 'wave ' + esc(sum.wave) + ' · ' : ''}${esc(sum.phase || '')}</span>` : '',
      (sum.blockers || []).length ? `<span class="faint">Blockers</span><span class="warnword">${esc(sum.blockers.join(' · '))}</span>` : '',
    ].join('');
    const warn = (doc.warnings || []).length ? `<div class="pg-note">${doc.warnings.map(esc).join(' · ')}</div>` : '';
    return `<div class="pg-card pg-road"><div class="pg-ladder">${rows}</div><div class="pg-legend">${legend}</div><div class="pg-kvl">${meta}</div>${warn}
      <div class="pg-note">${esc(doc.title || '')} · as of ${esc((doc.as_of && doc.as_of.branch) || 'unknown branch')} ${esc(((doc.as_of && doc.as_of.head) || '').slice(0, 8))} · generated ${esc(VT.ago(doc.generated_at))}</div></div>`;
  };
  // ------------------------------------------------------------------ Define: the Overview's empty state
  /**
   * @typedef {Object} DefinePart
   * @property {string} key    the note key or contract that declares it (vibe-goal, vibe-kpi, …)
   * @property {string} label  what it gives the page
   * @property {boolean} have  whether the track file shows it declared
   * @property {string} how    how to declare it (the note, or `vt set` by a person or an agent)
   */
  /**
   * @typedef {Object} DefineProps
   * @property {string} track         the track id
   * @property {DefinePart[]} parts   the contract's parts, in the brief's order
   */
  /** Define (V3's default, now the Overview's empty state): which parts of this track's contract are missing, each
   *  with how to declare it. Nothing is drawn when every part is there. @param {DefineProps} props */
  VT.ui.defineCard = ({ track = '', parts = [] } = {}) => {
    const missing = parts.filter((x) => !x.have);
    if (!missing.length) return '';
    const row = (x) => `<div class="dfrow" data-testid="vt-define-part" data-key="${esc(x.key)}" data-have="${x.have}"><span class="dfmark ${x.have ? 'have' : 'miss'}">${x.have ? '✓' : '○'}</span>
      <span class="dfl"><b>${esc(x.label)}</b> <code>${esc(x.key)}</code>${x.have ? '' : `<small>${esc(x.how)}</small>`}</span></div>`;
    return `<section class="pg-card dfcard" data-testid="vt-define" data-track-id="${esc(track)}"><div class="dfhead"><b>Define this track</b><span class="faint">${missing.length} of ${parts.length} parts of its contract are not declared yet; the page shows what a track declares and nothing else</span></div>${parts.map(row).join('')}</section>`;
  };
  /** The contract's parts as this track file shows them (a headline may be read in a sub-track: ` in <track>`). */
  function defineParts(t, d) {
    const f = d.file, refs = f.refs || {}, dst = f.destination || {};
    const kpi = (refs.kpi || []).some((k) => k && k.catalog) || !!(t.headline);
    return [
      { key: 'vibe-goal · vibe-done-when', label: 'Destination', have: !!(dst.goal || (dst.conditions || []).length || dst.due),
        how: `vt set ${t.id} vibe-goal "…" (a person or an agent: vt stamps who)` },
      { key: 'vibe-kpi', label: 'KPIs', have: kpi, how: 'a producer folder writing vt-kpi/1 (kpi_catalog.json, kpi_series.jsonl, runs_table.jsonl), named in the note; a track with sub-tracks may read one of theirs with vibe-headline: <kpi> in <track>' },
      { key: 'vibe-sessions', label: 'Agent sessions', have: !!(t.answer && t.answer.moving && t.answer.moving.word != null) || (f.sessions || []).length > 0,
        how: 'branches, cwds, titles or repos rules that join agent sessions to this track (lane branches are vt/<track>-*)' },
    ];
  }

  // ------------------------------------------------------------------ the gate ladder (a rung ladder by `order`)
  const PASS = { true: ['pass', 'p-true', '✓'], false: ['fail', 'p-false', '✗'], null: ['not evaluated', 'p-unknown', '○'] };
  /**
   * @typedef {Object} GateLadderProps
   * @property {{id: string, title: string, pass: boolean|null, t: string|null, order: number|null, due: string|null,
   *   milestone: string|null}[]} gates the track file's gates, in its order (vt state sorts them by `order`)
   */
  /** The gates as a rung ladder, in the file's order: one square per gate (pass, fail, not evaluated), the NEXT LEG ringed
   *  (the failing gate with the lowest order: the first failing one in the file's order, as `vt brief` names it), then
   *  one row per gate with its due date and milestone. Pass / fail, never averaged into the KPIs.
   *  @param {GateLadderProps} props */
  VT.ui.gateLadder = ({ gates = [], keep = '' } = {}) => {
    if (!gates.length) return '';
    const word = (g) => PASS[g.pass === true ? 'true' : g.pass === false ? 'false' : 'null'];
    // WHY the first failing gate in the file's order: vt state writes gates sorted by `order` (PEP 0011 §2.2, 3), so the
    // lowest-order failing gate is the first one that fails; nothing is ranked here.
    const next = gates.findIndex((g) => g.pass === false);
    // WHY the ladder is the gates with an order plus the failing ones (V-08, calm: one click deeper): a regression's
    // per-check gates (one per check), unordered and passing, made its Overview many screens tall; they fold behind
    // "N more gates"
    const shown = gates.map((g, i) => ({ g, i })).filter(({ g }) => g.order != null || g.pass === false);
    const folded = gates.map((g, i) => ({ g, i })).filter(({ g }) => !(g.order != null || g.pass === false));
    const rungs = shown.map(({ g, i }) => { const [w, cls] = word(g); return `<i class="pg-rung gl-${cls}${i === next ? ' front' : ''}" data-testid="vt-gate-rung" data-gate-id="${esc(g.id)}" data-pass="${esc(w)}" title="${esc(`${g.title || g.id}: ${w}${i === next ? ' · the next leg' : ''}`)}"></i>`; }).join('<span class="gl-step" aria-hidden="true"></span>');
    // VT-076: a gate on a lines KPI, read per line by vt state: each line's verdict under its title (its own is the worst)
    const lines = (g) => (Array.isArray(g.lines) && g.lines.length ? `<small class="gl-lines" data-testid="vt-gate-lines">${g.lines.map((l) => {
      const [lw, lcls, lmark] = word(l);
      return `<span class="gl-line ${lcls}" data-testid="vt-gate-line" data-value="${esc(l.value)}" data-pass="${esc(lw)}" title="${esc(`${l.value}: ${lw}${l.t ? ` · evaluated ${VT.ago(l.t)}` : ''}`)}">${lmark} ${esc(l.value)}</span>`;
    }).join('')}<span class="faint">· the gate reads as its worst line</span></small>` : '');
    const row = ({ g, i }) => {
      const [w, cls, mark] = word(g);
      return `<div class="pg-gate gl-row${i === next ? ' next' : ''}" data-testid="vt-gate" data-gate-id="${esc(g.id)}" data-pass="${esc(w)}"${i === next ? ' data-next="1"' : ''}>
        <span class="pg-gp ${cls}">${mark} ${esc(w)}</span>
        <span class="pg-gl"><span class="t">${g.order != null ? `<span class="faint num">${esc(g.order)} · </span>` : ''}${esc(g.title || g.id)}${i === next ? ' <span class="pg-tag gl-next" data-testid="vt-next-leg">next leg</span>' : ''}</span><small class="faint">${esc(g.id)}${g.milestone ? ` · milestone ${esc(g.milestone)}` : ''}</small>${lines(g)}</span>
        <span class="pg-gw"><span>${g.due ? `due ${esc(VT.fmtDate(g.due))}` : '<span class="faint">no due date</span>'}</span><small class="faint">${g.t ? `evaluated ${esc(VT.ago(g.t))}` : 'never evaluated'}</small></span></div>`;
    };
    const pass = folded.filter(({ g }) => g.pass === true).length;
    const more = folded.length ? `<details class="gl-more" data-testid="vt-gates-more"${keep ? ` data-keep="${esc(keep)}"` : ''}><summary><span data-testid="vt-gates-more-count">${folded.length} more gate${folded.length === 1 ? '' : 's'}</span> <span class="faint">· no order, none failing${pass < folded.length ? ` (${pass} pass, ${folded.length - pass} not evaluated)` : ''}</span></summary>${folded.map(row).join('')}</details>` : '';
    const label = `${gates.length} gates${shown.length < gates.length ? `, ${shown.length} on the ladder` : ''}${next >= 0 ? `; the next leg is ${gates[next].title || gates[next].id}` : ''}`;
    return `<div class="pg-card gl" data-testid="vt-gates">${rungs ? `<div class="gl-ladder" role="img" aria-label="${esc(label)}">${rungs}</div>` : ''}${shown.map(row).join('')}${more}</div>`;
  };

  // ------------------------------------------------------------------ what was claimed, beside what was computed
  const CHECK = { agrees: 'checked: agrees', disagrees: 'checked: disagrees', unchecked: 'not checked yet', uncheckable: 'cannot be checked' };
  /** A claim's target as words ({kind: gate, id, op: passes} -> "gate gate.success_floor passes"), never raw JSON. */
  const claimTarget = (x) => (typeof x === 'string' ? x : x && typeof x === 'object' ? [x.kind, x.id, x.op, x.value].filter((v) => v != null && v !== '').join(' ') : String(x));
  /** What was CLAIMED, in its own column beside the computed KPIs and styled apart (a dashed outline, the word
   *  "claimed"): each claim with its check (PEP 0011 §2.5). A claim never colours a dot or moves a number.
   *  @param {{claims: Object[]}} props */
  VT.ui.claimsList = ({ claims = [] } = {}) => {
    const list = claims.filter((c) => c.kind !== 'audit');
    if (!list.length) return '';
    return `<aside class="claimed" data-testid="vt-claimed" data-keep-scroll="claimed" aria-label="Claimed"><div class="claimed-h"><span class="pg-tag claimed-tag">claimed</span><span class="faint">what agents and people said, checked against what was measured</span></div>
      ${list.map((c) => `<div class="claim" data-testid="vt-claim" data-check="${esc(c.check || '')}"><span class="claim-check ${esc(c.check || '')}">${esc(CHECK[c.check] || c.check || 'unknown')}</span>
        <span class="claim-t">${esc(c.text)}</span><small class="faint">${esc(c.kind)}${c.target ? ` · ${esc(claimTarget(c.target))}` : ''}${c.why ? ` · ${esc(c.why)}` : ''} · ${esc([(c.by || {}).agent, (c.by || {}).model].filter(Boolean).join(' · ') || 'a person')} · ${esc(VT.ago(c.ts))}</small></div>`).join('')}</aside>`;
  };

  // ------------------------------------------------------------------ a headline read in a sub-track
  /**
   * @typedef {Object} ReadInTileProps
   * @property {Object|null} headline state.json's headline of the track: {kpi, title, value, unit, format, delta_7d,
   *   direction, t, track}, `track` naming the sub-track it is read in (vibe-headline: <kpi> in <track>)
   * @property {{word: string|null, why: string}|null} [improving] its answer.improving (vt state's word and why)
   * @property {{id: string, title: string}|null} [from] that sub-track (null: not in this bundle)
   */
  /** A headline read in a sub-track: the number as the tiles print it (VT.fmtKpi, V-12), vt state's 7-day change and
   *  why, and the sub-track it is read in. A click opens its drill-down, as any KPI tile's does, on that sub-track's
   *  page. WHY a tile of the KPI head (PEP 0011 §14): the old project page showed it as its ledger's row 0; any track
   *  reading a sub-track's number shows it here, in its own KPIs section.
   *  WHY the sub-track's page under the peek, not this one: the KPI's runs, items, model pages and hover cards are that
   *  track's, and the peek reads its drill-down from the page's track (kpi-chart.js; track.js sets the peek's
   *  data-entity-track), so there every level works as it does for that track's own tiles. @param {ReadInTileProps} props */
  VT.ui.readInTile = ({ headline: h = null, improving: im = null, from = null } = {}) => {
    if (!h || !h.track) return '';
    const kpi = { format: h.format || null };
    const where = from && from.title ? from.title : h.track;
    // the hash vt-peek.js writes for this stack (VT.peek.hashFor), on the sub-track's page
    const href = `#/track/${encodeURIComponent(h.track)}?${new URLSearchParams({ peek: `kpi:${encodeURIComponent(h.kpi)}` })}`;
    const value = typeof h.value === 'number' ? `<b>${esc(VT.fmtKpi(h.value, kpi))}</b>${h.unit && h.format !== 'percent' ? `<span class="vtk-unit">${esc(h.unit)}</span>` : ''}`
      : '<span class="unk-big">not measured</span>';
    const lower = h.direction === 'lower' || h.direction === 'min';
    const change = typeof h.delta_7d === 'number' && im && im.word
      ? `<span class="vtk-delta${h.delta_7d === 0 ? '' : (h.delta_7d > 0) !== lower ? ' up' : ' down'}">${esc(h.delta_7d === 0 ? 'no change' : VT.signedKpi(h.delta_7d, kpi))} <small>· 7 d · ${esc(im.word)}</small></span>` : '';
    return `<div class="vtk-head vtk-readin" data-testid="vt-headline-readin" data-kpi-id="${esc(h.kpi)}" data-track-id="${esc(h.track)}">
      <a class="vtk-tile vtk-l0" href="${esc(href)}" data-testid="vt-headline-readin-tile" title="${esc(`${h.title || h.kpi}, read in ${where}\nClick: open its drill-down, on ${where}'s page (its chart and runs are that track's)`)}">
        <span class="vtk-tl"><span class="ell">${esc(h.title || h.kpi)}</span><span class="pg-tag">headline · read in ${esc(where)}</span></span>
        <span class="vtk-tv">${value} ${change}</span>
        <span class="vtk-tf"><span>${esc((im && im.why) || 'no change known')}</span>${h.t ? `<span>${esc(VT.fmtDate(h.t))}</span>` : ''}</span></a></div>`;
  };
  /** The KPIs section: a headline read in a sub-track (its tile), the track's own KPI head (its producer folders,
   *  kpi-chart.js), and what was claimed beside them; absent when the track has none of the three.
   *  PEP 0014: where the page has the landing (overview.js), the track's own KPIs are one data-ui dashboard arranged
   *  by vt state's kpi_layout (the hero, then the groups); this classic head draws only when it cannot be (no
   *  producer, or the kit could not load). */
  function kpiSection(t, d, claims) {
    const own = ((d.file.refs || {}).kpi || []).some((k) => k && k.catalog);
    const readIn = t.headline && t.headline.track
      ? VT.ui.readInTile({ headline: t.headline, improving: (t.answer && t.answer.improving) || null, from: VT.findTrack(t.headline.track) }) : '';
    if (!own && !readIn && !claims) return '';
    const landing = own && VT.overview && VT.overview.section ? VT.overview.section(t, d, claims) : null;
    if (landing) {
      // WHY one line whatever it says (ov-h): the header holds the layout's status ("Saving the new order…"), and a
      // header that wrapped when it came would move everything under it (Zach, 2026-10-29, "random shifts")
      const hint = `· computed from runs; the most important first, then each area${readIn ? '; a headline read in a sub-track names it' : ''}${claims ? '; what was claimed, apart' : ''}`;
      return `<h2 class="pg-h2 bar2 ov-h" data-testid="vt-ov-head">KPIs <span class="faint pg-hs" title="${esc(hint.slice(2))}">${esc(hint)}</span>${VT.overview.headState ? VT.overview.headState(t) : ''}</h2>${readIn}${landing}`;
    }
    const computed = own && VT.kpi && VT.kpi.section ? VT.kpi.section(t, W.vtkmini) : null;
    const head = own ? (computed ? computed.html : '<p class="faint pg-p">Reading the producer\'s KPIs…</p>') : '';
    const kpis = readIn + head || '<p class="pg-p"><span class="unk">not measured: no KPI declared</span></p>';
    // WHY (the owner's view online, PEP 0011b): a {local} or {repo, path} producer folder stays on its machine, so its
    // KPIs' values (vt state's, in the track file) are here and their points are not; said, never a silent empty chart
    const away = VT.B.online() ? ((d.file.refs || {}).kpi || []).filter((k) => k && k.catalog && k.local_only).length : 0;
    const awayNote = away ? `<p class="pg-note" data-testid="vt-kpi-away">${away === 1 ? 'One producer folder is' : `${away} producer folders are`} on ${esc(VT.B.machine())} only: ${away === 1 ? 'its' : 'their'} KPIs' latest values are here, ${away === 1 ? 'its' : 'their'} points are not.</p>` : '';
    return `<h2 class="pg-h2 bar2">KPIs <span class="faint pg-hs">· computed from runs; the headline, then its drivers${readIn ? '; a headline read in a sub-track names it' : ''}${claims ? '; what was claimed, apart' : ''}</span></h2>
      <div class="kgrid${claims ? ' with-claims' : ''}" data-testid="vt-kpi-grid"><div class="kcomp" data-testid="vt-kpi-computed">${kpis}${awayNote}</div>${claims}</div>`;
  }

  // ------------------------------------------------------------------ the Overview: one layout for every track
  /** The Overview's sections, in the brief's order (docs/VIEWS.md, "Track · Overview"; PEP 0011 §5): each is drawn when
   *  its data is there and is absent otherwise, never because of where the track sits in the tree. Each is wrapped in
   *  [data-section="<name>"], so its order can be measured (Storybook: Pages/Track · with sub-tracks).
   *  WHY one list for every track (Zach, Oct 25: "Let the BAM robotics page looks different from the other tracks. Please
   *  get rid of that. for me lets just have one concept. that of a track. tracks can have children tracks. that is all
   *  that is needed to know"; PEP 0011 §14): a track with sub-tracks is laid out exactly as a leaf, plus Sub-tracks,
   *  which carries what the old project page added. */
  // WHY this order (Zach, Oct 27: "The overview page should really almost feel like a landing page ... at a glance I
  // kinda want to be able to see like the important KPIs at the top"; PEP 0014): what the track is and where it
  // stands, then its KPIs (the most important large), then the README, then the rest in docs/VIEWS.md's order. It
  // replaces Oct 14's pick (README, then KPIs).
  const SECTIONS = ['added', 'score', 'hero', 'kpis', 'readme', 'define', 'destination', 'gates', 'memory', 'subtracks'];
  VT.OVERVIEW_SECTIONS = SECTIONS;
  function overview(t, d) {
    const f = d.file, refs = f.refs || {};
    const parts = defineParts(t, d);
    const has = (key) => parts.find((x) => x.key.startsWith(key)).have;
    const claims = VT.ui.claimsList({ claims: d.claims });
    const titles = {};
    for (const m of d.memory || []) if (m && m.track) titles[m.track] = (VT.findTrack(m.track) || {}).title || m.track;
    const readmeInfo = refs.readme ? { path: refs.readme, href: VT.B.ref(refs.readme), mtime: null, label: VT.B.refLabel(refs.readme, refs) }
      : refs.note ? { path: refs.note, href: VT.B.ref(refs.note), mtime: null, note: true } : null;
    const hero = VT.overview && VT.overview.hero ? VT.overview.hero(t, readmeInfo) : { html: '', lead: false };
    const build = {
      added: () => VT.ui.addedBy({ addedBy: f.added_by, track: t.id, canDecide: VT.B.can('edit') }),
      // PEP 0019 §6: the score chart leads the page (Evo's), above the hero and the KPIs; one quiet line without one
      score: () => (VT.iterations ? VT.iterations.overview(t, d) : ''),
      hero: () => hero.html,
      // WHY the lead leaves the README when the hero shows it: one paragraph, never on the page twice
      readme: () => (VT.readme ? VT.readme.block(t, readmeInfo, hero.lead ? { lead: 'hero' } : undefined) : ''),
      define: () => VT.ui.defineCard({ track: t.id, parts }),
      destination: () => (has('vibe-goal') ? `<h2 class="pg-h2">Destination <span class="faint pg-hs">· where this track is headed, and when it is done</span></h2>${VT.ui.destination({ destination: d.destination, summary: t.destination })}` : ''),
      kpis: () => kpiSection(t, d, claims),
      gates: () => ((f.gates || []).length ? `<h2 class="pg-h2">Gates <span class="faint pg-hs">· a rung ladder by order; the next leg is the first that fails</span></h2>${VT.ui.gateLadder({ gates: f.gates, keep: `gates:${t.id}` })}` : ''),
      memory: () => VT.ui.memoryList({ memory: d.memory, titles }),
      subtracks: () => subtracks(t),
    };
    return SECTIONS.map((k) => { const html = build[k](); return html ? `<div class="pg-sec" data-section="${k}">${html}</div>` : ''; }).join('');
  }

  // ------------------------------------------------------------------ sub-tracks (docs/peps/0005, "Nested tracks")
  // WHY direct children only (detail.tree): each child row wears its own subtree's state, so a grandchild that needs you
  // still shows here, one level down, and is never listed twice.
  // WHY a Home row's three answers on each and the subtree's roll-up above them (PEP 0011 §14; Zach, Oct 25: "one
  // concept. that of a track"): what the old project page added (each child's headline and 7-day change, its moving
  // strip, its waiting count and state, and the subtree's verdict) is this section, for every track with sub-tracks.
  const countsText = (counts) => Object.entries(counts || {}).filter(([, n]) => n).map(([w, n]) => `${n} ${(VT.WORD[w] || w).toLowerCase()}`).join(', ');
  /**
   * @typedef {Object} SubtracksProps
   * @property {Object} track       the parent, a state.json summary as the views read it (B.view), with vt state's rollup
   * @property {Object[]} rows      its direct sub-tracks, as the views read them, in state.json's order
   * @property {Object} [tree]      VT.treeOf over the bundle's tracks: each row's own sub-track count and roll-up pip
   */
  /** A parent's sub-tracks: the subtree's roll-up in one line (vt state's word, its counts, what waits, the newest
   *  activity), then one row per direct sub-track with the Home's cells (moving, improving, waiting, state), a row with
   *  sub-tracks of its own leading with its subtree (V-11). Nothing is summed or ranked here (P6).
   *  @param {SubtracksProps} props */
  VT.ui.subtracks = ({ track: t, rows = [], tree = null } = {}) => {
    if (!t || !rows.length) return '';
    const cells = VT.homeCells || null;
    const sub = VT.subtree(t);
    const all = tree ? tree.all(t).length : rows.length;
    let roll = '';
    if (sub) {
      const w = sub.waiting;
      const bits = [countsText(sub.counts) ? `across its subtree: ${countsText(sub.counts)}` : 'across its subtree',
        w ? (w.count ? `${w.count} waiting on you${w.blocking ? `, ${w.blocking} blocking` : ''}` : 'nothing waiting on you') : null,
        sub.last_activity ? `last activity ${VT.ago(sub.last_activity)}` : null].filter(Boolean);
      roll = `<p class="pg-p st-roll" data-testid="vt-subtree" data-rollup="${esc(sub.word)}">${VT.ui.stateWord(VT.subtreeStateProps(t))} <span class="faint">${esc(bits.join(' · '))}</span></p>`;
    }
    const body = rows.map((c) => {
      const kids = tree ? tree.count(c) : (c.children || []).length;
      const csub = kids ? VT.subtree(c) : null;
      const dot = csub ? VT.subtreeDot(csub) : VT.treeDot(c, tree);
      const lead = csub ? VT.ui.statusDot({ kind: dot }) : VT.treeLead(c, dot, tree);
      const why = csub && tree ? `${VT.treeWhy(c, tree)} · own state ${VT.WORD[c.state.word] || c.state.word}: ${c.state.why || ''}` : c.state.why || '';
      const state = csub ? `<span data-testid="vt-home-subtree-state" data-own="${esc(c.state.word)}">${VT.ui.stateWord(VT.subtreeStateProps(c))}</span>`
        : VT.ui.stateWord(Object.assign(VT.stateProps(c), { plain: true }));
      return `<div class="pg-tr" data-testid="vt-subtrack" data-track-id="${esc(c.id)}" data-dot="${dot}"${c.rollup ? ` data-rollup="${esc(c.rollup.word)}"` : ''}>
        <div class="nm">${lead}<span class="t2"><a class="t" href="#/track/${encodeURIComponent(c.id)}" title="${esc(c.title)}">${esc(c.title)}</a><small title="${esc(why)}">${esc(why)}</small></span></div>
        <div class="st-c st-moving">${cells ? cells.moving(c, csub) : ''}</div><div class="st-c st-improving">${cells ? cells.improving(c) : ''}</div>
        <div class="st-c st-wait">${cells ? cells.waiting(c, csub) : ''}</div><div class="st-c st-state">${state}</div></div>`;
    }).join('');
    return `<h2 class="pg-h2" data-testid="vt-subtracks-h">Sub-tracks <span class="faint pg-hs">· ${plural(rows.length, 'direct sub-track')}${all > rows.length ? `, ${all} in all` : ''}; each answers moving, improving and waiting, as on the Home</span></h2>
      ${roll}<div class="pg-tbl pg-subtracks" data-testid="vt-subtracks"><div class="pg-th"><div>Sub-track</div><div class="st-moving">Moving · 7 d</div><div class="st-improving">Improving</div><div class="st-wait">Waiting</div><div>State</div></div>${body}</div>`;
  };
  function subtracks(t) {
    // the direct children state.json lists, each with its own state, roll-up and headline (vt state's)
    const rows = (t.children || []).map((id) => VT.findTrack(id)).filter(Boolean);
    return rows.length ? VT.ui.subtracks({ track: t, rows, tree: VT.treeOf(VT.tracks()) }) : '';
  }

  // ------------------------------------------------------------------ activity
  // vt state's timeline kinds (core/state.py timeline()) and the older documents' (action, iteration, loop, audit)
  const KIND = { session: 'session', kpi: 'KPI', gate: 'gate', need: 'needs you', run: 'run', claim: 'claimed', memory: 'memory', answer: 'answered',
    proposal: 'proposed', edit: 'edit', accept: 'accepted', reject: 'rejected', ack: 'dismissed', create: 'created',
    action: 'agent', error: 'error', iteration: 'iteration', loop: 'loop', audit: 'audit' };
  // The Activity tab's filter chips (Oct 9 V5's splice): each a set of kinds; a chip's count is the list's own length.
  // WHY a Runs chip (round 3): vt state lists producer and test runs (kind "run"), the activity a why names
  const FILTERS = [['all', 'All', null], ['session', 'Sessions', ['session', 'action', 'error']], ['kpi', 'KPI moves', ['kpi', 'iteration', 'loop']],
    ['run', 'Runs', ['run']], ['gate', 'Gates', ['gate']], ['need', 'Needs', ['need']], ['claim', 'Claimed', ['claim', 'audit']], ['memory', 'Memory', ['memory']],
    ['decision', 'Decisions', ['answer', 'accept', 'reject', 'ack', 'proposal', 'edit', 'create']]];
  const DAYMAX = 86400;
  /**
   * @typedef {Object} AgentHoursProps
   * @property {{date: string, s: number}[]} days trackDoc.worked_daily: seconds of agent work per day, oldest first
   */
  /** Hours of agent work per day on a 24 h scale: effort, not progress, so never a KPI. A day with none prints a dash.
   *  @param {AgentHoursProps} props */
  VT.ui.agentHours = ({ days } = {}) => {
    const max = DAYMAX;
    return `<div class="pg-days" title="hours of agent work per day (gaps up to 15 min between agent entries, overlap counted once); not a KPI">${(days || []).map((x) => {
      const dt = new Date(x.date + 'T12:00:00');
      return `<div class="pg-day"><div class="pg-dbar"><b style="height:${Math.min(100, (x.s / max) * 100).toFixed(1)}%"></b></div><span class="num">${x.s ? (x.s / 3600).toFixed(1) + ' h' : '—'}</span><small>${esc(dt.toLocaleDateString(undefined, { weekday: 'short', day: 'numeric' }))}</small></div>`;
    }).join('')}</div>`;
  };
  // the timeline's order: newest first
  const newestFirst = (events) => (events || []).slice().sort((a, b) => Date.parse(b.ts) - Date.parse(a.ts));
  /**
   * @typedef {Object} TimelineProps
   * @property {{ts: string, kind: 'action'|'session'|'error'|'iteration'|'loop'|'need'|'audit', title: string,
   *   detail?: string|null, source?: string|null, date_only?: boolean}[]} events trackDoc.timeline (any order)
   */
  /** Everything that happened on a track, newest first under a day heading; a source that records only a date says
   *  "day", never an invented time. @param {TimelineProps} props */
  VT.ui.timeline = ({ events } = {}) => {
    const evs = newestFirst(events);
    if (!evs.length) return '<div class="empty-state">No events recorded for this track.</div>';
    let day = null;
    let h = '<div class="pg-tl">';
    for (const ev of evs) {
      const dt = new Date(ev.ts);
      const key = isNaN(dt) ? 'unknown date' : dt.toDateString();
      if (key !== day) {
        day = key;
        h += `<div class="pg-tld">${isNaN(dt) ? 'unknown date' : esc(dt.toLocaleDateString(undefined, { weekday: 'long', month: 'short', day: 'numeric' }))}</div>`;
      }
      // WHY claims (and an older bundle's proposals) wear their own style: what was said is never shown as what was
      // measured (PEP 0011 §2.5)
      const said = ev.kind === 'claim' || ev.kind === 'audit' ? ' said claimed' : ev.kind === 'proposal' ? ' said proposed' : '';
      h += `<div class="pg-ev k-${esc(ev.kind)}${said}" data-testid="vt-timeline-event" data-kind="${esc(ev.kind)}" title="${esc(ev.source || 'no source recorded')}">
        <span class="pg-et num">${ev.date_only ? '<span class="faint" title="the source records a date only">day</span>' : esc(VT.fmtTime(ev.ts))}</span>
        <span class="pg-ek"><i></i>${esc(KIND[ev.kind] || ev.kind)}</span>
        <span class="pg-ex"><span class="pg-etl">${esc(ev.title)}</span>${ev.detail ? `<small>${esc(ev.detail)}</small>` : ''}</span></div>`;
    }
    return h + '</div>';
  };
  /**
   * @typedef {Object} ActivityFiltersProps
   * @property {Object[]} events the timeline the chips filter (the track file's)
   * @property {string} [selected='all'] the open chip
   */
  /** The Activity tab's filter chips: All, Sessions, KPI moves, Gates, Needs, Claimed, Memory, Decisions; a chip with
   *  nothing in this timeline is absent. @param {ActivityFiltersProps} props */
  VT.ui.activityFilters = ({ events = [], selected = 'all' } = {}) => FILTERS.map(([k, label, kinds]) => {
    const n = kinds ? events.filter((e) => kinds.includes(e.kind)).length : events.length;
    if (!n && k !== 'all') return '';
    return `<button class="pill${selected === k ? ' on' : ''}" data-act="actkind" data-id="${k}" data-testid="vt-activity-chip" data-kind="${k}" aria-pressed="${selected === k}">${esc(label)} <span class="faint">${n}</span></button>`;
  }).join('');
  function activity(t, d, r) {
    const all = d.timeline || [];
    const pick = FILTERS.find(([k]) => k === (r.query.kind || 'all')) || FILTERS[0];
    const shown = pick[2] ? all.filter((e) => pick[2].includes(e.kind)) : all;
    return `<p class="pg-p faint">Read-only: what vt state saw happen, from the agents' events, the producers' files and the records. What was said (claims, edits) is styled apart from what was observed.</p>
      <h2 class="pg-h2">Agent hours per day <span class="faint pg-hs">· last 7 days, not a KPI</span></h2>${VT.ui.agentHours({ days: d.worked_daily })}
      <h2 class="pg-h2">Timeline <span class="faint pg-hs">· newest first · at most 200 entries</span></h2>
      <div class="bar act-chips" data-testid="vt-activity-chips">${VT.ui.activityFilters({ events: all, selected: pick[0] })}</div>${VT.ui.timeline({ events: shown })}`;
  }

  // ------------------------------------------------------------------ agents
  // WHY "Agents" and this much detail here (Zach, Oct 9: "rename this Sessions to Agents. Here is where you can put
  // info on the agent provider, etc."): agents work on tracks, so the home only counts them; who runs where, on which
  // account and model, and how each was joined to this track is read here.
  const PROVIDERS = { 'claude-code': 'Claude Code', claude: 'Claude Code', codex: 'Codex' };
  function provider(s, info) {
    const raw = String((info && info.provider) || (s.remote && s.remote.agent) || 'unknown');
    const key = raw.toLowerCase();
    const extra = raw.includes('(') ? ' ' + raw.slice(raw.indexOf('(')) : '';
    const name = PROVIDERS[key] || (key.startsWith('claude') ? 'Claude Code' + extra : key.startsWith('codex') ? 'Codex' + extra : raw);
    const via = s.entrypoint ? String(s.entrypoint).replace(/^claude-/, '') : null;
    return `<span>${esc(name)}</span>${via ? `<small>${esc(via)}</small>` : ''}`;
  }
  /**
   * @typedef {Object} AgentsTableProps
   * @property {Object[]} sessions track.sessions (the home document): {id, title, live, status, waiting_for, branch, cwd,
   *   account, entrypoint, subagent_files, join{by, value}, worked{h24_s, d7_s}, last_action{ts}, state{word}, open{},
   *   remote{host, as_of, current, last_event_ts, model, agent}}
   * @property {Object} [agents] trackDoc.agents: {sessionId: {model, model_source, provider}} (a model nobody recorded
   *   reads "unknown")
   * @property {boolean|null} [ingested] whether this machine ingested any agent event (VT.B.ingested: state.json's
   *   inputs); false makes an empty list say "not ingested", never "no agent matched"
   * @property {boolean} [notShared] this bundle is a share that leaves session rows out
   * @property {Object<string, boolean>} [open] sids whose subagent rows are unfolded (VT.S.agOpen)
   * @property {string|null} [liveWhy] vt state's why when the track's live count is unknown (sessions.why, K-07)
   */
  /** Every agent session matched to a track in the last 7 days, live ones first: provider, model, account, the rule
   *  that joined it, its state, hours worked and how to open it. A subagent's row folds under its parent's (the row's
   *  `parent`, contract F), one indent in. @param {AgentsTableProps} props */
  VT.ui.agentsTable = ({ sessions, agents, ingested = null, notShared = false, open = {}, liveWhy = null } = {}) => {
    const at = (s) => Math.max(s.last_action ? Date.parse(s.last_action.ts) : 0, s.remote && s.remote.last_event_ts ? Date.parse(s.remote.last_event_ts) : 0);
    const now = (s) => s.live === true || !!(s.remote && s.remote.current);
    // a family (an original and its copies) sorts by its most alive member, so a live copy is never buried
    const copiesOf = new Map();
    for (const s of sessions || []) if (s.copy_of && s.copy_of !== s.id) (copiesOf.get(s.copy_of) || copiesOf.set(s.copy_of, []).get(s.copy_of)).push(s);
    const best = (s) => [s].concat(copiesOf.get(s.id) || []).reduce((b, x) => (now(x) && !now(b)) || (now(x) === now(b) && at(x) > at(b)) ? x : b, s);
    const order = (a, b) => (now(best(b)) ? 1 : 0) - (now(best(a)) ? 1 : 0) || at(best(b)) - at(best(a));
    const all = (sessions || []).slice().sort(order);
    // WHY three empty states (V-10): ruckig said "No agent matched" while nothing had been ingested on this machine,
    // and a share that leaves sessions out has none to show; each says which it is (null is "not observed", never 0)
    if (!all.length) {
      if (notShared) return '<div class="empty-state" data-testid="vt-agents-empty" data-why="share">Agent sessions are not in this share.</div>';
      if (ingested === false) return `<div class="empty-state" data-testid="vt-agents-empty" data-why="not-ingested">No agent events ingested on ${esc(VT.B.machine())} yet (vt serve or vt tick ingests).</div>`;
      return '<div class="empty-state" data-testid="vt-agents-empty" data-why="none">No agent matched this track in the last 7 days.</div>';
    }
    // WHY by the row's parent and never by parsing a sid (contract F; a sid is opaque): a track listed two dozen rows
    // titled with one orchestrator's id, every one its subagent, side by side with it.
    // WHY a copy folds under its original too (round 3, claudeparty): a K-06 copy (a fork or an account move, state's
    // copy_of) was a top-level row reading "Ended · 0s in 7 d" with nothing saying what it was
    const ids = new Set(all.map((s) => s.id));
    const byId = new Map(all.map((s) => [s.id, s]));
    const kids = new Map();
    const parentOf = (s) => (s.parent && s.parent !== s.id && ids.has(s.parent) ? s.parent
      : s.copy_of && s.copy_of !== s.id && ids.has(s.copy_of) ? s.copy_of : null);
    const isCopy = (s) => !(s.parent && s.parent !== s.id && ids.has(s.parent)) && !!(s.copy_of && ids.has(s.copy_of));
    for (const s of all) { const p = parentOf(s); if (p) (kids.get(p) || kids.set(p, []).get(p)).push(s); }
    const reach = new Set();
    const mark = (s) => { if (reach.has(s.id)) return; reach.add(s.id); (kids.get(s.id) || []).forEach(mark); };
    const roots = all.filter((s) => !parentOf(s));
    roots.forEach(mark);
    // a parent chain that loops reaches no root: its rows stay at the top level, never dropped
    roots.push(...all.filter((s) => !reach.has(s.id)));
    const rows = [];
    const placed = new Set();
    const walk = (s, depth) => {
      if (placed.has(s.id)) return;
      placed.add(s.id);
      const children = (kids.get(s.id) || []).filter((c) => !placed.has(c.id));
      const unfolded = !!open[s.id];
      const copies = children.filter(isCopy).length;
      rows.push({ s, depth, n: children.length, subs: children.length - copies, copies, live: children.filter((c) => isCopy(c) && now(c)).length, unfolded });
      if (unfolded) children.forEach((c) => walk(c, depth + 1));
      else children.forEach(function skip(c) { placed.add(c.id); (kids.get(c.id) || []).forEach(skip); });
    };
    roots.forEach((s) => walk(s, 0));
    const info = agents || {};
    // WHY a line above the rows (polish W-10): every row reads "live unknown" when the live file is past its ttl; vt
    // state's why says which machine's file and from when, once
    const unknown = liveWhy ? `<p class="pg-note" data-testid="vt-agents-live-why">${esc(liveWhy)}</p>` : '';
    return `${unknown}<div class="pg-tbl pg-tagents" data-testid="vt-track-agents"><div class="pg-th"><div>Agent · branch / folder</div><div class="pg-x ag-prov">Provider</div><div class="pg-x ag-model">Model</div><div class="pg-x ag-acct">Account</div><div class="pg-x ag-join">Joined by</div><div>State</div><div class="pg-x ag-work">Worked</div><div class="pg-x ag-open">Open</div></div>
      ${rows.map(({ s, depth, n, subs, copies, live: liveCopies, unfolded }) => {
        // its own title; an untitled subagent "subagent of <its parent>", never its parent's id (VT.sessionName)
        const title = VT.sessionName(s, byId);
        const i = info[s.id] || {};
        const model = i.model || (s.remote && s.remote.model) || null;
        const join = s.join && s.join.by ? `<span>${esc(s.join.by)}</span><small title="${esc(s.join.value || '')}">${esc(s.join.value || '')}</small>` : '<span class="unk">no rule matched</span>';
        const status = s.remote ? `on ${s.remote.host}, reported by its session hook · as of ${VT.ago(s.remote.as_of)} (not observed live from here)`
          : VT.liveTitle(s);
        const where = [s.branch || 'no branch', s.cwd || null].filter(Boolean).join(' · ');
        // a copy says what it copies even when its original is not listed here (outside the 7 days): by its own id
        const original = s.copy_of ? VT.sessionName(byId.get(s.copy_of) || { id: s.copy_of }, byId) : null;
        const copy = original ? `<small class="pg-blk ag-copy" data-testid="vt-agent-copy-of" title="a fork or an account move of ${esc(original)}: the work it repeats counts once, on the original">copy of ${esc(original)}</small>` : '';
        const folded = (s.copies || []).length ? ` · ${plural(s.copies.length, 'copy', 'copies')} counted once` : '';
        // the account on a phone, where its column has no room (docs/VIEWS.md: accounts show here and nowhere else)
        // WHY "unknown" for a null account (round 3, aruco-studio): the codex row's Account cell was blank
        const account = s.remote ? esc(s.remote.host + ' · ' + (s.account || 'unknown')) : s.account ? esc(s.account) : '<span class="unk">unknown</span>';
        const acctIn = `<span class="ag-acct-in" data-testid="vt-agent-account-inline"> · ${s.account || s.remote ? account : 'account unknown'}</span>`;
        const w = s.worked || {};
        const worked = s.remote ? `<span class="wk"><span>on ${esc(s.remote.host)}</span><small>${s.remote.last_event_ts ? 'last event ' + VT.ago(s.remote.last_event_ts) : 'no event time'}</small></span>`
          : `<span class="wk" title="${esc(`worked ${VT.dur(w.h24_s)} in 24 h, ${VT.dur(w.d7_s)} in 7 d${s.last_action ? '; last action ' + VT.ago(s.last_action.ts) : ''}`)}"><span>${w.h24_s ? VT.dur(w.h24_s) + ' in 24 h' : 'none in 24 h'}</span><small>${VT.dur(w.d7_s)} in 7 d · ${s.last_action ? VT.ago(s.last_action.ts) : 'no entry'}</small></span>`;
        // WHY three words: a session is live when its host's fresh live file lists it, not live when it does not, and
        // UNKNOWN when the file is stale, the pid unproven or the adapter blind (PEP 0011 §2.3): never "idle" for that
        const live = s.live === true ? 'yes' : s.live === false ? 'no' : 'unknown';
        const asof = `<small class="faint pg-blk" data-testid="vt-agent-live">live ${live}${s.remote ? ` · as of ${esc(VT.ago(s.remote.as_of))}` : ''}</small>`;
        // the fold: "N subagents" (and "N copies") under a parent's title, folded until clicked (calm: they are detail)
        const what = [subs ? plural(subs, 'subagent') : '', copies ? plural(copies, 'copy', 'copies') + (liveCopies ? ` (${liveCopies} live)` : '') : ''].filter(Boolean).join(' · ');
        const fold = n ? `<button class="ag-fold" data-act="agfold" data-id="${esc(s.id)}" data-testid="vt-agent-fold" aria-expanded="${unfolded}" title="${unfolded ? 'Fold' : 'Show'} its ${esc(what)}">${VT.ui.icon({ name: 'caret' })}${esc(what)}</button>` : '';
        // WHY "ended" only for live false (round 3, rig): an unknown liveness was dimmed and titled like an ended session
        const ended = s.remote ? !s.remote.current : s.live === false;
        return `<div class="pg-tr${ended ? ' ended' : ''}${s.live == null && !s.remote ? ' unknown' : ''}${depth ? ' ag-sub' : ''}" data-testid="vt-track-agent" data-session-id="${esc(s.id)}" data-depth="${depth}"${s.parent ? ` data-parent="${esc(s.parent)}"` : ''}${s.copy_of ? ` data-copy-of="${esc(s.copy_of)}"` : ''} data-live="${s.live === true ? 'true' : s.live === false ? 'false' : 'unknown'}" style="--depth:${depth}">
          <div class="nm">${VT.ui.statusDot({ kind: VT.sessionDot(s), title: status })}<span class="t2"><span class="t" title="${esc(title + ' · ' + s.id + (s.cwd ? ' · ' + s.cwd : ''))}">${esc(title)}</span>${copy}<small title="${esc(where)}">${esc(where)}${s.subagent_files ? ' · ' + plural(s.subagent_files, 'subagent file') : ''}${esc(folded)}${acctIn}</small>${fold}</span></div>
          <div class="pg-x wk ag-prov">${provider(s, i)}</div>
          <div class="pg-x wk ag-model"><span title="${esc(i.model_source || '')}">${model ? esc(model) : '<span class="unk">unknown</span>'}</span></div>
          <div class="pg-x wk ag-acct"><span>${account}</span></div>
          <div class="pg-x wk ag-join">${join}</div>
          <div><span class="stw ${esc(s.state.word)}" title="${esc(status)}">${esc(VT.WORD[s.state.word] || s.state.word)}</span>${asof}</div>
          <div class="pg-x ag-work">${worked}</div>
          <div class="pg-open ag-open">${VT.openLinks(s)}</div></div>`;
      }).join('')}</div>`;
  };

  // ------------------------------------------------------------------ auditor
  /**
   * @typedef {Object} AuditRoundsProps
   * @property {{rounds: {name: string, path: string, ts: string, verdict: string|null, tone: 'green'|'yellow'|'red'|'none',
   *   headline: string|null, took_s: number|null, model: string|null, effort: string|null}[], globs: string[],
   *   unknown: string|null}} audits trackDoc.audits
   * @property {string[]} [open] the rounds expanded (by file name)
   * @property {Object<string, {data: string|null, error: string|null}>} [bodies] an open round's file text, by name
   *   (absent: still reading)
   */
  /** Every audit round on a track: the last verdict, the split by verdict, the median time to a verdict, then one row
   *  per round that opens to its file. What was not recorded reads "unknown". @param {AuditRoundsProps} props */
  VT.ui.auditRounds = ({ audits, open = [], bodies = {} } = {}) => {
    const a = audits || {};
    const isOpen = new Set(open);
    const rounds = (a.rounds || []).slice().sort((x, y) => Date.parse(y.ts) - Date.parse(x.ts));
    if (!rounds.length) return `<p class="pg-p"><span class="unk pg-wrap">${esc(a.unknown || 'no audit rounds')}</span></p>${(a.globs || []).length ? `<div class="pg-note">globs: ${esc(a.globs.join(' · '))}</div>` : ''}`;
    const tones = { green: 0, yellow: 0, red: 0, none: 0 };
    rounds.forEach((r) => { tones[r.tone in tones ? r.tone : 'none']++; });
    const took = rounds.map((r) => r.took_s).filter((s) => s != null).sort((x, y) => x - y);
    const median = took.length ? took[Math.floor(took.length / 2)] : null;
    const last = rounds[0];
    const stats = `<div class="pg-stats">
      <span><small>Last verdict</small><b class="v-${esc(last.tone)}">${esc(last.verdict || 'no verdict')}</b></span>
      <span><small>Rounds</small><b class="num">${rounds.length}</b></span>
      <span><small>By verdict</small><b class="pg-tones">${tones.green ? `<span class="v-green">${tones.green} pass</span>` : ''}${tones.yellow ? `<span class="v-yellow">${tones.yellow} with fixes</span>` : ''}${tones.red ? `<span class="v-red">${tones.red} fail</span>` : ''}${tones.none ? `<span class="v-none">${tones.none} no verdict</span>` : ''}</b></span>
      ${took.length ? `<span><small>Median time to verdict</small><b class="num">${VT.dur(median)}</b><small>${took.length} of ${rounds.length} timed</small></span>` : ''}</div>`;
    const rows = rounds.map((r) => {
      const open = isOpen.has(r.name);
      let body = '';
      if (open) {
        const e = bodies[r.name] || {};
        body = `<pre class="pg-pre" data-testid="vt-audit-body">${e.data != null ? esc(e.data) : e.error ? 'Could not read the file: ' + esc(e.error) : 'Reading…'}</pre>`;
      }
      return `<div class="pg-au${open ? ' open' : ''}" data-testid="vt-audit-round" data-name="${esc(r.name)}">
        <button class="pg-auh" data-act="audit" data-id="${esc(r.name)}" aria-expanded="${open}" title="${esc(r.path)}">
          <span class="chev ${open ? '' : 'closed'}">${VT.ui.icon({ name: 'chev' })}</span>
          <span class="pg-verdict v-${esc(r.tone)}">${esc(r.verdict || 'no verdict')}</span>
          <span class="pg-aun"><span class="t">${esc(r.name)}</span><small>${esc(r.headline || '')}</small></span>
          <span class="pg-x num faint">${esc(VT.fmtDate(r.ts))} ${esc(VT.fmtTime(r.ts))}</span>
          <span class="pg-x pg-cut">${r.model ? esc(r.model) + (r.effort ? ' · ' + esc(r.effort) : '') : '<span class="unk">model unknown</span>'}</span>
          <span class="pg-x num">${r.took_s != null ? esc(VT.dur(r.took_s)) : '<span class="unk">unknown</span>'}</span></button>${body}</div>`;
    }).join('');
    return `${stats}<div class="pg-tbl pg-aus"><div class="pg-th"><div></div><div>Verdict</div><div>Round</div><div class="pg-x">Written</div><div class="pg-x">Model · effort</div><div class="pg-x">Took</div></div>${rows}</div>
      <div class="pg-note">${(a.globs || []).length ? `Audit files matched by ${esc(a.globs.join(' · '))}.` : 'Each round is an audit claim, recorded by the session that ran the audit (vt claim &lt;track&gt; audit --verdict … --file …): its verdict, model and file as said, never checked against a number.'}</div>`;
  };
  /** The Auditor tab: the track's audit claims (PEP 0011 §2.5), each opening to the file its claim names (a bundle ref). */
  function auditorTab(t, d) {
    const rounds = (d.audits && d.audits.rounds) || [];
    const open = rounds.map((r) => r.name).filter((name) => openAudits.has(name));
    const bodies = {};
    for (const name of open) {
      const r = rounds.find((x) => x.name === name);
      const url = r && r.path ? VT.B.ref(r.path) : null;
      bodies[name] = url ? loadText(url) : { data: null, error: 'the claim names no file' };
    }
    return VT.ui.auditRounds({ audits: d.audits, open, bodies });
  }

  // ------------------------------------------------------------------ reports (vibe-reports, newest first)
  /**
   * @typedef {Object} ReportsListProps
   * @property {string[]} reports the track file's refs.reports: bundle refs, newest first as vt state lists them
   * @property {number} [selected=0] the report shown
   * @property {Object<string, string>} [names] the track file's refs.names: a host-local ref's file name (K-09)
   */
  /** The Reports tab's list: one row per report the note's vibe-reports globs matched; the selected one is shown below
   *  in a sandboxed frame (its scripts run in an opaque origin), and every one opens on its own. A host-local report is
   *  named by its file name and "on this machine only", never by its key (polish W-08). @param {ReportsListProps} props */
  VT.ui.reportsList = ({ reports = [], selected = 0, names = {} } = {}) => {
    if (!reports.length) return '<div class="empty-state">No report matches this track\'s vibe-reports.</div>';
    return `<div class="rp-list" data-testid="vt-reports" role="list">${reports.map((ref, i) => {
      const local = VT.B.isLocal(ref);
      const name = VT.B.refName(ref, { names }) || 'a report';
      const where = local ? `on ${VT.B.machine()} only` : String(ref);
      return `<div class="rp-row${i === selected ? ' on' : ''}" role="listitem" data-testid="vt-report" data-ref="${esc(ref)}"><button class="rp-pick" data-act="rppick" data-id="${i}" aria-pressed="${i === selected}">${VT.ui.icon({ name: 'open' })}<span class="ell">${esc(name)}</span></button><small class="faint ell" title="${esc(where)}">${esc(where)}</small><a class="openag" href="${esc(VT.B.ref(ref) || '#')}" target="_blank" rel="noopener" data-testid="vt-report-open">Open on its own</a></div>`;
    }).join('')}</div>`;
  };
  function reportsTab(t, d, r) {
    const list = (d.refs && d.refs.reports) || [];
    const i = Math.max(0, Math.min(list.length - 1, parseInt(r.query.report || '0', 10) || 0));
    return `${VT.ui.reportsList({ reports: list, selected: i, names: (d.refs && d.refs.names) || {} })}${list.length && VT.keep ? `${VT.keep.slot(`report:${t.id}`, { mode: 'slot', cls: 'pg-tabframe-slot', testid: 'vt-report-slot' })}
      <div class="pg-note">The report as its track wrote it, sandboxed: its scripts run; it cannot reach this page.</div>` : ''}`;
  }
  const reportFrames = new Map();
  function mountReport(t, d, r) {
    const list = (d.refs && d.refs.reports) || [];
    if (!list.length || !VT.keep) return;
    const i = Math.max(0, Math.min(list.length - 1, parseInt(r.query.report || '0', 10) || 0));
    const src = VT.B.ref(list[i]);
    if (!src) return;
    let frame = reportFrames.get(t.id);
    if (!frame) {
      frame = document.createElement('iframe');
      // WHY allow-scripts and never allow-same-origin: a report is agent-written HTML (docs/peps/0006, "Rejected")
      frame.setAttribute('sandbox', 'allow-scripts');
      frame.setAttribute('referrerpolicy', 'no-referrer');
      frame.className = 'pg-tabframe';
      frame.dataset.testid = 'vt-report-frame';
      reportFrames.set(t.id, frame);
    }
    frame.title = VT.B.refName(list[i], d.refs) || 'a report';
    if (frame.getAttribute('src') !== src) frame.setAttribute('src', src);
    VT.keep.mount(`report:${t.id}`, frame, { mode: 'slot' });
  }

  // ------------------------------------------------------------------ the track header
  /**
   * @typedef {Object} NeedsBannerProps
   * @property {string} href                    Review, filtered to the track
   * @property {number} [blocking]              needs_you.blocking
   * @property {number} [open]                  needs_you.open
   * @property {number} [questions]             needs_you.open_questions.length
   * @property {number} [waitingSessions]       needs_you.waiting_sessions
   * @property {string} [why]                   track.state.why: said when no count is known
   * @property {number|null} [waitingSeconds]   the oldest one's age (VT.needAge); null: no badge
   * @property {number} [unknownAges]           how many have no recorded ask time
   */
  /** The amber "Needs you" callout under a track's title: what waits, how long, one click to Review.
   *  @param {NeedsBannerProps} props */
  VT.ui.needsBanner = ({ href, blocking, open, questions, waitingSessions, why, waitingSeconds = null, unknownAges } = {}) => {
    // WHY "3 open, 1 of them blocking" (V-12): "1 blocking · 3 open" read as four; blocking is part of the open count
    // (PEP 0011 §2.2: waiting on you = blocking + no_default + waiting)
    const count = open ? `${open} open${blocking ? `, <b>${blocking} of them blocking</b>` : ''}` : blocking ? `<b>${blocking} blocking</b>` : '';
    const parts = [count, questions ? plural(questions, 'open question') : '', waitingSessions ? `${plural(waitingSessions, 'session')} waiting` : ''].filter(Boolean).join(' · ');
    // WHY "age unknown" (V-12; PEP 0011 §2.2: a null created reads "age unknown", never now): a loop whose needs carry
    // no created time has vt state's waiting.oldest null, and the banner showed no age at all
    const age = waitingSeconds != null ? VT.ui.ageBadge({ seconds: waitingSeconds }) : open || blocking ? '<small class="faint" data-testid="vt-needs-age-unknown">age unknown</small>' : '';
    return `<a class="pg-callout warn" href="${esc(href || '#/review')}" data-testid="vt-track-needs">${VT.ui.statusDot({ kind: 'awaiting' })}<span class="pg-cb"><b class="warnword">Needs you</b> · ${parts || esc(why || 'unknown')} ${age}${unknownAges ? ` <small class="faint">${unknownAges} with no recorded ask time</small>` : ''}</span><span class="btn small">Open Review</span></a>`;
  };
  /**
   * @typedef {Object} TabsBarProps
   * @property {{id: string, label: string, note?: string|null, title?: string|null, custom?: boolean, more?: boolean}[]} tabs
   *   in order; `note` is the muted count after the label ("2 live"), `custom` marks the track's own tabs, `more` puts a
   *   tab under the "More" menu (shown in the list only while it is the open one)
   * @property {string} selected the open tab's id (one Tab stop: a roving tabindex)
   * @property {string} [label] the tablist's accessible name
   * @property {boolean} [menuOpen] the More menu is open
   */
  /** The track page's tab list: a WAI-ARIA tablist (arrows, Home, End move; the page owns the keys and the panel).
   *  With tabs marked `more`, the list ends in "More ▾" (a tab that opens a menu of them; the open one also shows in
   *  the list, so the reader always sees where they are). Without any, the markup is exactly the plain list.
   *  @param {TabsBarProps} props */
  VT.ui.tabsBar = ({ tabs, selected, label = 'Track sections', menuOpen = false } = {}) => {
    const all = tabs || [];
    const more = all.filter((x) => x.more);
    const pill = (x) => {
      const on = selected === x.id, k = esc(x.id);
      const text = `${esc(x.label)}${x.note != null ? ` <span class="faint">${esc(x.note)}</span>` : ''}`;
      return `<button class="pill ${on ? 'on' : ''}${x.custom ? ' pg-tab-custom' : ''}" role="tab" id="vt-tab-${k}" aria-selected="${on}" aria-controls="vt-tabpanel" tabindex="${on ? 0 : -1}" data-act="pgtab" data-id="${k}" data-testid="vt-track-tab-${k}"${x.title ? ` title="${esc(x.title)}"` : ''}>${text}</button>`;
    };
    // WHY a roving tabindex: one Tab stop for the whole list, arrows move within it (the WAI-ARIA tabs pattern)
    const list = all.filter((x) => !x.more || x.id === selected).map(pill).join('');
    if (!more.length) return `<div class="bar pg-tabs" role="tablist" aria-label="${esc(label)}" data-testid="vt-track-tabs">${list}</div>`;
    // WHY More is a tab that opens a menu (aria-haspopup on a tab is allowed): a tablist may hold only tabs; the menu
    // itself sits beside the list. It never selects a panel, so arrows pass over it without opening anything.
    const button = `<button class="pill pg-more${menuOpen ? ' open' : ''}" role="tab" id="vt-tab-more" aria-selected="false" aria-haspopup="menu" aria-expanded="${menuOpen}"${menuOpen ? ' aria-controls="vt-more-menu"' : ''} tabindex="-1" data-act="pgmore" data-id="pgmore" data-pop data-testid="vt-track-more">More <span aria-hidden="true">▾</span></button>`;
    const items = more.map((x) => `<button class="mi${selected === x.id ? ' on' : ''}${x.custom ? ' pg-tab-custom' : ''}" role="menuitem" tabindex="-1" data-act="pgtab" data-id="${esc(x.id)}" data-testid="vt-more-${esc(x.id)}"${selected === x.id ? ' aria-current="page"' : ''}${x.title ? ` title="${esc(x.title)}"` : ''}><span>${esc(x.label)}</span>${x.note != null && x.note !== '' ? `<span class="faint">${esc(x.note)}</span>` : ''}</button>`).join('');
    const menu = menuOpen ? `<div class="menu pg-more-menu" id="vt-more-menu" role="menu" aria-label="More sections" data-pop data-testid="vt-more-menu">${items}</div>` : '';
    return `<div class="pg-tabwrap"><div class="bar pg-tabs" role="tablist" aria-label="${esc(label)}" data-testid="vt-track-tabs">${list}${button}</div>${menu}</div>`;
  };
  const MODE = { optimize: 'Optimize', discover: 'Discover' };
  /**
   * @typedef {Object} TrackHeaderProps
   * @property {string} id                 track.id
   * @property {string} title              track.title (the h1; double-click renames it)
   * @property {string|null} [purpose]     track.purpose
   * @property {{word: string, why?: string}|null} [mode] track.mode; null reads "mode unknown"
   * @property {{id: string, title: string}[]} [ancestors] the tracks above it, top-level first: the crumb
   * @property {StateWordProps} state      the state word (VT.stateProps)
   * @property {string} [health]           track.health.color
   * @property {string|null} [lastAction]  ISO time of vt state's moving.last_activity (agent time or a producer write);
   *   null: "no activity in 7 d"
   * @property {NeedsBannerProps|null} [needs] the callout, when the track needs you
   * @property {string[]} [treeProblems]   a refused vibe-parent, each naming the note to fix
   * @property {string[]} [fileProblems]   trackDoc.files.problems: refused vibe-readme / vibe-tabs entries
   * @property {string|null} [renaming]    the rename input's HTML while the title is being renamed (rename.js)
   * @property {TabsBarProps} [tabs]       the tab list under the header
   * @property {{count: number|null}|null} [share] the owner's Share button: how many shares cover the track (null while
   *   read); absent in a share's export
   * @property {boolean|null} [ingested] whether this machine ingested any agent event (VT.B.ingested); false: with no
   *   last activity the line says "agents not ingested", never "no activity"
   */
  /** A track page's head: the breadcrumb (Home / every track above it / this one), the title and mode, the state line,
   *  the purpose, the needs callout, the tabs. The same head on every track (PEP 0011 §14). @param {TrackHeaderProps} props */
  VT.ui.trackHeader = ({ id, title, purpose, mode, ancestors = [], state, health, lastAction = null,
    needs = null, treeProblems = [], fileProblems = [], renaming = null, tabs = null, showMode = true,
    canRename = true, freshness = null, share = null, ingested = null } = {}) => {
    // showMode false: the data has no mode at all (a 0011 bundle), so there is nothing to call unknown
    const modeHtml = !showMode ? '' : mode ? `<span class="pg-mode m-${esc(mode.word)}" data-testid="vt-track-mode" title="${esc(mode.why || '')}">${esc(MODE[mode.word] || mode.word)}</span>`
      : '<span class="pg-mode" data-testid="vt-track-mode" title="the backend reported no mode">mode unknown</span>';
    const st = state || {};
    // WHY "last activity (agent or producer)" (V-12): the time is vt state's moving.last_activity, the newest of agent
    // time and producer writes, so "last action" misnamed a producer's write as an agent's
    // WHY the line keeps two lines' height and its whole text in its title (pages.css .pg-tsub; Zach, 2026-10-29,
    // fb-b64dda95: "The dashboard randomly shifts and moves while I'm reading it"): these are vt state's words, new on
    // every pass, and a why that grew onto another line moved the hero, the KPIs and everything under them 25 px
    const sub = [VT.ui.stateWord(st), esc(st.why), VT.ui.health({ color: health }), lastAction ? `<span data-testid="vt-track-last-activity">last activity (agent or producer) ${esc(VT.ago(lastAction))}</span>`
      : ingested === false ? '<span class="unk pg-in">no producer write in 7 d · agents not ingested</span>' : '<span class="unk pg-in">no activity in 7 d</span>'].join(' <span class="faint">·</span> ');
    const shareBtn = share ? `<button class="btn small ghost pg-share" data-act="share" data-id="${esc(id)}" data-testid="vt-track-share" title="Which shares cover this track (view-only)">${VT.ui.icon({ name: 'open' })}${share.count == null ? 'Share' : share.count ? `Shared · ${share.count}` : 'Not shared'}</button>` : '';
    const banner = (list, testid) => (list.length ? `<div class="banner" data-testid="${testid}">${list.map(esc).join('<br>')}</div>` : '');
    const above = ancestors.map((a) => `<a href="#/track/${encodeURIComponent(a.id)}" data-testid="vt-crumb-track">${esc(a.title)}</a> / `).join('');
    // the rename affordance only when the data allows a rename (absent, never greyed: docs/VIEWS.md)
    const h1 = renaming ? `<h1 class="editing">${renaming}</h1>` : canRename ? `<h1 data-rename="track:${encodeURIComponent(id)}:title" title="double-click to rename">${esc(title)}</h1>` : `<h1>${esc(title)}</h1>`;
    return `<div class="crumb" data-testid="vt-track-crumb"><a href="#/">Home</a> / ${above}<span>${esc(title)}</span></div>${banner(treeProblems, 'vt-track-tree-problem')}${banner(fileProblems, 'vt-track-files-problem')}
      <div class="pg-titlerow">${h1}${modeHtml}${shareBtn}</div>
      <p class="sub pg-tsub" data-testid="vt-track-sub" title="${sub.replace(/<[^>]*>/g, '').replace(/\s+/g, ' ').trim()}">${sub}</p>${freshness ? `<p class="pg-note pg-fresh" data-testid="vt-track-freshness" title="${esc(freshness)}">${esc(freshness)}</p>` : ''}${purpose ? `<p class="pg-purpose">${esc(purpose)}</p>` : ''}${needs ? VT.ui.needsBanner(needs) : ''}${tabs ? VT.ui.tabsBar(tabs) : ''}`;
  };

  // ------------------------------------------------------------------ the track file -> the parts' props
  // A track file (tracks/<id>.json, vt-state-track/1) mapped onto the props the parts above take. Every field is one
  // the file carries, renamed; what it does not carry is null and the part says "unknown" (P6: nothing is computed).
  const VERDICT_TONE = { pass: 'green', mixed: 'yellow', fail: 'red', blocked: 'red' };
  const mapped = new WeakMap();
  function trackDoc(id) {
    const e = VT.B.track(id);
    const f = e.data;
    if (!f) return { e, d: null };
    if (mapped.has(f)) return { e, d: mapped.get(f) };
    const refs = f.refs || {};
    const sessions = (f.sessions || []).map(VT.B.session);
    const claims = f.claims || [];
    const d = {
      file: f, generated_at: VT.B.bundle ? VT.B.bundle.generated_at : null,
      files: {
        readme: refs.readme ? { path: refs.readme, href: VT.B.ref(refs.readme), mtime: null, label: VT.B.refLabel(refs.readme, refs) } : null,
        tabs: (refs.tabs || []).map((x, i) => ({ i, title: x.title, path: x.ref, href: VT.B.ref(x.ref), mtime: null, label: VT.B.refLabel(x.ref, refs) })),
        // a producer folder with a catalog: the Results tab and the KPI head (kpi-chart.js reads it)
        kpi: (refs.kpi || []).some((k) => k && k.catalog),
        problems: (f.problems || []).map(VT.B.problemText),
      },
      // the hard gates: vt state's latest verdict on each, in the file's order (by `order` when the producer set one)
      kpis: { soft: [], summary: null, rung: null, unknown: (f.kpis || []).length ? null : 'this track has no KPI in the bundle',
        gates: (f.gates || []).map((g) => ({ id: g.id, label: g.title || g.id, unit: null, target: null,
          gate: { pass: g.pass === true ? true : g.pass === false ? false : null, why: g.pass === true ? 'pass' : g.pass === false ? 'fail' : 'not evaluated',
            value: null, iteration: g.t ? VT.fmtDate(g.t) : null } })) },
      timeline: (f.timeline || []).map((ev) => ({ ts: ev.ts, kind: ev.kind, title: ev.text, source: ev.ref || null })),
      worked_daily: f.worked_daily || [],
      sessions,
      agents: Object.fromEntries((f.sessions || []).map((s) => [s.sid, { model: s.model || null, provider: s.agent || null, model_source: null }])),
      audits: {
        rounds: claims.filter((c) => c.kind === 'audit').map((c) => ({ name: c.id, path: c.file || null, ts: c.ts, verdict: c.verdict || null,
          tone: VERDICT_TONE[c.verdict] || 'none', headline: c.text, took_s: null, model: (c.by || {}).model || null, effort: c.effort || null })),
        globs: [], unknown: 'no audit claims recorded for this track',
      },
      destination: f.destination || null, memory: f.memory || [], claims, needs: f.needs || [], spec: f.spec || null, refs,
    };
    mapped.set(f, d);
    return { e, d };
  }
  VT.trackDoc = (id) => trackDoc(id).d;

  // ------------------------------------------------------------------ destination and memory (PEP 0011 §2.6, §5)
  const COND = { true: ['met', 'p-true', '✓'], false: ['unmet', 'p-false', '✗'], null: ['unknown', 'p-unknown', '○'] };
  const DEST_WORD = { reached: 'reached', set: 'set', unset: 'not set' };
  /**
   * @typedef {Object} DestinationProps
   * @property {{goal: string|null, due: string|null, conditions: {cond: string, met: boolean|null, why: string}[]}|null}
   *   destination the track file's
   * @property {{status: string, met: number, of: number, due: string|null}|null} [summary] state.json's destination
   *   summary (vt state's status and its met-of count)
   */
  /** Where the track is headed (vibe-goal, -done-when, -target): the goal, each condition met, unmet or unknown, the due
   *  date. WHY no proposals (PEP 0011 §16; Zach, Oct 26: "Agents should be able to do everything a human can do"): an
   *  agent's vt set is applied as a person's is, so nothing waits here for an Accept. @param {DestinationProps} props */
  VT.ui.destination = ({ destination: dst = null, summary = null } = {}) => {
    const x = dst || {}, sm = summary || {};
    const conds = (x.conditions || []).map((c) => {
      const [word, cls, mark] = COND[c.met === true ? 'true' : c.met === false ? 'false' : 'null'];
      return `<div class="pg-gate" data-testid="vt-dest-cond" data-met="${word}"><span class="pg-gp ${cls}">${mark} ${word}</span><span class="pg-gl"><span class="t"><code>${esc(c.cond)}</code></span></span><span class="pg-gw"><span class="pg-wrap">${esc(c.why || '')}</span></span></div>`;
    }).join('');
    const status = sm.status ? `<span class="pg-tag dst-${esc(sm.status)}" data-testid="vt-dest-status" title="vt state's word for this destination">${esc(DEST_WORD[sm.status] || sm.status)}${sm.of ? ` · ${esc(sm.met)} of ${esc(sm.of)} met` : ''}</span>` : '';
    const due = x.due ? ` <span class="faint">· due ${esc(VT.fmtDate(x.due))}</span>` : '';
    const head = x.goal ? `<p class="pg-p dst-goal"><b>${esc(x.goal)}</b>${due} ${status}</p>`
      : `<p class="pg-p dst-goal"><span class="unk">No destination set</span>${due} ${status}</p>`;
    return `<section data-testid="vt-destination">${head}${conds ? `<div class="pg-card pg-gates">${conds}</div>` : ''}</section>`;
  };
  /** "Added by an agent": an agent adds a track without an accept (PEP 0011 §15, §16; Zach, Oct 26: "in the future no
   *  need to ask my permission of course to add new vibe tracks"), so the page names who added it, and Reject archives
   *  it (the writer host sets vibe-status: archived), Keep accepts it again. Provenance, never a gate: styled as what
   *  was said, apart from what was measured.
   *  @param {{addedBy: {record: string, by: Object, ts: string, decision: {verb: string, by: Object, ts: string}|null}|null,
   *    track?: string, canDecide?: boolean}} props addedBy: the track file's added_by (absent: a person added it) */
  VT.ui.addedBy = ({ addedBy = null, track = '', canDecide = false } = {}) => {
    if (!addedBy) return '';
    const by = addedBy.by || {};
    const who = [by.agent, by.model].filter(Boolean).join(' · ') || by.person || 'an agent';
    const sid = by.sid ? ` · <code>${esc(by.sid)}</code>` : '';
    const dec = addedBy.decision;
    const rejected = dec && dec.verb === 'reject';
    const decider = dec ? ([(dec.by || {}).agent, (dec.by || {}).model].filter(Boolean).join(' · ') || (dec.by || {}).person || 'someone') : '';
    const said = dec ? ` · ${rejected ? 'rejected, so archived' : 'kept'} by ${esc(decider)} ${esc(VT.ago(dec.ts))}` : ' · no accept needed; Reject archives it';
    const button = (verb, label) => `<button class="btn small" data-act="propdecide" data-verb="${verb}" data-track="${esc(track)}" data-record="${esc(addedBy.record)}" data-testid="vt-added-${verb}">${label}</button>`;
    const buttons = canDecide ? `<span class="pg-propact">${rejected ? button('accept', 'Keep') : button('reject', 'Reject')}</span>` : '';
    return `<div class="pg-callout pg-proposal" data-testid="vt-added-by" data-record="${esc(addedBy.record)}" data-decision="${esc(dec ? dec.verb : '')}"><span class="pg-cb"><span class="pg-tag prop-tag">added by agent</span> ${esc(who)} <small class="faint">${esc(VT.ago(addedBy.ts))}${sid}${said}</small></span>${buttons}</div>`;
  };
  const MEMORY_KIND = { decision: 'Decision', dead_end: 'Dead end', gotcha: 'Gotcha', convention: 'Convention' };
  /** The track's memory as the file orders it (every track above it first, top-level first, then its own; PEP 0011
   *  §14): rules of the road, then dead ends; a superseded line is shown struck, never dropped. A line filed on a track
   *  above says which ("from <title>"), so a parent's rule reads the same on every track under it.
   *  @param {{memory: Object[], titles?: Object<string, string>}} props titles: a track id -> its title, for "from" */
  VT.ui.memoryList = ({ memory = [], titles = {} } = {}) => {
    if (!memory.length) return '';
    // WHY any scope but "track" is inherited: an older bundle wrote the top-level track's memory under a scope that is
    // deprecated now (vt-state-track-1), and it is read the same way, as one filed above, naming no track
    const from = (m) => (m.scope && m.scope !== 'track' ? ` · from ${m.track ? (titles[m.track] || m.track) : 'its top-level track'}` : '');
    const row = (m) => `<div class="pg-tr${m.status === 'current' ? '' : ' ended'}" data-testid="vt-memory" data-status="${esc(m.status || '')}" data-kind="${esc(m.kind)}" data-scope="${esc(m.scope || '')}"${m.track ? ` data-track="${esc(m.track)}"` : ''}><div class="nm"><span class="t2"><span class="t${m.status === 'superseded' ? ' pg-struck' : ''}">${esc(m.text)}</span><small>${esc(MEMORY_KIND[m.kind] || m.kind)}${esc(from(m))}${m.why ? ' · ' + esc(m.why) : ''} · ${esc(VT.ago(m.ts))}${m.status && m.status !== 'current' ? ' · ' + esc(m.status) : ''}</small></span></div></div>`;
    const rules = memory.filter((m) => m.kind !== 'dead_end'), dead = memory.filter((m) => m.kind === 'dead_end');
    return `<h2 class="pg-h2">Rules of the road <span class="faint pg-hs">· what was decided, the tracks above this one first</span></h2><div class="pg-tbl" data-testid="vt-memory-rules">${rules.map(row).join('') || '<p class="faint pg-p">none</p>'}</div>`
      + (dead.length ? `<h2 class="pg-h2">Dead ends <span class="faint pg-hs">· tried, and why it did not work</span></h2><div class="pg-tbl" data-testid="vt-memory-dead">${dead.map(row).join('')}</div>` : '');
  };

  // ------------------------------------------------------------------ the page
  const TAB_LABEL = { overview: 'Overview', results: 'Results', spec: 'Spec', activity: 'Activity', agents: 'Agents', auditor: 'Auditor', reports: 'Reports' };
  /** The header's props from state.json's summary and the track file. */
  function header(t, d, tab) {
    const n = t.needs_you || {};
    const live = t.sessions_live;
    const covering = VT.B.onMachine() ? VT.B.sharesOf(t.id) : null;   // the shares vt serve says cover it (owner only)
    const rounds = d && d.audits ? (d.audits.rounds || []).length : null;
    const reports = d && d.refs ? (d.refs.reports || []).length : null;
    // WHY (polish W-10, K-07): a null live count is unknown (nothing ingested, or a live file past its ttl), said so;
    // "0 live" would claim no agent runs. A share that drops sessions has no summary to say it: no note.
    const agentsNote = live != null ? `${live} live` : VT.B.notIngested(t) ? 'not ingested' : VT.B.liveWhy(t) ? 'live unknown' : null;
    const note = { agents: agentsNote, auditor: rounds == null ? '' : plural(rounds, 'round'), spec: VT.spec ? VT.spec.note(t.id) : null,
      reports: reports ? String(reports) : null };
    const tabs = tabsFor(t, d).map((k) => {
      const custom = customOf(d, k), extra = extraOf(k);
      const more = !TOP.includes(k);
      if (custom) return { id: k, label: custom.title, title: custom.path, custom: true, more };
      if (extra) return { id: k, label: extra.label, note: extra.note && d ? extra.note(t, d) : null, more };
      return { id: k, label: TAB_LABEL[k], note: note[k] == null ? null : note[k], more };
    });
    // the breadcrumb walks state.json's parent chain, top-level first: every track above this one, whatever its depth
    const ancestors = VT.B.ancestors(t.id).map((a) => ({ id: a.id, title: a.title }));
    return VT.ui.trackHeader({
      id: t.id, title: t.title, purpose: null, mode: null, showMode: false, ancestors,
      canRename: VT.canRename ? VT.canRename() : false, freshness: VT.B.freshness(), ingested: VT.B.notIngested(t) ? false : VT.B.ingested(),
      state: VT.stateProps(t), health: t.health.color, lastAction: t.last_action ? t.last_action.ts : null,
      needs: t.state.word === 'needs_you' ? { href: `#/review?track=${encodeURIComponent(t.id)}`, blocking: n.blocking, open: n.open,
        questions: 0, waitingSessions: 0, why: n.why || t.state.why, waitingSeconds: VT.needAge(t), unknownAges: 0 } : null,
      treeProblems: [],
      // PEP 0020: a raw file's problem is said in full on its own tab, so the red line goes on every other tab only
      fileProblems: (((d && d.files) || {}).problems || []).filter((p) => !(tab === 'feedback' && /^feedback\/.+\.csv:/.test(p)) && !(tab === 'spec' && /^spec\/.+\.csv:/.test(p))),
      share: VT.B.onMachine() ? { count: covering ? covering.length : null } : null,
      renaming: VT.isRenaming('track', t.id, 'title') ? VT.rnInput('h1') : null,
      tabs: { tabs, selected: tab, menuOpen: VT.pop === 'pgmore' },
    });
  }
  // ?tab=sessions (links written before r3) opens Agents; ?tab=decisions (before the tab was renamed History, docs/peps/0022) opens History.
  const TAB_ALIASES = { sessions: 'agents', decisions: 'history' };
  const tabName = (k) => TAB_ALIASES[k] || k;
  const CUSTOM = /^custom-(\d+)$/;
  /** The note's n-th custom tab (trackDoc.files.tabs) for a tab key "custom-<n>", else null. */
  function customOf(d, k) {
    const m = CUSTOM.exec(k || '');
    return m && d && d.files ? (d.files.tabs || []).find((x) => x.i === +m[1]) || null : null;
  }
  // ------------------------------------------------------------------ one more tab: a clean place for it (none today)
  /** Tabs another part adds to the track page, each `{ id, label, when(t, d), render(t, d, r), after?(main, t, d),
   *  note?(t, d) }` (t: the state.json summary as the views read it, d: the mapped track file). Shown after the standard
   *  tabs and before the note's own (vibe-tabs), on a track where `when` holds. Empty, the page is exactly as it was.
   *  WHY a slot and no tab (Oct 25): a test-tracking lane will add a "Commits" tab to every track with sub-tracks; it
   *  registers here, VT.trackTabs.push({ id: 'commits', label: 'Commits', when: (t) => (t.children || []).length > 0,
   *  render }), in its own file, and changes nothing else on this page. */
  VT.trackTabs = VT.trackTabs || [];
  const extraOf = (k) => (k && !STANDARD.includes(k) ? VT.trackTabs.find((x) => x && x.id === k) || null : null);
  /** The tabs of this track, in order: the four that lead (TOP: Overview, Spec, Feedback, Iterations; Feedback and
      Iterations are other parts' tabs, VT.trackTabs), then what moves under More: the other standard ones (Results
      only with vibe-kpi, Reports only with vibe-reports), the other parts' tabs, then the note's own. */
  function tabsFor(t, d) {
    const files = (d && d.files) || {};
    // WHY Spec on every track (PEP 0019 §6): a track with no spec item and no feature tree shows how to start one
    const spec = !!VT.spec;
    // WHY Reports only when the note declares vibe-reports (Zach, Oct 9: "another tab for Reports"; absent, not greyed)
    const reports = !!(d && d.refs && (d.refs.reports || []).length);
    const extra = VT.trackTabs.filter((x) => x && x.id && extraOf(x.id) === x && (!x.when || (t && d && x.when(t, d)))).map((x) => x.id);
    const all = STANDARD.filter((k) => (k !== 'results' || files.kpi) && (k !== 'spec' || spec) && (k !== 'reports' || reports))
      .concat(extra).concat((files.tabs || []).map((x) => `custom-${x.i}`));
    return TOP.filter((k) => all.includes(k)).concat(all.filter((k) => !TOP.includes(k)));
  }
  /** The tab to show: the URL's, else the last standard tab opened, else Overview; one this track lacks is Overview.
      Before the track document arrives (it says which tabs exist) the asked-for tab stands. */
  function tabOf(r, t, d) {
    const want = [tabName(r.query.tab), tabName(S.trackTab)].filter(Boolean);
    if (!d) return want.find((k) => STANDARD.includes(k) || CUSTOM.test(k) || extraOf(k)) || 'overview';
    const have = tabsFor(t, d);
    return want.find((k) => have.includes(k)) || 'overview';
  }
  let refocusTab = false;      // a keyboard move re-renders the tab list: put focus back on the chosen tab
  const frames = new Map();    // "<track>:<i>" -> the custom tab's iframe (kept: a re-render must not reload it)
  /** A custom tab's body: its file in a sandboxed iframe, kept in a VT.keep host over this slot. */
  function customTab(t, d, k) {
    const c = customOf(d, k);
    if (!c) return '<div class="empty-state">This tab is no longer declared in the track note.</div>';
    if (c.missing) return `<p class="pg-p"><span class="unk pg-wrap">The note declares ${esc(c.path)}, which does not exist.</span></p>`;
    if (c.too_big) return `<p class="pg-p"><span class="unk pg-wrap">${esc(c.path)} is ${esc((c.bytes / 1048576).toFixed(1))} MB, over the 8 MB a custom tab is shown up to.</span></p>`;
    return `${VT.keep.slot(`tab:${t.id}:${c.i}`, { mode: 'slot', cls: 'pg-tabframe-slot', testid: 'vt-custom-slot' })}
      <div class="pg-note">${esc(c.title)} · the track's own page, sandboxed (its scripts run; it cannot reach this page) · <span title="${esc(VT.B.isLocal(c.path) ? c.label : c.path)}">${esc(c.label || String(c.path).split('/').pop())}</span>${c.mtime != null ? ` · updated ${esc(VT.ago(new Date(c.mtime * 1000).toISOString()))}` : ''}</div>`;
  }
  function mountCustom(t, d, k) {
    const c = customOf(d, k);
    if (!c || c.missing || c.too_big || !VT.keep) return;
    const id = `${t.id}:${c.i}`;
    // the bundle ref as it is (vt serve sends an ETag, so a changed file is re-read when the frame next loads)
    const src = c.href;
    if (!src) return;
    let frame = frames.get(id);
    if (!frame) {
      frame = document.createElement('iframe');
      // WHY allow-scripts and never allow-same-origin: the file is agent-written HTML served from this origin; with an
      // opaque origin its scripts run but cannot read the home's API, storage or DOM (docs/peps/0006, "Rejected").
      frame.setAttribute('sandbox', 'allow-scripts');
      frame.setAttribute('referrerpolicy', 'no-referrer');
      frame.className = 'pg-tabframe';
      frame.dataset.testid = 'vt-custom-frame';
      frames.set(id, frame);
    }
    frame.title = c.title;
    if (frame.getAttribute('src') !== src) frame.setAttribute('src', src);
    VT.keep.mount(`tab:${id}`, frame, { mode: 'slot' });
  }

  VT.page('track', {
    title: (r) => (VT.findTrack(r.id) || {}).title || 'Track',
    enter(r) {
      if (r.id) VT.markSeen(r.id);
      // an old link keeps working and the address bar says the new name
      if (r.query.tab === 'decisions') {
        r.query.tab = tabName(r.query.tab);
        try { history.replaceState(null, '', `#/track/${encodeURIComponent(r.id)}?tab=${r.query.tab}`); } catch (e) { /* file:// */ }
      }
      if (STANDARD.includes(tabName(r.query.tab))) { S.trackTab = tabName(r.query.tab); VT.save(); }
    },
    render(r) {
      const t0 = VT.findTrack(r.id);
      const { e, d } = trackDoc(r.id);
      if (!t0) {
        return `<div class="page pg" data-testid="vt-track-page"><div class="crumb"><a href="#/">Home</a> / ${esc(r.id)}</div><h1>${esc(r.id)}</h1>
          <div class="banner">No track "${esc(r.id)}" in this bundle.</div></div>`;
      }
      // state.json's summary leads; the track file adds its sessions (the Agents tab, the Open links)
      const t = Object.assign({}, t0, d ? { sessions: d.sessions } : {});
      const tab = tabOf(r, t, d);
      // a render replaces the tab list: a tab that had focus (a keyboard user) gets it back in after()
      const focused = document.activeElement;
      if (focused && focused.closest && focused.closest('.pg-tabs') && !refocusTab && !refocusMore) {
        if (focused.dataset.testid === 'vt-track-more') refocusMore = 'button'; else refocusTab = true;
      }
      if (VT.iterations && VT.iterations.hold) VT.iterations.hold();
      let body;
      if (!d) body = e.error ? `<div class="banner">The track file could not be read: ${esc(e.error)}</div>` : '<p class="faint pg-p">Reading the track file…</p>';
      else if (tab === 'results') body = VT.results ? VT.results.tab(t, d) : '';
      else if (tab === 'spec') body = VT.spec ? VT.spec.tab(t, d) : '';
      else if (CUSTOM.test(tab)) body = customTab(t, d, tab);
      else if (tab === 'activity') body = activity(t, d, r);
      else if (tab === 'reports') body = reportsTab(t, d, r);
      else if (tab === 'agents') {
        body = VT.ui.agentsTable({ sessions: t.sessions, agents: d.agents, ingested: VT.B.notIngested(t) ? false : VT.B.ingested(), open: S.agOpen || {},
          liveWhy: VT.B.liveWhy(t),
          // a share that leaves session rows out carries no sessions key in the track file (PEP 0011 §4)
          notShared: !VT.B.owner() && !Object.prototype.hasOwnProperty.call(d.file, 'sessions') });
      }
      else if (tab === 'auditor') body = auditorTab(t, d);
      else if (extraOf(tab)) body = extraOf(tab).render(t, d, r);
      else body = overview(t, d);
      // data-entity-track: the hover cards on this page read this track's facet catalogs (cards.js)
      const note = d && d.refs && d.refs.note ? VT.B.ref(d.refs.note) : null;
      return `<div class="page pg" data-testid="vt-track-page" data-track-id="${esc(t.id)}" data-tab="${tab}" data-entity-track="${esc(t.id)}">${header(t, d, tab)}<div class="pg-body" role="tabpanel" id="vt-tabpanel" aria-labelledby="vt-tab-${tab}">${body}</div>
        <div class="foot">Computed by vt state from the track note, its producers' files and the agents' events${t.as_of ? ` · data as of ${esc(t.as_of)}` : ''}${VT.push && VT.push.html() ? ` · ${VT.push.html()}` : ''}${note ? ` · <a href="${esc(note)}" target="_blank" rel="noopener" data-testid="vt-track-note">the note</a>` : ''}.</div></div>`;
    },
    after(main, r) {
      const d = trackDoc(r.id).d;
      const t = d && VT.findTrack(r.id) ? Object.assign({}, VT.findTrack(r.id), { sessions: d.sessions }) : null;
      const tab = tabOf(r, t, d);
      if (t && tab === 'results' && VT.results) VT.results.after(t, d);
      else if (t && VT.results && tab === 'overview') VT.results.prefetch(t, d);
      // PEP 0013 stage 1: the KPI head's data-ui views into their kept hosts (static/dataui.js); PEP 0014: the landing's
      // dashboard into its kept host (static/overview.js)
      if (t && tab === 'overview' && VT.overview && VT.overview.after) VT.overview.after(main, t, d);
      else if (VT.overview && VT.overview.switchBox) VT.overview.switchBox();
      if (t && tab === 'overview' && VT.dui && VT.dui.after) VT.dui.after(main, t);
      if (t && tab === 'overview' && VT.iterations && VT.iterations.after) VT.iterations.after(main, t, d, 'overview');
      if (t && CUSTOM.test(tab)) mountCustom(t, d, tab);
      if (t && tab === 'reports') mountReport(t, d, r);
      if (t && tab === 'spec' && VT.spec) VT.spec.after(main, t, d);
      if (t && extraOf(tab) && extraOf(tab).after) extraOf(tab).after(main, t, d);
      if (VT.readme) VT.readme.after(main);
      // preventScroll: a poll's re-render must never pull a reader who scrolled down back up to the tabs
      if (refocusTab) { refocusTab = false; const b = main.querySelector('.pg-tabs [aria-selected="true"]'); if (b) b.focus({ preventScroll: true }); }
      moreAfter(main);
      const peek = document.querySelector('vt-peek');
      if (peek) peek.setAttribute('data-entity-track', r.id);   // entity names in the drill-down get this track's cards
      measure(main);
      watch(main);
      // The side peek (vt-peek.js) lives outside the page; it takes the fresh documents after each render.
      if (VT.peek) VT.peek.sync();
    },
    key(ev) {
      const on = ev.target && ev.target.closest ? ev.target.closest('.pg-tabs [role="tab"]') : null;
      if (on && ['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(ev.key)) {
        const list = [...on.parentNode.querySelectorAll('[role="tab"]')];
        const at = list.indexOf(on);
        const next = ev.key === 'Home' ? 0 : ev.key === 'End' ? list.length - 1 : (at + (ev.key === 'ArrowRight' ? 1 : -1) + list.length) % list.length;
        // More selects no panel: focus moves onto it and nothing opens (Enter, Space or ↓ opens its menu)
        if (list[next].dataset.id === 'pgmore') { VT.pop = null; refocusMore = 'button'; return true; }
        VT.actions.pgtab(list[next]);
        refocusTab = true;
        return true;
      }
      return false;
    },
  });
  Object.assign(VT.actions, {
    pgtab(el) {
      // WHY replaceState: switching a tab is not a navigation, so it neither scrolls to the top nor fills Back.
      const tab = el.dataset.id, r = VT.route;
      // a pick from the More menu closes it and puts focus on the tab it opened
      if (el.closest && el.closest('.pg-more-menu')) { VT.pop = null; refocusTab = true; }
      if (STANDARD.includes(tab)) S.trackTab = tab;   // a custom tab belongs to its track: it is never carried to another
      r.query.tab = tab;
      try { history.replaceState(null, '', `#/track/${encodeURIComponent(r.id)}?tab=${tab}`); } catch (e) { /* file:// */ }
    },
    /** More ▾: opens or closes its menu (VT.pop, so a click elsewhere or Escape closes it as every popover here). */
    pgmore() { VT.pop = VT.pop === 'pgmore' ? null : 'pgmore'; },
    audit(el) { const n = el.dataset.id; if (openAudits.has(n)) openAudits.delete(n); else openAudits.add(n); },
    /** Folds or unfolds a session's subagent rows on the Agents tab (remembered per viewer, VT.S). */
    agfold(el) { const o = S.agOpen || (S.agOpen = {}); if (o[el.dataset.id]) delete o[el.dataset.id]; else o[el.dataset.id] = true; },
    /** An Activity filter chip; the URL keeps it (replaceState: a filter is not a navigation). */
    actkind(el) {
      const r = VT.route;
      r.query.kind = el.dataset.id === 'all' ? '' : el.dataset.id;
      try { history.replaceState(null, '', `#/track/${encodeURIComponent(r.id)}?tab=activity${r.query.kind ? '&kind=' + encodeURIComponent(r.query.kind) : ''}`); } catch (e) { /* file:// */ }
    },
    /** Picks the report the Reports tab shows. */
    rppick(el) {
      const r = VT.route;
      r.query.report = el.dataset.id;
      try { history.replaceState(null, '', `#/track/${encodeURIComponent(r.id)}?tab=reports&report=${encodeURIComponent(el.dataset.id)}`); } catch (e) { /* file:// */ }
    },
    /** Reject (or Keep) a track an agent added: one record (act/reject, act/accept); the writer host archives the note on
     *  its next pass, so the page says so and shows the new state with the next bundle. */
    propdecide(el) {
      const verb = el.dataset.verb === 'reject' ? 'reject' : 'accept';
      el.disabled = true;
      VT.B.act(verb, { track: el.dataset.track, record: el.dataset.record }).then((a) => {
        VT.toast(a.ok ? `${verb === 'accept' ? 'Accepted' : 'Rejected'}: the writer host applies it, then the page shows it.` : `Not sent: ${(a.body && a.body.error) || 'HTTP ' + a.status}`);
      }).catch((err) => VT.toast(`Not sent: ${err && err.message ? err.message : err}`)).finally(() => VT.refresh());
      return false;
    },
  });

  // ------------------------------------------------------------------ the More menu's keys and focus
  /* The menu follows the WAI-ARIA menu button pattern: Enter, Space or ↓ on More opens it on its first item (↑ on its
     last); ↑ ↓ Home End move inside it; Enter picks; Escape (or Tab) closes it and focus goes back to More. Its open
     state is VT.pop ('pgmore'), so a click elsewhere closes it, as every popover here. */
  let refocusMore = null;      // 'first' | 'last' | 'button': where focus goes after the next render
  function moreAfter(main) {
    const menu = main.querySelector('.pg-more-menu');
    const button = main.querySelector('[data-testid="vt-track-more"]');
    if (menu && button) {
      // under More, its left edge on More's, kept inside the page
      const wrap = menu.parentNode.getBoundingClientRect(), b = button.getBoundingClientRect();
      const left = Math.max(0, Math.min(b.left - wrap.left, wrap.width - menu.offsetWidth));
      menu.style.left = `${left}px`;
    }
    const want = refocusMore;
    refocusMore = null;
    if (!want) return;
    const items = menu ? [...menu.querySelectorAll('[role="menuitem"]')] : [];
    const el = want === 'button' || !items.length ? button : want === 'last' ? items[items.length - 1] : items[0];
    if (el) el.focus({ preventScroll: true });
  }
  document.addEventListener('keydown', (ev) => {
    if (!VT.route || VT.route.name !== 'track' || ev.metaKey || ev.ctrlKey || ev.altKey) return;
    const t = ev.target;
    const onMore = t && t.dataset && t.dataset.testid === 'vt-track-more';
    const item = t && t.closest ? t.closest('.pg-more-menu [role="menuitem"]') : null;
    if (onMore && ev.key === 'Escape' && VT.pop === 'pgmore') {
      ev.preventDefault(); ev.stopPropagation();
      VT.pop = null; refocusMore = 'button'; VT.render();
      return;
    }
    if (onMore && ['Enter', ' ', 'ArrowDown', 'ArrowUp'].includes(ev.key)) {
      ev.preventDefault(); ev.stopPropagation();
      VT.pop = 'pgmore';
      refocusMore = ev.key === 'ArrowUp' ? 'last' : 'first';
      VT.render();
      return;
    }
    if (!item) return;
    const items = [...item.parentNode.querySelectorAll('[role="menuitem"]')];
    const at = items.indexOf(item);
    if (['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(ev.key)) {
      ev.preventDefault(); ev.stopPropagation();
      const next = ev.key === 'Home' ? 0 : ev.key === 'End' ? items.length - 1 : (at + (ev.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length;
      items[next].focus({ preventScroll: true });
    } else if (ev.key === 'Escape' || ev.key === 'Tab') {
      if (ev.key === 'Escape') ev.preventDefault();
      ev.stopPropagation();
      VT.pop = null;
      refocusMore = 'button';
      VT.render();
    }
  }, true);

  /** The measured parts' widths (the KPI card sparkline, the L0 mini chart): a part drawn at another width is drawn
   *  again at this one. */
  function measure(main) {
    for (const key of ['kcard', 'vtkmini']) {
      const el = main.querySelector(`[data-pgw="${key}"]`);
      if (!el) continue;
      const w = Math.floor(el.clientWidth);
      if (w > 40 && Math.abs(w - W[key]) > 1) { W[key] = w; requestAnimationFrame(() => VT.render()); }
    }
  }
  // WHY a ResizeObserver on the measured parts (round 3, kinsim): the L0 mini chart is drawn at a measured width, and
  // only a window resize redrew it; opening the V2 side panel narrows the main area without one, so the chart kept its
  // old viewBox (scaled to 0.66, labels 11 px) until the next poll. Each render replaces the parts, so it re-observes.
  let observer = null, watched = null;
  function watch(main) {
    if (typeof ResizeObserver !== 'function') return;
    watched = main;
    if (!observer) observer = new ResizeObserver(() => { if (watched && watched.isConnected) measure(watched); });
    observer.disconnect();
    for (const el of main.querySelectorAll('[data-pgw]')) observer.observe(el);
  }
  let resizeTimer = null;
  window.addEventListener('resize', () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => { if (VT.route && VT.route.name === 'track' && VT.doc) VT.render(); }, 120);
  });
})();
