/* Vibe Tracks home · the roll-up pages over the boxes (PEP 0025): Home, Review and Feedback when the tree file lists a box.

   Zach, Nov 24 2026: "the home view I think to me just looks like a stock data-ui table with perhaps a couple of different
   views / we have some quick pressets we can filter it by and of course its like hericaily so you can expand and fold as
   you desire"; "for the review page we should basically be using the exact same like review page we do for each track
   the only difference is now we incluide the things accross all of the tracks.."; "For feedback I think we can use the
   exact same feedback that we use on each track".

   What this file does, and nothing else (every number is vt serve's: GET tree.json's roll-up, GET rollup/*.json; P6):
   - Home: one data-ui <data-views> over one row per track (each box in the tree's order, then the note tracks), the
     views of static/rollups-home.base: Overview (the open top-level tracks, five columns; fb-274c88ad), then Active,
     Done, All tracks, each nested by parent with a fold chevron per parent;
   - Review: the blackbox_agent viewer's own <bb-needs-you> (vendor/blackbox-viewer), the component a box's page draws its
     waits with, By track (one per track, under its name) or All (one over every box's asks); an ask opens its box's page;
   - Feedback: the box's own Feedback views (the viewer's pages/site/feedback.base, read as vendored), plus a Track column
     and a By track view, over every box's feedback/*.md; a row opens the note in data-ui's side panel; Add feedback asks
     which track and writes one note into that box (POST act/boxfeedback, the same as `vt box-feedback`).
   With no box listed every page is exactly what it was; with boxes, the notes' Review and Feedback stay at ?notes=1. */
