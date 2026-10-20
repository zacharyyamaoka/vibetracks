"""Measure the panel's acceptance on the real Vibe Tracks track and record its hero clips (docs/peps/0007, "Processes").

    uv run --no-project --with playwright==1.55.0 python docs/report/capture_bottom_panel.py \
        http://127.0.0.1:4492/home/ --out <assets dir> [--variants panel,side,pill]

Headless Chromium against a lane backend of this checkout. Each variant (V1 VS Code panel, V2 Claude side panel, V3
status pill) starts real spec runs from the Spec tab of ``#/track/vibetracks`` and measures, in the page:

  1  Re-run on a node shows the panel within 500 ms with Test results in front, over the main area only;
  2  the Output log grows while the suite runs, and /spec/log's offset answers only the new bytes (V1);
  3  at the end, Test results says the same counts as /spec/run, failing first, and a failing test opens its peek (V1);
  4  Processes shows the run's final state and duration, and a second run newest first (V1);
  5  Stop on a running run ends it cancelled within 5 s, its partial log still readable;
  6  Ctrl+J toggles it; the sash resizes it and the size survives a reload; maximize fills the main area; Esc closes the
     innermost layer first (the peek, then the panel);
  7  the same <vt-panel> node survives a 10 s poll and a trip to another track and back;
  8  at 390 px it is full width with no sideways scroll (V1);
  9  no console errors.

It writes ``facts.json`` (every number), stills (``*.png``) and one video per variant (``video-<variant>.webm``) with
``moments.json`` (seconds into each video where its hero moments start), which build_bottom_panel_report.py cuts.
"""

from __future__ import annotations

import argparse
import json
import shutil
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

CHROME = "/home/bam/.cache/ms-playwright/chromium-1243/chrome-linux64/chrome"
TRACK = "vibetracks"
VIEW = {"width": 1280, "height": 800}
OTHER_TRACK = None   # found at run time: any other track in the sidebar


