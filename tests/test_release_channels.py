"""``vt serve`` under the release-channels runtime (vibetracks/views/release_channels.py; CLAUDE.md, "Release
channels"), over a real vt serve and a stand-in ``sps.py`` that echoes what it was asked.

What must hold:
- run by hand, nothing exists: the page carries no chip and ``/__sps`` is a 404;
- as Preview or a lane, the three duties of a non-Vite Preview server (stable_preview_switcher CONTRACT §10.7): the
  chip tag once before ``</head>``, the runtime's own ``chip.js``, and ``/__sps/*`` handed to ``sps api`` with its body
  and only Origin, Content-Type and Host, behind vt serve's own loopback Host check;
- as Stable, vt serve adds nothing to the page (the runtime's Stable server does), and only there a page write may come
  from the loopback origin ``VT_SERVE_PAGE_ORIGINS`` names, still with this launch's token;
- a process that merely inherited the runtime's variables (a suite or a server a re-run started) is left as if run by
  hand: each duty needs this server to listen on ``SPS_PORT``.

The real runtime end to end is the scratch-clone proof (CLAUDE.md); this pins vt serve's side of it.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_vt_serve import Server  # noqa: E402 - a sibling test module (as tests/test_state_polish.py does)
from vibetracks.views import release_channels  # noqa: E402
from vibetracks.views.serve import MAX_BODY, TOKEN_HEADER  # noqa: E402

ECHO_RUNTIME = r'''
import json, os, sys
print("a log line the runtime printed first")
print(json.dumps({"status": 202, "body": {"argv": sys.argv[1:], "stdin": sys.stdin.read(),
                                          "headers": json.loads(os.environ.get("SPS_API_HEADERS", "{}"))}}))
'''
CHIP = b"export const chip = 1\n"
ANSWER = {"track": "t-needs", "need": "n-blocking", "choice": "recommended"}


class ChannelCase(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        # WHY a clean environment: a suite started from the Preview page inherits the runtime's own variables
        clean = {k: v for k, v in os.environ.items() if not k.startswith("SPS_") and k != release_channels.ORIGINS_ENV}
        patcher = mock.patch.dict(os.environ, clean, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.script = self.root / "runtime" / "sps.py"
        assets = self.script.parent / "stable_preview_switcher" / "assets"
        assets.mkdir(parents=True)
        self.script.write_text(ECHO_RUNTIME, encoding="utf-8")
        (assets / "chip.js").write_bytes(CHIP)
        (self.root / "srv").mkdir()
        self.server = Server(self.root / "srv")
        self.addCleanup(self.server.close)

    def under_runtime(self, channel: str = "preview", port: int | None = None, **env: str) -> None:
        os.environ.update({"SPS_CHANNEL": channel, "SPS_RUNTIME": str(self.script), "SPS_CHECKOUT": str(self.root),
                           "SPS_PORT": str(self.server.port if port is None else port), **env})

    def get(self, path: str, headers: dict | None = None, method: str = "GET") -> tuple[int, dict, bytes]:
        return self.server.request(method, path, headers=headers)

    def post(self, path: str, body: bytes, headers: dict | None = None) -> tuple[int, dict, bytes]:
        return self.server.request("POST", path, body, {"Content-Type": "application/json", **(headers or {})})


class ByHandTest(ChannelCase):
    def test_without_the_runtime_there_is_no_chip_and_no_sps(self) -> None:
        status, _, page = self.get("/")
        self.assertEqual(status, 200)
        self.assertNotIn(b"data-sps-chip", page)
        self.assertIn(f'<meta name="vt-token" content="{self.server.served.token}">'.encode(), page)
        for path in ("/__sps/status", "/__sps/chip.js", "/__sps"):
            self.assertEqual(self.get(path)[0], 404, path)
        self.assertEqual(self.post("/__sps/promote", b"{}")[0], 404)

    def test_stable_is_the_runtimes_own_server_so_this_one_adds_nothing(self) -> None:
        self.under_runtime("stable")
        self.assertNotIn(b"data-sps-chip", self.get("/")[2])
        self.assertEqual(self.get("/__sps/status")[0], 404)
        self.assertEqual(self.get("/__sps/chip.js")[0], 404)

    def test_a_process_that_only_inherited_the_runtime_is_left_as_run_by_hand(self) -> None:
        # a suite or a lane vt serve started from the Preview page: Preview's variables, its own port
        self.under_runtime("preview", port=self.server.port + 1)
        self.assertNotIn(b"data-sps-chip", self.get("/")[2])
        self.assertEqual(self.get("/__sps/status")[0], 404)
        self.under_runtime("stable", port=self.server.port + 1,
                           VT_SERVE_PAGE_ORIGINS="http://127.0.0.1:4394 http://localhost:4394")
        status, body = self.server.act("answer", ANSWER, origin="http://127.0.0.1:4394")
        self.assertEqual(status, 403, body)
        self.assertEqual(self.server.spooled(), [])

    def test_a_runtime_that_is_not_a_file_is_not_the_runtime(self) -> None:
        self.under_runtime("preview", SPS_RUNTIME=str(self.root / "missing" / "sps.py"))
        self.assertNotIn(b"data-sps-chip", self.get("/")[2])
        self.assertEqual(self.get("/__sps/status")[0], 404)


class PreviewTest(ChannelCase):
    def test_preview_tags_the_page_once_before_its_head_ends(self) -> None:
        self.under_runtime("preview", SPS_CHIP_POSITION="top-left", SPS_CHIP_AVOID='[".bar[x=\'1\']"]')
        status, _, page = self.get("/")
        tag = (b'<script type="module" src="/__sps/chip.js" data-sps-chip data-position="top-left"'
               b' data-avoid="[&quot;.bar[x=&#39;1&#39;]&quot;]"></script>')
        self.assertEqual(status, 200)
        self.assertEqual(page.count(b"data-sps-chip"), 1)
        self.assertIn(tag + b"</head>", page)
        self.assertIn(f'<meta name="vt-token" content="{self.server.served.token}">'.encode(), page,
                      "the token stays in the page")
        self.assertNotIn(b"data-sps-chip", self.get("/static/core.js")[2], "only the page")
        self.assertNotIn(b"data-sps-chip", self.get("/bundle.json")[2])
        self.under_runtime("dev", SPS_CHIP_POSITION="nowhere", SPS_CHIP_AVOID="not json")
        self.assertIn(b'data-position="bottom-right"></script></head>', self.get("/index.html")[2])

    def test_the_chip_bundle_is_the_runtimes_own(self) -> None:
        self.under_runtime()
        status, headers, body = self.get("/__sps/chip.js")
        self.assertEqual((status, headers["content-type"], body), (200, "text/javascript", CHIP))
        self.assertEqual(headers["cache-control"], "no-cache")
        status, headers, body = self.get("/__sps/chip.js", method="HEAD")
        self.assertEqual((status, headers["content-length"], body), (200, str(len(CHIP)), b""))

    def test_sps_requests_go_to_the_runtimes_api_with_their_body_and_only_three_headers(self) -> None:
        self.under_runtime("dev")
        port = self.server.port
        origin = f"http://127.0.0.1:{port}"
        status, headers, body = self.post("/__sps/promote?x=1", b'{"go": true}',
                                          {"Origin": origin, "Cookie": "never-forwarded",
                                           TOKEN_HEADER: self.server.served.token})
        answer = json.loads(body)
        self.assertEqual(status, 202, answer)
        self.assertEqual(answer["argv"], ["api", "POST", "/__sps/promote?x=1", "--channel", "dev", "--checkout",
                                          str(self.root), "--header", f"Origin={origin}",
                                          "--header", "Content-Type=application/json",
                                          "--header", f"Host=127.0.0.1:{port}"])
        self.assertEqual(answer["stdin"], '{"go": true}')
        self.assertEqual(answer["headers"], {"Origin": origin, "Content-Type": "application/json",
                                             "Host": f"127.0.0.1:{port}"}, "never the token or a cookie")
        self.assertNotIn("access-control-allow-origin", headers)
        status, _, body = self.get("/__sps/status")
        self.assertEqual((status, json.loads(body)["argv"][1:3]), (202, ["GET", "/__sps/status"]))
        self.assertEqual(self.server.spooled(), [], "the runtime's API never writes a record")

    def test_vt_serves_own_host_check_comes_first(self) -> None:
        self.under_runtime()
        status, _, body = self.get("/__sps/status", headers={"Host": f"evil.example:{self.server.port}"})
        self.assertEqual(status, 403)
        self.assertIn("loopback", json.loads(body)["error"])
        status, _, _ = self.post("/__sps/promote", b"{}", {"Host": f"evil.example:{self.server.port}"})
        self.assertEqual(status, 403)

    def test_a_body_that_is_chunked_or_too_big_never_reaches_the_runtime(self) -> None:
        self.under_runtime()
        status, _, _ = self.server.request("POST", "/__sps/promote", None,
                                           {"Content-Type": "application/json", "Transfer-Encoding": "chunked"})
        self.assertEqual(status, 411)
        status, _, _ = self.server.request("POST", "/__sps/promote", None,
                                           {"Content-Type": "application/json", "Content-Length": str(MAX_BODY + 1)})
        self.assertEqual(status, 413)

    def test_a_runtime_without_an_answer_is_a_502_with_its_log(self) -> None:
        self.under_runtime()
        self.script.write_text("import sys\nprint('boom', file=sys.stderr)\nraise SystemExit(3)\n", encoding="utf-8")
        status, _, body = self.get("/__sps/status")
        self.assertEqual((status, json.loads(body)), (502, {"error": "sps api exited 3 without an answer",
                                                            "log": ["boom"]}))

    def test_the_page_origins_are_stables_alone(self) -> None:
        self.under_runtime("preview", VT_SERVE_PAGE_ORIGINS="http://127.0.0.1:4394")
        status, body = self.server.act("answer", ANSWER, origin="http://127.0.0.1:4394")
        self.assertEqual(status, 403, body)
        self.assertEqual(self.server.spooled(), [])


class StableTest(ChannelCase):
    """On Stable the page is the runtime's Stable server's (127.0.0.1:4394), which forwards here with Host rewritten
    to this process's port: the page's write carries its own origin and this launch's token."""

    def test_a_page_write_through_the_stable_proxy_is_from_the_page(self) -> None:
        proxied = "http://127.0.0.1:4394"
        self.under_runtime("stable")
        status, body = self.server.act("answer", ANSWER, origin=proxied)
        self.assertEqual(status, 403, body)
        self.assertIn("own origin", body["error"])
        self.under_runtime("stable", VT_SERVE_PAGE_ORIGINS="http://127.0.0.1:4394 http://localhost:4394/")
        status, body = self.server.act("answer", ANSWER, origin=proxied)
        self.assertEqual(status, 202, body)
        status, body = self.server.act("answer", ANSWER, origin="http://localhost:4394")
        self.assertEqual(status, 202, body)
        self.assertEqual(len(self.server.spooled()), 2)
        status, body = self.server.act("answer", ANSWER, origin=proxied, token="not-this-launchs")
        self.assertEqual(status, 403, body)
        self.assertIn("token", body["error"])
        status, body = self.server.act("answer", ANSWER, origin="http://127.0.0.1:4395")
        self.assertEqual(status, 403, "an origin it does not name")

    def test_only_loopback_origins_are_ever_named(self) -> None:
        self.under_runtime("stable", VT_SERVE_PAGE_ORIGINS=("https://evil.example, http://evil.example:4394 "
                                                            "http://192.168.1.5:4394 http://127.0.0.1 "
                                                            "http://127.0.0.1:99999 http://127.0.0.1:4394/x"))
        self.assertEqual(release_channels.page_origins(self.server.port), frozenset())
        for origin in ("https://evil.example", "http://evil.example:4394", "http://192.168.1.5:4394"):
            status, body = self.server.act("answer", ANSWER, origin=origin)
            self.assertEqual(status, 403, origin)
        self.assertEqual(self.server.spooled(), [])
        self.under_runtime("stable", VT_SERVE_PAGE_ORIGINS="http://[::1]:4394,http://localhost:4394")
        self.assertEqual(release_channels.page_origins(self.server.port),
                         frozenset({"http://[::1]:4394", "http://localhost:4394"}))


if __name__ == "__main__":
    unittest.main()
