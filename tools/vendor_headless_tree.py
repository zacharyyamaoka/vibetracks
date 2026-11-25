#!/usr/bin/env python3
"""Vendor Headless Tree's core (``@headless-tree/core``) into vibetracks/home/static/vendor/headless-tree/:

    python3 /home/bam/vibetracks/tools/vendor_headless_tree.py
    python3 /home/bam/vibetracks/tools/vendor_headless_tree.py --tarball ~/Downloads/core-1.8.1.tgz   # no network

PEP 0030: the sidebar's tree of boxes and its drag (reorder, onto a row, out to the left, the keyboard's Ctrl+Shift+D)
are Headless Tree's, a stock part (Zach, Nov 24: "we should deinftily use like a stock tree here"). It renders nothing,
so the rows stay sidebar.js's own. The page imports ``index.mjs`` from vt serve's /vendor mount at its manifest's
version (``vendor/headless-tree@<12 hex>/index.mjs``, vibetracks/home/vendor.py), never from a CDN: the page must work
with no network.

What is copied, byte for byte: the published npm tarball's ``package/dist/index.mjs`` (the ES module build, no
dependencies) and ``package/package.json``, and the repo's LICENSE at the commit npm says the tarball was built from
(the tarball carries none; MIT asks for the notice). The tarball is checked against the registry's sha512 integrity
pinned here, and the LICENSE against its sha256, before anything is written; a mismatch writes nothing. VENDOR.json
says which version; tests/test_stock_tree.py holds every file to its manifest hash. A new version is this script with
``--version``, ``--integrity`` and ``--commit`` (all three from ``npm view @headless-tree/core@<v> dist.integrity
gitHead``) and nothing else.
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
TARGET = ROOT / "vibetracks" / "home" / "static" / "vendor" / "headless-tree"
PACKAGE = "@headless-tree/core"
#: The pinned build (npm view @headless-tree/core@1.8.1 dist.integrity gitHead, 2026-11-25).
VERSION = "1.8.1"
INTEGRITY = "sha512-SdHt9wuKpdenb4HT3d07alT3lor/8qStUNnCx1uw9z4ATghfnpC6JkpBeziWWtB7r/d0DC04oVcrVS/aq17h2Q=="
COMMIT = "800f3a95b816af41dfa906d06e40e477da8e0345"
LICENSE_SHA256 = "cac45d63b6a0bf68f7aba2219c0d74470135ead032a0872e533476492abb2559"
REPO = "https://github.com/lukasbach/headless-tree"
#: tarball member -> the vendored name
FILES = {"package/dist/index.mjs": "index.mjs", "package/package.json": "package.json"}


def tarball_url(version: str) -> str:
    return f"https://registry.npmjs.org/{PACKAGE}/-/core-{version}.tgz"


def fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=60) as answer:  # noqa: S310 - the two fixed https hosts above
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
    parser.add_argument("--commit", default=COMMIT, help="the registry's gitHead for --version (its LICENSE is copied)")
    parser.add_argument("--license-sha256", default=LICENSE_SHA256, help="'' to accept the LICENSE as fetched")
    parser.add_argument("--tarball", type=pathlib.Path, help="a local copy of the npm tarball (skips the download)")
    parser.add_argument("--license", type=pathlib.Path, help="a local copy of the repo's LICENSE at --commit")
    args = parser.parse_args()
    if args.version != VERSION and (args.integrity == INTEGRITY or args.commit == COMMIT):
        parser.error("a new --version needs its own --integrity and --commit (npm view ... dist.integrity gitHead)")

    url = tarball_url(args.version)
    tgz = args.tarball.read_bytes() if args.tarball else fetch(url)
    if integrity_of(tgz) != args.integrity:
        raise SystemExit(f"the tarball's integrity is {integrity_of(tgz)}, not the pinned {args.integrity}: nothing written")
    license_url = f"https://raw.githubusercontent.com/lukasbach/headless-tree/{args.commit}/LICENSE"
    license_text = args.license.read_bytes() if args.license else fetch(license_url)
    if args.license_sha256 and hashlib.sha256(license_text).hexdigest() != args.license_sha256:
        raise SystemExit("the LICENSE is not the pinned one: nothing written")
    blobs = members(tgz)
    meta = json.loads(blobs["package.json"])
    if meta.get("name") != PACKAGE or meta.get("version") != args.version or meta.get("license") != "MIT":
        raise SystemExit(f"the tarball is {meta.get('name')} {meta.get('version')} ({meta.get('license')}): nothing written")
    blobs["LICENSE"] = license_text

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
        "package": PACKAGE, "version": args.version, "tarball": url, "integrity": args.integrity,
        "repo": REPO, "commit": args.commit,
        "copied": "package/dist/index.mjs and package/package.json from the npm tarball (checked against its integrity), "
                  "and the repo's LICENSE at the commit npm names as the tarball's gitHead",
        "manifest_sha256": hashlib.sha256(manifest.encode("utf-8")).hexdigest(), "files": len(files),
        "license": "MIT (LICENSE, Copyright (c) 2023 Lukas Bach)"}, indent=1) + "\n", encoding="utf-8")
    print(f"vendored {PACKAGE} {args.version} ({len(files)} files) into {TARGET}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
