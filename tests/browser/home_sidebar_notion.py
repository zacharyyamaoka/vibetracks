"""The Notion-style sidebar (Zach, Oct 16: "on hover the chevron shows as a button … instead of an icon we show the
status thing"), measured in headless Chromium on a running lane, in its three project models (sidebar.js
VT.SIDE_VARIANTS: v1 every row is a track, the default; v2 projects are sections; v3 v1 plus a Needs-you shelf). Every
check is a measurement (getBoundingClientRect, computed style, location.hash, the document the page fetched), never
DOM presence alone.

    uv run --no-project --with playwright==1.55.0 python tests/browser/home_sidebar_notion.py [URL] [--shots DIR] [--json OUT]

URL defaults to $VT_HOME_URL, else http://127.0.0.1:4491/home/. An unreachable URL or a missing browser is a SKIP
(exit 0, said loudly), never a pass. Read-only: every rename here is cancelled with Esc and no write may be sent.

1. a fresh viewer gets v1; rows keep Claude's geometry (26 px, 13 px, within 1 px of B2's values) in every variant;
   every tree row has a chevron;
2. on hover the chevron takes the dot's slot (same centre within 1 px), the dot is hidden; unhovered the reverse;
3. the chevron folds and leaves location.hash alone; the title opens and leaves the fold alone; a row with nothing
   below unfolds to say "No sub-tracks";
4. the fold survives the 10 s poll (>= 11 s) and a reload; ArrowLeft / ArrowRight fold and unfold, Enter opens;
5. `···` opens a menu of working actions only; its Rename is the inline rename; Esc sends nothing;
6. renaming a project and a track in every variant keeps the input in its own 26 px row, the next row 28 px below
   (Zach's 2026-10-16 screenshot: the project's tracks were laid out inside the header row, over the input);
7. the variant switch changes the sidebar live (no reload), is remembered, and never overlaps the Stable/Preview chip
   (the switcher runtime's chip.js mounted over a mocked /__sps/status) at 1440 and 390;
8. v1's project dot is its tracks' worst own dot and says "rolled up from N tracks"; v2 has no "N folders" label (the
   count is in the header's tooltip); v3's shelf lists exactly the tracks whose derived state is needs_you;
9. at 390 no sideways scroll in any variant; no console errors but the documented roadmap 404.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request
from pathlib import Path

DEFAULT_URL = "http://127.0.0.1:4491/home/"
DEFAULT_CHROME = "/home/bam/.cache/ms-playwright/chromium-1243/chrome-linux64/chrome"
#: The switcher runtime's chip bundle (docs/peps/0004): the lane serves no /__sps, so the check mounts the real chip
#: itself over a mocked status (its tests/chip/mock-sps.mjs "preview-behind" scenario, the widest label).
CHIP_JS = Path("/home/bam/stable_preview_switcher/python/stable_preview_switcher/assets/chip.js")
SPS_STATUS = {
    "schemaVersion": 1, "app": "sps-example", "name": "SPS Example", "mainBranch": "main", "dirtyPaths": [],
    "stable": {"releaseId": "3f9c2a71d0b84e15", "commit": "aa4b62c9d1f07e3b5a2c8d4e6f1a0b9c7d3e5f21", "branch": "main", "dirty": False,
               "builtAt": "2026-09-26T20:15:00.000Z", "url": "http://127.0.0.1:4394/", "running": True, "servingReleaseId": "3f9c2a71d0b84e15"},
    "preview": {"commit": "a7e5346b2c9d0f18e4a3b7c6d5e2f1a09b8c7d64", "branch": "main", "dirty": False, "url": "/", "running": True, "root": "/"},
    "lane": None, "relation": "behind", "relationDetail": "Stable is 3 commits behind Preview", "behindBy": 3, "aheadBy": None,
    "channel": "preview", "commit": "a7e5346b2c9d0f18e4a3b7c6d5e2f1a09b8c7d64", "branch": "main", "dirty": False, "releaseId": None, "builtAt": None,
    "jobs": {"promote": None, "open-preview": None, "open-stable": None, "rollback": None},
}
CHIP_TAG = """document.addEventListener('DOMContentLoaded', () => { const s = document.createElement('script'); s.type = 'module';
  s.src = '/__sps/chip.js'; s.dataset.spsChip = ''; s.dataset.position = 'bottom-right';
  s.dataset.avoid = JSON.stringify(['[data-testid="shadcn-status-bar"]']); document.head.appendChild(s); });"""
#: B2's sidebar row (tests/browser/home_b2.py CLAUDE), measured on main before this change: 26 px rows, 13 px type
ROW_H, ROW_FONT = 26.0, 13.0
results: list[dict] = []
measured: dict = {}
failures = 0


def check(ok: bool, name: str, detail: str = "") -> None:
    global failures
    results.append({"ok": bool(ok), "name": name, "detail": detail})
    print(f"{'ok  ' if ok else 'FAIL'} {name}{(' · ' + detail) if detail else ''}", flush=True)
    if not ok:
        failures += 1


def skip(reason: str) -> None:
    print(f"SKIP home_sidebar_notion: {reason}")
    raise SystemExit(0)


def ready(page) -> None:
    page.wait_for_selector('[data-testid="vt-home"][data-ready="1"]', timeout=120_000)
    page.wait_for_timeout(500)


def watch(page, errors: list[str], roadmap: list[str], posts: list[str]) -> None:
    page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    page.on("console", lambda m: errors.append(f"console.error: {m.text}") if m.type == "error" else None)
    # WHY one exception: track.js asks ../roadmap/doc?track= and its contract is "404 when it has none" (detail.py)
    page.on("response", lambda r: roadmap.append(r.url) if r.status == 404 and "/roadmap/doc?track=" in r.url else None)
    page.on("request", lambda r: posts.append(f"{r.method} {r.url}") if r.method != "GET" else None)


def with_chip(ctx) -> bool:
    if not CHIP_JS.exists():
        return False
    body = CHIP_JS.read_text(encoding="utf-8")
    ctx.route("**/__sps/chip.js", lambda route: route.fulfill(status=200, content_type="text/javascript", body=body))
    ctx.route("**/__sps/status*", lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(SPS_STATUS)))
    ctx.add_init_script(CHIP_TAG)
    return True


ROW = """(sel) => { const r = document.querySelector(sel); if (!r) return null; const b = r.getBoundingClientRect(), cs = getComputedStyle(r);
  const dot = r.querySelector('.lead-slot > .sd'), chev = r.querySelector('.lchev'), more = r.querySelector('.more');
  const c = (e) => { if (!e) return null; const q = e.getBoundingClientRect(); return {x: q.left + q.width / 2, y: q.top + q.height / 2, w: q.width, h: q.height}; };
  return {h: b.height, top: b.top, font: parseFloat(cs.fontSize), expanded: r.getAttribute('aria-expanded'), dot: c(dot), chev: c(chev),
          dotOpacity: dot ? +getComputedStyle(dot).opacity : null, chevOpacity: chev ? +getComputedStyle(chev).opacity : null,
          more: more ? getComputedStyle(more).display : null, title: r.getAttribute('title')}; }"""
RENAME_GEO = """() => { const i = document.querySelector('[data-testid="vt-rename"]'); if (!i) return null;
  const row = i.closest('.srow, .sgh-row'); const rb = row.getBoundingClientRect(), ib = i.getBoundingClientRect();
  let next = row.nextElementSibling; while (next && !next.getBoundingClientRect().height) next = next.nextElementSibling;
  if (!next) { const g = row.closest('.sgroup'); next = g && g.querySelector('.stree [role="treeitem"]:not(.editing), .srow:not(.editing)'); }
  return {rowH: rb.height, rowTop: rb.top, inputW: ib.width, inputH: ib.height, inRow: ib.top >= rb.top - 0.5 && ib.bottom <= rb.bottom + 0.5,
          nextTop: next ? next.getBoundingClientRect().top : null, inside: !!row.querySelector('[data-testid="vt-side-track"]:not(.editing)')}; }"""


def pick(doc: dict) -> tuple[dict, dict, dict]:
    """A parent track (an active sub-track below it), a top-level leaf track (still drawn when the parent folds), and the
    parent's project, from the document."""
    for project in doc["projects"]:
        active = {t["id"]: t for t in project["tracks"] if t["state"]["word"] not in ("done", "archived")}
        kids_of = lambda x: [k for k in (x.get("tree") or {}).get("children") or [] if k in active]  # noqa: E731
        leaves = [x for x in active.values() if not kids_of(x) and not (x.get("tree") or {}).get("parent")]
        for t in active.values():
            if kids_of(t) and leaves:
                return t, leaves[0], project
    raise SystemExit("SKIP home_sidebar_notion: the lane's workspace has no nested track")


