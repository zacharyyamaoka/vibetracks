import { BBElement } from '../core/element.js';
import { loadViews } from '../core/kit.js';
import { mountNotePage, NOTE_CSS } from '../core/notes.js';
import { register } from '../core/registry.js';
import { routeOf, splitRoute } from '../core/route.js';
import schema from './bb-transcripts.schema.js';

const BASE = {
  open: { mode: 'side', splitAt: 980 },
  properties: {
    title: { displayName: 'Session' }, agent: { displayName: 'Agent' },
    started: { displayName: 'Started', type: 'datetime' }, availability: { displayName: 'Archive' },
  },
  views: [
    { type: 'table', name: 'Sessions', order: ['title', 'agent', 'started', 'availability'],
      sort: [{ property: 'started', direction: 'ASC' }] },
    { type: 'timeline', name: 'Timeline', start: 'started', title: 'title', color: 'agent',
      groupBy: { property: 'agent', direction: 'ASC' } },
  ],
};

function openPart(host, { row }, context) {
  let mounted;
  let generation = 0;
  let shown;
  const tools = document.createElement('div');
  tools.className = 'bb-transcript-tools';
  const status = document.createElement('p');
  status.className = 'bb-muted';
  status.setAttribute('role', 'status');
  const body = document.createElement('div');
  host.replaceChildren(tools, status, body);

  async function load(part) {
    const request = ++generation;
    mounted?.destroy();
    body.replaceChildren();
    status.textContent = part === undefined ? 'This transcript export is unavailable on this machine.' : 'Opening transcript…';
    if (part === undefined) return;
    try {
      const text = await context.transcriptPart(row.session, part);
      if (request !== generation) return;
      if (text === null) {
        status.textContent = 'This transcript export is no longer available for the displayed build.';
        return;
      }
      status.textContent = '';
      // WHY disable images: a passive review of private chat should never contact a URL in that chat.
      mounted = mountNotePage(body, { text, disableImages: true });
    } catch {
      if (request === generation) status.textContent = 'Could not open the transcript export.';
    }
  }

  function update(next) {
    if (!next || shown === next.id) return;
    row = next;
    shown = next.id;
    tools.replaceChildren();
    const permalink = document.createElement('a');
    permalink.href = `#${routeOf('agents', { session: row.session })}`;
    permalink.textContent = 'Link to this transcript';
    tools.append(permalink);
    if (row.parts.length > 1) {
      const label = document.createElement('label');
      label.textContent = 'Day ';
      const select = document.createElement('select');
      for (const { day, part } of row.parts) select.add(new Option(day ?? `Part ${part + 1}`, part));
      select.addEventListener('change', () => load(Number(select.value)));
      label.append(select);
      tools.append(label);
    }
    load(row.parts[0]?.part);
  }

  update(row);
  return { update, destroy() { generation += 1; mounted?.destroy(); } };
}

export class BBTranscripts extends BBElement {
  static schema = schema;
  static css = NOTE_CSS + `
.bb-section[data-type="bb-transcripts"]:has(bb-transcripts[hidden]) { display: none; }
bb-transcripts h2 { font-size: 16px; margin: .25rem 0 .7rem; }
bb-transcripts data-views { height: 360px; }
/* WHY this record opens for the prompt. Source mode still shows the archive header verbatim. */
bb-transcripts .md-properties-block { display: none; }
.bb-transcript-tools { display: flex; flex-wrap: wrap; gap: .5rem; }
.bb-transcript-tools:empty, bb-transcripts [role="status"]:empty { display: none; }
.bb-transcript-tools select { font: inherit; color: inherit; background: var(--bb-bg); padding: 4px; border: 1px solid var(--bb-rule); }
`;

  connectedCallback() {
    this.hidden = true;
    super.connectedCallback();
  }

  async render() {
    const context = this.context;
    const query = splitRoute(location.hash).query;
    const selected = this.settings.session || query.session;
    const rows = await context.transcriptIndex?.();
    if (!this.isConnected || this.context !== context) return;
    if (!rows?.length) {
      // A public Agents page has no private section. An explicit link explains why it cannot open there.
      this.hidden = !selected && query.tab !== 'transcripts';
      if (!this.hidden) this.empty('No local transcript archive is available for the displayed build.');
      return;
    }
    const { stringifyBase } = await loadViews();
    if (!this.isConnected || this.context !== context) return;
    const title = document.createElement('h2');
    title.textContent = 'Session transcripts';
    const views = document.createElement('data-views');
    views.setAttribute('no-url', '');
    views.setAttribute('aria-label', 'Session transcripts');
    views.base = structuredClone(BASE);
    views.baseText = stringifyBase(BASE);
    views.data = { id: 'bb-transcripts', titleProperty: 'title', rows: rows.map((row) => ({ ...row, id: row.session,
      availability: row.parts.length ? 'Available' : 'Unavailable' })) };
    views.pageRenderer = (host, state) => openPart(host, state, context);
    if (selected && rows.some((row) => row.session === selected)) {
      views.addEventListener('data-views-render', () => views.openPeek(selected), { once: true });
    }
    this.replaceChildren(title, views);
    if (selected && !rows.some((row) => row.session === selected)) {
      const missing = document.createElement('p');
      missing.setAttribute('role', 'status');
      missing.textContent = 'This session is not registered in the transcript archive for the displayed build.';
      title.after(missing);
    }
    this.hidden = false;
    if (selected || query.tab === 'transcripts') requestAnimationFrame(() => this.scrollIntoView({ block: 'start' }));
  }
}

register(BBTranscripts);
