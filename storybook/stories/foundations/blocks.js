// Live pieces for the Foundations pages. Every value on those pages is READ from the home's loaded CSS (computed
// custom properties and computed styles of real classes), never typed here, so a page cannot drift from tokens.css,
// viz.css, home.css or pages.css. The swatches use Storybook's stock ColorPalette / ColorItem and the type ramp its
// stock Typeset; the tables are plain HTML in the home's own tokens.
import React from 'react';
import { ColorPalette, ColorItem, Typeset } from '@storybook/addon-docs/blocks';

const h = React.createElement;

/** Re-renders when the theme changes: the Theme toolbar (html[data-theme]) or, on System, the OS. */
export function useTheme() {
  const [, bump] = React.useState(0);
  React.useEffect(() => {
    const again = () => bump((n) => n + 1);
    const mo = new MutationObserver(again);
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
    const mq = matchMedia('(prefers-color-scheme: dark)');
    mq.addEventListener('change', again);
    return () => { mo.disconnect(); mq.removeEventListener('change', again); };
  }, []);
  return document.documentElement.dataset.theme || 'system';
}

/** Every custom property the loaded stylesheets declare on :root (tokens.css, viz.css, home.css), in source order. */
export function declaredTokens() {
  const names = [];
  const walk = (rules) => {
    for (const r of rules) {
      if (r.cssRules && !r.selectorText) walk(r.cssRules);                  // @media, @supports
      else if (r.selectorText && /^:root\b/.test(r.selectorText.trim()) && r.style) {
        for (let i = 0; i < r.style.length; i++) if (r.style[i].startsWith('--') && !names.includes(r.style[i])) names.push(r.style[i]);
      }
    }
  };
  for (const sheet of document.styleSheets) { try { walk(sheet.cssRules); } catch (e) { /* a cross-origin sheet */ } }
  return names;
}

/** A token's computed value now, and pinned light and dark. WHY flip and restore in one task: the attribute change
 *  and both reads happen before the browser paints, so the page never shows the other theme. */
export function readTokens(names) {
  const html = document.documentElement;
  const had = html.hasAttribute('data-theme'), was = html.getAttribute('data-theme');
  const now = getComputedStyle(html);
  const out = Object.fromEntries(names.map((n) => [n, { now: now.getPropertyValue(n).trim() }]));
  for (const theme of ['light', 'dark']) {
    html.setAttribute('data-theme', theme);
    const cs = getComputedStyle(html);
    for (const n of names) out[n][theme] = cs.getPropertyValue(n).trim();
  }
  if (had) html.setAttribute('data-theme', was); else html.removeAttribute('data-theme');
  return out;
}
const isColor = (v) => !!v && !/^-?[\d.]+(px|%|em|rem|s|ms)?$/.test(v) && CSS.supports('color', v);

/** The roles a colour token plays, in reading order. A colour token not listed here lands in "Other", so a new token
 *  in tokens.css shows up on the page the day it is added. */
