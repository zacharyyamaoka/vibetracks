#!/usr/bin/env python3
"""Write the KPI stories' synthetic fixtures from the committed vt-kpi/1 fixture, through the real read API.

    python3 storybook/scripts/make_kpi_fixtures.py      (from the repo root, after scripts/make_kpi_fixture.py)

Every answer below is what ``vibetracks.kpi.api.handle`` returns for a temporary workspace whose notes bind
``tests/fixtures/kpi/synthetic`` (track ``syn``) and ``tests/fixtures/kpi/ruckig_history_sample.jsonl`` (track
``ruck``), so a story renders exactly the documents the live page reads. Two rewrites keep the files portable and
public-safe: absolute paths become repo-relative, and each ``../media?…`` URL becomes ``kpi-media/<file>`` (the stories
map that to the PNG copied beside it).

Writes ``storybook/fixtures/synthetic/kpi-doc.syn.json``, ``kpi-doc.ruck.json``, ``kpi-api.syn.json`` (runs, items and
slices for the last two builds, keyed by query, and ``runs?all``: every run, which the stories filter for a run-strip
pick) and ``storybook/fixtures/synthetic/kpi-media/*.png``.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from vibetracks.kpi.api import handle  # noqa: E402

FIXTURE = REPO / "tests" / "fixtures" / "kpi" / "synthetic"
RUCKIG = REPO / "tests" / "fixtures" / "kpi" / "ruckig_history_sample.jsonl"
OUT = REPO / "storybook" / "fixtures" / "synthetic"
MEDIA = re.compile(r"\.\./media\?track=[^&\"]+&path=([^\"\\]+)")


def portable(text: str) -> str:
    def media(match: re.Match) -> str:
        name = Path(unquote(match.group(1))).name
        return f"kpi-media/{name}"

    text = MEDIA.sub(media, text)
    return text.replace(str(REPO) + "/", "").replace(str(REPO), ".")


def call(route: str, **query: str) -> dict:
    status, _, body = handle("GET", route, {k: [v] for k, v in query.items()}, {})
    data = json.loads(b"".join(body))
    if status != 200:
        raise SystemExit(f"{route} {query}: {status} {data}")
    return json.loads(portable(json.dumps(data, ensure_ascii=False)))


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        space = Path(tmp) / "workspace"
        (space / "tracks").mkdir(parents=True)
        for name in ("Agent work.vtdash", "Work tracks.vibetrack"):
            shutil.copy(REPO / "workspace" / name, space / name)
        for track_id, kpi in (("syn", str(FIXTURE)), ("ruck", f"ruckig-history:{RUCKIG}")):
            (space / "tracks" / f"{track_id}.md").write_text(
                f"---\nvibe-track: activity\nvibe-id: {track_id}\nvibe-title: {track_id}\nvibe-kpi: {json.dumps(kpi)}\n---\n",
                encoding="utf-8")
        os.environ["VIBETRACKS_WORKSPACE"] = str(space)
        OUT.mkdir(parents=True, exist_ok=True)
        doc = call("/doc", track="syn")
        (OUT / "kpi-doc.syn.json").write_text(json.dumps(doc, ensure_ascii=False) + "\n", encoding="utf-8")
        (OUT / "kpi-doc.ruck.json").write_text(json.dumps(call("/doc", track="ruck"), ensure_ascii=False) + "\n", encoding="utf-8")
        # every run (lane K2): the stories answer a run-strip pick (by id, or a brushed from~to) by filtering these
        api: dict[str, dict] = {"runs?all": call("/runs", track="syn")}
        builds = sorted({p["t"] for p in doc["series"] if p["kpi"] == "sppm" and (p.get("labels") or {}).get("role") != "reference"})
        for t in builds[-2:]:
            point = next(p for p in doc["series"] if p["kpi"] == "sppm" and p["t"] == t and not p.get("slice"))
            ids = ",".join(point["source"]["run_ids"])
            api[f"runs?ids={ids}"] = call("/runs", track="syn", ids=ids)
            for run_id in point["source"]["run_ids"]:
                api[f"runs?ids={run_id}"] = call("/runs", track="syn", ids=run_id)
                api[f"items?run={run_id}"] = call("/items", track="syn", run=run_id, limit="200")
            for kpi in ("sppm", "success_rate", "compute_mean_s"):
                api[f"slice?kpi={kpi}&ids={ids}"] = call("/slice", track="syn", kpi=kpi, ids=ids)
                for by in ("env", "tier", "object_class"):
                    api[f"slice?kpi={kpi}&by={by}&ids={ids}"] = call("/slice", track="syn", kpi=kpi, by=by, ids=ids)
        (OUT / "kpi-api.syn.json").write_text(json.dumps(api, ensure_ascii=False) + "\n", encoding="utf-8")
        media = OUT / "kpi-media"
        if media.exists():
            shutil.rmtree(media)
        shutil.copytree(FIXTURE / "media", media)
    print(f"wrote {OUT}/kpi-*.json and {media}")


if __name__ == "__main__":
    main()
