"""Principle #1 as a table (PEP 0020): every write a person has on the page, an agent has in the CLI, and the other way.

Zach, 2026-10-30: "Principle #1 please ensure that as a human I can do everything that AI can do, and that the AI can do
everything the human can do."

``tests/test_parity.py`` reads this table against the code in both directions, so a new verb without its other half fails
the gate: each CLI action and flag (argparse itself), each ``act/*`` route and body key (``views/act.py``), and each
``data-act`` in the three tabs (``home/static/``). A row names the page's control (its ``data-act``), the route, and the CLI
action. The third surface, the raw file (``core/rawfile.py``), takes the same fields per column: ``RAW_FILE`` says which.

**An exception is a decision, written here with its reason**, never a hole the test skips.
"""

from __future__ import annotations

#: (table, CLI action, act route, page control). None in a column would be a gap: the test refuses it.
WRITES = (
    ("feedback", "add", "feedback", "acceptAdd"),
    ("feedback", "edit", "feedback", "acceptEdit"),
    ("feedback", "withdraw", "feedback", "fbwithdraw"),
    ("feedback", "restore", "feedback", "fbrestore"),
    ("feedback", "move", "feedback", "fbmove"),
    ("feedback", "repeat", "relation", "fbmarksave"),
    ("feedback", "conflict", "relation", "fbmarksave"),
    ("spec", "add", "spec", "rqsave"),
    ("spec", "edit", "spec", "rqsave"),
    ("spec", "defer", "spec", "rqstatus"),
    ("spec", "activate", "spec", "rqstatus"),
    ("spec", "withdraw", "spec", "rqstatus"),
    ("spec", "repeat", "relation", "rqmarksave"),
    ("spec", "conflict", "relation", "rqmarksave"),
    ("iteration", "add", "iteration", "itsave"),
    ("iteration", "edit", "iteration", "itsave"),
    ("iteration", "withdraw", "iteration", "itwithdraw"),
)

#: CLI actions that only read: no write, so no half is missing.
READS = {"feedback": ("file",), "spec": ("list", "file"), "iteration": ("list",)}

#: A write with one half, on purpose. The page shows each result as ordinary rows.
EXCEPTIONS = {
    ("feedback", "mine"): "a batch job over a person's transcripts that spends a model's time; it is run, or scheduled, "
                          "on purpose. What it files is ordinary rows, with every page action.",
}

#: PEP 0021: ``act/base``, the page's write of a space's view file (a column dragged, a view picked). No CLI verb, on purpose: the file
#: IS the agent's half (``<space>/views/feedback.base``, plain text, read back on the next tick), and a verb would be a second way
#: to say what a text edit says.
VIEW_FILES = {"feedback": "views/feedback.base"}

#: The ``data-act`` names in the three tabs that are not a verb of their own: what changes only this viewer's page (filters,
#: folds, forms opening), and the controls of a field of a verb in :data:`WRITES` (a row's ±, link and became are `edit`).
#: A new ``data-act`` must be added here or to :data:`WRITES`: that is the check.
PAGE_ONLY = frozenset(("""
    fbbecame fbjump fbbecamesave fbnewspec fbmark copy fblink fbunbecame
    specview specpart specfold specopen specrun rqorder rqfeedback rqjump rqnew rqedit rqcancel rqmarkopen rqmark
    itopen itmetric itfilter itnew itcancel itedit
""").split())

#: act/feedback's body key -> the CLI flag that says the same. The raw file's column has the key's own name.
FEEDBACK_FIELDS = {"polarity": "--positive", "observed": "--observed", "desired": "--desired",
                   "observed_media": "--observed-media", "desired_media": "--desired-media", "link": "--link",
                   "became": "--became", "to": "--to", "id": "id", "track": "track", "withdrawn": "action"}
#: CLI flags with no body key, and why.
FEEDBACK_CLI_ONLY = {"--title": "a one-line name of a row, from PEP 0018; the page shows a row's words, so it has no use for one",
                     "--negative": "--positive's other half: polarity", "--of": "a mark: act/relation's b",
                     "--with": "a mark: act/relation's b", "--clear": "a mark: act/relation's clear",
                     "--why": "a mark: act/relation's why", "--json": "how a verb prints"}
SPEC_FIELDS = {"track": "track", "action": "action", "id": "id_arg", "verb": "--shall", "statement": "--statement",
               "verify": "--verify", "feature": "--feature", "description": "--description", "tests": "--test",
               "kpi": "--kpi", "sources": "--source", "from_feedback": "--from-feedback", "deferred": "--deferred",
               "new_id": "--id"}
SPEC_CLI_ONLY = {"--should": "--shall's other half: verb", "--of": "a mark: act/relation's b", "--with": "a mark: act/relation's b",
                 "--clear": "a mark: act/relation's clear", "--why": "a mark: act/relation's why", "--json": "how a verb prints"}
ITERATION_FIELDS = {"track": "track", "action": "action", "key": "key", "commits": "--commits", "branch": "--branch",
                    "title": "--title", "parent": "--parent", "variant": "--variant"}
ITERATION_CLI_ONLY = {"--json": "how a verb prints"}

#: What the raw file can't do, on purpose: an action that is not a cell.
RAW_FILE = {"feedback": {"withdraw": "delete the line", "add": "a line with no id", "edit": "a cell", "repeat": "repeat_of",
                         "conflict": "conflicts", "restore": "not in the file: a withdrawn row is off it (vt feedback restore)",
                         "move": "not in the file: one file per track (vt feedback move)"},
            "spec": {"add": "a line with no id", "edit": "a cell", "defer": "status", "activate": "status", "withdraw": "delete the line",
                     "repeat": "repeat_of", "conflict": "conflicts"}}

__all__ = ["VIEW_FILES", "EXCEPTIONS", "FEEDBACK_CLI_ONLY", "FEEDBACK_FIELDS", "ITERATION_CLI_ONLY", "ITERATION_FIELDS", "PAGE_ONLY", "RAW_FILE",
           "READS", "SPEC_CLI_ONLY", "SPEC_FIELDS", "WRITES"]
