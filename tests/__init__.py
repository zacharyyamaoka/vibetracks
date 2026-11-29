"""The gate's tests as one package. Importing it gives the run a temp dir of its own (fix round C-16).

WHY here and not in tests/conftest.py (fix round Q-02): ``vt spec run vibetracks`` runs this folder with ``runner:
unittest``, which never loads a conftest, so every spec run of the python suite ran without the sandbox (its own check,
SandboxTest.test_the_gate_itself_never_reaches_the_real_temp_spool, went red there). Both runners import this file
before any test runs: pytest as the package tests/conftest.py belongs to, and the spec runner's unittest reporter as
the start folder's package (vibetracks/spec/unittest_json.py).

WHY a sandbox (C-16): ``vt ingest`` also drains <tempdir>/vt-spool-<user>, the spool a sandboxed agent session falls
back to. A test that runs ingest in a fake HOME but the real temp dir drained, or moved to bad/, a real session's spool
file. The gate reads fixtures only, so it gets a temp dir of its own for every test and subprocess.
WHY no prefix (8 characters of mkdtemp's own): a path-length-bound message test (the grasp bridge's 200-character
reason) went red under the gate's long TMPDIR when this folder was named vt-gate-<8>; VT_GATE_TMP names it.

The live suite (``VT_LIVE=1``, tests/live, never part of the gate) reads this machine's real data and keeps the real
temp dir, as before.
"""

from __future__ import annotations

import atexit
import os
import shutil
import tempfile


def _sandbox() -> str | None:
    """This run's own temp dir, made once and removed at exit; None for the live suite."""

    if os.environ.get("VT_LIVE") == "1":
        return None
    inherited = os.environ.get("VT_GATE_TMP")
    if inherited and os.environ.get("TMPDIR") == inherited and os.path.isdir(inherited):
        # a process the gate started (it inherits the env): the gate's own dir, which the gate removes
        tempfile.tempdir = inherited
        return inherited
    mine = tempfile.mkdtemp(prefix="")
    os.environ.update(TMPDIR=mine, TEMP=mine, TMP=mine, VT_GATE_TMP=mine)
    tempfile.tempdir = mine
    atexit.register(shutil.rmtree, mine, True)
    return mine


GATE_TMP = _sandbox()

# WHY: `vt new` writes an AGENT note into the vault (core/agent_note.py). The gate never touches Zach's real vault: an
# empty VT_VAULT turns the step off; tests/test_agent_note.py sets its own temporary vault.
if os.environ.get("VT_LIVE") != "1":
    os.environ.setdefault("VT_VAULT", "")