class Run:
    def __init__(self, base: str, out: Path, variant: str, facts: dict, moments: dict) -> None:
        self.base, self.out, self.variant = base, out, variant
        self.facts = facts.setdefault(variant, {})
        self.moments = moments.setdefault(variant, {})
        self.errors: list[str] = []

    # ------------------------------------------------------------ the browser
    def __enter__(self):
        self.pw = sync_playwright().start()
        self.browser = self.pw.chromium.launch(executable_path=CHROME)
        self.video_dir = self.out / f"_video-{self.variant}"
        shutil.rmtree(self.video_dir, ignore_errors=True)
        self.ctx = self.browser.new_context(viewport=VIEW, color_scheme="dark", record_video_dir=str(self.video_dir),
                                            record_video_size=VIEW)
        self.ctx.add_init_script(f"""(() => {{ if (sessionStorage.getItem('vt-cap')) return; sessionStorage.setItem('vt-cap', '1');
          localStorage.setItem('vt-panel', JSON.stringify({{ variant: '{self.variant}' }}));
          localStorage.setItem('vt-spec-view', JSON.stringify({{ view: 'suite' }})); }})()""")
        self.page = self.ctx.new_page()
        self.t0 = time.monotonic()
        self.page.on("console", lambda m: self.errors.append(m.text) if m.type == "error" else None)
        self.page.on("pageerror", lambda e: self.errors.append(f"pageerror: {e}"))
        return self

    def __exit__(self, *exc) -> None:
        video = self.page.video
        self.page.close()
        self.ctx.close()
        if video:
            shutil.move(video.path(), self.out / f"video-{self.variant}.webm")
        shutil.rmtree(self.video_dir, ignore_errors=True)
        self.browser.close()
        self.pw.stop()

    def mark(self, name: str) -> None:
        self.moments[name] = round(time.monotonic() - self.t0, 2)

    def shot(self, name: str) -> None:
        self.page.screenshot(path=str(self.out / f"{self.variant}-{name}.png"))

    def js(self, script: str, arg=None):
        return self.page.evaluate(script, arg)

    def wait(self, script: str, timeout: float = 30, arg=None):
        return self.page.wait_for_function(script, arg=arg, timeout=timeout * 1000, polling=100)

    # ------------------------------------------------------------ the page
    def open_spec(self) -> None:
        self.page.goto(self.base + f"#/track/{TRACK}?tab=spec")
        self.page.wait_for_selector("[data-testid=vt-spec-tab]", timeout=180000)
        self.page.wait_for_selector("vt-panel", state="attached")

    def idle(self, timeout: float = 600) -> dict:
        self.wait(f"fetch('../spec/run?track={TRACK}').then(r => r.json()).then(j => !j.busy)", timeout)
        return self.js(f"fetch('../spec/run?track={TRACK}').then(r => r.json())")

    def rerun(self, suite: str) -> float:
        """Click Re-run on a suite row of the By suite / file view; ms until the panel shows (or the pill's popover)."""
        row = self.page.locator(f'.vst-row[data-node="suite:{suite}"]')
        row.scroll_into_view_if_needed()
        row.hover()
        button = row.locator("[data-testid=vt-spec-rerun]")
        self.wait("!document.querySelector('[data-testid=vt-spec-tab]') || document.querySelector('[data-testid=vt-spec-tab]').dataset.busy === '0'", 60)
        before = self.js("(VT.panel.state().list[0] || {}).id || null")
        self.js("window.__clicked = performance.now()")
        button.click()
        try:
            self.wait("VT.panel.state().open", 5)
            ms = round(self.js("performance.now() - window.__clicked"))
        except Exception:
            ms = -1
        # the run's own process at the top of the list before anything reads "the newest"
        self.wait("(before) => ((VT.panel.state().list[0] || {}).id || null) !== before", 20, before)
        return ms

    def proc(self) -> dict:
        return self.js("VT.panel.state().list[0] || null")

    def until_running(self, timeout: float = 60) -> dict:
        self.wait("(VT.panel.state().list[0] || {}).state === 'running' && ((VT.panel.state().list[0] || {}).progress || {}).suite", timeout)
        return self.proc()

    def until_final(self, timeout: float = 600) -> dict:
        self.wait("['passed','failed','cancelled'].includes((VT.panel.state().list[0] || {}).state)", timeout)
        return self.proc()

    def rects(self) -> dict:
        return self.js("""(() => { const r = (el) => { if (!el) return null; const b = el.getBoundingClientRect();
            return { left: Math.round(b.left), top: Math.round(b.top), right: Math.round(b.right), bottom: Math.round(b.bottom), width: Math.round(b.width), height: Math.round(b.height) }; };
          return { panel: r(document.querySelector('vt-panel')), box: r(document.querySelector('vt-panel .vpn-box')), pill: r(document.querySelector('vt-panel .vpn-pill')),
            main: r(document.querySelector('#vt-home > main')), side: r(document.querySelector('[data-testid=vt-home-sidebar]')),
            peek: (document.querySelector('vt-peek') && !document.querySelector('vt-peek').hidden) ? r(document.querySelector('vt-peek')) : null,
            proto: r(document.querySelector('.vt-variant')), vw: innerWidth, vh: innerHeight,
            scrollW: document.scrollingElement.scrollWidth }; })()""")

    def stop_check(self, suite: str = "python") -> dict:
        """5: start a run, Stop it from the panel, time until it says cancelled; its log stays readable."""
        self.idle()
        self.rerun(suite)
        p = self.until_running(90)
        time.sleep(2.5)
        if self.variant == "side":
            self.page.locator("[data-testid=vt-panel-stop]").first.wait_for(timeout=10000)
        else:
            self.js("VT.panel.open({ tab: 'processes' })")
        self.mark("stop")
        self.shot("stopping-before")
        t = time.monotonic()
        self.page.locator("[data-testid=vt-panel-stop]").first.click()
        time.sleep(0.4)
        self.shot("stopping")
        final = self.until_final(30)
        took = round(time.monotonic() - t, 2)
        time.sleep(1.2)
        self.shot("stopped")
        log = self.js("(p) => fetch('../' + p.log_url).then(r => r.text())", final)
        return {"process": p["id"], "state": final["state"], "seconds": took, "within_5s": took <= 5 and final["state"] == "cancelled",
                "log_bytes": len(log), "log_says_cancelled": "CANCELLED" in log, "no_row": not final.get("run_ids")}

    def ctrl_j(self) -> dict:
        before = self.js("VT.panel.state().open")
        self.page.keyboard.press("Control+j")
        time.sleep(0.25)
        mid = self.js("VT.panel.state().open")
        self.page.keyboard.press("Control+j")
        time.sleep(0.25)
        after = self.js("VT.panel.state().open")
        return {"before": before, "after_one": mid, "after_two": after, "ok": mid != before and after == before}

    def show_a_test(self) -> None:
        """Test results of the newest run that has tests (a failing one first), a test row visible."""
        self.js("(() => { const l = VT.panel.state().list; const p = l.find(x => x.state === 'failed' && (x.run_ids || []).length)"
                " || l.find(x => (x.run_ids || []).length); if (p) VT.panel.select(p.id); VT.panel.open({ tab: 'results' }); })()")
        self.wait("document.querySelector('[data-testid=vt-panel-suite]')", 20)
        if not self.js("!!document.querySelector('[data-testid=vt-panel-test]')"):
            self.page.locator(".vpn-srow.sub .vpn-tw").first.click()
        self.wait("document.querySelector('[data-testid=vt-panel-test]')", 10)

    def esc_order(self) -> dict:
        """Open a test's peek from the panel, then Esc twice: the peek closes first, then the panel."""
        self.show_a_test()
        self.page.locator("[data-testid=vt-panel-test]").first.click()
        self.wait("document.documentElement.classList.contains('vtp-open')", 10)
        first = {"peek": True, "panel": self.js("VT.panel.state().open")}
        self.page.keyboard.press("Escape")
        self.wait("!document.documentElement.classList.contains('vtp-open')", 10)
        second = {"peek": False, "panel": self.js("VT.panel.state().open")}
        self.page.keyboard.press("Escape")
        time.sleep(0.3)
        third = {"panel": self.js("VT.panel.state().open")}
        return {"opened": first, "after_esc_1": second, "after_esc_2": third,
                "ok": first["panel"] and second["panel"] and not third["panel"]}

    def keepalive(self) -> dict:
        """7: the same node across a 10 s poll and across a navigation to another track and back."""
        self.js("VT.panel.open({ tab: 'results' }); window.__vpn = document.querySelector('vt-panel');")
        start = self.js("VT.fetchedAt")
        self.wait(f"VT.fetchedAt > {start}", 25)
        same_poll = self.js("document.querySelector('vt-panel') === window.__vpn && VT.panel.state().open")
        other = self.js("(() => { const ids = [...document.querySelectorAll('a[href^=\"#/track/\"]')].map(a => a.getAttribute('href').split('?')[0].split('/')[2]); return ids.find(id => id && id !== 'vibetracks') || null; })()")
        self.page.evaluate("(id) => { location.hash = '#/track/' + id; }", other)
        self.wait(f"VT.route.id === {json.dumps(other)} && document.querySelector('#vt-home main')", 20)
        time.sleep(0.6)
        on_other = self.js("document.querySelector('vt-panel') === window.__vpn && VT.panel.state().open")
        self.page.go_back()
        self.wait(f"VT.route.id === '{TRACK}'", 20)
        time.sleep(0.6)
        back = self.js("document.querySelector('vt-panel') === window.__vpn && VT.panel.state().open")
        return {"same_node_after_poll": same_poll, "other_track": other, "same_node_on_other_track": on_other,
                "same_node_back": back, "ok": bool(same_poll and on_other and back)}


