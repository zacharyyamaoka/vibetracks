"""RobotDx classic page's performance bench, published as a ``vt-kpi/1`` producer folder (the RobotDx track).

    python3 -m vibetracks.benches.robotdx_classic                       # io-diagnostics main -> ~/vt/zach/producers/robotdx-classic
    python3 -m vibetracks.benches.robotdx_classic --folder bench/classic --out /tmp/producer

Zach, 2026-10-29: "being able to not lag out and stay current even under load from lots of data is super important ...
One metric I think is like how far behind the actual time stamp are you running. ideally its real time."

The headline is **lag behind real time under load** (``lag_p95_loaded_ms``, p95, lower is better): the page's clock
minus the newest ``emitted`` stamp the page has painted, sampled every animation frame while the fixture host streams
at its loaded rate. Real time is 0; the target is under 250 ms. Three gates sit beside it (long tasks, frame time,
"heard" label jitter) because a page can hold its lag by dropping frames.

Where the numbers come from: ``bench/classic/<date>-<sha>-<label>.json`` on io-diagnostics **main**, written by that
repo's ``tools/bench_classic.js``. The newest file is the reading. Until one exists the folder holds the catalog and no
points, so the page says "no reading yet": null, never a made-up 0 (PEP 0011 §2.2).

WHY the schema read is one table (``FIELDS``): ``tools/bench_classic.js`` was still a draft when this was written, so
this is the one place to change when its output moves. A bench file is read as
``{"sha", "label", "t"?, "results": [{"mode": "idle" | "loaded", <fields>}, ...]}``; a top-level ``"loaded": {...}`` /
``"idle": {...}`` object is read the same way (the shape the request named). ``t`` (RFC 3339) is optional: without it the
run's time is the file name's date at 00:00 UTC, because file modification times are never read (PEP 0011 §1).

WHY a publisher in vibetracks and not in io-diagnostics: it reads only that repo's committed output, so it needs
nothing from the bench's lane, and the catalog (what is measured, its gates and target) is the track's declaration,
versioned here and tested here. Stdlib only, like the other readers in ``vibetracks/benches``.
"""

from __future__ import annotations

import argparse
import json
import operator
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

DEFAULT_REPO = "/home/bam/io-diagnostics"
DEFAULT_REF = "main"
DEFAULT_OUT = "~/vt/zach/producers/robotdx-classic"
BENCH_DIR = "bench/classic"
BENCH_VERSION = "robotdx-classic-bench/1"
HEADLINE = "lag_p95_loaded_ms"

#: kpi id -> (run mode, path inside that run, divisor to the KPI's unit). THE schema this module reads.
FIELDS: dict[str, tuple[str, tuple[str, ...], float]] = {
    "lag_p95_loaded_ms": ("loaded", ("lag_ms", "p95"), 1),
    "long_tasks_per_min_loaded": ("loaded", ("long_tasks_per_min",), 1),
    "frame_p95_loaded_ms": ("loaded", ("frame_ms", "p95"), 1),
    "heard_jitter_p95_loaded_ms": ("loaded", ("heard", "jitter_ms", "p95"), 1),
    "lag_p95_idle_ms": ("idle", ("lag_ms", "p95"), 1),
    "lag_p50_loaded_ms": ("loaded", ("lag_ms", "p50"), 1),
    "lag_max_loaded_ms": ("loaded", ("lag_ms", "max"), 1),
    "blocked_ms_loaded": ("loaded", ("blocked_ms",), 1),
    "sse_kb_per_min_loaded": ("loaded", ("sse_bytes_per_min",), 1000),
    "heap_growth_mb_loaded": ("loaded", ("heap", "growth"), 1_000_000),
}