export const ROLES = [
  ['Surfaces', 'What everything sits on: the page, cards and popovers, the sidebar.', { '--page': 'Page background', '--surface': 'Cards, popovers, the component stage', '--side': 'The sidebar' }],
  ['Ink', 'Text, from primary to muted. Muted ink is for labels a reader can skip, never for a value.', { '--ink': 'Primary text and values', '--ink-2': 'Secondary text, captions', '--ink-3': 'Muted labels, the "unknown" words' }],
  ['Lines and states', 'Hairlines and the fills for hover and selection, as Claude Desktop draws them.', { '--line': 'Hairlines and card rings', '--alpha-1': 'Lightest overlay', '--alpha-2': 'Border, selected:hover', '--alpha-3': 'Strong border, ring on the north star', '--hover': 'Row hover', '--selected': 'Selected row', '--side-hover': 'Sidebar row hover (= selected)' }],
  ['Accent and status', 'Colour only for exceptions: blue is new or ready, amber waits on you, red is an error, green is on track.', { '--accent': 'The "ready" dot, focus rings, today', '--accent-ink': 'Accent text and links', '--warn': 'The "awaiting" dot', '--warn-ink': '"Needs you" words, the error glyph', '--danger': 'Error fills', '--danger-ink': 'Error words, "Off track"', '--success-ink': '"On track" and "measured" words' }],
  ['Data viz · sequential', 'The five map classes, low to high (dark mode has its own steps, low values recede), and No data, which is never the lowest blue.', { '--viz-seq-1': 'Class 1 (lowest)', '--viz-seq-2': 'Class 2', '--viz-seq-3': 'Class 3', '--viz-seq-4': 'Class 4', '--viz-seq-5': 'Class 5 (highest)', '--viz-nodata': 'No data', '--viz-edge': 'The 1 px gap between regions' }],
  ['Data viz · status', 'Site and point status on maps.', { '--viz-good': 'OK', '--viz-warn': 'Warning', '--viz-bad': 'Failing', '--viz-idle': 'Idle' }],
  ['Aliases for the Stable / Preview chip', 'Names the shared switcher chip reads, pointed at the tokens above (docs/peps/0004); never values of their own.', { '--background': '= --surface', '--foreground': '= --ink', '--border': '= --line', '--muted-foreground': '= --ink-2', '--secondary': '= --alpha-1', '--secondary-foreground': '= --ink', '--destructive': '= --danger' }],
];

/** Foundations › Color: every colour token, grouped by role, with its live value now and in each theme. */
export function ColorTokens() {
  const theme = useTheme();
  const names = declaredTokens();
  const vals = readTokens(names);
  const colors = names.filter((n) => isColor(vals[n].light) || isColor(vals[n].dark));
  const placed = new Set(ROLES.flatMap(([, , m]) => Object.keys(m)));
  const roles = ROLES.concat([['Other', 'Colour tokens no role above names yet.', Object.fromEntries(colors.filter((n) => !placed.has(n)).map((n) => [n, '']))]]);
  return h('div', { 'data-testid': 'vt-color-tokens', 'data-count': colors.length, 'data-theme-seen': theme },
    roles.filter(([, , m]) => Object.keys(m).some((n) => colors.includes(n))).map(([role, about, members]) => h(React.Fragment, { key: role },
      h('h3', null, role), h('p', null, about),
      h(ColorPalette, null, Object.entries(members).filter(([n]) => colors.includes(n)).map(([n, what]) => h(ColorItem, {
        key: n, title: n, subtitle: `${what}${what ? ' · ' : ''}light ${vals[n].light} · dark ${vals[n].dark}`,
        colors: { Now: `var(${n})`, Light: vals[n].light, Dark: vals[n].dark },
      }))))));
}

/** Every token the stylesheets declare on :root, colour or not: name, value now, light, dark. */
export function TokenIndex() {
  useTheme();
  const names = declaredTokens();
  const vals = readTokens(names);
  return h('table', { className: 'vt-tokens', 'data-testid': 'vt-token-index' },
    h('thead', null, h('tr', null, ['Token', 'Now', 'Light', 'Dark'].map((t) => h('th', { key: t }, t)))),
    h('tbody', null, names.map((n) => h('tr', { key: n, 'data-token': n },
      h('td', null, h('code', null, n)),
      ...['now', 'light', 'dark'].map((k) => h('td', { key: k, className: 'v' },
        isColor(vals[n][k]) ? h('span', { className: 'vt-sw', style: { background: k === 'now' ? `var(${n})` : vals[n][k], width: 14, height: 14, marginRight: 8, borderRadius: 3 } }) : null, vals[n][k]))))));
}

/** The type ramp's tokens through the stock Typeset block (sizes read from --fs-*). */
export function TokenTypeset() {
  useTheme();
  const v = readTokens(['--fs-caption', '--fs-footnote', '--fs-body', '--font']);
  return h(Typeset, { fontFamily: v['--font'].now, fontSizes: [v['--fs-caption'].now, v['--fs-footnote'].now, v['--fs-body'].now], fontWeight: 400,
    sampleText: 'Rungs green or done · 19 of 62 · not measured yet' });
}

