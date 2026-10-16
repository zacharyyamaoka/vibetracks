// media.js · the 2D media viewer (docs/peps/0005 "Media is first-class"): VT.media.thumbs(list, opts) is a string
// part, VT.media.open(list, index, opts) the lightbox. Fixtures are synthetic coloured rectangles and a test-pattern
// clip (scripts/make_media_fixtures.py), standing in for grasp-bench scenes, heatmaps, crops and replays.
import { expect, userEvent, waitFor } from 'storybook/test';
import '@home/media.css';
import '@home/media.js';

const files = import.meta.glob('../../fixtures/synthetic/media/*', { eager: true, query: '?url', import: 'default' });
const url = (name) => files[`../../fixtures/synthetic/media/${name}`];
const VT = () => window.VT;

const SCENES = Array.from({ length: 8 }, (_, i) => `scene-${String(i + 1).padStart(2, '0')}.png`);
const image = (name, caption) => ({ kind: 'image', url: url(name), caption, w: 480, h: 360 });
const run = (n) => Array.from({ length: n }, (_, i) => image(SCENES[i % SCENES.length], `attempt ${String(i + 1).padStart(2, '0')} · scene ${(i % SCENES.length) + 1}`));
const LONG = 'grasp attempt 0412 · bin B3 · object 7 (crumpled PET bottle, partly under a cardboard sleeve) · suction cup ø32 · '
  + 'heatmap from the v6 grasp model, top-5 candidates shown, chosen candidate outlined · result: lifted, dropped at 0.8 s during transfer';
const BROKEN = { kind: 'image', url: '/__missing__/scene-gone.png', caption: 'scene that is no longer on disk' };

const LISTS = {
  one: () => [image('scene-01.png', 'scene 01 · grasp heatmap')],
  many: () => run(30),
  mixed: () => [image('scene-01.png', 'scene 01 · heatmap'), { kind: 'video', url: url('replay.webm'), caption: 'replay · attempt 01' },
    { kind: 'image', url: url('crop-portrait.png'), caption: 'crop · object 2', w: 240, h: 360 },
    { kind: 'image', url: url('strip-wide.png'), caption: 'wide strip · conveyor', w: 960, h: 240 },
    { kind: 'pdf', url: url('scene-02.png'), caption: 'run summary.pdf' }, { kind: '3d', url: url('scene-03.png'), caption: 'scene 03 · point cloud' }],
  broken: () => [image('scene-01.png', 'scene 01'), BROKEN, image('scene-02.png', 'scene 02')],
  long: () => [{ kind: 'image', url: url('scene-05.png'), caption: LONG, w: 480, h: 360 }, image('scene-06.png', 'scene 06')],
};

export default {
  title: 'Components/Media viewer',
  tags: ['autodocs'],
  parameters: { home: false },
  argTypes: {
    list: { control: 'select', options: Object.keys(LISTS), description: 'Which synthetic media list (a run\'s media: {kind, url, caption, w?, h?})' },
    size: { control: { type: 'range', min: 64, max: 320, step: 4 }, description: 'thumbs opts.size: the smallest tile width in px (columns fill the row)' },
    max: { control: { type: 'number', min: 1, step: 1 }, description: 'thumbs opts.max: tiles shown before the "+N more" tile' },
    aspect: { control: 'select', options: ['4 / 3', '1 / 1', '16 / 9', '3 / 4'], description: 'thumbs opts.aspect: every tile box\'s aspect ratio' },
    width: { control: { type: 'range', min: 320, max: 1200, step: 10 }, description: 'The host column\'s width in px (390 = a phone)' },
    loop: { control: 'boolean', description: 'open opts.loop: videos loop (off by default)' },
    muted: { control: 'boolean', description: 'open opts.muted: videos start muted (off by default)' },
    autoplay: { control: 'boolean', description: 'open opts.autoplay: videos play on open (off by default)' },
  },
  args: { list: 'one', size: 132, max: 24, aspect: '4 / 3', width: 900, loop: false, muted: false, autoplay: false },
  render: (args) => {
    VT().media.close();
    const items = LISTS[args.list]();
    const wrap = document.createElement('div');
    wrap.className = 'sb-pad';
    wrap.style.maxWidth = `${args.width}px`;
    wrap.innerHTML = `<p class="sb-cap">${items.length} media · VT.media.thumbs(list, {size: ${args.size}, max: ${args.max}})</p>
      <div data-testid="host">${VT().media.thumbs(items, { size: args.size, max: args.max, aspect: args.aspect })}</div>`;
    // The grid is a string part; video options belong to the lightbox, so a story-level opener passes them along.
    wrap.addEventListener('click', (e) => {
      const btn = e.target.closest('[data-vt-media-open]');
      if (!btn) return;
      e.stopPropagation();
      VT().media.open(items, Number(btn.dataset.vtMediaOpen), { opener: btn, loop: args.loop, muted: args.muted, autoplay: args.autoplay });
    });
    return wrap;
  },
};

