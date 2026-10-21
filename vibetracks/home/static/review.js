/* Vibe Tracks home · Review (B2; the bundle, PEP 0011 §2.2) — a PLACEHOLDER pending the views lane (docs/VIEWS.md,
   "Review"). It does the minimum: every need in the tracks' files (tracks/<id>.json needs[], each with the group vt
   state gave it: blocking -> no default -> waiting on you -> defaulted, optional), grouped by project, each with its age
   and what happens if you stay silent. Nothing is grouped or counted here that vt state did not decide (P6).
   Answers: where the bundle grants `answer`, a need is answered here (POST act/answer: one answer record; the loop
   reads it with `vt answers`), and an ask of an ended session is dismissed (act/ack). Without it (an export), every
   decision still copies as Markdown, and no answer control is drawn. */
(function () {
  'use strict';
  const VT = window.VT;
  const esc = VT.esc;
  const GROUPS = [['blocking', 'Blocking now'], ['no_default', 'Waiting for you · no default'], ['waiting', 'Waiting for you'],
    ['defaulting', 'Defaulting without you · optional']];
  // vt state's need groups (PEP 0011 §2.2) as Review's: done and answered are not waiting on anyone
  const FROM_STATE = { blocking: 'blocking', no_default: 'no_default', waiting: 'waiting', defaulted: 'defaulting' };
  const GROUP = Object.fromEntries(GROUPS);
  const RANK = Object.fromEntries(GROUPS.map(([k], i) => [k, i]));
  const CHANNEL = { chat_paste: 'paste into the loop\'s chat session', note_paste: 'paste into the loop\'s note', none: 'no answer channel recorded' };

  function itemAge(item) {
    const c = item.created && item.created.ts, u = item.updated && item.updated.ts;
    if (c) return { s: VT.secondsSince(c), label: 'asked' };
    if (u) return { s: VT.secondsSince(u), label: 'updated' };
    return { s: null, label: 'no recorded time' };
  }
  function markdown(item, trackTitle) {
    const rec = (item.options || []).find((o) => o.recommended);
    const lines = [`**${trackTitle} · ${item.local_id || item.id}: ${item.title}**`, ''];
    if (item.ask && item.ask !== item.title) lines.push(item.ask, '');
    lines.push(`My answer: ${rec ? rec.label + (rec.detail_md ? ' — ' + rec.detail_md : '') : '(write it)'}`);
    return lines.join('\n');
  }
  /**
   * @typedef {Object} ReviewItemProps
   * @property {{id: string, local_id?: string, group: 'blocking'|'no_default'|'waiting'|'defaulting', title: string,
   *   ask?: string, options?: {label: string, recommended?: boolean, detail_md?: string}[], default?: {text_md?: string}|null,
   *   blocks?: {id?: string, label?: string}[], created?: {ts: string}|null, updated?: {ts: string}|null}} item
   *   one needs.tracks[].items[]
   * @property {string} track                 the asking track's id (its page is one click away)
   * @property {string} [trackTitle]          its title; the id when left out
   * @property {'chat_paste'|'note_paste'|'none'} [channel] answer_channel.kind: where the copied answer goes
   * @property {{id: string}|null} [project]  the project it is listed under
   * @property {{kind: 'need'|'ask', need?: string, sid?: string, ask?: string, answered?: boolean}|null} [answer] where the
   *   bundle grants `answer`: the controls that answer it here (one record each); absent otherwise, never greyed
   */
  /** A decision a loop waits on: how urgent, which track asks, how long ago, the recommendation and what happens if you
   *  stay silent. "Copy as Markdown" always works; answering here only where the bundle grants it.
   *  @param {ReviewItemProps} props */
  VT.ui = VT.ui || {};
  VT.ui.reviewItem = ({ item, track, trackTitle, channel = 'none', project = null, answer = null } = {}) => {
    const age = itemAge(item);
    const options = item.options || [];
    const rec = options.find((o) => o.recommended);
    const def = item.default || {};
    const blocks = (item.blocks || []).map((b) => b.label || b.id).filter(Boolean);
    const title = trackTitle || track;
    return `<div class="ritem ${esc(item.group)}" data-testid="vt-review-item" data-item-id="${esc(item.id)}" data-group="${esc(item.group)}" data-project-id="${esc(project ? project.id : '')}">
      <div class="rhead">${VT.ui.statusDot({ kind: item.group === 'defaulting' ? 'idle' : 'awaiting' })}<span class="rgroup ${esc(item.group)}">${esc(GROUP[item.group] || item.group)}</span>
        <a class="rtrack" href="#/track/${encodeURIComponent(track)}">${esc(title)}</a>
        <span class="spacer"></span><span class="rage" title="${esc(age.label)}">${age.s != null ? `${esc(age.label)} ${VT.ui.ageBadge({ seconds: age.s })}` : '<span class="unk">age unknown</span>'}</span></div>
      <div class="rtitle">${esc(item.title)}</div>
      ${blocks.length ? `<div class="rmeta">Blocks ${esc(blocks.join(', '))}</div>` : ''}
      ${rec ? `<div class="rrec"><b>Recommended:</b> ${esc(rec.label)}${rec.detail_md ? ` <span class="grey">— ${esc(rec.detail_md)}</span>` : ''}</div>` : ''}
      <div class="rdef"><b>If you stay silent:</b> ${esc((def.text_md || 'no default recorded').slice(0, 280))}</div>
      <div class="ractions">${answer ? answerButtons(answer, track, options, def) : ''}<button class="btn small" data-act="copy" data-what="the decision as Markdown (${esc(CHANNEL[channel] || channel)})" data-text="${esc(markdown(item, title))}">${VT.ui.icon({ name: 'copy' })}Copy as Markdown</button>
        <span class="faint">${answer ? (answer.answered ? 'Answered here; the loop reads it with vt answers.' : 'An answer here is a record the loop reads with vt answers.') : `Nothing is sent from here: ${esc(CHANNEL[channel] || channel)}.`}</span></div>
    </div>`;
  };
  /** The answer controls: the recommended option, the default, any other option (each one act/answer), or, for an ask
   *  of a session that has ended, Dismiss (act/ack). */
  function answerButtons(a, track, options, def) {
    const base = `data-track="${esc(track)}"${a.need ? ` data-need="${esc(a.need)}"` : ''}${a.sid ? ` data-sid="${esc(a.sid)}" data-ask="${esc(a.ask)}"` : ''}`;
    if (a.kind === 'ask') return `<button class="btn small" data-act="needack" ${base} data-testid="vt-review-dismiss">Dismiss</button>`;
    const rec = options.find((o) => o.recommended);
    const out = [];
    if (rec) out.push(`<button class="btn small primary" data-act="needanswer" ${base} data-choice="recommended" data-testid="vt-review-answer">Answer: ${esc(rec.label)}</button>`);
    if (def && def.text_md) out.push(`<button class="btn small" data-act="needanswer" ${base} data-choice="default" data-testid="vt-review-answer">Take the default</button>`);
    for (const o of options) if (!o.recommended && o.id) out.push(`<button class="btn small" data-act="needanswer" ${base} data-choice="option" data-option="${esc(o.id)}" data-testid="vt-review-answer">${esc(o.label || o.id)}</button>`);
    out.push(`<button class="btn small" data-act="needanswer" ${base} data-choice="other" data-testid="vt-review-answer-other">Answer in words…</button>`);
    return out.join('');
  }

  /** A need of a track file (vt-state-track/1 needs[]) as the part's item: renamed fields, the group vt state gave it. */
  function itemOf(n) {
    const target = String(n.target || '');
    const def = n.default ? { text_md: [n.default.text, n.default.applies_when ? `(${n.default.applies_when})` : '', n.default.applies_at ? `(from ${VT.fmtDate(n.default.applies_at)})` : ''].filter(Boolean).join(' ') } : null;
    return {
      id: target, local_id: target.includes('/') ? target.slice(target.lastIndexOf('/') + 1) : target, group: FROM_STATE[n.group],
      title: n.ask, ask: n.question_md || null, options: (n.options || []).map((o) => ({ id: o.id, label: o.label || o.id, recommended: !!o.recommended, detail_md: null })),
      default: def, blocks: [], created: n.created ? { ts: n.created } : null, updated: null, source: n.source, session_ended: !!n.session_ended,
      recommendation: n.recommendation_md || null, answered: !!n.answer,
    };
  }
  /** Which act/* verb answers a need here: a producer's need takes an answer; an ask of a session that ended takes an ack. */
  function answerOf(n, track) {
    if (!VT.B.can('answer')) return null;
    const target = String(n.target || '');
    if (n.source === 'producer' && target.startsWith(`need:${track}/`)) return { kind: 'need', need: target.slice(`need:${track}/`.length), answered: !!n.answer };
    const m = /^ask:(.+)#(.+)$/.exec(target);
    if (m && n.session_ended) return { kind: 'ask', sid: m[1], ask: m[2] };
    return null;
  }

  VT.page('review', {
    title: () => 'Review',
    render(r) {
      const filter = r.query.track || null;
      let h = `<div class="page" data-testid="vt-review"><div class="crumb"><a href="#/">Home</a> / Review${filter ? ` / ${esc((VT.findTrack(filter) || {}).title || filter)}` : ''}</div>
        <h1>Review</h1><div class="placeholder" data-testid="vt-review-placeholder">Placeholder pending the views lane: this is every need the bundle carries, as vt state grouped it.</div>`;
      // every track's file holds its needs (a defaulted one too, which no waiting count names); a filter reads one track
      const tracks = VT.tracks().filter((t) => (filter ? t.id === filter : true));
      const entries = tracks.map((t) => ({ t, e: VT.B.track(t.id) }));
      if (entries.some((x) => !x.e.data && !x.e.error)) return h + '<p class="sub">Reading the tracks\' files…</p></div>';
      const items = [];
      for (const { t, e } of entries) {
        for (const n of (e.data && e.data.needs) || []) {
          const it = itemOf(n);
          if (RANK[it.group] != null) items.push({ it, t, answer: answerOf(n, t.id) });
        }
      }
      const failed = entries.filter((x) => x.e.error);
      h += `<p class="sub">${esc(VT.B.freshness())}${filter ? ` · filtered to one track <a href="#/review">show all</a>` : ''}</p>`;
      const byProject = new Map();
      for (const x of items) {
        const p = VT.projectOf(x.t);
        const key = p ? p.id : '';
        if (!byProject.has(key)) byProject.set(key, { p, list: [] });
        byProject.get(key).list.push(x);
      }
      if (!items.length) h += '<div class="empty-state">Nothing waits on you.</div>';
      const order = [...byProject.values()].sort((a, b) => Math.min(...a.list.map((x) => RANK[x.it.group])) - Math.min(...b.list.map((x) => RANK[x.it.group])));
      for (const { p, list } of order) {
        list.sort((a, b) => RANK[a.it.group] - RANK[b.it.group] || (itemAge(b.it).s || 0) - (itemAge(a.it).s || 0));
        h += `<section class="rproject" data-testid="vt-review-project" data-project-id="${esc(p ? p.id : '')}"><h2>${p ? `<span class="pico sm" style="background:var(--ink-3)">${esc((p.name || '?')[0].toUpperCase())}</span><a href="#/project/${encodeURIComponent(p.id)}">${esc(p.name)}</a>` : 'No project'}</h2>`;
        h += list.map((x) => VT.ui.reviewItem({ item: x.it, track: x.t.id, trackTitle: x.t.title, channel: 'none', project: p, answer: x.answer })).join('') + '</section>';
      }
      if (failed.length) h += `<div class="foot">Could not read: ${esc(failed.map((x) => `${x.t.id} (${x.e.error})`).join(', '))}.</div>`;
      return h + '</div>';
    },
  });

  Object.assign(VT.actions, {
    needanswer(el) {
      const body = { track: el.dataset.track, need: el.dataset.need, choice: el.dataset.choice };
      if (el.dataset.option) body.option = el.dataset.option;
      if (body.choice === 'other') {
        // the answer is the person's words, sent as typed (truthful: never trimmed); an empty one sends nothing
        const text = window.prompt('Your answer (the loop reads it with vt answers):', '');
        if (text == null || !text.trim()) return false;
        body.text = text;
      }
      el.disabled = true;
      VT.B.act('answer', body).then((a) => VT.toast(a.ok ? 'Answered: the loop reads it with vt answers; the need closes when vt state next reads the record.' : `Not sent: ${(a.body && a.body.error) || 'HTTP ' + a.status}`))
        .catch((err) => VT.toast(`Not sent: ${err && err.message ? err.message : err}`)).finally(() => VT.refresh());
      return false;
    },
    needack(el) {
      el.disabled = true;
      VT.B.act('ack', { track: el.dataset.track, of: { kind: 'ask', sid: el.dataset.sid, ask: el.dataset.ask } })
        .then((a) => VT.toast(a.ok ? 'Dismissed.' : `Not sent: ${(a.body && a.body.error) || 'HTTP ' + a.status}`))
        .catch((err) => VT.toast(`Not sent: ${err && err.message ? err.message : err}`)).finally(() => VT.refresh());
      return false;
    },
  });
})();
