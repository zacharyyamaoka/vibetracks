/* The stock landing's first two blocks (viewer/CONTRACT.md §30): the hero (block A) and the result cards (block B).

   Zach, 2026-11-28: "most the landing pages are really lame and boring. the landing page should explain at a glance in a
   very easy to understand way exactly what's going on inside." Both blocks are filled from the box's own `site/nav.json`
   (`landing.hero`, `landing.progress_metrics`, `landing.results`) and the fold's rows (`iterations[].landing_metrics`).
   A block with no data draws nothing, so a box that authors none of it keeps the landing it had.

   Everything up to mountLandingBlocks() is pure (no DOM, no fetch: the Node tests import it). A clip is a file inside the
   box's site, named relative to nav.json and turned into a URL only by mediaUrl() (src/scenes/scene.js, §14's rule). */

import { mediaUrl } from '../scenes/scene.js';

export const TONES = ['ok', 'warn', 'bad'];
/** A met target this close to its limit (a tenth of the target) is drawn as a thin margin, not as comfortably met. */
export const NEAR = 0.1;

const VIDEO = /\.(webm|mp4|ogv|mov)$/i;
const IMAGE = /\.(png|jpg|jpeg|webp)$/i;
const isObj = (o) => o !== null && typeof o === 'object' && !Array.isArray(o);
// WHY no trim, no case change, no added full stop: authored text is shown as written (truthful rendering). A string that
// is only white space counts as not given.
const text = (s) => (typeof s === 'string' && s.trim() !== '' ? s : null);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

/** A clip as nav.json names it → what to draw. `base` is nav.json's URL (the site's root). A path mediaUrl() refuses, or
    one of the wrong kind, is never loaded: it is listed in `refused`, and the page says so instead of drawing nothing. */
export function clipOf(clip, base) {
  if (!isObj(clip)) return null;
  const out = { video: null, poster: null, caption: text(clip.caption), refused: [] };
  for (const [key, kind] of [['video', VIDEO], ['poster', IMAGE]]) {
    if (clip[key] === undefined || clip[key] === null || clip[key] === '') continue;
    const src = String(clip[key]);
    try {
      if (!kind.test(src)) throw new Error('wrong kind');
      out[key] = mediaUrl(src, base);
    } catch {
      out.refused.push(src);
    }
  }
  return out.video || out.poster || out.caption || out.refused.length ? out : null;
}

/** Block A. `landing.hero` → {headline, text, status, clip}, or null when the box authored none of it. */
export function heroBlock(landing, base) {
  const hero = landing?.hero;
  if (!isObj(hero)) return null;
  const status = isObj(hero.status) && text(hero.status.text)
    ? { tone: TONES.includes(hero.status.tone) ? hero.status.tone : null, text: hero.status.text, note: text(hero.status.note) }
    : null;
  const out = { headline: text(hero.headline), text: text(hero.text), status, clip: clipOf(hero.clip, base) };
  return out.headline || out.text || out.status || out.clip ? out : null;
}

// WHY (Zach, 2026-11-11): an angle he reads is in degrees, never rad or mrad; the ledger stays SI, so convert here, at
// the display edge.
const TO_DEGREES = { rad: 180 / Math.PI, mrad: 0.18 / Math.PI };
const DEGREES = new Set(['deg', 'degree', 'degrees', '°']);
/** 3 significant digits, as the Ticker rounds, without the padding zeros (0.1, not 0.100); integers whole. */
const num = (v) => {
  if (!Number.isFinite(v)) return '—';
  if (Number.isInteger(v) || Math.abs(v) >= 100) return Math.round(v).toLocaleString('en-CA');
  const short = String(+v.toPrecision(3));
  return short.includes('e') ? v.toPrecision(3) : short;
};
/** A reading as shown: {number, unit, text}. Radians become degrees; every other unit is the box's, as written. */
export function shown(value, unit) {
  const k = Object.hasOwn(TO_DEGREES, unit) ? TO_DEGREES[unit] : 1;
  const u = k !== 1 || DEGREES.has(unit) ? '°' : (text(unit) || '');
  const number = num(value * k);
  return { number, unit: u, text: u === '°' ? `${number}°` : u ? `${number} ${u}` : number };
}

const times = (k) => `${k >= 10 ? Math.round(k) : String(+k.toFixed(1))}×`;
const percent = (p) => (p < 1 ? 'under 1 %' : `${Math.round(p)} %`);

/** The bar toward the target, direction-aware. `fill` (0..1) is how far the reading is toward the target's tick at the
    bar's right end: for `lower`, how much of the allowed amount is used; for `higher`, how much of the target is reached.
    `tone`: ok (met with room), warn (met, but within NEAR of the target), bad (target missed).
    null when there is no target, or a ratio would mean nothing (a target ≤ 0, a negative reading). */