// ------------------------------------------------------------------ shared checks
const dialog = () => document.querySelector('dialog.vt-lightbox');
const counter = () => dialog().querySelector('.vt-lb-counter').textContent;
const tilesOf = (root) => [...root.querySelectorAll('.vt-media-tile')];
async function equalTiles(root) {
  const boxes = tilesOf(root).map((t) => t.getBoundingClientRect());
  await expect(boxes.length).toBeGreaterThan(0);
  for (const b of boxes) {
    await expect(Math.abs(b.width - boxes[0].width)).toBeLessThanOrEqual(1);
    await expect(Math.abs(b.height - boxes[0].height)).toBeLessThanOrEqual(1);
  }
}
/** A measurement once it holds still for two frames (the image fits again when it loads and when the stage resizes). */
async function settled(measure) {
  const frame = () => new Promise((resolve) => requestAnimationFrame(() => resolve()));
  let last = measure();
  for (let i = 0; i < 60; i += 1) {
    await frame(); await frame();
    const now = measure();
    if (Math.abs(now - last) < 0.5) return now;
    last = now;
  }
  return last;
}
/** Open on a tile, step once with →, close with Esc: focus must come back to that tile. */
async function openStepClose(tile, total) {
  await userEvent.click(tile);
  await waitFor(() => expect(dialog().open).toBe(true));
  await expect(dialog().contains(document.activeElement)).toBe(true);
  const at = Number(counter().split(' / ')[0]);
  await expect(counter()).toBe(`${at} / ${total}`);
  if (total > 1) {
    await userEvent.keyboard('{ArrowRight}');
    await expect(counter()).toBe(`${(at % total) + 1} / ${total}`);
  }
  await userEvent.keyboard('{Escape}');
  await waitFor(() => expect(dialog().open).toBe(false));
  await expect(document.activeElement).toBe(tile);
}

/** One scene: the lightbox opens, a double-click zooms the image to ≥ 1.5× its fitted width, reset fits it again. */
export const OneImage = {
  play: async ({ canvasElement }) => {
    const [tile] = tilesOf(canvasElement);
    await userEvent.click(tile);
    await waitFor(() => expect(dialog().open).toBe(true));
    const img = dialog().querySelector('.vt-lb-img');
    // WHY decode() and not a waitFor: the image is the ready signal; waitFor's 1 s default lost the race once in ten
    // runs when the suite ran under load (lane K2, 2026-10-14).
    await img.decode();
    await expect(img.complete && img.naturalWidth > 0).toBe(true);
    const fitted = await settled(() => img.getBoundingClientRect().width);
    await expect(fitted).toBeGreaterThan(0);
    const r = img.getBoundingClientRect();
    img.dispatchEvent(new MouseEvent('dblclick', { bubbles: true, clientX: r.left + r.width / 2, clientY: r.top + r.height / 2 }));
    await expect(img.getBoundingClientRect().width).toBeGreaterThanOrEqual(1.5 * fitted);
    await userEvent.click(dialog().querySelector('[data-lb="reset"]'));
    await expect(Math.abs(img.getBoundingClientRect().width - fitted)).toBeLessThanOrEqual(1);
    // a single item has nothing to step to
    await expect(dialog().querySelector('[data-lb="next"]').hidden).toBe(true);
    await userEvent.keyboard('{Escape}');
    await waitFor(() => expect(dialog().open).toBe(false));
    await expect(document.activeElement).toBe(tile);
  },
};

/** Thirty attempts, twelve shown: "+18 more" opens the viewer at 13; the grid survives the page's 10 s re-render. */
export const ManyImages = {
  args: { list: 'many', max: 12 },
  play: async ({ canvasElement }) => {
    await equalTiles(canvasElement);
    const more = canvasElement.querySelector('.vt-media-more');
    await expect(more.textContent).toContain('+18');
    await userEvent.click(more);
    await waitFor(() => expect(dialog().open).toBe(true));
    await expect(counter()).toBe('13 / 30');
    await userEvent.keyboard('{Escape}');
    await waitFor(() => expect(dialog().open).toBe(false));
    // the poll: the host's HTML is replaced by a fresh string; one document listener still opens the new tiles
    const host = canvasElement.querySelector('[data-testid="host"]');
    host.innerHTML = VT().media.thumbs(LISTS.many(), { max: 12 });
    host.closest('.sb-pad').replaceWith(host.closest('.sb-pad').cloneNode(true));  // drop the story's own opener too
    const fresh = tilesOf(canvasElement)[3];
    await openStepClose(fresh, 30);
  },
};

