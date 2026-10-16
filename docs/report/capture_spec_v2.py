"""Capture the Oct 16 "spec v2" report's evidence from a running lane: views, a debug re-run, the media it kept, and
the acceptance measurements (docs/peps/0007, "Views and debug runs").

    uv run --no-project --with playwright==1.55.0 python docs/report/capture_spec_v2.py \
        --url http://127.0.0.1:4492/home/ --track vibetracks --results ~/.local/share/vibetracks/spec/vibetracks \
        --out <assets dir> [--skip-runs]

It clicks "Re-run with debug" on a browser harness check (the hero video's first half), waits for the run, then opens
the test's peek on the result (the second half), and starts a debug run of the Storybook suite through the same POST.
Each acceptance number is measured here: from the page (getBoundingClientRect, naturalWidth, readyState, a fetch of the
trace link) or, for counts, from the run's own item files on disk, never from the tree the page shows. Writes PNGs,
hero-a.webm / hero-b.webm and facts.json into --out; build_spec_v2_report.py lays them out.
"""

from __future__ import annotations

import argparse
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

CHROME = "/home/bam/.cache/ms-playwright/chromium-1243/chrome-linux64/chrome"
HERO_CHECK = "browser:home_b2::[dark 1440] row height 26.0 px"
STORY_CHECK = "storybook:storybook/stories/pages/Home.stories.js::pages-home--rows"
PY_CHECK = "python:test_spec_route.SpecRouteTest.test_only_ids_reach_the_runner"
VIEWPORT = {"width": 1280, "height": 800}


def get_json(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=120) as answer:
        return json.loads(answer.read())


def post_run(base: str, track: str, suites: list[str], mode: str) -> tuple[int, dict]:
    origin = "{0.scheme}://{0.netloc}".format(urllib.parse.urlsplit(base))
    request = urllib.request.Request(urllib.parse.urljoin(base, "../spec-run"), method="POST",
                                     data=json.dumps({"track": track, "suite": suites, "target": "lane", "mode": mode}).encode(),
                                     headers={"Content-Type": "application/json", "Origin": origin})
    try:
        with urllib.request.urlopen(request, timeout=60) as answer:
            return answer.status, json.loads(answer.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"{}")


def wait_idle(base: str, track: str, limit: float = 1800) -> dict:
    deadline = time.monotonic() + limit
    url = urllib.parse.urljoin(base, f"../spec/run?track={track}")
    time.sleep(2)
    while time.monotonic() < deadline:
        run = get_json(url)
        if not run["busy"]:
            return run
        time.sleep(3)
    raise SystemExit("the run never finished")


def peek_url(base: str, track: str, check: str, full: bool = False) -> str:
    # the peek writes each id URI-encoded inside a query value (vt-peek.js hashFor), so the id is encoded twice
    query = urllib.parse.urlencode({"tab": "spec", "peek": "check:" + urllib.parse.quote(check, safe=""),
                                    **({"peekfull": "1"} if full else {})})
    return f"{base}#/track/{track}?{query}"


def ready(page) -> None:
    page.wait_for_selector('[data-testid="vt-spec-tree"]', timeout=180_000)
    page.wait_for_timeout(600)


def latest_items(results: Path, suites: list[str]) -> dict[str, list[dict]]:
    """Each suite's latest run's items, read from disk (the independent side of the count checks)."""

    latest: dict[str, dict] = {}
    for line in (results / "runs_table.jsonl").read_text().splitlines():
        row = json.loads(line)
        if row["facets"]["suite"] in suites:
            latest[row["facets"]["suite"]] = row
    return {s: [json.loads(x) for x in (results / r["items"]["path"]).read_text().splitlines()] for s, r in latest.items()}


