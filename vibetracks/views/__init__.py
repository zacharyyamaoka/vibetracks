"""The views (docs/peps/0011 §6): ``vt serve``, the page it serves, and what reads a bundle.

    python3 -m vibetracks.views serve [--port P] [--bundle DIR] [--space NAME=PATH ...]

Every view reads a bundle (``bundle.json`` -> ``state.json`` -> ``tracks/<id>.json`` -> refs) and nothing else; the
browser never recomputes a state word, a headline or a needs count. ``vt serve`` adds capabilities to the owner bundle
(re-run, stop, rename, answer, edit) as ``POST act/<verb>``, each of which writes one spool file or launches a suite the
track note already declares, and nothing else.
"""