/** Images, a replay video, odd aspects, and kinds with no viewer (a pdf; 3d, reserved) as labelled links. */
export const MixedImageAndVideo = {
  args: { list: 'mixed' },
  play: async ({ canvasElement }) => {
    await equalTiles(canvasElement);
    const links = [...canvasElement.querySelectorAll('a.vt-media-other')];
    await expect(links.map((a) => a.querySelector('.vt-media-kind').textContent)).toEqual(['pdf', '3d']);
    for (const a of links) await expect(a.getAttribute('href')).toBeTruthy();
    await expect(VT().media.reserved()).toContain('3d');
    await expect(VT().media.kinds()).not.toContain('3d');
    // the video thumb is a real frame (a <video>), with a play glyph over it
    await expect(canvasElement.querySelector('[data-kind="video"] video')).not.toBeNull();
    const [, videoTile] = tilesOf(canvasElement);
    await userEvent.click(videoTile);
    await waitFor(() => expect(dialog().open).toBe(true));
    await expect(counter()).toBe('2 / 6');
    const video = dialog().querySelector('video.vt-lb-video');
    await expect(video).not.toBeNull();
    await expect(video.controls).toBe(true);
    // off by default: no loop, sound on, no autoplay
    await expect([video.loop, video.muted, video.autoplay]).toEqual([false, false, false]);
    await expect(dialog().querySelector('[data-lb="reset"]').hidden).toBe(true);
    await userEvent.keyboard('{Escape}');
    await waitFor(() => expect(dialog().open).toBe(false));
    await expect(document.activeElement).toBe(videoTile);
    await openStepClose(tilesOf(canvasElement)[0], 6);
  },
};

/** A url that 404s: the tile says "Couldn't load" in text, no broken-image glyph; the lightbox says so too. */
export const BrokenUrl = {
  args: { list: 'broken' },
  play: async ({ canvasElement }) => {
    const tile = tilesOf(canvasElement)[1];
    await waitFor(() => expect(tile.dataset.state).toBe('error'), { timeout: 5000 });
    await expect(tile.querySelector('img')).toBeNull();
    await expect(tile.querySelector('.vt-media-broken').textContent).toContain("Couldn't load");
    await equalTiles(canvasElement);
    await userEvent.click(tile);
    await waitFor(() => expect(dialog().open).toBe(true));
    await expect(dialog().querySelector('.vt-lb-stage').dataset.state).toBe('error');
    await expect(dialog().querySelector('.vt-lb-stage img')).toBeNull();
    await userEvent.keyboard('{Escape}');
    await waitFor(() => expect(dialog().open).toBe(false));
  },
};

/** A caption far longer than its tile: one line with an ellipsis, the whole text in title and in the lightbox. */
export const LongCaption = {
  args: { list: 'long', size: 160 },
  play: async ({ canvasElement }) => {
    const [tile] = tilesOf(canvasElement);
    const cap = tile.querySelector('.vt-media-cap');
    await expect(cap.scrollWidth).toBeGreaterThan(cap.clientWidth);
    await expect(getComputedStyle(cap).textOverflow).toBe('ellipsis');
    await expect(tile.title).toBe(LONG);
    await userEvent.click(tile);
    await waitFor(() => expect(dialog().open).toBe(true));
    await expect(dialog().querySelector('.vt-lb-caption').textContent).toBe(LONG);
    await userEvent.keyboard('{Escape}');
    await waitFor(() => expect(dialog().open).toBe(false));
  },
};

/** A phone column (390 px): the grid keeps equal boxes and never overflows its column. */
export const Narrow390 = {
  args: { list: 'many', width: 390, max: 9 },
  play: async ({ canvasElement }) => {
    await equalTiles(canvasElement);
    const host = canvasElement.querySelector('[data-testid="host"]').getBoundingClientRect();
    for (const t of tilesOf(canvasElement)) await expect(t.getBoundingClientRect().right).toBeLessThanOrEqual(host.right + 0.5);
    await openStepClose(tilesOf(canvasElement)[0], 30);
  },
};