def rename_checks(page, tag: str, kind: str, selector: str, posts: list[str]) -> None:
    page.dblclick(selector)
    page.wait_for_timeout(250)
    g = page.evaluate(RENAME_GEO)
    ok = bool(g) and abs(g["rowH"] - ROW_H) <= 1 and g["inRow"] and g["inputW"] > 100 and not g["inside"] \
        and g["nextTop"] is not None and abs(g["nextTop"] - g["rowTop"] - (ROW_H + 2)) <= 1
    check(ok, f"{tag} renaming a {kind} keeps the input in its own 26 px row, the next row 28 px below", json.dumps(g))
    page.keyboard.press("Escape")
    page.wait_for_timeout(200)
    check(not page.locator('[data-testid="vt-rename"]').count() and not posts, f"{tag} Esc ends the {kind} rename and sends nothing", str(posts))


def desktop(browser, url: str, shots: Path | None) -> None:
    ctx = browser.new_context(viewport={"width": 1440, "height": 900}, color_scheme="dark")
    chip = with_chip(ctx)
    page = ctx.new_page()
    errors: list[str] = []
    roadmap: list[str] = []
    posts: list[str] = []
    watch(page, errors, roadmap, posts)
    page.goto(url, wait_until="domcontentloaded")
    ready(page)
    doc = page.evaluate("window.__vtHomeDoc")
    parent, leaf, project = pick(doc)
    tag = "[v1 1440]"
    side = '[data-testid="vt-home-sidebar"]'
    prow = f'{side} [data-testid="vt-side-track"][data-track-id="{parent["id"]}"]'
    lrow = f'{side} [data-testid="vt-side-track"][data-track-id="{leaf["id"]}"]'
    check(page.get_attribute(side, "data-variant") == "v1" and page.input_value('[data-testid="vt-side-variant-select"]') == "v1",
          f"{tag} a fresh viewer gets v1 (every row is a track), and the switch says so")
    # 1. geometry and a chevron on every row
    geo = page.evaluate("""() => [...document.querySelectorAll('[data-testid="vt-home-sidebar"] [role="treeitem"]')].map((r) => ({
        h: r.getBoundingClientRect().height, font: parseFloat(getComputedStyle(r).fontSize), chev: !!r.querySelector('[data-testid="vt-tree-toggle"]')}))""")
    measured["v1_rows"] = geo
    check(geo and all(abs(r["h"] - ROW_H) <= 1 and abs(r["font"] - ROW_FONT) <= 1 for r in geo),
          f"{tag} every tree row is {ROW_H:g} px and {ROW_FONT:g} px type (within 1 px)", str(sorted({(r['h'], r['font']) for r in geo})))
    check(all(r["chev"] for r in geo), f"{tag} every tree row has its chevron, like Notion", f"{sum(r['chev'] for r in geo)} of {len(geo)}")
    # 2. the slot swap
    page.mouse.move(900, 600)
    page.wait_for_timeout(200)
    calm = page.evaluate(ROW, prow)
    page.hover(f"{prow} .t")
    page.wait_for_timeout(250)
    hot = page.evaluate(ROW, prow)
    measured["slot"] = {"calm": calm, "hover": hot}
    check(calm["dotOpacity"] == 1 and calm["chevOpacity"] == 0 and calm["more"] == "none", f"{tag} unhovered: the dot shows, the chevron and ··· do not", json.dumps(calm))
    check(hot["dotOpacity"] == 0 and hot["chevOpacity"] == 1 and hot["more"] != "none", f"{tag} hovered: the chevron shows in place of the dot, ··· appears", json.dumps(hot))
    check(abs(hot["chev"]["x"] - calm["dot"]["x"]) <= 1 and abs(hot["chev"]["y"] - calm["dot"]["y"]) <= 1,
          f"{tag} the chevron sits in the dot's slot (same centre within 1 px)", f"dot {calm['dot']} chev {hot['chev']}")
    if shots:
        page.screenshot(path=str(shots / "notion-v1-hover-1440.png"), clip={"x": 0, "y": 0, "width": 320, "height": 520})
    # 3. chevron folds, title opens
    hash0 = page.evaluate("location.hash")
    page.click(f"{prow} [data-testid=vt-tree-toggle]")
    page.wait_for_timeout(250)
    after = page.evaluate(ROW, prow)
    check(calm["expanded"] == "true" and after["expanded"] == "false" and page.evaluate("location.hash") == hash0,
          f"{tag} clicking the chevron folds the row and leaves the hash alone", f"{calm['expanded']} -> {after['expanded']}, hash {page.evaluate('location.hash')!r}")
    check(page.locator(f'{side} [data-track-id="{parent["tree"]["children"][0]}"]').count() == 0, f"{tag} … its sub-tracks are gone")
    page.click(f"{prow} .t")
    page.wait_for_timeout(300)
    check(page.evaluate("location.hash") == f"#/track/{parent['id']}" and page.evaluate(ROW, prow)["expanded"] == "false",
          f"{tag} clicking the title opens the track and leaves the fold alone", page.evaluate("location.hash"))
    # a leaf unfolds to say so
    page.hover(f"{lrow} .t")
    page.click(f"{lrow} [data-testid=vt-tree-toggle]")
    page.wait_for_timeout(250)
    note = page.evaluate("""(sel) => { const r = document.querySelector(sel); const n = r && r.nextElementSibling;
        return n ? {text: n.textContent.trim(), test: n.dataset.testid, dy: n.getBoundingClientRect().top - r.getBoundingClientRect().top,
                    indent: n.querySelector('.t').getBoundingClientRect().left - r.querySelector('.t').getBoundingClientRect().left} : null; }""", lrow)
    check(bool(note) and note["text"] == "No sub-tracks" and note["test"] == "vt-side-nothing" and abs(note["dy"] - (ROW_H + 2)) <= 1 and 10 <= note["indent"] <= 24,
          f"{tag} a row with nothing below unfolds to a muted 'No sub-tracks', one step in", json.dumps(note))
    page.click(f"{lrow} [data-testid=vt-tree-toggle]")
    page.wait_for_timeout(200)
    # 4. the fold survives the poll and a reload
    stamp = page.evaluate("Date.now()")
    page.wait_for_function("(t) => Date.now() - t > 11000", arg=stamp, timeout=20_000)
    check(page.evaluate(ROW, prow)["expanded"] == "false", f"{tag} the fold survives the 10 s poll (waited 11 s)")
    page.reload(wait_until="domcontentloaded")
    ready(page)
    check(page.evaluate(ROW, prow)["expanded"] == "false", f"{tag} the fold survives a reload")
    page.focus(prow)
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(150)
    k1 = page.evaluate(ROW, prow)["expanded"]
    page.keyboard.press("ArrowLeft")
    page.wait_for_timeout(150)
    k2 = page.evaluate(ROW, prow)["expanded"]
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(150)
    focus = page.evaluate("document.activeElement && document.activeElement.dataset.node")
    check(k1 == "true" and k2 == "false" and focus == f"track:{parent['id']}", f"{tag} ArrowRight unfolds, ArrowLeft folds, focus stays", f"{k1} {k2} {focus}")
    page.goto(url, wait_until="domcontentloaded")
    ready(page)
    page.focus(prow)
    page.keyboard.press("Enter")
    page.wait_for_timeout(300)
    check(page.evaluate("location.hash") == f"#/track/{parent['id']}", f"{tag} Enter on a focused row opens its track", page.evaluate("location.hash"))
    # 5. ··· menu
    page.hover(f"{prow} .t")
    page.click(f"{prow} [data-testid=vt-side-more]")
    page.wait_for_timeout(250)
    menu = page.evaluate("""() => { const m = document.querySelector('[data-testid="vt-side-rowmenu"]'); if (!m) return null;
        const b = m.getBoundingClientRect(); return {items: [...m.querySelectorAll('.mi')].map((x) => x.textContent.trim()), w: b.width, right: b.right, bottom: b.bottom,
        vw: innerWidth, vh: innerHeight}; }""")
    want = (["Rename"] if parent.get("revision") else []) + (["Open in Clank"] if (parent.get("links") or {}).get("track") else []) \
        + (["Copy note path"] if (parent.get("provenance") or {}).get("note") else [])
    check(bool(menu) and menu["items"] == want and menu["right"] <= menu["vw"] and menu["bottom"] <= menu["vh"],
          f"{tag} ··· opens a menu of the actions that work for this track, inside the window", json.dumps(menu))
    if shots:
        page.screenshot(path=str(shots / "notion-v1-menu-1440.png"), clip={"x": 0, "y": 0, "width": 520, "height": 520})
    page.click('[data-testid="vt-rowmenu-rename"]')
    page.wait_for_timeout(250)
    inp = page.evaluate("""() => { const i = document.querySelector('[data-testid="vt-rename"]'); return i ? {value: i.value, focused: document.activeElement === i,
        start: i.selectionStart, end: i.selectionEnd, row: (i.closest('[data-track-id]') || {dataset: {}}).dataset.trackId} : null; }""")
    check(bool(inp) and inp["value"] == parent["title"] and inp["focused"] and inp["start"] == 0 and inp["end"] == len(parent["title"]) and inp["row"] == parent["id"],
          f"{tag} the menu's Rename is the inline rename on that row, all of the name selected", json.dumps(inp))
    page.keyboard.press("Escape")
    page.wait_for_timeout(200)
    # 6. the rename layout, every variant
    for variant in ("v1", "v2", "v3"):
        vtag = f"[{variant} 1440]"
        page.select_option('[data-testid="vt-side-variant-select"]', variant)
        page.wait_for_timeout(250)
        pid = project["id"]
        rename_checks(page, vtag, "project", f'{side} [data-testid="vt-side-project"][data-project-id="{pid}"] .nm', posts)
        if shots and variant == "v2":
            page.dblclick(f'{side} [data-testid="vt-side-project"][data-project-id="{pid}"] .nm')
            page.wait_for_timeout(250)
            page.screenshot(path=str(shots / "notion-rename-project-after.png"), clip={"x": 0, "y": 0, "width": 300, "height": 420})
            page.keyboard.press("Escape")
            page.wait_for_timeout(200)
        rename_checks(page, vtag, "track", f"{lrow} .t", posts)
    page.select_option('[data-testid="vt-side-variant-select"]', "v1")
    page.wait_for_timeout(200)
    # 7. the switch: live, remembered; never over the chip
    page.evaluate("window.__vtSameLoad = 1")
    page.select_option('[data-testid="vt-side-variant-select"]', "v2")
    page.wait_for_timeout(250)
    check(page.get_attribute(side, "data-variant") == "v2" and page.evaluate("window.__vtSameLoad") == 1, f"{tag} the switch changes the sidebar live, no reload")
    page.reload(wait_until="domcontentloaded")
    ready(page)
    check(page.get_attribute(side, "data-variant") == "v2" and page.input_value('[data-testid="vt-side-variant-select"]') == "v2", f"{tag} … and the choice survives a reload")
    variant_checks(page, doc)
    page.select_option('[data-testid="vt-side-variant-select"]', "v1")
    page.wait_for_timeout(200)
    overlap_check(page, tag, chip)
    loads = [e for e in errors if e.startswith("console.error: Failed to load resource") and "404" in e]
    other = [e for e in errors if e not in loads]
    check(not other and len(loads) <= len(roadmap), f"{tag} no console errors but the documented roadmap 404", f"{len(errors)} logged; others {other[:3]}")
    check(not posts, f"{tag} nothing was written", str(posts))
    ctx.close()


