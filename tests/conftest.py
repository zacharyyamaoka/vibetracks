"""The gate runs fixtures only (PEP 0011 §10.4, P8: the bar).

``tests/live/`` holds the tests that read this machine's real data: live Claude sessions, the BAM loop folders, the
grasp bench, a stored snapshot under reports/. They are a separate suite that is never part of the gate:

    python3 -m pytest -q tests                      the gate: fixtures only; tests/live is not collected
    VT_LIVE=1 python3 -m pytest -q tests/live       the live suite, on this machine's data

WHY (N4's default, Oct 20: "quarantined from the gate"): a gate that reads live data goes red when the data moves, not
when the code breaks. All six known reds on the barrier head were live-data tests.
"""

from __future__ import annotations

import atexit
import os
import shutil
import tempfile

collect_ignore = [] if os.environ.get("VT_LIVE") == "1" else ["live"]

if os.environ.get("VT_LIVE") != "1":
    # WHY (fix round C-16): `vt ingest` also drains <tempdir>/vt-spool-<user>, the spool a sandboxed agent session falls
    # back to. A test that runs ingest in a fake HOME but the real temp dir drained, or moved to bad/, a real session's
    # spool file. The gate reads fixtures only, so it gets a temp dir of its own for every test and subprocess.
    _GATE_TMP = tempfile.mkdtemp(prefix="vt-gate-")
    os.environ.update(TMPDIR=_GATE_TMP, TEMP=_GATE_TMP, TMP=_GATE_TMP)
    tempfile.tempdir = _GATE_TMP
    atexit.register(shutil.rmtree, _GATE_TMP, True)
