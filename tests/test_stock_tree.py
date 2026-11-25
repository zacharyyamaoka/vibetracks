"""PEP 0030: the sidebar's tree of boxes and its drag are Headless Tree's (``@headless-tree/core``), a stock part.

Zach, Nov 24 2026: "and it supports that easily we can just like drag to reorder the tracks in the side bar. (So I think
we should deinftily use like a stock tree here etc to get thoose nice folder/drag and drop reordering interactions)".

What must hold:
- the package is vendored whole and pinned: ``static/vendor/headless-tree/`` holds the npm tarball's ``dist/index.mjs``
  and ``package.json`` byte for byte and the repo's LICENSE, each held to its manifest hash, VENDOR.json naming the
  version, the registry's integrity and the commit; ``tools/vendor_headless_tree.py`` refreshes it and refuses a
  tarball whose integrity is not the pinned one, writing nothing;
- vt serve tells the page the build (``<meta name="vt-tree">``) and serves the module at
  ``/vendor/headless-tree@<v>/index.mjs`` as JavaScript; the page imports it from there and from no other host;
- boxes.js builds the sidebar's tree with Headless Tree (static/boxtree.js: createTree with its sync data loader,
  drag-and-drop, keyboard drag-and-drop and hotkeys features), and the hand-rolled pointer handler is gone;
- a Headless Tree drop becomes act/tree's move, driven here through Headless Tree's own handlers in node (its pointer
  drag with measured rows, its Ctrl+Shift+D keyboard drag through its hotkeys): between two rows, onto a row, out to
  the left; a drop into its own subtree and a drop where the row already is send nothing; no drag outside the manual
  tree.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from vibetracks.home import vendor

REPO = Path(__file__).resolve().parents[1]
STATIC = REPO / "vibetracks" / "home" / "static"
KIT = STATIC / "vendor" / "headless-tree"
#: sha256 of @headless-tree/core 1.8.1's package/dist/index.mjs, read from the npm tarball (integrity below), 2026-11-25
INDEX_SHA256 = "3421719c605c2168068aa60c23b19748ed6490bd2ab4870d54dfb1a864131d0c"
INTEGRITY = "sha512-SdHt9wuKpdenb4HT3d07alT3lor/8qStUNnCx1uw9z4ATghfnpC6JkpBeziWWtB7r/d0DC04oVcrVS/aq17h2Q=="


class VendoredTest(unittest.TestCase):
    def test_the_package_is_pinned_and_held_to_its_manifest(self) -> None:
        meta = json.loads((KIT / "VENDOR.json").read_text(encoding="utf-8"))
        self.assertEqual((meta["package"], meta["version"], meta["integrity"]), ("@headless-tree/core", "1.8.1", INTEGRITY))
        self.assertEqual(meta["commit"], "800f3a95b816af41dfa906d06e40e477da8e0345")
        self.assertTrue(meta["license"].startswith("MIT"))
        files = json.loads((KIT / "manifest.json").read_text(encoding="utf-8"))["files"]
        self.assertEqual(sorted(files), ["LICENSE", "index.mjs", "package.json"])
        for name, sha in files.items():
            self.assertEqual(hashlib.sha256((KIT / name).read_bytes()).hexdigest(), sha, name)
        self.assertEqual(hashlib.sha256((KIT / "manifest.json").read_bytes()).hexdigest(), meta["manifest_sha256"])
        self.assertEqual(files["index.mjs"], INDEX_SHA256, "index.mjs is the published build, never edited")
        self.assertEqual(sorted(p.name for p in KIT.iterdir()), ["LICENSE", "VENDOR.json", "index.mjs", "manifest.json", "package.json"])

    def test_it_is_mit_with_its_notice_and_the_parts_the_page_uses(self) -> None:
        license_text = (KIT / "LICENSE").read_text(encoding="utf-8")
        self.assertIn("MIT License", license_text)
        self.assertIn("Lukas Bach", license_text)
        package = json.loads((KIT / "package.json").read_text(encoding="utf-8"))
        self.assertEqual((package["name"], package["version"], package["license"]), ("@headless-tree/core", "1.8.1", "MIT"))
        self.assertNotIn("dependencies", package, "Headless Tree's core has no runtime dependencies")
        exports = re.search(r"export \{([^}]*)\}", (KIT / "index.mjs").read_text(encoding="utf-8")).group(1)
        for name in ("createTree", "syncDataLoaderFeature", "dragAndDropFeature", "keyboardDragAndDropFeature", "hotkeysCoreFeature"):
            self.assertIn(name, exports)

    def test_the_refresh_script_refuses_a_tarball_that_is_not_the_pinned_one(self) -> None:
        folder = Path(tempfile.mkdtemp(prefix="vt-ht-"))
        self.addCleanup(shutil.rmtree, folder, True)
        fake = folder / "core-1.8.1.tgz"
        fake.write_bytes(b"not the tarball")
        before = {p.name: p.read_bytes() for p in KIT.iterdir()}
        out = subprocess.run([sys.executable, str(REPO / "tools" / "vendor_headless_tree.py"), "--tarball", str(fake),
                              "--license", str(KIT / "LICENSE")], capture_output=True, text=True)
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("integrity", out.stdout + out.stderr)
        self.assertEqual({p.name: p.read_bytes() for p in KIT.iterdir()}, before, "a refused tarball writes nothing")


class ServedTest(unittest.TestCase):
    def setUp(self) -> None:
        from .test_vt_serve import Server

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.server = Server(Path(folder.name), {"edit": True, "rename": True})
        self.addCleanup(self.server.close)

    def test_the_page_is_told_the_build_and_the_module_is_served_as_javascript(self) -> None:
        version = vendor.version_of("headless-tree")
        self.assertRegex(version or "", r"^[0-9a-f]{12}$")
        status, _headers, page = self.server.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(f'<meta name="vt-tree" content="{version}">'.encode(), page)
        status, headers, body = self.server.request("GET", f"/vendor/headless-tree@{version}/index.mjs")
        self.assertEqual(status, 200)
        self.assertTrue(headers["content-type"].startswith("text/javascript"), headers["content-type"])
        self.assertEqual(body, (KIT / "index.mjs").read_bytes())
        self.assertEqual(self.server.request("GET", "/vendor/headless-tree@000000000000/index.mjs")[0], 410)


class PageTest(unittest.TestCase):
    def test_the_page_imports_the_vendored_module_and_no_other_host(self) -> None:
        text = (STATIC / "boxes.js").read_text(encoding="utf-8")
        self.assertRegex(text, r"vendor/headless-tree@\$\{")
        self.assertRegex(text, r"import\(")
        # the module comes from vt serve, relative to the page: no CDN, no other host (the stage has no network)
        self.assertRegex(text, r"new URL\(metaOf\('vt-tree'\)[^;]*document\.baseURI\)")
        for name in ("boxes.js", "boxtree.js"):
            self.assertNotRegex((STATIC / name).read_text(encoding="utf-8"), r"unpkg|jsdelivr|esm\.sh|cdnjs|skypack|registry\.npmjs", name)
        index = (STATIC / "index.html").read_text(encoding="utf-8")
        self.assertLess(index.index('src="static/boxtree.js"'), index.index('src="static/boxes.js"'))

    def test_the_tree_is_headless_trees_and_the_hand_rolled_drag_is_gone(self) -> None:
        tree = (STATIC / "boxtree.js").read_text(encoding="utf-8")
        for part in ("createTree", "syncDataLoaderFeature", "dragAndDropFeature", "keyboardDragAndDropFeature", "hotkeysCoreFeature"):
            self.assertIn(part, tree)
        boxes = (STATIC / "boxes.js").read_text(encoding="utf-8")
        for gone in ("function dropAt(", "function rowsOf(", "addEventListener('pointerdown'", "addEventListener('pointerup'"):
            self.assertNotIn(gone, boxes)
        self.assertIn("getDragLineData()", boxes, "the drop line is where Headless Tree says it is")


# ------------------------------------------------------------------------------------------- driven through the package

DRIVER = r"""
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';
const [kit, glue, scenario] = process.argv.slice(1);
const HT = await import(pathToFileURL(kit).href);
const require = createRequire(import.meta.url);
// the DOM Headless Tree touches when an element is registered: window/document listeners and the input check
globalThis.window = new EventTarget(); globalThis.document = new EventTarget(); globalThis.HTMLInputElement = class {};
const B = require(glue);
const KIDS = { [B.ROOT]: ['a', 'b', 'p', 'c'], p: ['k1', 'k2'] };
const moves = [];
let manual = scenario !== 'flat';
const tree = B.create(HT, { children: (id) => KIDS[id] || [], name: (id) => id, canDrag: () => manual,
  onMove: (body) => moves.push(body), indent: 14 });