def variant_checks(page, doc: dict) -> None:
    side = '[data-testid="vt-home-sidebar"]'
    # v2: quiet headers, no folder label, the count in the tooltip
    heads = page.evaluate("""() => [...document.querySelectorAll('[data-testid="vt-side-project"]')].map((h) => ({id: h.dataset.projectId,
        text: h.textContent.trim(), title: h.getAttribute('title'), font: parseFloat(getComputedStyle(h).fontSize), dot: !!h.querySelector('.sd')}))""")
    roots = {p["id"]: len(p.get("roots") or []) for p in doc["projects"]}
    bad = [h for h in heads if "folder" in h["text"] or (roots[h["id"]] and f"{roots[h['id']]} folder" not in (h["title"] or "")) or h["dot"]]
    check(len(heads) == len(doc["projects"]) and not bad, "[v2 1440] each project is a quiet header: no dot, no 'N folders' label, the count in its tooltip", str(bad[:2]))
    # v1: a project's dot is its tracks' worst own dot, and says so
    page.select_option('[data-testid="vt-side-variant-select"]', "v1")
    page.wait_for_timeout(250)
    rows = page.evaluate("""() => [...document.querySelectorAll('[data-testid="vt-side-project"]')].map((h) => ({id: h.dataset.projectId, dot: h.dataset.dot,
        title: h.getAttribute('title'), weight: getComputedStyle(h).fontWeight, level: h.getAttribute('aria-level'),
        kids: [...h.closest('[data-project]').querySelectorAll('[data-testid="vt-side-track"]')].map((t) => t.dataset.ownDot)}))""")
    rank = ["awaiting", "error", "running", "asof", "ready", "idle", "done"]
    bad = []
    for r in rows:
        own = [d for d in r["kids"] if d]
        want = min(own, key=rank.index) if own else "idle"
        project = next(p for p in doc["projects"] if p["id"] == r["id"])
        n = sum(1 for t in project["tracks"] if t["state"]["word"] not in ("done", "archived") and not (t.get("tree") or {}).get("group"))
        if r["dot"] != want or (n and f"rolled up from {n} track" not in (r["title"] or "")) or r["level"] != "1" or int(r["weight"]) <= 400:
            bad.append((r["id"], r["dot"], want, n, r["weight"]))
    check(rows and not bad, "[v1 1440] each project is a top-level row: its dot is its tracks' worst own dot, 'rolled up from N tracks', a heavier title", str(bad[:3]))
    # v3: the shelf is exactly the tracks that need Zach
    page.select_option('[data-testid="vt-side-variant-select"]', "v3")
    page.wait_for_timeout(250)
    shelf = page.evaluate("""() => [...document.querySelectorAll('[data-testid="vt-side-shelf-row"]')].map((r) => r.dataset.shelfId)""")
    need = {t["id"] for p in doc["projects"] for t in p["tracks"] if t["state"]["word"] == "needs_you"}
    first = page.evaluate(f"""() => {{ const s = document.querySelector('[data-testid="vt-side-shelf"]'), t = document.querySelector('{side} [role="tree"]');
        return s && t ? s.getBoundingClientRect().bottom <= t.getBoundingClientRect().top + 0.5 : false; }}""")
    check(set(shelf) == need and len(shelf) == len(need) and first, "[v3 1440] the Needs-you shelf, above the tree, lists exactly the tracks that need you",
          f"{len(shelf)} rows, {len(need)} need you")


