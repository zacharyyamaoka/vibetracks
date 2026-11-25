"""Vibe Tracks' Stable / Preview channels (stable_preview_switcher, docs/CONTRACT.md §10): what ``vt serve`` does
only while the release-channels runtime runs it, and nothing when it is run any other way.

On **Preview** and an agent's ``sps dev`` **lane**, vt serve is the channel's web server, so it does the three duties
of a non-Vite Preview server (§10.7):

- ``/__sps/*`` goes to ``python3 $SPS_RUNTIME api METHOD PATH --channel C --checkout DIR`` (body on stdin); the reply
  is the ``{"status", "body"}`` it prints. Every fact on the chip is the runtime's, measured on each call.
- ``/__sps/chip.js`` is the runtime's own chip bundle (``<runtime>/stable_preview_switcher/assets/chip.js``).
- the page vt serve sends gets the ONE chip tag (§10.4) before its ``</head>``.

On **Stable** the runtime's own Stable server answers ``/__sps`` and tags the page (§10.12), and forwards every other
path to the release's vt serve with ``Host`` rewritten to that process's port. The page's honest ``Origin`` is then the
Stable server's, not vt serve's, so ``page_origins`` names it for the Origin check of ``POST act/*``
(``VT_SERVE_PAGE_ORIGINS``, which stable-preview.json sets on that one process). Loopback origins only; the token and
the Host check are unchanged.

**Which server is the channel's.** The runtime gives its process ``SPS_CHANNEL``, ``SPS_RUNTIME`` and ``SPS_PORT``.
Every child of vt serve inherits them (a re-run's suites, the lane ``vt serve`` a spec run starts, a test's own
server), so each duty also needs this server to listen on ``SPS_PORT``. WHY: only the channel's own server can hold
that port, so a child that inherited the variables stays exactly as it is when run by hand (no chip, no ``/__sps``,
no extra origin), and a suite started from the Preview page measures the page it would measure from a terminal.

WHY in the app at all: the runtime's only Preview adapter is Vite's, and §10.7 names this as the escape hatch for a
server that is page and API at once until a runtime adapter exists. It follows the runtime's reference pattern for
such a server (the skill's "Not Vite?" section); see CLAUDE.md, "Release channels".
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Mapping

from ..core.config import launch_cwd

PREFIX = "/__sps"
CHIP_PATH = f"{PREFIX}/chip.js"
#: WHY not stable: the runtime's Stable server answers /__sps and tags the page it forwards (§10.12)
CHANNELS = ("preview", "dev")
POSITIONS = ("bottom-right", "bottom-left", "top-right", "top-left")
TIMEOUT_S = 30.0
FORWARDED = ("Origin", "Content-Type", "Host")
ORIGINS_ENV = "VT_SERVE_PAGE_ORIGINS"
LOOPBACK_ORIGIN = re.compile(r"http://(?:127\.0\.0\.1|localhost|\[::1\]):([1-9][0-9]{0,4})")
# WHY Vite's escapes (escape-html), not html.escape: §10.4 promises one tag, byte-identical whoever injects it
ATTRIBUTE_ESCAPES = {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}
HEAD_END = re.compile(rb"</head\s*>", re.IGNORECASE)


def _is_the_channels(port: int, channels: tuple[str, ...]) -> bool:
    """The runtime runs THIS server as one of ``channels``: its channel, and the port it gave the process."""

    return os.environ.get("SPS_CHANNEL") in channels and os.environ.get("SPS_PORT") == str(port)


def runtime(port: int) -> Path | None:
    """The runtime's ``sps.py`` when the runtime runs this server (on ``port``) as Preview or a lane, else None."""

    script = os.environ.get("SPS_RUNTIME", "")
    if not _is_the_channels(port, CHANNELS) or not script or not Path(script).is_file():
        return None
    return Path(script)


def is_sps_path(path: str) -> bool:
    return path == PREFIX or path.startswith(PREFIX + "/")


def chip_bundle(script: Path) -> Path:
    return script.parent / "stable_preview_switcher" / "assets" / "chip.js"