export function barOf(value, target, direction) {
  if (!Number.isFinite(value) || !Number.isFinite(target) || target <= 0 || value < 0) return null;
  const lower = direction !== 'higher';
  const met = lower ? value <= target : value >= target;
  const gap = Math.abs(value - target) / target;
  const tone = !met ? 'bad' : gap <= NEAR ? 'warn' : 'ok';
  let margin;
  if (value === target) margin = 'at the target';
  else if (lower && met) margin = value === 0 || target / value >= 2 ? (value === 0 ? 'inside the target' : `${times(target / value)} inside the target`) : `${percent(gap * 100)} inside the target`;
  else if (lower) margin = value / target >= 2 ? `${times(value / target)} over the target` : `${percent(gap * 100)} over the target`;
  else if (met) margin = value / target >= 2 ? `${times(value / target)} past the target` : `${percent(gap * 100)} past the target`;
  else margin = `${percent(gap * 100)} short of the target`;
  return { fill: Math.max(0, Math.min(1, value / target)), met, tone, margin };
}

/** Block B. One card per declared reading that an admissible ranked iteration has measured: its best value (by the
    reading's own direction), who holds it, the bar toward `target`. No measured value: no card. `card: false` on an entry
    keeps it in the Track drop-down only. */
export function resultCards(state, declared, base) {
  const rows = Array.isArray(state?.iterations) ? state.iterations : [];
  const seen = new Set();
  const cards = [];
  for (const metric of Array.isArray(declared) ? declared : []) {
    if (!isObj(metric) || !text(metric.id) || typeof metric.label !== 'string' || !['lower', 'higher'].includes(metric.direction)) continue;
    if (metric.card === false || seen.has(metric.id)) continue;
    seen.add(metric.id);
    let best = null;
    for (const row of rows) {
      const value = row?.landing_metrics?.[metric.id];
      // WHY admissible only: a solution that fails a gate is not a result, however good its number looks
      if (row?.admissible !== true || !Number.isFinite(value)) continue;
      if (!best || (metric.direction === 'lower' ? value < best.value : value > best.value)) best = { value, row };
    }
    if (!best) continue;
    const target = Number.isFinite(metric.target) ? metric.target : null;
    const sign = metric.direction === 'lower' ? '≤' : '≥';
    cards.push({
      id: metric.id, title: text(metric.short) || metric.label, label: text(metric.short) ? metric.label : null,
      value: best.value, raw: `${best.value}${text(metric.unit) ? ` ${metric.unit}` : ''}`,
      display: shown(best.value, metric.unit), direction: metric.direction,
      target: target === null ? null : `target ${sign} ${shown(target, metric.unit).text}`,
      bar: target === null ? null : barOf(best.value, target, metric.direction),
      solution: { id: best.row.id, name: text(best.row.name) || String(best.row.id) },
      note: text(metric.note), clip: clipOf(metric.clip, base),
    });
  }
  return cards;
}

/** `landing.results` → the block's heading and its one explaining line. */
export function resultsHeading(landing) {
  const r = isObj(landing?.results) ? landing.results : {};
  return { title: text(r.title) || 'Results', text: text(r.text) };
}

// ── drawing ──────────────────────────────────────────────────────────────────────────────────────────────────────────
/** A clip's markup. The only `src` / `poster` values are the URLs clipOf() got from mediaUrl(). */
export function clipHtml(clip, cls = 'lb-clip') {
  if (!clip) return '';
  const media = clip.video
    ? `<video src="${esc(clip.video)}"${clip.poster ? ` poster="${esc(clip.poster)}"` : ''} autoplay muted loop playsinline preload="metadata"${clip.caption ? ` aria-label="${esc(clip.caption)}"` : ''}></video>`
    : clip.poster ? `<img src="${esc(clip.poster)}" alt="${esc(clip.caption || '')}" loading="lazy">` : '';
  const refused = clip.refused.map((src) => `<p class="lb-refused" role="note">Clip not shown: <code>${esc(src)}</code> is not a video or picture file inside this site.</p>`).join('');
  return `<figure class="${cls}">${media}${refused}${clip.caption ? `<figcaption>${esc(clip.caption)}</figcaption>` : ''}</figure>`;
}

export function statusHtml(status) {
  if (!status) return '';
  return `<p class="lb-status"${status.tone ? ` data-tone="${status.tone}"` : ''} role="status"><span class="lb-dot" aria-hidden="true"></span>`
    + `<span><b>${esc(status.text)}</b>${status.note ? ` ${esc(status.note)}` : ''}</span></p>`;
}

