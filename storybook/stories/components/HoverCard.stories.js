// VT.cards (vibetracks/home/static/cards.js): the rich hover card for an entity name (a model, an environment),
// Fusion-360 style: title, chip, 2-4 sentences, one image, up to four facts, "Open page ↗". Plays check: the card after
// a hover or focus, its image loaded, Esc, the page opened through VT.peek (stubbed here: open([{type: 'page', id}]))
// into a sandboxed iframe, the new-tab fallback without a peek (a sandboxed blob: wrapper, never the page itself), and
// the deep link into a page several entries share.
import { expect, fn, userEvent } from 'storybook/test';
import '@home/cards.css';
import '@home/cards.js';
import facetsFixture from '../../fixtures/synthetic/facets.json';
import { facetsWithUrls } from '../patterns/_facets.js';

const FACETS = facetsWithUrls(facetsFixture);
const ENTITIES = [...Object.keys(FACETS.model).map((id) => `model:${id}`), ...Object.keys(FACETS.env).map((id) => `env:${id}`)];

export default {
  title: 'Components/Hover card',
  tags: ['autodocs'],
  parameters: { home: false, docs: { description: { component: 'Any element with data-entity="<facet>:<id>" gets a hover card (document-level delegation, shadow roots included). Data: GET ../kpi/facets?track=<id>, or VT.cards.provide(). Open page goes to the side peek, VT.peek.open([{type: "page", id: "<facet>:<id>"}]) (its "page" view), when a peek exists; else a new tab holding only a sandboxed frame of the page (a blob: wrapper), never the page itself. Pages render in a sandbox="allow-scripts" iframe (VT.cards.pageFrame).' } } },
  argTypes: {
    entity: { control: 'select', options: ENTITIES, description: 'The entity named in the sentence' },
    peek: { control: 'boolean', description: 'A VT.peek container exists (else: a new tab with a sandboxed wrapper)' },
  },
  args: { entity: 'model:conv-m', peek: true },
  beforeEach() {
    const before = { peek: window.VT.peek, open: window.open };
    window.VT.cards.provide(FACETS);
    return () => { window.VT.peek = before.peek; window.open = before.open; window.VT.cards.hide(); };
  },
};

function render(args) {
  const [facet, id] = args.entity.split(/:(.*)/s);
  const entry = FACETS[facet][id];
  const root = document.createElement('div');
  root.className = 'sb-pad';
  root.innerHTML = `<p style="max-width:560px;line-height:1.6">The champion on this bench is
      <span tabindex="0" data-entity="${args.entity}" data-testid="name">${entry.title}</span>; hover or focus the name for its card.</p>
    <aside data-testid="peek" aria-label="Peek panel (stub)" style="margin-top:220px;height:280px;max-width:640px;box-shadow:inset 0 0 0 1px var(--line);border-radius:6px"></aside>`;
  const panel = root.querySelector('[data-testid="peek"]');
  // a stand-in for the real side peek (another lane's VT.peek): it shows the page the way the peek will
  window.VT.peek = args.peek ? { open: fn((stack) => {
    const entry = window.VT.cards.lookup(stack[stack.length - 1].id);
    const frame = window.VT.cards.pageFrame(entry.href, entry.title);
    frame.addEventListener('load', () => { frame.dataset.loaded = '1'; });
    panel.replaceChildren(frame);
  }) } : undefined;
  return root;
}

const card = () => document.querySelector('[data-testid="vt-hover-card"]');
/** Resolves when the card shows (a MutationObserver on it): the card's own signal, not a guess at how late a 300 ms
    timer fires on a busy machine (Oct 14: the image check flaked under load ~45). */
function shown(entity) {
  const open = () => { const c = card(); return c && !c.hidden && (!entity || c.dataset.for === entity) ? c : null; };
  return new Promise((resolve) => {
    if (open()) return resolve(open());
    const seen = new MutationObserver(() => { if (open()) { seen.disconnect(); resolve(open()); } });
    seen.observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ['hidden', 'data-for'] });
  });
}
async function hoverCard(canvas) {
  const name = canvas.querySelector('[data-testid="name"]');
  const open = shown(name.dataset.entity);
  await userEvent.hover(name);
  await open;
  return name;
}