def walk(node: dict):
    yield node
    for child in node.get("children") or []:
        yield from walk(child)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--track", default="vibetracks")
    parser.add_argument("--results", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--skip-runs", action="store_true", help="reuse the last debug runs")
    args = parser.parse_args()
    base, track = args.url, args.track
    results = Path(args.results).expanduser()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    facts: dict = {"url": base}
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=CHROME, headless=True)
        errors: list[str] = []

        def context(video: str | None = None):
            options = dict(viewport=VIEWPORT, color_scheme="dark")
            if video:
                options.update(record_video_dir=str(out / video), record_video_size=VIEWPORT)
            ctx = browser.new_context(**options)
            page = ctx.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            return ctx, page

        # ---------------------------------------------------------------- the four views and the also-under chip
        ctx, page = context()
        page.goto(f"{base}#/track/{track}?tab=spec")
        ready(page)
        page.click('[data-testid="vt-spec-view"][data-view="feature"]')
        page.wait_for_timeout(400)
        page.screenshot(path=str(out / "view-feature.png"))
        chip = page.locator('[data-testid="vt-spec-also"]').first
        chip.scroll_into_view_if_needed()
        facts["also_chips"] = page.locator('[data-testid="vt-spec-also"]').count()
        row = page.locator('.vst-row:has([data-testid="vt-spec-also"])').first
        box = row.bounding_box()
        page.screenshot(path=str(out / "also-under.png"), clip={"x": 300, "y": max(0, box["y"] - 120), "width": 980, "height": 300})
        for view in ("flat", "suite", "failing"):
            page.click(f'[data-testid="vt-spec-view"][data-view="{view}"]')
            page.wait_for_timeout(500)
            page.evaluate("window.scrollTo(0, 0)")
            page.screenshot(path=str(out / f"view-{view}.png"))
        # acceptance 5: the Flat view's rows against the run's item files
        page.click('[data-testid="vt-spec-view"][data-view="flat"]')
        page.wait_for_timeout(500)
        flat_rows = page.locator('[data-testid="vt-spec-row"]').count()
        doc = get_json(urllib.parse.urljoin(base, f"../spec/doc?track={track}"))
        items = latest_items(results, [s["id"] for s in doc["suites"]])
        item_ids = {i["item_id"] for rows in items.values() for i in rows}
        facts["flat"] = {"rows": flat_rows, "items": sum(len(rows) for rows in items.values()), "distinct_items": len(item_ids)}
        # acceptance 4: no node counts more than the distinct tests under it, checked against the item files
        worst = {"over": 0, "nodes": 0, "not_in_items": 0}
        for node in walk(doc["root"]):
            if node["kind"] == "check":
                continue
            under = {n["id"] for n in walk(node) if n["kind"] == "check"}
            worst["nodes"] += 1
            worst["over"] = max(worst["over"], node["total"] - len(under & item_ids))
            worst["not_in_items"] += len(under - item_ids)
        placements = [n["id"] for n in walk(doc["root"]) if n["kind"] == "check"]
        facts["distinct"] = {**worst, "root_total": doc["root"]["total"], "item_ids": len(item_ids),
                             "check_placements": len(placements), "distinct_placed": len(set(placements)),
                             "features_drawn": len([n for n in walk(doc["root"]) if n["kind"] == "feature"]),
                             "features": doc["counts"]["features"]}
        ctx.close()

        # ---------------------------------------------------------------- hero, first half: views, a test, debug
        if not args.skip_runs:
            ctx, page = context("hero-a")
            page.goto(f"{base}#/track/{track}?tab=spec")
            ready(page)
            page.click('[data-testid="vt-spec-view"][data-view="feature"]')
            page.wait_for_timeout(1500)
            for view in ("suite", "failing", "flat"):
                page.click(f'[data-testid="vt-spec-view"][data-view="{view}"]')
                page.wait_for_timeout(1300)
            page.click('[data-testid="vt-spec-filter"]')
            page.keyboard.type("dark 1440] row height", delay=45)
            page.wait_for_timeout(900)
            target = page.locator(f'[data-testid="vt-spec-row"][data-node="{HERO_CHECK}"]')
            target.hover()
            page.wait_for_timeout(700)
            target.locator('[data-testid="vt-spec-rerun-debug"]').click()
            page.wait_for_selector('[data-testid="vt-spec-busy"]', timeout=20_000)
            page.wait_for_timeout(1500)
            page.screenshot(path=str(out / "debug-busy.png"))
            target.locator(".vst-t").click()
            page.wait_for_selector('[data-testid="vt-spec-peek-check"]', timeout=20_000)
            page.wait_for_timeout(2200)
            ctx.close()
            run = wait_idle(base, track)
            facts["browser_debug_run"] = run.get("last")
            code, answer = post_run(base, track, ["storybook"], "debug")
            facts["storybook_post"] = code
            facts["storybook_debug_run"] = wait_idle(base, track).get("last")

        # ---------------------------------------------------------------- hero, second half: the media appear
        ctx, page = context("hero-b")
        page.goto(peek_url(base, track, HERO_CHECK))
        ready(page)
        page.wait_for_selector('[data-testid="vt-spec-peek-media"] img', timeout=60_000)
        page.wait_for_timeout(1800)
        page.locator('[data-testid="vt-spec-peek-media"] .vt-media-tile[data-kind="video"]').first.click()
        page.wait_for_selector("dialog[open] video", timeout=20_000)
        page.evaluate("document.querySelector('dialog[open] video').play()")
        page.wait_for_timeout(3500)
        page.keyboard.press("Escape")
        page.wait_for_timeout(600)
        page.locator('[data-testid="vt-spec-peek-trace"]').first.scroll_into_view_if_needed()
        page.wait_for_timeout(1800)
        ctx.close()

        # ---------------------------------------------------------------- acceptance 1: screenshot, video, trace
        ctx, page = context()
        page.goto(peek_url(base, track, HERO_CHECK))
        ready(page)
        page.wait_for_selector('[data-testid="vt-spec-peek-media"] img', timeout=60_000)
        page.wait_for_function("() => [...document.querySelectorAll('[data-testid=\"vt-spec-peek-media\"] img')].every((i) => i.complete)", timeout=30_000)
        widths = page.evaluate("() => [...document.querySelectorAll('[data-testid=\"vt-spec-peek-media\"] img')].map((i) => i.naturalWidth)")
        page.screenshot(path=str(out / "peek-browser.png"))
        page.locator('[data-testid="vt-spec-peek-media"] .vt-media-tile[data-kind="video"]').first.click()
        page.wait_for_selector("dialog[open] video", timeout=20_000)
        ready_state = page.evaluate("""async () => { const v = document.querySelector('dialog[open] video');
            for (let i = 0; i < 100 && v.readyState < 2; i++) await new Promise((r) => setTimeout(r, 100));
            return {readyState: v.readyState, duration: v.duration, width: v.videoWidth}; }""")
        page.screenshot(path=str(out / "lightbox-video.png"))
        page.keyboard.press("Escape")
        trace = page.evaluate("""async () => { const a = document.querySelector('[data-testid="vt-spec-peek-trace-link"]');
            const r = await fetch(a.href); const b = await r.arrayBuffer();
            return {status: r.status, disposition: r.headers.get('content-disposition'), bytes: b.byteLength, download: a.hasAttribute('download'),
                    command: document.querySelector('[data-testid="vt-spec-peek-trace-cmd"]').textContent}; }""")
        facts["acceptance_1"] = {"image_natural_widths": widths, "video": ready_state, "trace": trace}
        ctx.close()

        # ---------------------------------------------------------------- acceptance 2: a story's screenshot
        ctx, page = context()
        page.goto(peek_url(base, track, STORY_CHECK))
        ready(page)
        page.wait_for_selector('[data-testid="vt-spec-peek-media"] img', timeout=60_000)
        page.wait_for_function("() => [...document.querySelectorAll('[data-testid=\"vt-spec-peek-media\"] img')].every((i) => i.complete)", timeout=30_000)
        facts["acceptance_2"] = page.evaluate("""() => [...document.querySelectorAll('[data-testid="vt-spec-peek-media"] .vt-media-tile')].map((t) =>
            ({caption: t.title, naturalWidth: (t.querySelector('img') || {}).naturalWidth || 0}))""")
        page.screenshot(path=str(out / "peek-story.png"))
        ctx.close()

        # ---------------------------------------------------------------- acceptance 3: a Python test's log and link
        ctx, page = context()
        page.goto(peek_url(base, track, PY_CHECK))
        ready(page)
        page.wait_for_selector('[data-testid="vt-spec-peek-log"]', timeout=60_000)
        page.click('[data-testid="vt-spec-peek-log"] summary')
        page.wait_for_function("() => !document.querySelector('[data-testid=\"vt-spec-peek-log\"] pre').textContent.startsWith('Reading')", timeout=20_000)
        facts["acceptance_3"] = page.evaluate("""() => ({log: document.querySelector('[data-testid="vt-spec-peek-log"] pre').textContent.slice(0, 400),
            links: [...document.querySelectorAll('[data-testid="vt-spec-peek-link"]')].map((a) => ({text: a.textContent, href: a.href, rel: a.rel}))})""")
        page.screenshot(path=str(out / "peek-python.png"))
        ctx.close()

        # ---------------------------------------------------------------- the never-seen-red bug tests on the real tree
        ctx, page = context()
        page.goto(f"{base}#/track/{track}?tab=spec")
        ready(page)
        page.click('[data-testid="vt-spec-view"][data-view="feature"]')
        page.wait_for_timeout(300)
        node = page.locator('[data-testid="vt-spec-row"][data-node="feature:VT-012"]').first
        node.locator('[data-testid="vt-spec-fold"]').click()
        page.wait_for_timeout(500)
        node.scroll_into_view_if_needed()
        box = page.locator('[data-testid="vt-spec-row"][data-node="feature:VT-012"]').first.bounding_box()
        facts["never_red_rows"] = page.locator('[data-testid="vt-spec-never-red"]').count()
        page.screenshot(path=str(out / "never-red.png"), clip={"x": 300, "y": max(0, box["y"] - 40), "width": 980, "height": 200})
        ctx.close()
        facts["page_errors"] = errors
        browser.close()
    (out / "facts.json").write_text(json.dumps(facts, indent=1, default=str))
    print(json.dumps(facts, indent=1, default=str))


if __name__ == "__main__":
    main()
