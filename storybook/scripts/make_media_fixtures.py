"""Synthetic media for the media viewer stories (storybook/stories/components/MediaViewer.stories.js).

Stand-ins for a grasp bench's run media: scene images with objects and a grasp heatmap, per-object crops, and a short
replay clip. Coloured rectangles only, drawn with a stdlib PNG writer, so nothing here is BAM data (the repo is public).
The clip needs ffmpeg; without it the story covers video with the <video> element alone.

    python3 storybook/scripts/make_media_fixtures.py
"""
from __future__ import annotations

import math
import shutil
import struct
import subprocess
import zlib
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "fixtures" / "synthetic" / "media"

# Calm, distinct object colours (bin floor, then objects).
FLOOR = (74, 78, 84)
OBJECTS = [(196, 112, 74), (86, 140, 196), (120, 172, 104), (214, 186, 92), (156, 116, 186)]


def write_png(path: Path, width: int, height: int, pixel) -> None:
    """Writes an 8-bit RGB PNG; pixel(x, y) -> (r, g, b)."""
    rows = bytearray()
    for y in range(height):
        rows.append(0)  # filter: none
        for x in range(width):
            rows.extend(pixel(x, y))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(bytes(rows), 9))
                     + chunk(b"IEND", b""))


def scene(width: int, height: int, boxes: list[tuple[float, float, float, float]], heat: tuple[float, float] | None):
    """A bin floor with object rectangles (fractions of the frame) and an optional grasp heat blob at (fx, fy)."""
    def pixel(x: int, y: int) -> tuple[int, int, int]:
        colour = FLOOR
        for index, (left, top, right, bottom) in enumerate(boxes):
            if left * width <= x < right * width and top * height <= y < bottom * height:
                colour = OBJECTS[index % len(OBJECTS)]
        if heat is None:
            return colour
        distance = math.hypot(x - heat[0] * width, y - heat[1] * height) / (0.18 * min(width, height))
        weight = max(0.0, 1.0 - distance) ** 1.5 * 0.85
        hot = (240, 64, 48)
        return tuple(round(c * (1 - weight) + h * weight) for c, h in zip(colour, hot))
    return pixel


def solid(colour: tuple[int, int, int]):
    return lambda x, y: colour


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    boxes = [(0.12, 0.2, 0.34, 0.55), (0.45, 0.3, 0.62, 0.8), (0.7, 0.15, 0.9, 0.45), (0.2, 0.65, 0.4, 0.9)]
    for number in range(1, 9):
        shift = (number - 1) * 0.02
        moved = [(l + shift, t, r + shift, b) for (l, t, r, b) in boxes[: 1 + number % 4]]
        heat = ((moved[0][0] + moved[0][2]) / 2, (moved[0][1] + moved[0][3]) / 2) if number % 2 else None
        write_png(OUT / f"scene-{number:02d}.png", 480, 360, scene(480, 360, moved, heat))
    # Odd aspects: a portrait crop and a wide strip, so the grid's fixed boxes and the lightbox fit are exercised.
    write_png(OUT / "crop-portrait.png", 240, 360, solid(OBJECTS[1]))
    write_png(OUT / "strip-wide.png", 960, 240, scene(960, 240, [(0.05, 0.2, 0.25, 0.8), (0.6, 0.1, 0.8, 0.9)], (0.7, 0.5)))

    clip = OUT / "replay.webm"
    if shutil.which("ffmpeg"):
        # 3 s, 320x240, VP9 (open codec: Playwright's Chromium has no H.264).
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                        "testsrc2=size=320x240:rate=15:duration=3", "-c:v", "libvpx-vp9", "-b:v", "150k",
                        "-pix_fmt", "yuv420p", "-an", str(clip)], check=True)
    for path in sorted(OUT.iterdir()):
        print(f"{path.name}\t{path.stat().st_size} B")


if __name__ == "__main__":
    main()
