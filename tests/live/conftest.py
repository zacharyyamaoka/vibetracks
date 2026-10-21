"""The live suite: tests that read this machine's real data (tests/conftest.py keeps them out of the gate).

    VT_LIVE=1 python3 -m pytest -q tests/live

A ``*_real.py`` file here is the live half of the gate file of the same stem in tests/, and imports its fixtures and
helpers from there, so ``tests/`` goes on the import path.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

TESTS = str(Path(__file__).resolve().parents[1])
if TESTS not in sys.path:
    sys.path.insert(0, TESTS)


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    # WHY a second guard: `pytest tests/live` names the folder outright, which tests/conftest.py's ignore list does
    # not stop; without VT_LIVE=1 the live suite still never runs by accident.
    if os.environ.get("VT_LIVE") == "1":
        return
    skip = pytest.mark.skip(reason="live data: set VT_LIVE=1")
    for item in items:
        if Path(str(item.fspath)).resolve().is_relative_to(Path(__file__).resolve().parent):
            item.add_marker(skip)
