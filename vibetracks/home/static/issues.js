/* Vibe Tracks · the issue tracker (docs/peps/0016, 2026-10-28; on PEP 0013's seam).

   Zach, 2026-10-28: "Issue Tracker is maybe the more general term: a bug, a failure, a customer etc. Issues are like
   feedback from reality." and "Bugs are actually like little presents! I want to make them first class." The framing is
   kaizen: issues accumulate and are improved slowly, so the page leads with how many are solved.

   #/issues: every issue state.json carries (vt state's `issues`: the producers' vt-issue/1 and vt-bug/1 lines, and the
   ones vt state filed itself for a stale producer), as ONE list with switchable views, the way Notion and Linear do it
   (Zach: "the board I think is a nice view but remember that is just one of such views you could also see it as a table
   type thing"): data-ui's own view tabs over Table and Board (static/issues.base), one stock <data-views> over one
   dataset, vt-dataui-issues/1, built here from the bundle:

     id, issue, title, kind, track (its title), track_id, proof (Unguarded | Red | Green · watching | Closed |
     Regressed), proof_state, proof_why, work (Ready | Claimed | In progress | In review | Done), work_state, work_why,
     holder (the one agent on it, by name), lease (epoch, renewed, expires), spec (spec item ids), tests (each test's
     result on main), reported, last_seen, occurrences, severity, source, notes, solved; and since PEP 0018 (the page is
     labelled Feedback, #/feedback, and #/issues still opens it): polarity (+ | −; absent is −), observed, desired.

   DISPLAY ONLY (P6): every state, why and count is vt state's; nothing here decides one. A row opens data-ui's side
   peek (docked beside the list, resizable, its width remembered: data-ui CONTRACT §11, §13) with the issue's proof,
   spec items and tests, its work and holder. Nothing moves an issue: the board has no drag, both states are computed.
   The last view picked is remembered per viewer (localStorage, a convenience). */
