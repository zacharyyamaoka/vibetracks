/* Files and Skills mount only when opened. The displayed dashboard revision identifies every Git read. */
import { ensureKitCss, loadResize, loadViews } from '../core/kit.js';
import { mountNotePage, NOTE_CSS } from '../core/notes.js';
import { routeOf } from '../core/route.js';
import { adoptCss } from '../core/tokens.js';

const CSS = `
.bbwf { padding: 14px 20px 24px; color: var(--bb-fg); min-width: 0; font-size: 13px; }
.bbwf-head, .bbwf-path { display: flex; align-items: center; gap: 12px; padding: 9px 12px; min-width: 0; }
.bbwf-head { padding: 0 0 10px; }
.bbwf-head h1 { font-size: 17px; margin: 0; }
.bbwf-head code { color: var(--bb-muted); font-size: 12px; }
.bbwf button, .bbwf a { font: inherit; }
.bbwf-head button, .bbwf-overview { border: 1px solid var(--bb-border); border-radius: 6px; background: var(--bb-bg); color: inherit; padding: 4px 8px; cursor: pointer; }
.bbwf-frame { position: relative; display: flex; align-items: stretch; border: 1px solid var(--bb-border); border-radius: 8px; }
.bbwf-nav { flex: 0 0 var(--data-panel-width, 248px); min-width: 0; max-width: 57%; border-inline-end: 1px solid var(--bb-border); }
.bbwf-nav[hidden] { display: none; }
.bbwf[data-mode="skills"] .bbwf-nav { flex-basis: var(--data-panel-width, 330px); }
.bbwf-tree { padding: 7px 5px; max-height: max(420px, calc(100dvh - 158px)); overflow: auto; }
.bbwf-tree details { padding-inline-start: 13px; }
.bbwf-tree > details { padding-inline-start: 0; }
.bbwf-tree summary, .bbwf-file { display: block; width: 100%; border: 0; border-radius: 5px; background: none; color: inherit; cursor: pointer; padding: 4px 6px; text-align: start; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.bbwf-tree summary { list-style: none; }
.bbwf-tree summary::-webkit-details-marker { display: none; }
.bbwf-tree summary::before { content: '›'; color: var(--bb-muted); display: inline-block; width: 12px; }
.bbwf-tree details[open] > summary::before { transform: rotate(90deg); }
.bbwf-file { padding-inline-start: 19px; }
.bbwf-file[disabled] { cursor: default; color: var(--bb-muted); }
.bbwf-file[aria-current="true"], .bbwf-overview[aria-current="true"], .bbwf-tree summary:hover, .bbwf-file:not([disabled]):hover { background: var(--bb-soft, rgba(128,128,128,.14)); }
.bbwf-preview { flex: 1 1 0; min-width: 0; }
.bbwf-path { border-block-end: 1px solid var(--bb-border); justify-content: space-between; flex-wrap: wrap; }
.bbwf-path code, .bbwf-related a { overflow-wrap: anywhere; }
.bbwf-path a, .bbwf-related a, .bbwf a.bbwf-external { color: var(--bb-accent); }
.bbwf-paper { padding: 10px; min-height: 220px; }
.bbwf-paper pre { white-space: pre-wrap; overflow-wrap: anywhere; font: 13px/1.5 var(--bb-mono, monospace); padding: 4px 8px; margin: 0; }
.bbwf-paper .bb-note-solo { border: 0; padding-inline: 7px; }
.bbwf-state { color: var(--bb-muted); margin: 12px; font-size: 13px; }
.bbwf-skills { padding: 9px; min-width: 0; max-height: max(390px, calc(100dvh - 158px)); overflow: auto; }
.bbwf-overview { margin: 0 0 10px; }
.bbwf-skills data-views { --data-height: auto; }
.bbwf-related { display: flex; gap: 8px 14px; flex-wrap: wrap; padding: 0 12px 9px; font-size: 13px; }
@media (max-width: 700px) {
  .bbwf { padding: 10px; }
  .bbwf-frame { flex-direction: column; }
  .bbwf-nav, .bbwf[data-mode="skills"] .bbwf-nav { flex: none; max-width: none; border-inline-end: 0; border-block-end: 1px solid var(--bb-border); }
  .bbwf-tree, .bbwf-skills { max-height: min(36dvh, 360px); }
}
`;