/** Specimens rendered with the home's real classes; size, weight and line height measured from the browser. */
export const TYPE = [
  ['Page title', 'h1', '', 'Grasp wave four'],
  ['Number, large', 'div', 'pg-kv', '41.8'],
  ['Headline value', 'div', 'pg-big', 'Hospital pilot'],
  ['Section heading', 'h2', '', 'Soft KPIs'],
  ['Body', 'p', '', 'The loop says rung P3 is claimed, not proven.'],
  ['Secondary', 'p', 'sub', 'Every dimension side by side, so a trade-off shows.'],
  ['Footnote', 'span', 'unk', 'not measured yet'],
  ['Caption', 'span', 'kp-tag', 'north star'],
  ['Mono', 'pre', 'pg-pre', 'SOUND WITH FIXES: two minor findings.'],
];
export function TypeSpecimens() {
  useTheme();
  const refs = React.useRef([]);
  const [m, setM] = React.useState([]);
  React.useLayoutEffect(() => {
    setM(refs.current.map((el) => {
      if (!el) return '';
      const cs = getComputedStyle(el);
      return `${cs.fontSize} / ${cs.lineHeight} · ${cs.fontWeight}${cs.fontStyle === 'italic' ? ' italic' : ''} · ${cs.fontFamily.split(',')[0].replace(/"/g, '')}`;
    }));
  }, []);
  return h('div', { 'data-testid': 'vt-type-specimens' },
    TYPE.map(([name, tag, cls, text], i) => h('div', { className: 'vt-ts', key: name },
      h('div', null, h('div', null, name), h('div', { className: 'meta' }, `${tag}${cls ? '.' + cls.split(' ').join('.') : ''}`), h('div', { className: 'meta' }, m[i] || '')),
      h('div', { style: { minWidth: 0 } }, h(tag, { className: cls, ref: (el) => { refs.current[i] = el; }, style: { margin: 0 } }, text)))));
}

/** Spacing and geometry tokens as bars, measured live. */
export const SPACE = [
  ['--row-h', 'Sidebar and list row height (Claude\'s default density)'], ['--row-stack-gap', 'Gap between stacked rows (row + gap = 28 px pitch)'],
  ['--row-px', 'Row inner padding'], ['--row-gap', 'Gap inside a row'], ['--row-pad-end', 'Row padding at the end'],
  ['--side-inset', 'Sidebar inset'], ['--leading-slot', 'The status slot in front of a row\'s text'], ['--label-inset', 'Group header inset'],
  ['--icon', 'Icon box'], ['--group-pt', 'Space above a sidebar group'], ['--foot-btn-h', 'Sidebar footer button'], ['--ind', 'One level of indent in the ledger'],
  ['--side-w', 'Sidebar width (the viewer drags 220–480)'],
];
export function SpacingScale() {
  useTheme();
  const v = readTokens(SPACE.map(([n]) => n));
  return h('table', { className: 'vt-tokens', 'data-testid': 'vt-spacing' },
    h('thead', null, h('tr', null, ['Token', 'Value', '', 'Used for'].map((t, i) => h('th', { key: i }, t)))),
    h('tbody', null, SPACE.map(([n, what]) => h('tr', { key: n },
      h('td', null, h('code', null, n)), h('td', { className: 'v' }, v[n].now),
      h('td', { style: { width: '40%' } }, h('span', { className: 'vt-bar', style: { width: `min(100%, var(${n}))` } })),
      h('td', { className: 'why' }, what)))));
}

