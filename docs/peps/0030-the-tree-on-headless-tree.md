---
type: decision
id: "0030"
title: "The sidebar's tree and its drag on Headless Tree"
package: vibetracks
status: accepted
date: 2026-11-25
tags: [decision]
---

# 0030 — The sidebar's tree and its drag on Headless Tree

- **Status:** accepted 2026-11-25, on `vt/stock-tree` (lane T of the Vibe Tracks Agent, scored by `~/vibetracks_agent`'s
  ruler v2: S2.8, "the page loads a stock tree package", the last shall item failing). Numbered 0030: 0028 went to
  `vt/box-sites` (a box opens on its own site) and 0029 to `vt set --why`, both landed while this lane ran.
- **Source:** Zach's Daily Note, Nov 24 2026, "# Vibe tracks" (frozen in `vibetracks_agent/OBJECTIVES.md`, S2.8): *"and
  it supports that easily we can just like drag to reorder the tracks in the side bar. (So I think we should deinftily
  use like a stock tree here etc to get thoose nice folder/drag and drop reordering interactions)"*. The pick is the Nov 24
  prior-art sweep's (`vibetracks_agent/REFERENCES.md` "Tree and drag").
- **Builds on:** 0024 §4 (`act/tree move`, one `core.boxes.apply`) and §8 (this lane: "Headless Tree's core under the
  drag … to be swapped, the op unchanged"), 0027 §4 (a drag only in the manual tree), 0023 (a vendored kit is one build,
  at a versioned path), 0020 (parity).
- **Changes:** where the drag's model and behaviour come from, and one vendored package. The tree file, `act/tree`, the
  CLI, the rows' markup and look are unchanged.

## 1. Criteria

| # | Criterion | Weight |
|---|---|---|
| C1 | A stock component holds the tree model and the drag, not hand-rolled code (Zach's ask; *availability before originality*) | 35 |
| C2 | The rows keep Claude's look, pixel for pixel (S2.2: 0 of 22 off; S2.9's row anatomy) | 25 |
| C3 | Every move the sidebar had still works, by pointer and keyboard: between rows, onto a row, out to the left, own subtree refused, Alt+↑/↓ | 20 |
| C4 | No build step and no network: the page stays plain scripts, the stage and Zach's offline machines included | 10 |
| C5 | Small: the drag only; nothing else in the page changes | 10 |

| Option | C1 | C2 | C3 | C4 | C5 | Total |
|---|---|---|---|---|---|---|
| **A. Headless Tree's core (`@headless-tree/core` 1.8.1), vanilla** | 5 | 5 | 5 | 5 | 4 | **98** |
| B. Atlassian Pragmatic drag and drop + its tree-item hitbox | 3 | 5 | 4 | 4 | 3 | 77 |
| C. Keep PEP 0024's pointer handler | 0 | 5 | 5 | 5 | 5 | 65 |

