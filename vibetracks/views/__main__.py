"""``python3 -m vibetracks.views serve …``: vt serve until ``vt`` itself is wired (cli.py belongs to core lane F)."""

from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] == ["serve"]:
        from .serve import main as serve_main  # noqa: PLC0415

        return serve_main(args[1:])
    print("usage: python3 -m vibetracks.views serve [--port P] [--bundle DIR] [--space NAME=PATH ...]", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