/** Corner radii as the real parts draw them, measured from live elements. */
export const RADII = [
  ['Token --radius', 'div', '', { borderRadius: 'var(--radius)' }],
  ['Inline code, kbd', 'kbd', '', null],
  ['Placeholder, pre', 'div', 'placeholder', null],
  ['Card (KPI tile, map)', 'div', 'kp-tile', null],
  ['Pill (tag, chip)', 'span', 'kp-tag', null],
];
export function Radii() {
  useTheme();
  const refs = React.useRef([]);
  const [m, setM] = React.useState([]);
  React.useLayoutEffect(() => { setM(refs.current.map((el) => (el ? getComputedStyle(el).borderTopLeftRadius : ''))); }, []);
  return h('div', { className: 'vt-boxes', 'data-testid': 'vt-radii' }, RADII.map(([name, tag, cls, style], i) => h('div', { key: name, style: { display: 'grid', gap: 6, justifyItems: 'start' } },
    h(tag, { className: `vt-box ${cls}`, ref: (el) => { refs.current[i] = el; }, style: Object.assign({ boxShadow: '0 0 0 1px var(--line)', margin: 0, padding: 0 }, style || {}) }, ''),
    h('div', { style: { fontSize: 12, color: 'var(--ink)' } }, name), h('div', { className: 'sb-mono' }, m[i] || ''))));
}

/** Elevation: the three ways a surface lifts, rendered with the real tokens. */
export function Elevation() {
  useTheme();
  const v = readTokens(['--shadow']);
  const box = (label, style, note) => h('div', { style: { display: 'grid', gap: 6, justifyItems: 'start' } },
    h('div', { className: 'vt-box', style: Object.assign({ borderRadius: 10 }, style) }, label), h('div', { className: 'sb-mono', style: { maxWidth: 220 } }, note));
  return h('div', { className: 'vt-boxes', 'data-testid': 'vt-elevation' },
    box('Flat', { boxShadow: 'none', background: 'var(--page)', outline: '1px dashed var(--line)' }, 'the page itself'),
    box('Hairline', { boxShadow: '0 0 0 1px var(--line)' }, 'cards, tiles, the map: 0 0 0 1px var(--line)'),
    box('Strong ring', { boxShadow: '0 0 0 1px var(--alpha-3)' }, 'the north-star tile: 0 0 0 1px var(--alpha-3)'),
    box('Popover', { boxShadow: 'var(--shadow)' }, `--shadow: ${v['--shadow'].now}`));
}

/** The status language: every state word as the ledger prints it, its dot, health, and the rule that derives it. */
export const STATES = [
  ['done', 'done / archived', 'A person\'s verdict in the note (vibe-status). The only claim the home believes.'],
  ['needs_you', 'needs you', 'A live session is waiting, or a transcript holds an unanswered question, or the loop\'s triage file wants an answer. Outranks a newer action: the person is still the blocker.'],
  ['error', 'error', 'The newest agent entry is an API error (rate limit, auth, overload, prompt too long), or the adapter cannot read its files.'],
  ['stale', 'stale', 'No agent entry and no loop write for longer than the track\'s stall rule (24 h by default).'],
  ['working', 'working', 'A live session is busy, or one on another machine is working as of its last report, or the newest agent entry is at most 15 minutes old.'],
  ['idle', 'idle', 'None of the above.'],
];
const HEALTH = { needs_you: 'yellow', error: 'red', stale: 'red', working: 'green', idle: 'green', done: 'none' };
export function StatusLanguage() {
  useTheme();
  const VT = window.VT;
  const t = (word) => ({ id: `sb-${word}`, state: { word, why: '' }, sessions: [], last_action: null, needs_you: { open: 1, open_questions: [], waiting_sessions: 0, oldest_age_s: null } });
  const cells = STATES.flatMap(([word, , rule], i) => [
    h('span', { key: `w${i}`, className: 'w', dangerouslySetInnerHTML: { __html: VT.ui.stateWord({ word, why: '', dot: VT.trackDot(t(word)), needCount: 1, plain: true }) } }),
    h('span', { key: `h${i}`, dangerouslySetInnerHTML: { __html: VT.ui.health({ color: HEALTH[word] }) } }),
    h('span', { key: `r${i}`, className: 'why' }, `${i + 1}. ${rule}`),
  ]);
  return h('div', { className: 'vt-states', 'data-testid': 'vt-states' }, cells);
}
