// readme.js#VT.readme.block(track, info): the track README at the top of its Overview (docs/peps/0006, "README"). info is
// trackDoc.files.readme, built from the story's args; the Markdown goes through the stock marked + DOMPurify the page
// loads, and the plays measure what reaches the page. The part reads its file itself (once per mtime) and asks for a
// render when it arrives, so the story hosts it live (_shared/parts.js#live), the way the page does.
import { expect, userEvent } from 'storybook/test';
import { partWithout, live, until, CLOCK } from '../_shared/parts.js';
import { PHONE } from '../_shared/layers.js';
import { README, CODE_README, LONG_README, HOSTILE_README, files, cleanup } from './_tabs.js';

const part = (root) => root.querySelector('[data-testid="vt-readme"]');
const body = (root) => root.querySelector('[data-testid="vt-readme-body"]');
const ready = (root) => until(() => root.querySelector('[data-testid="vt-readme"][data-state="ready"]'), 'the rendered README');
/** The part from its props: trackDoc.files.readme as the backend writes it (detail.page_files), for track "sb-readme". */
function render(args) {
  const info = files(args, Date.parse(CLOCK) / 1000).readme;
  for (const key of [...window.VT.readme.open]) if (key.startsWith('sb-readme#')) window.VT.readme.open.delete(key);   // every story starts collapsed (the open set lives for the page's visit)
  return live(() => window.VT.readme.block({ id: 'sb-readme' }, info) || '<p class="faint" data-testid="sb-none">nothing rendered (no README declared)</p>',
    { after: (slot) => window.VT.readme.after(slot) });   // after() is a no-op now; the host still passes it, as track.js does
}

export default {
  title: 'Patterns/Readme',
  tags: ['autodocs'],
  // WHY two rules off: the README is the loop's own Markdown, rendered as written (truthful rendering); a table with an
  // empty corner cell or an image without alt text is the author's, and the part must not rewrite it.
  parameters: { ...partWithout('empty-table-header', 'image-alt'), docs: { description: { component: 'The track\'s qualitative story above its numbers (Zach, Oct 14: "the numbers are good for quantitative, but how to communicate the qualitative"). '
    + 'The note says `vibe-readme: <abs .md>`; the track\'s own loop keeps the file. Stock marked 18.1.1 parses it and DOMPurify 3.4.17 sanitises it; headings move one level down under the page title. '
    + 'Cut into sections at each heading; each shows its heading and first block, and its rest sits behind its own "Show more" (the landing-page stories, Patterns/Readme landing, measure that). "updated <age>" is the file\'s mtime, its path on hover. '
    + '`VT.readme.block(track, info, opts)`, info from `trackDoc.files.readme` {path, href, bytes, mtime, missing, too_big}.' } } },
  argTypes: {
    readme: { control: 'text', description: 'The README file\'s Markdown (served at `trackDoc.files.readme.href`); empty (null): the note declares none' },
    readmeState: { control: 'inline-radio', options: ['ok', 'missing', 'too_big'], description: '`files.readme.missing` / `.too_big` (over 256 KB): the page says so instead of rendering' },
    readmeAgeDays: { control: { type: 'range', min: 0, max: 30, step: 0.5 }, description: 'Days since the file\'s mtime (`files.readme.mtime`), printed as "updated <age>"' },
  },
  args: { readme: README, readmeState: 'ok', readmeAgeDays: 0.02 },
  beforeEach: cleanup,
  render,
};

