"""vt serve's answers leave at once (PEP 0028 §11).

What must hold: on a kept-alive connection (the page's, and a box page's ~95 files over six of them), an answer with a
body is not held back by Nagle's algorithm waiting for the client's delayed acknowledgement of the headers (Linux: at
least 40 ms per answer, macOS ~100 ms). Measured before the fix: 43 ms per answer; after: 1-2 ms.
"""

from __future__ import annotations

import http.client
import statistics
import tempfile
import time
import unittest
from pathlib import Path

from vibetracks.views.serve import make_handler

from .test_vt_serve import Server


class NoNagleTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.server = Server(Path(folder.name), {"edit": True})
        self.addCleanup(self.server.close)

    def test_the_handler_turns_nagle_off(self) -> None:
        self.assertTrue(make_handler(self.server.served).disable_nagle_algorithm)

    def test_answers_on_a_kept_alive_connection_are_not_held_for_an_ack(self) -> None:
        conn = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=10)
        self.addCleanup(conn.close)
        took = []
        for path in ["/health", "/static/box-frame.html"] * 8:
            started = time.perf_counter()
            conn.request("GET", path, headers={"Host": f"127.0.0.1:{self.server.port}"})
            response = conn.getresponse()
            body = response.read()
            took.append((time.perf_counter() - started) * 1000)
            self.assertEqual(response.status, 200)
            self.assertTrue(body)
        # WHY the median under 25 ms: with Nagle every one of these waits for the delayed ack (>= 40 ms on Linux)
        self.assertLess(statistics.median(took), 25, f"ms per answer: {[round(t, 1) for t in took]}")


if __name__ == "__main__":
    unittest.main()