#: (gate id, its KPI, comparison, bound, title). Zach's four: lag under 250 ms; no long task (over 50 ms) in steady
#: state; frame p95 under 33 ms; "heard" jitter p95 under 150 ms. ``order`` is the rung ladder: lag first.
GATES: tuple[tuple[str, str, str, float, str], ...] = (
    ("lag_under_250ms", "lag_p95_loaded_ms", "<", 250, "Lag p95 under load is under 250 ms"),
    ("no_long_tasks", "long_tasks_per_min_loaded", "<=", 0, "No long task (over 50 ms) per minute in steady state"),
    ("frame_under_33ms", "frame_p95_loaded_ms", "<", 33, "Frame time p95 under load is under 33 ms"),
    ("heard_jitter_under_150ms", "heard_jitter_p95_loaded_ms", "<", 150, '"Heard" label jitter p95 is under 150 ms'),
)

_COMPARE: dict[str, Callable[[float, float], bool]] = {"<": operator.lt, "<=": operator.le}
_NAME_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?![0-9])")


def _kpi(kid: str, title: str, unit: str, level: int, parent: str | None, target: float | None, description: str,
         reference: str | None = None) -> dict[str, Any]:
    row: dict[str, Any] = {"id": kid, "title": title, "unit": unit, "direction": "lower", "level": level,
                           "parent": parent, "target": target, "computed_from": "runs", "scale": "linear",
                           "description": description, "facets": []}
    if reference:
        row["reference_lines"] = [{"value": target, "label": reference}]
    return row


def catalog(newest_t: str | None = None) -> dict[str, Any]:
    """The producer's ``kpi_catalog.json``. ``generated_at`` is the newest time in the source, so publishing twice
    gives the same bytes, and it is absent while there is no reading."""

    rows = [
        _kpi(HEADLINE, "Lag behind real time under load (p95)", "ms", 0, None, 250,
             "How far behind the real time stamp the classic page runs while the fixture host streams at its loaded "
             "rate: the page's clock minus the newest `emitted` stamp it has painted, sampled every animation frame. "
             "Real time is 0.", "250 ms: Zach, 2026-10-29"),
        _kpi("long_tasks_per_min_loaded", "Long tasks (over 50 ms) per minute, loaded", "/min", 1, HEADLINE, 0,
             "Main-thread tasks over 50 ms per minute in steady state under load, warm-up excluded.", "0: steady state"),
        _kpi("frame_p95_loaded_ms", "Frame time under load (p95)", "ms", 1, HEADLINE, 33,
             "The interval between animation frames under load, 95th percentile.", "33 ms: 30 fps"),
        _kpi("heard_jitter_p95_loaded_ms", '"Heard" label jitter (p95)', "ms", 1, HEADLINE, 150,
             "How far the \"heard N s ago\" label's ticks land from their 1 s beat, on an unwatched board, 95th "
             "percentile.", "150 ms: Zach, 2026-10-29"),
        _kpi("lag_p95_idle_ms", "Lag behind real time, idle (p95)", "ms", 1, HEADLINE, None,
             "The same lag with no synthetic load: the floor the loaded number is read against."),
        _kpi("lag_p50_loaded_ms", "Lag under load (median)", "ms", 2, HEADLINE, None, "The typical lag under load."),
        _kpi("lag_max_loaded_ms", "Lag under load (worst frame)", "ms", 2, HEADLINE, None,
             "The single worst lag sampled under load."),
        _kpi("blocked_ms_loaded", "Main thread blocked under load", "ms", 2, HEADLINE, None,
             "Total milliseconds in long tasks during the loaded run."),
        _kpi("sse_kb_per_min_loaded", "Live-stream traffic under load", "KB/min", 2, HEADLINE, None,
             "Bytes the page receives over its event stream per minute under load, in thousands."),
        _kpi("heap_growth_mb_loaded", "Heap growth under load", "MB", 2, HEADLINE, None,
             "Used JS heap at the end of the loaded run minus its start (no forced GC), in millions of bytes."),
    ]
    gates = [{"id": gid, "title": title, "bound": {"op": op, "value": bound}, "applies_to": kid, "order": order}
             for order, (gid, kid, op, bound, title) in enumerate(GATES)]
    doc: dict[str, Any] = {
        "schema": "vt-kpi-catalog/1",
        "unit_of_iteration": "run",
        "title": "RobotDx classic page: lag behind real time under load",
        "producer": {"name": "RobotDx tools/bench_classic.js, published by vibetracks.benches.robotdx_classic",
                     "bench_version": BENCH_VERSION, "repo": DEFAULT_REPO, "source": f"{BENCH_DIR}/*.json on main"},
        "gates": gates,
        "kpis": rows,
    }
    if newest_t:
        doc["generated_at"] = newest_t
    return doc


