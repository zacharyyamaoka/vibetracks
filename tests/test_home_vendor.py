"""The ``/vendor`` mount (``vibetracks.home.vendor.handle``): vendored files, their MIME types, and nothing else.

Each test calls ``handle`` the way ``clank/backend/server.py`` does (method, still-encoded subpath, parsed query,
headers), against a temporary vendor folder, plus one check that the real Perspective files are there and typed.
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from clank.backend import mounts
from vibetracks.home import vendor
from vibetracks.home.vendor import handle

WASM = b"\x00asm\x01\x00\x00\x00"


def body(answer) -> bytes:
    return b"".join(answer[2])


class VendorMountTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(os.path.realpath(temporary.name))
        self.root = self.tmp / "vendor"
        (self.root / "engine" / "cdn").mkdir(parents=True)
        (self.root / "engine" / "wasm").mkdir()
        (self.root / "engine" / "cdn" / "engine.js").write_text("export default 1;\n")
        (self.root / "engine" / "wasm" / "engine.wasm").write_bytes(WASM)
        (self.root / "engine" / "LICENSE.md").write_text("Apache License\n")
        (self.root / "engine" / "notes.exe").write_bytes(b"MZ")
        (self.tmp / "secret.js").write_text("secret\n")

    def get(self, subpath: str, headers: dict | None = None):
        return handle("GET", subpath, {}, headers or {}, root=self.root)

    def test_serves_files_in_their_folder_layout_with_their_types(self) -> None:
        status, headers, chunks = self.get("/engine/wasm/engine.wasm")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "application/wasm")
        self.assertEqual(b"".join(chunks), WASM)
        self.assertEqual(headers["Content-Length"], str(len(WASM)))
        status, headers, _ = self.get("/engine/cdn/engine.js")
        self.assertEqual((status, headers["Content-Type"]), (200, "text/javascript; charset=utf-8"))
        status, headers, _ = self.get("/engine/LICENSE.md")
        self.assertEqual((status, headers["Content-Type"]), (200, "text/markdown; charset=utf-8"))

    def test_percent_encoded_names_are_decoded(self) -> None:
        self.assertEqual(self.get("/engine/cdn/engine%2Ejs")[0], 200)

    def test_refuses_traversal_absolute_and_odd_paths(self) -> None:
        for subpath in ("/../secret.js", "/engine/../../secret.js", "/engine/%2e%2e/%2e%2e/secret.js",
                        "/%2Fetc%2Fpasswd", "//etc/passwd", "/engine\\..\\..\\secret.js", "/engine/cdn/engine.js%00",
                        "", "/", "/engine", "/engine//cdn/engine.js", "/./engine/cdn/engine.js"):
            with self.subTest(subpath=subpath):
                self.assertEqual(self.get(subpath)[0], 404)

    def test_refuses_unknown_suffixes_and_missing_files(self) -> None:
        self.assertEqual(self.get("/engine/notes.exe")[0], 404)
        self.assertEqual(self.get("/engine/cdn/missing.js")[0], 404)

    def test_refuses_a_symlink_out_of_the_folder(self) -> None:
        (self.root / "engine" / "cdn" / "escape.js").symlink_to(self.tmp / "secret.js")
        self.assertEqual(self.get("/engine/cdn/escape.js")[0], 404)

    def test_get_only(self) -> None:
        self.assertEqual(handle("POST", "/engine/cdn/engine.js", {}, {}, root=self.root)[0], 501)

    def test_etag_revalidates_with_304(self) -> None:
        status, headers, _ = self.get("/engine/wasm/engine.wasm")
        self.assertEqual(status, 200)
        status, again, chunks = self.get("/engine/wasm/engine.wasm", {"If-None-Match": headers["ETag"]})
        self.assertEqual((status, b"".join(chunks)), (304, b""))
        self.assertEqual(again["ETag"], headers["ETag"])
        self.assertEqual(self.get("/engine/wasm/engine.wasm", {"if-none-match": '"stale"'})[0], 200)

    def test_mounted_at_vendor(self) -> None:
        self.assertIn(("/vendor", "vibetracks.home.vendor:handle"), mounts.MOUNTS)

    def test_the_vendored_perspective_files_are_served(self) -> None:
        for subpath, kind in (("/perspective/cdn/perspective.js", "text/javascript; charset=utf-8"),
                              ("/perspective/cdn/perspective-viewer.js", "text/javascript; charset=utf-8"),
                              ("/perspective/cdn/perspective-viewer-datagrid.js", "text/javascript; charset=utf-8"),
                              ("/perspective/wasm/perspective-server.wasm", "application/wasm"),
                              ("/perspective/wasm/perspective-viewer.wasm", "application/wasm"),
                              ("/perspective/css/pro.css", "text/css; charset=utf-8"),
                              ("/perspective/LICENSE.md", "text/markdown; charset=utf-8")):
            with self.subTest(subpath=subpath):
                status, headers, chunks = handle("GET", subpath, {}, {})
                self.assertEqual((status, headers.get("Content-Type")), (200, kind))
                if subpath.endswith(".wasm"):
                    self.assertEqual(b"".join(chunks)[:4], b"\x00asm")
        self.assertTrue(str(vendor.ROOT).endswith("vibetracks/home/static/vendor"))


if __name__ == "__main__":
    unittest.main()
