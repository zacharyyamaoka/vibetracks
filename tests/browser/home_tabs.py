"""The track page's tabs, README, Results pivot and hover cards (docs/peps/0006), measured in headless Chromium.
Each check is a measurement (getBoundingClientRect, computed style, the files the page was built from), never DOM
presence alone.

    python3 tests/browser/home_tabs.py --make-workspace DIR      (writes the synthetic workspace, prints the lane command)
    uv run --no-project --with playwright==1.55.0 python tests/browser/home_tabs.py [URL] [--shots DIR] [--json OUT]

URL defaults to $VT_HOME_URL, else http://127.0.0.1:4489/home/. Two suites, each run when the lane serves its track
and SKIPPED (said loudly) when it does not:

REAL (the lane serves the real workspace; track "grasping" with vibe-kpi and vibe-readme; read-only real BAM data):
 1. at 1440x900 dark and 390x844 light the tabs read Overview · Results · Activity · Agents · Auditor; the README
    renders a heading from the real README file, collapsed; at 1440 the KPI head's top is <= 900 px; Show all opens it;
 2. Results renders every run (the "N runs" count equals runs_table.jsonl's rows, counted here), collapsed to model
    families; hovering a real model's header shows a card with that model's catalog title; Open page shows its page in
    the side peek in an iframe sandboxed allow-scripts only; the cold time from the tab click to the first value cell;
 4. keep-alive: after two polls (>= 21 s) the <vt-pivot> is the same node with the same expanded and sorted state;
 5. no sideways scroll at 390 on any tab; no console errors but the documented roadmap 404.
SYNTHETIC (--make-workspace; tests/test_home_trackfile.make_workspace):
 3. a declared custom tab renders its HTML in the sandboxed iframe (its script runs, cannot reach the parent or
    storage); an undeclared index answers 404; the 9 MB tab is refused (413, and the page says why); the README's
    injected script and onerror never run, its table and code render; a note's bad entries are named on its page; the
    tab list is a keyboard tablist; and 5 again on every tab of the synthetic track.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

DEFAULT_URL = "http://127.0.0.1:4489/home/"
DEFAULT_CHROME = "/home/bam/.cache/ms-playwright/chromium-1243/chrome-linux64/chrome"
HERE = Path(__file__).resolve().parent
results: list[dict] = []
measured: dict = {}
failures = 0


def check(ok: bool, name: str, detail: str = "") -> None:
    global failures
    results.append({"ok": bool(ok), "name": name, "detail": detail})
    print(f"{'ok  ' if ok else 'FAIL'} {name}{(' · ' + detail) if detail else ''}", flush=True)
    if not ok:
        failures += 1


def make(target: Path) -> None:
    sys.path.insert(0, str(HERE.parent.parent))
    sys.path.insert(0, str(HERE.parent))
    from test_home_trackfile import make_workspace  # noqa: PLC0415

    target.mkdir(parents=True, exist_ok=True)
    workspace = make_workspace(target)
    print(f"workspace: {workspace}")
    print("serve it (the lane port, the fixture account, no share):")
    print(f"VIBETRACKS_CLAUDE_HOMES={target / 'claude-fixa'} VIBETRACKS_SHARE=off VIBETRACKS_HOME_CACHE={target / 'cache'} "
          f"python3 clank/backend/server.py --port 4489 --workspace {workspace} --data-home {target / 'data'}")


def ready(page) -> None:
    page.wait_for_selector('[data-testid="vt-home"][data-ready="1"]', timeout=120_000)
    page.wait_for_timeout(300)


def track_page(page, url: str, track: str, tab: str) -> None:
    page.goto(f"{url}#/track/{track}?tab={tab}", wait_until="domcontentloaded")
    ready(page)
    page.wait_for_selector(f'[data-testid="vt-track-page"][data-tab="{tab}"] .pg-body', timeout=60_000)


def http_status(address: str) -> int:
    try:
        with urllib.request.urlopen(address, timeout=60) as answer:
            return answer.status
    except urllib.error.HTTPError as error:
        return error.code


def no_sideways(page) -> list[int]:
    return page.evaluate("() => [document.documentElement.scrollWidth, document.body.scrollWidth, document.documentElement.clientWidth]")


TABS = "() => [...document.querySelectorAll('.pg-tabs [role=tab]')].map((b) => ({id: b.dataset.id, text: b.textContent.trim(), sel: b.getAttribute('aria-selected'), ti: b.tabIndex}))"
GRID = """() => { const el = document.querySelector('vt-pivot'); const g = el && el.viewer && el.viewer.querySelector('perspective-viewer-datagrid');
  return g && g.shadowRoot && g.shadowRoot.querySelector('regular-table'); }"""
FIRST_CELL = "() => { const t = (" + GRID + ")(); return !!(t && t.querySelector('tbody td[data-col]')); }"
ROWS = "() => { const t = (" + GRID + ")(); return t ? [...t.querySelectorAll('tbody tr')].map((tr) => { const th = [...tr.querySelectorAll('th')].pop(); return th ? th.textContent.trim() : ''; }) : []; }"
PIVOT = """() => { const el = document.querySelector('vt-pivot'); return el ? {state: el.dataset.state, meta: (el.querySelector('[data-ctl=meta]') || {}).textContent,
  sort: el.getAttribute('sort'), sortBy: el.getAttribute('sort-by'), rows: el.getAttribute('rows'), columns: el.getAttribute('columns'),
  expand: el.getAttribute('expand'), kpi: el.getAttribute('kpi'), timings: el.timings} : null; }"""


def console_ok(errors: list[str], no_roadmap: list[str], tag: str) -> None:
    loads = [e for e in errors if e.startswith("console.error: Failed to load resource") and "404" in e]
    other = [e for e in errors if e not in loads]
    check(not other and len(loads) <= len(no_roadmap), f"{tag} no console errors but the roadmap 404",
          f"{len(errors)} logged: {len(loads)} 404 loads, {len(no_roadmap)} of them roadmap/doc; others {other[:3]}")


def new_page(browser, width: int, height: int, scheme: str):
    phone = width < 768
    ctx = browser.new_context(viewport={"width": width, "height": height}, color_scheme=scheme, is_mobile=phone, has_touch=phone)
    page = ctx.new_page()
    errors: list[str] = []
    no_roadmap: list[str] = []
    page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    page.on("console", lambda m: errors.append(f"console.error: {m.text}") if m.type == "error" else None)
    # WHY one exception: track.js asks ../roadmap/doc?track= and its contract is "404 when it has none" (detail.py)
    page.on("response", lambda r: no_roadmap.append(r.url) if r.status == 404 and "/roadmap/doc?track=" in r.url else None)
    page.on("response", lambda r: measured.setdefault("http_errors", []).append(f"{r.status} {r.url}") if r.status >= 400 else None)
    return ctx, page, errors, no_roadmap


# ------------------------------------------------------------------------------------------------ REAL: grasping

def real(browser, url: str, doc: dict, shots: Path | None) -> None:
    track = json.loads(urllib.request.urlopen(url + "track?id=grasping", timeout=120).read())
    files = track.get("files") or {}
    if not files.get("kpi") or not files.get("readme"):
        print("SKIP real suite: grasping declares no vibe-kpi or vibe-readme on this lane")
        return
    readme_text = Path(files["readme"]["path"]).read_text(encoding="utf-8")
    heading = next(line.lstrip("#").strip() for line in readme_text.splitlines() if line.startswith("#"))
    kpi_dir = Path(files["readme"]["path"]).parent
    runs_file = kpi_dir / "runs_table.jsonl"
    rows = [json.loads(line) for line in runs_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    runs_n = sum(1 for r in rows if isinstance(r, dict))
    catalog = json.loads((kpi_dir / "kpi_catalog.json").read_text(encoding="utf-8"))
    models = {e["id"]: e for e in json.loads((kpi_dir / catalog["facet_catalogs"]["model"]).read_text(encoding="utf-8"))["entries"]}
    families = {models[r["facets"]["model"]]["group"] for r in rows if r["facets"].get("model") in models}
    measured["real"] = {"runs_table_rows": runs_n, "families": sorted(families), "heading": heading}
    for width, height, scheme in ((1440, 900, "dark"), (390, 844, "light")):
        tag = f"[real {width} {scheme}]"
        ctx, page, errors, no_roadmap = new_page(browser, width, height, scheme)
        track_page(page, url, "grasping", "overview")
        page.wait_for_selector('[data-testid="vt-readme"][data-state="ready"]', timeout=30_000)
        page.wait_for_timeout(1200)
        tabs = page.evaluate(TABS)
        words = [t["text"].split(" ")[0] for t in tabs]
        check(words == ["Overview", "Results", "Activity", "Agents", "Auditor"], f"{tag} tabs read Overview · Results · Activity · Agents · Auditor", " · ".join(t["text"] for t in tabs))
        rd = page.evaluate("""(heading) => { const s = document.querySelector('[data-testid=vt-readme]'); const b = s.querySelector('.vt-rd-body');
            const h = [...b.querySelectorAll('h1, h2')].map((x) => x.textContent.trim());
            const head = document.querySelector('[data-testid=vtk-l0]');
            return {headings: h, has: h.includes(heading), open: s.classList.contains('open'), ch: b.clientHeight, sh: b.scrollHeight,
              kpiTop: head ? head.getBoundingClientRect().top + scrollY : null, kpiH2: (() => { const x = document.querySelector('.pg-h2.bar2'); return x ? x.getBoundingClientRect().top + scrollY : null; })(),
              updated: s.querySelector('.vt-rd-src').textContent, src: s.querySelector('.vt-rd-src').title}; }""", heading)
        measured[f"readme-{width}"] = rd
        check(rd["has"], f"{tag} the README renders the real file's heading as h1/h2", f"{heading!r} in {rd['headings'][:3]}")
        check(not rd["open"] and rd["sh"] > rd["ch"] + 20, f"{tag} the README is collapsed by default", f"{rd['ch']} of {rd['sh']} px shown")
        check(rd["src"] == files["readme"]["path"] and rd["updated"].startswith("updated "), f"{tag} 'updated <age>' with the source path on hover", f"{rd['updated']} · {rd['src']}")
        if width == 1440:
            check(rd["kpiTop"] is not None and rd["kpiTop"] <= 900, f"{tag} the KPI head's top is <= 900 px from the page top", f"L0 tile top {rd['kpiTop']:.0f} px, KPIs heading {rd['kpiH2']:.0f} px")
        if shots:
            page.screenshot(path=str(shots / f"real-overview-{width}-{scheme}.png"))
        page.click('[data-testid="vt-readme-more"]')
        page.wait_for_timeout(300)
        opened = page.evaluate("() => { const s = document.querySelector('[data-testid=vt-readme]'); const b = s.querySelector('.vt-rd-body'); return {open: s.classList.contains('open'), ch: b.clientHeight, sh: b.scrollHeight, label: s.querySelector('[data-testid=vt-readme-more]').textContent}; }")
        check(opened["open"] and opened["ch"] >= opened["sh"] - 1 and opened["ch"] > rd["ch"], f"{tag} Show all opens the whole README", json.dumps(opened))
        if shots and width == 1440:
            page.screenshot(path=str(shots / f"real-readme-open-{width}-{scheme}.png"), full_page=True)
        page.click('[data-testid="vt-readme-more"]')
        page.wait_for_timeout(1500)   # the Overview prefetches the engine and the runs while idle
        # 2. Results: the click to the first value cell
        started = time.perf_counter()
        page.click('[data-testid="vt-track-tab-results"]')
        page.wait_for_function(FIRST_CELL, timeout=30_000)
        cold = round((time.perf_counter() - started) * 1000)
        page.wait_for_timeout(600)
        piv = page.evaluate(PIVOT)
        measured[f"results-{width}"] = {"cold_ms": cold, "pivot": piv}
        check(piv["meta"] == f"{runs_n} runs", f"{tag} the pivot counts every run of runs_table.jsonl", f"{piv['meta']!r}, file has {runs_n}")
        labels = page.evaluate(ROWS)
        check(labels[0] == "All runs" and set(labels[1:]) == families, f"{tag} rows are collapsed to the model families", f"{len(labels) - 1} rows, {len(families)} families")
        check(page.evaluate("() => { const t = (" + GRID + ")(); return t.querySelectorAll('tbody th[data-entity^=\"model:\"]').length; }") == 0,
              f"{tag} no model row shows until a family is opened")
        if width == 1440:
            check(cold <= 1500, f"{tag} cold time from the tab click to the first value cell <= 1500 ms", f"{cold} ms (pivot timings {piv['timings']})")
        widths = no_sideways(page)
        check(max(widths[:2]) <= widths[2], f"{tag} no sideways scroll on Results", str(widths))
        if shots:
            page.screenshot(path=str(shots / f"real-results-{width}-{scheme}.png"))
        if width == 1440:
            # the hover card on a real model, then its page in the peek
            family = models["M2.hill"]["group"] if "M2.hill" in models else sorted(families)[0]
            model = "M2.hill" if "M2.hill" in models else next(m for m, e in models.items() if e["group"] == family)
            page.locator("vt-pivot tbody th.psp-tree-label", has_text=family).first.click()
            page.wait_for_timeout(800)
            header = page.locator(f'vt-pivot th[data-entity="model:{model}"]').first
            page.mouse.move(700, 200)
            header.hover()
            page.wait_for_selector('[data-testid="vt-hover-card"]:not([hidden])', timeout=5000)
            page.wait_for_timeout(400)
            card = page.evaluate("""() => { const c = document.querySelector('[data-testid=vt-hover-card]');
                return {title: c.querySelector('.vtc-title').textContent, deco: [...c.querySelectorAll('*')].filter((n) => getComputedStyle(n).textDecorationLine !== 'none' && !n.matches('.vtc-open:hover')).length}; }""")
            check(card["title"] == models[model]["title"], f"{tag} hovering {model}'s header shows its catalog title", card["title"])
            check(card["deco"] == 0, f"{tag} nothing in the card is underlined", f"{card['deco']} decorated")
            if shots:
                page.screenshot(path=str(shots / f"real-card-{width}-{scheme}.png"))
            page.click('[data-testid="vt-card-open"]')
            page.wait_for_selector('vt-peek:not([hidden]) iframe[data-testid="vt-page-frame"]', timeout=5000)
            page.wait_for_timeout(1200)
            frame = page.evaluate("""() => { const f = document.querySelector('vt-peek iframe'); return {sandbox: f.getAttribute('sandbox'), opaque: f.contentDocument === null,
                src: f.getAttribute('src'), crumbs: document.querySelector('vt-peek .vtp-crumbs').innerText.replace(/\\s+/g, ' ')}; }""")
            check(frame["sandbox"] == "allow-scripts" and frame["opaque"], f"{tag} Open page shows the model page in the peek, sandbox allow-scripts only", json.dumps(frame))
            check("model_pages" in frame["src"] and models[model]["title"][:20] in frame["crumbs"], f"{tag} it is {model}'s own page, named in the crumbs", frame["crumbs"])
            if shots:
                page.screenshot(path=str(shots / f"real-peek-page-{width}-{scheme}.png"))
            page.keyboard.press("Escape")
            page.wait_for_timeout(400)
            # 4. keep-alive across two polls: open a family, sort by value, wait >= 21 s
            page.select_option("vt-pivot select[data-ctl=sort]", "desc")
            page.wait_for_timeout(1500)
            before = page.evaluate("() => { window.__vtPivotNode = document.querySelector('vt-pivot'); return {rows: (" + ROWS + ")(), pivot: (" + PIVOT + ")(), gen: window.__vtHomeDoc.generated_at}; }")
            fetched = []
            page.on("request", lambda r: fetched.append(r.url) if r.url.endswith("/home/doc") else None)
            page.wait_for_timeout(21_500)
            after = page.evaluate("() => ({same: document.querySelector('vt-pivot') === window.__vtPivotNode, rows: (" + ROWS + ")(), pivot: (" + PIVOT + ")(), gen: window.__vtHomeDoc.generated_at})")
            check(len(fetched) >= 2, f"{tag} two polls of the home document happened while waiting", f"{len(fetched)} GET doc in 21.5 s")
            check(after["same"], f"{tag} after two polls the <vt-pivot> is the same node")
            check(after["rows"] == before["rows"] and after["pivot"]["sort"] == before["pivot"]["sort"] == "desc" and family in after["rows"] and model in after["rows"],
                  f"{tag} its sort (desc) and the opened family ({family}) are unchanged", f"{len(after['rows'])} rows")
            if shots:
                page.screenshot(path=str(shots / f"real-results-kept-{width}-{scheme}.png"))
        # 5. no sideways scroll on every tab
        for tab in ("overview", "results", "activity", "agents", "auditor"):
            page.click(f'[data-testid="vt-track-tab-{tab}"]')
            page.wait_for_timeout(900 if tab == "results" else 400)
            widths = no_sideways(page)
            check(max(widths[:2]) <= widths[2], f"{tag} no sideways scroll on {tab}", str(widths))
            hidden = page.evaluate("() => { const h = document.querySelector('[data-testid=vt-results-host]'); return h ? h.hidden : true; }")
            check(hidden == (tab != "results"), f"{tag} the pivot's host shows on Results only ({tab})", f"hidden={hidden}")
        console_ok(errors, no_roadmap, tag)
        ctx.close()


# ------------------------------------------------------------------------------------------------ SYNTHETIC: tabs-lab

def synthetic(browser, url: str, shots: Path | None) -> None:
    for width, height, scheme in ((1440, 900, "dark"), (390, 844, "light")):
        tag = f"[synthetic {width} {scheme}]"
        ctx, page, errors, no_roadmap = new_page(browser, width, height, scheme)
        track_page(page, url, "tabs-lab", "overview")
        page.wait_for_selector('[data-testid="vt-readme"][data-state="ready"]', timeout=30_000)
        page.wait_for_timeout(500)
        tabs = page.evaluate(TABS)
        check([t["text"].split(" ")[0] for t in tabs] == ["Overview", "Results", "Activity", "Agents", "Auditor", "Hello", "Too"],
              f"{tag} standard tabs first, then the note's own", " · ".join(t["text"] for t in tabs))
        check([t["ti"] for t in tabs].count(0) == 1 and tabs[0]["ti"] == 0, f"{tag} one Tab stop in the tab list (roving tabindex)")
        rd = page.evaluate("""() => { const b = document.querySelector('[data-testid=vt-readme-body]');
            return {injected: window.__readmeInjected === true, scripts: b.querySelectorAll('script, [onerror], style, iframe').length, tables: b.querySelectorAll('table').length,
                    code: b.querySelectorAll('pre code').length, h2: [...b.querySelectorAll('h2')].map((h) => h.textContent), rel: (b.querySelector('.vt-rd-deadlink') || {}).title || null,
                    out: (b.querySelector('a[href^="https:"]') || {rel: null}).rel}; }""")
        check(not rd["injected"] and rd["scripts"] == 0, f"{tag} the README's script and onerror never run (sanitised)", json.dumps(rd))
        check(rd["tables"] == 1 and rd["code"] == 1 and rd["h2"][:1] == ["Tabs lab: where the fixture stands"], f"{tag} the README's table, code and heading render", json.dumps(rd))
        check(rd["rel"] and rd["rel"].startswith("notes.md") and rd["out"] == "noopener noreferrer", f"{tag} a relative link is not followed; an outside link opens apart", json.dumps(rd))
        # keyboard tablist
        page.focus('[data-testid="vt-track-tab-overview"]')
        page.keyboard.press("ArrowRight")
        page.wait_for_timeout(300)
        k1 = page.evaluate("() => ({tab: document.querySelector('[data-testid=vt-track-page]').dataset.tab, focus: document.activeElement.dataset.id, hash: location.hash})")
        page.keyboard.press("End")
        page.wait_for_timeout(300)
        k2 = page.evaluate("() => ({tab: document.querySelector('[data-testid=vt-track-page]').dataset.tab, focus: document.activeElement.dataset.id})")
        check(k1["tab"] == k1["focus"] == "results" and "tab=results" in k1["hash"], f"{tag} ArrowRight moves to Results, focus follows, the URL says so", json.dumps(k1))
        check(k2["tab"] == k2["focus"] == "custom-1", f"{tag} End moves to the last tab", json.dumps(k2))
        # 3. the custom tab
        track_page(page, url, "tabs-lab", "custom-0")
        page.wait_for_selector('iframe[data-testid="vt-custom-frame"]', timeout=10_000)
        page.wait_for_timeout(1200)
        frame = page.evaluate("""() => { const f = document.querySelector('iframe[data-testid=vt-custom-frame]'); const s = document.querySelector('[data-testid=vt-custom-slot]');
            const fb = f.getBoundingClientRect(), sb = s.getBoundingClientRect();
            return {sandbox: f.getAttribute('sandbox'), opaque: f.contentDocument === null, src: f.getAttribute('src'),
                    dx: Math.abs(fb.left - sb.left), dy: Math.abs(fb.top - sb.top), dw: Math.abs(fb.width - sb.width), h: fb.height}; }""")
        check(frame["sandbox"] == "allow-scripts" and frame["opaque"], f"{tag} the custom tab is an iframe sandboxed allow-scripts only", json.dumps(frame))
        check(frame["dx"] < 1.5 and frame["dy"] < 1.5 and frame["dw"] < 1.5 and frame["h"] >= 400, f"{tag} the frame lies exactly over its slot", json.dumps(frame))
        inner = next((f for f in page.frames if "kind=tab" in f.url), None)
        probe = inner.locator("#probe").text_content() if inner else None
        heading = inner.locator("#hello").text_content() if inner else None
        check(heading == "Hello from a custom tab" and probe and probe.startswith("scripts run · parent blocked · storage blocked"),
              f"{tag} its HTML renders and its script runs, but cannot reach the page or storage", str(probe))
        if shots:
            page.screenshot(path=str(shots / f"synthetic-custom-{width}-{scheme}.png"))
        node = page.evaluate("() => { window.__vtFrame = document.querySelector('iframe[data-testid=vt-custom-frame]'); return true; }")
        page.wait_for_timeout(11_000)
        kept = page.evaluate("() => document.querySelector('iframe[data-testid=vt-custom-frame]') === window.__vtFrame")
        check(node and kept, f"{tag} the custom tab's iframe survives the 10 s poll (not reloaded)")
        # asked from here, not from the page: a refused request is the point, and the page's console must stay clean
        status = [http_status(urllib.parse.urljoin(url, f"../trackfile?track=tabs-lab&kind=tab&i={i}")) for i in (2, 1, 0)]
        check(status == [404, 413, 200], f"{tag} undeclared index 404, the 9 MB tab 413, the declared one 200", str(status))
        track_page(page, url, "tabs-lab", "custom-1")
        page.wait_for_timeout(400)
        big = page.evaluate("() => ({frame: !!document.querySelector('[data-testid=vt-track-page] iframe, .vt-keep:not([hidden]) iframe'), text: document.querySelector('.pg-body').innerText})")
        check(not big["frame"] and "over the 8 MB" in big["text"], f"{tag} the 9 MB tab is refused on the page, with why", big["text"][:120])
        # every tab: no sideways scroll
        for tab in ("overview", "results", "activity", "agents", "auditor", "custom-0", "custom-1"):
            track_page(page, url, "tabs-lab", tab)
            page.wait_for_timeout(1500 if tab == "results" else 400)
            widths = no_sideways(page)
            check(max(widths[:2]) <= widths[2], f"{tag} no sideways scroll on {tab}", str(widths))
            if shots and tab == "results":
                page.screenshot(path=str(shots / f"synthetic-results-{width}-{scheme}.png"))
        # a note's refused entries are named on its page
        track_page(page, url, "tabs-bad", "overview")
        banner = page.evaluate("() => { const b = document.querySelector('[data-testid=vt-track-files-problem]'); return b ? b.innerText : null; }")
        check(bool(banner) and "tabs-bad.md" in banner and "vibe-readme" in banner and "at most 6" in banner, f"{tag} tabs-bad's page names its note and each refusal", (banner or "")[:160])
        if shots:
            page.screenshot(path=str(shots / f"synthetic-bad-{width}-{scheme}.png"))
        console_ok(errors, no_roadmap, tag)
        ctx.close()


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
        print(f"SKIP home_tabs: no browser at {chrome}")
        return 0
    try:
        doc = json.loads(urllib.request.urlopen(url + "doc", timeout=120).read())
    except (urllib.error.URLError, OSError, ValueError) as error:
        print(f"SKIP home_tabs: page not reachable at {url} ({error})")
        return 0
    ids = {t["id"] for p in doc["projects"] for t in p["tracks"]}
    from playwright.sync_api import sync_playwright

    ran = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=chrome, headless=True)
        try:
            if "grasping" in ids:
                real(browser, url, doc, shots)
                ran.append("real")
            else:
                print("SKIP real suite: this lane does not serve track grasping")
            if "tabs-lab" in ids:
                synthetic(browser, url, shots)
                ran.append("synthetic")
            else:
                print("SKIP synthetic suite: this lane does not serve tabs-lab; run --make-workspace and serve it")
        finally:
            browser.close()
    if out_json:
        out_json.write_text(json.dumps({"results": results, "measured": measured}, indent=1, default=str))
    print(f"home_tabs ({', '.join(ran) or 'nothing'}): {'FAIL (' + str(failures) + ')' if failures else 'PASS'} · {len(results)} checks")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
