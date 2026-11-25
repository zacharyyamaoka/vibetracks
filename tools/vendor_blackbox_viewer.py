#!/usr/bin/env python3
"""Vendor the blackbox_agent viewer's parts the roll-up pages use into vibetracks/home/static/vendor/blackbox-viewer/:

    python3 /home/bam/vibetracks/tools/vendor_blackbox_viewer.py --ref main

PEP 0025: Review is a box's own Needs-you (``<bb-needs-you>``) over every box's waits, and Feedback is a box's own Feedback
views (``viewer/pages/site/feedback.base``) over every box's notes, so a box's page and the roll-up can never drift apart.
Copied from a ``git show`` of the commit, never a checkout's working tree, at the layout the viewer has (the component's
``../core/*.js`` and ``../../vendor/marked`` imports resolve unchanged), so a re-vendor is this script and nothing else.
VENDOR.json says which commit; its manifest hash is the version in the page's module URLs (vibetracks/home/vendor.py), and
tests/test_rollups.py holds every file to its hash. WHY these files and no more: the import closure of bb-needs-you.js
(``FILES``), plus the Feedback tab's view file; the rest of the viewer draws a box's own page, which the box serves itself.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import shutil
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[1]
TARGET = ROOT / "vibetracks" / "home" / "static" / "vendor" / "blackbox-viewer"
DEFAULT_REPO = pathlib.Path("/home/bam/blackbox_agent")
#: bb-needs-you.js and everything it imports (read from the import lines at the frozen ref), the Feedback tab's views,
#: and the licences. Paths are the viewer's own, under viewer/.
FILES = (
    "src/components/bb-needs-you.js",
    "src/components/bb-needs-you.schema.js",
    "src/core/element.js",
    "src/core/registry.js",
    "src/core/validate.js",
    "src/core/inline.js",
    "src/core/slices.js",
    "src/core/settings.js",
    "src/core/context.js",
    "src/core/tokens.js",
    "vendor/marked/marked.esm.js",
    "vendor/marked/LICENSE.md",
    "pages/site/feedback.base",
)
LICENSE = "package/LICENSE"


def git(repo: pathlib.Path, *args: str, binary: bool = False):
    out = subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)
    return out.stdout if binary else out.stdout.decode("utf-8").strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", type=pathlib.Path, default=DEFAULT_REPO)
    parser.add_argument("--ref", default="main")
    args = parser.parse_args()
    commit = git(args.repo, "rev-parse", args.ref)
    blobs = {name: git(args.repo, "show", f"{commit}:viewer/{name}", binary=True) for name in FILES}
    blobs["LICENSE"] = git(args.repo, "show", f"{commit}:{LICENSE}", binary=True)
    if TARGET.exists():
        shutil.rmtree(TARGET)
    files = {}
    for name, data in sorted(blobs.items()):
        path = TARGET / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        files[name] = hashlib.sha256(data).hexdigest()
    manifest = json.dumps({"files": files}, indent=1, sort_keys=True) + "\n"
    (TARGET / "manifest.json").write_text(manifest, encoding="utf-8")
    (TARGET / "VENDOR.json").write_text(json.dumps({
        "repo": str(args.repo), "ref": args.ref, "commit": commit,
        "subject": git(args.repo, "log", "-1", "--format=%s", commit),
        "copied": "git show <commit>:viewer/<path> for each file (the import closure of bb-needs-you.js and the Feedback "
                  "tab's feedback.base), at the viewer's own layout",
        "manifest_sha256": hashlib.sha256(manifest.encode("utf-8")).hexdigest(), "files": len(files),
        "license": "MIT (blackbox_agent package/LICENSE); marked: MIT (vendor/marked/LICENSE.md)"}, indent=1) + "\n",
        encoding="utf-8")
    print(f"vendored blackbox_agent {commit[:7]} ({len(files)} files) into {TARGET}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
