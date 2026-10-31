"""PEP 0023: a fixture's feedback rows, said as records in its table, written as the notes they are now.

    write_notes(lines, SPACE / "feedback")      the ``filed`` lines folded, one note per row; returns the lines that stay records

Deterministic: ``added`` keeps the record's own UTC time, so a fixture reads the same on every machine.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vibetracks.core import feedback_migrate as migrate, feedback_notes as fn, issues  # noqa: E402


def write_notes(lines: list[dict], folder: Path) -> list[dict]:
    rows, _ = issues.fold_feedback(lines)
    for (track, rid), row in sorted(rows.items(), key=lambda kv: kv[0][1]):
        f = row.fields
        link = f.get("link") if isinstance(f.get("link"), dict) else {}
        said = f.get("said_at") if isinstance(f.get("said_at"), str) else row.first["ts"]
        by = row.first.get("by") or {}
        props = {"polarity": f.get("polarity"), "added": said, **migrate.attribution(row, None), "tracks": [track],
                 "source": link.get("ref") or link.get("url"), "reacting_to": f"{link['session']}#{link['message']}" if link.get("session") else by.get("sid"),
                 "became": f.get("became") or None, "withdrawn": True if f.get("withdrawn") is True else None, "id": rid}
        words = {"Observed": migrate.body(f.get("observed") or "", issues.media_of(f, "observed_media")),
                 "Desired": migrate.body(f.get("desired") or "", issues.media_of(f, "desired_media")), "Why": ""}
        Path(folder).mkdir(parents=True, exist_ok=True)
        fn.write_atomic(fn.free_path(Path(folder), said[:10], fn.clean_title(f.get("title") or words["Observed"] or words["Desired"], rid)),
                        fn.compose(props, words))
    return [line for line in lines if not (line.get("type") == "feedback" and line.get("kind") == "filed")]