const contents = new Map();
const el = (tag, cls = '', text = '') => {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text) node.textContent = text;
  return node;
};
const leaf = (path) => path.split('/').at(-1);
const folderOf = (path) => path.slice(0, path.lastIndexOf('/') + 1);
const fileLink = (page, path) => `#${routeOf(page, { path })}`;
const validRev = (ref) => typeof ref === 'string' && /^(?:[0-9a-f]{40}|[0-9a-f]{64})$/.test(ref);

function requestUrl(stateUrl, name, ref, path) {
  const url = new URL(name, stateUrl);
  url.searchParams.set('ref', ref);
  if (path !== undefined) url.searchParams.set('path', path);
  return url.href;
}

async function read(url, signal) {
  const response = await fetch(url, { credentials: 'same-origin', signal });
  if (!response.ok) throw new Error(response.status === 404 ? 'The repository is unavailable here.' : 'The Git snapshot could not be read.');
  if (!response.headers.get('content-type')?.includes('application/json')) throw new Error('The repository is unavailable here.');
  return response.json();
}

function listing(stateUrl, ref) {
  const url = requestUrl(stateUrl, 'repo-files.json', ref);
  if (!contents.has(url)) {
    contents.set(url, read(url).catch((error) => { contents.delete(url); throw error; }));
  }
  return contents.get(url);
}

function repoUrl(repository, ref, path) {
  const root = typeof repository === 'string' && /^https:\/\/github\.com\/[\w.-]+\/[\w.-]+\/?$/.test(repository)
    ? repository.replace(/\/$/, '') : null;
  return root && path ? `${root}/blob/${ref}/${path.split('/').map(encodeURIComponent).join('/')}` : root;
}

function external(url, label) {
  const link = el('a', 'bbwf-external', label);
  link.href = url;
  link.target = '_blank';
  link.rel = 'noopener noreferrer';
  return link;
}

function inRepo(href, path) {
  try {
    const origin = 'https://repository.invalid';
    const url = new URL(href, `${origin}/${path.split('/').map(encodeURIComponent).join('/')}`);
    return url.origin === origin ? decodeURIComponent(url.pathname.slice(1)) : null;
  } catch { return null; }
}

function workspaceMarkdownLinks(files, selected, open) {
  return {
    path: (href) => files.get(inRepo(href, selected)),
    row: (target) => {
      const path = inRepo(target.split('#')[0], selected);
      if (!path) return null;
      const direct = files.get(path) || files.get(`${path}.md`);
      if (direct) return direct;
      const name = leaf(path).replace(/\.md$/i, '');
      const matches = [...files.values()].filter((file) => leaf(file.path).replace(/\.md$/i, '') === name);
      return matches.length === 1 ? matches[0] : null;
    },
    open,
  };
}

export async function mountLandingGuide(section, stateUrl, ref) {
  const snapshot = validRev(ref) ? await listing(stateUrl, ref) : null;
  const path = snapshot?.overview;
  if (!path || snapshot.ref !== ref) { section.hidden = true; return; }
  const file = await read(requestUrl(stateUrl, 'repo-file.json', ref, path));
  if (file.ref !== ref || file.path !== path || file.kind !== 'text') { section.hidden = true; return; }

  adoptCss('bb-landing-agent-guide', NOTE_CSS);
  section.querySelector('[data-agent-guide-path]').textContent = path;
  const files = new Map(snapshot.files.map((entry) => [entry.path, entry]));
  const links = workspaceMarkdownLinks(files, path, (entry) => {
    location.href = new URL(`dashboard/${fileLink('files', entry.path)}`, new URL('../', stateUrl)).href;
  });
  await mountNotePage(section.querySelector('[data-agent-guide-body]'), {
    text: file.text, path, site: new URL('../', stateUrl).href, links,
  }).ready;
}

