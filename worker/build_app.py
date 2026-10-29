"""Copy the page into the Worker's assets: the same page vt serve shows, versioned (PEP 0011 §4, §6; PEP 0011b).

    python3 worker/build_app.py --version 0.4.0 --engine DIR [--out worker/public] [--wheel DIST.whl]
    python3 worker/build_app.py --version 0.0.0-test --no-engine --out DIR     (a layout test only, never a deploy)

Writes, from ``vibetracks/home/static`` and ``worker/site``:

    public/app/<version>/index.html        the page, unchanged (the Worker points its static/ links here)
    public/app/<version>/static/<file>     its CSS and JS, and static/vendor/<lib>/** (what vt serve's /static/ serves)
    public/app/<version>/site/<file>       worker/site/: the sign-in card, the account script and the /device page
                                            (PEP 0011b), which the Worker adds to its own pages only
    public/app/<version>/landing/index.html site/landing/index.html: the landing page, the front page a signed-out
                                            visitor gets (self-contained: no script, no file of its own)
    public/app/vendor/**                    the vendored engines laid out as shipped, where the pivot's
                                            ``../../vendor/`` resolves from /app/<version>/static/pivot.js
    public/dl/install.sh, install.cmd       the one-line installers, served at /install.sh and /install.cmd; with no
                                            --wheel they refuse unless VT_INSTALL_FROM names what to install
    public/dl/<wheel>                       with --wheel: that wheel, and the installers default to it
    public/dl/folder-sync/<v>/<os>-<arch>/  with --engine DIR: the sync engine binaries built by
                                            scripts/build_sync_engine.py into DIR (their pins are in
                                            vibetracks/sync_engine.json, checked by vt sync engine --install)

WHY a copy, not a second page: "the same look everywhere: the same code and page locally, in an export, online and
on a phone" (§6). The page holds no data. Only the files vt serve itself would answer are copied (its suffix
allowlists), never a font (Anthropic Sans is a local copy only; the page falls back).
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
STATIC = REPO / "vibetracks" / "home" / "static"
SITE = Path(__file__).resolve().parent / "site"
LANDING = REPO / "site" / "landing" / "index.html"
INSTALL = REPO / "install"
PINS = REPO / "vibetracks" / "sync_engine.json"
PAGE_TYPES = {".html", ".css", ".js", ".svg", ".json"}
VENDOR_TYPES = {".js", ".mjs", ".css", ".wasm", ".json", ".md", ".txt"}
VERSION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,40}$")
WHEEL = re.compile(r"^vibetracks-[A-Za-z0-9._+]+-py3-none-any\.whl$")
DEFAULT_FROM = 'from="${VT_INSTALL_FROM:-vibetracks}"'
DEFAULT_FROM_CMD = 'if not defined VT_INSTALL_FROM set "VT_INSTALL_FROM=vibetracks"'
#: What the served installers do instead when this site publishes no wheel: refuse, before anything runs, unless
#: VT_INSTALL_FROM names what to install. WHY: no one has published `vibetracks` on PyPI (404 on 2026-10-25), so a
#: line served from vibetracks.dev that fell back to that name would install whatever a stranger registers under it.
UNPUBLISHED = "Vibe Tracks is not published on this site yet: set VT_INSTALL_FROM to the wheel you were given"
UNPUBLISHED_SH = 'from="${VT_INSTALL_FROM:?' + UNPUBLISHED + '}"'
UNPUBLISHED_CMD = f'if not defined VT_INSTALL_FROM (echo vibetracks: {UNPUBLISHED}& goto :failed)'


def build(version: str, out: Path, wheel: Path | None = None, engine: Path | None = None,
          public_url: str = "https://vibetracks.dev") -> dict[str, int]:
    if not VERSION.match(version):
        raise SystemExit(f"--version {version!r}: letters, digits and . _ + - only")
    app = out / "app" / version
    if app.exists():
        shutil.rmtree(app)
    (app / "static").mkdir(parents=True)
    counts = {"page": 0, "vendor": 0, "site": 0, "dl": 0}
    shutil.copyfile(STATIC / "index.html", app / "index.html")
    (app / "landing").mkdir()
    shutil.copyfile(LANDING, app / "landing" / "index.html")
    for path in sorted(STATIC.iterdir()):
        if path.is_file() and path.suffix in PAGE_TYPES and path.name != "index.html":
            shutil.copyfile(path, app / "static" / path.name)
            counts["page"] += 1
    (app / "site").mkdir()
    for path in sorted(SITE.iterdir()):
        if path.is_file() and path.suffix in {".js", ".css"}:
            shutil.copyfile(path, app / "site" / path.name)
            counts["site"] += 1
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
    dl = out / "dl"
    dl.mkdir(parents=True, exist_ok=True)
    source = None
    if wheel is not None:
        if not WHEEL.match(wheel.name) or not wheel.is_file():
            raise SystemExit(f"--wheel {wheel}: a vibetracks-<version>-py3-none-any.whl file")
        shutil.copyfile(wheel, dl / wheel.name)
        source = f"{public_url.rstrip('/')}/dl/{wheel.name}"
        counts["dl"] += 1
    for name, default, unpublished in (("install.sh", DEFAULT_FROM, UNPUBLISHED_SH),
                                       ("install.cmd", DEFAULT_FROM_CMD, UNPUBLISHED_CMD)):
        text = (INSTALL / name).read_text(encoding="utf-8")
        if default not in text:
            raise SystemExit(f"install/{name} no longer holds {default!r}: update build_app.py")
        if source is not None:
            # WHY rewritten here, not in the repo: the repo's copy keeps PEP 0011 §8's PyPI default; the copy this
            # site serves installs the wheel it serves beside it
            text = text.replace(default, default.replace("vibetracks}", f"{source}}}").replace("=vibetracks\"", f"={source}\""))
        else:
            text = text.replace(default, unpublished)
        (dl / name).write_text(text, encoding="utf-8", newline="\n" if name.endswith(".sh") else "\r\n")
        counts["dl"] += 1
    if engine is not None:
        pins = json.loads(PINS.read_text(encoding="utf-8"))
        built = engine / "folder-sync" / pins["version"]
        if not built.is_dir():
            raise SystemExit(f"--engine {engine}: no folder-sync/{pins['version']}/ (the pinned version); run "
                             "scripts/build_sync_engine.py --pin first")
        target = dl / "folder-sync" / pins["version"]
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(built, target)
        counts["dl"] += sum(1 for p in target.rglob("*") if p.is_file())
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--version", required=True, help="the vt version the page is (vt share apply prints it)")
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parent / "public")
    parser.add_argument("--wheel", type=Path, help="publish this vibetracks wheel at /dl/ and make the installers use it")
    parser.add_argument("--engine", type=Path, help="the folder scripts/build_sync_engine.py wrote the engine into")
    parser.add_argument("--no-engine", action="store_true", help="build without the engine (a layout test, never a deploy)")
    parser.add_argument("--public-url", default="https://vibetracks.dev")
    args = parser.parse_args(argv)
    # WHY --engine is required: a deploy replaces every asset, so a build without the engine would take
    # /dl/folder-sync/ off vibetracks.dev and every new machine's `vt sync engine --install` would fail
    if args.engine is None and not args.no_engine:
        parser.error("--engine DIR is required (scripts/build_sync_engine.py --out DIR); --no-engine only for a layout test")
    counts = build(args.version, args.out.resolve(), args.wheel, args.engine, args.public_url)
    print(f"build_app: {counts['page']} page files, {counts['site']} site files, {counts['vendor']} vendored files and "
          f"{counts['dl']} downloads -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