def overlap_check(page, tag: str, chip: bool) -> None:
    rects = page.evaluate("""() => { const v = document.querySelector('[data-testid="vt-side-variant"]'); const host = window.__spsChip && window.__spsChip.host;
        const r = (e) => { if (!e) return null; const b = e.getBoundingClientRect(); return {l: b.left, t: b.top, r: b.right, b: b.bottom}; };
        let chipBox = null; if (host) { const all = [host, ...(host.shadowRoot ? host.shadowRoot.querySelectorAll('*') : [])]
          .map((e) => e.getBoundingClientRect()).filter((b) => b.width && b.height);
          if (all.length) chipBox = {l: Math.min(...all.map((b) => b.left)), t: Math.min(...all.map((b) => b.top)), r: Math.max(...all.map((b) => b.right)), b: Math.max(...all.map((b) => b.bottom))}; }
        return {switch: r(v), chip: chipBox, vw: innerWidth, vh: innerHeight}; }""")
    measured.setdefault("overlap", {})[tag] = rects
    if not chip:
        check(False, f"{tag} the switch and the Stable/Preview chip: could not mount the chip", f"no {CHIP_JS}")
        return
    s, c = rects["switch"], rects["chip"]
    apart = bool(s and c) and (s["r"] <= c["l"] or c["r"] <= s["l"] or s["b"] <= c["t"] or c["b"] <= s["t"])
    inside = bool(s) and s["l"] >= 0 and s["r"] <= rects["vw"] and s["b"] <= rects["vh"]
    check(apart and inside, f"{tag} the variant switch and the Stable/Preview chip never overlap (rects measured)", json.dumps(rects))