def sash(run: Run) -> dict:
    """6: drag the sash with the mouse; the size changes and survives a reload."""
    v = run.variant
    run.js("VT.panel.setMax(false); VT.panel.open({ tab: 'results' })")
    time.sleep(0.3)
    box = run.page.locator("[data-testid=vt-panel-sash]").bounding_box()
    before = run.js("VT.panel.state()")
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    run.page.mouse.move(x, y)
    run.page.mouse.down()
    if v == "side":
        run.page.mouse.move(x - 60, y, steps=6)
    else:
        run.page.mouse.move(x, y - 110, steps=6)
    run.page.mouse.up()
    after = run.js("VT.panel.state()")
    run.page.reload()
    run.page.wait_for_selector("[data-testid=vt-spec-tab]", timeout=180000)
    time.sleep(0.5)
    reloaded = run.js("VT.panel.state()")
    key = "w" if v == "side" else "h"
    rect = run.rects()["panel"]
    return {"before": before[key], "after_drag": after[key], "after_reload": reloaded[key],
            "rect_after_reload": rect["width"] if v == "side" else rect["height"],
            "ok": after[key] != before[key] and reloaded[key] == after[key]
            and abs((rect["width"] if v == "side" else rect["height"]) - after[key]) <= 1}


def maximize(run: Run) -> dict:
    run.js("VT.panel.open({ tab: 'results' })")
    run.page.locator("[data-testid=vt-panel-max]").click()
    time.sleep(0.3)
    r = run.rects()
    run.shot("maximized")
    run.page.locator("[data-testid=vt-panel-max]").click()
    p, m = r["panel"], r["main"]
    return {"panel": p, "main": m, "ok": abs(p["left"] - m["left"]) <= 1 and p["right"] == r["vw"] and p["top"] == 0 and p["bottom"] == r["vh"]}


