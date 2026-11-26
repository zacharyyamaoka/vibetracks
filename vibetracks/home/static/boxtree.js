/* Vibe Tracks home · the sidebar's tree of boxes on Headless Tree (PEP 0030).

   Zach, Nov 24 2026: "and it supports that easily we can just like drag to reorder the tracks in the side bar. (So I think
   we should deinftily use like a stock tree here etc to get thoose nice folder/drag and drop reordering interactions)".

   Headless Tree (@headless-tree/core, MIT, no dependencies; vendor/headless-tree, tools/vendor_headless_tree.py) is the
   tree model and the drag: which rows a drop lands between, onto or out to the left of (its reparenting), where the drop
   line goes, the refusal of a drop into a row's own subtree, and its keyboard drag (Ctrl+Shift+D, ↑ ↓, Enter, Esc). It
   renders nothing: the rows stay sidebar.js's own (boxes.js hands it their elements). This file is only the seam: the
   tree's settings, and a drop turned into act/tree's move, the one `vt tree move` makes (core.boxes.apply).

   Loaded by the page as a plain script (VT.boxTree) and by node as a module (tests/test_stock_tree.py drives Headless
   Tree's own handlers through it); it never imports the package itself, the caller hands it over. */
(function (root) {
  'use strict';
  /** The tree's root: the top level. WHY '/': a box's id is its folder's basename, which can never be '/'. */
  const ROOT = '/';
  /** Headless Tree's focus moves (↑ ↓ ← → Home End), switched off: sidebar.js moves the focus through the rows already,
   *  and two handlers on one key would move it twice. Its drag keys stay on. */
  const NAV = ['focusNextItem', 'focusPreviousItem', 'expandOrDown', 'collapseOrUp', 'focusFirstItem', 'focusLastItem'];

  const ordered = (target) => target && 'childIndex' in target;

  /** A drop as act/tree's move ({op: move, id, parent[, before | after]}), or null when it would change nothing.
   *  Onto a row: its last child (`vt tree move --parent`); between rows: before the row it lands above, else after the
   *  last of its new siblings, among the siblings as shown (the dragged row left out, as Headless Tree counts them). */
  function moveOf(items, target) {
    const item = items && items[0];
    if (!item || !target || !target.item) return null;
    const id = item.getId(), to = target.item.getId();
    const body = { op: 'move', id, parent: to === ROOT ? null : to };
    if (!ordered(target)) return to === id ? null : body;
    const was = item.getParent() ? item.getParent().getId() : ROOT;
    if (was === to && item.getIndexInParent() === target.insertionIndex) return null;
    const siblings = target.item.getChildren().map((c) => c.getId()).filter((x) => x !== id);
    const at = target.insertionIndex;
    if (at < siblings.length) body.before = siblings[at];
    else if (siblings.length) body.after = siblings[siblings.length - 1];
    return body;
  }

  /** The tree over the rows shown. opts: children(id) (ROOT for the top level), name(id), canDrag(), onMove(body),
   *  onChange() (any state change: draw the drop line), indent (px per level, the rows' own --tree-ind). */
  function create(HT, opts) {
    const tree = HT.createTree({
      rootItemId: ROOT,
      getItemName: (item) => opts.name(item.getId()),
      isItemFolder: (item) => opts.children(item.getId()).length > 0,
      dataLoader: { getItem: (id) => ({ id }), getChildren: (id) => opts.children(id) || [] },
      indent: opts.indent || 14,
      // WHY a quarter: the middle half of a row is "onto it" (its child), the top and bottom quarters between rows, as the
      // sidebar's drag always measured it
      reorderAreaPercentage: 0.25,
      isRtl: false,
      // WHY never: a fold is this viewer's own (VT.S, sidebar.js); hovering must not open one under the pointer
      openOnDropDelay: 0,
      ignoreHotkeysOnInputs: true,
      canDrag: (items) => !!opts.canDrag(items),
      // a row may take any row as its parent; Headless Tree itself refuses the dragged row and its own subtree
      canDrop: opts.canDrop || (() => true),
      // WHY not awaited: Headless Tree holds its drag state until onDrop resolves, and the page must read the tree file
      // again (the write's own answer) with the drag over
      onDrop: (items, target) => { const body = moveOf(items, target); if (body) opts.onMove(body); },
      setState: () => { if (opts.onChange) opts.onChange(); },
      features: [HT.syncDataLoaderFeature, HT.hotkeysCoreFeature, HT.dragAndDropFeature, HT.keyboardDragAndDropFeature],
    });
    const presets = tree.getHotkeyPresets(), off = {};
    for (const name of NAV) if (presets[name]) off[name] = Object.assign({}, presets[name], { isEnabled: () => false });
    tree.setConfig((c) => Object.assign({}, c, { hotkeys: off }));
    tree.setMounted(true);
    tree.rebuildTree();
    return tree;
  }

  const api = { ROOT, NAV, create, moveOf, ordered };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  if (root && root.VT) root.VT.boxTree = api;
  else if (root) root.VTBoxTree = api;
})(typeof window !== 'undefined' ? window : globalThis);