@dataclass
class Reading:
    """One bench file, read: its name, time, code sha and every KPI's value (None where the file has no number)."""

    name: str
    t: str
    sha: str | None
    label: str | None
    values: dict[str, float | None]


@dataclass
class Source:
    """The bench files to read: (file name, text) pairs, from a folder or from a git ref."""

    files: list[tuple[str, str]] = field(default_factory=list)
    where: str = ""

    @classmethod
    def from_folder(cls, folder: Path) -> "Source":
        files = []
        if folder.is_dir():
            for path in sorted(folder.glob("*.json")):
                try:
                    files.append((path.name, path.read_text(encoding="utf-8")))
                except (OSError, UnicodeDecodeError):
                    files.append((path.name, ""))
        return cls(files, str(folder))

    @classmethod
    def from_git(cls, repo: Path, ref: str) -> "Source":
        """``bench/classic/*.json`` as committed on ``ref``, whatever the checkout has out."""

        listed = _git(repo, "ls-tree", "--name-only", ref, f"{BENCH_DIR}/")
        files = []
        for line in (listed or "").splitlines():
            if line.endswith(".json"):
                files.append((Path(line).name, _git(repo, "show", f"{ref}:{line}") or ""))
        return cls(sorted(files), f"{repo}@{ref}:{BENCH_DIR}")


def _git(repo: Path, *args: str) -> str | None:
    try:
        done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def _time_of(name: str, doc: dict[str, Any]) -> str | None:
    stamp = doc.get("t")
    if isinstance(stamp, str):
        try:
            return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(timezone.utc).isoformat()
        except ValueError:
            return None
    match = _NAME_DATE.match(name)
    if match:
        try:
            return datetime(*map(int, match.groups()), tzinfo=timezone.utc).isoformat()
        except ValueError:
            return None
    return None


def _run(doc: dict[str, Any], mode: str) -> dict[str, Any] | None:
    direct = doc.get(mode)
    if isinstance(direct, dict):
        return direct
    for run in doc.get("results") or []:
        if isinstance(run, dict) and run.get("mode") == mode:
            return run
    return None


def _number(run: dict[str, Any] | None, path: tuple[str, ...]) -> float | None:
    node: Any = run
    for key in path:
        node = node.get(key) if isinstance(node, dict) else None
    return float(node) if isinstance(node, (int, float)) and not isinstance(node, bool) else None


def read_file(name: str, text: str) -> Reading | None:
    """A bench file as a reading, or None when it is not one: not JSON, no time, or no loaded lag p95 (the headline).
    WHY the headline is required: a file without it is not a reading of this KPI, and a run that crashed half way
    must not show as zero lag."""

    try:
        doc = json.loads(text)
    except ValueError:
        return None
    if not isinstance(doc, dict):
        return None
    t = _time_of(name, doc)
    values = {kid: (None if (n := _number(_run(doc, mode), path)) is None else n / divisor)
              for kid, (mode, path, divisor) in FIELDS.items()}
    if t is None or values[HEADLINE] is None:
        return None
    sha, label = doc.get("sha"), doc.get("label")
    return Reading(name, t, sha if isinstance(sha, str) else None, label if isinstance(label, str) else None, values)


