"""Principle #1 as a table (PEP 0020): every write a person has on the page, an agent has in the CLI, and the other way.

Zach, 2026-10-30: "Principle #1 please ensure that as a human I can do everything that AI can do, and that the AI can do
everything the human can do."

``tests/test_parity.py`` reads this table against the code in both directions, so a new verb without its other half fails
the gate: each CLI action and flag (argparse itself), each ``act/*`` route and body key (``views/act.py``), and each
``data-act`` in the three tabs (``home/static/``). A row names the page's control (its ``data-act``), the route, and the CLI
action. The third surface is the file itself: a feedback row's note (``core/feedback_notes.py``, PEP 0023) and a spec item's line in
the raw file (``core/rawfile.py``). ``RAW_FILE`` says how each action is written there.

**An exception is a decision, written here with its reason**, never a hole the test skips.
"""

from __future__ import annotations

#: (table, CLI action, act route, page control). None in a column would be a gap: the test refuses it.
WRITES = (
    ("feedback", "add", "feedback", "acceptAdd"),
    ("feedback", "edit", "feedback", "acceptEdit"),
    ("feedback", "withdraw", "feedback", "fbwithdraw"),
    ("feedback", "restore", "feedback", "fbrestore"),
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
READS = {"feedback": ("file", "history"), "spec": ("list", "file"), "iteration": ("list",)}

#: A write with one half, on purpose. The page shows each result as ordinary rows.
EXCEPTIONS = {
    ("feedback", "mine"): "a batch job over a person's transcripts that spends a model's time; it is run, or scheduled, "
                          "on purpose. What it files is ordinary rows, with every page action.",
}

#: PEP 0023: ``act/note``, the side panel's save of a note's whole text. No CLI verb, on purpose: the note IS the agent's half.
NOTE_FILES = {"feedback": "<feedback folder>/<note>.md"}

#: PEP 0021: ``act/base``, the page's write of a space's view file (a column dragged, a view picked). No CLI verb, on purpose: the file
#: IS the agent's half (``<space>/views/feedback.base``, plain text, read back on the next tick), and a verb would be a second way
#: to say what a text edit says.
VIEW_FILES = {"feedback": "views/feedback.base", "releases": "views/releases.base"}

#: PEP 0023: ``act/property``, the note panel's "Property type" menu (the viewer's ``onTypeChange``, which feedback.js posts). Its CLI half is
#: ``vt property-type <key> <type|auto>``, and the file is the third: the vault's ``.obsidian/types.json``, which a person can edit by hand
#: and Obsidian itself writes. Both halves are ``core/properties.py``'s ``set_type``. ``tests/test_parity.py`` holds the three together.
PROPERTY_TYPE = {"route": "property", "cli": "property-type", "file": ".obsidian/types.json"}

# Box Ideas uses stock controls inside the box frame, delegated to the owner page and the same claim transaction as CLI.
BOX_WORK = {"route": "boxwork", "cli": "box-work", "file": "<vt home>/box-work/<track>/claims.json",
            "actions": ("claim", "release", "done"), "control": "data-idea-work-action"}

#: A view preference writes no data, so it has no verb and no route, and it is listed so that is a decision and not an oversight. The
#: note panel's Source mode / Live Preview toggle (PEP 0023) is one: it changes how this viewer draws a note, nothing in the vault, nothing
#: another person or an agent sees. It is kept in this browser's localStorage under the key named here (feedback.js).
VIEW_PREFERENCES = {"vt-note-source-mode": "which way the note panel draws a note, Obsidian's Source mode or Live Preview; the note, its "
                                            "properties and the vault are the same either way, so there is nothing for an agent to do instead"}

#: The ``data-act`` names in the three tabs that are not a verb of their own: what changes only this viewer's page (filters,
#: folds, forms opening), and the controls of a field of a verb in :data:`WRITES` (a row's ±, link and became are `edit`).
#: A new ``data-act`` must be added here or to :data:`WRITES`: that is the check.
PAGE_ONLY = frozenset(("""
    fbbecame fbjump fbbecamesave fbnewspec copy fbunbecame fbcompare
    specview specpart specfold specopen specrun rqorder rqfeedback rqjump rqnew rqedit rqcancel rqmarkopen rqmark
    itopen itmetric itfilter itnew itcancel itedit
""").split())

#: act/feedback's body key -> the CLI flag that says the same. Each is a property or a section of the note.
FEEDBACK_FIELDS = {"polarity": "--positive", "observed": "--observed", "desired": "--desired", "why": "--why", "link": "--link",
                   "became": "--became", "tracks": "--tracks", "tags": "--tags", "from": "--from", "words": "--words", "id": "id",
                   "track": "track", "withdrawn": "action", "blank": "--blank"}
#: CLI flags with no body key, and why.
FEEDBACK_CLI_ONLY = {"--negative": "--positive's other half: polarity",
                     "--observed-media": "a file stored beside the notes and embedded; the page does this with act/attach and the words",
                     "--desired-media": "the same", "--comment": "an agent's words in an [!ai] callout, beside a person's: a person just writes in the note",
                     "--json": "how a verb prints"}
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
RAW_FILE = {"feedback": {"add": "a new note in the folder", "edit": "the note", "withdraw": "withdrawn: true", "restore": "withdrawn off"},
            "spec": {"add": "a line with no id", "edit": "a cell", "defer": "status", "activate": "status", "withdraw": "delete the line",
                     "repeat": "repeat_of", "conflict": "conflicts"}}

__all__ = ["NOTE_FILES", "PROPERTY_TYPE", "VIEW_FILES", "VIEW_PREFERENCES", "EXCEPTIONS", "FEEDBACK_CLI_ONLY", "FEEDBACK_FIELDS", "ITERATION_CLI_ONLY", "ITERATION_FIELDS", "PAGE_ONLY", "RAW_FILE",
           "READS", "SPEC_CLI_ONLY", "SPEC_FIELDS", "WRITES"]

#: PEP 0024: Vibe Tracks' own tree file over the boxes. (act/tree op, CLI verb, page control in ``home/static/boxes.js``); each op is
#: one ``core.boxes.apply``, so the page, the shell and a hand edit of ``<vt home>/tree.json`` (the third half) say the same thing.
TREE_WRITES = (
    ("add", "add", "boxadd"),
    # PEP 0026: `vt new "<title>"` and the New track dialog's Create make a new box, then list it as add does; the dialog
    # writes the very command (its fields are --parent, --dir, --publish, --public). act/tree new takes `from` too: the
    # ··· menu's Fork (S2.3, PEP 0027) opens this dialog with the box as its source, and its Create sends it
    ("new", "new", "boxnew"),
    ("move", "tree move", "boxdrop"),
    ("pin", "tree pin", "boxpin"),
    ("unpin", "tree unpin", "boxunpin"),
    ("rename", "tree rename", "boxaliassave"),
    ("rename", "tree aliases", "boxaliassave"),
    ("archive", "tree archive", "boxarchive"),
    ("unarchive", "tree unarchive", "boxunarchive"),
    ("section-add", "tree section-add", "boxsectionadd"),
    ("section-remove", "tree section-remove", "boxsectionremove"),
    ("section", "tree section", "boxsection"),
    ("remove", "tree remove", "boxdelete"),
    # PEP 0027: Pause / Resume, one record on the track's status list signed by vt (``by``: the person, via page or cli,
    # and the agent when an agent's session ran the verb); the third half is that list in the file
    ("pause", "pause", "boxpause"),
    ("resume", "resume", "boxresume"),
    # PEP 0032: list the boxes on this machine the tree does not list, at the top level. Home's "N boxes found on this
    # machine · Add all" is `vt tree discover --add`; a vt serve that ticks lists a box that appears by itself within
    # 30 s. The third half is the file: a person lists a found box with an entry, and keeps one out with its folder in
    # "removed"
    ("discover", "tree discover", "boxdiscover"),
)
#: The ``data-act`` names in boxes.js that are no write of their own: menus and fields opening, folds, and the extra controls of a write
#: above (Move up / Move down are ``move``). A new one must be listed here or in TREE_WRITES.
TREE_PAGE_ONLY = frozenset(("""
    boxmenu boxsub boxfold boxviewmenu boxnaming boxdeleteask boxmoveup boxmovedown boxcancel boxaliases
    boxmarkunread boxmarkread boxfork boxviewsub boxviewpick boxviewshow boxviewreset boxviewall
""").split())

#: PEP 0025: the one write into a box, a feedback note in its own feedback/ (act route, CLI verb, page control in
#: ``home/static/rollups.js``). The third half is the note itself: a person writes one in the box's folder by hand, in the
#: same format, and the Feedback page lists it on its next read.
BOX_WRITES = (("boxfeedback", "box-feedback", "rufbadd"),)
#: act/boxfeedback's body key -> the CLI's say of it (``track`` and ``words`` are the verb's two positional arguments).
BOX_FEEDBACK_FIELDS = {"track": "track", "observed": "words", "title": "--title", "polarity": "--positive",
                       "desired": "--desired", "why": "--why", "from": "--from"}
BOX_FEEDBACK_CLI_ONLY = {"--json": "how a verb prints"}
#: The ``data-act`` names in rollups.js that write nothing: presets, the form opening and closing, a fold.
ROLLUP_PAGE_ONLY = frozenset(("""
    rupreset rufbopen rufbcancel
""").split())
#: PEP 0027: the sidebar's own view preferences over the boxes (the same decision as VIEW_PREFERENCES: they change how
#: this viewer draws the list, nothing in the tree file, nothing another person or an agent sees), by localStorage key.
BOX_VIEW_PREFERENCES = {
    "vt-home-seen-v1": "when this viewer last opened each track (Claude's blue dot) and which they marked unread: Claude's "
                       "Mark as unread is per viewer too, and a track with new activity reads as new by itself",
    "vt-home-ui-v1": "the view menu's picks (boxView: Group by, Sort by, Show done; boxArchived: Show archived), kept with "
                     "the folds: Claude keeps its view per app, and the tree file says the same whatever is picked",
}
#: PEP 0027: why each of the ··· menu's new page-only controls has no verb of its own. Mark as unread / read is this
#: viewer's "new since you looked" (``vt-home-seen-v1``, BOX_VIEW_PREFERENCES); Open in is links, it writes nothing; Fork
#: opens New track's dialog with its source, whose Create is PEP 0026's ``new`` (``vt new --from``, ``boxnew``).
TREE_PAGE_ONLY_WHY = {"boxmarkunread": "this viewer's unread mark", "boxmarkread": "this viewer's seen time",
                      "boxfork": "opens New track's dialog with the box as its source (vt new --from)",
                      "boxviewsub": "opens a view submenu", "boxviewpick": "this viewer's Group by / Sort by",
                      "boxviewshow": "this viewer's Show", "boxviewreset": "this viewer's picks back to the defaults",
                      "boxviewall": "goes to Home"}

#: PEP 0034: the release register. One write, a new release: ``vt release add`` and act/release are one function
#: (``core.release_notes.add``) with one refusal (a sub-assembly and version that already has a note: a passed release is never edited,
#: raising the bar is a new version). The page's control is the Releases page's form (``home/static/releases.js``). The third half is the
#: note: a person writes one in the folder by hand, in the same format, and it is a row on the next read. There is no edit and no withdraw
#: verb on purpose: the rule is that a release is not edited. (CLI action, act route, page control)
RELEASE_WRITES = (("add", "release", "reladd"),)
#: CLI actions that only read. ``check`` asks the notes and git whether the register is still true and writes nothing.
RELEASE_READS = ("list", "check")
#: act/release's body key -> the ``vt release add`` flag that says the same; each is one property of the note.
RELEASE_FIELDS = {"subassembly": "--subassembly", "version": "--version", "released": "--released", "gate": "--gate",
                  "result": "--result", "evidence": "--evidence", "config": "--config", "rerun": "--rerun", "next": "--next",
                  "tracks": "--tracks"}
RELEASE_CLI_ONLY = {"--json": "how a verb prints"}
#: The ``data-act`` names in releases.js that write nothing: the form opening and closing.
RELEASE_PAGE_ONLY = frozenset(("relopen", "relcancel"))
