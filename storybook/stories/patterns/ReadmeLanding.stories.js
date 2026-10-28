// readme.js#VT.readme.block / lead: the README as a landing page (Zach, Oct 27: "these README's are like really really
// dense text that I cannot read anything at a glance ... media rich, using headers, etc."). Every heading stays on the
// page with its first paragraph; the rest of a section sits behind that section's own "Show more"; an image that names a
// video file is a <video>; the intro's first paragraph can go to the page's hero (lead) and not be drawn twice. All
// measured (getBoundingClientRect, checkVisibility), never a node's presence alone.
import { expect, userEvent } from 'storybook/test';
import { partWithout, live, until, CLOCK } from '../_shared/parts.js';
import { PHONE } from '../_shared/layers.js';
import { IMAGE, files, cleanup } from './_tabs.js';

const LEAD = 'Lead sentence: the **grasp lab** picks one object per second on the synthetic bench.';
/** Synthetic: an intro (lead + one more paragraph), a short section, a long section (paragraph, list, quote, code, an
 *  image and a video ref), and a section with a sub-heading. Relative refs resolve beside the README, as on the page. */
const LANDING = `${LEAD}

A second intro paragraph, which sits behind the intro's "Show more" because the lead is all the first view needs.

## Short section

Exactly one paragraph, so this section shows no button.

## Long section

The first paragraph of the long section is what a skimming reader sees.

- First list item of the long section.
- Second item, with a long address https://example.org/${'segment/'.repeat(14)}end that must wrap inside the card.

> "A quote from the loop's author, set apart as someone else's words." Synthetic Author

\`\`\`text
${'a_long_unbroken_code_line_that_scrolls_inside_its_own_box_'.repeat(4)}
\`\`\`

![Bench photo](media/bench.png)

![Pick run clip](media/pick-run.mp4)

## Section with a sub-heading

This h3 section is one short paragraph.

### The sub-heading

Its own first paragraph.

Its own second paragraph, hidden until opened.
`;
const MEDIA_DIR = 'home/fixture/out/kpi/media/';   // where files()'s README path puts a relative ref

const root = (canvas) => canvas.querySelector('[data-testid="vt-readme"]');
const sections = (canvas) => [...canvas.querySelectorAll('[data-testid="vt-readme-section"]')];
const longOnes = (canvas) => sections(canvas).filter((s) => s.querySelector('[data-testid="vt-readme-rest"]'));
const ready = (canvas) => until(() => canvas.querySelector('[data-testid="vt-readme"][data-state="ready"]'), 'the rendered README');
/** A section's first block: the child after its heading (what a skim reads). */
const first = (section) => [...section.children].find((c) => !/^H[234]$/.test(c.tagName));
const shown = (el) => el.checkVisibility() && el.getBoundingClientRect().height > 0;
const hidden = (el) => !el.checkVisibility() && el.getBoundingClientRect().height === 0 && el.getBoundingClientRect().width === 0;
const info = (args) => files(args, Date.parse(CLOCK) / 1000).readme;

function render(args) {
  const i = info(args);
  const VT = window.VT;
  for (const key of [...VT.readme.open]) if (key.startsWith('sb-landing#')) VT.readme.open.delete(key);
  return live(() => VT.readme.block({ id: 'sb-landing' }, i, args.lead ? { lead: args.lead } : undefined) || '<p class="faint" data-testid="sb-none">nothing rendered</p>');
}

export default {
  title: 'Patterns/Readme landing',
  tags: ['autodocs'],
  // WHY two rules off: the README is the loop's own Markdown, rendered as written (truthful rendering); a table with an
  // empty corner cell or an image without alt text is the author's, and the part must not rewrite it.
  parameters: { ...partWithout('empty-table-header', 'image-alt'), docs: { description: { component: 'The README as a landing page: the sections are flat, one per heading (h2, h3, h4; the intro before the first heading is its own). '
    + 'Each shows its heading and first block; the rest is behind that section\'s own "Show more" (kept for the visit in `VT.readme.open`, keyed by track id + heading slug + position). '
    + 'An image whose file is .mp4/.webm/.mov is a muted, looping `<video controls>`. `VT.readme.lead(track, info)` is the intro\'s first paragraph for the hero; `block(track, info, {lead: \'hero\'})` leaves it out.' } } },
  argTypes: { lead: { control: 'inline-radio', options: [undefined, 'hero'], description: '`opts.lead`: "hero" leaves the intro\'s first paragraph to the page\'s hero' } },
  args: { readme: LANDING, readmeState: 'ok', readmeAgeDays: 0.02, lead: undefined },
  // the bench photo is a file the stories can serve; the clip is only a ref (its src is what is asserted)
  beforeEach: () => {
    const VT = window.VT, prior = VT.B.urlFor, undo = cleanup();
    VT.B.urlFor = (path) => (path === `${MEDIA_DIR}bench.png` ? IMAGE : prior ? prior(path) : null);
    return () => { VT.B.urlFor = prior; undo(); };
  },
  render,
};