/** The default: rendered in sections, its heading a level under the page title; a section with more than a paragraph is one click from open. */
export const Default = {
  play: async ({ canvasElement }) => {
    await ready(canvasElement);
    const b = body(canvasElement);
    await expect([...b.querySelectorAll('h2')].map((h) => h.textContent)).toContain('Grasp lab: where the track stands');
    await expect(b.querySelector('h1')).toBeNull();
    await expect(part(canvasElement).querySelector('.vt-rd-src').title).toBe('/home/fixture/out/kpi/README.md');
    // the old flake: a re-render the README did not cause landed between pointerdown and click and detached the
    // button. The host redraws only when the markup changes, so after one the button is still the one on the page.
    const more = canvasElement.querySelector('[data-testid="vt-readme-more"]');
    window.VT.render();
    await expect(more.isConnected).toBe(true);
    const rest = more.closest('[data-testid="vt-readme-section"]').querySelector('[data-testid="vt-readme-rest"]');
    await expect(rest.getBoundingClientRect().height).toBe(0);
    await userEvent.click(more);
    await until(() => rest.isConnected === false || rest.getBoundingClientRect().height > 0, 'the opened section');
    await expect(canvasElement.querySelector('[data-testid="vt-readme-more"][aria-expanded="true"]').textContent).toBe('Show less');
    await userEvent.click(canvasElement.querySelector('[data-testid="vt-readme-more"][aria-expanded="true"]'));
  },
};
/** No README declared: nothing at all is drawn (no empty box). */
export const NoReadme = {
  name: 'No README',
  args: { readme: null },
  play: async ({ canvasElement }) => {
    await expect(part(canvasElement)).toBeNull();
    await expect(canvasElement.querySelector('[data-testid="sb-none"]')).not.toBeNull();
  },
};
/** Not readable: the note declares a file that does not exist; the page says which, never an empty box. */
export const NotMeasured = {
  name: 'Not measured · file missing',
  args: { readmeState: 'missing' },
  play: async ({ canvasElement }) => {
    await expect(part(canvasElement).textContent).toMatch(/does not exist: \/home\/fixture\/out\/kpi\/README\.md/);
  },
};
/** Over the 256 KB cap: refused, with why. */
export const TooBig = {
  name: 'Too big',
  args: { readmeState: 'too_big' },
  play: async ({ canvasElement }) => {
    await expect(part(canvasElement).textContent).toMatch(/300 KB, over the 256 KB/);
  },
};
/** The loop has not rewritten it for nine days: the age says so. */
export const Stale = {
  args: { readmeAgeDays: 9 },
  play: async ({ canvasElement }) => {
    await ready(canvasElement);
    await expect(part(canvasElement).querySelector('.vt-rd-src').textContent).toBe('updated 9 d ago');   // round 3: one age formatter (VT.ageParts), whole days
  },
};
/** A long README: every heading stays on the page, each with one paragraph; nothing hides a heading. */
export const LongText = {
  name: 'Long text',
  args: { readme: LONG_README },
  play: async ({ canvasElement }) => {
    await ready(canvasElement);
    const b = body(canvasElement);
    await expect(b.querySelectorAll('h3').length).toBeGreaterThanOrEqual(14);
    for (const h of b.querySelectorAll('h3')) await expect(h.getBoundingClientRect().height).toBeGreaterThan(0);
    await expect(b.scrollWidth).toBeLessThanOrEqual(b.clientWidth);
  },
};
/** Code, a table, an image, links: each rendered by the stock parser; a relative link is not followed. */
export const CodeTablesImages = {
  name: 'Code, tables, images',
  args: { readme: CODE_README },
  play: async ({ canvasElement }) => {
    await ready(canvasElement);
    await userEvent.click(canvasElement.querySelector('[data-testid="vt-readme-more"]'));
    await until(() => canvasElement.querySelector('[data-testid="vt-readme-section"][data-open="true"]'), 'the opened section');
    const b = body(canvasElement);
    await expect(b.querySelector('pre code').textContent).toMatch(/sppm = 60 \* successes/);
    await expect(b.querySelectorAll('table tr').length).toBe(3);
    await until(() => b.querySelector('img') && b.querySelector('img').complete && b.querySelector('img').naturalWidth > 0, 'the image');
    await expect(b.querySelector('a[href^="https:"]').rel).toBe('noopener noreferrer');
    await expect(b.querySelector('.vt-rd-deadlink').hasAttribute('href')).toBe(false);
    // a wide table scrolls inside the README, never the page
    await expect(b.querySelector('table').getBoundingClientRect().right).toBeLessThanOrEqual(b.getBoundingClientRect().right + 1);
  },
};
/** Raw HTML in the Markdown: DOMPurify removes the script, the handler and the javascript: link before the page sees it. */
export const Sanitised = {
  args: { readme: HOSTILE_README },
  play: async ({ canvasElement }) => {
    window.__readmeInjected = false;
    await ready(canvasElement);
    const b = body(canvasElement);
    await expect(b.querySelectorAll('script, [onerror], [href^="javascript:"]').length).toBe(0);
    await new Promise((r) => setTimeout(r, 200));
    await expect(window.__readmeInjected).toBe(false);
    await expect(b.textContent).toMatch(/Only this text and the heading survive/);
  },
};
export const Phone = {
  name: 'Phone · 390',
  ...PHONE,
  play: async ({ canvasElement }) => {
    await ready(canvasElement);
    await expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(document.documentElement.clientWidth);
  },
};
