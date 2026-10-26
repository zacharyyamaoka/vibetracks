// Shared bits for the Pages stories: mount a page over the toolbar's fixture set and label where its data came from.
// (A Components or Patterns story renders its part from props: _shared/parts.js.)
import { fixtureSet, mountPage, richestTrack, biggestParent, until, useFixture } from '../../lib/home.js';

export { until, fixtureSet, useFixture };

/** The story's DOM: the mounted page plus a chip naming the fixture (real capture or synthetic).
 *  opts (or opts(set)) may return `set` to mount over a derived set (see derive below) instead of the toolbar's. */
export function page(ctx, opts) {
  // A story may pin its set (parameters.data): the rename story needs revisions, which only the r3 code writes.
  const base = fixtureSet(Object.assign({}, ctx.globals, ctx.parameters.data ? { data: ctx.parameters.data } : {}));
  const resolved = typeof opts === 'function' ? opts(base) : opts;
  const set = resolved.set || base;
  const root = mountPage(set, Object.assign({ theme: ctx.globals.theme }, resolved));
  const wrap = document.createElement('div');
  wrap.style.display = 'contents';
  wrap.append(root);
  const chip = document.createElement('div');
  chip.className = 'sb-fixture';
  chip.textContent = `fixture: ${set.label}`;
  wrap.append(chip);
  return wrap;
}

/** A fixture set with some bundle files replaced: `files` maps a bundle path (bundle.json, state.json,
 *  tracks/<id>.json) to its body, or to null for "this file does not exist" (a 404); `text` maps a ref
 *  (f/<space>/self/<path>) to a file's text the same way.
 *  WHY: a page story's args are the page's real input; only the file the page reads is built from them. */
let derived = 0;
export function derive(set, files, note, text) {
  const has = (f) => Object.prototype.hasOwnProperty.call(files, f);
  const merged = Object.assign({}, set.files, files);
  const out = Object.assign({}, set, {
    files: merged,
    text: Object.assign({}, set.text, text || {}),
    // a name of its own: lib/home.js caches each ref's blob: URL by set name and path
    name: `${set.name}+story${++derived}`,
    label: `${set.label} · ${note || 'parts built from the story\'s args'}`,
  });
  out.doc = merged['state.json'];
  out.bundle = merged['bundle.json'];
  out.get = (f) => (has(f) ? files[f] : Object.prototype.hasOwnProperty.call(out.text, f) ? out.text[f] : set.get(f));
  return out;
}
export const clone = (x) => (x == null ? x : JSON.parse(JSON.stringify(x)));

/** The track a story shows: the richest one, or the richest one for which want(trackDoc) holds. */
export const trackRoute = (set, query, want) => ({ name: 'track', id: richestTrack(set, want) || richestTrack(set), query: query || {} });
/** The track with the most tracks under it, on the track page every track has (PEP 0011 §14). */
export const parentRoute = (set, query) => ({ name: 'track', id: biggestParent(set), query: query || {} });
/** Home pages read a fixture clock and fixtures; these parameters switch that on.
 *  WHY a11y is 'todo' (reported in the panel, not a failing gate) for the EXISTING home only: axe flags Claude
 *  Desktop's own muted ink (tokens.css, copied verbatim on Zach's Oct 9 instruction, "do not retune these by eye")
 *  below 4.5:1 on small labels (color-contrast, 38 hits on Oct 10), plus link-in-text-block, heading-order and one
 *  aria-required-children. Retuning Claude's tokens is Zach's call, not a storyboard side effect. New components
 *  keep the default 'error'.
 *  WHY docs stories in iframes: a home page mounts into one shared VT state per window, so two inline page stories
 *  on one Docs tab would fight over it; an iframe per story gives each its own window. */
export const HOME = { home: true, a11y: { test: 'todo' }, docs: { story: { inline: false, iframeHeight: 640 } } };