/** Long sections show their heading and first paragraph; the rest has no box until that section's own button is clicked. */
export const Sections = {
  play: async ({ canvasElement }) => {
    await ready(canvasElement);
    const all = sections(canvasElement);
    await expect(all.length).toBe(5);   // intro, short, long, "with a sub-heading", "the sub-heading"
    const long = longOnes(canvasElement);
    await expect(long.length).toBe(3);   // intro (lead + one more), long section, the sub-heading
    const buttons = [...canvasElement.querySelectorAll('[data-testid="vt-readme-more"]')];
    await expect(buttons.length).toBe(long.length);
    // a short section: its paragraph shown, no region, no button
    const short = all.find((s) => /Short section/.test(s.textContent));
    await expect(short.querySelector('[data-testid="vt-readme-more"]')).toBeNull();
    await expect(shown(first(short))).toBe(true);
    for (const s of long) {
      await expect(shown(first(s))).toBe(true);
      const rest = s.querySelector('[data-testid="vt-readme-rest"]');
      await expect(hidden(rest)).toBe(true);
      const b = s.querySelector('[data-testid="vt-readme-more"]');
      await expect(b.getAttribute('aria-expanded')).toBe('false');
      await expect(b.getAttribute('aria-controls')).toBe(rest.id);
      await expect(b.textContent).toBe('Show more');
      await expect(s.dataset.open).toBe('false');
    }
    // the headings are headings of the page: README #/## are h2/h3 under the track's h1
    await expect([...canvasElement.querySelectorAll('h2, h3, h4')].map((h) => h.textContent)).toEqual(['Short section', 'Long section', 'Section with a sub-heading', 'The sub-heading']);
  },
};

/** One click opens exactly that section; the next render keeps it open (the state is in VT.readme.open, not the DOM). */
export const ShowMore = {
  name: 'Show more · one section · survives a render',
  play: async ({ canvasElement }) => {
    await ready(canvasElement);
    const target = longOnes(canvasElement).find((s) => /Long section/.test(s.textContent));
    await userEvent.click(target.querySelector('[data-testid="vt-readme-more"]'));
    await until(() => longOnes(canvasElement).find((s) => /Long section/.test(s.textContent)).dataset.open === 'true', 'the opened section');
    const fresh = () => longOnes(canvasElement).find((s) => /Long section/.test(s.textContent));
    const state = () => longOnes(canvasElement).map((s) => ({ open: s.dataset.open, rest: shown(s.querySelector('[data-testid="vt-readme-rest"]')),
      expanded: s.querySelector('[data-testid="vt-readme-more"]').getAttribute('aria-expanded'), label: s.querySelector('[data-testid="vt-readme-more"]').textContent }));
    const names = longOnes(canvasElement).map((s) => /Long section/.test(s.textContent));
    const check = async () => {
      const rows = state();
      for (const [i, r] of rows.entries()) await expect(r).toEqual(names[i] ? { open: 'true', rest: true, expanded: 'true', label: 'Show less' } : { open: 'false', rest: false, expanded: 'false', label: 'Show more' });
    };
    await check();
    window.VT.render();
    await check();
    await expect(window.VT.readme.block({ id: 'sb-landing' }, info({ readme: LANDING }))).toContain('data-open="true"');   // the markup itself carries it
    await expect(window.VT.readme.open.has(fresh().querySelector('[data-testid="vt-readme-more"]').dataset.key)).toBe(true);
    // and back: one more click closes it
    await userEvent.click(fresh().querySelector('[data-testid="vt-readme-more"]'));
    await until(() => fresh().dataset.open === 'false', 'the closed section');
    await expect(hidden(fresh().querySelector('[data-testid="vt-readme-rest"]'))).toBe(true);
  },
};

