"""Writes the COMMITTED synthetic fixture for <vt-pivot> and the hover cards (lane P, Oct 14; docs/peps/0005):

    fixtures/synthetic/pivot-runs.json      ~3,000 vt-run/1 rows: 12 models in 4 families x 24 envs in 5 tiers
    fixtures/synthetic/facets.json          the GET ../kpi/facets answer: {facet: {id: vt-facet-catalog/1 entry}}
    fixtures/synthetic/facet-media/*.png    one small illustrative image per entry (a few left out on purpose)
    fixtures/synthetic/pages/*.html         self-contained interactive "model pages" (a slider), for the iframe path,
                                            and envs.html, ONE page every env shares (a section per env: #env-<slug>)

    python3 /home/bam/vibetracks/storybook/scripts/make_pivot_fixture.py

Entries carry `facts` (short key -> value pairs, some null or nested, as the real catalogs do: grasp_bench
model_pages README) and image / page may be null, so the cards meet every shape the real catalogs have.
Everything is made up and seeded, so a rebuild gives the same bytes. Names are invented: no real model is credited
with a made-up number. Metrics are additive (attempts, successes, compute_s_sum), never means (docs/peps/0005).
Some model x env cells are never run, on purpose: the pivot must show them as "not measured", never 0. Each run also
carries a seed (s00..s19), a facet wide enough to scroll a maximized pivot sideways.
The PNGs come from a stdlib writer (zlib + struct): no Pillow, no binary tooling.
"""
from __future__ import annotations

import json
import math
import random
import struct
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "fixtures" / "synthetic"
MEDIA = OUT / "facet-media"
PAGES = OUT / "pages"
SEED = 20261014
N_RUNS = 3000

FAMILIES = [  # (group label, colour, per-attempt compute seconds, skill)
    ("Heuristic", (122, 132, 150), 0.25, 0.42),
    ("Conv net", (64, 120, 200), 0.7, 0.58),
    ("Point transformer", (70, 160, 120), 1.6, 0.68),
    ("Diffusion", (180, 110, 70), 3.2, 0.74),
]
MODELS = [  # (id, title, family index, skill delta, summary)
    ("heur-a", "Heuristic A", 0, -0.04, "Picks the top-most surface point and approaches along its normal. No learning at all, so it is the floor every other model has to beat."),
    ("heur-b", "Heuristic B", 0, 0.0, "Fits an oriented box to each object's points and grasps across the short side. Fast and predictable; it fails on anything that is not box-shaped."),
    ("heur-c", "Heuristic C", 0, 0.03, "Heuristic B plus a suction fallback when no antipodal pair is found. The fallback rescues flat items like cards and lids."),
    ("conv-s", "Conv S", 1, -0.03, "A small convolutional network scores grasp candidates on a depth image. Trained on 40k synthetic grasps."),
    ("conv-m", "Conv M", 1, 0.0, "The medium conv scorer, with a second head that predicts grasp width. Drag the slider on its page to see how the quality map moves with the gripper angle."),
    ("conv-l", "Conv L", 1, 0.04, "The large conv scorer, trained on four times the data of Conv M. Slower per attempt, and the gain shows up mostly in clutter."),
    ("ptx-s", "Point-T S", 2, -0.03, "A point-cloud transformer that proposes 6-DoF grasps directly. The small variant runs on a quarter of the points."),
    ("ptx-m", "Point-T M", 2, 0.01, "The medium point transformer. It is the current reference model on this synthetic bench, so new models are compared with it first."),
    ("ptx-l", "Point-T L", 2, 0.03, "The large point transformer with test-time refinement of each grasp. This summary is deliberately long so the hover card has to deal with it: it should wrap calmly, keep its image in a fixed box, and never clip the text without an ellipsis and a way to read the rest on the model page."),
    ("diff-s", "Diffusion S", 3, -0.02, "A small diffusion policy that denoises a grasp pose from noise in 8 steps. Good coverage of multi-modal grasps."),
    ("diff-m", "Diffusion M", 3, 0.01, "The medium diffusion policy, 16 denoising steps. More accurate, and twice the compute of the small one."),
    ("diff-l", "Diffusion L", 3, 0.04, "The large diffusion policy, 32 steps. The best success rate on hard tiers, at the highest compute per attempt."),
]
TIERS = [  # (id, title, difficulty, colour)
    ("T0", "Tabletop basics", 0.0, (225, 232, 240)),
    ("T1", "Clutter", 0.08, (226, 236, 222)),
    ("T2", "Deformables", 0.16, (240, 230, 214)),
    ("T3", "Mixed waste", 0.25, (236, 222, 226)),
    ("T4", "Adversarial", 0.36, (228, 222, 238)),
]
ENVS = [  # (id, tier index, title)
    ("t0/single-box", 0, "Single box"), ("t0/two-boxes", 0, "Two boxes"), ("t0/cylinder", 0, "Cylinder"),
    ("t0/flat-card", 0, "Flat card"), ("t0/mug", 0, "Mug"),
    ("t1/bin-5", 1, "Bin of 5"), ("t1/bin-10", 1, "Bin of 10"), ("t1/bin-20", 1, "Bin of 20"),
    ("t1/stacked", 1, "Stacked"), ("t1/occluded", 1, "Occluded"),
    ("t2/cloth", 2, "Cloth"), ("t2/bag", 2, "Plastic bag"), ("t2/foam", 2, "Foam"), ("t2/cable", 2, "Cable"),
    ("t2/sponge", 2, "Sponge"),
    ("t3/cans", 3, "Cans"), ("t3/bottles", 3, "Bottles"), ("t3/cartons", 3, "Cartons"), ("t3/film", 3, "Film"),
    ("t3/mixed", 3, "Mixed stream"),
    ("t4/glass", 4, "Glass"), ("t4/reflective", 4, "Reflective"), ("t4/tiny", 4, "Tiny parts"),
    ("t4/moving", 4, "Moving belt"),
]
#: (model id prefix or id, tier index or env id) pairs never run: the "not measured" cells.
NEVER = [("heur-", 4), ("heur-a", 3), ("diff-l", "t2/cable"), ("conv-s", "t4/moving"), ("ptx-s", "t4/glass")]
NO_IMAGE = {"heur-b", "t4/moving", "t2/sponge"}
PAGED = {"conv-m": "conv-m.html", "ptx-m": "ptx-m.html"}


