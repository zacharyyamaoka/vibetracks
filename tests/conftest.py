"""The gate runs fixtures only (PEP 0011 §10.4, P8: the bar).

``tests/live/`` holds the tests that read this machine's real data: live Claude sessions, the BAM loop folders, the
grasp bench, a stored snapshot under reports/. They are a separate suite that is never part of the gate:

    python3 -m pytest -q tests                      the gate: fixtures only; tests/live is not collected
    VT_LIVE=1 python3 -m pytest -q tests/live       the live suite, on this machine's data

WHY (N4's default, Oct 20: "quarantined from the gate"): a gate that reads live data goes red when the data moves, not
when the code breaks. All six known reds on the barrier head were live-data tests.

The gate's own temp dir (fix round C-16) is made by the package this file belongs to, tests/__init__.py, so it holds
under the unittest runner too (fix round Q-02); the import below only names that dependency.
"""

from __future__ import annotations

import os

from . import GATE_TMP  # noqa: F401 - tests/__init__.py gave this run its own temp dir

collect_ignore = [] if os.environ.get("VT_LIVE") == "1" else ["live"]
