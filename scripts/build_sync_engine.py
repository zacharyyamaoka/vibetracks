"""Build the sync engine Vibe Tracks pins (PEP 0011b): folder-sync for every OS vt installs on, reproducibly.

    python3 scripts/build_sync_engine.py --folder-sync DIR --out DIR [--pin] [--go PATH] [--allow-dirty]

Writes ``<out>/folder-sync/<version>/<os>-<arch>/folder-sync[.exe]`` for linux-amd64, linux-arm64, darwin-amd64,
darwin-arm64 and windows-amd64, plus ``SHA256SUMS`` beside them. ``<version>`` is ``v0-<short sha>`` of the folder-sync
checkout. With ``--pin`` it rewrites ``vibetracks/sync_engine.json`` (the version and one SHA-256 per os-arch), which
``vt sync engine --install`` checks every download against; ``worker/build_app.py --engine <out>`` then puts the same
files on vibetracks.dev under ``/dl/``.

WHY reproducible (``CGO_ENABLED=0 -trimpath -buildvcs=false -ldflags "-s -w -buildid= -X main.version=<v>"``): the
pins are committed, so building the same folder-sync commit with the same Go again must give the same bytes, or the
published files and the pins would drift apart. WHY refuse a dirty checkout (unless --allow-dirty): a pin must name a
commit someone can rebuild.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PINS = REPO / "vibetracks" / "sync_engine.json"
TARGETS = (("linux", "amd64"), ("linux", "arm64"), ("darwin", "amd64"), ("darwin", "arm64"), ("windows", "amd64"))


def git(folder: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, check=True).stdout.strip()


def build(folder_sync: Path, out: Path, go: str, allow_dirty: bool) -> tuple[str, dict[str, str]]:
    dirty = bool(git(folder_sync, "status", "--porcelain", "--untracked-files=no"))
    if dirty and not allow_dirty:
        raise SystemExit(f"{folder_sync} has uncommitted changes: commit them (a pin names a commit), or --allow-dirty")
    version = f"v0-{git(folder_sync, 'rev-parse', '--short=12', 'HEAD')}" + ("-dirty" if dirty else "")
    root = out / "folder-sync" / version
    sums: dict[str, str] = {}
    for goos, goarch in TARGETS:
        key = f"{goos}-{goarch}"
        target = root / key / ("folder-sync.exe" if goos == "windows" else "folder-sync")
        target.parent.mkdir(parents=True, exist_ok=True)
        env = {**os.environ, "GOOS": goos, "GOARCH": goarch, "CGO_ENABLED": "0", "GOFLAGS": "-mod=readonly"}
        subprocess.run([go, "-C", str(folder_sync), "build", "-trimpath", "-buildvcs=false",
                        "-ldflags", f"-s -w -buildid= -X main.version={version}", "-o", str(target), "./cmd/folder-sync"],
                       env=env, check=True)
        sums[key] = hashlib.sha256(target.read_bytes()).hexdigest()
    (root / "SHA256SUMS").write_text("".join(f"{sha}  {key}/{'folder-sync.exe' if key.startswith('windows') else 'folder-sync'}\n"
                                             for key, sha in sums.items()), encoding="utf-8")
    return version, sums


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--folder-sync", type=Path, required=True, help="a folder-sync checkout")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--pin", action="store_true", help="rewrite vibetracks/sync_engine.json with these hashes")
    parser.add_argument("--go", default="go", help="the go binary (default: go on PATH)")
    parser.add_argument("--allow-dirty", action="store_true")
    args = parser.parse_args(argv)
    version, sums = build(args.folder_sync.resolve(), args.out.resolve(), args.go, args.allow_dirty)
    if args.pin:
        PINS.write_text(json.dumps({"version": version, "files": sums}, indent=1) + "\n", encoding="utf-8")
    print(f"build_sync_engine: folder-sync {version} for {len(sums)} targets -> {args.out / 'folder-sync' / version}"
          + (f"; pinned in {PINS.relative_to(REPO)}" if args.pin else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
