"""The landing stories' layouts (PEP 0014): a synthetic vibe-kpi-layout resolved by vt state's own resolver.

    python3 storybook/scripts/make_overview_fixture.py           (writes storybook/fixtures/overview/t-claim.json)
    python3 storybook/scripts/make_overview_fixture.py --check   (exit 1 when the committed copy differs from a fresh one)

The page stories (stories/pages/TrackOverview.stories.js) put these into t-claim's track file the way vt state writes
them, so a story never shows an arrangement vt state would not compute: `kpi_layout` is core/kpi_layout.resolve over
the committed synthetic bundle's own kpis[], and `proposal` is an agent's open proposal of another order, resolved the
same way (kpi_layout_proposals). Synthetic only: t-claim's four KPIs and one id no producer writes.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from vibetracks.core import kpi_layout  # noqa: E402

TRACK = REPO / "storybook" / "fixtures" / "bundle" / "tracks" / "t-claim.json"
OUT = REPO / "storybook" / "fixtures" / "overview" / "t-claim.json"

#: The note's value: success rate first (the hero: not the headline, sppm, which comes second), a KPI no producer writes
#: yet, a sub-group, and compute_p95_s left out (it shows in Other).
LAYOUT = {
    "hero": 1,
    "groups": [
        {"title": "Throughput", "note": "what the bench is for",
         "kpis": ["success_rate", "sppm", {"id": "picks_per_hour", "title": "Picks per hour", "note": "ideally high"}]},
        {"title": "Speed", "groups": [{"title": "Compute", "kpis": ["compute_mean_s"]}]},
    ],
}
#: An agent's proposal: another order, two heroes, one group.
PROPOSAL = {"hero": 2, "groups": [{"title": "Everything", "kpis": ["compute_p95_s", "compute_mean_s", "sppm", "success_rate"]}]}
BY = {"person": "owner@example.com", "agent": "claude-code", "sid": "claude-code:fixture-agent", "model": "claude-opus-5-5"}


def build() -> str:
    doc = json.loads(TRACK.read_text(encoding="utf-8"))
    folders = [("producers/syn", "Synthetic grasp bench (fixture)")]
    out = {
        "value": LAYOUT,
        "kpi_layout": kpi_layout.resolve(LAYOUT, doc["kpis"], folders, "note"),
        "proposal": {"record": "rec-fixture-layout-1", "key": "vibe-kpi-layout", "value": PROPOSAL, "by": BY,
                     "ts": "2026-10-09T18:30:00Z", "layout": kpi_layout.resolve(PROPOSAL, doc["kpis"], folders, "proposal")},
    }
    return json.dumps(out, indent=1, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    text = build()
    if args.check:
        same = OUT.is_file() and OUT.read_text(encoding="utf-8") == text
        print("overview fixture: " + ("up to date" if same else f"{OUT} differs from a fresh resolve; run without --check"))
        return 0 if same else 1
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8")
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
