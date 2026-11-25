#!/usr/bin/env python3
"""Vendor MiniSearch (``minisearch``) into vibetracks/home/static/vendor/minisearch/:

    python3 /home/bam/vibetracks/tools/vendor_minisearch.py
    python3 /home/bam/vibetracks/tools/vendor_minisearch.py --tarball ~/Downloads/minisearch-7.2.0.tgz   # no network

PEP 0031: the search palette's quick switch (tracks, dashboard tabs, notes, files and their headings) is matched in the
page by MiniSearch, a stock part picked by a bench on Zach's real boxes (PEP 0031 §3: 9,154 items, 30 queries typed a
key at a time; MiniSearch ranked the wanted item first 27 times in 30 at 0.24 ms per keystroke p50). The page loads its
UMD build as a plain script (``static/vendor/minisearch/index.js``, ``window.MiniSearch``), never from a CDN: the page
must work with no network.

What is copied, byte for byte, from the published npm tarball: ``package/dist/umd/index.js`` (the UMD build, no
dependencies), ``package/package.json`` and ``package/LICENSE.txt`` (MIT asks for the notice). The tarball is checked
against the registry's sha512 integrity pinned here before anything is written; a mismatch writes nothing. VENDOR.json
says which version; tests/test_search.py holds every file to its manifest hash. A new version is this script with
``--version`` and ``--integrity`` (``npm view minisearch@<v> dist.integrity``) and nothing else.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import pathlib
import shutil
import tarfile
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
TARGET = ROOT / "vibetracks" / "home" / "static" / "vendor" / "minisearch"
PACKAGE = "minisearch"
#: The pinned build (npm view minisearch@7.2.0 dist.integrity, 2026-11-25; published 2025-09-16).
VERSION = "7.2.0"
INTEGRITY = "sha512-dqT2XBYUOZOiC5t2HRnwADjhNS2cecp9u+TJRiJ1Qp/f5qjkeT5APcGPjHw+bz89Ms8Jp+cG4AlE+QZ/QnDglg=="
REPO = "https://github.com/lucaong/minisearch"
#: tarball member -> the vendored name
FILES = {"package/dist/umd/index.js": "index.js", "package/package.json": "package.json",
         "package/LICENSE.txt": "LICENSE.txt"}


def tarball_url(version: str) -> str:
    return f"https://registry.npmjs.org/{PACKAGE}/-/{PACKAGE}-{version}.tgz"


def fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=60) as answer:  # noqa: S310 - the fixed https registry host above
        return answer.read()


def integrity_of(data: bytes) -> str:
    return "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode("ascii")


def members(tgz: bytes) -> dict[str, bytes]:
    """The named files of the tarball, read as bytes (never extracted to disk, so no path in it can land anywhere)."""

    out = {}
    with tarfile.open(fileobj=io.BytesIO(tgz), mode="r:gz") as tar:
        for member in tar.getmembers():
            if member.name in FILES and member.isfile():
                handle = tar.extractfile(member)
                if handle is not None:
                    out[FILES[member.name]] = handle.read()
    missing = sorted(set(FILES.values()) - set(out))
    if missing:
        raise SystemExit(f"the tarball has no {', '.join(missing)}")
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--version", default=VERSION)
    parser.add_argument("--integrity", default=INTEGRITY, help="the registry's dist.integrity for --version")
    parser.add_argument("--tarball", type=pathlib.Path, help="a local copy of the npm tarball (skips the download)")
    args = parser.parse_args()
    if args.version != VERSION and args.integrity == INTEGRITY:
        parser.error("a new --version needs its own --integrity (npm view minisearch@<v> dist.integrity)")

    url = tarball_url(args.version)
    tgz = args.tarball.read_bytes() if args.tarball else fetch(url)
    if integrity_of(tgz) != args.integrity:
        raise SystemExit(f"the tarball's integrity is {integrity_of(tgz)}, not the pinned {args.integrity}: nothing written")
    blobs = members(tgz)
    meta = json.loads(blobs["package.json"])
    if meta.get("name") != PACKAGE or meta.get("version") != args.version or meta.get("license") != "MIT":
        raise SystemExit(f"the tarball is {meta.get('name')} {meta.get('version')} ({meta.get('license')}): nothing written")

    if TARGET.exists():
        shutil.rmtree(TARGET)
    TARGET.mkdir(parents=True)
    files = {}
    for name, data in sorted(blobs.items()):
        (TARGET / name).write_bytes(data)
        files[name] = hashlib.sha256(data).hexdigest()
    manifest = json.dumps({"files": files}, indent=1, sort_keys=True) + "\n"
    (TARGET / "manifest.json").write_text(manifest, encoding="utf-8")
    (TARGET / "VENDOR.json").write_text(json.dumps({
        "package": PACKAGE, "version": args.version, "tarball": url, "integrity": args.integrity, "repo": REPO,
        "copied": "package/dist/umd/index.js, package/package.json and package/LICENSE.txt from the npm tarball "
                  "(checked against its integrity)",
        "manifest_sha256": hashlib.sha256(manifest.encode("utf-8")).hexdigest(), "files": len(files),
        "license": "MIT (LICENSE.txt, Copyright (c) 2022 Luca Ongaro)"}, indent=1) + "\n", encoding="utf-8")
    print(f"vendored {PACKAGE} {args.version} ({len(files)} files) into {TARGET}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