tree.applySubStateUpdate('expandedItems', ['p']);
tree.rebuildTree();
// rows as sidebar.js draws them: 32 px tall at a 34 px pitch, the full width of the list
const LEFT = 8, WIDTH = 272, TOP = 100, H = 32, PITCH = 34;
const rect = (top, h = H) => ({ top, bottom: top + h, left: LEFT, right: LEFT + WIDTH, width: WIDTH, height: h, x: LEFT, y: top });
class El extends EventTarget { constructor(r) { super(); this.r = r; } getBoundingClientRect() { return this.r; } focus() {} scrollIntoView() {} }
const treeEl = new El(rect(TOP, PITCH * 6));
tree.registerElement(treeEl);
tree.getItems().forEach((item, i) => item.registerElement(new El(rect(TOP + i * PITCH))));
const order = tree.getItems().map((i) => i.getId() + '@' + i.getItemMeta().level);
const at = (id, frac, x = LEFT + 60) => { const r = tree.getItemInstance(id).getElement().getBoundingClientRect(); return { clientX: x, clientY: r.top + r.height * frac }; };
const ev = (p) => ({ ...p, dataTransfer: null, prevented: false, preventDefault() { this.prevented = true; }, stopPropagation() {} });
const props = (id) => tree.getItemInstance(id).getProps();
async function drag(from, onto, frac, x) {
  const start = ev(at(from, 0.5));
  props(from).onDragStart(start);
  if (start.prevented) return { started: false };
  const over = ev(at(onto, frac, x));
  props(onto).onDragOver(over);
  const line = tree.getDragLineData();
  await props(onto).onDrop(ev(at(onto, frac, x)));
  return { started: true, allowed: over.prevented, line };
}
const key = (type, code) => { const e = new Event(type); Object.assign(e, { code, key: code, preventDefault() {}, stopPropagation() {} }); treeEl.dispatchEvent(e); if (type === 'keyup') document.dispatchEvent(e); };
const press = (...codes) => { codes.forEach((c) => key('keydown', c)); codes.slice().reverse().forEach((c) => key('keyup', c)); };
const out = { order };
if (scenario === 'reorder') out.result = await drag('c', 'b', 0.1);
if (scenario === 'onto') out.result = await drag('a', 'c', 0.5);
if (scenario === 'left') out.result = await drag('k1', 'k2', 0.9, LEFT + 4);
if (scenario === 'own') { out.result = await drag('p', 'k1', 0.5); out.second = await drag('p', 'k2', 0.1); }
if (scenario === 'same') out.result = await drag('b', 'a', 0.9);
if (scenario === 'flat') out.result = await drag('c', 'b', 0.1);
if (scenario === 'keys') {
  tree.getItemInstance('k2').setFocused();
  press('ControlLeft', 'ShiftLeft', 'KeyD');
  out.started = !!tree.getState().dnd;
  press('ArrowUp'); press('ArrowUp'); press('ArrowUp');
  const t = tree.getDragTarget();
  out.target = t ? { item: t.item.getId(), childIndex: t.childIndex } : null;
  press('Enter');
  await new Promise((r) => setTimeout(r, 20));
  out.after = !!tree.getState().dnd;
}
if (scenario === 'keys-nav') {
  tree.getItemInstance('a').setFocused();
  press('ArrowDown');
  out.focused = tree.getFocusedItem().getId();
}
out.moves = moves;
process.stdout.write(JSON.stringify(out));
"""


def drive(scenario: str) -> dict:
    out = subprocess.run(["node", "--input-type=module", "-e", DRIVER, str(KIT / "index.mjs"), str(STATIC / "boxtree.js"), scenario],
                         capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        raise AssertionError(out.stderr)
    return json.loads(out.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class DropTest(unittest.TestCase):
    def test_the_tree_is_the_rows_as_shown(self) -> None:
        self.assertEqual(drive("reorder")["order"], ["a@0", "b@0", "p@0", "k1@1", "k2@1", "c@0"])

    def test_between_two_rows_is_a_move_before_the_lower_one(self) -> None:
        out = drive("reorder")
        self.assertTrue(out["result"]["allowed"])
        self.assertIsNotNone(out["result"]["line"], "a drop line between the two rows")
        self.assertEqual(out["moves"], [{"op": "move", "id": "c", "parent": None, "before": "b"}])

    def test_onto_a_row_makes_it_that_rows_child(self) -> None:
        out = drive("onto")
        self.assertIsNone(out["result"]["line"], "onto a row: the row is the target, no line")
        self.assertEqual(out["moves"], [{"op": "move", "id": "a", "parent": "c"}])

    def test_out_to_the_left_below_a_parents_last_child_makes_it_top_level(self) -> None:
        out = drive("left")
        self.assertEqual(out["result"]["line"]["left"], 0, "the line at the top level's indent")
        self.assertEqual(out["moves"], [{"op": "move", "id": "k1", "parent": None, "before": "c"}])

    def test_its_own_subtree_is_refused_and_nothing_is_sent(self) -> None:
        out = drive("own")
        self.assertFalse(out["result"]["allowed"])
        self.assertFalse(out["second"]["allowed"])
        self.assertEqual(out["moves"], [])

    def test_a_drop_where_it_already_is_sends_nothing(self) -> None:
        self.assertEqual(drive("same")["moves"], [])

    def test_no_drag_outside_the_manual_tree(self) -> None:
        out = drive("flat")
        self.assertFalse(out["result"]["started"])
        self.assertEqual(out["moves"], [])

    def test_the_keyboard_drag_is_headless_trees_ctrl_shift_d_arrows_enter(self) -> None:
        out = drive("keys")
        self.assertTrue(out["started"])
        # ↑ from below k2: above k2 (where it is), onto k1, above k1
        self.assertEqual(out["target"], {"item": "p", "childIndex": 0})
        self.assertFalse(out["after"])
        self.assertEqual(out["moves"], [{"op": "move", "id": "k2", "parent": "p", "before": "k1"}])

    def test_the_arrows_alone_are_sidebar_js_s_not_a_second_focus_move(self) -> None:
        self.assertEqual(drive("keys-nav")["focused"], "a")


if __name__ == "__main__":
    unittest.main()
