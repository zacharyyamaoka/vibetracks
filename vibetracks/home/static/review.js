/* Vibe Tracks home · Review (docs/VIEWS.md, "Review (needs you)"): the Oct 9 V1 default, Inbox -> Zen.

   INBOX (#/review): what waits on you, grouped by project, each project collapsed to ONE line (its tracks that wait,
   each with its own count and oldest age), so the first screen is calm (Zach, Oct 6: "hide the amount of information
   showing at once"). A project line unfolds into one row per decision: the one-line ask leads. What defaults without
   you folds into one optional line. "Start review" (or Enter) runs Zen through everything; a project's "Review" runs
   it through that project; a row starts Zen at that decision. Per-track review is the same view with ?track=.
   ZEN (#/review?zen=1): one decision at a time (Oct 6's pick: media first, "(Recommended)" first): the one-line ask
   leads, the full question opens below it, then the recommendation, the numbered options and what happens if you stay
   silent. Keys: Enter takes the recommendation, 1-9 an option, S or -> skips, <- goes back, Esc returns to the inbox.

   Every need is the track file's (vt-state-track/1 needs[]), in the group vt state gave it; nothing is grouped,
   counted or aged here that vt state did not decide (P6): a project line shows each track's OWN waiting count from
   state.json, never a sum. Answers: where the bundle grants `answer`, a need is answered here (POST act/answer: one
   answer record the loop reads with `vt answers`); an ask of a session that has ended is dismissed (act/ack). Without
   it (an export, online) Review is a read-only list: every decision still copies as Markdown, no answer control is drawn. */
