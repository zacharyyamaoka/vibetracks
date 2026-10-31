"""``vt-adapter-notes``: what a person typed into their notes, for ``vt feedback mine`` (PEP 0020).

Zach, 2026-10-31: "All feedback I every give should now be captured: All feedback I type in the chat... Or either I am
trying in it obsidan in my daily notes... Or eventually its from me talking".

    vt-adapter-notes poll         notice the paragraphs that are new, then one vt-adapter/1 status line (vt ingest runs it)
    vt-adapter-notes said         a person's own paragraphs in a window, one JSON line each (``vt feedback mine``)
    vt-adapter-notes classify     stdin {messages, tracks}: the feedback in them, as JSON (``vt feedback mine``)
    vt-adapter-notes session-env  always "no session": a note is not an agent's session
    vt-adapter-notes doctor       the vault it reads, the notes in scope, the voice files it skipped

It is off until ``config.toml`` names a vault, because a person's notes are theirs to open up; ``$VT_NOTES_VAULT`` does the
same for one run. Stdlib only, it never imports ``vibetracks`` (PEP 0010, "Layers"), and it writes into no note, ever.
See said.py.
"""

NAME = "notes"
#: Never set by anything. WHY name one: ``vt ingest`` records it, and a verb then skips asking this adapter which session
#: its shell is inside, as it does for an agent whose variable is unset (PEP 0011 §2.5).
SESSION_ENV = "VT_NOTES_SESSION"
__version__ = "0.1.0"