# ------------------------------------------------------------------------------------------------ the variants

def v1(base: str, out: Path, facts: dict, moments: dict) -> None:
    with Run(base, out, "panel", facts, moments) as run:
        f = run.facts
        run.open_spec()
        run.idle()
        run.shot("closed")
        # 1: Re-run on the Python suite (it has real failing tests)
        run.mark("rerun")
        f["a1_ms"] = run.rerun("python")
        r = run.rects()
        f["a1_tab"] = run.js("VT.panel.state().tab")
        f["a1_rect"] = r
        f["a1_ok"] = (0 <= f["a1_ms"] <= 500 and f["a1_tab"] == "results" and abs(r["panel"]["left"] - r["main"]["left"]) <= 1
                      and r["panel"]["right"] == r["vw"] and r["panel"]["left"] >= r["side"]["right"])
        time.sleep(0.4)
        run.shot("opened")
        # 2: Output grows while it runs; the offset route answers only new bytes
        p = run.until_running(90)
        run.mark("output")
        run.page.locator("[data-testid=vt-panel-tab-output]").click()
        run.wait("document.querySelector('[data-testid=vt-panel-log]').textContent.length > 0", 20)
        a = run.js("document.querySelector('[data-testid=vt-panel-log]').textContent.length")
        time.sleep(1.3)
        b = run.js("document.querySelector('[data-testid=vt-panel-log]').textContent.length")
        time.sleep(1.2)
        c = run.js("document.querySelector('[data-testid=vt-panel-log]').textContent.length")
        run.shot("output")
        off = run.js("""async (p) => { const h = await fetch('../' + p.log_url); const all = await h.arrayBuffer(); const size = Number(h.headers.get('X-Log-Size'));
            await new Promise((r) => setTimeout(r, 1500));
            const n = await fetch('../' + p.log_url + '&offset=' + size); const rest = await n.arrayBuffer();
            const whole = await (await fetch('../' + p.log_url)).arrayBuffer();
            // the log keeps growing while this runs, so the later whole read may hold more: the new bytes are its next stretch
            const tail = new Uint8Array(whole).slice(size, size + rest.byteLength), got = new Uint8Array(rest);
            const same = whole.byteLength >= size + rest.byteLength && tail.length === got.length && tail.every((x, i) => x === got[i]);
            return { first: all.byteLength, size, start: Number(n.headers.get('X-Log-Start')), new_bytes: rest.byteLength, whole: whole.byteLength, only_new: same }; }""", p)
        f["a2"] = {"log_chars": [a, b, c], "grows": b > a or c > b, "offset": off,
                   "ok": (b > a or c > b) and off["start"] == off["size"] and off["only_new"]}
        # 3: the end: the same counts as /spec/run, failing first, a failing test opens its peek
        final = run.until_final(600)
        run.mark("results")
        run.page.locator("[data-testid=vt-panel-tab-results]").click()
        run.wait("document.querySelector('[data-testid=vt-panel-counts]')", 30)
        time.sleep(0.6)
        status = run.idle()
        shown = run.js("document.querySelector('[data-testid=vt-panel-counts]').textContent")
        order = run.js("[...document.querySelectorAll('[data-testid=vt-panel-test]')].map(b => b.dataset.status)")
        run.shot("results")
        counts = (status.get("last") or {}).get("counts") or {}
        want = f"{counts.get('passed', 0)} passed · {counts.get('failed', 0)} failed"
        first_pass = order.index("pass") if "pass" in order else len(order)
        run.mark("peek")
        run.page.locator("[data-testid=vt-panel-test][data-status=fail]").first.click()
        run.wait("document.documentElement.classList.contains('vtp-open') && document.querySelector('[data-testid=vt-spec-peek-check]')", 20)
        time.sleep(0.8)
        peek_state = run.js("document.querySelector('[data-testid=vt-spec-peek-state]').textContent")
        run.shot("peek")
        f["a3"] = {"panel_counts": shown, "spec_run_counts": counts, "order_head": order[:8],
                   "failing_first": all(s in ("fail", "error") for s in order[:counts.get("failed", 0)]) and all(s != "fail" for s in order[first_pass:]),
                   "peek_state": peek_state, "final_state": final["state"],
                   "ok": shown.startswith(want) and peek_state == "Fail"}
        run.page.keyboard.press("Escape")
        run.wait("!document.documentElement.classList.contains('vtp-open')", 10)
        # 4: Processes: the final state and duration; a second run is listed first
        run.mark("processes")
        run.page.locator("[data-testid=vt-panel-tab-processes]").click()
        time.sleep(0.8)
        row = run.js("(() => { const r = document.querySelector('[data-testid=vt-panel-proc]'); return { state: r.dataset.state, time: r.querySelector('[data-testid=vt-panel-proc-time]').textContent }; })()")
        run.shot("processes")
        run.idle()
        run.rerun("clank")
        second = run.until_final(300)
        run.js("VT.panel.open({ tab: 'processes' })")
        time.sleep(1.2)
        ids = run.js("[...document.querySelectorAll('[data-testid=vt-panel-proc]')].map(r => r.dataset.id)")
        f["a4"] = {"first_row": row, "first_run": final["id"], "second_run": second["id"], "rows_now": ids[:3],
                   "ok": row["state"] == final["state"] and bool(row["time"]) and ids[:2] == [second["id"], final["id"]]}
        run.shot("processes-two")
        # 5: Stop
        f["a5"] = run.stop_check("python")
        # 6: Ctrl+J, the sash, maximize, Esc order
        run.js("VT.panel.close()")
        f["a6_ctrlj"] = run.ctrl_j()
        f["a6_sash"] = sash(run)
        f["a6_max"] = maximize(run)
        f["a6_esc"] = run.esc_order()
        # 7: keep-alive
        f["a7"] = run.keepalive()
        # 8: 390 px
        run.js("VT.panel.open({ tab: 'processes' })")
        run.page.set_viewport_size({"width": 390, "height": 844})
        time.sleep(0.8)
        r = run.rects()
        run.shot("phone")
        f["a8"] = {"panel": r["panel"], "vw": r["vw"], "scrollW": r["scrollW"],
                   "ok": r["panel"]["left"] == 0 and r["panel"]["width"] == r["vw"] and r["scrollW"] <= r["vw"]}
        run.page.set_viewport_size(VIEW)
        f["a9_errors"] = list(run.errors)
        f["a9_ok"] = not run.errors