A renders nothing (the rows stay sidebar.js's), has no dependencies, and holds the whole tree model: the flat list of
rows with their levels, the drop target between, onto and out to the left of a row (its reparenting below a parent's
last child), the drop line's place, the refusal of a drop into a row's own subtree, and a keyboard drag. Its docs are
React-first; the vanilla path was spiked first (30 minutes, a plain page with `createTree`, its item handlers bound by
hand, and Playwright's real mouse): reorder, onto, out to the left and the refusal all worked, so no fallback. B is a
drag engine without a tree: folding, levels and reparenting would be ours to write again. C is what Zach asked to
replace. Wunderbaum draws its own rows, SortableJS has no tree, react-arborist and @atlaskit/tree need React (REFERENCES).

## 2. The package, vendored

`vibetracks/home/static/vendor/headless-tree/`, refreshed only by `tools/vendor_headless_tree.py`:

| File | What |
|---|---|
| `index.mjs` | the npm tarball's `package/dist/index.mjs`, byte for byte (the ES module build) |
| `package.json` | the tarball's, byte for byte (name, version, MIT) |
| `LICENSE` | the repo's at the commit npm names as the tarball's `gitHead` (`800f3a9`; the tarball carries none) |
| `manifest.json`, `VENDOR.json` | each file's sha256; the version, the registry's sha512 integrity, the commit, the manifest's hash |

The script checks the tarball against the pinned integrity and the LICENSE against its pinned sha256 before it writes
anything (`--tarball` / `--license` take local copies, for a machine with no network). A new version is the script with
`--version`, `--integrity` and `--commit`, and nothing else. `tests/test_stock_tree.py` holds each file to its hash.

The page imports it at the build vt serve names: `<meta name="vt-tree" content="<12 hex>">` (vt serve's `index()`, beside
`vt-kit`, `vt-viewer`, `vt-bbviewer`) and `import('vendor/headless-tree@<v>/index.mjs')` through the `/vendor` mount
(PEP 0023: an older build answers 410, never a mix). Never a CDN: the stage has no network, and neither has the hub.

## 3. How the page uses it

- **`static/boxtree.js`** (new, a plain script, and a module for node): Headless Tree's settings for the boxes, and
  `moveOf(items, target)`, a drop as act/tree's move. `createTree` with its sync data loader, hotkeys, drag-and-drop and
  keyboard drag-and-drop features; the root is `/` (a box id is a folder's basename, never `/`); a quarter of a row's
  height at its top and bottom is "between", its middle half "onto" (as the sidebar always measured); hovering never opens
  a fold (`openOnDropDelay: 0`: a fold is this viewer's, sidebar.js's); its own focus keys (↑ ↓ ← → Home End) are off,
  since sidebar.js already moves the focus through the rows, and its drag keys stay on.
- **`static/boxes.js`**, after every render: the rows of the manual tree's section are handed over. Its data is the
  section as `layout()` lays it out; what is open is what the rows say (`aria-expanded`); the section and each row are
  registered as Headless Tree's elements, the rows made `draggable`, and Headless Tree's `aria-setsize`/`aria-posinset`
  added. **If its rows are not the rows on screen, no row drags** (a drop on another model would move the wrong track).
- Its row handlers (`getProps()`: `onDragStart`, `onDragOver`, `onDrop`, …) run from one listener per HTML drag event
  on the document, as React attaches them. Two readings of the browser's events, both WHY-commented: a `dragenter` also
  runs `onDragOver` (a browser sends dragover on a timer of its own and may skip one, so the first event over a new row is
  its dragenter), and a `dragleave` reaches Headless Tree only when the pointer is off the tree (a row's text and dot, and
  every row crossed, send leaves of their own; Headless Tree's leave means "over no row" and drops the target 100 ms later).
- **The drop line** is `getDragLineData()` placed at the title's column of the level it would land at; **onto a row**,
  that row is outlined (`isUnorderedDragTarget`); over a row it refuses (its own subtree), nothing is shown. While a row
  is dragged each row of the tree also takes the 2 px gap below it (a transparent `::after`, nothing painted), so a drop
  between two rows is always over one of them.
- **The keyboard:** Headless Tree's own: Ctrl+Shift+D on a row, ↑ ↓ to choose, Enter drops, Esc cancels; the arrows are
  its own while it runs; a screen reader hears where it would land (an `aria-live` line, what its React package's
  AssistiveTreeDescription says). Alt+↑ / Alt+↓ (Move up / Move down among siblings) stay as PEP 0027 made them.
- **WHY the HTML drag and no pointer handler now:** Headless Tree is built on the HTML drag events. A row is a link, and
  its drag carries the box's address (dropped outside the page, it is that link); `effectAllowed` is `move`, so a drop
  zone that copies files takes nothing from it. The pointer handler, its `dropAt` and its click-eater are gone.

## 4. A drop, as act/tree's move

| Drop | act/tree body (`vt tree move …`) |
|---|---|
| between two rows | `{op: move, id, parent, before: <the row below>}`; after the last sibling: `after: <it>` |
| onto a row | `{op: move, id, parent: <the row>}`, its last child |
| out to the left below a parent's last child | Headless Tree's reparent: `{parent: <the outer level's parent>, before / after}` |
| into its own subtree | refused by Headless Tree (and by `core.boxes.apply`, as before): nothing sent |
| where it already is | nothing sent |

Only in the manual tree (Group by Parent, Sort by Manual; PEP 0027 §4); Pinned, a named section and the other groupings
have no drag. The tree holds boxes only, so a drag can never set a derived state. A drop changes nothing until vt serve
answers; the next read of the tree file draws it (a read that lands mid-drag waits, so the rows under the pointer stay).

## 5. Parity (PEP 0020)

Unchanged: `TREE_WRITES`'s `("move", "tree move", "boxdrop")`; the drop calls `VT.actions.boxdrop` with the body above.
The third half is the file itself.

## 6. Checks

`tests/test_stock_tree.py`: the vendored files and their hashes; the refresh script refusing a tarball that is not the
pinned one; the meta and the versioned module served as JavaScript; and the drops above, driven through Headless Tree's
own handlers in node (its pointer drag over measured rows, its Ctrl+Shift+D through its hotkeys). The stories
`Patterns/Sidebar over boxes › Drag` and `› Drag · the keyboard` run the page's own code with the browser's drag events.
The ruler's S2.8 (real Playwright drags, the drop line measured mid-drag, a restart, the keyboard, the stock package
loaded) and S1.3.

## 7. Out of scope

Dragging into Pinned or a named section (Move to section does it), several rows at once (Headless Tree's selection
feature is not loaded), renaming and search through Headless Tree (the sidebar has its own), and folds held in Headless
Tree's state (they stay this viewer's, in sidebar.js).
