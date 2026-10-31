"""Frozen acceptance for the Decisions tab's record reader (written before the build; builders do not edit it).

The ruler is ``fixtures/decisions/oracle.json``: every edge in it was read by hand from the records' header lines,
not by a parser. The records are the header blocks of Vibe Tracks' own PEPs 0001-0013, copied into
``fixtures/decisions/peps/`` so a later edit to a live PEP cannot move this test.

Contract: ``vibetracks.core.decisions.read_records(folder, track)`` returns one dict per ``NNNN*.md`` record with at
least the oracle's keys, plus ``superseded_by`` (the inverse of ``supersedes``). An edge exists only where a record's
header states it (Builds on / Amends / Supersedes / "Superseded ... by"); feedback_do_not_invent_undefined_relationships.
"""

import json
from pathlib import Path

from vibetracks.core.decisions import read_records

HERE = Path(__file__).parent / "fixtures" / "decisions"
ORACLE = {row["id"]: row for row in json.loads((HERE / "oracle.json").read_text(encoding="utf-8"))}
KEYS = ("kind", "ref", "title", "date", "status", "status_text", "track", "builds_on", "amends", "supersedes",
        "depends_on", "source")


def _read():
    rows = read_records(HERE / "peps", "vibetracks")
    return {row["id"]: row for row in rows}


def test_every_record_is_a_row():
    assert set(_read()) == set(ORACLE)


def test_rows_match_the_hand_read_oracle():
    got = _read()
    for rid, want in ORACLE.items():
        for key in KEYS:
            if key == "source":
                assert Path(got[rid][key]).name == Path(want[key]).name, (rid, key)
            else:
                assert got[rid][key] == want[key], (rid, key, got[rid][key], want[key])


def test_edge_count_is_the_declared_count():
    got = _read()
    assert sum(len(row["depends_on"]) for row in got.values()) == 23


def test_a_cross_repo_mention_is_not_an_edge():
    # 0013's Builds on line goes on to name data-ui's "PEP 0004 there"; Vibe Tracks' own 0004 is a different record
    assert "vibetracks:0004" not in _read()["vibetracks:0013"]["depends_on"]


def test_superseded_by_is_the_inverse_of_supersedes():
    got = _read()
    assert got["vibetracks:0008"]["superseded_by"] == ["vibetracks:0011"]
    assert got["vibetracks:0011a"]["superseded_by"] == ["vibetracks:0011b"]
    assert all(row["superseded_by"] == [] for rid, row in got.items()
               if rid not in ("vibetracks:0008", "vibetracks:0011a"))


def test_rows_are_json_and_dates_are_iso_days():
    for row in _read().values():
        json.dumps(row)
        assert row["date"] is None or (len(row["date"]) == 10 and row["date"][4] == "-")