/** An image keeps its resolved src; a .mp4 ref is a muted, looping <video> built from that same resolved src. */
export const Media = {
  play: async ({ canvasElement }) => {
    await ready(canvasElement);
    const s = longOnes(canvasElement).find((x) => /Long section/.test(x.textContent));
    await userEvent.click(s.querySelector('[data-testid="vt-readme-more"]'));
    await until(() => s.querySelector('[data-testid="vt-readme-rest"]') && shown(canvasElement.querySelector('video')), 'the opened section');
    const video = canvasElement.querySelector('video');
    await expect(video.getAttribute('src')).toBe(window.VT.B.ref(`${MEDIA_DIR}pick-run.mp4`));
    await expect(canvasElement.querySelector('img[src$=".mp4"]')).toBeNull();
    for (const flag of ['controls', 'loop', 'playsinline']) await expect(video.hasAttribute(flag)).toBe(true);
    await expect(video.muted).toBe(true);
    await expect(video.getAttribute('preload')).toBe('metadata');
    await expect(video.getAttribute('aria-label')).toBe('Pick run clip');
    const img = canvasElement.querySelector('img');
    await expect(img.getAttribute('src')).toBe(window.VT.B.ref(`${MEDIA_DIR}bench.png`));
    await expect(img.getAttribute('loading')).toBe('lazy');
    await expect(getComputedStyle(img).maxWidth).toBe('100%');
    const body = canvasElement.querySelector('[data-testid="vt-readme-body"]').getBoundingClientRect();
    await expect(video.getBoundingClientRect().right).toBeLessThanOrEqual(body.right + 1);
  },
};

/** The page's hero shows the lead; the README leaves it out (and the default README still has it). */
export const Lead = {
  args: { lead: 'hero' },
  play: async ({ canvasElement }) => {
    await ready(canvasElement);
    const VT = window.VT, i = info({ readme: LANDING }), track = { id: 'sb-landing' };
    await expect(VT.readme.lead(track, i)).toBe('Lead sentence: the <strong>grasp lab</strong> picks one object per second on the synthetic bench.');
    await expect(root(canvasElement).textContent).not.toContain('Lead sentence');
    await expect(root(canvasElement).textContent).toContain('A second intro paragraph');   // the rest of the intro stays
    await expect(VT.readme.block(track, i, { lead: 'hero' })).not.toContain('Lead sentence');
    await expect(VT.readme.block(track, i)).toContain('Lead sentence');
    // the intro still has its second paragraph as its first block now: shown, with no button of its own
    const intro = sections(canvasElement)[0];
    await expect(shown(first(intro))).toBe(true);
    await expect(intro.querySelector('[data-testid="vt-readme-more"]')).toBeNull();
    // nothing to lead with: a README that opens with a heading (or is not readable) answers null
    await expect(VT.readme.lead(track, null)).toBeNull();
    await expect(VT.readme.lead(track, { missing: true, path: 'x' })).toBeNull();
    await until(() => VT.readme.lead({ id: 'sb-headed' }, info({ readme: '# Starts with a heading\n\nBody.' })) === null, 'a README that starts with a heading to answer null');
  },
};

/** The default (no opts) draws the whole README, lead included. */
export const WholeReadme = {
  name: 'No opts · whole README',
  play: async ({ canvasElement }) => {
    await ready(canvasElement);
    await expect(root(canvasElement).textContent).toContain('Lead sentence');
    await expect(first(sections(canvasElement)[0]).textContent).toMatch(/^Lead sentence/);
  },
};

export const Phone = {
  name: 'Phone · 390 · everything open',
  ...PHONE,
  play: async ({ canvasElement }) => {
    await ready(canvasElement);
    // each click re-renders the part, so the next closed section's button is looked up afresh
    for (let closed; (closed = canvasElement.querySelector('[data-testid="vt-readme-more"][aria-expanded="false"]')); ) await userEvent.click(closed);
    await until(() => sections(canvasElement).every((s) => s.dataset.open === 'true' || !s.querySelector('[data-testid="vt-readme-rest"]')), 'every section open');
    const card = root(canvasElement);
    await expect(card.scrollWidth).toBeLessThanOrEqual(card.clientWidth);
    await expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(document.documentElement.clientWidth);
    // the long code line scrolls inside its own box, the long address wraps
    const pre = card.querySelector('pre');
    await expect(pre.scrollWidth).toBeGreaterThan(pre.clientWidth);
    await expect(pre.getBoundingClientRect().right).toBeLessThanOrEqual(card.getBoundingClientRect().right + 1);
  },
};
