"""Nested tracks (docs/peps/0005, "Nested tracks"; VT-024), measured in headless Chromium on a lane serving the
synthetic nested workspace (tests/test_home_nested_tracks.py make_workspace), at 1440x900 and 390x844. Each check is a
measurement (getBoundingClientRect, computed style, the document the page fetched), never DOM presence alone.

    python3 tests/browser/home_nested.py --make-workspace DIR      (writes the workspace, prints the lane command)
    uv run --no-project --with playwright==1.55.0 python tests/browser/home_nested.py [URL] [--shots DIR] [--json OUT]

URL defaults to $VT_HOME_URL, else http://127.0.0.1:4483/home/ (the backend alone; Clank serves it at /api/plugins/vibetracks/home/). An unreachable URL or a
missing browser is a SKIP (exit 0, said loudly), never a pass.

The workspace: project "Nest Lab" with Alpha -> Bravo -> Charlie (Charlie needs you: an unanswered AskUserQuestion in
its transcript), Alpha's sibling Delta, and Golf, a group with no KPIs or work of its own, holding Golf one and a
120-character title.

What is checked (the lane's acceptance 3a-3g):
a. each level's title starts 10-24 px right of its parent's (sidebar, and the Rows view);
b. folding Alpha hides exactly its descendants' rows; the fold survives a poll (>= 11 s) and a reload;
c. Golf wears the folder glyph, Alpha does not;
d. Alpha's dot is its OWN state, never Charlie's; a roll-up pip names Charlie (needs you); a leaf, and Hotel (whose
   sub-track is no worse than it), have no pip; a group's folder glyph wears the subtree's state;
e. Alpha's page lists its direct sub-track (Bravo, and not Charlie); Charlie's breadcrumb reads Nest Lab / Alpha /
   Bravo / Charlie; the orphan's page names its note;
f. at 390 px no sideways scroll, and the 120-character title ellipsizes with the full text in its title;
g. focus Alpha: ArrowLeft folds, ArrowRight unfolds; no console errors.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request
from pathlib import Path

DEFAULT_URL = "http://127.0.0.1:4483/home/"
DEFAULT_CHROME = "/home/bam/.cache/ms-playwright/chromium-1243/chrome-linux64/chrome"
HERE = Path(__file__).resolve().parent
results: list[dict] = []
failures = 0


def check(ok: bool, name: str, detail: str = "") -> None:
    global failures
    results.append({"ok": bool(ok), "name": name, "detail": detail})
    print(f"{'ok  ' if ok else 'FAIL'} {name}{(' · ' + detail) if detail else ''}", flush=True)
    if not ok:
        failures += 1


def skip(reason: str) -> None:
    print(f"SKIP home_nested: {reason}")
    raise SystemExit(0)


def make(target: Path) -> None:
    sys.path.insert(0, str(HERE.parent.parent))
    sys.path.insert(0, str(HERE.parent))
    from test_home_nested_tracks import make_workspace  # noqa: PLC0415

    target.mkdir(parents=True, exist_ok=True)
    workspace = make_workspace(target)
    print(f"workspace: {workspace}")
    print("serve it (port 4483, the fixture account, no share):")
    print(f"VIBETRACKS_CLAUDE_HOMES={target / 'claude-fixa'} VIBETRACKS_SHARE=off VIBETRACKS_HOME_CACHE={target / 'cache'} "
          f"python3 clank/backend/server.py --port 4483 --workspace {workspace} --data-home {target / 'data'}")


def ready(page) -> None:
    page.wait_for_selector('[data-testid="vt-home"][data-ready="1"]', timeout=120_000)
    page.wait_for_timeout(400)


SIDE_ROWS = """() => [...document.querySelectorAll('[data-testid="vt-home-sidebar"] [data-testid="vt-side-track"]')].map((r) => {
    const t = r.querySelector('.t'); const b = t ? t.getBoundingClientRect() : r.getBoundingClientRect();
    return {id: r.dataset.trackId, left: b.left, width: b.width, depth: +r.dataset.depth, dot: r.dataset.dot, own: r.dataset.ownDot,
            rollup: r.dataset.rollup || null, expanded: r.getAttribute('aria-expanded'), level: r.getAttribute('aria-level'),
            role: r.getAttribute('role'), folder: !!r.querySelector('[data-testid="vt-tree-folder"]'), visible: b.width > 0,
            dotColor: (() => { const i = r.querySelector('.sd i'); return i ? getComputedStyle(i).backgroundColor : null; })(),
            pip: (() => { const q = r.querySelector('[data-testid="vt-tree-pip"]'); if (!q) return null;
              const pb = q.getBoundingClientRect(), db = q.parentElement.querySelector('i, svg').getBoundingClientRect();
              return {kind: q.dataset.pip, label: q.getAttribute('aria-label'), title: q.getAttribute('title'), role: q.getAttribute('role'),
                      color: getComputedStyle(q).backgroundColor, w: pb.width, h: pb.height,
                      dx: (pb.left + pb.width / 2) - (db.left + db.width / 2), dy: (pb.top + pb.height / 2) - (db.top + db.height / 2)}; })()}; })"""
ROWS = """() => [...document.querySelectorAll('[data-testid="vt-home-track"]')].map((r) => {
    const t = r.querySelector('a.t').getBoundingClientRect(); return {id: r.dataset.trackId, left: t.left, depth: +r.dataset.depth}; })"""


def by_id(rows: list[dict]) -> dict[str, dict]:
    return {row["id"]: row for row in rows}


def indent_checks(rows: dict[str, dict], tag: str, where: str) -> None:
    for child, parent in (("nest-b", "nest-a"), ("nest-c", "nest-b"), ("nest-g1", "nest-g"), ("nest-g2", "nest-g")):
        if child not in rows or parent not in rows:
            check(False, f"{tag} {where}: {child} and {parent} are both drawn", str(sorted(rows)))
            continue
        step = rows[child]["left"] - rows[parent]["left"]
        check(10 <= step <= 24, f"{tag} {where}: {child}'s title starts 10-24 px right of {parent}'s", f"{step:.1f} px")


def open_drawer(page, phone: bool) -> None:
    if phone and "drawer" not in (page.get_attribute('[data-testid="vt-home"]', "class") or ""):
        page.click('[data-testid="vt-home-menu"]')
        page.wait_for_timeout(300)


def main(argv: list[str]) -> int:
    if "--make-workspace" in argv:
        make(Path(argv[argv.index("--make-workspace") + 1]).resolve())
        return 0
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
        doc = json.loads(urllib.request.urlopen(url + "doc", timeout=120).read())
    except Exception as error:  # noqa: BLE001
        skip(f"page not reachable at {url} ({error})")
    tracks = {t["id"]: t for p in doc["projects"] for t in p["tracks"]}
    if "nest-a" not in tracks:
        skip("this lane does not serve the nested workspace (no nest-a); run --make-workspace and serve it")
    from playwright.sync_api import sync_playwright

    check(tracks["nest-c"]["state"]["word"] == "needs_you" and tracks["nest-a"]["state"]["word"] != "needs_you",
          "fixture: Charlie needs you, Alpha itself does not", f"{tracks['nest-c']['state']['word']} / {tracks['nest-a']['state']['word']}")
    long_title = tracks["nest-g2"]["title"]
    check(len(long_title) == 120, "fixture: Golf's second sub-track has a 120-character title", str(len(long_title)))
    measured: dict = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=chrome, headless=True)
        try:
            for width, height in ((1440, 900), (390, 844)):
                phone = width < 768
                tag = f"[{width}]"
                ctx = browser.new_context(viewport={"width": width, "height": height}, color_scheme="dark",
                                          is_mobile=phone, has_touch=phone)
                page = ctx.new_page()
                errors: list[str] = []
                page.on("pageerror", lambda e, errors=errors: errors.append(f"pageerror: {e}"))
                page.on("console", lambda m, errors=errors: errors.append(f"console.error: {m.text}") if m.type == "error" else None)
                # WHY one exception: track.js asks ../roadmap/doc?track= and its contract is "404 when it has none"
                # (detail.py); Chromium logs that answer as a console error. Every other failed load still fails.
                no_roadmap: list[str] = []
                page.on("response", lambda r, no_roadmap=no_roadmap: no_roadmap.append(r.url)
                        if r.status == 404 and "/roadmap/doc?track=" in r.url else None)
                page.goto(url, wait_until="domcontentloaded")
                ready(page)
                open_drawer(page, phone)
                side = by_id(page.evaluate(SIDE_ROWS))
                measured[f"sidebar-{width}"] = side
                check(all(r["role"] == "treeitem" for r in side.values()) and side["nest-c"]["level"] == "4",  # WHY 4: the V1 sidebar (docs/peps/0008) puts the project row at level 1
                      f"{tag} sidebar rows are tree items with their level", f"Charlie aria-level {side['nest-c']['level']}")
                # a. indentation per level
                indent_checks(side, tag, "sidebar")
                # c. the folder glyph
                check(side["nest-g"]["folder"] and not side["nest-a"]["folder"] and not side["nest-g1"]["folder"],
                      f"{tag} Golf (a group) wears the folder glyph; Alpha and Golf one do not")
                # d. the roll-up on Alpha
                # (docs/peps/0005): a dot is always the track's OWN state; a worse sub-track rides on a pip
                a, b, c = side["nest-a"], side["nest-b"], side["nest-c"]
                check(a["dot"] == a["own"] and a["dot"] in ("idle", "ready") and a["rollup"] == "needs_you",
                      f"{tag} Alpha's dot is its own (not Charlie's needs-you); its roll-up data still says needs_you", f"dot {a['dot']}, own {a['own']}, rollup {a['rollup']}")
                check(b["dot"] == b["own"] and b["dot"] != "awaiting" and c["dot"] == "awaiting",
                      f"{tag} Bravo wears its own dot, Charlie (the one that needs you) wears awaiting", f"Bravo {b['dot']}/{b['own']}, Charlie {c['dot']}")
                check(a["dotColor"] == b["dotColor"] != c["dotColor"], f"{tag} Alpha's dot colour is Bravo's (own state), not Charlie's", f"{a['dotColor']} / {b['dotColor']} / {c['dotColor']}")
                for tid in ("nest-a", "nest-b"):
                    pip = side[tid]["pip"]
                    check(bool(pip) and pip["kind"] == "awaiting" and pip["role"] == "img" and pip["label"] == pip["title"] == "Sub-track Charlie: Needs you",
                          f"{tag} {tid} has a roll-up pip whose label names Charlie", json.dumps(pip))
                    check(bool(pip) and pip["color"] == c["dotColor"] and 5 <= pip["w"] <= 7 and 5 <= pip["h"] <= 7 and pip["dx"] > 0 and pip["dy"] > 0,
                          f"{tag} {tid}'s pip is ~6 px, at the dot's lower right, in Charlie's dot colour", json.dumps(pip))
                check(c["pip"] is None and bool(side["nest-d"]["pip"]) and side["nest-d"]["pip"]["kind"] == "error" and side["nest-d"]["pip"]["label"] == "Sub-track Echo: Error",
                      f"{tag} a leaf has no pip; Delta's pip is Echo's error", json.dumps(side["nest-d"]["pip"]))
                check(side["nest-h"]["pip"] is None and side["nest-h"]["dot"] == side["nest-h"]["own"],
                      f"{tag} Hotel's sub-track is no worse than Hotel: no pip", json.dumps(side["nest-h"]["pip"]))
                check(side["nest-g"]["pip"] is None and side["nest-g"]["rollup"] == tracks["nest-g"]["rollup"]["word"],
                      f"{tag} Golf (a group) has no pip: its folder glyph wears the subtree's state", f"Golf {side['nest-g']['rollup']}")
                # f. the long title
                fit = page.evaluate("""(id) => { const t = document.querySelector(`[data-testid="vt-home-sidebar"] [data-track-id="${id}"] .t`);
                    return {sw: t.scrollWidth, cw: t.clientWidth, overflow: getComputedStyle(t).textOverflow, title: t.getAttribute('title'), text: t.textContent}; }""", "nest-g2")
                check(fit["sw"] > fit["cw"] and fit["overflow"] == "ellipsis" and fit["title"] == long_title and fit["text"] == long_title,
                      f"{tag} the 120-character title ellipsizes, its title (and text) is the full title", f"{fit['sw']} > {fit['cw']}, {fit['overflow']}")
                if shots:
                    page.screenshot(path=str(shots / f"nested-home-{width}.png"))
                # b. fold Alpha: exactly its descendants go
                before = set(side)
                page.click('[data-testid="vt-home-sidebar"] [data-track-id="nest-a"] [data-testid="vt-tree-toggle"]')
                page.wait_for_timeout(200)
                open_drawer(page, phone)
                after = by_id(page.evaluate(SIDE_ROWS))
                check(before - set(after) == {"nest-b", "nest-c"} and set(after) <= before and after["nest-a"]["expanded"] == "false",
                      f"{tag} folding Alpha hides exactly Bravo and Charlie", f"{len(before)} -> {len(after)} rows, gone {sorted(before - set(after))}")
                check(page.evaluate("location.hash") in ("", "#/"), f"{tag} the caret folds without following the row's link", page.evaluate("location.hash"))
                if shots:
                    page.screenshot(path=str(shots / f"nested-folded-{width}.png"))
                if not phone:
                    stamp = page.evaluate("Date.now()")
                    page.wait_for_function("(t) => (window.__vtHomeDoc && Date.parse(window.__vtHomeDoc.generated_at) > 0) && Date.now() - t > 11000", arg=stamp, timeout=20_000)
                    polled = by_id(page.evaluate(SIDE_ROWS))
                    check(set(polled) == set(after) and polled["nest-a"]["expanded"] == "false",
                          f"{tag} the fold survives the 10 s poll (waited 11 s)", f"{len(polled)} rows")
                page.reload(wait_until="domcontentloaded")
                ready(page)
                open_drawer(page, phone)
                reloaded = by_id(page.evaluate(SIDE_ROWS))
                check(set(reloaded) == set(after) and reloaded["nest-a"]["expanded"] == "false",
                      f"{tag} the fold survives a reload", f"{len(reloaded)} rows")
                # g. keyboard: unfold with ArrowRight, fold with ArrowLeft, focus stays on Alpha
                page.focus('[data-testid="vt-home-sidebar"] [data-track-id="nest-a"]')
                page.keyboard.press("ArrowRight")
                page.wait_for_timeout(150)
                k1 = by_id(page.evaluate(SIDE_ROWS))
                f1 = page.evaluate("document.activeElement && document.activeElement.dataset.trackId")
                page.keyboard.press("ArrowLeft")
                page.wait_for_timeout(150)
                k2 = by_id(page.evaluate(SIDE_ROWS))
                f2 = page.evaluate("document.activeElement && document.activeElement.dataset.trackId")
                page.keyboard.press("ArrowRight")
                page.wait_for_timeout(150)
                k3 = by_id(page.evaluate(SIDE_ROWS))
                check(k1["nest-a"]["expanded"] == "true" and "nest-b" in k1 and f1 == "nest-a",
                      f"{tag} ArrowRight on focused Alpha unfolds it, focus stays", f"expanded {k1['nest-a']['expanded']}, focus {f1}")
                check(k2["nest-a"]["expanded"] == "false" and "nest-b" not in k2 and f2 == "nest-a",
                      f"{tag} ArrowLeft on focused Alpha folds it, focus stays", f"expanded {k2['nest-a']['expanded']}, focus {f2}")
                check(k3["nest-a"]["expanded"] == "true" and {"nest-b", "nest-c"} <= set(k3), f"{tag} ArrowRight unfolds it again")
                # a. the Rows view nests too
                page.evaluate("(() => { const s = JSON.parse(localStorage.getItem('vt-home-ui-v1') || '{}'); s.view = 'rows'; s.group = 'project'; localStorage.setItem('vt-home-ui-v1', JSON.stringify(s)); })()")
                page.reload(wait_until="domcontentloaded")
                ready(page)
                rows = by_id(page.evaluate(ROWS))
                indent_checks(rows, tag, "Rows view")
                # f. no sideways scroll, home and pages
                for route in ("", "#/track/nest-a?tab=overview", "#/track/nest-c?tab=overview", "#/track/nest-g2?tab=overview"):
                    page.goto(url + route, wait_until="domcontentloaded")
                    ready(page)
                    if route:
                        page.wait_for_selector('[data-testid="vt-track-page"] .pg-body', timeout=30_000)
                        page.wait_for_timeout(800)
                    widths = page.evaluate("() => [document.documentElement.scrollWidth, document.body.scrollWidth, document.documentElement.clientWidth]")
                    check(max(widths[:2]) <= widths[2], f"{tag} no sideways scroll on {route or 'home'}", str(widths))
                # e. Alpha's sub-tracks, Charlie's breadcrumb
                page.goto(url + "#/track/nest-a?tab=overview", wait_until="domcontentloaded")
                ready(page)
                page.wait_for_selector('[data-testid="vt-subtracks"]', timeout=30_000)
                subs = page.evaluate("""() => [...document.querySelectorAll('[data-testid="vt-subtrack"]')].map((r) => ({id: r.dataset.trackId,
                    rollup: r.dataset.rollup, dot: r.dataset.dot, h: r.getBoundingClientRect().height,
                    pip: (r.querySelector('[data-testid="vt-tree-pip"]') || {dataset: {}}).dataset.pip}))""")
                check([s["id"] for s in subs] == ["nest-b"] and subs[0]["h"] > 0,
                      f"{tag} Alpha's page lists its direct sub-track Bravo (not Charlie, who is Bravo's)", json.dumps(subs))
                check(subs and subs[0]["rollup"] == "needs_you" and subs[0]["dot"] in ("idle", "ready") and subs[0]["pip"] == "awaiting",
                      f"{tag} Bravo's row on Alpha's page: its own dot, a needs-you pip for Charlie", json.dumps(subs))
                if shots:
                    page.evaluate("document.querySelector('[data-testid=vt-subtracks]').scrollIntoView({block: 'center'})")
                    page.wait_for_timeout(200)
                    page.screenshot(path=str(shots / f"nested-alpha-page-{width}.png"))
                if not phone:   # the breadcrumb is hidden at phone width (home.css), the topbar shows the title
                    page.goto(url + "#/track/nest-c?tab=overview", wait_until="domcontentloaded")
                    ready(page)
                    crumb = page.evaluate("document.querySelector('[data-testid=vt-track-crumb]').innerText")
                    parts = [x.strip() for x in crumb.split("/")]
                    check(parts == ["Home", "Nest Lab", "Alpha", "Bravo", "Charlie"], f"{tag} Charlie's breadcrumb reads Nest Lab / Alpha / Bravo / Charlie", crumb)
                    if shots:
                        page.screenshot(path=str(shots / f"nested-charlie-crumb-{width}.png"))
                page.goto(url + "#/track/nest-orphan?tab=overview", wait_until="domcontentloaded")
                ready(page)
                banner = page.evaluate("(() => { const b = document.querySelector('[data-testid=vt-track-tree-problem]'); return b ? b.innerText : null; })()")
                check(bool(banner) and "nest-orphan.md" in banner and "nest-nowhere" in banner,
                      f"{tag} the orphan's page names the note that is wrong", str(banner))
                if shots:
                    page.screenshot(path=str(shots / f"nested-orphan-{width}.png"))
                loads = [e for e in errors if e.startswith("console.error: Failed to load resource") and "404" in e]
                other = [e for e in errors if e not in loads]
                check(not other and len(loads) <= len(no_roadmap), f"{tag} no console errors",
                      f"{len(errors)} logged: {len(loads)} are the documented roadmap 404s ({len(no_roadmap)} roadmap/doc 404 responses); others {other[:3]}")
                ctx.close()
        finally:
            browser.close()
    if out_json:
        out_json.write_text(json.dumps({"results": results, "measured": measured}, indent=1, default=str))
    print(f"home_nested: {'FAIL (' + str(failures) + ')' if failures else 'PASS'} · {len(results)} checks")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