def v2(base: str, out: Path, facts: dict, moments: dict) -> None:
    with Run(base, out, "side", facts, moments) as run:
        f = run.facts
        run.open_spec()
        run.idle()
        run.mark("rerun")
        f["a1_ms"] = run.rerun("clank")
        r = run.rects()
        f["a1_tab"] = run.js("VT.panel.state().tab")
        f["a1_rect"] = r
        f["a1_ok"] = (0 <= f["a1_ms"] <= 500 and f["a1_tab"] == "results" and r["panel"]["right"] == r["vw"]
                      and r["panel"]["left"] >= r["main"]["left"] and r["panel"]["top"] == 0 and r["panel"]["bottom"] == r["vh"])
        time.sleep(0.5)
        run.shot("opened")
        run.until_final(300)
        time.sleep(1)
        run.mark("results")
        run.shot("results")
        # the side peek opens on top and covers the panel completely: never a half-readable overlap
        run.show_a_test()
        time.sleep(0.4)
        run.page.locator("[data-testid=vt-panel-test]").first.click()
        run.wait("document.documentElement.classList.contains('vtp-open')", 10)
        time.sleep(0.6)
        r = run.rects()
        run.mark("peek")
        run.shot("peek")
        p, k = r["panel"], r["peek"]
        f["peek_over_panel"] = {"panel": p, "peek": k, "z_peek_above": run.js("Number(getComputedStyle(document.querySelector('vt-peek')).zIndex) > Number(getComputedStyle(document.querySelector('vt-panel')).zIndex)"),
                                "covers": bool(k) and k["left"] <= p["left"] and k["right"] >= p["right"] and k["top"] <= p["top"] and k["bottom"] >= p["bottom"]}
        run.page.keyboard.press("Escape")
        run.wait("!document.documentElement.classList.contains('vtp-open')", 10)
        f["a5"] = run.stop_check("python")
        run.js("VT.panel.close()")
        f["a6_ctrlj"] = run.ctrl_j()
        f["a6_sash"] = sash(run)
        f["a6_max"] = maximize(run)
        f["a6_esc"] = run.esc_order()
        f["a7"] = run.keepalive()
        run.js("VT.panel.open({ tab: 'output' })")
        run.page.set_viewport_size({"width": 390, "height": 844})
        time.sleep(0.8)
        r = run.rects()
        run.shot("phone")
        f["phone"] = {"panel": r["panel"], "vw": r["vw"], "scrollW": r["scrollW"], "ok": r["panel"]["width"] == r["vw"] and r["scrollW"] <= r["vw"]}
        run.page.set_viewport_size(VIEW)
        f["a9_errors"] = list(run.errors)
        f["a9_ok"] = not run.errors


