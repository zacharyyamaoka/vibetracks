/* Vibe Tracks · a track's Overview as a landing page (docs/peps/0014, 2026-10-27).

   Zach, Oct 27: "The overview page should really almost feel like a landing page. Ok the KPIs the issue is that there
   are way to many of them here for me to see. I feel like right now I kinda want to organize them into the row view,
   with a spark line. and then I want the option to like re order them. from like the important KPIs to the ones that
   are not as important ... Yes I also need to add like grouping and headers and sub headers to organize the KPIs ...
   Well I feel this entire overview page is almost just like 1 dataui dashboard...."

   TOP TO BOTTOM (track.js places these sections):
     hero     what the track is (the README's lead) and where it stands (vt state's word, its why, and its three
              answers: moving, improving, waiting);
     kpis     ONE stock <data-dashboard> (data-ui, CONTRACT §17) over two datasets (dataui.js): the hero KPI(s) large,
              then the KPIs in their groups and sub-groups, each group folding, the ones no group lists in a folded
              Other; then what was claimed (apart) and the failing gates;
     then the README, Define, destination, gates, memory and sub-tracks, in docs/VIEWS.md's order.
   THE ARRANGEMENT is vt state's: the track file's kpi_layout (the note's vibe-kpi-layout, resolved; PEP 0014 §2). A
   note that declares none is arranged as the classic head (VT.dui.defaultLayout). Nothing here ranks a KPI (P6).

   REARRANGE (only where the bundle grants `edit`; absent, never greyed, online or in an export): drag a row by its
   handle, within a group or into another (HTML drag and drop); or a row's ⋯ menu (Move up / down, Move to, Make it the
   hero, Leave the layout), or Alt+↑/↓ on a focused row (the keyboard and touch path, as data-ui's kanban does it). A
   header's ⋯: Rename, New sub-group, Delete (empty only); "New group" at the end. Each change writes the note's
   vibe-kpi-layout through act/set, a person's edit (the writer host applies it), against the note's bytes as fetched
   (`base`). The new order shows at once, "Saving…" in the KPIs header, until the bundle carries it; one save is in
   flight at a time (a second drag waits for the first to land, then goes with a fresh base), so no edit goes stale
   behind another. An agent's layout is the note's own (PEP 0011 §16: its vt set applies, as a person's does), so there
   is no proposal to preview, accept or reject; an older bundle's kpi_layout_proposals is said in a title, never drawn.

   STILL WHILE READ (Zach, 2026-10-29: "I don't like how the dashboard kinda like random shifts and moves.. its
   strange..."): nothing is inserted above the dashboard (the proposal banner and the "Saving…" line pushed it down,
   and came and went with the bundle); a redraw that changes nothing the dashboard draws leaves it alone, a change of
   data alone is fed to the panels in place (each <data-views>'s `data`), and only a new arrangement (a variant, a
   hero added or dropped, V2's groups) loads the dashboard again, its slot held at its height until the panels have
   drawn (VT.keep.hold). Measured: docs/peps/0014 §9.

   VARIANTS (Zach picks; the temporary Prototype drop-down, bottom-right, remembered in this browser): V1 the hero across
   then the grouped rows; V2 a panel of cards per group; V3 the hero left and the rows right, the boundary dragged and
   remembered. The same datasets and views in each (dataui.js overviewBase).

   TWO VIEWS of Vibe Tracks' own, registered through data-ui's public registerView (CONTRACT §1), since no data-ui view
   folds a hierarchy of KPIs or drags rows between groups: vt-kpi-hero (data-ui's own kpi view for the number and chart
   view for the history, per hero KPI) and vt-kpi-groups (rows or cards, drawn with data-ui's valueHtml, fmtNum,
   <data-sparkline> and <data-kpi>). The kit is vendored whole and never patched (PEP 0013 §1.3). */