/** With an image and a page: the card, its image loaded, Esc, then Open page into the sandboxed frame. */
export const WithImage = {
  name: 'With image',
  render,
  play: async ({ canvasElement }) => {
    const name = await hoverCard(canvasElement);
    await expect(card().querySelector('.vtc-title').textContent).toBe('Conv M');
    await expect(card().querySelector('.vtc-chip').textContent).toBe('Conv net');
    // the image's own decode, not a time budget (a busy machine fetches and decodes it late)
    await card().querySelector('img').decode().catch(() => {});
    await expect(card().querySelector('img').naturalWidth).toBeGreaterThan(0);
    await expect(card().querySelectorAll('.vtc-facts dt').length).toBe(4);
    await expect(name.getAttribute('aria-describedby')).toBe('vt-card');
    await userEvent.keyboard('{Escape}');
    await expect(card().hidden).toBe(true);
    await expect(name.hasAttribute('aria-describedby')).toBe(false);
    await userEvent.unhover(name);
    await hoverCard(canvasElement);
    await userEvent.click(card().querySelector('[data-testid="vt-card-open"]'));
    await expect(window.VT.peek.open).toHaveBeenCalledWith([{ type: 'page', id: 'model:conv-m' }]);
    await expect(window.VT.cards.lookup('model:conv-m').href).toBe(FACETS.model['conv-m'].page);
    const frame = canvasElement.querySelector('[data-testid="peek"] iframe');
    await expect(frame.getAttribute('sandbox')).toBe('allow-scripts');
    await expect(frame.getAttribute('sandbox')).not.toContain('allow-same-origin');
    if (frame.dataset.loaded !== '1') await new Promise((r) => frame.addEventListener('load', r, { once: true }));
    await expect(frame.dataset.loaded).toBe('1');
    await expect(frame.contentDocument).toBeNull();   // an opaque origin: the page cannot reach this one
  },
};

/** No image in the catalog (image: null): no image box at all, no placeholder. */
export const NoImage = {
  name: 'No image',
  args: { entity: 'model:heur-b' },
  render,
  play: async ({ canvasElement }) => {
    await hoverCard(canvasElement);
    await expect(card().querySelector('.vtc-media')).toBeNull();
    await expect(card().textContent).toContain('Heuristic B');
  },
};

/** A long summary: clamped with an ellipsis, the full text in its title; still at most four facts. */
export const LongSummary = {
  name: 'Long summary',
  args: { entity: 'model:ptx-l' },
  render,
  play: async ({ canvasElement }) => {
    await hoverCard(canvasElement);
    const sum = card().querySelector('.vtc-sum');
    await expect(sum.title).toBe(FACETS.model['ptx-l'].summary);
    await expect([...card().querySelectorAll('.vtc-facts dt')].map((dt) => dt.textContent)).toEqual(['input', 'output', 'trains', 'params']);
    const box = card().getBoundingClientRect();
    await expect(box.bottom).toBeLessThanOrEqual(window.innerHeight);
  },
};

/** No page (page: null): no "Open page" link, and Enter on the name opens nothing. */
export const NoPageLink = {
  name: 'No page link',
  args: { entity: 'model:diff-s' },
  render,
  play: async ({ canvasElement }) => {
    const name = await hoverCard(canvasElement);
    await expect(card().querySelector('[data-testid="vt-card-open"]')).toBeNull();
    name.focus();
    await userEvent.keyboard('{Enter}');
    await expect(window.VT.peek.open).not.toHaveBeenCalled();
  },
};

/** Keyboard: Tab to the name shows the card; Enter opens the page; Esc hides the card. */
export const KeyboardFocus = {
  name: 'Keyboard focus',
  render,
  play: async ({ canvasElement }) => {
    const name = canvasElement.querySelector('[data-testid="name"]');
    await userEvent.tab();
    await expect(document.activeElement).toBe(name);
    await shown(name.dataset.entity);
    await expect(name.getAttribute('aria-describedby')).toBe('vt-card');
    await expect(card().getAttribute('role')).toBe('tooltip');
    await userEvent.keyboard('{Escape}');
    await expect(card().hidden).toBe(true);
    await userEvent.keyboard('{Enter}');
    await expect(window.VT.peek.open).toHaveBeenCalledTimes(1);
  },
};

/** A page every env shares (envs.html): Open page deep-links to the env's section. */
export const SharedPage = {
  name: 'Shared page · deep link',
  args: { entity: 'env:t0/mug' },
  render,
  play: async ({ canvasElement }) => {
    await hoverCard(canvasElement);
    await userEvent.click(card().querySelector('[data-testid="vt-card-open"]'));
    const [seg] = window.VT.peek.open.mock.calls[0][0];
    await expect(seg).toEqual({ type: 'page', id: 'env:t0/mug' });
    await expect(window.VT.cards.lookup(seg.id).href).toBe(`${FACETS.env['t0/mug'].page}#env-t0-mug`);
  },
};

/** No peek container on the page: Open page opens a new tab (noopener) holding only a sandboxed frame of the page. */
export const NoPeek = {
  name: 'No peek · sandboxed new tab',
  args: { peek: false },
  render,
  play: async ({ canvasElement }) => {
    window.open = fn();
    await hoverCard(canvasElement);
    await userEvent.click(card().querySelector('[data-testid="vt-card-open"]'));
    await expect(window.open).toHaveBeenCalledTimes(1);
    const [wrapper, target, features] = window.open.mock.calls[0];
    await expect([target, features]).toEqual(['_blank', 'noopener']);
    await expect(wrapper).toMatch(/^blob:/);   // never the page itself, which would run its scripts on this origin
    const html = await (await fetch(wrapper)).text();
    await expect(html).toContain('<iframe sandbox="allow-scripts"');
    await expect(html).not.toContain('allow-same-origin');
    await expect(html).not.toMatch(/<script/i);
    await expect(html).toContain(new URL(FACETS.model['conv-m'].page, location.href).href);
  },
};