(function () {
  'use strict';
  const VT = window.VT;
  const esc = VT.esc;
  const R = (VT.rollups = {});
  const boxMode = () => !!(VT.boxes && VT.boxes.active());
  const notesWanted = (r) => !!(r && r.query && r.query.notes);
  const STATE_WORD = (w) => VT.WORD[w] || (w ? w[0].toUpperCase() + w.slice(1) : 'Unknown');
  const plural = (n, one, many) => `${n} ${n === 1 ? one : many || one + 's'}`;

  // ------------------------------------------------------------------ the kits: data-ui (vendored, PEP 0013) and the viewer
  const metaOf = (name) => { const el = document.querySelector(`meta[name="${name}"]`); return el ? el.getAttribute('content') : null; };
  const viewerBase = () => new URL(metaOf('vt-bbviewer') ? `vendor/blackbox-viewer@${metaOf('vt-bbviewer')}/` : 'vendor/blackbox-viewer/', document.baseURI).href;
  const kit = { promise: null, core: null, home: null, feedback: null, failed: null, ready: false };
  function loadKit() {
    if (kit.promise) return kit.promise;
    if (!document.querySelector('link[data-dui-css]')) {
      const link = document.createElement('link');
      link.rel = 'stylesheet'; link.href = `${VT.kitBase()}data-ui.css`; link.dataset.duiCss = '';
      document.head.appendChild(link);
    }
    const text = (url) => fetch(url, { cache: 'no-cache' }).then((r) => { if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`); return r.text(); });
    kit.promise = Promise.all([import(/* @vite-ignore */ `${VT.kitBase()}data-ui.js`), text('static/rollups-home.base'),
      text(`${viewerBase()}pages/site/feedback.base`)])
      .then(([core, home, feedback]) => { kit.core = core; kit.home = home; kit.feedback = feedback; kit.ready = true; VT.render(); })
      .catch((err) => { kit.failed = err && err.message ? err.message : String(err); VT.render(); });
    return kit.promise;
  }
  const needsYou = { promise: null, failed: null, ready: false };
  function loadNeedsYou() {
    if (needsYou.promise) return needsYou.promise;
    needsYou.promise = import(/* @vite-ignore */ `${viewerBase()}src/components/bb-needs-you.js`)
      .then(() => { needsYou.ready = true; VT.render(); })
      .catch((err) => { needsYou.failed = err && err.message ? err.message : String(err); VT.render(); });
    return needsYou.promise;
  }

  // ------------------------------------------------------------------ GET rollup/<what>.json, while its page is open
  const feeds = { review: { data: null, etag: null, at: 0 }, feedback: { data: null, etag: null, at: 0 } };
  let reading = false;
  async function read(what, now) {
    const f = feeds[what];
    if (reading || (!now && Date.now() - f.at < 1500)) return;
    reading = true;
    try {
      const r = await fetch(`rollup/${what}.json`, { cache: 'no-cache', headers: Object.assign({ Accept: 'application/json' }, f.etag ? { 'If-None-Match': f.etag } : {}) });
      f.at = Date.now();
      if (r.status === 304 || !r.ok) return;
      f.etag = r.headers.get('ETag');
      f.data = await r.json();
      VT.render();
    } catch (e) { /* vt serve restarting: the next tick asks again */ } finally { reading = false; }
  }
  // WHY a poll of its own and not the tree's: a box's ideas.md or a note's text moves no fact tree.json carries
  setInterval(() => {
    if (document.hidden || !boxMode()) return;
    const r = VT.route;
    if (r.name === 'review' && !notesWanted(r)) read('review');
    if (r.name === 'issues' && !notesWanted(r)) read('feedback');
  }, 2000);

  // ------------------------------------------------------------------ Home: one <data-views> over one row per track
  const PHASE = (word) => (word === 'done' ? 'done' : word === 'archived' ? 'archived' : 'open');
  /** A number as written, no float noise (0.1 + 0.2 reads 0.3). */
  const num = (v) => (typeof v === 'number' && isFinite(v) ? String(Number(v.toPrecision(12))) : v == null ? '' : String(v));
  /** A time as the page says it ("3 d ago"), the ISO time kept as the cell's value (data-ui sorts and filters by it). */
  const when = (iso) => (iso ? { value: iso, text: VT.ago(iso), note: iso } : null);
  /** One Home row of a box: its own words and numbers, and its subtree's (tree.json's rollup). Nothing is counted here. */
  function boxRow(t) {
    const b = t.box, roll = b.rollup || { agents: b.agents_working || 0, below: 0, worse: null, counts: {} };
    const word = (b.state || {}).word || 'unknown';
    const k = b.objective;
    const below = roll.below ? `${roll.below}${roll.worse === 'needs_you' ? ` · ${roll.blocked || 1} needs you` : roll.worse === 'error' ? ' · one broken' : ''}` : null;
    return {
      id: t.id, kind: 'box', title: t.title, parent: t.tree.parent || null, top: !t.tree.parent, href: `#/track/${encodeURIComponent(t.id)}`,
      phase: PHASE(word), state: { value: STATE_WORD(word), note: (b.state || {}).why || '' },
      below: below ? { value: below, note: `${plural(roll.below, 'sub-track')}: ${Object.entries(roll.counts).map(([w, n]) => `${n} ${w}`).join(', ')}` } : null,
      agents: { value: roll.agents, note: roll.below ? `${b.agents_working || 0} of its own, ${roll.agents} across it and its sub-tracks` : `${roll.agents} working` },
      waits: b.waits || 0, objective: k ? k.name : null,
      value: k && k.value != null ? { value: k.value, text: `${num(k.value)}${k.unit ? ' ' + k.unit : ''}${k.target != null ? ` · target ${num(k.target)}` : ''}` } : null,
      updated: when(b.updated),
    };
  }
  /** One Home row of a note track (PEP 0024 §6: they stay): vt state's words; what a box has and a note does not, empty. */
  function noteRow(t) {
    const w = (t.answer && t.answer.waiting) || {};
    return {
      id: `note:${t.id}`, kind: 'note', title: t.title, parent: t.tree && t.tree.parent ? `note:${t.tree.parent}` : null,
      top: !(t.tree && t.tree.parent),
      href: `#/track/${encodeURIComponent(t.id)}`, phase: PHASE(t.state.word), state: { value: STATE_WORD(t.state.word), note: t.state.why || '' },
      below: null, agents: null, waits: typeof w.count === 'number' ? w.count : null, objective: t.headline ? t.headline.kpi || null : null, value: null,
      updated: when(t.last_action ? t.last_action.ts : null),
    };
  }
  R.homeDataset = () => {
    const boxes = VT.boxes.homeTracks().map(boxRow);
    const ids = new Set(boxes.map((r) => r.id));
    const notes = (VT.tracks ? VT.tracks() : []).filter((t) => !ids.has(t.id)).map(noteRow);
    return { id: 'vt-home-tracks', title: 'Tracks', titleProperty: 'title', rows: boxes.concat(notes) };
  };

  /** A <data-views> made once and kept (VT.keep), fed when its rows changed. */
  const parts = new Map();
  function sheet(key, make, data, slot) {
    let part = parts.get(key);
    if (!part) { part = { el: make(), stamp: null }; parts.set(key, part); }
    const stamp = JSON.stringify(data);
    if (stamp !== part.stamp) { part.stamp = stamp; part.el.data = data; if (part.el.refreshPeek) part.el.refreshPeek(); }
    const host = VT.keep.mount(slot, part.el, { mode: 'host' });
    host.dataset.testid = `vt-rollup-host-${key}`;
    if (part.el.fit) part.el.fit();
    return part.el;
  }
  function views(id, base, text) {
    const el = document.createElement('data-views');
    el.id = id;
    el.dataset.testid = id;
    el.className = 'vt-rollup-views';
    // no-url: the page's hash is Vibe Tracks' router
    el.setAttribute('no-url', '');
    el.setAttribute('frame', 'flush');
    el.setAttribute('toolbar', 'bar');
    // WHY tabs: the presets are the point of the page (Zach: "some quick pressets"), so each is one click, spread
    el.setAttribute('views', 'tabs');
    el.setAttribute('view-counts', '');
    el.setAttribute('status', 'off');
    el.setAttribute('labels', 'icons');
    el.setAttribute('search', 'icon');
    el.setAttribute('persist', 'local');
    el.setAttribute('fill', '8');
    el.baseText = text;
    el.base = base;
    return el;
  }
  function homeEl() {
    const el = views('vt-home-views', kit.core.parseBase(kit.home), kit.home);
    // a row opens its track's page: Vibe Tracks' route, as the sidebar's row does
    el.addEventListener('data-views-open', (ev) => {
      const row = ev.detail && ev.detail.row;
      if (!row || !row.href) return;
      ev.preventDefault();
      VT.go(row.href);
    });
    return el;
  }
  const homeTabs = () => {
    const open = VT.boxes.feedbackOpen();
    return `<div class="home-tabs" role="tablist" aria-label="Home"><h1 role="tab" aria-selected="true" data-testid="vt-home-tab-tracks">Tracks</h1>`
      + `<a role="tab" aria-selected="false" class="home-tab" href="#/feedback" data-testid="vt-home-tab-feedback">Feedback${open ? `<span class="home-tab-n">${esc(open)}</span>` : ''}</a></div>`;
  };
  function homeRender() {
    loadKit();
    const n = VT.boxes.homeTracks().length;
    let h = `<div class="page wide ru-page" data-testid="vt-home-page" data-view="rollup"><div class="crumb">Home</div>${homeTabs()}`
      + `<p class="sub" data-testid="vt-home-freshness">${esc(plural(n, 'box', 'boxes'))} in this machine's tree · each row is what the box says of itself; a parent rolls up its sub-tracks</p>`
      + VT.boxes.foundLine();   // PEP 0032: boxes on this machine the tree does not list, with Add all
    if (kit.failed) return `${h}<p class="pg-note" data-testid="vt-rollup-kit-error">The table could not load (${esc(kit.failed)}).</p></div>`;
    return `${h}${VT.keep.slot('ru:home', { mode: 'host', cls: 'ru-slot', testid: 'vt-rollup-home-slot' })}</div>`;
  }
  function homeAfter() {
    if (!kit.ready || !VT.keep) return;
    sheet('home', homeEl, R.homeDataset(), 'ru:home');
  }

  // ------------------------------------------------------------------ Review: the box's own Needs-you, over every box
  const presetOf = (r) => (r.query.view === 'all' ? 'all' : 'track');
  const reviewHost = document.createElement('div');
  reviewHost.className = 'ru-review';
  reviewHost.dataset.testid = 'vt-rollup-review';
  let reviewDrawn = null;
  /** The asks grouped by track, in the tree's order (review.json keeps it). */
  function byTrack(needs) {
    const out = [];
    for (const n of needs) {
      let g = out.find((x) => x.id === n.track);
      if (!g) out.push((g = { id: n.track, title: n.track_title, needs: [] }));
      g.needs.push(n);
    }
    return out;
  }
  /** One <bb-needs-you>, exactly as a box's own page has it: its `needs` slice, its own settings. */
  function needsEl(needs, settings, track) {
    const el = document.createElement('bb-needs-you');
    if (track) el.dataset.track = track;
    reviewHost.appendChild(el);
    el.settings = Object.assign({ limit: 20, show_source: true }, settings);
    el.state = { schema: 'bb-state/1', needs };
    el._vtNeeds = needs;
    return el;
  }
  function drawReview(data, preset) {
    const stamp = `${preset}|${data.version}`;
    if (reviewDrawn === stamp) return;
    reviewDrawn = stamp;
    reviewHost.replaceChildren();
    if (!data.needs.length) {
      const p = document.createElement('p');
      p.className = 'pg-note';
      p.dataset.testid = 'vt-rollup-review-clear';
      p.textContent = 'You\'re clear: nothing in any box waits on you.';
      reviewHost.appendChild(p);
      return;
    }
    // WHY By track first: across boxes, which box asks is the first thing to know; All is the box's own page over the union
    if (preset === 'all') {
      // the source line names the track: the ask is written in that box's file
      const all = data.needs.slice().sort((a, b) => (b.kind === 'blocked') - (a.kind === 'blocked'))
        .map((n) => Object.assign({}, n, { source: `${n.track_title} · ${n.source || ''}` }));
      const el = needsEl(all, { title: 'Needs you' }, null);
      // WHY open: over every box, an ask's box is its source line, which the component draws inside the item; open, each
      // item names its box at a glance (a click on its row folds it, as on a box's own page)
      setTimeout(() => el.querySelectorAll('details').forEach((d) => { d.open = true; }), 0);
    } else {
      for (const g of byTrack(data.needs)) needsEl(g.needs, { title: g.title, href: `#/track/${encodeURIComponent(g.id)}` }, g.id);
    }
  }
  // An ask (its words) opens its box's page; a list's name opens the box. The <details> still opens on its kind or its row.
  reviewHost.addEventListener('click', (ev) => {
    const el = ev.target.closest && ev.target.closest('bb-needs-you');
    if (!el) return;
    const head = ev.target.closest('.bbn-head');
    if (head && el.dataset.track) { ev.preventDefault(); VT.go(`#/track/${encodeURIComponent(el.dataset.track)}`); return; }
    const ask = ev.target.closest('summary .ask');
    const li = ask && ask.closest('li');
    if (!li) return;
    const i = [...li.parentElement.children].indexOf(li);
    const need = (el._vtNeeds || [])[i];
    if (!need) return;
    ev.preventDefault();
    VT.go(`#/track/${encodeURIComponent(need.track)}`);
  });
  function reviewRender(r) {
    loadNeedsYou();
    read('review');
    const data = feeds.review.data;
    const preset = presetOf(r);
    const pill = (k, l) => `<button class="pill${preset === k ? ' on' : ''}" data-act="rupreset" data-id="${k}" aria-pressed="${preset === k}">${l}</button>`;
    const tracks = data ? new Set(data.needs.map((n) => n.track)).size : 0;
    const notes = (VT.tracks ? VT.tracks() : []).length;
    let h = `<div class="page ru-page" data-testid="vt-review" data-mode="boxes"><div class="crumb"><a href="#/">Home</a> / Review</div><h1>Review</h1>`
      + `<p class="sub" data-testid="vt-review-freshness">${data ? `${esc(plural(data.needs.length, 'ask'))} waiting on you across ${esc(plural(tracks, 'box', 'boxes'))} · each box's own Needs-you, as its page shows it` : 'Reading the boxes…'}</p>`
      + `<div class="bar ru-presets">${pill('track', 'By track')}${pill('all', 'All')}</div>`;
    if (needsYou.failed) return `${h}<p class="pg-note">The box's Needs-you could not load (${esc(needsYou.failed)}).</p></div>`;
    h += VT.keep.slot('ru:review', { mode: 'host', cls: 'ru-slot', testid: 'vt-rollup-review-slot' });
    if (notes) h += `<p class="pg-note" data-testid="vt-review-notes"><a href="#/review?notes=1">Your note tracks' review</a> (${esc(plural(notes, 'note track'))})</p>`;
    return `${h}</div>`;
  }
  function reviewAfter(main, r) {
    const data = feeds.review.data;
    if (!data || !needsYou.ready || !VT.keep) return;
    drawReview(data, presetOf(r));
    VT.keep.mount('ru:review', reviewHost, { mode: 'host' });
  }

  // ------------------------------------------------------------------ Feedback: the box's own Feedback views, over every box
  /** The viewer's feedback.base as a box has it, plus a Track column and a By track view (PEP 0025 §4). */
  function feedbackBase() {
    const doc = kit.core.parseBase(kit.feedback);
    delete doc.data;   // the rows are handed over; the box's own file names its own feedback.json
    doc.properties = Object.assign({}, doc.properties, { track: { displayName: 'Track' }, description: { displayName: 'Note' },
      observed: { displayName: 'Observed' }, desired: { displayName: 'Desired' }, why: { displayName: 'Why' } });
    const record = { sections: [{ name: 'Note', properties: ['description'] }, { name: 'Feedback', properties: ['observed', 'desired', 'why'] },
      { name: 'Where', properties: ['track', 'path', 'date', 'from', 'polarity', 'spec'] }] };
    doc.views = (doc.views || []).map((v) => {
      const order = (v.order || []).slice();
      const at = order.indexOf('title');
      if (!order.includes('track')) order.splice(at >= 0 ? at + 1 : order.length, 0, 'track');
      return Object.assign({}, v, { order, record: v.record || record });
    });
    const first = doc.views[0] || { order: ['date', 'title', 'track'] };
    doc.views.push({ type: 'table', name: 'By track', order: first.order, groupBy: { property: 'track' }, sort: first.sort, record });
    doc.open = Object.assign({ mode: 'side' }, doc.open || {});
    return doc;
  }
  function feedbackEl() {
    const doc = feedbackBase();
    return views('vt-rollup-feedback', doc, kit.core.stringifyBase ? kit.core.stringifyBase(doc) : kit.feedback);
  }
  const form = { open: false, track: null, words: '', polarity: 'negative', busy: false };
  const choices = () => VT.boxes.homeTracks().map((t) => ({ id: t.id, title: t.title }));
  function formHtml() {
    if (!(VT.B && VT.B.can('edit'))) return '';
    if (!form.open) {
      return `<div class="ru-fbbar"><button class="btn" data-act="rufbopen" data-testid="vt-rollup-fb-open">${VT.ui.icon({ name: 'plus' })}<span>Add feedback</span></button>`
        + '<span class="faint">one note in the box you pick, in its own feedback/</span></div>';
    }
    const list = choices();
    if (!form.track || !list.some((c) => c.id === form.track)) form.track = list.length ? list[0].id : null;
    return `<div class="ru-fbform" data-testid="vt-rollup-fb-form" role="group" aria-label="Add feedback">`
      + `<label class="fl">Track <select data-testid="vt-rollup-fb-track" aria-label="The track to file it under">${list.map((c) => `<option value="${esc(c.id)}"${c.id === form.track ? ' selected' : ''}>${esc(c.title)}</option>`).join('')}</select></label>`
      + `<label class="fl">Kind <select data-testid="vt-rollup-fb-polarity" aria-label="Good or bad">${[['negative', 'To change'], ['positive', 'Good']].map(([v, l]) => `<option value="${v}"${form.polarity === v ? ' selected' : ''}>${l}</option>`).join('')}</select></label>`
      + `<textarea data-testid="vt-rollup-fb-words" rows="3" aria-label="What you saw" placeholder="What you saw, as you would say it (its first line is the note's title)">${esc(form.words)}</textarea>`
      + `<div class="ru-fbfoot"><span class="faint">Writes one file in that box's feedback/: nothing else, no commit · Ctrl+Enter</span><span class="spacer"></span>`
      + `<button class="btn" data-act="rufbcancel">Cancel</button><button class="btn primary" data-act="rufbadd" data-testid="vt-rollup-fb-add"${form.busy ? ' disabled' : ''}>Add</button></div></div>`;
  }
  // the form's fields live in `form`, so the 10 s re-render redraws what was picked and typed
  document.addEventListener('input', (ev) => {
    const t = ev.target && ev.target.dataset ? ev.target.dataset.testid : null;
    if (t === 'vt-rollup-fb-words') form.words = ev.target.value;
    else if (t === 'vt-rollup-fb-track') form.track = ev.target.value;
    else if (t === 'vt-rollup-fb-polarity') form.polarity = ev.target.value;
  }, true);
  document.addEventListener('change', (ev) => {
    const t = ev.target && ev.target.dataset ? ev.target.dataset.testid : null;
    if (t === 'vt-rollup-fb-track') form.track = ev.target.value;
    else if (t === 'vt-rollup-fb-polarity') form.polarity = ev.target.value;
  }, true);
  document.addEventListener('keydown', (ev) => {
    if (ev.key === 'Enter' && (ev.ctrlKey || ev.metaKey) && ev.target && ev.target.dataset && ev.target.dataset.testid === 'vt-rollup-fb-words') {
      ev.preventDefault();
      VT.actions.rufbadd();
    }
  }, true);
  function feedbackRender() {
    loadKit();
    read('feedback');
    const data = feeds.feedback.data;
    const notes = VT.doc && VT.doc.issues && (VT.doc.issues.items || []).length;
    let h = `<div class="page wide ru-page iss-page" data-testid="vt-issues" data-mode="boxes"><div class="crumb"><a href="#/">Home</a></div>`
      + `<div class="home-tabs" role="tablist" aria-label="Home"><a role="tab" aria-selected="false" class="home-tab" href="#/" data-testid="vt-home-tab-tracks">Tracks</a><h1 role="tab" aria-selected="true" data-testid="vt-home-tab-feedback">Feedback</h1></div>`
      + `<p class="sub" data-testid="vt-rollup-fb-sub">${data ? `${esc(plural(data.rows.length, 'note'))} across ${esc(plural(new Set(data.rows.map((x) => x.track_id)).size, 'box', 'boxes'))} · each box's own feedback/, as its Feedback tab shows it` : 'Reading the boxes…'}</p>`
      + formHtml();
    if (kit.failed) return `${h}<p class="pg-note" data-testid="vt-rollup-kit-error">The views could not load (${esc(kit.failed)}).</p></div>`;
    h += VT.keep.slot('ru:feedback', { mode: 'host', cls: 'ru-slot', testid: 'vt-rollup-feedback-slot' });
    if (notes) h += `<p class="pg-note" data-testid="vt-feedback-notes"><a href="#/feedback?notes=1">Feedback in your spaces</a> (${esc(plural(notes, 'note'))})</p>`;
    return `${h}</div>`;
  }
  function feedbackAfter() {
    const data = feeds.feedback.data;
    if (!data || !kit.ready || !VT.keep) return;
    sheet('feedback', feedbackEl, { id: 'vt-rollup-feedback', title: 'Feedback', titleProperty: 'title', rows: data.rows }, 'ru:feedback');
  }

  Object.assign(VT.actions, {
    /** Review's By track / All: in the address (?view=all), so Back and a reload keep it. */
    rupreset(el) {
      const r = VT.route, q = Object.assign({}, r.query);
      if (el.dataset.id === 'all') q.view = 'all'; else delete q.view;
      const qs = new URLSearchParams(q).toString();
      try { history.replaceState(null, '', `#/review${qs ? '?' + qs : ''}`); } catch (e) { /* file:// */ }
      VT.route = VT.parseRoute();
    },
    rufbopen() { form.open = true; R.focusWords = true; },
    rufbcancel() { form.open = false; form.words = ''; },
    /** POST act/boxfeedback: one new note in the chosen box's feedback/, as `vt box-feedback <track> <words>` writes it. */
    rufbadd() {
      const sel = document.querySelector('[data-testid="vt-rollup-fb-track"]');
      const area = document.querySelector('[data-testid="vt-rollup-fb-words"]');
      const pol = document.querySelector('[data-testid="vt-rollup-fb-polarity"]');
      if (sel) form.track = sel.value;
      if (area) form.words = area.value;
      if (pol) form.polarity = pol.value;
      if (!form.words.trim()) { VT.toast('Say what you saw: the feedback is empty'); return false; }
      if (form.busy) return false;
      form.busy = true;
      const body = { track: form.track, observed: form.words, polarity: form.polarity };
      VT.B.act('boxfeedback', body).then((a) => {
        form.busy = false;
        if (!a.ok) { VT.toast(`Not filed: ${(a.body && a.body.error) || 'HTTP ' + a.status}`); return; }
        form.open = false; form.words = '';
        VT.toast(a.body.said || 'Filed');
        read('feedback', true);
      }).catch((err) => { form.busy = false; VT.toast(`Not filed: ${err && err.message ? err.message : err}`); });
      return true;
    },
  });
  if (window.MutationObserver) {
    new MutationObserver(() => {
      if (!R.focusWords) return;
      const area = document.querySelector('[data-testid="vt-rollup-fb-words"]');
      if (area) { R.focusWords = false; area.focus(); }
    }).observe(document.getElementById('vt-home'), { childList: true, subtree: true });
  }

  // ------------------------------------------------------------------ the three pages, in box mode; as they were otherwise
  function wrap(name, mine) {
    const was = VT.pages[name] || {};
    VT.page(name, Object.assign({}, was, {
      title(r) { return mine.on(r) ? mine.title : was.title ? was.title(r) : mine.title; },
      render(r) { return mine.on(r) ? mine.render(r) : was.render(r); },
      after(main, r) { if (mine.on(r)) mine.after(main, r); else if (was.after) was.after(main, r); },
      enter(r) { if (!mine.on(r) && was.enter) was.enter(r); },
      key(ev, r) { return mine.on(r) ? false : was.key ? was.key(ev, r) : false; },
      popover(pop, r) { return mine.on(r) ? '' : was.popover ? was.popover(pop, r) : ''; },
    }));
  }
  wrap('home', { on: () => boxMode(), title: 'Tracks', render: homeRender, after: homeAfter });
  wrap('review', { on: (r) => boxMode() && !notesWanted(r), title: 'Review', render: reviewRender, after: reviewAfter });
  wrap('issues', { on: (r) => boxMode() && !notesWanted(r), title: 'Feedback', render: feedbackRender, after: feedbackAfter });
})();