def readings(source: Source) -> tuple[list[Reading], list[str]]:
    """Every readable file, oldest first, and the names of the files that were not readings."""

    good: list[Reading] = []
    skipped: list[str] = []
    for name, text in source.files:
        reading = read_file(name, text)
        if reading is None:
            skipped.append(name)
        else:
            good.append(reading)
    return sorted(good, key=lambda r: (r.t, r.name)), skipped


def newest(source: Source) -> Reading | None:
    """The reading the KPI shows: the newest readable file, or None (\"no reading yet\")."""

    found, _ = readings(source)
    return found[-1] if found else None


def points(reading: Reading) -> list[dict[str, Any]]:
    """The reading as ``vt-kpi-point/1`` lines: one per KPI, then one evaluation per gate (``pass``)."""

    base = {"schema": "vt-kpi-point/1", "t": reading.t, "status": "measured",
            "labels": {"lane": "classic page", "label": reading.label or "run"},
            "source": {"code_sha": reading.sha, "bench_version": BENCH_VERSION, "run_ids": [reading.name]}}
    lines = [{**base, "kpi": kid, "value": value} for kid, value in reading.values.items()]
    for gid, kid, op, bound, _title in GATES:
        value = reading.values[kid]
        lines.append({**base, "kpi": gid, "value": value,
                      "pass": None if value is None else _COMPARE[op](value, bound)})
    return lines


@dataclass
class Published:
    catalog_changed: bool
    appended: int
    newest: Reading | None
    skipped: list[str]


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        # WHY: mkstemp makes a 0600 file; a producer folder's files are the umask's, like every other producer's
        umask = os.umask(0)
        os.umask(umask)
        os.chmod(tmp, 0o666 & ~umask)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def _run_ids(line: str) -> list[str]:
    try:
        return list(json.loads(line)["source"]["run_ids"])
    except (ValueError, KeyError, TypeError):
        return []


def publish(source: Source, out: Path) -> Published:
    """Write ``out/kpi_catalog.json`` (only when it changed) and append the readings it does not hold yet to
    ``out/kpi_series.jsonl`` (never rewritten, PEP 0011 §2.2). A second run over the same files writes nothing."""

    found, skipped = readings(source)
    latest = found[-1] if found else None
    text = json.dumps(catalog(latest.t if latest else None), indent=1) + "\n"
    target = out / "kpi_catalog.json"
    changed = not target.exists() or target.read_text(encoding="utf-8") != text
    if changed:
        _write_atomic(target, text)
    series = out / "kpi_series.jsonl"
    held = series.read_text(encoding="utf-8") if series.exists() else ""
    have = {name for line in held.splitlines() if line.strip() for name in _run_ids(line)}
    fresh = [reading for reading in found if reading.name not in have]
    if fresh:
        added = "".join(json.dumps(line) + "\n" for reading in fresh for line in points(reading))
        _write_atomic(series, held + ("" if not held or held.endswith("\n") else "\n") + added)
    return Published(changed, len(fresh), latest, skipped)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m vibetracks.benches.robotdx_classic",
                                     description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--repo", default=DEFAULT_REPO, help="the io-diagnostics checkout (default: %(default)s)")
    parser.add_argument("--ref", default=DEFAULT_REF, help="the ref whose bench/classic/*.json is read (default: %(default)s)")
    parser.add_argument("--folder", help="read this folder of bench files instead of a git ref")
    parser.add_argument("--out", default=DEFAULT_OUT, help="the producer folder to write (default: %(default)s)")
    args = parser.parse_args(argv)
    source = (Source.from_folder(Path(args.folder).expanduser()) if args.folder
              else Source.from_git(Path(args.repo).expanduser(), args.ref))
    result = publish(source, Path(args.out).expanduser())
    if result.newest is None:
        print(f"no reading yet: no readable bench file in {source.where} ({len(result.skipped)} skipped)")
    else:
        print(f"{HEADLINE} = {result.newest.values[HEADLINE]:g} ms from {result.newest.name} "
              f"({result.appended} new reading(s), {len(result.skipped)} skipped)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