def chip_tag() -> bytes:
    """The §10.4 tag, from the runtime's ``SPS_CHIP_POSITION`` / ``SPS_CHIP_AVOID`` (``chip`` in stable-preview.json)."""

    position = os.environ.get("SPS_CHIP_POSITION", "")
    position = position if position in POSITIONS else "bottom-right"
    try:
        avoid = json.loads(os.environ.get("SPS_CHIP_AVOID") or "[]")
    except json.JSONDecodeError:
        avoid = []
    avoid = [item for item in avoid if isinstance(item, str)] if isinstance(avoid, list) else []
    attribute = ""
    if avoid:
        value = json.dumps(avoid, separators=(",", ":"), ensure_ascii=False)
        attribute = ' data-avoid="' + "".join(ATTRIBUTE_ESCAPES.get(char, char) for char in value) + '"'
    return (f'<script type="module" src="{CHIP_PATH}" data-sps-chip data-position="{position}"{attribute}></script>'
            .encode("utf-8"))


def tag_page(body: bytes) -> bytes:
    """``body`` with the chip tag before its first ``</head>`` (else first). WHY no tokenizer, unlike the runtime's:
    the only page is vibetracks/home/static/index.html, whose first ``</head>`` is the real one."""

    match = HEAD_END.search(body)
    at = match.start() if match else 0
    return body[:at] + chip_tag() + body[at:]


def api(script: Path, method: str, path: str, headers: Mapping[str, str], body: bytes) -> tuple[int, dict | None]:
    """One ``sps api`` call: ``(status, body)``; never raises. WHY Host too: the runtime's own DNS-rebinding check
    (§9.2) then guards /__sps against ``SPS_PORT``, behind vt serve's own loopback Host check."""

    forwarded = {name: headers[name] for name in FORWARDED if headers.get(name) is not None}
    argv = [sys.executable or "/usr/bin/python3", str(script), "api", method, path,
            "--channel", os.environ["SPS_CHANNEL"], "--checkout", os.environ.get("SPS_CHECKOUT") or launch_cwd()]
    for name, value in forwarded.items():
        argv += ["--header", f"{name}={value}"]
    try:
        done = subprocess.run(argv, input=body, capture_output=True, timeout=TIMEOUT_S,
                              env={**os.environ, "SPS_API_HEADERS": json.dumps(forwarded)})
    except subprocess.TimeoutExpired:
        return 504, {"error": f"sps api {method} {path} timed out after {TIMEOUT_S:g} s"}
    except OSError as error:
        return 502, {"error": f"could not run sps: {error}"}
    for line in reversed(done.stdout.decode("utf-8", "replace").splitlines()):
        if line.startswith("{"):
            try:
                answer = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(answer, dict) and isinstance(answer.get("status"), int):
                return answer["status"], answer.get("body")
    tail = done.stderr.decode("utf-8", "replace").strip().splitlines()[-8:]
    return 502, {"error": f"sps api exited {done.returncode} without an answer", "log": tail}


def page_origins(port: int) -> frozenset[str]:
    """The other origins the page is served from: on Stable only (the runtime runs this server on ``port`` as
    Stable's backend), the loopback origins ``VT_SERVE_PAGE_ORIGINS`` names (space- or comma-separated).

    WHY: on Stable the page is the runtime's Stable server's (127.0.0.1:4394), which forwards here with ``Host``
    rewritten to this process's port, so the page's honest ``Origin`` no longer equals this server's own. WHY loopback
    only and Stable only: an origin added here may send ``act/*`` with the page's token; nothing else may be one."""

    if not _is_the_channels(port, ("stable",)):
        return frozenset()
    named = re.split(r"[\s,]+", os.environ.get(ORIGINS_ENV, ""))
    return frozenset(origin for origin in (item.rstrip("/") for item in named)
                     if (match := LOOPBACK_ORIGIN.fullmatch(origin)) and int(match.group(1)) <= 65535)


__all__ = ["CHIP_PATH", "ORIGINS_ENV", "api", "chip_bundle", "chip_tag", "is_sps_path", "page_origins", "runtime",
           "tag_page"]