(function () {
  'use strict';
  const VT = window.VT;
  const esc = VT.esc;
  const WAITING = ['blocking', 'no_default', 'waiting'];
  const TAG = { blocking: 'Blocks work', no_default: 'No default', waiting: 'Waiting', defaulted: 'Defaulting · optional' };
  const RANK = { blocking: 0, no_default: 1, waiting: 2, defaulted: 3 };
  const isImage = (ref) => /\.(png|jpe?g|webp|gif|svg)$/i.test(String(ref || ''));
  const isVideo = (ref) => /\.(mp4|webm)$/i.test(String(ref || ''));

  /** The decision as Markdown for the loop's own channel (a chat, a note): always available, even read-only. */
  function markdown(n, trackTitle) {
    const rec = (n.options || []).find((o) => o.recommended);
    const lines = [`**${trackTitle} · ${n.ask}**`, ''];
    if (n.question_md) lines.push(n.question_md, '');
    lines.push(`My answer: ${rec ? rec.label || rec.id : '(write it)'}`);
    return lines.join('\n');
  }
  const defaultText = (d) => (d ? [d.text, d.applies_when ? `(${d.applies_when})` : '', d.applies_at ? `(from ${VT.fmtDate(d.applies_at)})` : ''].filter(Boolean).join(' ') : null);
  /** Options in the order Zen shows them: the recommended one first (Oct 6: "(Recommended)" first), then as written. */
  const ordered = (options) => (options || []).slice().sort((a, b) => (b.recommended ? 1 : 0) - (a.recommended ? 1 : 0));

  // ------------------------------------------------------------------ the parts (VT.ui): props -> HTML
  /**
   * @typedef {Object} ReviewItemProps
   * @property {Object} need        one track file need (vt-state-track/1 needs[]): {target, source, ask, question_md,
   *   group, created, recommendation_md, options[{id, label, recommended}], default{text, applies_when, applies_at}|null,
   *   media[] (bundle refs), answer, session_ended}
   * @property {string} track       the asking track's id (its page is one click away)
   * @property {string} [trackTitle] its title; the id when left out
   * @property {{id: string, title: string}|null} [project] the project (top-level track) it is listed under
   * @property {{i: number, n: number}|null} [position] where this decision sits in the Zen run (list position, 1-based)
   * @property {{kind: 'need'|'ask', need?: string, sid?: string, ask?: string}|null} [answer] the bundle grants
   *   `answer`: the controls that answer it here (one record each); absent otherwise, never greyed
   * @property {string} [openLinks] the asking session's own links (an ask of a live session is answered there)
   * @property {function(string): (string|null)} [refUrl] a media ref -> its URL (VT.B.ref)
   */
  /** One decision, Zen-style: progress, the one-line ask leading, media first, the full question, the recommendation,
   *  the numbered options ("(Recommended)" first) and what happens if you stay silent.
   *  @param {ReviewItemProps} props */
  VT.ui.reviewItem = ({ need, track, trackTitle, project = null, position = null, answer = null, openLinks = '', refUrl = null } = {}) => {
    const n = need || {};
    const title = trackTitle || track;
    const age = n.created ? VT.secondsSince(n.created) : null;
    const media = (n.media || []).map((ref) => {
      const url = refUrl ? refUrl(ref) : null;
      if (!url) return `<span class="unk">${esc(ref)}</span>`;
      if (isImage(ref)) return `<a class="zmedia" href="${esc(url)}" target="_blank" rel="noopener"><img src="${esc(url)}" alt="${esc(n.ask)}" loading="lazy"></a>`;
      if (isVideo(ref)) return `<video class="zmedia" src="${esc(url)}" controls muted playsinline></video>`;
      return `<a class="openag" href="${esc(url)}" target="_blank" rel="noopener">${VT.ui.icon({ name: 'open' })}${esc(String(ref).split('/').pop())}</a>`;
    }).join('');
    const opts = ordered(n.options);
    const def = defaultText(n.default);
    const optionRows = opts.map((o, i) => {
      const label = `${esc(o.label || o.id)}${o.recommended ? ' <span class="zrec">(Recommended)</span>' : ''}`;
      return answer && answer.kind === 'need'
        ? `<button class="zopt${o.recommended ? ' rec' : ''}" data-act="needanswer" data-track="${esc(track)}" data-need="${esc(answer.need)}" data-choice="${o.recommended ? 'recommended' : 'option'}" data-option="${esc(o.id || '')}" data-testid="vt-review-answer"><kbd>${i + 1}</kbd><span>${label}</span></button>`
        : `<div class="zopt ro${o.recommended ? ' rec' : ''}"><kbd>${i + 1}</kbd><span>${label}</span></div>`;
    }).join('');
    let controls = '';
    if (answer && answer.kind === 'need') {
      if (def) controls += `<button class="btn small" data-act="needanswer" data-track="${esc(track)}" data-need="${esc(answer.need)}" data-choice="default" data-testid="vt-review-answer">Take the default</button>`;
      controls += `<button class="btn small" data-act="needanswer" data-track="${esc(track)}" data-need="${esc(answer.need)}" data-choice="other" data-testid="vt-review-answer-other">Answer in words…</button>`;
    } else if (answer && answer.kind === 'ask') {
      controls += `<button class="btn small" data-act="needack" data-track="${esc(track)}" data-sid="${esc(answer.sid)}" data-ask="${esc(answer.ask)}" data-testid="vt-review-dismiss">Dismiss: the session ended</button>`;
    }
    const where = n.source === 'session' ? (n.session_ended ? 'asked by a session that has ended' : 'asked by a live session: answer it there') : n.source === 'core' ? 'raised by vt state' : 'asked by the loop';
    const progress = position && position.n ? `<div class="zprog" data-testid="vt-review-progress" title="decision ${position.i} of ${position.n} in this run"><span style="width:${Math.round((position.i / position.n) * 100)}%"></span></div>` : '';
    return `<article class="ritem zen ${esc(n.group)}" data-testid="vt-review-item" data-item-id="${esc(n.target)}" data-group="${esc(n.group)}" data-project-id="${esc(project ? project.id : '')}">
      ${progress}<div class="rhead">${VT.ui.statusDot({ kind: n.group === 'defaulted' ? 'idle' : 'awaiting' })}<span class="rgroup ${esc(n.group)}">${esc(TAG[n.group] || n.group)}</span>
        ${project && project.id !== track ? `<span class="faint">${esc(project.title)} ›</span>` : ''}<a class="rtrack" href="#/track/${encodeURIComponent(track)}">${esc(title)}</a>
        <span class="spacer"></span>${position ? `<span class="faint num">${position.i} of ${position.n}</span>` : ''}<span class="rage">${age != null ? `asked ${VT.ui.ageBadge({ seconds: age })}` : '<span class="unk">age unknown</span>'}</span></div>
      <h2 class="rtitle" data-testid="vt-review-ask">${esc(n.ask)}</h2>
      ${media ? `<div class="zmedias" data-testid="vt-review-media">${media}</div>` : ''}
      ${n.question_md ? `<div class="zq" data-testid="vt-review-question">${esc(n.question_md)}</div>` : ''}
      ${n.recommendation_md ? `<div class="rrec"><b>Recommended:</b> ${esc(n.recommendation_md)}</div>` : ''}
      ${optionRows ? `<div class="zopts">${optionRows}</div>` : ''}
      <div class="rdef"><b>If you stay silent:</b> ${def ? esc(def) : '<span class="unk">no default: nothing moves until someone answers</span>'}</div>
      <div class="ractions">${controls}${openLinks || ''}<button class="btn small" data-act="copy" data-what="the decision as Markdown" data-text="${esc(markdown(n, title))}">${VT.ui.icon({ name: 'copy' })}Copy as Markdown</button>
        <span class="faint">${answer && answer.kind === 'need' ? (n.answer ? 'Answered here; the loop reads it with vt answers.' : 'An answer here is a record the loop reads with vt answers.') : where}</span></div>
    </article>`;
  };

  /**
   * @typedef {Object} InboxRow   one decision on the inbox: the need, and which track asks
   * @property {Object} need      a track file need
   * @property {{id: string, title: string}} track
   * @typedef {Object} InboxProject
   * @property {{id: string, title: string, rollup?: Object|null}} project the top-level track (its rollup is vt state's)
   * @property {{id: string, title: string, count: number, blocking: number, oldest: string|null}[]} waiting its tracks
   *   that wait on you, each with ITS OWN count from state.json (answer.waiting), never a sum
   * @property {InboxRow[]} rows    its waiting decisions, triage order (vt state's groups)
   * @property {InboxRow[]} optional what defaults without you
   * @typedef {Object} ReviewInboxProps
   * @property {InboxProject[]} projects
   * @property {string[]} [open]   the projects unfolded (?open=)
   */
  /** The inbox: one line per project (its waiting tracks, each with its own count and age), unfolding to one row per
   *  decision; what defaults without you folds into one optional line. @param {ReviewInboxProps} props */
  VT.ui.reviewInbox = ({ projects = [], open = [] } = {}) => {
    if (!projects.length) return '<div class="empty-state" data-testid="vt-review-clear">Nothing waits on you.</div>';
    const unfolded = new Set(open);
    return projects.map((p, pi) => {
      const isOpen = unfolded.has('all') || unfolded.has(p.project.id);
      const chips = p.waiting.map((w) => `<span class="rchip" data-testid="vt-review-chip" data-track-id="${esc(w.id)}" title="${esc(w.title)}: ${esc(w.count)} waiting on you (vt state's count)"><span class="ell">${esc(w.title)}</span><b>${esc(w.count)}</b>${w.blocking ? `<span class="warnword">${esc(w.blocking)} blocking</span>` : ''}${VT.ui.ageBadge({ seconds: VT.secondsSince(w.oldest) })}</span>`).join('');
      const roll = p.project.rollup && p.project.rollup.counts ? p.project.rollup.counts.needs_you : null;
      const head = `<div class="rpline" data-testid="vt-review-project-line">
        <button class="chev ${isOpen ? '' : 'closed'}" data-act="rvfold" data-id="${esc(p.project.id)}" aria-expanded="${isOpen}" aria-label="${isOpen ? 'Fold' : 'Unfold'} ${esc(p.project.title)}">${VT.ui.icon({ name: 'chev' })}</button>
        <a class="rpname" href="#/project/${encodeURIComponent(p.project.id)}"><span class="pico sm" style="background:var(--ink-3)">${esc((p.project.title || '?')[0].toUpperCase())}</span><span class="ell">${esc(p.project.title)}</span></a>
        <span class="rpsum faint">${roll != null ? `${esc(roll)} track${roll === 1 ? '' : 's'} need you` : p.waiting.length ? '' : 'optional only'}</span>
        <span class="rchips">${chips}</span>
        ${p.rows.length ? `<button class="btn small" data-act="rvzen" data-project="${esc(p.project.id)}" data-testid="vt-review-project-zen" title="One decision at a time, this project only">Review ${VT.ui.icon({ name: 'caret' })}</button>` : ''}</div>`;
      const row = (x, i) => `<button class="rrow" data-act="rvzen" data-project="${esc(p.project.id)}" data-at="${i}" data-testid="vt-review-row" data-item-id="${esc(x.need.target)}" data-group="${esc(x.need.group)}">
          ${VT.ui.statusDot({ kind: x.need.group === 'defaulted' ? 'idle' : 'awaiting' })}<span class="rgroup ${esc(x.need.group)}">${esc(TAG[x.need.group] || x.need.group)}</span>
          <span class="rask ell">${esc(x.need.ask)}</span><span class="rtk ell faint">${esc(x.track.title)}</span>
          <span class="rage">${x.need.created ? VT.ui.ageBadge({ seconds: VT.secondsSince(x.need.created) }) : '<span class="unk">age unknown</span>'}</span></button>`;
      const body = isOpen ? `<div class="rrows">${p.rows.map(row).join('')}
          ${p.optional.length ? `<details class="ropt" data-testid="vt-review-optional"><summary>${p.optional.length} defaulting without you · optional</summary>${p.optional.map((x, i) => row(x, p.rows.length + i)).join('')}</details>` : ''}</div>` : '';
      return `<section class="rproject${isOpen ? ' open' : ''}" data-testid="vt-review-project" data-project-id="${esc(p.project.id)}" data-open="${isOpen}" style="--i:${pi}">${head}${body}</section>`;
    }).join('');
  };

  // ------------------------------------------------------------------ the page's data: the bundle's needs, grouped
  /** Which act/* verb answers a need here: a producer's need takes an answer; an ask of a session that ended takes an
   *  ack. Null without the `answer` capability: the control is absent. */
  function answerOf(n, track) {
    if (!VT.B.can('answer')) return null;
    const target = String(n.target || '');
    if (n.source === 'producer' && target.startsWith(`need:${track}/`)) return { kind: 'need', need: target.slice(`need:${track}/`.length) };
    const m = /^ask:(.+)#(.+)$/.exec(target);
    if (m && n.session_ended) return { kind: 'ask', sid: m[1], ask: m[2] };
    return null;
  }
  /** The asking session's own Open links (an ask of a live session is answered in it), from the track file. */
  function sessionLinks(n, f) {
    const m = /^ask:(.+)#/.exec(String(n.target || ''));
    if (!m || n.session_ended || !f) return '';
    const s = (f.sessions || []).find((x) => x.sid === m[1]);
    return s ? VT.openLinks(VT.B.session(s), 2) : '';
  }
  /** Every waiting and defaulted need of the tracks shown, grouped under their project (a top-level track), in
   *  triage order: the groups vt state gave, then the oldest ask first. Projects with a blocking need lead. */
  function collect(filter) {
    const tracks = VT.tracks().filter((t) => (filter ? t.id === filter : VT.ACTIVE(t)));
    const entries = tracks.map((t) => ({ t, e: VT.B.track(t.id) }));
    const reading = entries.some((x) => !x.e.data && !x.e.error);
    const byProject = new Map();
    for (const { t, e } of entries) {
      const top = VT.B.ancestors(t.id)[0] || t;
      if (!byProject.has(top.id)) byProject.set(top.id, { project: { id: top.id, title: top.title, rollup: top.rollup }, waiting: [], rows: [], optional: [] });
      const g = byProject.get(top.id);
      const w = t.answer && t.answer.waiting;
      if (w && w.count > 0) g.waiting.push({ id: t.id, title: t.title, count: w.count, blocking: w.blocking || 0, oldest: w.oldest || null });
      for (const n of (e.data && e.data.needs) || []) {
        if (WAITING.includes(n.group)) g.rows.push({ need: n, track: { id: t.id, title: t.title }, file: e.data });
        else if (n.group === 'defaulted') g.optional.push({ need: n, track: { id: t.id, title: t.title }, file: e.data });
      }
    }
    const at = (x) => (x.need.created ? Date.parse(x.need.created) : Infinity);
    const projects = [...byProject.values()].filter((g) => g.rows.length || g.optional.length);
    for (const g of projects) {
      g.rows.sort((a, b) => RANK[a.need.group] - RANK[b.need.group] || at(a) - at(b));
      g.optional.sort((a, b) => at(a) - at(b));
    }
    const lead = (g) => (g.rows.length ? RANK[g.rows[0].need.group] : 9);
    projects.sort((a, b) => lead(a) - lead(b) || (a.rows[0] ? at(a.rows[0]) : Infinity) - (b.rows[0] ? at(b.rows[0]) : Infinity));
    return { projects, reading, failed: entries.filter((x) => x.e.error) };
  }
  /** The Zen run: every waiting decision (or one project's), then what defaults without you, in the inbox's order. */
  function run(projects, projectId) {
    const list = [];
    for (const g of projects) if (!projectId || g.project.id === projectId) list.push(...g.rows.map((x) => Object.assign({ project: g.project }, x)));
    for (const g of projects) if (!projectId || g.project.id === projectId) list.push(...g.optional.map((x) => Object.assign({ project: g.project }, x)));
    return list;
  }
  const routeQs = (q) => { const p = new URLSearchParams(); for (const [k, v] of Object.entries(q)) if (v != null && v !== '') p.set(k, v); const s = p.toString(); return '#/review' + (s ? '?' + s : ''); };

  function zen(r, data) {
    const q = r.query;
    const list = run(data.projects, q.project || null);
    const back = routeQs({ track: q.track, open: q.project || q.open });
    if (!list.length) return `<div class="zwrap"><a class="zback" href="${back}">${VT.ui.icon({ name: 'back' })}Inbox</a><div class="empty-state" data-testid="vt-review-clear">You're clear: nothing waits on you here.</div></div>`;
    const i = Math.max(0, Math.min(list.length - 1, parseInt(q.i || '0', 10) || 0));
    const x = list[i];
    return `<div class="zwrap" data-testid="vt-review-zen" data-at="${i}" data-of="${list.length}">
      <div class="zbar"><a class="zback" href="${back}" data-testid="vt-review-back">${VT.ui.icon({ name: 'back' })}Inbox</a><span class="spacer"></span>
        <button class="btn small ghost" data-act="rvstep" data-to="${i - 1}" ${i ? '' : 'disabled'} aria-label="Previous decision">←</button>
        <button class="btn small ghost" data-act="rvstep" data-to="${i + 1}" data-testid="vt-review-skip" ${i < list.length - 1 ? '' : 'disabled'}>Skip <kbd>S</kbd></button></div>
      ${VT.ui.reviewItem({ need: x.need, track: x.track.id, trackTitle: x.track.title, project: x.project, position: { i: i + 1, n: list.length },
        answer: answerOf(x.need, x.track.id), openLinks: sessionLinks(x.need, x.file), refUrl: VT.B.ref })}
      <p class="pg-note" data-testid="vt-review-freshness">${esc(VT.B.freshness())}</p>
      <p class="pg-note">${VT.B.can('answer') ? 'Enter takes the recommendation · 1–9 an option · S or → skips · ← back · Esc the inbox.' : 'Read-only: this page cannot answer (an export, or a page without the answer capability). Copy a decision as Markdown for the loop\'s own channel.'}</p></div>`;
  }

  VT.page('review', {
    title: () => 'Review',
    render(r) {
      const filter = r.query.track || null;
      const ft = filter ? VT.findTrack(filter) : null;
      let h = `<div class="page" data-testid="vt-review" data-mode="${r.query.zen ? 'zen' : 'inbox'}"><div class="crumb"><a href="#/">Home</a> / ${filter ? `<a href="#/review">Review</a> / ${esc(ft ? ft.title : filter)}` : 'Review'}</div>`;
      const data = collect(filter);
      if (data.reading) return h + '<h1>Review</h1><p class="sub">Reading the tracks\' files…</p></div>';
      if (r.query.zen) return h + zen(r, data) + '</div>';
      const any = data.projects.some((g) => g.rows.length);
      h += `<div class="rtop"><h1>Review</h1><span class="spacer"></span>${any ? `<button class="btn primary" data-act="rvzen" data-testid="vt-review-start" title="One decision at a time (Enter)">Start review <kbd>↵</kbd></button>` : ''}</div>
        <p class="sub" data-testid="vt-review-freshness">${esc(VT.B.freshness())}${filter ? ` · one track <a href="#/review">show all</a>` : ''}${VT.B.can('answer') ? '' : ' · read-only'}</p>`;
      // ?track= unfolds its project; ?open= names the projects unfolded ("all" for every one)
      const open = filter ? data.projects.map((g) => g.project.id) : String(r.query.open || '').split(',').filter(Boolean);
      h += VT.ui.reviewInbox({ projects: data.projects, open });
      if (data.failed.length) h += `<div class="foot">Could not read: ${esc(data.failed.map((x) => `${x.t.id} (${x.e.error})`).join(', '))}.</div>`;
      return h + '</div>';
    },
    key(ev, r) {
      if (!r.query.zen) {
        if (ev.key === 'Enter' && !ev.target.closest('a, button')) { VT.actions.rvzen({ dataset: {} }); return true; }
        return false;
      }
      // WHY: Enter on a focused button or link is that control's own click; taking the recommendation too would answer twice
      if (ev.key === 'Enter' && ev.target.closest && ev.target.closest('a, button')) return false;
      const data = collect(r.query.track || null);
      const list = run(data.projects, r.query.project || null);
      const i = Math.max(0, Math.min(list.length - 1, parseInt(r.query.i || '0', 10) || 0));
      const x = list[i];
      if (ev.key === 'Escape') { navigate(routeQs({ track: r.query.track, open: r.query.project })); return false; }
      if (ev.key === 's' || ev.key === 'S' || ev.key === 'ArrowRight') { step(i + 1, list.length); return false; }
      if (ev.key === 'ArrowLeft') { step(i - 1, list.length); return false; }
      if (!x) return false;
      const a = answerOf(x.need, x.track.id);
      if (!a || a.kind !== 'need') return false;
      const opts = ordered(x.need.options);
      const pick = ev.key === 'Enter' ? opts.findIndex((o) => o.recommended) : /^[1-9]$/.test(ev.key) ? +ev.key - 1 : -1;
      if (pick < 0 || !opts[pick]) return false;
      const btn = document.querySelectorAll('[data-testid="vt-review-zen"] .zopt[data-act="needanswer"]')[pick];
      if (btn) VT.actions.needanswer(btn);
      return false;
    },
  });
  /** Between the inbox and Zen: a history entry (Back returns), the route read from it, the page drawn at its top.
   *  WHY pushState and not location.hash: the same page in Storybook, where no hashchange listener routes (lib/home.js). */
  function navigate(hash) {
    try { history.pushState(null, '', hash); } catch (e) { /* file:// */ }
    VT.route = VT.parseRoute();
    VT.pop = null;
    window.scrollTo(0, 0);
    VT.render();
  }
  /** Moves the Zen run to position `to` (clamped): replaceState, so stepping fills no history. */
  function step(to, n) {
    const r = VT.route;
    const i = Math.max(0, Math.min(n - 1, to));
    r.query.i = String(i);
    try { history.replaceState(null, '', routeQs(r.query)); } catch (e) { /* file:// */ }
    VT.render();
  }

  Object.assign(VT.actions, {
    /** Folds or unfolds one project line: the URL keeps which are open, so Back and a refresh keep the inbox as it was. */
    rvfold(el) {
      const r = VT.route, id = el.dataset.id;
      const open = new Set(String(r.query.open || '').split(',').filter(Boolean));
      if (open.has(id) || open.has('all')) { open.delete(id); open.delete('all'); } else open.add(id);
      r.query.open = [...open].join(',');
      try { history.replaceState(null, '', routeQs(r.query)); } catch (e) { /* file:// */ }
    },
    /** Starts Zen: over everything, one project (data-project), at one decision (data-at). */
    rvzen(el) {
      const r = VT.route, d = el.dataset || {};
      navigate(routeQs({ zen: '1', track: r.query.track, project: d.project, i: d.at }));
      return false;
    },
    rvstep(el) {
      const r = VT.route;
      const data = collect(r.query.track || null);
      step(+el.dataset.to, run(data.projects, r.query.project || null).length);
      return false;
    },
    needanswer(el) {
      const body = { track: el.dataset.track, need: el.dataset.need, choice: el.dataset.choice };
      if (el.dataset.option && (body.choice === 'option' || body.choice === 'recommended')) body.option = el.dataset.option;
      if (body.choice === 'other') {
        // the answer is the person's words, sent as typed (truthful: never trimmed); an empty one sends nothing
        const text = window.prompt('Your answer (the loop reads it with vt answers):', '');
        if (text == null || !text.trim()) return false;
        body.text = text;
      }
      el.disabled = true;
      VT.B.act('answer', body).then((a) => VT.toast(a.ok ? 'Answered: the loop reads it with vt answers; the need closes when vt state next reads the record.' : `Not sent: ${(a.body && a.body.error) || 'HTTP ' + a.status}`))
        .catch((err) => VT.toast(`Not sent: ${err && err.message ? err.message : err}`)).finally(() => VT.refresh && VT.refresh());
      return false;
    },
    needack(el) {
      el.disabled = true;
      VT.B.act('ack', { track: el.dataset.track, of: { kind: 'ask', sid: el.dataset.sid, ask: el.dataset.ask } })
        .then((a) => VT.toast(a.ok ? 'Dismissed.' : `Not sent: ${(a.body && a.body.error) || 'HTTP ' + a.status}`))
        .catch((err) => VT.toast(`Not sent: ${err && err.message ? err.message : err}`)).finally(() => VT.refresh && VT.refresh());
      return false;
    },
  });
})();