def v3(base: str, out: Path, facts: dict, moments: dict) -> None:
    with Run(base, out, "pill", facts, moments) as run:
        f = run.facts
        run.open_spec()
        run.idle()
        run.shot("closed")
        # 1: never opened before: a run start shows on the pill and does not open the popover
        run.js("window.__clicked = performance.now()")
        run.mark("rerun-quiet")
        f["a1_quiet_ms"] = run.rerun("clank")
        time.sleep(1.5)
        f["a1_quiet"] = {"open": run.js("VT.panel.state().open"), "pill": run.js("document.querySelector('[data-testid=vt-panel-pill]').textContent")}
        run.shot("pill-running")
        run.until_final(300)
        # open it once by hand: from now on a run start opens it
        run.page.locator("[data-testid=vt-panel-pill]").click()
        time.sleep(0.4)
        run.shot("popover")
        run.page.locator("[data-testid=vt-panel-pill]").click()
        run.idle()
        run.mark("rerun")
        f["a1_ms"] = run.rerun("clank")
        r = run.rects()
        f["a1_rect"] = r
        f["a1_tab"] = run.js("VT.panel.state().tab")
        f["a1_ok"] = (f["a1_quiet"]["open"] is False and 0 <= f["a1_ms"] <= 500 and f["a1_tab"] == "results"
                      and r["pill"]["left"] >= r["main"]["left"] and r["box"]["left"] >= r["main"]["left"])
        time.sleep(0.6)
        run.shot("opened")
        run.until_final(300)
        f["a5"] = run.stop_check("python")
        run.js("VT.panel.close()")
        f["a6_ctrlj"] = run.ctrl_j()
        f["a6_esc"] = run.esc_order()
        f["a7"] = run.keepalive()
        run.js("VT.panel.open({ tab: 'results' })")
        run.page.set_viewport_size({"width": 390, "height": 844})
        time.sleep(0.8)
        r = run.rects()
        run.shot("phone")
        f["phone"] = {"box": r["box"], "vw": r["vw"], "scrollW": r["scrollW"], "ok": r["box"]["right"] <= r["vw"] and r["scrollW"] <= r["vw"]}
        run.page.set_viewport_size(VIEW)
        f["a9_errors"] = list(run.errors)
        f["a9_ok"] = not run.errors


