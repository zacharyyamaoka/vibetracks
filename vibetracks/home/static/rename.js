/* Vibe Tracks home · inline rename (r3, 2026-10-09). Zach: "I want to be able to double click to rename", like
   Claude's sidebar (Sources/Images/Pasted image 20261009111915.png: the name turns into its own text, selected).

   Double-click a track or project name, in the sidebar or the page title: the name becomes an input holding the
   name exactly, all of it selected. Enter or clicking away saves, Esc cancels and sends nothing. A save is one
   record (PEP 0011 §2.5): POST act/set {track, key: "vibe-title", value, base}, where base is the sha256 of the
   note's bytes as this page read them (refs.note), so the writer host applies it only to the note it was made
   against. A project is its top-level track and is renamed the same way. The title on the page changes when the
   writer host has applied the edit and the next bundle carries it, never before (truthful rendering).
   What was typed is sent as typed, never trimmed (vt serve refuses only empty or multi-line text).
   Absent, never greyed, when the bundle grants no `rename`. Sessions are never renamed: their titles are the agent's.

   Elements opt in with data-rename="<track|project>:<id>:<where>"; an area renders VT.rnInput() in place of the
   name while VT.isRenaming(kind, id, where). While the input has focus, app.js holds the 10 s re-render back. */
(function () {
  'use strict';
  const VT = window.VT;
  const esc = VT.esc;
  VT.editing = null;

  VT.isRenaming = (kind, id, where) => !!(VT.editing && VT.editing.kind === kind && VT.editing.id === id && VT.editing.where === where);
  VT.rnInput = (cls) => `<input class="rn${cls ? ' ' + cls : ''}" data-testid="vt-rename" value="${esc(VT.editing.original)}" aria-label="Rename ${esc(VT.editing.kind)}" spellcheck="false" autocomplete="off">`;
  VT.canRename = () => !!(VT.B && VT.B.can('rename'));

  // A project is its top-level track (PEP 0008): both rename the track's vibe-title.
  function current(kind, id) {
    const t = VT.findTrack(id);
    return t && (kind === 'track' || kind === 'project') ? { name: t.title } : null;
  }

  function end(rerender) {
    VT.editing = null;
    if (rerender !== false) VT.render();
  }

  /** sha256 (hex) of the note's bytes as fetched now through its ref, or null (no ref, no crypto, a failed read). */
  async function noteBase(id) {
    try {
      const doc = VT.B.track(id).data;
      const ref = doc && doc.refs ? VT.B.ref(doc.refs.note) : null;
      if (!ref || !(window.crypto && crypto.subtle)) return null;
      const r = await fetch(ref, { cache: 'no-cache' });
      if (!r.ok) return null;
      const digest = await crypto.subtle.digest('SHA-256', await r.arrayBuffer());
      return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, '0')).join('');
    } catch (err) { return null; }
  }

  async function save() {
    const e = VT.editing;
    if (!e || e.saving || e.cancelled) return;
    const input = document.querySelector('[data-testid="vt-rename"]');
    const value = input ? input.value : e.original;
    if (value === e.original) { end(); return; }
    e.saving = true;
    let message;
    try {
      const base = await (e.base || noteBase(e.id));
      const body = { track: e.id, key: 'vibe-title', value };
      if (base) body.base = base;
      const answer = await VT.B.act('set', body);
      const writer = VT.doc && VT.doc.generated_on && VT.doc.generated_on.host_name;
      message = answer.ok
        ? `Rename sent: ${writer ? writer + ' applies it' : 'the writer host applies it'}, then the page shows “${value}”.`
        : `Not renamed: ${(answer.body && answer.body.error) || 'HTTP ' + answer.status}`;
    } catch (err) {
      message = `Not renamed: ${err && err.message ? err.message : err}`;
    }
    end();
    VT.toast(message);
    VT.refresh();
  }

  function start(kind, id, where) {
    if (!VT.doc || !VT.canRename()) return;
    const now = current(kind, id);
    if (!now) return;
    // the note's bytes as this page sees them when the rename starts: the edit's base (fetched while the user types)
    VT.editing = { kind, id, where, original: now.name, base: noteBase(id) };
    VT.pop = null;
    VT.render();
    const input = document.querySelector('[data-testid="vt-rename"]');
    if (!input) { VT.editing = null; return; }
    input.focus();
    input.setSelectionRange(0, input.value.length);
    input.addEventListener('keydown', (ev) => {
      if (ev.key === 'Enter') { ev.preventDefault(); ev.stopPropagation(); save(); }
      else if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); VT.editing.cancelled = true; end(); }
      else ev.stopPropagation(); // typing 1-4 or k must not switch views
    });
    input.addEventListener('blur', () => { if (VT.editing && !VT.editing.cancelled && !VT.editing.saving) save(); });
    // A click inside the input must not reach the row's own action (navigate, fold).
    ['click', 'mousedown', 'dblclick'].forEach((type) => input.addEventListener(type, (ev) => ev.stopPropagation()));
  }
  /** Rename from a row's `···` menu (sidebar.js): the same inline input as a double-click. */
  VT.startRename = start;

  document.addEventListener('dblclick', (ev) => {
    const el = ev.target.closest && ev.target.closest('[data-rename]');
    // A row's fold chevron and its `···` take their own clicks (sidebar.js): double-clicking them never renames.
    if (!el || ev.target.closest('[data-testid="vt-rename"]') || ev.target.closest('[data-act="treefold"], [data-act="rowmenu"]')) return;
    const [kind, id, where] = el.dataset.rename.split(':');
    if (kind === 'project' && where === 'side' && el.dataset.act === 'sidefold') {
      // A header that folds on click (v2): the double-click's first click folded it (the second is ignored,
      // sidebar.js); undo that fold. A v1 project row opens on click instead, so there is nothing to undo.
      VT.S.side[id] = !VT.S.side[id];
      VT.save();
    }
    ev.preventDefault();
    const sel = window.getSelection && window.getSelection();
    if (sel) sel.removeAllRanges();
    start(kind, decodeURIComponent(id), where);
  });
})();