def png(width: int, height: int, pixel) -> bytes:
    """A truecolour PNG from pixel(x, y) -> (r, g, b)."""
    raw = b"".join(b"\x00" + bytes(c for x in range(width) for c in pixel(x, y)) for y in range(height))
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def mix(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def model_image(index: int, family: int) -> bytes:
    """A layered-network glyph: columns of nodes, one more column per size step, in the family's colour."""
    colour = FAMILIES[family][1]
    layers = 2 + index % 3 + family
    nodes = [[(24 + layer * (112 / max(1, layers - 1)), 22 + node * (56 / (2 + layer % 2))) for node in range(3 + layer % 2)]
             for layer in range(layers)]
    edges = [(a, b) for left, right in zip(nodes, nodes[1:]) for a in left for b in right]
    def near(x, y, a, b):
        (ax, ay), (bx, by) = a, b
        t = max(0.0, min(1.0, ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / ((bx - ax) ** 2 + (by - ay) ** 2)))
        return (x - ax - t * (bx - ax)) ** 2 + (y - ay - t * (by - ay)) ** 2 < 0.5
    def pixel(x, y):
        bg = (246, 247, 249)
        if any((x - cx) ** 2 + (y - cy) ** 2 < 36 for column in nodes for cx, cy in column):
            return colour
        if any(near(x, y, a, b) for a, b in edges):
            return mix(bg, colour, 0.4)
        return bg
    return png(160, 100, pixel)


def env_image(index: int, tier: int) -> bytes:
    """A bin seen from above: more, smaller, more varied objects as the tier gets harder."""
    rng = random.Random(SEED + index)
    bg = TIERS[tier][3]
    blobs = [(rng.uniform(20, 140), rng.uniform(18, 82), rng.uniform(6, 16 - tier * 2), rng.choice(FAMILIES)[1])
             for _ in range(2 + tier * 3)]
    def pixel(x, y):
        if x < 6 or x > 153 or y < 6 or y > 93:
            return (120, 124, 130)
        for bx, by, radius, colour in blobs:
            if (x - bx) ** 2 + ((y - by) * 1.2) ** 2 < radius ** 2:
                return colour
        return bg
    return png(160, 100, pixel)


MODEL_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · how it works</title>
<style>
  :root {{ color-scheme: light dark; font: 14px/1.5 system-ui, sans-serif; }}
  body {{ margin: 0; padding: 20px 24px; max-width: 720px; }}
  h1 {{ font-size: 18px; margin: 0 0 4px; }} p {{ margin: 0 0 12px; color: GrayText; }}
  label {{ display: flex; gap: 12px; align-items: center; margin: 12px 0; }}
  canvas {{ width: 100%; height: auto; border-radius: 6px; background: Canvas; box-shadow: 0 0 0 1px rgba(127,127,127,.3); }}
  output {{ font-variant-numeric: tabular-nums; min-width: 9ch; }}
</style></head>
<body>
<h1>{title}: how a grasp gets its score</h1>
<p>Synthetic illustration. Drag the gripper angle: the model scores every candidate on the depth image, and the
best one wins. The quality curve below is what the network "sees" for one object.</p>
<label for="angle">Gripper angle <input id="angle" type="range" min="0" max="180" value="40"> <output id="out">40°</output></label>
<canvas id="plot" width="640" height="220" aria-label="Grasp quality versus gripper angle"></canvas>
<script>
  const angle = document.getElementById('angle'), out = document.getElementById('out'), canvas = document.getElementById('plot');
  const g = canvas.getContext('2d');
  const quality = (a) => 0.5 + 0.45 * Math.cos((a - 90) * Math.PI / 90) * Math.exp(-((a - {peak}) ** 2) / 1800);
  function draw() {{
    const a = +angle.value; out.textContent = a + '° · q=' + quality(a).toFixed(2);
    g.clearRect(0, 0, 640, 220); g.strokeStyle = '#2a78d6'; g.lineWidth = 2; g.beginPath();
    for (let x = 0; x <= 180; x++) {{ const px = 20 + x * 600 / 180, py = 200 - quality(x) * 180; x ? g.lineTo(px, py) : g.moveTo(px, py); }}
    g.stroke(); const px = 20 + a * 600 / 180, py = 200 - quality(a) * 180;
    g.fillStyle = '#d03b3b'; g.beginPath(); g.arc(px, py, 6, 0, 7); g.fill();
  }}
  angle.addEventListener('input', draw); draw();
</script>
</body></html>
"""


ENVS_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Environments</title>
<style>:root {{ color-scheme: light dark; font: 14px/1.5 system-ui, sans-serif; }} body {{ margin: 0; padding: 20px 24px; max-width: 720px; }}
section {{ padding: 12px 0; border-top: 1px solid rgba(127,127,127,.3); }} section:target {{ background: rgba(42,120,214,.12); }}
h1 {{ font-size: 18px; }} h2 {{ font-size: 15px; margin: 0 0 4px; }} p {{ margin: 0; color: GrayText; }}</style></head>
<body><h1>Environments (synthetic)</h1>
{sections}
</body></html>
"""


def slug(facet: str, entry_id: str) -> str:
    return f"{facet}-{entry_id.replace('/', '-').replace('.', '-')}"


def runs(rng: random.Random) -> list[dict]:
    skipped = lambda model, env_index: any(  # noqa: E731
        (model.startswith(prefix) if prefix.endswith("-") else model == prefix)
        and (ENVS[env_index][1] == where if isinstance(where, int) else ENVS[env_index][0] == where)
        for prefix, where in NEVER)
    pairs = [(m, e) for m in range(len(MODELS)) for e in range(len(ENVS)) if not skipped(MODELS[m][0], e)]
    start = datetime(2026, 9, 1, 9, 0, tzinfo=timezone(timedelta(hours=-7)))
    rows = []
    for number in range(N_RUNS):
        m, e = rng.choice(pairs)
        model_id, _, family, delta, _ = MODELS[m]
        env_id, tier, _ = ENVS[e]
        skill = FAMILIES[family][3] + delta - TIERS[tier][2] - (e % 5) * 0.012 + rng.gauss(0, 0.05)
        p = min(0.98, max(0.02, skill))
        attempts = rng.randint(20, 120)
        successes = sum(rng.random() < p for _ in range(attempts))
        per_attempt = FAMILIES[family][2] * (1 + 0.2 * (m % 3)) * (1 + 0.15 * tier) * math.exp(rng.gauss(0, 0.12))
        rows.append({
            "schema": "vt-run/1", "run_id": f"r-{number + 1:05d}",
            "t": (start + timedelta(minutes=round(number * 21.1))).isoformat(),
            "facets": {"model": model_id, "env": env_id, "tier": TIERS[tier][0], "bench_version": "v5" if number < 1800 else "v5.2",
                       "seed": f"s{number % 20:02d}"},
            "metrics": {"attempts": attempts, "successes": successes, "compute_s_sum": round(attempts * per_attempt, 3)},
        })
    return rows


def main() -> None:
    rng = random.Random(SEED)
    for folder in (MEDIA, PAGES):
        folder.mkdir(parents=True, exist_ok=True)
    facets: dict[str, dict[str, dict]] = {"model": {}, "env": {}}
    for index, (model_id, title, family, _, summary) in enumerate(MODELS):
        facts = {"input": ["none", "depth", "point cloud", "rgb-d"][family], "output": "planar" if family < 2 else "6-DoF",
                 "trains": family > 0, "params": f"{(index + 1) * 3}M",
                 "best_cell": {"env": "t0/mug", "x": 0.9} if family == 3 else None, "notes": None}
        if model_id == "ptx-l":
            facts.update({"licence": "synthetic", "rank": 1})
        entry = {"id": model_id, "family": FAMILIES[family][0], "title": title, "summary": summary,
                 "image": None, "page": None, "order": index + 1, "group": FAMILIES[family][0], "facts": facts}
        if model_id not in NO_IMAGE:
            (MEDIA / f"{model_id}.png").write_bytes(model_image(index, family))
            entry["image"] = f"facet-media/{model_id}.png"
        if model_id in PAGED:
            peak = 60 + 10 * index
            (PAGES / PAGED[model_id]).write_text(MODEL_PAGE.format(title=title, peak=peak))
            entry["page"] = f"pages/{PAGED[model_id]}"
        facets["model"][model_id] = entry
    for index, (env_id, tier, title) in enumerate(ENVS):
        tier_id, tier_title = TIERS[tier][0], TIERS[tier][1]
        entry = {"id": env_id, "family": tier_title, "title": title,
                 "summary": f"{title}, a tier {tier_id} ({tier_title.lower()}) scene. Synthetic: {2 + tier * 3} objects in one bin, seen from above.",
                 "image": None, "page": "pages/envs.html", "order": index + 1, "group": tier_id,
                 "facts": {"tier": tier, "sensor": "none" if tier == 0 else "depth camera", "objects": 2 + tier * 3,
                           "protocol": {"episodes": 200}, "state": None if tier == 4 else "measured"}}
        if env_id not in NO_IMAGE:
            safe = env_id.replace("/", "--")
            (MEDIA / f"{safe}.png").write_bytes(env_image(index, tier))
            entry["image"] = f"facet-media/{safe}.png"
        facets["env"][env_id] = entry
    sections = "\n".join(f'<section id="{slug("env", e["id"])}"><h2>{e["title"]} <code>{e["id"]}</code></h2><p>{e["summary"]}</p></section>'
                          for e in facets["env"].values())
    (PAGES / "envs.html").write_text(ENVS_PAGE.format(sections=sections))
    (OUT / "facets.json").write_text(json.dumps(facets, indent=1) + "\n")
    rows = runs(rng)
    (OUT / "pivot-runs.json").write_text("[\n" + ",\n".join(json.dumps(row, separators=(",", ":")) for row in rows) + "\n]\n")
    print(f"{len(rows)} runs, {len(facets['model'])} models, {len(facets['env'])} envs -> {OUT}")


if __name__ == "__main__":
    main()