def phone(browser, url: str, shots: Path | None) -> None:
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, color_scheme="light", is_mobile=True, has_touch=True)
    chip = with_chip(ctx)
    page = ctx.new_page()
    errors: list[str] = []
    roadmap: list[str] = []
    posts: list[str] = []
    watch(page, errors, roadmap, posts)
    page.goto(url, wait_until="domcontentloaded")
    ready(page)
    for variant in ("v1", "v2", "v3"):
        tag = f"[{variant} 390]"
        page.select_option('[data-testid="vt-side-variant-select"]', variant)
        page.wait_for_timeout(250)
        if "drawer" not in (page.get_attribute('[data-testid="vt-home"]', "class") or ""):
            page.click('[data-testid="vt-home-menu"]')
            page.wait_for_timeout(350)
        widths = page.evaluate("() => [document.documentElement.scrollWidth, document.body.scrollWidth, document.documentElement.clientWidth]")
        rows = page.evaluate("""() => { const l = document.querySelector('.side-list').getBoundingClientRect();
            return [...document.querySelectorAll('[data-testid="vt-home-sidebar"] [role="treeitem"]')].filter((r) => r.getBoundingClientRect().right > l.right + 0.5).length; }""")
        check(max(widths[:2]) <= widths[2] and rows == 0, f"{tag} no sideways scroll; every row ends inside the drawer", f"{widths}, {rows} rows over")
        if shots:
            page.screenshot(path=str(shots / f"notion-{variant}-390-light.png"))
        overlap_check(page, tag, chip)
    page.select_option('[data-testid="vt-side-variant-select"]', "v1")
    check(not [e for e in errors if "Failed to load resource" not in e], "[390] no page errors", str(errors[:3]))
    ctx.close()


def main(argv: list[str]) -> int:
    shots = Path(argv[argv.index("--shots") + 1]) if "--shots" in argv else None
    out_json = Path(argv[argv.index("--json") + 1]) if "--json" in argv else None
    args = [a for a in argv if not a.startswith("--") and a not in {str(shots), str(out_json)}]
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    url = args[0] if args else os.environ.get("VT_HOME_URL", DEFAULT_URL)
    chrome = os.environ.get("CHROME", DEFAULT_CHROME)
    if not Path(chrome).exists():
        skip(f"no browser at {chrome}")
    try:
        urllib.request.urlopen(url, timeout=10).read()
    except Exception as error:  # noqa: BLE001 - any failure to reach the lane is a skip, said loudly
        skip(f"page not reachable at {url} ({error})")
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=chrome, headless=True)
        try:
            desktop(browser, url, shots)
            phone(browser, url, shots)
        finally:
            browser.close()
    if out_json:
        out_json.write_text(json.dumps({"results": results, "measured": measured}, indent=1, default=str))
    print(f"home_sidebar_notion: {'FAIL (' + str(failures) + ')' if failures else 'PASS'} · {len(results)} checks")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
