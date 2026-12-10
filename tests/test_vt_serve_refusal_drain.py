"""A refused write still reads its body before vt serve closes, so the client always gets the refusal.

The Windows CI gate went red on 2026-12-10 (vibetracks-dev run 48531357732, commit c8db8b9, which passed on the main
run of the same commit): ``test_a_write_needs_this_servers_origin_and_host`` got ``ConnectionAbortedError [WinError
10053]`` instead of its 403. vt serve refused the POST (wrong Origin, no token, a foreign Host) and closed the connection
without reading the body the client had sent. A socket closed with unread data in its receive queue sends a TCP reset,
not a FIN, and a reset discards the 403 the client had not read yet. Windows loses that race sometimes; Linux never
loses the answer (it keeps unread data through a reset), so on Linux this test reads the socket's TCP state as well:
CLOSE after a reset, CLOSE_WAIT after a clean FIN. Measured on main @ c8db8b9: a 60 KB refused body ends in CLOSE.
"""

from __future__ import annotations

import socket
import sys
import tempfile
import time
import unittest
from pathlib import Path

try:
    from .test_vt_serve import Server
except ImportError:
    from test_vt_serve import Server

BODY = b'{"track": "t-needs", "need": "n-blocking", "choice": "recommended", "pad": "' + b"x" * 60000 + b'"}'


TCP_CLOSE, TCP_CLOSE_WAIT = 7, 8  # Linux's tcpi_state: CLOSE after a reset, CLOSE_WAIT after the peer's FIN alone


def tcp_state(sock: socket.socket) -> int | None:
    """Linux's own word for how the peer ended the connection; None where TCP_INFO is not offered (Windows, macOS)."""
    if not hasattr(socket, "TCP_INFO") or sys.platform != "linux":
        return None
    return sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_INFO, 8)[0]


class RefusalDrainTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.server = Server(Path(self.tmp.name))

    def tearDown(self) -> None:
        self.server.close()
        self.tmp.cleanup()

    def post_then_read(self, headers: dict[str, str]) -> tuple[bytes, int | None]:
        port = self.server.port
        lines = [f"POST /act/answer HTTP/1.1", f"Content-Length: {len(BODY)}", "Content-Type: application/json"]
        lines += [f"{k}: {v}" for k, v in {"Host": f"127.0.0.1:{port}", **headers}.items()]
        request = ("\r\n".join(lines) + "\r\n\r\n").encode("latin-1") + BODY
        with socket.create_connection(("127.0.0.1", port), timeout=10) as sock:
            sock.sendall(request)
            time.sleep(0.3)  # WHY: let vt serve answer and close first, as a slow CI runner's client does by chance
            received = b""
            while True:
                chunk = sock.recv(65536)
                if not chunk:
                    return received, tcp_state(sock)
                received += chunk

    def test_each_refusal_reaches_the_client(self) -> None:
        port = self.server.port
        token = self.server.served.token
        from vibetracks.views.serve import TOKEN_HEADER  # noqa: PLC0415

        cases = {
            "no origin": {TOKEN_HEADER: token},
            "a foreign origin": {"Origin": "https://evil.example", TOKEN_HEADER: token},
            "no token": {"Origin": f"http://127.0.0.1:{port}"},
            "a foreign host": {"Host": f"evil.example:{port}", "Origin": f"http://127.0.0.1:{port}"},
        }
        for name, headers in cases.items():
            with self.subTest(name):
                answer, state = self.post_then_read(headers)
                self.assertTrue(answer.startswith(b"HTTP/1.1 403"), answer[:80])
                # WHY the state too: Linux keeps an unread answer through a reset, so the line above passes there even
                # when vt serve reset the connection; Windows drops it (the CI failure). The reset is what to forbid.
                if state is not None:
                    self.assertEqual(state, TCP_CLOSE_WAIT, "vt serve reset the connection instead of closing it")


if __name__ == "__main__":
    unittest.main()
