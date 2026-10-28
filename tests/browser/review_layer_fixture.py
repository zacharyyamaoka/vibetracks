"""Builds the review-layer browser check's fixtures into a directory (tests/browser/review_layer.mjs calls it):

    python3 tests/browser/review_layer_fixture.py <dir>

- ``kit.html``: a kit handoff page (report-meta header, two figures, a hero image, prose to select and comment on);
- ``plain.html``: a hand-written report with no kit and no review layer, for inject.py.
Images are drawn here with zlib (fine stripes and a grid, so a zoom shows), so the check needs no media on disk.
"""
from __future__ import annotations

import json
import struct
import sys
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "report_templates"))
import build as kit  # noqa: E402


def png(width: int, height: int, tint: tuple[int, int, int]) -> bytes:
    rows = []
    for y in range(height):
        row = bytearray([0])
        for x in range(width):
            grid = x % 40 == 0 or y % 40 == 0
            stripe = (x // 4) % 2 == 0 and 60 < y < 120
            value = (40, 40, 40) if grid else (20, 20, 20) if stripe else tint
            row.extend(value)
        rows.append(bytes(row))
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b"")


PROSE = ("The anchor survives a re-render because it stores the quoted words with the text before and after them, "
         "never a DOM path. A reader selects any passage, writes a comment, and the passage stays highlighted.")


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "hero.png").write_bytes(png(800, 450, (225, 236, 250)))
    (out / "first.png").write_bytes(png(640, 360, (250, 232, 214)))
    (out / "second.png").write_bytes(png(640, 360, (220, 245, 228)))
    payload = {
        "meta": {"type": "handoff", "title": "Review layer fixture", "verdict": "Comments anchor by quote and survive a re-render.",
                 "created": "2026-10-27T12:00:00Z", "repo": "vibetracks", "where": "not merged", "branch": "claude/report-kit",
                 "author": {"agent": "claude-code", "model": "claude-opus-5-5"}},
        "sections": [
            {"part": "hero", "image": "hero.png", "caption": "Hero still: the fixture's first image"},
            {"part": "changed", "title": "What changed", "blocks": [{"kind": "html", "html": f"<p id=\"prose\">{PROSE}</p>"},
                                                                    {"kind": "html", "html": "<p id=\"second-prose\">A second paragraph, so two comments sit in document order.</p>"}]},
            {"part": "proof", "blocks": [{"kind": "figures", "items": [{"src": "first.png", "caption": "First figure: warm grid", "alt": "warm grid"},
                                                                       {"src": "second.png", "caption": "Second figure: green grid", "alt": "green grid"}]},
                                         {"kind": "output", "text": "4 passed", "status": "pass"}]},
            {"part": "surface", "done": ["built"], "left": [], "not_done": []},
        ],
    }
    (out / "payload.json").write_text(json.dumps(payload, indent=1), encoding="utf-8")
    kit.build(out / "payload.json", out / "kit.html")
    import base64
    data = base64.b64encode((out / "first.png").read_bytes()).decode()
    (out / "plain.html").write_text(
        "<!doctype html>\n<html><head><meta charset=\"utf-8\"><title>Plain old report</title></head>\n<body>\n"
        "<h1>Plain old report</h1>\n<p id=\"plain-prose\">A hand-written report from before the kit, with one screenshot.</p>\n"
        f"<figure><img src=\"data:image/png;base64,{data}\" alt=\"old screenshot\" width=\"320\"><figcaption>An old screenshot</figcaption></figure>\n"
        "</body>\n</html>\n", encoding="utf-8")
    print(out / "kit.html")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
