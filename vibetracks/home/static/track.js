/* Vibe Tracks home · Track page (B2, 2026-10-09): GET track?id= (vibetracks-home-track/1) beside the home doc, the
   roadmap projector's document (../roadmap/doc?track=, 404 when the track has none) and one audit file at a time
   (audit?track=&name=, text/plain). Standard tabs, the same on every track: Overview (the README, every soft KPI side
   by side, hard gates, the rung ladder), Results (only with vibe-kpi: the pivot over the run table, results.js), Spec
   (only with vibe-spec: the computed feature tree, spec.js, docs/peps/0007),
   Activity (a read-only timeline), Agents (every session the join matched, with its Open links) and Auditor (each
   audit round, its file one click away). Then the note's own tabs (vibe-tabs, at most six): its self-contained HTML in
   a sandboxed iframe (docs/peps/0006, "Tabs"). The tab is in the URL (?tab=); the tab list is a keyboard tablist
   (arrows, Home, End). A reading the backend could not take says "unknown" or the document's own reason, never 0 and
   never "fine". K toggles KPI Cards / Rows. */
(function () {
  'use strict';
  const VT = window.VT;
  const esc = VT.esc;
  const S = VT.S;
  const STANDARD = ['overview', 'results', 'spec', 'activity', 'agents', 'auditor'];
  const W = { kcard: 200, vtkmini: 420 };   // the KPI card sparkline and the L0 mini chart widths, measured after each render
  const openAudits = new Set();             // audit rounds expanded on this visit (by file name)

  const fmtNum = (v) => (typeof v === 'number' ? String(+v.toPrecision(6)) : String(v));
  const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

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
  function valueHtml(k) {
    const pt = lastMeasured(k);
    if (!pt) return '<span class="unk-big">not measured yet</span>';
    const unit = pt.of != null ? `<span class="pg-of">of ${esc(fmtNum(pt.of))}</span>` : k.unit ? `<span class="pg-of">${esc(k.unit)}</span>` : '';
    return `<b class="num">${esc(fmtNum(pt.value))}</b>${unit}`;
  }
  const targetText = (k) => (k.target && k.target.label ? k.target.label : k.target && k.target.value != null ? `target ${fmtNum(k.target.value)}` : 'no target');
  const targetVal = (k) => (k.target && typeof k.target.value === 'number' ? k.target.value : null);
  function kTitle(k) {
    const pt = lastMeasured(k);
    return [k.label, pt ? `last measured ${pt.iteration || ''}${pt.date ? ' · ' + VT.fmtDate(pt.date) : ''}` : 'not measured yet',
      k.baseline ? `baseline ${k.baseline.label}: ${fmtNum(k.baseline.value)}` : null, k.note].filter(Boolean).join('\n');
  }
  const spark = (k, w, h) => VT.ui.sparkline({ values: (k.series || []).map((p) => (p.measured === false ? null : p.value)), width: w, height: h, target: targetVal(k) });
  const nsTag = '<span class="pg-tag" title="the track\'s north-star KPI">north star</span>';
  const tone = (k) => (k.status && k.status.tone === 'warn' ? ' warn' : '');

  // WHY a separate stale line and a wrapping status on header tiles (proof phase, Oct 11): with "stale since …" first
  // in one ellipsised line, the card hid the status word (estimate / stand-in) and the "better elsewhere" line the
  // grasping contract requires on every header tile. The adapter sends status.stale and status.core beside status.word.
  function statusHtml(k) {
    const st = k.status || {};
    const core = st.core != null ? st.core : st.word;
    const coreTone = st.core != null ? (st.core_tone === 'warn' ? ' warn' : '') : tone(k);
    const wrap = k.level === 'header' ? ' wrap' : '';
    return `${st.stale ? `<div class="pg-kst warn wrap" data-testid="vt-kpi-stale">${esc(st.stale)}</div>` : ''}<div class="pg-kst${wrap}${coreTone}" data-testid="vt-kpi-status">${esc(core || 'status unknown')}</div>`;
  }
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
   * @typedef {Object} KpiCardsProps
   * @property {SoftKpi[]} kpis       north star first (the part sorts)
   * @property {'cards'|'rows'} [view] cards side by side, or one table row each (the viewer's K toggle)
   * @property {number} [sparkWidth]  a card's sparkline width, px (the page measures the card: data-pgw="kcard")
   */
  /** Every soft KPI side by side, so a trade-off shows: label, latest reading (or "not measured yet"), target, trend
   *  and the loop's own status words. @param {KpiCardsProps} props */
  VT.ui.kpiCards = ({ kpis, view = 'cards', sparkWidth = 200 } = {}) => {
    const list = northFirst(kpis);
    if (!list.length) return '<p class="pg-p" data-testid="vt-kpi-none"><span class="unk pg-wrap">unknown: the loop reports no KPI</span></p>';
    return view === 'rows' ? kpiRows(list) : kpiCards(list, sparkWidth);
  };
  function kpiCards(soft, sparkWidth) {
    return `<div class="pg-kcards">${soft.map((k) => `<div class="pg-kcard${k.north_star ? ' ns' : ''}" data-testid="vt-kpi-card" data-kpi-id="${esc(k.id)}" title="${esc(kTitle(k))}">
      <div class="pg-kl"><span class="ell">${esc(k.label)}</span>${k.north_star ? nsTag : ''}</div>
      <div class="pg-kv">${valueHtml(k)}</div>
      <div class="pg-kt"><span class="faint ell">${esc(targetText(k))}</span></div>
      <div class="pg-ks" data-pgw="kcard">${spark(k, sparkWidth, 40)}</div>
      ${statusHtml(k)}</div>`).join('')}</div>`;
  }
  function kpiRows(soft) {
    return `<div class="pg-tbl pg-krows"><div class="pg-th"><div>Soft KPI</div><div>Now</div><div class="pg-x">Target</div><div class="pg-x">Trend</div><div class="pg-x">Status</div></div>
      ${soft.map((k) => `<div class="pg-tr${k.north_star ? ' ns' : ''}" data-testid="vt-kpi-row" data-kpi-id="${esc(k.id)}" title="${esc(kTitle(k))}">
        <div class="nm"><span class="t">${esc(k.label)}</span>${k.north_star ? nsTag : ''}</div><div class="pg-kv sm">${valueHtml(k)}</div>
        <div class="pg-x faint pg-cut">${esc(targetText(k))}</div><div class="pg-x">${spark(k, 112, 22)}</div><div class="pg-x pg-kst pg-cut${tone(k)}">${esc(k.status ? k.status.word : 'status unknown')}</div></div>`).join('')}</div>`;
  }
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
  /** The roadmap part of a track page: a roadmap document the bundle names (none does yet: the projectors retire into
   *  the spec tree and the gates' order, PEP 0011 §2.2), handed to the ladder; nothing when there is none. */
  function roadmap(t, d) {
    const ref = d.roadmap && d.roadmap.href ? d.roadmap.href : null;
    if (!ref) return '';
    const e = VT.load(ref, 60000);
    return `<h2 class="pg-h2">Roadmap <span class="faint pg-hs">· rung ladder</span></h2>${VT.ui.rungLadder({ roadmap: e.data, error: e.error, status: e.status, rung: (d.kpis || {}).rung || null })}`;
  }

  // ------------------------------------------------------------------ milestones: the loop's own milestone ladder
  // WHY rendered as written: the adapter reads the loop's milestone file (grasping: roadmap_v4.json, grasp-roadmap/1);
  // today's value carries the label it came with ("recorded …, not yet re-proved"), never a verdict computed here.
  /**
   * @typedef {Object} MilestonesProps
   * @property {Object|null} milestones trackDoc.milestones (the loop's milestone file as the adapter read it): {items[{id,
   *   title, status, rung, rungs[], today{display, label, comparable_to_published}, bar{rung, title, metric, done_when[],
   *   comparison}, blocked_by[]}], needs_you[{id, q, default}], needs_you_total, needs_you_source, model_queue[],
   *   env_queue[], source, as_of{note}}; nothing is drawn without items
   */
  /** The loop's own milestone ladder: each milestone's rungs, its current rung and today's value against its bar.
   *  @param {MilestonesProps} props */
  VT.ui.milestones = ({ milestones: ms } = {}) => {
    if (!ms || !(ms.items || []).length) return '';
    const rows = ms.items.map((m) => {
      const r = m.rung;
      const sq = (m.rungs || []).map((x) => `<i class="pg-rung s-${esc(x.status)}${r && x.id === r.id ? ' front' : ''}" title="${esc(`${x.id} · ${x.title} · ${RUNG_WORD[x.status] || x.status}`)}"></i>`).join('');
      const today = m.today || {};
      const bar = m.bar ? `<small class="faint pg-wrap" title="${esc((m.bar.done_when || []).join('\n\n'))}">bar · ${esc(m.bar.rung)} ${esc(m.bar.title || '')}${m.bar.metric ? ' · ' + esc(m.bar.metric) : ''}</small>` : '<small class="unk">no done rung named</small>';
      const blocked = (m.blocked_by || []).length ? `<small class="warnword pg-wrap">blocked by ${esc(m.blocked_by.join(' · '))}</small>` : '';
      return `<div class="pg-gate pg-ms" data-testid="vt-milestone" data-milestone-id="${esc(m.id)}" data-status="${esc(m.status)}">
        <span class="pg-gp p-${m.status === 'green' || m.status === 'done' ? 'true' : 'unknown'}">${esc(RUNG_WORD[m.status] || m.status || 'unknown')}</span>
        <span class="pg-gl"><span class="t">${esc(m.title || m.id)} <span class="faint">${esc(m.id)}</span></span>
          <span class="pg-rungs">${sq}</span>
          <small>${r ? `current rung ${esc(r.id)} · ${esc(r.title || '')} · ${esc(RUNG_WORD[r.status] || r.status)}` : 'every rung green'}</small>${bar}${blocked}</span>
        <span class="pg-gw"><span class="pg-wrap">${today.display ? esc(today.display) : '<span class="unk">no value yet</span>'}</span><small class="faint">${esc(today.label || '')}${m.bar && m.bar.comparison === 'published' && !today.comparable_to_published ? ' · not comparable to published' : ''}</small></span></div>`;
    }).join('');
    const needs = (ms.needs_you || []).map((n) => `<div class="pg-mqrow"><b>${esc(n.id)}</b><span class="pg-wrap">${esc(n.q || '')}<small class="faint">default if you say nothing: ${esc(n.default || 'none stated')}</small></span></div>`).join('');
    const queue = (list) => (list || []).map((q) => `<div class="pg-mqrow"><b>${esc(q.id)}</b><span class="pg-wrap">${esc(q.title || '')}<small class="faint">${esc(q.status || '')}${(q.unlocks || []).length ? ' · unlocks ' + esc(q.unlocks.join(', ')) : ''}</small></span></div>`).join('') || '<p class="faint pg-p">nothing next</p>';
    const more = ms.needs_you_total > (ms.needs_you || []).length ? ` <span class="faint">· ${ms.needs_you_total - ms.needs_you.length} more in the file</span>` : '';
    return `<h2 class="pg-h2">Milestones <span class="faint pg-hs">· the loop's ladder, current rung, today's value against the bar</span></h2>
      <div class="pg-card pg-gates" data-testid="vt-milestones">${rows}</div>
      <div class="pg-mq">
        ${needs ? `<div class="pg-card"><div class="pg-mqh">Decisions from the loop${ms.needs_you_source ? ` <span class="faint">· ${esc(String(ms.needs_you_source).split('/').pop())}</span>` : ''}${more}</div>${needs}</div>` : ''}
        <div class="pg-card"><div class="pg-mqh">Next in the model queue</div>${queue(ms.model_queue)}</div>
        <div class="pg-card"><div class="pg-mqh">Next in the env queue</div>${queue(ms.env_queue)}</div></div>
      <div class="pg-note">${esc(ms.source || '')}${ms.as_of && ms.as_of.note ? ' · ' + esc(ms.as_of.note) : ''}</div>`;
  };

  /** The Overview, in the brief's order (docs/VIEWS.md, "Track · Overview"): README, destination, KPIs and gates,
   *  rules of the road and dead ends, what was claimed, sub-tracks. E2 finalises the layout; this is the data. */
  function overview(t, d) {
    const readme = VT.readme ? VT.readme.block(t, (d.files || {}).readme) : '';
    const dest = `<h2 class="pg-h2">Destination <span class="faint pg-hs">· set by a person; an agent's change is a proposal</span></h2>${VT.ui.destination({ destination: d.destination, track: t.id, canDecide: VT.B.can('edit') })}`;
    return readme + dest + overviewBody(t, d) + VT.ui.memoryList({ memory: d.memory }) + VT.ui.claimsList({ claims: d.claims }) + subtracks(t, d);
  }
  function overviewBody(t, d) {
    const k = d.kpis || {};
    const soft = (k.soft || []).slice().sort((a, b) => (b.north_star ? 1 : 0) - (a.north_star ? 1 : 0));
    const gl = (k.gates || []).slice().sort((a, b) => (b.north_star ? 1 : 0) - (a.north_star ? 1 : 0));
    const nsGate = gl.find((g) => g.north_star);
    const toggle = `<span class="seg" data-testid="vt-kpi-toggle" title="Cards or Rows (K)"><button class="${S.kpiView === 'cards' ? 'on' : ''}" data-act="kpiview" data-id="cards">Cards</button><button class="${S.kpiView === 'rows' ? 'on' : ''}" data-act="kpiview" data-id="rows">Rows</button></span>`;
    let softHtml;
    // WHY fold the detail (proof phase, Oct 11): when an adapter leads with a scoreboard header, its older KPIs (grasping:
    // the v4 gallery's best single seeds) sat beside the header with equal weight and contradicted it. They stay one
    // click away, closed by default.
    const head = soft.filter((x) => x.level !== 'detail'), folded = soft.filter((x) => x.level === 'detail');
    const view = (list) => VT.ui.kpiCards({ kpis: list, view: S.kpiView === 'rows' ? 'rows' : 'cards', sparkWidth: W.kcard });
    if (head.length && folded.length) softHtml = `${view(head)}<details class="pg-detail" data-testid="vt-kpi-detail"><summary>Detail (v4 gallery verdicts) · ${folded.length} KPI${folded.length === 1 ? '' : 's'}</summary>${view(folded)}</details>`;
    else if (soft.length) softHtml = view(soft);
    else softHtml = `<p class="pg-p"><span class="unk pg-wrap">unknown: ${esc(k.unknown || (gl.length ? 'the loop reports only hard gates' : 'the loop reports no KPI'))}</span></p>`;
    const summary = k.summary ? `<div class="pg-summary"><span class="faint">Loop says</span> ${esc(k.summary)}</div>` : '';
    // WHY computed KPIs lead (docs/peps/0005; Zach, Oct 14: "a lot of the KPIs and summaries being calculated vs entered
    // manually"): when the track's note says vibe-kpi, its L0 tile and L1 tiles come first and the adapter's tiles fold
    // under them as the legacy tiles until Zach picks; a track without vibe-kpi (404) renders exactly as before.
    // WHY ask only when the note says vibe-kpi (trackDoc.files.kpi): the KPI document of any other track is a 404 by
    // contract, which the browser logs as a console error on every visit.
    const asks = !d.files || d.files.kpi;
    const computed = asks && VT.kpi && VT.kpi.section ? VT.kpi.section(t, W.vtkmini) : null;
    if (computed && computed.ok) {
      const legacy = soft.length ? `<details class="pg-detail" data-testid="vt-kpi-legacy"><summary>The adapter's tiles (legacy, until you pick) · ${soft.length} KPI${soft.length === 1 ? '' : 's'}</summary>${toggle}${softHtml}</details>` : '';
      return `${summary}
      <h2 class="pg-h2 bar2">KPIs <span class="faint pg-hs">· computed from runs; the headline, then its drivers</span></h2>${computed.html}${legacy}
      <h2 class="pg-h2">Hard gates <span class="faint pg-hs">· pass / fail, never averaged in</span></h2>${VT.ui.hardGates({ gates: gl })}
      ${VT.ui.milestones({ milestones: d.milestones })}${roadmap(t, d)}`;
    }
    return `${summary}${computed ? computed.html : ''}
      <h2 class="pg-h2 bar2">KPIs <span class="faint pg-hs">· computed from runs</span><span class="spacer"></span>${soft.length ? toggle : ''}</h2>
      ${nsGate ? `<p class="pg-p faint">The north star, ${esc(nsGate.label)}, is a hard gate below.</p>` : ''}${softHtml}
      ${gl.length ? `<h2 class="pg-h2">Hard gates <span class="faint pg-hs">· pass / fail, never averaged in</span></h2>${VT.ui.hardGates({ gates: gl })}` : ''}
      ${VT.ui.milestones({ milestones: d.milestones })}${roadmap(t, d)}`;
  }

  // ------------------------------------------------------------------ sub-tracks (docs/peps/0005, "Nested tracks")
  // WHY direct children only (detail.tree): each child row wears its own subtree's worst state, so a grandchild that
  // needs you still shows here, one level down, and is never listed twice.
  function subtracks(t, d) {
    // the direct children state.json lists, each with its own state, roll-up and headline (vt state's)
    const rows = (t.children || []).map((id) => VT.findTrack(id)).filter(Boolean).map((c) => ({
      track: c.id, title: c.title, state: c.state, health: c.health, rollup: c.rollup, children: (c.children || []).length,
      group: false, unknown: c.progress.unknown || 'no headline KPI',
      kpi: c.headline && c.headline.value != null ? { label: c.headline.title || c.headline.kpi, unit: c.headline.unit || null,
        series: [{ value: c.headline.value, measured: true, iteration: c.headline.t ? VT.fmtDate(c.headline.t) : null }] } : null,
    }));
    if (!rows.length) return '';
    const tree = VT.treeOf(VT.tracks());
    const kpi = (x) => {
      const k = x.kpi;
      const last = k ? (k.series || []).filter((v) => v.measured && v.value != null).pop() : null;
      if (!last) return `<span class="unk" title="${esc(x.unknown || 'not measured yet')}">${esc(k ? 'not measured yet' : x.unknown || 'unknown')}</span>`;
      return `<span class="num" title="${esc(k.label + (last.iteration ? ' · ' + last.iteration : ''))}">${esc(fmtNum(last.value) + (last.of != null ? ' / ' + fmtNum(last.of) : k.unit ? ' ' + k.unit : ''))}</span><small class="faint pg-cut">${esc(k.label || '')}</small>`;
    };
    const body = rows.map((x) => {
      const c = VT.findTrack(x.track) || { id: x.track, title: x.title, state: x.state, health: x.health, tree: { group: x.group }, rollup: x.rollup, last_action: null };
      const dot = x.children ? VT.treeDot(c, tree) : VT.trackDot(c);
      const roll = x.children && x.rollup ? ` <small class="faint">· ${esc(VT.treeWhy(c, tree))}</small>` : '';
      return `<div class="pg-tr" data-testid="vt-subtrack" data-track-id="${esc(x.track)}" data-dot="${dot}"${x.rollup ? ` data-rollup="${esc(x.rollup.word)}"` : ''}>
        <div class="nm">${VT.treeLead(c, dot)}<span class="t2"><a class="t" href="#/track/${encodeURIComponent(x.track)}" title="${esc(x.title)}">${esc(x.title)}</a><small title="${esc(x.state.why || '')}">${esc(x.state.why || '')}${roll}</small></span></div>
        <div class="wk pg-x">${kpi(x)}</div>
        <div>${VT.ui.stateWord(Object.assign(VT.stateProps(c), { plain: true }))}</div></div>`;
    }).join('');
    return `<h2 class="pg-h2" data-testid="vt-subtracks-h">Sub-tracks <span class="faint pg-hs">· ${plural(rows.length, 'direct sub-track')}, each with its L0 KPI and its subtree's worst state</span></h2>
      <div class="pg-tbl pg-subtracks" data-testid="vt-subtracks"><div class="pg-th"><div>Sub-track</div><div class="pg-x">L0 KPI</div><div>State</div></div>${body}</div>`;
  }

  // ------------------------------------------------------------------ activity
  const KIND = { action: 'agent', session: 'session', error: 'error', iteration: 'iteration', loop: 'loop', need: 'needs you', audit: 'audit' };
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
      h += `<div class="pg-ev k-${esc(ev.kind)}" data-testid="vt-timeline-event" data-kind="${esc(ev.kind)}" title="${esc(ev.source || 'no source recorded')}">
        <span class="pg-et num">${ev.date_only ? '<span class="faint" title="the source records a date only">day</span>' : esc(VT.fmtTime(ev.ts))}</span>
        <span class="pg-ek"><i></i>${esc(KIND[ev.kind] || ev.kind)}</span>
        <span class="pg-ex"><span class="pg-etl">${esc(ev.title)}</span>${ev.detail ? `<small>${esc(ev.detail)}</small>` : ''}</span></div>`;
    }
    return h + '</div>';
  };
  function activity(t, d) {
    return `<p class="pg-p faint">Read-only: computed by vt state from the agents' events, the producers' files and the records. Nothing here is editable; hover an event for its source.</p>
      <h2 class="pg-h2">Agent hours per day <span class="faint pg-hs">· last 7 days, not a KPI</span></h2>${VT.ui.agentHours({ days: d.worked_daily })}
      <h2 class="pg-h2">Timeline <span class="faint pg-hs">· newest first · ${(d.timeline || []).length} events</span></h2>${VT.ui.timeline({ events: d.timeline })}`;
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
   */
  /** Every agent session matched to a track in the last 7 days, live ones first: provider, model, account, the rule
   *  that joined it, its state, hours worked and how to open it. @param {AgentsTableProps} props */
  VT.ui.agentsTable = ({ sessions, agents } = {}) => {
    const at = (s) => Math.max(s.last_action ? Date.parse(s.last_action.ts) : 0, s.remote && s.remote.last_event_ts ? Date.parse(s.remote.last_event_ts) : 0);
    const now = (s) => s.live || (s.remote && s.remote.current);
    const list = (sessions || []).slice().sort((a, b) => (now(b) ? 1 : 0) - (now(a) ? 1 : 0) || at(b) - at(a));
    if (!list.length) return '<div class="empty-state">No agent matched this track in the last 7 days.</div>';
    const info = agents || {};
    return `<div class="pg-tbl pg-tagents" data-testid="vt-track-agents"><div class="pg-th"><div>Agent · branch / folder</div><div class="pg-x">Provider</div><div class="pg-x">Model</div><div class="pg-x">Account</div><div class="pg-x">Joined by</div><div>State</div><div class="pg-x">Worked</div><div class="pg-x">Open</div></div>
      ${list.map((s) => {
        // no title: the first 8 characters of the agent's own id (a sid reads "<agent>:<native id>")
        const title = s.title || String(s.id).slice(String(s.id).indexOf(':') + 1).slice(0, 8);
        const i = info[s.id] || {};
        const model = i.model || (s.remote && s.remote.model) || null;
        const join = s.join && s.join.by ? `<span>${esc(s.join.by)}</span><small title="${esc(s.join.value || '')}">${esc(s.join.value || '')}</small>` : '<span class="unk">no rule matched</span>';
        const status = s.remote ? `on ${s.remote.host}, reported by its session hook · as of ${VT.ago(s.remote.as_of)} (not observed live from here)`
          : s.live ? `live · ${s.status || 'unknown status'}${s.waiting_for ? ' (' + s.waiting_for + ')' : ''}` : 'ended (no live process)';
        const where = [s.branch || 'no branch', s.cwd || null].filter(Boolean).join(' · ');
        const w = s.worked || {};
        const worked = s.remote ? `<span class="wk"><span>on ${esc(s.remote.host)}</span><small>${s.remote.last_event_ts ? 'last event ' + VT.ago(s.remote.last_event_ts) : 'no event time'}</small></span>`
          : `<span class="wk" title="${esc(`worked ${VT.dur(w.h24_s)} in 24 h, ${VT.dur(w.d7_s)} in 7 d${s.last_action ? '; last action ' + VT.ago(s.last_action.ts) : ''}`)}"><span>${w.h24_s ? VT.dur(w.h24_s) + ' in 24 h' : 'none in 24 h'}</span><small>${VT.dur(w.d7_s)} in 7 d · ${s.last_action ? VT.ago(s.last_action.ts) : 'no entry'}</small></span>`;
        const asof = s.remote ? ` <small class="faint pg-blk">as of ${esc(VT.ago(s.remote.as_of))}</small>` : (s.live || s.state.word === 'ended' ? '' : '<small class="faint pg-blk">ended</small>');
        return `<div class="pg-tr${now(s) ? '' : ' ended'}" data-testid="vt-track-agent" data-session-id="${esc(s.id)}" data-live="${s.live ? 'true' : 'false'}">
          <div class="nm">${VT.ui.statusDot({ kind: VT.sessionDot(s), title: status })}<span class="t2"><span class="t" title="${esc(title + ' · ' + (s.cwd || ''))}">${esc(title)}</span><small title="${esc(where)}">${esc(where)}${s.subagent_files ? ' · ' + plural(s.subagent_files, 'subagent file') : ''}</small></span></div>
          <div class="pg-x wk">${provider(s, i)}</div>
          <div class="pg-x wk"><span title="${esc(i.model_source || '')}">${model ? esc(model) : '<span class="unk">unknown</span>'}</span></div>
          <div class="pg-x wk"><span>${esc(s.remote ? s.remote.host + ' · ' + (s.account || 'unknown') : s.account)}</span></div>
          <div class="pg-x wk">${join}</div>
          <div><span class="stw ${esc(s.state.word)}" title="${esc(status)}">${esc(VT.WORD[s.state.word] || s.state.word)}</span>${asof}</div>
          <div class="pg-x">${worked}</div>
          <div class="pg-open">${VT.openLinks(s)}</div></div>`;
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
      <span><small>Median time to verdict</small><b class="num">${median != null ? VT.dur(median) : 'unknown'}</b><small>${took.length} of ${rounds.length} timed</small></span></div>`;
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
      <div class="pg-note">Audit files matched by ${esc((a.globs || []).join(' · ') || 'unknown globs')}; verdict read from each file's first lines, model and effort from the .log beside it, time to verdict from its prompt file's mtime.</div>`;
  };
  /** The Auditor tab: the open rounds' files read here (text/plain), handed to the part. */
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
    const parts = [blocking ? `<b>${blocking} blocking</b>` : '', open ? `${open} open` : '', questions ? plural(questions, 'open question') : '',
      waitingSessions ? `${plural(waitingSessions, 'session')} waiting` : ''].filter(Boolean).join(' · ');
    return `<a class="pg-callout warn" href="${esc(href || '#/review')}" data-testid="vt-track-needs">${VT.ui.statusDot({ kind: 'awaiting' })}<span class="pg-cb"><b class="warnword">Needs you</b> · ${parts || esc(why || 'unknown')} ${VT.ui.ageBadge({ seconds: waitingSeconds })}${unknownAges ? ` <small class="faint">${unknownAges} with no recorded ask time</small>` : ''}</span><span class="btn small">Open Review</span></a>`;
  };
  /**
   * @typedef {Object} TabsBarProps
   * @property {{id: string, label: string, note?: string|null, title?: string|null, custom?: boolean}[]} tabs in order;
   *   `note` is the muted count after the label ("2 live"), `custom` marks the track's own tabs
   * @property {string} selected the open tab's id (one Tab stop: a roving tabindex)
   * @property {string} [label] the tablist's accessible name
   */
  /** The track page's tab list: a WAI-ARIA tablist (arrows, Home, End move; the page owns the keys and the panel).
   *  @param {TabsBarProps} props */
  VT.ui.tabsBar = ({ tabs, selected, label = 'Track sections' } = {}) => {
    // WHY a roving tabindex: one Tab stop for the whole list, arrows move within it (the WAI-ARIA tabs pattern)
    return `<div class="bar pg-tabs" role="tablist" aria-label="${esc(label)}" data-testid="vt-track-tabs">${(tabs || []).map((x) => {
      const on = selected === x.id, k = esc(x.id);
      const text = `${esc(x.label)}${x.note != null ? ` <span class="faint">${esc(x.note)}</span>` : ''}`;
      return `<button class="pill ${on ? 'on' : ''}${x.custom ? ' pg-tab-custom' : ''}" role="tab" id="vt-tab-${k}" aria-selected="${on}" aria-controls="vt-tabpanel" tabindex="${on ? 0 : -1}" data-act="pgtab" data-id="${k}" data-testid="vt-track-tab-${k}"${x.title ? ` title="${esc(x.title)}"` : ''}>${text}</button>`;
    }).join('')}</div>`;
  };
  const MODE = { optimize: 'Optimize', discover: 'Discover' };
  /**
   * @typedef {Object} TrackHeaderProps
   * @property {string} id                 track.id
   * @property {string} title              track.title (the h1; double-click renames it)
   * @property {string|null} [purpose]     track.purpose
   * @property {{word: string, why?: string}|null} [mode] track.mode; null reads "mode unknown"
   * @property {{id: string, name: string}|null} [project] the project the crumb leads to; null: "no project"
   * @property {{id: string, title: string}[]} [ancestors] parent tracks, top-level first (nested tracks)
   * @property {StateWordProps} state      the state word (VT.stateProps)
   * @property {string} [health]           track.health.color
   * @property {string|null} [lastAction]  ISO time of the last agent entry; null: "no agent entry in 7 d"
   * @property {string|null} [clankHref]   track.links.track: the deep-dive dashboard
   * @property {NeedsBannerProps|null} [needs] the callout, when the track needs you
   * @property {string[]} [treeProblems]   a refused vibe-parent, each naming the note to fix
   * @property {string[]} [fileProblems]   trackDoc.files.problems: refused vibe-readme / vibe-tabs entries
   * @property {string|null} [renaming]    the rename input's HTML while the title is being renamed (rename.js)
   * @property {TabsBarProps} [tabs]       the tab list under the header
   */
  /** A track page's head: the breadcrumb, the title and mode, the state line, the purpose, the needs callout, the tabs.
   *  @param {TrackHeaderProps} props */
  VT.ui.trackHeader = ({ id, title, purpose, mode, project, ancestors = [], state, health, lastAction = null, clankHref = null,
    needs = null, treeProblems = [], fileProblems = [], renaming = null, tabs = null, showMode = true, topLevel = false,
    canRename = true, freshness = null } = {}) => {
    // showMode false: the data has no mode at all (a 0011 bundle), so there is nothing to call unknown
    const modeHtml = !showMode ? '' : mode ? `<span class="pg-mode m-${esc(mode.word)}" data-testid="vt-track-mode" title="${esc(mode.why || '')}">${esc(MODE[mode.word] || mode.word)}</span>`
      : '<span class="pg-mode" data-testid="vt-track-mode" title="the backend reported no mode">mode unknown</span>';
    const clank = clankHref ? `<a class="openag pg-in" href="${esc(clankHref)}" target="_blank" rel="noopener" title="the track's deep-dive dashboard">${VT.ui.icon({ name: 'open' })}Open in Clank</a>` : '';
    const st = state || {};
    const sub = [VT.ui.stateWord(st), esc(st.why), VT.ui.health({ color: health }), lastAction ? `last action ${esc(VT.ago(lastAction))}` : '<span class="unk pg-in">no agent entry in 7 d</span>'].join(' <span class="faint">·</span> ') + (clank ? ' <span class="faint">·</span> ' + clank : '');
    const banner = (list, testid) => (list.length ? `<div class="banner" data-testid="${testid}">${list.map(esc).join('<br>')}</div>` : '');
    const above = ancestors.map((a) => `<a href="#/track/${encodeURIComponent(a.id)}" data-testid="vt-crumb-track">${esc(a.title)}</a> / `).join('');
    // a top-level track IS a project (PEP 0008): its crumb is Home / its title
    const crumb = topLevel ? '' : `${project && project.id ? `<a href="#/project/${encodeURIComponent(project.id)}">${esc(project.name)}</a>` : '<span class="faint">no project</span>'} / `;
    // the rename affordance only when the data allows a rename (absent, never greyed: docs/VIEWS.md)
    const h1 = renaming ? `<h1 class="editing">${renaming}</h1>` : canRename ? `<h1 data-rename="track:${encodeURIComponent(id)}:title" title="double-click to rename">${esc(title)}</h1>` : `<h1>${esc(title)}</h1>`;
    return `<div class="crumb" data-testid="vt-track-crumb"><a href="#/">Home</a> / ${crumb}${above}<span>${esc(title)}</span></div>${banner(treeProblems, 'vt-track-tree-problem')}${banner(fileProblems, 'vt-track-files-problem')}
      <div class="pg-titlerow">${h1}${modeHtml}</div>
      <p class="sub pg-tsub">${sub}</p>${freshness ? `<p class="pg-note" data-testid="vt-track-freshness">${esc(freshness)}</p>` : ''}${purpose ? `<p class="pg-purpose">${esc(purpose)}</p>` : ''}${needs ? VT.ui.needsBanner(needs) : ''}${tabs ? VT.ui.tabsBar(tabs) : ''}`;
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
        readme: refs.readme ? { path: refs.readme, href: VT.B.ref(refs.readme), mtime: null } : null,
        tabs: (refs.tabs || []).map((x, i) => ({ i, title: x.title, path: x.ref, href: VT.B.ref(x.ref), mtime: null })),
        // a producer folder with a catalog: the Results tab and the KPI head (kpi-chart.js reads it)
        kpi: (refs.kpi || []).some((k) => k && k.catalog),
        problems: (f.problems || []).map((p) => (typeof p === 'string' ? p : JSON.stringify(p))),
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

  // ------------------------------------------------------------------ destination, memory, claims (PEP 0011 §2.6)
  const COND = { true: ['met', 'p-true', '✓'], false: ['unmet', 'p-false', '✗'], null: ['unknown', 'p-unknown', '○'] };
  /**
   * @typedef {Object} DestinationProps
   * @property {{goal: string|null, due: string|null, conditions: {cond: string, met: boolean|null, why: string}[],
   *   proposals: {record: string, key: string, value: *, by: Object, ts: string}[]}|null} destination the track file's
   * @property {string} [track]      the track id (an Accept or Reject names it)
   * @property {boolean} [canDecide] the bundle grants `edit`: Accept and Reject are shown; otherwise they are absent
   */
  /** Where the track is headed (the person's: vibe-goal, -done-when, -target) and each condition met, unmet or unknown;
   *  an agent's change is a proposal, styled apart, that changes nothing until a person accepts it.
   *  @param {DestinationProps} props */
  VT.ui.destination = ({ destination: dst = null, track = '', canDecide = false } = {}) => {
    const x = dst || {};
    const conds = (x.conditions || []).map((c) => {
      const [word, cls, mark] = COND[c.met === true ? 'true' : c.met === false ? 'false' : 'null'];
      return `<div class="pg-gate" data-testid="vt-dest-cond" data-met="${word}"><span class="pg-gp ${cls}">${mark} ${word}</span><span class="pg-gl"><span class="t"><code>${esc(c.cond)}</code></span></span><span class="pg-gw"><span class="pg-wrap">${esc(c.why || '')}</span></span></div>`;
    }).join('');
    const props = (x.proposals || []).map((p) => {
      const who = [(p.by || {}).agent, (p.by || {}).model].filter(Boolean).join(' · ') || (p.by || {}).person || 'unknown';
      const buttons = canDecide ? `<span class="pg-propact"><button class="btn small" data-act="propdecide" data-verb="accept" data-track="${esc(track)}" data-record="${esc(p.record)}" data-testid="vt-proposal-accept">Accept</button><button class="btn small" data-act="propdecide" data-verb="reject" data-track="${esc(track)}" data-record="${esc(p.record)}" data-testid="vt-proposal-reject">Reject</button></span>` : '';
      return `<div class="pg-callout pg-proposal" data-testid="vt-proposal" data-record="${esc(p.record)}"><span class="pg-cb"><b>Proposed</b> <code>${esc(p.key)}</code>: ${esc(typeof p.value === 'string' ? p.value : JSON.stringify(p.value))} <small class="faint">by ${esc(who)} · ${esc(VT.ago(p.ts))}</small></span>${buttons}</div>`;
    }).join('');
    const head = x.goal ? `<p class="pg-p"><b>${esc(x.goal)}</b>${x.due ? ` <span class="faint">· due ${esc(VT.fmtDate(x.due))}</span>` : ''}</p>`
      : `<p class="pg-p"><span class="unk">No destination set</span>${x.due ? ` <span class="faint">· due ${esc(VT.fmtDate(x.due))}</span>` : ''}</p>`;
    return `<section data-testid="vt-destination">${head}${conds ? `<div class="pg-card pg-gates">${conds}</div>` : ''}${props}</section>`;
  };
  const MEMORY_KIND = { decision: 'Decision', dead_end: 'Dead end', gotcha: 'Gotcha', convention: 'Convention' };
  /** The track's memory (its project's first, as the file orders it): rules of the road, then dead ends; a superseded
   *  line is shown struck, never dropped. @param {{memory: Object[]}} props */
  VT.ui.memoryList = ({ memory = [] } = {}) => {
    if (!memory.length) return '';
    const row = (m) => `<div class="pg-tr${m.status === 'current' ? '' : ' ended'}" data-testid="vt-memory" data-status="${esc(m.status || '')}"><div class="nm"><span class="t2"><span class="t${m.status === 'superseded' ? ' pg-struck' : ''}">${esc(m.text)}</span><small>${esc(MEMORY_KIND[m.kind] || m.kind)}${m.scope === 'project' ? ' · project' : ''}${m.why ? ' · ' + esc(m.why) : ''} · ${esc(VT.ago(m.ts))}${m.status && m.status !== 'current' ? ' · ' + esc(m.status) : ''}</small></span></div></div>`;
    const rules = memory.filter((m) => m.kind !== 'dead_end'), dead = memory.filter((m) => m.kind === 'dead_end');
    return `<h2 class="pg-h2">Rules of the road <span class="faint pg-hs">· what was decided, project first</span></h2><div class="pg-tbl">${rules.map(row).join('') || '<p class="faint pg-p">none</p>'}</div>`
      + (dead.length ? `<h2 class="pg-h2">Dead ends</h2><div class="pg-tbl">${dead.map(row).join('')}</div>` : '');
  };
  const CHECK = { agrees: 'checked: agrees', disagrees: 'checked: disagrees', unchecked: 'not checked yet', uncheckable: 'cannot be checked' };
  /** What was CLAIMED, styled apart from what was computed: each claim with its check (PEP 0011 §2.5); a claim never
   *  colours a dot. @param {{claims: Object[]}} props */
  VT.ui.claimsList = ({ claims = [] } = {}) => {
    const list = claims.filter((c) => c.kind !== 'audit');
    if (!list.length) return '';
    return `<h2 class="pg-h2">Claimed <span class="faint pg-hs">· what agents and people said, checked against what was measured</span></h2><div class="pg-tbl pg-claims">${list.map((c) => `<div class="pg-tr pg-claim" data-testid="vt-claim" data-check="${esc(c.check || '')}"><div class="nm"><span class="t2"><span class="t">${esc(c.text)}</span><small>${esc(c.kind)} · ${esc(CHECK[c.check] || c.check || 'unknown')}${c.why ? ' · ' + esc(c.why) : ''} · ${esc([(c.by || {}).agent, (c.by || {}).model].filter(Boolean).join(' · ') || 'a person')} · ${esc(VT.ago(c.ts))}</small></span></div></div>`).join('')}</div>`;
  };

  // ------------------------------------------------------------------ the page
  const TAB_LABEL = { overview: 'Overview', results: 'Results', spec: 'Spec', activity: 'Activity', agents: 'Agents', auditor: 'Auditor' };
  /** The header's props from state.json's summary and the track file. */
  function header(t, d, tab) {
    const ancestorsAll = VT.B.ancestors(t.id);
    const p = ancestorsAll[0] ? VT.B.project(ancestorsAll[0]) : null;
    const n = t.needs_you || {};
    const live = t.sessions_live;
    const rounds = d && d.audits ? (d.audits.rounds || []).length : null;
    const note = { agents: live == null ? null : `${live} live`, auditor: rounds == null ? '' : plural(rounds, 'round'), spec: VT.spec ? VT.spec.note(t.id) : null };
    const tabs = tabsFor(d).map((k) => {
      const custom = customOf(d, k);
      return custom ? { id: k, label: custom.title, title: custom.path, custom: true } : { id: k, label: TAB_LABEL[k], note: note[k] == null ? null : note[k] };
    });
    // Nested tracks: the breadcrumb walks state.json's parent chain, top-level first (the top-level one is the project)
    const ancestors = ancestorsAll.slice(1).map((a) => ({ id: a.id, title: a.title }));
    return VT.ui.trackHeader({
      id: t.id, title: t.title, purpose: null, mode: null, showMode: false, project: p ? { id: p.id, name: p.name } : null, ancestors,
      topLevel: !p, canRename: VT.canRename ? VT.canRename() : false, freshness: VT.B.freshness(),
      state: VT.stateProps(t), health: t.health.color, lastAction: t.last_action ? t.last_action.ts : null, clankHref: null,
      needs: t.state.word === 'needs_you' ? { href: `#/review?track=${encodeURIComponent(t.id)}`, blocking: n.blocking, open: n.open,
        questions: 0, waitingSessions: 0, why: n.why || t.state.why, waitingSeconds: VT.needAge(t), unknownAges: 0 } : null,
      treeProblems: [],
      fileProblems: ((d && d.files) || {}).problems || [],
      renaming: VT.isRenaming('track', t.id, 'title') ? VT.rnInput('h1') : null,
      tabs: { tabs, selected: tab },
    });
  }
  // ?tab=sessions (links written before r3) opens Agents.
  const tabName = (k) => (k === 'sessions' ? 'agents' : k);
  const CUSTOM = /^custom-(\d+)$/;
  /** The note's n-th custom tab (trackDoc.files.tabs) for a tab key "custom-<n>", else null. */
  function customOf(d, k) {
    const m = CUSTOM.exec(k || '');
    return m && d && d.files ? (d.files.tabs || []).find((x) => x.i === +m[1]) || null : null;
  }
  /** The tabs of this track, in order: the standard ones (Results only with vibe-kpi, Spec only with vibe-spec:
      docs/peps/0007), then the note's own. */
  function tabsFor(d) {
    const files = (d && d.files) || {};
    const spec = !!(VT.spec && d && d.file && VT.spec.declares(d.file.id));
    return STANDARD.filter((k) => (k !== 'results' || files.kpi) && (k !== 'spec' || spec)).concat((files.tabs || []).map((x) => `custom-${x.i}`));
  }
  /** The tab to show: the URL's, else the last standard tab opened, else Overview; one this track lacks is Overview.
      Before the track document arrives (it says which tabs exist) the asked-for tab stands. */
  function tabOf(r, d) {
    const want = [tabName(r.query.tab), tabName(S.trackTab)].filter(Boolean);
    if (!d) return want.find((k) => STANDARD.includes(k) || CUSTOM.test(k)) || 'overview';
    const have = tabsFor(d);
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
      <div class="pg-note">${esc(c.title)} · the track's own page, sandboxed (its scripts run; it cannot reach this page) · <span title="${esc(c.path)}">${esc(String(c.path).split('/').pop())}</span>${c.mtime != null ? ` · updated ${esc(VT.ago(new Date(c.mtime * 1000).toISOString()))}` : ''}</div>`;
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
      const tab = tabOf(r, d);
      // a render replaces the tab list: a tab that had focus (a keyboard user) gets it back in after()
      const focused = document.activeElement;
      if (focused && focused.closest && focused.closest('.pg-tabs')) refocusTab = true;
      let body;
      if (!d) body = e.error ? `<div class="banner">The track file could not be read: ${esc(e.error)}</div>` : '<p class="faint pg-p">Reading the track file…</p>';
      else if (tab === 'results') body = VT.results ? VT.results.tab(t, d) : '';
      else if (tab === 'spec') body = VT.spec ? VT.spec.tab(t, d) : '';
      else if (CUSTOM.test(tab)) body = customTab(t, d, tab);
      else if (tab === 'activity') body = activity(t, d);
      else if (tab === 'agents') body = VT.ui.agentsTable({ sessions: t.sessions, agents: d.agents });
      else if (tab === 'auditor') body = auditorTab(t, d);
      else body = overview(t, d);
      // data-entity-track: the hover cards on this page read this track's facet catalogs (cards.js)
      const note = d && d.refs && d.refs.note ? VT.B.ref(d.refs.note) : null;
      return `<div class="page pg" data-testid="vt-track-page" data-track-id="${esc(t.id)}" data-tab="${tab}" data-entity-track="${esc(t.id)}">${header(t, d, tab)}<div class="pg-body" role="tabpanel" id="vt-tabpanel" aria-labelledby="vt-tab-${tab}">${body}</div>
        <div class="foot">Computed by vt state from the track note, its producers' files and the agents' events${t.as_of ? ` · data as of ${esc(t.as_of)}` : ''}${note ? ` · <a href="${esc(note)}" target="_blank" rel="noopener" data-testid="vt-track-note">the note</a>` : ''}.</div></div>`;
    },
    after(main, r) {
      const d = trackDoc(r.id).d;
      const t = d && VT.findTrack(r.id) ? Object.assign({}, VT.findTrack(r.id), { sessions: d.sessions }) : null;
      const tab = tabOf(r, d);
      if (t && tab === 'results' && VT.results) VT.results.after(t, d);
      else if (t && VT.results && tab === 'overview') VT.results.prefetch(t, d);
      if (t && CUSTOM.test(tab)) mountCustom(t, d, tab);
      if (t && tab === 'spec' && VT.spec) VT.spec.after(main, t, d);
      if (VT.readme) VT.readme.after(main);
      // preventScroll: a poll's re-render must never pull a reader who scrolled down back up to the tabs
      if (refocusTab) { refocusTab = false; const b = main.querySelector('.pg-tabs [aria-selected="true"]'); if (b) b.focus({ preventScroll: true }); }
      const peek = document.querySelector('vt-peek');
      if (peek) peek.setAttribute('data-entity-track', r.id);   // entity names in the drill-down get this track's cards
      for (const key of ['kcard', 'vtkmini']) {
        const el = main.querySelector(`[data-pgw="${key}"]`);
        if (!el) continue;
        const w = Math.floor(el.clientWidth);
        if (w > 40 && Math.abs(w - W[key]) > 1) { W[key] = w; requestAnimationFrame(() => VT.render()); }
      }
      // The side peek (vt-peek.js) lives outside the page; it takes the fresh documents after each render.
      if (VT.peek) VT.peek.sync();
    },
    key(ev) {
      const on = ev.target && ev.target.closest ? ev.target.closest('.pg-tabs [role="tab"]') : null;
      if (on && ['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(ev.key)) {
        const list = [...on.parentNode.querySelectorAll('[role="tab"]')];
        const at = list.indexOf(on);
        const next = ev.key === 'Home' ? 0 : ev.key === 'End' ? list.length - 1 : (at + (ev.key === 'ArrowRight' ? 1 : -1) + list.length) % list.length;
        VT.actions.pgtab(list[next]);
        refocusTab = true;
        return true;
      }
      if (ev.key === 'k' || ev.key === 'K') { S.kpiView = S.kpiView === 'rows' ? 'cards' : 'rows'; return true; }
      return false;
    },
  });
  // WHY #/project/<id> is the track page (docs/VIEWS.md, "Project page: merge into the track page"; PEP 0008): a
  // project is a top-level track, so its page is that track's. project.js keeps its parts (the KPI panel, the chart)
  // for the views lane to wire into the Overview.
  VT.page('project', Object.assign({}, VT.pages.track, { title: (r) => (VT.findTrack(r.id) || {}).title || 'Project' }));

  Object.assign(VT.actions, {
    kpiview(el) { S.kpiView = el.dataset.id; },
    pgtab(el) {
      // WHY replaceState: switching a tab is not a navigation, so it neither scrolls to the top nor fills Back.
      const tab = el.dataset.id, r = VT.route;
      if (STANDARD.includes(tab)) S.trackTab = tab;   // a custom tab belongs to its track: it is never carried to another
      r.query.tab = tab;
      try { history.replaceState(null, '', `#/track/${encodeURIComponent(r.id)}?tab=${tab}`); } catch (e) { /* file:// */ }
    },
    audit(el) { const n = el.dataset.id; if (openAudits.has(n)) openAudits.delete(n); else openAudits.add(n); },
    /** Accept or Reject an agent's proposal: one record (act/accept, act/reject); the note changes only when the writer
     *  host applies it, so the page says so and shows the proposal until the next bundle drops it. */
    propdecide(el) {
      const verb = el.dataset.verb === 'reject' ? 'reject' : 'accept';
      el.disabled = true;
      VT.B.act(verb, { track: el.dataset.track, record: el.dataset.record }).then((a) => {
        VT.toast(a.ok ? `${verb === 'accept' ? 'Accepted' : 'Rejected'}: the writer host applies it, then the page shows it.` : `Not sent: ${(a.body && a.body.error) || 'HTTP ' + a.status}`);
      }).catch((err) => VT.toast(`Not sent: ${err && err.message ? err.message : err}`)).finally(() => VT.refresh());
      return false;
    },
  });

  let resizeTimer = null;
  window.addEventListener('resize', () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => { if (VT.route && VT.route.name === 'track' && VT.doc) VT.render(); }, 120);
  });
})();
