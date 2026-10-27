"""The report kit (report_templates/): every example builds into one self-contained page whose first <head> element is
a valid report-meta/1 header, nothing in it loads from the network, and a payload missing a field fails naming it.

WHY a skip for the examples' media: the three examples are real reports rebuilt from the main checkout's
reports/media (excluded from git), so a clone without them skips those builds; the fixture payload below carries its
own one-pixel image and runs everywhere.
"""

from __future__ import annotations

import base64
import copy
import json
import re
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "report_templates"))
import build as kit  # noqa: E402

EXAMPLES = sorted((REPO / "report_templates" / "examples").glob("*.json"))
PIXEL = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=")


class _Page(HTMLParser):
    """The elements of <head> in order, the report-meta script's text, and every src/href."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.head: list[tuple[str, dict]] = []
        self.in_head = self.in_meta = False
        self.meta_text = ""
        self.urls: list[tuple[str, str]] = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "head":
            self.in_head = True
        elif self.in_head:
            self.head.append((tag, attrs))
        if tag == "script" and attrs.get("id") == "report-meta":
            self.in_meta = True
        for key in ("src", "href"):
            if attrs.get(key):
                self.urls.append((key, attrs[key]))

    def handle_endtag(self, tag):
        if tag == "head":
            self.in_head = False
        if tag == "script":
            self.in_meta = False

    def handle_data(self, data):
        if self.in_meta:
            self.meta_text += data


def _fixture(tmp: Path) -> dict:
    (tmp / "still.png").write_bytes(PIXEL)
    return {
        "meta": {"type": "handoff", "title": "Fixture", "verdict": "It works.", "created": "2026-10-27T12:00:00Z", "repo": "vibetracks",
                 "where": "not merged", "branch": "claude/x", "author": {"agent": "claude-code", "model": "claude-opus-5-5"},
                 "run": [{"label": "Demo", "kind": "server", "cmd": "python3 -m http.server 4399", "url": "http://127.0.0.1:4399/"}],
                 "asks": [{"q": "Merge?", "recommendation": "Yes", "default": "It waits."}],
                 "links": {"decisions": ["vibetracks:0014"], "reports": [], "commits": ["abc1234 a commit"]}},
        "sections": [
            {"part": "hero", "image": "still.png", "caption": "hero"},
            {"part": "proof", "blocks": [{"kind": "output", "text": "1 passed", "status": "pass"}]},
            {"part": "surface", "done": ["built"], "left": [], "not_done": []},
        ],
    }


class ReportTemplatesTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _check_page(self, out: Path, payload: dict) -> None:
        text = out.read_text(encoding="utf-8-sig")
        page = _Page()
        page.feed(text)
        page.close()
        self.assertTrue(page.head, "the page has a <head>")
        self.assertEqual((page.head[0][0], page.head[0][1].get("charset")), ("meta", "utf-8"), "<meta charset> leads <head>")
        tag, attrs = page.head[1]
        self.assertEqual((tag, attrs.get("type"), attrs.get("id")), ("script", "application/json", "report-meta"),
                         "report-meta follows <meta charset>")
        meta = json.loads(page.meta_text)
        self.assertEqual(meta["schema"], "report-meta/1")
        for key in kit.REQUIRED_META:
            self.assertTrue(meta.get(key), f"report-meta.{key}")
        self.assertEqual({k: v for k, v in meta.items() if k != "schema"}, payload["meta"], "the header is the payload's meta")
        run_urls = {r.get("url") for r in meta.get("run", [])}
        external = [(k, u) for k, u in page.urls if u.startswith("http") and u not in run_urls]
        self.assertEqual(external, [], "nothing but run[].url links out")
        self.assertNotRegex(text, r"<link[^>]+stylesheet|<script[^>]+src=", "styles and scripts are inlined")

    def test_examples_build(self):
        self.assertEqual({p.stem for p in EXAMPLES}, {"handoff", "memo", "ledger"})
        for path in EXAMPLES:
            with self.subTest(example=path.stem):
                payload = json.loads(path.read_text(encoding="utf-8"))
                media = re.findall(r'"(/home/[^"]+\.(?:jpg|png|mp4|gif))"', path.read_text(encoding="utf-8"))
                if any(not Path(m).exists() for m in media):
                    self.skipTest(f"{path.stem}: its media are not on this machine")
                out = kit.build(path, self.tmp / f"{path.stem}.html")
                self._check_page(out, payload)
                if payload["meta"]["type"] == "handoff":
                    self.assertTrue((self.tmp / "handoff-hero.gif").exists(), "the GIF fallback is a sibling file")
                    self.assertIn('data:video/mp4;base64,', out.read_text(encoding="utf-8-sig"))

    def test_fixture_builds_with_its_parts_in_skeleton_order(self):
        payload = _fixture(self.tmp)
        payload["sections"].reverse()  # the skeleton orders the parts, not the payload
        out = kit.write(payload, self.tmp / "fixture.html", self.tmp)
        self._check_page(out, payload)
        text = out.read_text(encoding="utf-8-sig")
        raw = out.read_bytes()
        self.assertTrue(raw.startswith(b"<!doctype html>"), "no BOM")
        self.assertLess(raw.index(b'<meta charset="utf-8">'), 1024, "the charset is inside the browser's prescan")
        self.assertLess(text.index('class="verdict"'), text.index('class="hero"'))
        self.assertLess(text.index('class="hero"'), text.index('class="runbar"'))
        self.assertLess(text.index('id="proof"'), text.index('class="surface"'))
        self.assertIn('class="probe" data-url="http://127.0.0.1:4399/"', text)
        self.assertIn('data-copy="python3 -m http.server 4399"', text)

    def test_missing_field_is_a_clear_error(self):
        cases = [
            (lambda p: p["meta"].pop("verdict"), "meta.verdict is missing"),
            (lambda p: p["meta"]["author"].pop("model"), "meta.author.model is missing"),
            (lambda p: p["meta"]["run"][0].pop("url"), "meta.run[0].url is missing"),
            (lambda p: p["meta"]["asks"][0].pop("default"), "meta.asks[0].default is missing"),
            (lambda p: p["sections"].pop(1), "part 'proof' is missing"),
            (lambda p: p["sections"][1]["blocks"][0].pop("text"), "sections[1] (proof).blocks[0].text is missing"),
            (lambda p: p["sections"][0].update(image="gone.png"), "media not found"),
            (lambda p: p["meta"].update(type="compare"), "Proposal-report session"),
            (lambda p: p["sections"][1]["blocks"].append({"kind": "html", "html": '<img src="https://example.com/x.png">'}), "external URL"),
        ]
        for mutate, message in cases:
            with self.subTest(message=message):
                payload = copy.deepcopy(_fixture(self.tmp))
                mutate(payload)
                with self.assertRaises(kit.PayloadError) as caught:
                    kit.render(payload, self.tmp / "x.html", self.tmp)
                self.assertIn(message, str(caught.exception))

    def test_command_line_reports_the_missing_field(self):
        payload = _fixture(self.tmp)
        del payload["meta"]["title"]
        path = self.tmp / "bad.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        import subprocess
        run = subprocess.run([sys.executable, str(REPO / "report_templates" / "build.py"), str(path), str(self.tmp / "bad.html")],
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 1)
        self.assertIn("meta.title is missing", run.stderr)
        self.assertFalse((self.tmp / "bad.html").exists())


if __name__ == "__main__":
    unittest.main()