(function () {
  'use strict';
  const VT = (window.VT = window.VT || {});
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const O = (VT.overview = VT.overview || {});
  const D = () => VT.dui || {};
  const num = (v) => typeof v === 'number' && isFinite(v);
  // WHY settable: the page reaches data-ui through vt serve's /vendor mount, a story through Storybook's static dirs
  const KIT = () => VT.kitBase();
  const BASE = () => window.VT_OVERVIEW_BASE || new URL('static/track-overview.base', document.baseURI).href;
  const KEY = (id) => `ov:${id}`;
  const SAVE_WAIT_MS = 60000;     // a save the bundle has not carried by then is said, and the note's order shown

  // ------------------------------------------------------------------ this viewer's choices (localStorage, a convenience)
  const STORE = 'vt-overview';
  const P = { variant: 'rows', split: 5, folds: {} };
  try { Object.assign(P, JSON.parse(localStorage.getItem(STORE) || '{}') || {}); } catch (e) { /* private window */ }
  const savePrefs = () => { try { localStorage.setItem(STORE, JSON.stringify(P)); } catch (e) { /* this page only */ } };
  const variants = () => D().VARIANTS || { rows: 'V1' };
  if (!variants()[P.variant]) P.variant = 'rows';
  O.prefs = P;
  O.setVariant = (v) => { if (variants()[v]) { P.variant = v; savePrefs(); if (VT.render) VT.render(); } };
  /** Whether a group or sub-group folds: the viewer's choice, else open, except Other (folded: it is the rest). A
   *  sub-group's key (`speed/compute`, `other/<slug>`) is unique among the track's keys, so both share P.folds. */
  const folded = (track, key) => { const k = `${track}:${key}`; return Object.prototype.hasOwnProperty.call(P.folds, k) ? !!P.folds[k] : key === 'other'; };

  // ------------------------------------------------------------------ the kit
  const kit = { promise: null, core: null, template: null, failed: null, ready: false };
  function load() {
    if (kit.promise) return kit.promise;
    if (!document.querySelector('link[data-dui-css]')) {
      const link = document.createElement('link');
      link.rel = 'stylesheet'; link.href = `${KIT()}data-ui.css`; link.dataset.duiCss = '';
      document.head.appendChild(link);
    }
    kit.promise = Promise.all([
      import(/* @vite-ignore */ `${KIT()}data-ui.js`),
      import(/* @vite-ignore */ `${KIT()}dashboard.js`),
      fetch(BASE(), { cache: 'no-cache' }).then((r) => { if (!r.ok) throw new Error(`track-overview.base: HTTP ${r.status}`); return r.text(); }),
    ]).then(([core, , text]) => {
      kit.core = core;
      kit.template = core.parseBase(text);
      if (!core.viewPlugin('vt-kpi-hero')) core.registerView('vt-kpi-hero', { name: 'KPI hero', icon: 'chart', load: () => Promise.resolve({ default: HeroView }) });
      if (!core.viewPlugin('vt-kpi-groups')) core.registerView('vt-kpi-groups', { name: 'KPI groups', icon: 'list', load: () => Promise.resolve({ default: GroupsView }) });
      kit.ready = true;
      if (VT.render) VT.render();
    }).catch((err) => {
      kit.failed = err && err.message ? err.message : String(err);
      if (VT.render) VT.render();
    });
    return kit.promise;
  }
  O.load = load;
  O.ready = () => kit.ready;
  O.failed = () => kit.failed;

  // ------------------------------------------------------------------ what the dashboard draws
  const tracks = new Map();        // track id -> {wrap, el, stamp, rows, layout, baseKey, dataKey}
  const pending = new Map();       // track id -> {layout, value, sig, sentSig, sentAt, inflight, dirty, version}
  let version = 0;
  const ids = new WeakMap();
  let nextId = 0;
  /** A number per object (a track file, a KPI document): a new one is a new number. */
  const idOf = (o) => { if (!o || typeof o !== 'object') return 0; if (!ids.has(o)) ids.set(o, ++nextId); return ids.get(o); };

  /** The bundle's arrangement of a track: its note's (kpi_layout), else the classic head's (defaultLayout). */
  function bundleLayout(t, d, doc) {
    return (d && d.file && d.file.kpi_layout) || D().defaultLayout(doc, t);
  }
  /** What is drawn: the person's own pending order, else the bundle's.
   *  WHY never an agent's proposal (PEP 0011 §16, amended into PEP 0014 on 2026-10-29): an agent's vt set applies to the
   *  note as a person's does, and this page's own vt serve refuses act/accept and act/reject for a layout (404 "no record
   *  … to decide"), so a Preview / Accept / Reject offered for one could never work (Zach, 2026-10-29: "it doesn't even
   *  work"). An older vt state still writes kpi_layout_proposals into a bundle it shares (Stable ticking the owner
   *  bundle beside Preview); olderProposals says so in a title. */
  function layoutOf(t, d, doc) {
    const p = pending.get(t.id);
    if (p) return { layout: p.layout, mode: 'pending' };
    return { layout: bundleLayout(t, d, doc), mode: 'bundle' };
  }
  /** Why an older bundle's layout proposals are not drawn, for a title (never a banner: one above the dashboard pushed
   *  it down, and came and went as Stable's and Preview's passes took turns writing the bundle). '' when there is none.
   *  Each one's who, age and size, and whether the note's layout is the same arrangement: read from the bundle, never
   *  guessed (a proposal carries no base, so "the note changed after it" is not claimed). */
  function olderProposals(d, layout) {
    const props = ((d && d.file && d.file.kpi_layout_proposals) || []).filter((p) => p && p.layout && Array.isArray(p.layout.groups));
    return props.map((p) => {
      const by = p.by || {};
      const who = [by.agent, by.model].filter(Boolean).join(' · ') || by.person || 'an agent';
      const n = D().placements(p.layout).filter((x) => !x.other).length;
      const groups = p.layout.groups.length;
      const same = D().signature(p.layout) === D().signature(layout);
      return `Not drawn: a KPI layout ${who} set ${VT.ago ? VT.ago(p.ts) : p.ts} (${groups} group${groups === 1 ? '' : 's'}, ${n} KPI${n === 1 ? '' : 's'}), `
        + 'which an older vt state lists as a proposal. Nothing waits for an accept: an agent\'s layout is set on the note directly '
        + `(PEP 0011 §16), and ${same ? 'the note\'s layout is this arrangement' : 'the note\'s own layout, drawn here, is a different one'}.`;
    }).join('\n');
  }
  O.layoutOf = (t, d) => { const e = VT.kpi && VT.kpi.load(t.id); return e && e.data ? layoutOf(t, d, e.data) : null; };

  // ------------------------------------------------------------------ the hero band: what it is, where it stands
  /** The landing's first lines (pure of the track's summary and the README's lead): the README's first paragraph,
   *  then vt state's word and why, then its three answers. Nothing is computed: each word and why is vt state's. */
  VT.ui.overviewHero = ({ track: t, lead = null } = {}) => {
    if (!t) return '';
    const a = t.answer || {};
    const item = (key, label, x, extra) => (x ? `<span class="ov-a" data-testid="vt-ov-answer" data-answer="${key}" title="${esc(x.why || '')}"><b>${esc(label)}</b> <span class="ov-aw">${esc(extra || x.why || (x.word != null ? x.word : 'unknown'))}</span></span>` : '');
    const answers = [item('moving', 'Moving', a.moving), item('improving', 'Improving', a.improving),
      item('waiting', 'Waiting', a.waiting, a.waiting && a.waiting.count ? `${a.waiting.count} on you${a.waiting.blocking ? `, ${a.waiting.blocking} blocking` : ''}` : null)].filter(Boolean).join('');
    const word = VT.ui.stateWord ? VT.ui.stateWord(VT.stateProps(t)) : esc(t.state && t.state.word);
    // WHY the word and the three answers, and its why on hover: the header right above prints the why in full, and a
    // landing's first lines say where it stands at a glance (PEP 0010's question), not the same sentence twice
    return `<section class="ov-hero" data-testid="vt-ov-hero">${lead ? `<p class="ov-lead" data-testid="vt-ov-lead">${lead}</p>` : ''}
      <p class="ov-answers"><span class="ov-word" data-testid="vt-ov-word" title="${esc((t.state && t.state.why) || '')}">${word}</span>${answers}</p></section>`;
  };
  /** The hero section of the Overview: its HTML, and whether it shows the README's lead (the README then omits it). */
  O.hero = (t, readmeInfo) => {
    const lead = VT.readme && readmeInfo ? VT.readme.lead(t, readmeInfo) : null;
    return { html: VT.ui.overviewHero({ track: t, lead: lead || null }), lead: !!lead };
  };

  // ------------------------------------------------------------------ the section (a string part)
  /** The KPI part of the Overview, or null when it cannot be drawn by the dashboard (no producer, the kit failed): the
   *  page then draws the classic head (track.js kpiSection). */
  O.section = function section(t, d, claims) {
    if (kit.failed || !VT.kpi || !VT.kpi.load || !VT.keep || !D().kpiRowsDataset) return null;
    load();
    const e = VT.kpi.load(t.id);
    if (!e.data) {
      if (e.error && e.status !== 404) return `<p class="pg-note" data-testid="vtk-error">The track's KPI producer could not be read: ${esc(e.error)}.</p>`;
      return e.status === 404 ? null : '<p class="faint pg-p">Reading the producer\'s KPIs…</p>';
    }
    const doc = e.data;
    const { layout } = layoutOf(t, d, doc);
    const edit = VT.B.can('edit');
    // WHY nothing between the header and the dashboard (Zach, 2026-10-29: "I don't like this proposed this appearing
    // here and pushing down everything"): what is said about the layout sits in the header (O.headState: saving) or
    // under the dashboard (its problems, an older bundle's proposal), so the dashboard starts at one place whatever the
    // bundle carries
    const problems = (layout.problems || []).length ? ` <span data-testid="vt-ov-problems">The layout's problems: ${(layout.problems || []).map(esc).join(' · ')}.</span>` : '';
    const how = layout.source === 'note' ? 'Arranged by the note\'s vibe-kpi-layout' : 'Arranged as the classic head (the note has no vibe-kpi-layout yet)';
    const older = olderProposals(d, bundleLayout(t, d, doc));
    const howHtml = `<span class="ov-how" data-testid="vt-ov-how"${older ? ` data-older="${esc((d.file.kpi_layout_proposals || []).length)}" title="${esc(older)}"` : ''}>${esc(how)}</span>`;
    const gates = (VT.kpi.gateChips && VT.kpi.gateChips(doc)) || '';
    const leg = ((doc.catalog || {}).marks || {}).legend || {};
    const foot = `<p class="pg-note" data-testid="vt-ov-foot">Computed from the producers' runs, never entered; each number is vt state's latest and its 7-day change. Filled marks: ${esc(leg.filled || 'measured')}; hollow: ${esc(leg.hollow || 'estimates or stand-ins')}. ${howHtml}${edit ? '; drag a row by its handle to rearrange, or use its ⋯' : ''}. Click a KPI for its drill-down. <span class="faint">Drawn by data-ui.</span>${problems}</p>`;
    return `<div class="ov-kpis${claims ? ' with-claims' : ''}" data-testid="vt-ov-kpis" data-variant="${esc(P.variant)}" data-source="${esc(layout.source)}"><div class="ov-dash">${VT.keep.slot(KEY(t.id), { mode: 'host', cls: 'ov-slot', testid: 'vt-ov-slot' })}</div>${claims || ''}</div>${gates}${foot}`;
  };
  /** The KPIs header's status, one quiet line at its right end ('' when there is none): "Saving the new order…" while a
   *  person's drag is on its way to the note, or why it was not saved. WHY in the header: a line above the dashboard
   *  pushed it down when it came and pulled it up when the bundle carried the order, seconds after the drag. */
  O.headState = (t) => {
    const p = t ? pending.get(t.id) : null;
    const text = p ? (p.error ? p.error : 'Saving the new order…') : '';
    const saving = p ? `<span class="ov-hstate" data-testid="vt-ov-state" data-state="saving" role="status" title="${esc(p.error || 'Saving the new order to the note: the writer host applies it, then the page draws the note\'s order.')}">${esc(text)}</span>` : '';
    return saving + superseded(t);
  };
  /** An older bundle's layout proposals, said as what they are in one quiet word at the header's right end: "1
   *  superseded proposal" (the note's own layout, drawn, is a different one) or "1 proposal, already the note's layout";
   *  the reason in its title (olderProposals). Never a card, never Preview, Accept or Reject. WHY (Zach, 2026-10-29,
   *  fb-05ff0963: "a proposal older than the note's own layout shows as superseded, not offered for Accept"): since PEP
   *  0011 §16 an agent's layout is set on the note directly, so whatever an older vt state still lists has been applied
   *  or replaced since; and in the header, which stays one line, it moves nothing when Stable's and Preview's passes take
   *  turns writing the bundle. '' when there is none. */
  function superseded(t) {
    const file = t && VT.B && VT.B.track ? VT.B.track(t.id).data : null;
    const e = t && VT.kpi && VT.kpi.load ? VT.kpi.load(t.id) : null;
    const props = ((file && file.kpi_layout_proposals) || []).filter((x) => x && x.layout && Array.isArray(x.layout.groups));
    if (!props.length || !e || !e.data) return '';
    const d = { file };
    const layout = bundleLayout(t, d, e.data);
    const same = props.filter((x) => D().signature(x.layout) === D().signature(layout)).length;
    const n = props.length - same;
    const word = n ? `${n} superseded proposal${n === 1 ? '' : 's'}` : `${same} proposal${same === 1 ? '' : 's'}, already the note's layout`;
    return `<span class="ov-hstate ov-superseded" data-testid="vt-ov-superseded" data-state="${n ? 'superseded' : 'applied'}" title="${esc(olderProposals(d, layout))}">${esc(word)}</span>`;
  }

  // ------------------------------------------------------------------ after a render: the dashboard into its kept host
  O.after = function after(main, t, d) {
    switchBox();
    if (!kit.ready || !VT.keep) return;
    const slot = main.querySelector(`[data-keep-slot="${CSS.escape(KEY(t.id))}"]`);
    if (!slot) return;
    const e = VT.kpi.load(t.id);
    if (!e.data) return;
    const doc = e.data;
    reconcile(t, d, doc);
    const { layout, mode } = layoutOf(t, d, doc);
    let st = tracks.get(t.id);
    if (!st) {
      st = { wrap: document.createElement('div'), el: document.createElement('data-dashboard'), stamp: null, rows: [], layout: null, track: t.id };
      st.wrap.className = 'ov-wrap';
      st.wrap.dataset.testid = 'vt-ov-wrap';
      st.el.className = 'vt-ov-dash';
      st.el.setAttribute('no-url', '');
      st.el.dataset.testid = 'vt-ov-dashboard';
      // WHY the instance's drill (CONTRACT §17's method): a click a view hands the dashboard opens Vibe Tracks' own
      // drill-down (Track › KPI › point › run › item), never data-ui's peek (PEP 0013 §1.4)
      st.el.drill = (p, el, rowId) => { const row = el && el.row ? el.row(rowId) : null; const kpi = row && (row.kpi || null); if (kpi && VT.peek) VT.peek.open([{ type: 'kpi', id: kpi }], false); };
      st.wrap.appendChild(st.el);
      tracks.set(t.id, st);
    }
    const host = VT.keep.mount(KEY(t.id), st.wrap, { mode: 'host' });
    host.dataset.testid = 'vt-ov-host';
    host.setAttribute('data-entity-track', t.id);
    // WHY object identities, not the doc's load time: a frozen clock (a story, a replay) gives two documents one time
    const stamp = [idOf(doc), idOf(d.file), D().signature(layout), layout.source, (layout.hero || []).join(','), mode, P.variant, P.split, version].join('|');
    if (st.stamp !== stamp) {
      st.stamp = stamp;
      st.layout = layout;
      st.t = t;
      st.file = d.file;
      const kpis = D().kpiDataset(doc, t, { only: D().onlyOf(layout, false) });
      const rows = D().kpiRowsDataset(doc, t, layout);
      st.rows = rows.rows;
      st.mode = mode;
      const base = D().overviewBase(kit.template, layout, P.variant, { split: P.split });
      // what the views read besides the datasets: the edit capability (handles, drag), a pending save, and the KPI
      // document itself (the hero's live chart reads its freshness from it)
      const reads = [VT.B.can('edit'), pending.has(t.id), idOf(doc)].join('|');
      st.how = draw(st, KEY(t.id), base, { kpis, rows }, reads);
      st.wrap.dataset.variant = P.variant;
    }
    splitter(st);
  };

  /** Draws the dashboard with as little as changes. WHY (Zach, 2026-10-29: "I don't like how the dashboard kinda like
   *  random shifts and moves"; measured on ClaudeParty, docs/peps/0014 §9): each new track file or KPI document (every
   *  push, and a live track's file moves on every pass) loaded the dashboard again; data-ui's load() empties every panel
   *  and draws them a frame or more later, so for those frames the dashboard was 190 px instead of 3,745 and the page
   *  under it jumped up and back, twice per push. Now:
   *    - nothing it draws changed (the arrangement, both datasets, and what the views read besides: `reads`): nothing
   *      is touched;
   *    - only the data changed: each panel's <data-views> is handed its dataset (`data`, CONTRACT §6, as dataui.js feeds
   *      the classic head), which calls the same view's update(): no panel is emptied;
   *    - the arrangement changed (a variant, the hero added or dropped, V2's groups): load(), the slot held at its height
   *      until every panel has drawn (data-views-render), then laid out once. */
  function draw(st, key, base, data, reads) {
    const baseKey = JSON.stringify(base);
    const dataKey = `${reads}|${JSON.stringify(data)}`;
    if (baseKey === st.baseKey && dataKey === st.dataKey) return 'same';
    const panels = st.el.querySelectorAll('data-views');
    if (baseKey === st.baseKey && panels.length) {
      st.dataKey = dataKey;
      st.el.datasets = data;
      for (const dv of panels) {
        const from = (dv.base && dv.base.views && dv.base.views[0] && dv.base.views[0].from) || null;
        if (from && data[from]) dv.data = data[from];
      }
      return 'data';
    }
    st.baseKey = baseKey;
    st.dataKey = dataKey;
    VT.keep.hold(key, true);
    st.el.load(base, data);
    const fresh = [...st.el.querySelectorAll('data-views')];
    const gen = (st.loads = (st.loads || 0) + 1);
    const release = () => { if (st.loads === gen) requestAnimationFrame(() => VT.keep.hold(key, false)); };
    let left = fresh.length;
    if (!left) release();
    for (const dv of fresh) dv.addEventListener('data-views-render', () => { if (--left === 0) release(); }, { once: true });
    // a panel that never says it drew (a view that failed) must not hold the slot for good
    setTimeout(release, 3000);
    return 'load';
  }

  // ------------------------------------------------------------------ rearranging: the person's own edit
  /** The resolved-shape layout the rows describe (what the page draws while the note catches up): the hero is the first
   *  N KPIs the layout lists, as vt state reads it. Display only; the note's value is D().layoutValue. */
  function layoutOfRows(rows, heroN, before) {
    const groups = [];
    let g = null, s = null;
    const other = { key: 'other', title: 'Other', count: 0, groups: [] };
    let og = null;
    for (const r of rows) {
      if (r.other) {
        if (r.kind === 'group') continue;
        if (r.kind === 'subgroup') { og = { key: r.subgroup, title: r.label, folder: r.folder || null, kpis: [] }; other.groups.push(og); continue; }
        if (!og) { og = { key: 'other/more', title: 'Other', folder: null, kpis: [] }; other.groups.push(og); }
        if (!r.missing) { og.kpis.push({ id: r.kpi, title: null, note: null }); other.count++; }
        continue;
      }
      if (r.kind === 'group') { g = { key: r.group, title: r.label, note: r.note || null, kpis: [], groups: [] }; groups.push(g); s = null; continue; }
      if (r.kind === 'subgroup') { s = { key: r.subgroup, title: r.label, note: r.note || null, kpis: [] }; if (g) g.groups.push(s); continue; }
      if (!g) continue;
      const entry = { id: r.kpi, title: r.entry_title || null, note: r.note || null };
      if (r.missing) Object.assign(entry, { missing: true, why: r.why });
      (s || g).kpis.push(entry);
    }
    other.groups = other.groups.filter((x) => x.kpis.length);
    const ids = D().placements({ groups }).map((x) => x.entry.id);
    return { source: 'note', hero: ids.slice(0, heroN), groups, other, problems: (before && before.problems) || [] };
  }
  const heroCount = (layout) => (layout && Array.isArray(layout.hero) ? layout.hero.length : 1);

  /** A new row order for track `id` (a drop, a menu move, a rename): drawn at once, saved to the note. */
  O.arrange = function arrange(id, rows, opts) {
    const st = tracks.get(id);
    if (!st || !rows) return false;
    const n = opts && num(opts.hero) ? opts.hero : heroCount(st.layout) || (st.layout && st.layout.source === 'default' ? 1 : 0);
    const layout = layoutOfRows(rows, n, st.layout);
    const value = D().layoutValue(rows.filter((r) => !r.other), n);
    const p = pending.get(id) || { version: 0 };
    Object.assign(p, { layout, value, sig: D().signature(layout), error: null });
    pending.set(id, p);
    version++;
    if (VT.render) VT.render();
    send(id);
    return true;
  };
  O.rowsOf = (id) => ((tracks.get(id) || {}).rows || []);
  /** Forgets every pending order (a story mounting a new page; never needed on the page itself). */
  O.reset = () => { pending.clear(); version++; };
  /** What the dashboard of track `id` was last drawn with: the track file and the layout (a story waits for its own),
   *  and how (`same`: nothing it draws changed, `data`: its panels fed in place, `load`: drawn again), and how many
   *  loads it has had. */
  O.drawn = (id) => { const st = tracks.get(id); return st && st.stamp ? { file: st.file, layout: st.layout, mode: st.mode, variant: st.wrap.dataset.variant, how: st.how, loads: st.loads || 0 } : null; };
  O.pending = (id) => pending.get(id) || null;
  O.canEdit = (id) => !!(VT.B && VT.B.can('edit'));
  /** Moves one row (a drop, Alt+↑/↓, a menu item): D().moveRows over the full rows, then arrange. */
  O.move = (id, rowId, target) => { const rows = D().moveRows(O.rowsOf(id).map((r) => Object.assign({}, r)), rowId, target); return rows ? O.arrange(id, rows) : false; };

  /** sha256 (hex) of the note's bytes as served now (refs.note), the edit's base; null when it cannot be read. */
  async function noteBase(id) {
    try {
      const doc = VT.B.track(id).data;
      const ref = doc && doc.refs ? VT.B.ref(doc.refs.note) : null;
      if (!ref || !(window.crypto && crypto.subtle)) return null;
      const r = await fetch(ref, { cache: 'no-cache' });
      if (!r.ok) return null;
      const digest = await crypto.subtle.digest('SHA-256', await r.arrayBuffer());
      return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, '0')).join('');
    } catch (err) { return null; }
  }
  /** One save in flight per track: a second change waits until the bundle carries the first, then goes with the note's
   *  new bytes as its base. WHY (PEP 0014 §4): two edits made against one note would make the second stale. */
  async function send(id) {
    const p = pending.get(id);
    if (!p || p.inflight) return;
    if (p.sentSig && p.sentSig !== 'landed') { p.dirty = true; return; }
    p.inflight = true; p.dirty = false;
    const sig = p.sig;
    let answer;
    try {
      const base = await noteBase(id);
      const body = { track: id, key: 'vibe-kpi-layout', value: p.value };
      if (base) body.base = base;
      answer = await VT.B.act('set', body);
    } catch (err) { answer = { ok: false, body: { error: err && err.message ? err.message : String(err) } }; }
    p.inflight = false;
    if (!answer || !answer.ok) {
      pending.delete(id);
      version++;
      if (VT.toast) VT.toast(`The new order was not saved: ${(answer && answer.body && answer.body.error) || 'HTTP ' + (answer && answer.status)}`);
      if (VT.render) VT.render();
      return;
    }
    p.sentSig = sig; p.sentAt = Date.now();
    if (VT.refresh) setTimeout(() => VT.refresh(), 1500);
  }
  /** After each bundle: the person's pending order is dropped once the bundle draws it (or said, after a minute). */
  function reconcile(t, d, doc) {
    const p = pending.get(t.id);
    if (!p || !p.sentSig || p.inflight) return;
    const now = D().signature(bundleLayout(t, d, doc));
    if (now === p.sentSig) {
      if (p.dirty && p.sig !== p.sentSig) { p.sentSig = 'landed'; send(t.id); return; }
      pending.delete(t.id); version++;
      return;
    }
    if (Date.now() - p.sentAt > SAVE_WAIT_MS) {
      pending.delete(t.id); version++;
      if (VT.toast) VT.toast('The new order is not in the note yet (the writer host has not applied it); the page shows the note\'s order.');
    }
  }

  // ------------------------------------------------------------------ the hero view (data-ui's kpi + chart views)
  /** One <vt-kpi-live> per track and KPI, kept for the page's life. WHY (PEP 0017): a new reading changes the KPI doc, so
   *  the dashboard is loaded again (data-ui's <data-dashboard> has load(), no data-only update: gap G-22) and builds a
   *  new hero view; the hero's live chart is handed the same element, so its ECharts instance appends the point in
   *  place, keeps its range and hover, and never flashes empty. */
  const liveCharts = new Map();
  function liveChart(track, kpi, open) {
    const key = `${track}:${kpi}`;
    let el = liveCharts.get(key);
    if (!el) {
      el = document.createElement('vt-kpi-live');
      el.className = 'vt-kh-chart vt-kh-live';
      el.dataset.testid = 'vt-ov-hero-live';
      el.addEventListener('click', (ev) => { if (!ev.target.closest('[data-live-range], .vt-ago')) open(); });
      liveCharts.set(key, el);
    }
    return el;
  }
  class HeroView {
    constructor(host, el) {
      this.host = host; this.el = el; this.blocks = new Map(); this.gen = 0;
      el.classList.add('vt-kh');
    }
    destroy() { for (const b of this.blocks.values()) { try { b.kpi.destroy(); } catch (e) { /* its own cleanup */ } } this.blocks.clear(); this.el.innerHTML = ''; }
    async update(input) {
      const gen = ++this.gen;
      const core = kit.core;
      const kv = await core.loadView('kpi');
      if (gen !== this.gen) return;
      const byKpi = new Map();
      for (const r of input.rows) { if (!byKpi.has(r.kpi)) byKpi.set(r.kpi, []); byKpi.get(r.kpi).push(r); }
      const keep = new Set(byKpi.keys());
      for (const [k, b] of this.blocks) if (!keep.has(k)) { b.kpi.destroy(); b.box.remove(); this.blocks.delete(k); }
      this.el.dataset.count = String(byKpi.size);
      if (!byKpi.size) { this.el.innerHTML = '<p class="faint vt-kh-none">No hero: the layout draws no KPI large (hero: 0), or its first KPI is not measured yet.</p>'; return; }
      const none = this.el.querySelector('.vt-kh-none');
      if (none) none.remove();
      for (const [kpi, rows] of byKpi) {
        let b = this.blocks.get(kpi);
        if (!b) {
          const box = document.createElement('div');
          box.className = 'vt-kh-b';
          box.dataset.heroKpi = kpi;     // WHY not data-kpi: a row's [data-kpi] must name the row alone
          box.dataset.testid = 'vt-ov-hero-kpi';
          // WHY <vt-kpi-live>, not data-ui's chart view (Zach, 2026-10-28: "the X axis etc are not clear ... These graphs should
          // feel like system monitor"): the history's x was the reading's order (1, 2, 3); the live chart is real time to now,
          // with ranges, a now line, the running value and the producer's freshness (PEP 0015 §3; data-ui gap G-21)
          box.innerHTML = '<div class="vt-kh-card dv-view dv-view-kpi"></div>';
          const open = (stack) => () => { if (VT.peek) VT.peek.open(stack, false); };
          const self = this;
          const cardShim = Object.freeze({ setView: () => null, propose: (x) => self.host.propose(x), open: () => open([{ type: 'kpi', id: kpi }])(), setStatus: () => {}, get element() { return self.host.element; } });
          box.appendChild(liveChart(rows[0].track, kpi, open([{ type: 'kpi', id: kpi }])));
          b = { box, kpi: new kv.View(cardShim, box.firstChild), live: box.lastChild };
          this.blocks.set(kpi, b);
        }
        this.el.appendChild(b.box);      // in the hero's order
        this.rows = rows;
        const cards = [...new Set(rows.map((r) => r.card))];
        const groups = cards.length > 1 ? cards.map((c) => ({ key: c, property: 'card', rows: rows.filter((r) => r.card === c) })) : null;
        const label = rows[0].label;
        const view = input.view || {};
        await b.kpi.update(Object.assign({}, input, { rows, groups, view: Object.freeze({ type: 'kpi', name: label, kpi: view.card || { value: { property: 'value' } } }) }));
        // the live chart reads the KPI document the dataset was built from (kpi-chart.js assemble: settled series, vt
        // state's latest, partial and freshness)
        const entry = VT.kpi && VT.kpi.load ? VT.kpi.load(rows[0].track) : null;
        if (entry && entry.data && typeof b.live.show === 'function') b.live.show(entry.data, kpi, { height: 230 });
        if (gen !== this.gen) return;
      }
    }
  }

  // ------------------------------------------------------------------ the grouped rows / cards view
  const ICON = { grip: '<svg viewBox="0 0 12 16" width="10" height="14" aria-hidden="true"><g fill="currentColor"><circle cx="3" cy="3" r="1.3"/><circle cx="9" cy="3" r="1.3"/><circle cx="3" cy="8" r="1.3"/><circle cx="9" cy="8" r="1.3"/><circle cx="3" cy="13" r="1.3"/><circle cx="9" cy="13" r="1.3"/></g></svg>',
    chev: '<svg viewBox="0 0 16 16" width="12" height="12" aria-hidden="true"><path d="M6 4l4 4-4 4" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    dots: '<svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><g fill="currentColor"><circle cx="3" cy="8" r="1.3"/><circle cx="8" cy="8" r="1.3"/><circle cx="13" cy="8" r="1.3"/></g></svg>' };

  /** A delta as data-ui's kpi cards write theirs: sign, 3 significant figures, the unit (points for a percent), toned
   *  by the KPI's own direction, never by its sign; vt state's 7-day change, said "· 7 d". */
  function delta(core, r) {
    if (!num(r.change)) return { text: '', tone: 'neutral' };
    const d = r.change;
    const unit = r.unit === '%' ? ' pts' : r.unit ? ` ${r.unit}` : '';
    const text = `${d > 0 ? '+' : d < 0 ? '−' : '±'}${core.fmtNum(Math.abs(d), undefined, { digits: 3 })}${unit} · 7 d`;
    const tone = d === 0 || !r.better ? 'neutral' : (d > 0) === (r.better === 'higher') ? 'good' : 'bad';
    return { text: d === 0 ? 'no change · 7 d' : text, tone };
  }

  class GroupsView {
    constructor(host, el) {
      this.host = host; this.el = el;
      el.classList.add('vt-kg');
      el.__vtkg = this;
      el.addEventListener('click', (ev) => this.click(ev));
      el.addEventListener('keydown', (ev) => this.key(ev));
      el.addEventListener('dblclick', (ev) => this.dbl(ev));
      el.addEventListener('dragstart', (ev) => this.dragstart(ev));
      el.addEventListener('dragover', (ev) => this.dragover(ev));
      el.addEventListener('dragleave', (ev) => { if (!el.contains(ev.relatedTarget)) this.clearDrop(); });
      el.addEventListener('drop', (ev) => this.drop(ev));
      el.addEventListener('dragend', () => {
        this.clearDrop(); el.querySelectorAll('.dragging').forEach((x) => x.classList.remove('dragging'));
        if (dragging && dragging.track === this.track) dragging = null;
        this.flush();
      });
    }
    destroy() { this.el.innerHTML = ''; }
    /** Whether the reader is in the middle of something here: an open ⋯ menu, a title being typed, a row being dragged.
     *  WHY: a push redraws the rows, which would close the menu, drop the typing or detach the dragged row; the redraw
     *  waits for it to end (flush). */
    busy() { return !!this.el.querySelector('.vt-kg-pop, input.vt-kg-rename:not([data-done])') || !!(dragging && dragging.track === this.track); }
    flush() { if (this.later && !this.busy()) { const input = this.later; this.later = null; this.update(input); } }
    async update(input) {
      if (this.track && this.busy()) { this.later = input; return; }
      this.later = null;
      this.input = input;
      const core = kit.core;
      await core.loadView('kpi');            // <data-kpi> and <data-sparkline> (data-ui's own elements)
      if (this.track && this.busy()) { this.later = input; return; }    // a menu opened meanwhile
      const rows = input.rows;
      const track = this.track = rows.length ? rows[0].track : null;
      const mode = this.mode = input.view && input.view.mode === 'cards' ? 'cards' : 'rows';
      const edit = this.edit = !!track && O.canEdit(track);
      const col = input.columns.value || {};
      const cardsPanel = mode === 'cards';
      const groupKeys = [...new Set(rows.map((r) => r.group))];
      const one = cardsPanel && groupKeys.length === 1;   // a V2 panel: its title is the group's, so no header row
      const out = [];
      let open = null, inSub = false;
      // WHY a sub-group's wrapper closes before the next header: its KPIs (rows, or a cards grid) sit in a body of their own, which folds
      const closeSub = () => { if (inSub) { out.push(`${cardsPanel ? '</div>' : ''}</div></div>`); inSub = false; } else if (cardsPanel && open) out.push('</div>'); };
      const close = () => { if (open) { closeSub(); out.push(open.end); open = null; } };
      const kpiCount = (key, sub) => rows.filter((r) => r.kind === 'kpi' && r.group === key && (!sub || r.subgroup === sub));
      for (const r of rows) {
        if (r.kind === 'group') {
          close();
          const list = kpiCount(r.group);
          const missing = list.filter((x) => x.missing).length;
          const isFolded = folded(track, r.group);
          const count = `${list.length} KPI${list.length === 1 ? '' : 's'}${missing ? ` · ${missing} not measured yet` : ''}`;
          const menu = edit && !r.other ? `<button class="vt-kg-menu" data-kg="gmenu" data-row="${esc(r.id)}" aria-label="${esc(`${r.label}: group actions`)}" title="Rename, add a sub-group, delete">${ICON.dots}</button>` : '';
          out.push(`<section class="vt-kg-g${r.other ? ' other' : ''}" data-testid="vt-kg-group" data-group="${esc(r.group)}" data-open="${!isFolded}">`
            + (one ? '' : `<div class="vt-kg-gh" data-row="${esc(r.id)}" data-kind="group" role="button" tabindex="0" aria-expanded="${!isFolded}" data-testid="vt-kg-head"${edit && !r.other ? ' draggable="true"' : ''}>`
              + `<span class="vt-kg-chev">${ICON.chev}</span><span class="vt-kg-gt">${esc(r.label)}</span>${r.note ? `<span class="vt-kg-gn" title="${esc(r.note)}">${esc(r.note)}</span>` : ''}<span class="vt-kg-gc">${esc(count)}</span>${menu}</div>`)
            + `<div class="vt-kg-body"${isFolded && !one ? ' hidden' : ''}>${cardsPanel ? '<div class="vt-kg-cards">' : ''}`);
          open = { end: `${list.length || r.other || !edit ? '' : '<div class="vt-kg-empty" data-row="' + esc(r.id) + '" data-kind="empty">Drop a KPI here</div>'}</div></section>` };
          continue;
        }
        if (r.kind === 'subgroup') {
          const list = kpiCount(r.group, r.subgroup);
          const menu = edit && !r.other ? `<button class="vt-kg-menu" data-kg="smenu" data-row="${esc(r.id)}" aria-label="${esc(`${r.label}: sub-group actions`)}">${ICON.dots}</button>` : '';
          const subFolded = folded(track, r.subgroup);
          closeSub();
          out.push(`<div class="vt-kg-sg" data-testid="vt-kg-subgroup" data-subgroup="${esc(r.subgroup)}" data-open="${!subFolded}">`
            + `<div class="vt-kg-sh" data-row="${esc(r.id)}" data-kind="subgroup" data-sub="${esc(r.subgroup)}" role="button" tabindex="0" aria-expanded="${!subFolded}" data-testid="vt-kg-subhead"${edit && !r.other ? ' draggable="true"' : ''}>`
            + `<span class="vt-kg-chev">${ICON.chev}</span><span class="vt-kg-st">${esc(r.label)}</span>${r.note ? `<span class="vt-kg-gn">${esc(r.note)}</span>` : ''}<span class="vt-kg-gc">${esc(list.length)}</span>${menu}</div>`
            + `<div class="vt-kg-sbody"${subFolded ? ' hidden' : ''}>${cardsPanel ? '<div class="vt-kg-cards">' : ''}`);
          inSub = true;
          continue;
        }
        out.push(cardsPanel ? this.card(r, edit) : this.row(core, r, col, edit));
      }
      close();
      const p = track ? O.pending(track) : null;
      const add = edit && !one && mode === 'rows' && rows.some((r) => r.kind === 'group' && !r.other)
        ? '<button class="btn small ghost vt-kg-add" data-kg="addgroup" data-testid="vt-kg-addgroup">+ New group</button>' : '';
      this.el.dataset.mode = mode;
      this.el.dataset.edit = String(edit);
      this.el.dataset.pending = p ? 'true' : 'false';
      // the keyboard's place: the row or header that had focus has it again after the redraw, without a scroll
      const active = document.activeElement;
      const focusRow = active && this.el.contains(active) && active.closest('[data-row]') ? active.closest('[data-row]').dataset.row : null;
      this.el.innerHTML = `${out.join('')}${add}`;
      if (focusRow) { const back = this.el.querySelector(`[data-row="${CSS.escape(focusRow)}"]`); if (back && back.tabIndex >= 0) back.focus({ preventScroll: true }); }
      // the cards and sparklines: data-ui's own elements, fed their data from script
      for (const node of this.el.querySelectorAll('[data-spark]')) {
        const r = rows.find((x) => x.id === node.dataset.spark);
        const sp = document.createElement('data-sparkline');
        sp.points = (r && r.spark) || [];
        node.replaceChildren(sp);
      }
      for (const node of this.el.querySelectorAll('[data-card]')) {
        const r = rows.find((x) => x.id === node.dataset.card);
        if (!r) continue;
        const card = document.createElement('data-kpi');
        // a VT-076 lines KPI with no whole number: the card is its first measured line, named, the others under it
        const line = r.lines && r.lines.length && !(r.value && num(r.value.value)) ? r.lines.find((l) => num(l.value)) || null : null;
        const shown = line ? Object.assign({}, r, { label: `${r.label} · ${line.name}`, value: { value: line.value, unit: r.unit || undefined },
          change: line.change, spark: (line.spark || []).map((y) => ({ y })) }) : r;
        const others = line ? r.lines.filter((l) => l !== line).map((l) => `${l.name} ${num(l.value) ? `${core.fmtNum(l.value, undefined, { digits: 3 })}${r.unit === '%' ? ' %' : r.unit ? ` ${r.unit}` : ''}` : 'not measured'}`).join(' · ') : '';
        const d = delta(core, shown);
        card.card = { label: shown.label, value: shown.value || { value: null, why: 'not measured yet' }, unit: r.unit || '', column: col,
          delta: d.text ? { text: d.text, tone: d.tone } : null, spark: shown.spark || null, format: { digits: 3 },
          from: r.missing ? r.why : others || (r.value && r.value.note) || '',
          target: num(r.target) ? `target ${core.fmtNum(r.target, undefined, { digits: 3 })}${r.unit && r.unit !== '%' ? ` ${r.unit}` : r.unit}` : '' };
        node.querySelector('.vt-kg-cardbox').replaceChildren(card);
      }
      // a group just added opens its title for typing
      if (renaming && renaming.track === track) {
        const r = rows.find((x) => x.id === renaming.id);
        if (r) { renaming = null; this.rename(r); }
      }
    }
    row(core, r, col, edit) {
      const handle = edit ? `<span class="vt-kg-handle" aria-hidden="true" title="Drag to rearrange">${ICON.grip}</span>` : '';
      const hero = r.hero ? '<span class="vt-kg-hero" title="drawn large at the top (the layout\'s hero)">hero</span>' : '';
      // WHY a row's height never hangs on what it says this pass (Zach, 2026-10-29: "random shifts and moves"): its age
      // sits on the name's line, never wrapping under it when its text grows ("59 s" to "1 min") or when vt state starts
      // writing `fresh` (an older vt state's bundle lacks it: eight ClaudeParty rows flipped by 3 px, the page under them
      // by 24 px, on every pass); the name gives way (ellipsis, the whole name in its title). Its value keeps a second
      // line whether or not it is today's running value ("today so far", blank otherwise: 15 rows flipped the same way)
      const ago = r.missing ? '' : (VT.live && VT.live.agoHtml(r.fresh, r.value && r.value.asOf ? { t: r.value.asOf, as_of: r.as_of } : null, 'vt-kg-ago')) || '';
      const name = `<span class="vt-kg-name"><span class="vt-kg-l1"><span class="vt-kg-nt" title="${esc(`${r.label}${r.kpi && r.kpi !== r.label ? ` (${r.kpi})` : ''}`)}">${esc(r.label)}</span>${hero}${ago}</span>${r.note ? `<small class="vt-kg-note" title="${esc(r.note)}">${esc(r.note)}</small>` : ''}</span>`;
      let value, chg = '', spark = '', target = '';
      if (r.missing) {
        value = `<span class="vt-kg-unk" title="${esc(r.why || '')}" data-testid="vt-kg-missing">not measured yet</span>`;
      } else if (r.lines && r.lines.length && !(r.value && num(r.value.value))) {
        value = `<span class="vt-kg-lines">${r.lines.map((l) => `<span class="vt-kg-line"><span class="faint">${esc(l.name)}</span> ${num(l.value) ? `<b>${esc(core.fmtNum(l.value, undefined, { digits: 3 }))}</b>${r.unit && r.unit !== '%' ? ` <span class="faint">${esc(r.unit)}</span>` : r.unit === '%' ? '<span class="faint">%</span>' : ''}` : '<span class="vt-kg-unk">not measured</span>'}</span>`).join('')}</span>`;
        const first = r.lines.find((l) => (l.spark || []).some(num));
        if (first) { r.spark = first.spark.map((y) => ({ y })); spark = `<span class="vt-kg-spark" data-spark="${esc(r.id)}"></span>`; }
      } else {
        value = `<span class="vt-kg-v">${core.valueHtml(r.value, col)}</span>${r.partial ? `<small class="vt-kg-partial" data-testid="vt-kg-partial" title="the producer's running value for today, not a finished day">today so far${r.as_of && VT.live ? ` · ${esc(VT.live.clock(r.as_of))}` : ''}</small>` : '<small class="vt-kg-partial" data-testid="vt-kg-nopartial" aria-hidden="true">&nbsp;</small>'}`;
        const d = delta(core, r);
        chg = d.text ? `<span class="vt-kg-chg ${d.tone}" data-tone="${d.tone}">${esc(d.text)}</span>` : '';
        spark = r.spark && r.spark.length > 1 ? `<span class="vt-kg-spark" data-spark="${esc(r.id)}"></span>` : '';
      }
      if (num(r.target)) target = `<span class="vt-kg-tgt">target ${esc(core.fmtNum(r.target, undefined, { digits: 3 }))}${r.unit && r.unit !== '%' ? ` ${esc(r.unit)}` : esc(r.unit || '')}</span>`;
      const menu = edit ? `<button class="vt-kg-menu" data-kg="menu" data-row="${esc(r.id)}" aria-label="${esc(`${r.label}: move`)}" title="Move up or down, to another group, make it the hero">${ICON.dots}</button>` : '';
      return `<div class="vt-kg-r${r.missing ? ' missing' : ''}" data-row="${esc(r.id)}" data-kind="kpi" data-kpi="${esc(r.kpi)}" data-testid="vt-kg-row" tabindex="0"${edit ? ' draggable="true"' : ''}>
        ${handle}${name}<span class="vt-kg-val">${value}</span><span class="vt-kg-c">${chg}</span><span class="vt-kg-s">${spark}</span><span class="vt-kg-t">${target}</span>${menu}</div>`;
    }
    card(r, edit) {
      return `<div class="vt-kg-card${r.missing ? ' missing' : ''}" data-row="${esc(r.id)}" data-kind="kpi" data-kpi="${esc(r.kpi)}" data-testid="vt-kg-row" data-card="${esc(r.id)}"${edit ? ' draggable="true"' : ''}>${edit ? `<span class="vt-kg-handle" aria-hidden="true">${ICON.grip}</span><button class="vt-kg-menu" data-kg="menu" data-row="${esc(r.id)}" aria-label="${esc(`${r.label}: move`)}">${ICON.dots}</button>` : ''}${r.hero ? '<span class="vt-kg-hero">hero</span>' : ''}<div class="vt-kg-cardbox"></div></div>`;
    }
    // -------------------------------------------------------------- clicks and keys
    rowOf(id) { return O.rowsOf(this.track).find((r) => r.id === id) || null; }
    /** Fold or open one group (by its key) or one sub-group (`sub`, by its key): the viewer's choice, remembered. */
    toggle(key, sub) {
      const k = `${this.track}:${key}`;
      P.folds[k] = !folded(this.track, key);
      savePrefs();
      const sec = this.el.querySelector(sub ? `.vt-kg-sg[data-subgroup="${CSS.escape(key)}"]` : `.vt-kg-g[data-group="${CSS.escape(key)}"]`);
      if (sec) {
        const isOpen = !P.folds[k];
        sec.dataset.open = String(isOpen);
        const head = sec.querySelector(sub ? '.vt-kg-sh' : '.vt-kg-gh');
        if (head) head.setAttribute('aria-expanded', String(isOpen));
        const body = sec.querySelector(sub ? '.vt-kg-sbody' : '.vt-kg-body');
        if (body) body.hidden = !isOpen;
      }
    }
    /** The header a click or key landed on and the fold it toggles: a group's, or a sub-group's. */
    foldOf(node) {
      const head = node.closest && node.closest('.vt-kg-gh, .vt-kg-sh');
      if (!head || !this.el.contains(head)) return null;
      const r = this.rowOf(head.dataset.row) || {};
      return head.classList.contains('vt-kg-sh') ? { key: r.subgroup || head.dataset.sub, sub: true } : { key: r.group || head.closest('.vt-kg-g').dataset.group, sub: false };
    }
    click(ev) {
      const btn = ev.target.closest('[data-kg]');
      if (btn && this.el.contains(btn)) { ev.stopPropagation(); return this.action(btn.dataset.kg, btn); }
      const item = ev.target.closest('.vt-kg-pop [data-move]');
      if (item) { ev.stopPropagation(); return this.menuPick(item); }
      if (!ev.target.closest('.vt-kg-pop')) this.closeMenu();
      const fold = this.foldOf(ev.target);
      if (fold) { this.toggle(fold.key, fold.sub); return; }
      const row = ev.target.closest('[data-kind="kpi"]');
      if (row && this.el.contains(row) && !ev.target.closest('.vt-kg-handle')) {
        const r = this.rowOf(row.dataset.row);
        if (r && !r.missing && VT.peek) VT.peek.open([{ type: 'kpi', id: r.kpi }], false);
        else if (r && r.missing && VT.toast) VT.toast(`${r.label}: ${r.why}`);
      }
    }
    key(ev) {
      if (ev.target.matches && ev.target.matches('input.vt-kg-rename')) return;
      const fold = ev.key === 'Enter' || ev.key === ' ' ? this.foldOf(ev.target) : null;
      if (fold) { ev.preventDefault(); this.toggle(fold.key, fold.sub); return; }
      const row = ev.target.closest && ev.target.closest('[data-kind="kpi"]');
      if (!row) return;
      if (ev.key === 'Enter') { ev.preventDefault(); const r = this.rowOf(row.dataset.row); if (r && !r.missing && VT.peek) VT.peek.open([{ type: 'kpi', id: r.kpi }], false); return; }
      if (this.edit && ev.altKey && (ev.key === 'ArrowUp' || ev.key === 'ArrowDown')) {
        ev.preventDefault();
        this.step(row.dataset.row, ev.key === 'ArrowUp' ? -1 : 1);
      }
    }
    /** One place up or down among the KPI rows a person arranges (Other is not arranged). */
    step(id, dir) {
      const rows = O.rowsOf(this.track).filter((r) => r.kind === 'kpi' && !r.other);
      const at = rows.findIndex((r) => r.id === id);
      if (at < 0) { const here = this.rowOf(id); if (here && here.other && dir < 0 && rows.length) return O.move(this.track, id, { after: rows[rows.length - 1].id }); return false; }
      const next = rows[at + dir];
      if (!next) return false;
      return O.move(this.track, id, dir < 0 ? { before: next.id } : { after: next.id });
    }
    action(kind, btn) {
      const r = this.rowOf(btn.dataset.row);
      if (kind === 'addgroup') return this.addGroup();
      if (!r) return;
      if (kind === 'menu' || kind === 'gmenu' || kind === 'smenu') return this.openMenu(btn, r);
    }
    closeMenu(flush = true) { const m = this.el.querySelector('.vt-kg-pop'); if (m) { m.remove(); if (flush) this.flush(); } }
    openMenu(btn, r) {
      this.closeMenu(false);
      const rows = O.rowsOf(this.track);
      const groups = rows.filter((x) => x.kind === 'group' && !x.other);
      const items = [];
      if (r.kind === 'kpi') {
        items.push(['up', 'Move up'], ['down', 'Move down'], ['hero', 'Make it the first (the hero)']);
        for (const g of groups) if (g.group !== r.group || r.subgroup) items.push([`to:${g.id}`, `Move to ${g.label}`]);
        for (const s of rows.filter((x) => x.kind === 'subgroup' && !x.other && x.subgroup !== r.subgroup)) items.push([`to:${s.id}`, `Move to ${(groups.find((g) => g.group === s.group) || {}).label || ''} › ${s.label}`]);
        if (!r.other) items.push(['out', r.missing ? 'Leave the layout (it is not measured yet: it goes away)' : 'Leave the layout (it moves to Other)']);
      } else if (r.kind === 'group') {
        items.push(['rename', 'Rename'], ['sub', 'New sub-group'], ['gup', 'Move the group up'], ['gdown', 'Move the group down']);
        if (!rows.some((x) => x.kind === 'kpi' && x.group === r.group && !x.other)) items.push(['delete', 'Delete the group (it is empty)']);
      } else if (r.kind === 'subgroup') {
        items.push(['rename', 'Rename']);
        if (!rows.some((x) => x.kind === 'kpi' && x.subgroup === r.subgroup)) items.push(['delete', 'Delete the sub-group (it is empty)']);
      }
      const pop = document.createElement('div');
      pop.className = 'vt-kg-pop';
      pop.setAttribute('role', 'menu');
      pop.dataset.testid = 'vt-kg-menu';
      pop.dataset.row = r.id;
      pop.innerHTML = items.map(([k, label]) => `<button role="menuitem" data-move="${esc(k)}">${esc(label)}</button>`).join('');
      const box = btn.getBoundingClientRect(), mine = this.el.getBoundingClientRect();
      pop.style.top = `${Math.round(box.bottom - mine.top + 2)}px`;
      pop.style.right = `${Math.max(0, Math.round(mine.right - box.right))}px`;
      this.el.appendChild(pop);
      const first = pop.querySelector('button');
      if (first) first.focus();
    }
    menuPick(item) {
      const pop = item.closest('.vt-kg-pop');
      const id = pop.dataset.row, k = item.dataset.move;
      this.closeMenu();
      const rows = O.rowsOf(this.track);
      const r = rows.find((x) => x.id === id);
      if (!r) return;
      if (k === 'up' || k === 'down') return this.step(id, k === 'up' ? -1 : 1);
      if (k === 'hero') {
        const firstGroup = rows.find((x) => x.kind === 'group' && !x.other);
        const firstKpi = rows.find((x) => x.kind === 'kpi' && !x.other);
        return firstKpi ? O.move(this.track, id, { before: firstKpi.id }) : firstGroup ? O.move(this.track, id, { into: firstGroup.id }) : false;
      }
      if (k.startsWith('to:')) return O.move(this.track, id, { into: k.slice(3) });
      if (k === 'out') {
        if (r.missing) return O.arrange(this.track, rows.filter((x) => x.id !== id));
        const other = rows.find((x) => x.kind === 'group' && x.other);
        if (other) return O.move(this.track, id, { into: other.id });
        return O.arrange(this.track, rows.concat([]).map((x) => (x.id === id ? Object.assign({}, x, { other: true }) : x)));
      }
      if (k === 'rename') return this.rename(r);
      if (k === 'sub') {
        const end = rows.findIndex((x, i) => i > rows.indexOf(r) && x.kind === 'group');
        const at = end < 0 ? rows.length : end;
        const key = `${r.group}/new-${Date.now().toString(36)}`;
        const row = { id: `${this.track}:subgroup:${key}`, kind: 'subgroup', track: this.track, label: 'New sub-group', note: null, group: r.group, subgroup: key, other: false, kpi: null };
        const next = rows.slice(0, at).concat([row], rows.slice(at));
        O.arrange(this.track, next);
        return;
      }
      if (k === 'gup' || k === 'gdown') {
        const heads = rows.filter((x) => x.kind === 'group' && !x.other);
        const at = heads.findIndex((x) => x.id === id);
        const other = heads[at + (k === 'gup' ? -1 : 1)];
        return other ? O.move(this.track, id, k === 'gup' ? { before: other.id } : { after: other.id }) : false;
      }
      if (k === 'delete') return O.arrange(this.track, rows.filter((x) => x.id !== id));
    }
    addGroup() {
      const rows = O.rowsOf(this.track);
      const otherAt = rows.findIndex((x) => x.kind === 'group' && x.other);
      const key = `new-${Date.now().toString(36)}`;
      const row = { id: `${this.track}:group:${key}`, kind: 'group', track: this.track, label: 'New group', note: null, group: key, subgroup: null, other: false, kpi: null };
      const at = otherAt < 0 ? rows.length : otherAt;
      O.arrange(this.track, rows.slice(0, at).concat([row], rows.slice(at)));
      renaming = { track: this.track, id: row.id };
    }
    dbl(ev) {
      const head = ev.target.closest('.vt-kg-gh, .vt-kg-sh');
      if (!head || !this.edit) return;
      const r = this.rowOf(head.dataset.row);
      if (r && !r.other) { ev.preventDefault(); this.rename(r); }
    }
    /** A header's title in place, as a track's name is renamed (rename.js): Enter saves, Esc cancels. */
    rename(r) {
      const head = this.el.querySelector(`[data-row="${CSS.escape(r.id)}"]`);
      const label = head && head.querySelector('.vt-kg-gt, .vt-kg-st');
      if (!label) return;
      const input = document.createElement('input');
      input.className = 'vt-kg-rename';
      input.value = r.label;
      input.maxLength = 60;
      input.setAttribute('aria-label', 'Group name');
      input.dataset.testid = 'vt-kg-rename';
      label.replaceWith(input);
      input.focus(); input.select();
      let done = false;
      const end = (keep) => {
        if (done) return; done = true;
        input.dataset.done = '1';          // no longer typing: a redraw that waited (busy) may run
        const value = input.value;
        if (keep && value.trim() && value !== r.label) O.arrange(this.track, O.rowsOf(this.track).map((x) => (x.id === r.id ? Object.assign({}, x, { label: value }) : x)));
        else if (input.isConnected) input.replaceWith(label);     // cancelled: the title as it was
        this.flush();
      };
      input.addEventListener('keydown', (ev) => { ev.stopPropagation(); if (ev.key === 'Enter') { ev.preventDefault(); end(true); } else if (ev.key === 'Escape') { ev.preventDefault(); end(false); } });
      input.addEventListener('blur', () => end(true));
      ['click', 'mousedown', 'dblclick'].forEach((type) => input.addEventListener(type, (ev) => ev.stopPropagation()));
    }
    // -------------------------------------------------------------- drag and drop (HTML5; the menu is the touch path)
    dragstart(ev) {
      const node = ev.target.closest && ev.target.closest('[draggable="true"][data-row]');
      if (!node || !this.edit) return;
      ev.dataTransfer.effectAllowed = 'move';
      ev.dataTransfer.setData('text/x-vt-row', node.dataset.row);
      ev.dataTransfer.setData('text/plain', node.dataset.row);
      dragging = { track: this.track, id: node.dataset.row, kind: node.dataset.kind };
      node.classList.add('dragging');
    }
    /** Where a drop would land: before or after the row under the pointer (by its middle), or into a header. */
    targetOf(ev) {
      if (!dragging || dragging.track !== this.track) return null;
      const node = ev.target.closest && ev.target.closest('[data-row]');
      if (!node || !this.el.contains(node) || node.dataset.row === dragging.id) return null;
      const kind = node.dataset.kind;
      const box = node.getBoundingClientRect();
      const upper = ev.clientY < box.top + box.height / 2;
      if (kind === 'empty') return { into: node.dataset.row, node, where: 'into' };
      if (dragging.kind === 'kpi') {
        if (kind === 'group' || kind === 'subgroup') return { into: node.dataset.row, node, where: 'into' };
        return upper ? { before: node.dataset.row, node, where: 'before' } : { after: node.dataset.row, node, where: 'after' };
      }
      if (kind === dragging.kind || (dragging.kind === 'subgroup' && kind === 'group')) {
        if (dragging.kind === 'subgroup' && kind === 'group') return { into: node.dataset.row, node, where: 'into' };
        return upper ? { before: node.dataset.row, node, where: 'before' } : { after: node.dataset.row, node, where: 'after' };
      }
      return null;
    }
    dragover(ev) {
      const t = this.targetOf(ev);
      this.clearDrop();
      if (!t) return;
      ev.preventDefault();
      ev.dataTransfer.dropEffect = 'move';
      t.node.classList.add(`drop-${t.where}`);
    }
    clearDrop() { this.el.querySelectorAll('.drop-before, .drop-after, .drop-into').forEach((x) => x.classList.remove('drop-before', 'drop-after', 'drop-into')); }
    drop(ev) {
      const t = this.targetOf(ev);
      this.clearDrop();
      if (!t) return;
      ev.preventDefault();
      const id = dragging.id;
      dragging = null;
      const target = t.before ? { before: t.before } : t.after ? { after: t.after } : { into: t.into };
      O.move(this.track, id, target);
    }
  }
  let dragging = null;       // {track, id, kind}: one drag at a time, across the panels of one dashboard (V2)
  let renaming = null;       // a new group's title, opened for typing once it is drawn
  O.GroupsView = GroupsView;
  O.HeroView = HeroView;

  // ------------------------------------------------------------------ V3: the boundary between the hero and the rows
  /** The handle on V3's boundary: drag it (or ←/→ when it has focus) to give the hero 3-8 of the 12 columns; the
   *  choice is remembered in this browser. WHY (Zach's standing rule, feedback_resizable_panels): every boundary a
   *  layout adds is draggable and remembered. It snaps to data-ui's grid columns, the dashboard's own unit. */
  function splitter(st) {
    let h = st.wrap.querySelector('.ov-split');
    const views = st.el.querySelectorAll('data-views');
    const on = P.variant === 'split' && views.length >= 2 && st.layout && (st.layout.hero || []).length;
    if (!on) { if (h) h.remove(); return; }
    if (!h) {
      h = document.createElement('div');
      h.className = 'ov-split';
      h.tabIndex = 0;
      h.setAttribute('role', 'separator');
      h.setAttribute('aria-orientation', 'vertical');
      h.setAttribute('aria-label', 'The hero\'s width: drag, or press ← and →');
      h.dataset.testid = 'vt-ov-split';
      st.wrap.appendChild(h);
      const set = (n) => { n = Math.max(D().SPLIT.min, Math.min(D().SPLIT.max, n)); if (n !== P.split) { P.split = n; savePrefs(); if (VT.render) VT.render(); } };
      h.addEventListener('keydown', (ev) => { if (ev.key === 'ArrowLeft' || ev.key === 'ArrowRight') { ev.preventDefault(); set(P.split + (ev.key === 'ArrowLeft' ? -1 : 1)); } });
      h.addEventListener('pointerdown', (ev) => {
        ev.preventDefault();
        h.setPointerCapture(ev.pointerId);
        h.classList.add('dragging');
        const box = st.el.getBoundingClientRect();
        const move = (e) => { const n = Math.round(12 * (e.clientX - box.left) / box.width); h.style.left = `${Math.round(Math.max(D().SPLIT.min, Math.min(D().SPLIT.max, n)) / 12 * box.width)}px`; h.dataset.cols = String(n); };
        const up = (e) => {
          h.releasePointerCapture(ev.pointerId);
          h.classList.remove('dragging');
          h.removeEventListener('pointermove', move);
          h.removeEventListener('pointerup', up);
          set(Math.round(12 * (e.clientX - box.left) / box.width));
        };
        h.addEventListener('pointermove', move);
        h.addEventListener('pointerup', up);
      });
    }
    const left = views[0].getBoundingClientRect(), right = views[1].getBoundingClientRect(), wrap = st.wrap.getBoundingClientRect();
    h.style.left = `${Math.round((left.right + right.left) / 2 - wrap.left)}px`;
    h.style.top = `${Math.round(Math.min(left.top, right.top) - wrap.top)}px`;
    h.style.height = `${Math.round(Math.max(left.bottom, right.bottom) - Math.min(left.top, right.top))}px`;
    h.setAttribute('aria-valuenow', String(P.split));
    h.setAttribute('aria-valuemin', String(D().SPLIT.min));
    h.setAttribute('aria-valuemax', String(D().SPLIT.max));
  }

  // ------------------------------------------------------------------ the temporary Prototype drop-down
  /** Bottom-right, on a track's Overview only, remembered in this browser (Zach's standing rule: variants are switched
   *  in the app, never by a URL flag). Temporary: it goes when Zach picks one (P8: one view per pick). WHY its own
   *  class and test id: tests/browser/one_view_per_pick.mjs proves the sidebar's and the panel's switches stay gone. */
  let box = null;
  function switchBox() {
    if (!box) {
      box = document.createElement('div');
      box.className = 'vt-ovp';
      box.dataset.testid = 'vt-overview-variant';
      box.title = 'Temporary: three Overview layouts over the same data (Oct 27), remembered in this browser.';
      box.innerHTML = `<label><span class="vt-ovp-h">Prototype · Overview</span><select data-testid="vt-overview-variant-select" aria-label="Overview layout prototype">${Object.entries(variants())
        .map(([k, name]) => `<option value="${k}">${esc(name)}</option>`).join('')}</select></label>`;
      box.querySelector('select').addEventListener('change', (ev) => O.setVariant(ev.target.value));
      document.body.appendChild(box);
      const root = document.getElementById('vt-home');
      if (root) new MutationObserver(() => show()).observe(root, { childList: true });
    }
    show();
  }
  function show() {
    if (!box) return;
    const page = document.querySelector('[data-testid="vt-track-page"][data-tab="overview"]');
    box.hidden = !(page && kit.ready && page.querySelector('[data-testid="vt-ov-kpis"]'));
    const sel = box.querySelector('select');
    if (sel && sel.value !== P.variant) sel.value = P.variant;
  }
  O.switchBox = switchBox;

})();
