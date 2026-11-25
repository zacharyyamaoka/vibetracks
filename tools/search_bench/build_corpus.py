"""PEP 0031 §3's bench corpus, from the boxes of this machine's tree (read-only), into the current folder:

    catalog.json   what the quick switch matches: every track, its dashboard tabs, every file (title, path) and heading
    lines.json     every line of every file (the full-text comparison)

Run from an empty scratch folder holding the five libraries (README in this folder's bench.mjs):

    python3 /home/bam/vibetracks/tools/search_bench/build_corpus.py [~/.vibetracks/tree.json]

A box's files are its Markdown as git lists it (tracked and untracked, not ignored), without vendored copies and licence
rolls, as core/search.py reads them. Results of 2026-11-25: results-2026-11-25.json beside this file.
"""

import json
import os
import re
import subprocess
import sys
from collections import Counter

TREE = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~/.vibetracks/tree.json")
TABS = ["overview", "spec", "feedback", "iterations", "ideas", "agents", "activity", "analysis", "references", "notes"]
HEADING = re.compile(r"^(#{1,3})\s+(.+?)\s*#*\s*$")
LICENCE = re.compile(r"(LICEN[CS]ES?|THIRD[_-]PARTY)", re.I)

catalog, lines = [], []
for t in json.load(open(TREE))["tracks"]:
    folder, tid = os.path.expanduser(t["path"]), t["id"]
    try:
        first = open(os.path.join(folder, "README.md"), encoding="utf-8", errors="replace").read().splitlines()
        title = next((line[2:].strip() for line in first if line.startswith("# ")), tid)
    except OSError:
        title = tid
    catalog.append({"id": f"track:{tid}", "kind": "track", "title": title, "track": tid, "trackTitle": title})
    for tab in TABS:
        catalog.append({"id": f"tab:{tid}:{tab}", "kind": "tab", "title": tab.capitalize(), "track": tid, "trackTitle": title})
    out = subprocess.run(["git", "-C", folder, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "*.md"],
                         capture_output=True, text=True).stdout
    for rel in sorted({x for x in out.split("\0") if x}):
        parts = rel.split("/")
        if any(p in ("vendor", "node_modules") for p in parts[:-1]) or LICENCE.match(parts[-1]):
            continue
        try:
            text = open(os.path.join(folder, rel), encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        file_title = None
        for n, line in enumerate(text.split("\n"), 1):
            lines.append({"id": f"{tid}/{rel}:{n}", "track": tid, "file": rel, "line": n, "text": line})
            m = HEADING.match(line)
            if m:
                if file_title is None and m.group(1) == "#":
                    file_title = m.group(2)
                catalog.append({"id": f"h:{tid}/{rel}:{n}", "kind": "heading", "title": m.group(2), "file": rel, "line": n,
                                "track": tid, "trackTitle": title})
        catalog.append({"id": f"file:{tid}/{rel}", "kind": "file", "title": file_title or rel, "file": rel, "track": tid,
                        "trackTitle": title})
json.dump(catalog, open("catalog.json", "w"))
json.dump(lines, open("lines.json", "w"))
print(len(catalog), dict(Counter(c["kind"] for c in catalog)), "lines", len(lines))