function fileTree(files, select) {
  const pane = el('div', 'bbwf-tree');
  const root = { dirs: new Map(), files: [] };
  const rows = new Map();
  for (const file of files) {
    const parts = file.path.split('/');
    const name = parts.pop();
    let at = root;
    for (const part of parts) {
      if (!at.dirs.has(part)) at.dirs.set(part, { dirs: new Map(), files: [] });
      at = at.dirs.get(part);
    }
    at.files.push({ ...file, name });
  }
  function render(host, node) {
    const children = document.createDocumentFragment();
    for (const [name, child] of node.dirs) {
      const group = el('details');
      const summary = el('summary', '', name);
      summary.title = name;
      group.append(summary);
      // WHY lazy branches: opening Files on a track with thousands of entries should never mount an entire DOM tree.
      group.addEventListener('toggle', () => { if (group.open && !group.dataset.loaded) expand(group, child); });
      group.workspaceBranch = child;
      children.append(group);
    }
    for (const file of node.files) {
      const row = el('button', 'bbwf-file', file.name);
      row.type = 'button';
      row.title = file.path;
      row.disabled = file.kind === 'unavailable';
      row.addEventListener('click', () => select(file.path));
      rows.set(file.path, row);
      children.append(row);
    }
    host.append(children);
  }
  function expand(group, branch) {
    group.dataset.loaded = '1';
    render(group, branch);
  }
  render(pane, root);
  pane.addEventListener('keydown', (event) => {
    const row = event.target.closest('summary, .bbwf-file');
    if (!row) return;
    const visible = [...pane.querySelectorAll('summary, .bbwf-file:not([disabled])')].filter((item) => item.getClientRects().length);
    const at = visible.indexOf(row);
    const group = row.tagName === 'SUMMARY' ? row.parentElement : null;
    let target;
    if (event.key === 'ArrowDown') target = visible[at + 1];
    else if (event.key === 'ArrowUp') target = visible[at - 1];
    else if (event.key === 'Home') target = visible[0];
    else if (event.key === 'End') target = visible.at(-1);
    else if (event.key === 'ArrowRight' && group) {
      if (!group.open) group.open = true;
      else target = visible[at + 1];
    } else if (event.key === 'ArrowLeft') {
      if (group?.open) group.open = false;
      else target = (group ? group.parentElement.closest('details') : row.closest('details'))?.querySelector(':scope > summary');
    } else return;
    event.preventDefault();
    target?.focus();
  });
  const update = (path) => {
    let host = pane;
    for (const part of path.split('/').slice(0, -1)) {
      const group = [...host.children].find((item) => item.tagName === 'DETAILS' && item.firstElementChild?.textContent === part);
      if (!group) break;
      if (!group.dataset.loaded) expand(group, group.workspaceBranch);
      group.open = true;
      host = group;
    }
    pane.querySelector('[aria-current="true"]')?.removeAttribute('aria-current');
    rows.get(path)?.setAttribute('aria-current', 'true');
  };
  return { pane, update };
}

async function skillTable(pane, skills, stateUrl, signal) {
  if (!skills.length) {
    pane.append(el('p', 'bbwf-state', 'Add a skills/<name>/SKILL.md file to this repository to list a skill here.'));
    return;
  }
  const waiting = el('p', 'bbwf-state', 'Loading skills…');
  pane.append(waiting);
  try {
    await loadViews();
    if (signal.aborted || !pane.isConnected) return;
    const views = el('data-views');
    views.setAttribute('no-url', '');
    views.setAttribute('toolbar', 'compact');
    views.setAttribute('aria-label', 'Track skills');
    views.base = { views: [{ type: 'table', name: 'Skills', order: ['name', 'description'] }], open: { mode: 'link', url: 'url' } };
    views.data = {
      id: `blackbox/workspace-skills/${new URL(stateUrl).pathname}`, title: 'Skills', titleProperty: 'name', linkProperty: 'url',
      properties: { name: { label: 'Skill', type: 'text', width: 118 }, description: { label: 'When to use it', type: 'text', width: 186 },
        url: { type: 'text', hidden: true }, path: { type: 'text', hidden: true } },
      rows: skills.map((skill) => ({ ...skill, url: new URL(fileLink('skills', skill.path), location.href).href })),
    };
    waiting.replaceWith(views);
  } catch { waiting.textContent = 'The skills table could not be opened.'; }
}

