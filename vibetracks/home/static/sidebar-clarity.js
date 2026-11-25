/* TEMPORARY (Zach, Nov 25 2026, Daily Note "improving clarity of side bar"): the bottom-right drop-down that switches how
   the nested sidebar shows depth (sidebar-clarity.css has the five variants), and the marks the branch variants read.
   WHY a drop-down that remembers the pick and not a URL flag: Zach's convention for gated variants. The pick is a view
   preference of this viewer, kept in the page's own preferences (VT.S.sideClarity, like the sidebar's width), so it
   writes nothing and has no verb. Once he picks, the pick moves into home.css and this file goes. */
(function () {
  const VARIANTS = [
    ['guides', 'Faint lines + your branch (recommended)'],
    ['trail', 'Your branch only'],
    ['hover', 'Lines on hover'],
    ['notion', 'Wider steps, no lines'],
    ['today', 'Today'],
  ];
  const DEFAULT = 'guides';
  const ids = VARIANTS.map((v) => v[0]);
  const pick = () => (VT.S && ids.includes(VT.S.sideClarity) ? VT.S.sideClarity : DEFAULT);
  const apply = () => { document.documentElement.dataset.clarity = pick(); };
  apply();

  /** The selected row's branch, in every list of the sidebar: its ancestors get .vt-anc, and each row from the top
   *  ancestor down to it gets --gpath, the number of its guides (from the left) that lead to the selected row. */
  function mark() {
    for (const list of document.querySelectorAll('.side [role="tree"]')) {
      const rows = [...list.querySelectorAll('.srow.tnode[data-depth]')];
      for (const r of rows) { r.classList.remove('vt-anc'); r.style.removeProperty('--gpath'); }
      const sel = rows.findIndex((r) => r.classList.contains('sel'));
      if (sel < 0) continue;
      const depth = (r) => +r.dataset.depth || 0;
      const anc = [];
      for (let i = sel - 1, need = depth(rows[sel]); i >= 0 && need > 0; i--) {
        const d = depth(rows[i]);
        if (d < need) { anc[d] = i; need = d; }
      }
      anc.forEach((i) => rows[i].classList.add('vt-anc'));
      // depth-first order: every row between the top ancestor and the selected row is inside the branch, so its guides
      // up to the deepest ancestor already passed are the branch's
      let m = -1;
      for (let i = anc.length ? anc[0] : sel; i <= sel; i++) {
        while (m + 1 < anc.length && anc[m + 1] <= i) m++;
        const n = Math.min(m + 1, depth(rows[i]));
        if (n > 0) rows[i].style.setProperty('--gpath', String(n));
      }
    }
  }
  // the sidebar is drawn again on every render; mark it right after, before it is painted
  let queued = false;
  new MutationObserver(() => {
    if (queued) return;
    queued = true;
    queueMicrotask(() => { queued = false; mark(); });
  }).observe(document.documentElement, { childList: true, subtree: true });

  function mountSwitch() {
    if (document.querySelector('.vt-clarity-switch')) return;
    const box = document.createElement('label');
    box.className = 'vt-clarity-switch';
    box.dataset.testid = 'vt-clarity-switch';
    box.title = 'Temporary: how the sidebar shows depth. Your pick is remembered.';
    box.append('Sidebar depth');
    const select = document.createElement('select');
    select.setAttribute('aria-label', 'How the sidebar shows depth');
    for (const [id, text] of VARIANTS) select.add(new Option(text, id, false, id === pick()));
    select.addEventListener('change', () => {
      VT.S.sideClarity = select.value;
      VT.save();
      apply();
      mark();
    });
    box.append(select);
    document.body.append(box);
  }
  if (document.body) mountSwitch(); else document.addEventListener('DOMContentLoaded', mountSwitch);
})();
