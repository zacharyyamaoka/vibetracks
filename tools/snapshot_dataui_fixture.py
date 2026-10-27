#!/usr/bin/env python3
"""Freeze two REAL tracks for the data-ui KPI head's checks (docs/peps/0013 §5), into a local folder outside git:

    python3 /home/bam/vibetracks/tools/snapshot_dataui_fixture.py [--out DIR] [--tracks data-ui,objectdb]

Default DIR: ~/.cache/vibetracks/dataui-real. Reads, never writes: the owner bundle (~/.vibetracks/bundle) and the
spaces under ~/vt. Writes DIR/bundle/ (bundle.json, state.json cut to the chosen tracks, tracks/<id>.json),
DIR/spaces/<space>/ (space.yaml, the tracks' notes, and each producer folder's kpi_catalog.json, kpi_series.jsonl and
runs_table.jsonl; never items/ or media), and DIR/context.json (the host, the person, the spaces: what `vt serve` needs
to serve it with --no-tick).

WHY outside git: fixtures/README.md, this repo is public and holds synthetic data only. Real numbers stay on this
machine; the checks that read them say SKIP when the folder is absent (tests/test_dataui_contract.py,
tests/browser/track_kpis_dataui.mjs), and the committed checks run on the synthetic fixture.
WHY consistent or refused: a producer can write between this tool's reads of the bundle and of its files. Each track
file's latest of every L0/L1 KPI must be a row of the copied series at that time with that value; a mismatch retries
(up to 5 times), then refuses.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

HOME = Path.home()
BUNDLE = HOME / ".vibetracks" / "bundle"
VT = HOME / "vt"
FILES = ("kpi_catalog.json", "kpi_series.jsonl", "runs_table.jsonl")


def ref_path(ref: str) -> tuple[str, str]:
    """`f/<space>/self/<path>` -> (space, path)."""
    parts = ref.split("/", 3)
    if len(parts) != 4 or parts[0] != "f" or parts[2] != "self":
        raise SystemExit(f"snapshot: an unexpected ref {ref!r} (only f/<space>/self/<path> is copied)")
    return parts[1], parts[3]


def parsed(t: str) -> float:
    from datetime import datetime
    return datetime.fromisoformat(t.replace("Z", "+00:00")).timestamp()


def copy_once(out: Path, ids: list[str]) -> list[str]:
    if out.exists():
        shutil.rmtree(out)
    (out / "bundle" / "tracks").mkdir(parents=True)
    state = json.loads((BUNDLE / "state.json").read_text(encoding="utf-8"))
    state["tracks"] = [t for t in state["tracks"] if t["id"] in ids]
    shutil.copyfile(BUNDLE / "bundle.json", out / "bundle" / "bundle.json")
    (out / "bundle" / "state.json").write_text(json.dumps(state, indent=1) + "\n", encoding="utf-8")
    spaces, problems = set(), []
    for tid in ids:
        doc = json.loads((BUNDLE / "tracks" / f"{tid}.json").read_text(encoding="utf-8"))
        (out / "bundle" / "tracks" / f"{tid}.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
        refs = doc.get("refs") or {}
        wanted = [refs["note"]] if refs.get("note") else []
        for k in refs.get("kpi") or []:
            wanted += [k[x] for x in ("catalog", "series", "runs") if k.get(x)]
        series_rows = []
        for ref in wanted:
            space, rel = ref_path(ref)
            spaces.add(space)
            src = VT / space / rel
            dst = out / "spaces" / space / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.exists():
                shutil.copyfile(src, dst)
                if rel.endswith("kpi_series.jsonl"):
                    series_rows += [json.loads(line) for line in dst.read_text(encoding="utf-8").splitlines() if line.strip()]
        for k in doc.get("kpis") or []:
            latest = k.get("latest") or {}
            if k.get("level") not in (0, 1) or latest.get("value") is None:
                continue
            hit = [p for p in series_rows if p.get("kpi") == k["id"] and not p.get("slice")
                   and abs(parsed(p["t"]) - parsed(latest["t"])) < 1 and p.get("value") == latest["value"]]
            if not hit:
                problems.append(f"{tid}/{k['id']}: latest {latest['value']} at {latest['t']} is not a row of the copied series")
    for space in spaces:
        (out / "spaces" / space).mkdir(parents=True, exist_ok=True)
        shutil.copyfile(VT / space / "space.yaml", out / "spaces" / space / "space.yaml")
    zach = (VT / "zach" / "space.yaml").read_text(encoding="utf-8")
    host = next(line.split("[", 1)[1].split("]", 1)[0].strip() for line in zach.splitlines() if line.startswith("owner_hosts"))
    person = next(line.split(":", 1)[1].strip() for line in zach.splitlines() if line.startswith("owner:"))
    (out / "context.json").write_text(json.dumps({"tracks": ids, "spaces": sorted(spaces), "host": host, "person": person,
                                                  "taken": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, indent=1) + "\n")
    return problems


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=HOME / ".cache" / "vibetracks" / "dataui-real")
    parser.add_argument("--tracks", default="data-ui,objectdb")
    args = parser.parse_args(argv)
    ids = [x.strip() for x in args.tracks.split(",") if x.strip()]
    for attempt in range(5):
        problems = copy_once(args.out, ids)
        if not problems:
            print(f"snapshot: {', '.join(ids)} -> {args.out}")
            return 0
        time.sleep(2)
    print("snapshot: refused, the bundle and its producer files disagree:\n  " + "\n  ".join(problems), file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