def chips(base: str, out: Path, facts: dict, moments: dict) -> None:
    """The Prototype drop-down and the Stable/Preview chip, each dock open, at 1280 and 390: the real chip bundle over a
    mocked status, mounted the way tests/browser/home_sidebar_notion.py mounts it (its helpers, imported)."""
    import importlib.util  # noqa: PLC0415
    spec = importlib.util.spec_from_file_location("vt_sidebar_harness", Path(__file__).resolve().parents[2] / "tests/browser/home_sidebar_notion.py")
    harness = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(harness)
    rows = facts.setdefault("chip", {})
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=CHROME)
        for variant in ("panel", "side", "pill"):
            for width, height in ((1280, 800), (390, 844)):
                ctx = browser.new_context(viewport={"width": width, "height": height}, color_scheme="dark")
                mounted = harness.with_chip(ctx)
                ctx.add_init_script(f"localStorage.setItem('vt-panel', JSON.stringify({{ variant: '{variant}', open: true, tab: 'processes' }}))")
                page = ctx.new_page()
                page.goto(base + f"#/track/{TRACK}?tab=spec")
                page.wait_for_selector("[data-testid=vt-spec-tab]", timeout=180000)
                page.wait_for_function("window.__spsChip && window.__spsChip.host", timeout=20000) if mounted else None
                time.sleep(1.0)
                r = page.evaluate("""() => { const box = (e) => { if (!e) return null; const b = e.getBoundingClientRect(); return b.width && b.height ? {l: Math.round(b.left), t: Math.round(b.top), r: Math.round(b.right), b: Math.round(b.bottom)} : null; };
                    const host = window.__spsChip && window.__spsChip.host; let chip = null;
                    if (host) { const all = [host, ...(host.shadowRoot ? host.shadowRoot.querySelectorAll('*') : [])].map((e) => e.getBoundingClientRect()).filter((b) => b.width && b.height);
                      if (all.length) chip = {l: Math.round(Math.min(...all.map((b) => b.left))), t: Math.round(Math.min(...all.map((b) => b.top))), r: Math.round(Math.max(...all.map((b) => b.right))), b: Math.round(Math.max(...all.map((b) => b.bottom)))}; }
                    const panel = box(document.querySelector('vt-panel[data-open="1"] .vpn-box')) || box(document.querySelector('vt-panel .vpn-box'));
                    return {proto: box(document.querySelector('.vt-variant')), chip, panel, pill: box(document.querySelector('vt-panel .vpn-pill')), vw: innerWidth, vh: innerHeight}; }""")
                apart = lambda a, b: bool(a and b) and (a["r"] <= b["l"] or b["r"] <= a["l"] or a["b"] <= b["t"] or b["b"] <= a["t"])  # noqa: E731
                inside = bool(r["proto"]) and r["proto"]["l"] >= 0 and r["proto"]["r"] <= r["vw"] and r["proto"]["t"] >= 0 and r["proto"]["b"] <= r["vh"]
                rows[f"{variant}@{width}"] = {**r, "chip_mounted": mounted, "proto_clear_of_chip": apart(r["proto"], r["chip"]),
                                              "proto_clear_of_panel": apart(r["proto"], r["panel"]), "proto_inside": inside,
                                              "chip_clear_of_panel": apart(r["chip"], r["panel"]),
                                              "pill_clear_of_proto": apart(r["pill"], r["proto"]) if r["pill"] else None}
                page.screenshot(path=str(out / f"chip-{variant}-{width}.png"))
                ctx.close()
        browser.close()
    facts["chip_ok"] = all(v["proto_clear_of_chip"] and v["proto_inside"] for v in rows.values())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("url")
    parser.add_argument("--out", required=True)
    parser.add_argument("--variants", default="panel,side,pill")
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    facts_path, moments_path = out / "facts.json", out / "moments.json"
    facts = json.loads(facts_path.read_text()) if facts_path.exists() else {}
    moments = json.loads(moments_path.read_text()) if moments_path.exists() else {}
    for variant in args.variants.split(","):
        try:
            {"panel": v1, "side": v2, "pill": v3, "chip": chips}[variant](args.url, out, facts, moments)
        finally:
            facts_path.write_text(json.dumps(facts, indent=1, ensure_ascii=False))
            moments_path.write_text(json.dumps(moments, indent=1))
        if variant == "chip":
            print("chip", facts.get("chip_ok"), flush=True)
        else:
            print(variant, json.dumps({k: v for k, v in facts[variant].items() if k.endswith("ok") or k in ("a1_ms",)}), flush=True)


if __name__ == "__main__":
    main()
