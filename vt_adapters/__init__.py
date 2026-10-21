"""Vibe Tracks adapters (docs/peps/0011 §2.3, §2.7): one package per agent, each turning that agent's own logs into
``vt-event/1`` lines and a ``vt-adapter/1`` status line. The core never imports this package (PEP 0011 §8)."""
