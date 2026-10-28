#!/usr/bin/env python3
"""Add the review layer (image zoom, inline comments, Copy feedback for AI) to any HTML report:

    python3 report_templates/inject.py <report.html> [-o out.html]

Without -o the report is rewritten in place. The layer goes in just before the last </body>; the report's own bytes
are otherwise untouched (a UTF-8 BOM, if any, is kept). Running it again replaces the layer rather than adding a
second one, so it also upgrades an older layer. Kit pages (build.py) already carry it. Stdlib only.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import review_layer  # noqa: E402

BOM = "﻿"


def inject_file(source: Path, out: Path | None = None) -> Path:
    raw = Path(source).read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{source}: not UTF-8 ({exc}); the layer is UTF-8 and would garble the page") from None
    bom = text.startswith(BOM)
    page = review_layer.inject(text[1:] if bom else text)
    target = Path(out) if out else Path(source)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(((BOM if bom else "") + page).encode("utf-8"))
    return target


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("report", type=Path)
    parser.add_argument("-o", "--out", type=Path, help="write here instead of rewriting the report in place")
    args = parser.parse_args(argv)
    if not args.report.is_file():
        print(f"inject.py: {args.report}: no such file", file=sys.stderr)
        return 1
    try:
        out = inject_file(args.report, args.out)
    except ValueError as exc:
        print(f"inject.py: {exc}", file=sys.stderr)
        return 1
    print(out, f"{out.stat().st_size / 1e6:.2f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