(function (root) {
  'use strict';
  const VT = (root.VT = root.VT || {});
  const I = (VT.issues = VT.issues || {});
  const PROOF = { unguarded: 'Unguarded', red: 'Red', green: 'Green · watching', closed: 'Closed', regressed: 'Regressed' };
  const WORK = { ready: 'Ready', claimed: 'Claimed', in_progress: 'In progress', in_review: 'In review', done: 'Done' };
  const KIND = { bug: 'Bug', failure: 'Failure', regression: 'Regression', stale: 'Stale', customer: 'Customer', feedback: 'Feedback' };
  const RESULT = { pass: 'passes', fail: 'fails', not_run: 'not run' };
  // PEP 0018: which way it cuts, as the glyph the track's Feedback tab shows; absent is negative for every kind
  const POLARITY = { positive: '+', negative: '−' };
  // WHY colour only on red and regressed (amber on unguarded): the calm-UI rule, amber and red for warnings and errors
  // only; data-ui's slot 8 is its red, 4 its amber, 0 muted (CONTRACT §4)
  const PROOF_COLORS = { Unguarded: 4, Red: 8, 'Green · watching': 0, Closed: 0, Regressed: 8 };
  const muted = (labels) => Object.fromEntries(Object.values(labels).map((v) => [v, 0]));
  const hhmm = (t) => (typeof t === 'string' && t.length >= 16 ? t.slice(11, 16) : t);

  /** The lease in words: "epoch 2 · renewed 17:40 · expires 18:10 (UTC)", or null when no one holds it. */
  function leaseText(lease) {
    if (!lease) return null;
    return `epoch ${lease.epoch} · acquired ${hhmm(lease.acquired)} · renewed ${hhmm(lease.renewed)} · expires ${hhmm(lease.expires)} UTC`;
  }

  /** vt-dataui-issues/1 from state.json (pure; also runs under node for tests/test_issues.py). */
  function issuesDataset(doc) {
    const block = (doc && doc.issues) || { items: [] };
    const titles = new Map(((doc && doc.tracks) || []).map((t) => [t.id, t.title || t.id]));
    const rows = (block.items || []).map((x) => ({
      id: `${x.track}/${x.id}`,
      issue: x.id,
      title: x.title,
      kind: KIND[x.kind] || x.kind,
      track: titles.get(x.track) || x.track,
      track_id: x.track,
      proof: PROOF[x.proof.state] || x.proof.state,
      proof_state: x.proof.state,
      proof_why: x.proof.why,
      work: WORK[x.work.state] || x.work.state,
      work_state: x.work.state,
      work_why: x.work.why,
      holder: x.work.holder ? x.work.holder.name : null,
      lease: leaseText(x.work.lease),
      spec: (x.spec || []).map((s) => s.id),
      tests: (x.tests || []).map((t) => `${t.title || t.id} ${RESULT[t.result] || t.result}${t.sha ? ` at ${t.sha}` : ''}`),
      reported: x.reported,
      last_seen: x.last_seen || null,
      occurrences: typeof x.occurrences === 'number' ? x.occurrences : null,
      severity: x.severity || null,
      source: x.source || null,
      notes: (x.proof.notes || []).join(' · ') || null,
      solved: x.proof.state === 'closed',
      polarity: POLARITY[x.polarity === 'positive' ? 'positive' : 'negative'],
      observed: typeof x.observed === 'string' ? x.observed : null,
      desired: typeof x.desired === 'string' ? x.desired : null,
    }));
    return {
      id: 'vt-issues',
      title: 'Issues',
      titleProperty: 'title',
      properties: {
        issue: { type: 'text', displayName: 'Id' },
        title: { type: 'text', displayName: 'Issue' },
        kind: { type: 'text', displayName: 'Kind', colors: muted(KIND) },
        track: { type: 'text', displayName: 'Track' },
        track_id: { type: 'text', displayName: 'Track id', hidden: true },
        proof: { type: 'text', displayName: 'Proof', colors: PROOF_COLORS },
        proof_state: { type: 'text', displayName: 'Proof state', hidden: true },
        proof_why: { type: 'text', displayName: 'Why' },
        work: { type: 'text', displayName: 'Work', colors: muted(WORK) },
        work_state: { type: 'text', displayName: 'Work state', hidden: true },
        work_why: { type: 'text', displayName: 'Why' },
        holder: { type: 'text', displayName: 'Holder' },
        lease: { type: 'text', displayName: 'Lease' },
        spec: { type: 'list', displayName: 'Spec items' },
        tests: { type: 'list', displayName: 'Tests on main' },
        reported: { type: 'date', displayName: 'Reported' },
        last_seen: { type: 'date', displayName: 'Last seen' },
        occurrences: { type: 'number', displayName: 'Occurrences' },
        severity: { type: 'text', displayName: 'Severity' },
        source: { type: 'text', displayName: 'Source' },
        notes: { type: 'text', displayName: 'Notes' },
        solved: { type: 'boolean', displayName: 'Solved', hidden: true },
        polarity: { type: 'text', displayName: '±', colors: { '+': 0, '−': 8 } },
        observed: { type: 'text', displayName: 'Observed' },
        desired: { type: 'text', displayName: 'Desired' },
      },
      rows,
    };
  }
  I.dataset = issuesDataset;
  I.PROOF = PROOF;
  I.WORK = WORK;
  if (typeof module !== 'undefined' && module.exports) module.exports = { issuesDataset, PROOF, WORK, KIND };
  if (typeof document === 'undefined') return;

  // ================================================================== the page (a browser only)
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  // WHY settable: the page reaches data-ui through vt serve's /vendor mount, a story through Storybook's static dirs
  const KIT = () => window.VT_KIT_BASE || new URL('vendor/data-ui/', document.baseURI).href;
  const BASE = () => window.VT_ISSUES_BASE || new URL('static/issues.base', document.baseURI).href;
  const SLOT = 'issues:list';
  const VIEWS = ['Table', 'Board'];
  const STORE = 'vt-issues';
  const P = { view: 'Table' };
  try { Object.assign(P, JSON.parse(localStorage.getItem(STORE) || '{}') || {}); } catch (e) { /* private window */ }
  if (!VIEWS.includes(P.view)) P.view = 'Table';
  const savePrefs = () => { try { localStorage.setItem(STORE, JSON.stringify(P)); } catch (e) { /* this page only */ } };
  I.prefs = P;

  const kit = { promise: null, core: null, base: null, text: null, failed: null, ready: false };
  function load() {
    if (kit.promise) return kit.promise;
    if (!document.querySelector('link[data-dui-css]')) {
      const link = document.createElement('link');
      link.rel = 'stylesheet'; link.href = `${KIT()}data-ui.css`; link.dataset.duiCss = '';
      document.head.appendChild(link);
    }
    kit.promise = Promise.all([
      import(/* @vite-ignore */ `${KIT()}data-ui.js`),
      fetch(BASE(), { cache: 'no-cache' }).then((r) => { if (!r.ok) throw new Error(`issues.base: HTTP ${r.status}`); return r.text(); }),
    ]).then(([core, text]) => {
      kit.core = core; kit.text = text; kit.base = core.parseBase(text); kit.ready = true;
      if (VT.render) VT.render();
    }).catch((err) => {
      kit.failed = err && err.message ? err.message : String(err);
      if (VT.render) VT.render();
    });
    return kit.promise;
  }
  I.load = load;
  I.ready = () => kit.ready;
  I.failed = () => kit.failed;

  const part = { el: null, fed: null, data: null };
  /** The list's <data-views>, made once and kept (VT.keep): the page re-renders whole every 10 s, and a view's open
   *  peek, scroll and the viewer's filters must survive it. Fed a new dataset only when state.json's issues changed. */
  function mount(tries = 0) {
    if (!kit.ready || !VT.keep) return;
    if (!document.querySelector(`[data-keep-slot="${CSS.escape(SLOT)}"]`)) {
      // WHY a few frames: a host may render the page before it attaches it (a story's root); the slot then appears
      if (tries < 30 && VT.route && VT.route.name === 'issues') requestAnimationFrame(() => mount(tries + 1));
      return;
    }
    if (!part.el) {
      const el = document.createElement('data-views');
      el.id = 'vt-issues-views';
      // data-ui's own view tabs (the vendored pin's widget header: Table | Board), its search, sort, filter and
      // properties; no-url because the page's hash is Vibe Tracks' router
      el.setAttribute('no-url', '');
      el.setAttribute('frame', 'flush');
      el.setAttribute('view', P.view);
      el.className = 'vt-issues-views';
      el.dataset.testid = 'vt-issues-views';
      el.baseText = kit.text;
      el.base = kit.base;
      el.addEventListener('data-views-change', (ev) => {
        const name = ev.detail && ev.detail.name;
        if (VIEWS.includes(name) && name !== P.view) { P.view = name; savePrefs(); }
      });
      part.el = el;
    }
    const block = VT.doc && VT.doc.issues;
    if (part.fed !== block) { part.data = issuesDataset(VT.doc); part.el.data = part.data; part.fed = block; }
    const host = VT.keep.mount(SLOT, part.el, { mode: 'slot' });
    host.dataset.testid = 'vt-issues-host';
  }
  /** Forgets the kept list (a host that mounts the page many times in one window, like a story, starts clean). */
  I.reset = () => {
    if (part.el && part.el.parentNode) part.el.parentNode.removeChild(part.el);
    part.el = null; part.fed = null; part.data = null;
  };
  I.element = () => part.el;
  I.data = () => part.data;

  /** The page's head: how many are solved (the kaizen count), then what stands open, every number vt state's. */
  VT.ui.issuesHead = ({ counts = null } = {}) => {
    if (!counts || !counts.total) return '';
    const c = counts, w = c.work || {}, p = c.proof || {};
    const bits = [
      p.regressed ? `${p.regressed} regressed` : '', p.red ? `${p.red} red` : '', p.unguarded ? `${p.unguarded} unguarded` : '',
      p.green ? `${p.green} watching` : '',
      w.in_progress ? `${w.in_progress} in progress` : '', w.claimed ? `${w.claimed} claimed` : '', w.in_review ? `${w.in_review} in review` : '',
    ].filter(Boolean);
    return `<p class="iss-solved" data-testid="vt-issues-solved" data-solved="${c.solved}" data-total="${c.total}"><b>${c.solved} of ${c.total} solved</b>`
      + `<span class="faint"> · ${c.open} open${bits.length ? ` · ${esc(bits.join(' · '))}` : ''}</span></p>`;
  };

  VT.page('issues', {
    title: () => 'Feedback',
    render() {
      const block = VT.doc && VT.doc.issues;
      let h = `<div class="page wide iss-page" data-testid="vt-issues"><div class="crumb"><a href="#/">Home</a> / Feedback</div><h1>Feedback</h1>`;
      if (!block || !(block.items || []).length) {
        return `${h}<p class="sub" data-testid="vt-issues-empty">No feedback yet. Write some on a track's Feedback tab; a producer files an issue in its <code>issues.jsonl</code> (vt-issue/1), and vt state files one by itself when a producer stops keeping its declared pace.</p></div>`;
      }
      h += VT.ui.issuesHead({ counts: block.counts });
      h += `<p class="sub" data-testid="vt-issues-sub">Yours, and from reality, every state computed: the proof from main's counted runs of each issue's test, the work from one agent's lease, renewed only by its observed activity. ${esc(VT.B && VT.B.freshness ? VT.B.freshness() : '')}</p>`;
      load();
      if (kit.failed) {
        return `${h}<p class="pg-note" data-testid="vt-issues-kit-error">The views could not load (${esc(kit.failed)}).</p></div>`;
      }
      h += VT.keep ? VT.keep.slot(SLOT, { mode: 'slot', cls: 'iss-slot', testid: 'vt-issues-slot' }) : '';
      return `${h}</div>`;
    },
    after() { mount(); },
  });
})(typeof window !== 'undefined' ? window : globalThis);
