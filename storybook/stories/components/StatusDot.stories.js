// core.js#VT.ui.statusDot({ kind, title }): Claude's status slot, the one dot every list on the home leads with.
import { expect } from 'storybook/test';
import { COMPONENT, PHONE, figure } from '../_shared/layers.js';

const VT = () => window.VT;
const KINDS = ['awaiting', 'running', 'ready', 'idle', 'error', 'done', 'asof'];
/** What each slot means (tokens.css, "Claude's status dots"), the words a reader needs beside the colour. */
const MEANS = {
  awaiting: 'waits on you',
  running: 'working now, on this machine',
  ready: 'new since you last looked',
  idle: 'nothing new',
  error: 'the last entry is an error',
  done: 'done or archived',
  asof: 'working on another machine, as of its last report',
};
const dot = ({ kind, title, word }) => `<span class="sb-row" style="gap:2px">${VT().ui.statusDot({ kind, title })}<span>${VT().esc(word)}</span></span>`;

export default {
  title: 'Components/Status dot',
  tags: ['autodocs'],
  ...COMPONENT,
  parameters: {
    ...COMPONENT.parameters,
    docs: { description: { component: 'The 16 px status slot that leads every track and session row: one of seven kinds, each with a fixed meaning. '
      + 'The colour is never the only signal: `title` carries the derived state\'s reason, and a list always prints the state word beside the dot. '
      + 'A kind the slot does not know renders a muted "?" named in its label, never an empty slot. `VT.ui.statusDot({ kind, title })` returns an HTML string.' } },
  },
  argTypes: {
    kind: { control: 'select', options: KINDS.concat('unknown-kind'), description: '`props.kind`: what the derived state means (see Foundations › Status language); anything else is the "?" fallback', table: { type: { summary: KINDS.join(' | ') } } },
    title: { control: 'text', description: '`props.title`: hover text, the reason the state was derived (the document\'s `state.why`)' },
    word: { control: 'text', description: 'Story only: the state word a list prints beside the dot' },
  },
  args: { kind: 'awaiting', title: '1 live session waiting (input needed)', word: 'Needs you' },
  render: (args) => figure('One status slot, as a list row leads with it', dot(args)),
};

export const Default = {
  play: async ({ canvasElement, args }) => {
    const slot = canvasElement.querySelector('.sd');
    await expect(slot.dataset.dot).toBe(args.kind);
    await expect(slot.getAttribute('title')).toBe(args.title);
  },
};

/** Every kind side by side with its meaning, in the home's rank order. `kinds` drives the list. */
export const EveryState = {
  name: 'Every state',
  args: { kinds: KINDS },
  argTypes: { kinds: { control: 'check', options: KINDS, description: 'Story only: the kinds to lay out' }, kind: { table: { disable: true } }, title: { table: { disable: true } }, word: { table: { disable: true } } },
  render: ({ kinds }) => figure(`${kinds.length} kinds, in the home's rank order`,
    `<div class="sb-specs">${kinds.map((k) => `${dot({ kind: k, title: MEANS[k], word: k })}<span class="sb-k">${MEANS[k] || ''}</span>`).join('')}</div>`),
  play: async ({ canvasElement, args }) => {
    const dots = [...canvasElement.querySelectorAll('[data-dot]')];
    await expect(dots.map((d) => d.dataset.dot)).toEqual(args.kinds);
    // the error slot is a glyph, never a dot: Claude's warning triangle
    await expect(canvasElement.querySelector('[data-dot="error"] svg')).not.toBeNull();
    // awaiting is amber, ready is blue: measured, not assumed
    const fill = (k) => getComputedStyle(canvasElement.querySelector(`[data-dot="${k}"] i`)).backgroundColor;
    await expect(fill('awaiting')).not.toBe(fill('ready'));
  },
};

/** The error kind: a warning glyph in the slot, not a red dot. */
export const ErrorGlyph = { name: 'Error', args: { kind: 'error', title: 'last agent entry is an error, 40 min ago · rate limit', word: 'Error' } };

/** Not measured: a kind the backend sent that this page does not know. A labelled "?", the slot keeps its width. */
export const NotMeasured = {
  name: 'Not measured (unknown kind)',
  args: { kind: 'unknown-kind', title: '', word: 'unknown' },
  play: async ({ canvasElement }) => {
    const slot = canvasElement.querySelector('[data-dot="unknown"]');
    await expect(slot).not.toBeNull();
    await expect(slot.dataset.kind).toBe('unknown-kind');
    await expect(slot.getAttribute('aria-label')).toBe('unknown status: unknown-kind');
    await expect(slot.textContent).toBe('?');
    // the slot keeps its width, so a row's text never jumps when the kind is new
    await expect(Math.round(slot.getBoundingClientRect().width)).toBeGreaterThan(0);
  },
};

/** Stale: another machine's session, working as of its last report (a still dot, never the live blink). */
export const Stale = {
  args: { kind: 'asof', title: 'working on bam-laptop, as of 26 min ago (its last report)', word: 'Working · as of 26 min ago' },
  play: async ({ canvasElement }) => {
    await expect(getComputedStyle(canvasElement.querySelector('[data-dot="asof"] i')).animationName).toBe('none');
  },
};

/** A long reason and a long word: the slot never shrinks, the word wraps in the story's frame. */
export const LongText = {
  name: 'Long text',
  args: { kind: 'running', title: 'working: 3 live sessions, the newest wrote 12 s ago in /home/bam/vibetracks/.claude/worktrees/agent-a5d1 and two more on other branches', word: 'Working on a very long branch name that does not fit a sidebar row at all' },
  parameters: { stageWidth: '320px' },
};

export const Phone = { name: 'Phone · 390', ...PHONE, args: { kinds: KINDS }, render: EveryState.render };