const PILL = { warn: 'thin margin', bad: 'target missed' };

/** The result cards' markup. `solutionHref(id)` → where a winning solution's name links. */
export function cardsHtml(cards, solutionHref = () => null) {
  return cards.map((c) => {
    const tone = c.bar ? c.bar.tone : 'ok';
    const href = solutionHref(c.solution.id);
    const who = href ? `<a href="${esc(href)}">${esc(c.solution.name)}</a>` : esc(c.solution.name);
    // WHY the pill only on warn / bad: amber and red are for problems; a result met with room stays quiet
    const pill = c.bar && PILL[tone] ? ` <span class="lb-pill" data-tone="${tone}">${PILL[tone]}</span>` : '';
    const bar = c.bar
      ? `<div class="lb-meter" data-tone="${tone}" role="img" aria-label="${esc(`${c.display.text}, ${c.target}: ${c.bar.margin}`)}"><i style="width:${(c.bar.fill * 100).toFixed(1)}%"></i><u></u></div>`
        + `<div class="lb-row"><span>${esc(c.bar.margin)}</span><span>${esc(c.target)}</span></div>`
      : (c.target ? `<div class="lb-row"><span></span><span>${esc(c.target)}</span></div>` : '');
    return `<article class="lb-card" data-metric="${esc(c.id)}" data-tone="${tone}">${clipHtml(c.clip, 'lb-clip lb-card-clip')}<div class="lb-body">`
      + `<h3>${esc(c.title)}${pill}</h3>`
      + (c.label ? `<p class="lb-sub">${esc(c.label)}</p>` : '')
      // the number is rounded to 3 significant digits; the reading as the ledger has it is one hover away
      + `<p class="lb-num" title="${esc(c.raw)}">${esc(c.display.number)}<small>${c.display.unit === '°' ? '°' : c.display.unit ? ` ${esc(c.display.unit)}` : ''}</small></p>`
      + bar
      + `<p class="lb-who">Best so far: ${who}</p>`
      + (c.note ? `<p class="lb-note">${esc(c.note)}</p>` : '')
      + '</div></article>';
  }).join('');
}

/** The blocks' styles, on the landing's own tokens. Phone first: every grid falls to one column, long words wrap. */
export const STYLES = `
.hero.lb-has-clip { display: grid; grid-template-columns: minmax(0, 1.05fr) minmax(0, 1fr); gap: 24px; align-items: center; }
.hero .hero-copy { min-width: 0; }
.hero.lb-authored h1, .hero.lb-authored .goal, .lb-card h3, .lb-card p, .lb-clip figcaption, .lb-status { overflow-wrap: anywhere; }
.hero.lb-authored h1 { font-size: clamp(30px, 4.2vw, 46px); }
.lb-clip { margin: 0; min-width: 0; }
.lb-clip video, .lb-clip img { display: block; width: 100%; height: auto; border-radius: 12px; border: 1px solid var(--bb-border, #e4e4e7); background: #fff; box-sizing: border-box; }
.lb-clip figcaption { margin-top: 6px; color: var(--bb-muted, #71717a); font-size: 12.5px; }
.lb-refused { margin: 0; padding: 10px 12px; border: 1px dashed var(--bb-border, #e4e4e7); border-radius: 10px; color: var(--bb-muted, #71717a); font-size: 12.5px; }
.lb-status { display: flex; gap: 10px; align-items: baseline; margin: 14px 0 16px; padding: 10px 14px; border-radius: 10px; font-size: 15px;
  border: 1px solid var(--bb-border, #e4e4e7); --lb-tone: var(--bb-muted, #71717a); }
.lb-status[data-tone], .lb-pill[data-tone], .lb-meter[data-tone] { --lb-tone: var(--lb-ok); }
.lb-status[data-tone="warn"], .lb-pill[data-tone="warn"], .lb-meter[data-tone="warn"] { --lb-tone: var(--lb-warn); }
.lb-status[data-tone="bad"], .lb-pill[data-tone="bad"], .lb-meter[data-tone="bad"] { --lb-tone: var(--lb-bad); }
.lb-status[data-tone] { border-color: color-mix(in srgb, var(--lb-tone) 45%, transparent); background: color-mix(in srgb, var(--lb-tone) 10%, transparent); }
.lb-dot { flex: none; width: 10px; height: 10px; border-radius: 50%; background: var(--lb-tone); transform: translateY(-1px); }
#results { --lb-ok: #16a34a; --lb-warn: #d97706; --lb-bad: #dc2626; margin-bottom: 30px; }
.hero { --lb-ok: #16a34a; --lb-warn: #d97706; --lb-bad: #dc2626; }
.lb-cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 260px), 1fr)); gap: 14px; }
.lb-card { min-width: 0; border: 1px solid var(--bb-border, #e4e4e7); border-radius: 12px; overflow: hidden; }
.lb-card-clip video, .lb-card-clip img { aspect-ratio: 16 / 10; object-fit: cover; border: 0; border-radius: 0; border-bottom: 1px solid var(--bb-border, #e4e4e7); }
.lb-card-clip figcaption, .lb-card-clip .lb-refused { margin: 8px 14px 0; }
.lb-body { padding: 12px 14px 14px; }
.lb-card h3 { margin: 0; font-size: 15px; line-height: 1.35; }
.lb-card p { margin: 0; }
.lb-sub, .lb-who, .lb-note, .lb-row { color: var(--bb-muted, #71717a); font-size: 12.5px; }
.lb-num { font-size: 30px; font-weight: 700; letter-spacing: -0.01em; line-height: 1.25; margin-top: 4px !important; font-variant-numeric: tabular-nums; }
.lb-num small { font-size: 20px; font-weight: 500; color: var(--bb-muted, #71717a); }
.lb-meter { position: relative; height: 8px; margin: 8px 0 4px; border-radius: 4px; background: color-mix(in srgb, var(--bb-fg, #18181b) 12%, transparent); }
.lb-meter i { position: absolute; left: 0; top: 0; bottom: 0; min-width: 3px; border-radius: 4px; background: var(--lb-tone); }
.lb-meter u { position: absolute; right: 0; top: -3px; bottom: -3px; width: 2px; background: var(--bb-fg, #18181b); }
.lb-row { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 2px 12px; }
.lb-who { margin-top: 8px !important; }
.lb-note { margin-top: 2px !important; }
.lb-pill { display: inline-block; margin-inline-start: 4px; padding: 1px 9px; border-radius: 999px; font-size: 12px; font-weight: 500; vertical-align: 1px; white-space: nowrap;
  color: var(--lb-tone); border: 1px solid color-mix(in srgb, var(--lb-tone) 45%, transparent); background: color-mix(in srgb, var(--lb-tone) 10%, transparent); }
@media (prefers-color-scheme: dark) { #results, .hero { --lb-ok: #4cc38a; --lb-warn: #e6a23c; --lb-bad: #f2766b; } }
@media (max-width: 820px) { .hero.lb-has-clip { grid-template-columns: minmax(0, 1fr); } }
`;