export async function mountWorkspaceFiles(host, { page, stateUrl, ref, repository, path, signal }) {
  adoptCss('bb-workspace-files', CSS + NOTE_CSS);
  const shell = el('section', 'bbwf');
  shell.dataset.mode = page;
  shell.dataset.state = 'loading';
  const title = page === 'files' ? 'Files' : 'Skills';
  const top = el('header', 'bbwf-head');
  top.append(el('h1', '', title));
  shell.append(top);
  host.replaceChildren(shell);
  const status = el('p', 'bbwf-state', 'Reading the repository…');
  status.setAttribute('role', 'status');
  shell.append(status);
  const notice = (message) => {
    status.textContent = message;
    const url = repoUrl(repository);
    if (url) status.append(' ', external(url, 'Open repository on GitHub'));
    shell.dataset.state = 'ready';
  };
  // WHY local only: the published dashboard never retrieves an arbitrary repository file or its manifest.
  if (!['127.0.0.1', 'localhost', '[::1]'].includes(location.hostname) || !validRev(ref)) {
    notice('Open this track in local Vibe Tracks or Blackbox to browse its committed files.');
    return;
  }
  let snapshot;
  try { snapshot = await listing(stateUrl, ref); }
  catch (error) { if (!signal.aborted) notice(error.message); return; }
  if (signal.aborted) return;
  if (snapshot.ref !== ref || !Array.isArray(snapshot.files) || !Array.isArray(snapshot.skills)) {
    notice('The repository revision has changed. Reload the dashboard to browse the current revision.');
    return;
  }
  if (!snapshot.files.length) { notice('This Git revision has no files.'); return; }
  status.remove();
  const frame = el('div', 'bbwf-frame');
  const nav = el('aside', 'bbwf-nav');
  nav.setAttribute('aria-label', page === 'files' ? 'File tree' : 'Agent context and skills');
  const toggle = el('button');
  toggle.type = 'button';
  const sayToggle = () => {
    toggle.textContent = nav.hidden ? 'Show list' : page === 'files' ? 'Hide tree' : 'Hide list';
    toggle.setAttribute('aria-expanded', String(!nav.hidden));
  };
  toggle.addEventListener('click', () => { nav.hidden = !nav.hidden; sayToggle(); });
  sayToggle();
  const revision = el('code', '', ref.slice(0, 8));
  revision.title = ref;
  top.append(revision, toggle);
  const preview = el('section', 'bbwf-preview');
  preview.setAttribute('aria-label', 'File preview');
  frame.append(nav, preview);
  shell.append(frame);
  const files = new Map(snapshot.files.map((file) => [file.path, file]));
  const allowed = (name) => name === snapshot.overview || snapshot.skills.some((skill) => name.startsWith(folderOf(skill.path)));
  let tree;
  let active;
  let note;
  let resize;
  let controller;
  signal.addEventListener('abort', () => { controller?.abort(); note?.destroy(); resize?.destroy(); }, { once: true });
  function relatedFiles(selected) {
    const skill = snapshot.skills.find((item) => selected.startsWith(folderOf(item.path)));
    if (!skill) return null;
    const related = el('div', 'bbwf-related');
    related.setAttribute('aria-label', 'Files in this skill');
    for (const name of files.keys()) {
      if (name === selected || !name.startsWith(folderOf(skill.path))) continue;
      const link = el('a', '', name.slice(folderOf(skill.path).length));
      link.href = fileLink('skills', name);
      related.append(link);
    }
    return related.childElementCount ? related : null;
  }
  function markdownLinks(selected) {
    return workspaceMarkdownLinks(files, selected, (file) => {
      if (page === 'skills' && !allowed(file.path)) location.hash = fileLink('files', file.path);
      else select(file.path);
    });
  }
  async function select(selected) {
    if (!files.has(selected) || active === selected) return;
    active = selected;
    tree?.update(selected);
    overviewButton?.setAttribute('aria-current', selected === snapshot.overview ? 'true' : 'false');
    controller?.abort();
    controller = new AbortController();
    const fileSignal = controller.signal;
    note?.destroy();
    const header = el('div', 'bbwf-path');
    header.append(el('code', '', selected));
    const url = repoUrl(repository, ref, selected);
    if (url) header.append(external(url, 'On GitHub'));
    const paper = el('div', 'bbwf-paper');
    paper.append(el('p', 'bbwf-state', 'Opening file…'));
    preview.replaceChildren(header, paper);
    const related = page === 'skills' && relatedFiles(selected);
    if (related) header.after(related);
    preview.dataset.path = selected;
    preview.dataset.state = 'loading';
    try {
      if (files.get(selected).kind === 'unavailable') throw new Error('This filename could not be read as UTF-8.');
      const file = await read(requestUrl(stateUrl, 'repo-file.json', ref, selected), fileSignal);
      if (fileSignal.aborted) return;
      if (file.ref !== ref || file.path !== selected) throw new Error('The file revision has changed. Reload the dashboard.');
      const messages = { binary: 'This file is binary.', symlink: 'This entry is a symbolic link.', submodule: 'This entry is a Git submodule.',
        large: 'This file is too large for the text preview.' };
      if (file.kind !== 'text') paper.replaceChildren(el('p', 'bbwf-state', messages[file.kind] || 'No preview for this file.'));
      else if (!/\.md(?:own)?$/i.test(selected)) paper.replaceChildren(el('pre', '', file.text));
      else {
        paper.replaceChildren();
        note = mountNotePage(paper, { text: file.text, path: selected, site: new URL('../', stateUrl).href, links: markdownLinks(selected) });
        await note.ready;
      }
    } catch (error) { if (!fileSignal.aborted) paper.replaceChildren(el('p', 'bbwf-state', error.message)); }
    if (!fileSignal.aborted) preview.dataset.state = 'ready';
  }
  let overviewButton;
  if (page === 'files') {
    tree = fileTree(snapshot.files, select);
    nav.append(tree.pane);
  } else {
    const pane = el('div', 'bbwf-skills');
    if (snapshot.overview) {
      overviewButton = el('button', 'bbwf-overview', snapshot.overview);
      overviewButton.type = 'button';
      overviewButton.addEventListener('click', () => select(snapshot.overview));
      pane.append(overviewButton);
    }
    nav.append(pane);
    void skillTable(pane, snapshot.skills, stateUrl, signal);
  }
  ensureKitCss();
  loadResize().then(({ makeResizable }) => {
    if (!signal.aborted) resize = makeResizable(nav, { min: 168, max: 600, keep: 230, key: `blackbox/workspace/${page}`,
      label: page === 'files' ? 'the file tree' : 'the skills list' });
  }).catch(() => {});
  const available = path && files.has(path) && (page === 'files' || allowed(path));
  const fallback = page === 'files' ? (files.has('README.md') ? 'README.md' : snapshot.files[0]?.path)
    : snapshot.overview || snapshot.skills[0]?.path;
  const selected = available ? path : fallback;
  if (selected) await select(selected);
  else preview.append(el('p', 'bbwf-state', 'Add an AGENT.md overview or a folder under skills/ to describe how this agent works.'));
  if (!signal.aborted) shell.dataset.state = 'ready';
}
