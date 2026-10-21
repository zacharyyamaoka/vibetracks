"""vt-adapter-claude-code: Claude Code's logs as vt-event/1 lines and a vt-adapter/1 status line (PEP 0011 §2.3).

Stdlib only, and it never imports ``vibetracks``: the core and the adapters meet at the file contracts. Run it as
``python -m vt_adapters.claude_code <poll|hook|session-env|doctor>``; packaging (core lane H) adds the
``vt-adapter-claude-code`` console script.
"""