/** Fill the landing (template/site/index.html) from nav.json and the state. Without `landing.hero` the goal section is
    left exactly as the page drew it; without a measured reading the results block stays hidden. */
export function mountLandingBlocks(doc, state, nav, navUrl) {
  const landing = isObj(nav?.landing) ? nav.landing : {};
  const hero = heroBlock(landing, navUrl);
  const cards = resultCards(state, landing.progress_metrics, navUrl);
  if (!hero && !cards.length) return { hero: null, cards };
  if (!doc.getElementById('landing-blocks-style')) {
    const style = doc.createElement('style');
    style.id = 'landing-blocks-style';
    style.textContent = STYLES;
    doc.head.append(style);
  }
  const goal = doc.getElementById('goal');
  if (hero && goal) {
    goal.classList.add('lb-authored');
    if (hero.headline) goal.querySelector('h1').textContent = hero.headline;
    if (hero.text) {
      // the box's plain-words line replaces the remit sentence, so the line under it (which names status.json) goes too
      goal.querySelector('#remit').textContent = hero.text;
      const from = goal.querySelector('#remit-from');
      if (from) from.hidden = true;
    }
    if (hero.status) goal.querySelector('.cta')?.insertAdjacentHTML('beforebegin', statusHtml(hero.status));
    if (hero.clip) {
      goal.classList.add('lb-has-clip');
      goal.insertAdjacentHTML('beforeend', clipHtml(hero.clip, 'lb-clip lb-hero-clip'));
    }
  }
  const results = doc.getElementById('results');
  if (cards.length && results) {
    const heading = resultsHeading(landing);
    results.querySelector('h2').textContent = heading.title;
    const lede = results.querySelector('[data-results-text]');
    if (heading.text) { lede.textContent = heading.text; lede.hidden = false; }
    const solution = (id) => `dashboard/#solution=${encodeURIComponent(id)}`;
    results.querySelector('.lb-cards').innerHTML = cardsHtml(cards, solution);
    results.hidden = false;
  }
  // WHY: a visitor who asked for less motion gets the poster and a play button, never a clip that starts by itself
  if (doc.defaultView?.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
    for (const video of doc.querySelectorAll('.lb-clip video')) { video.removeAttribute('autoplay'); video.controls = true; video.pause?.(); }
  }
  return { hero, cards };
}
