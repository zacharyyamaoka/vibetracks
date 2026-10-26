"""Copy the page into the Worker's assets: the same page vt serve shows, versioned (PEP 0011 §4, §6).

    python3 worker/build_app.py --version 0.4.0 [--out worker/public]

Writes, from ``vibetracks/home/static``:

    public/app/<version>/index.html        the page, unchanged (the Worker points its static/ links here)
    public/app/<version>/static/<file>     its CSS and JS, and static/vendor/<lib>/** (what vt serve's /static/ serves)
    public/app/<version>/account/<file>    worker/account/: the account page's script and style (PEP 0011a), which the
                                            Worker adds to the page at / only
    public/app/vendor/**                    the vendored engines laid out as shipped, where the pivot's
                                            ``../../vendor/`` resolves from /app/<version>/static/pivot.js

WHY a copy, not a second page: "the same look everywhere: the same code and page locally, in an export, online and
on a phone" (§6). The page holds no data, so /app/* is an Access Bypass. Only the files vt serve itself would answer
are copied (its suffix allowlists), never a font (Anthropic Sans is a local copy only; the page falls back).
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
STATIC = REPO / "vibetracks" / "home" / "static"
ACCOUNT = Path(__file__).resolve().parent / "account"
PAGE_TYPES = {".html", ".css", ".js", ".svg", ".json"}
VENDOR_TYPES = {".js", ".mjs", ".css", ".wasm", ".json", ".md", ".txt"}
VERSION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,40}$")


def build(version: str, out: Path) -> dict[str, int]:
    if not VERSION.match(version):
        raise SystemExit(f"--version {version!r}: letters, digits and . _ + - only")
    app = out / "app" / version
    if app.exists():
        shutil.rmtree(app)
    (app / "static").mkdir(parents=True)
    counts = {"page": 0, "vendor": 0, "account": 0}
    shutil.copyfile(STATIC / "index.html", app / "index.html")
    for path in sorted(STATIC.iterdir()):
        if path.is_file() and path.suffix in PAGE_TYPES and path.name != "index.html":
            shutil.copyfile(path, app / "static" / path.name)
            counts["page"] += 1
    (app / "account").mkdir()
    for path in sorted(ACCOUNT.iterdir()):
        if path.is_file() and path.suffix in {".js", ".css"}:
            shutil.copyfile(path, app / "account" / path.name)
            counts["account"] += 1
    vendor = STATIC / "vendor"
    for target in (app / "static" / "vendor", out / "app" / "vendor"):
        if target.exists():
            shutil.rmtree(target)
        for path in sorted(p for p in vendor.rglob("*") if p.is_file() and not p.is_symlink()):
            if path.suffix.lower() in VENDOR_TYPES:
                dest = target / path.relative_to(vendor)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, dest)
                counts["vendor"] += 1
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--version", required=True, help="the vt version the page is (vt share apply prints it)")
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parent / "public")
    args = parser.parse_args(argv)
    counts = build(args.version, args.out.resolve())
    print(f"build_app: {counts['page']} page files, {counts['account']} account files and {counts['vendor']} vendored "
          f"files -> {args.out / 'app' / args.version}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
