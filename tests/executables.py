"""A fake command a test puts on PATH, runnable on every platform the gate runs on (the windows CI job included).

    exe = script(bin_dir / "vt-adapter-fake", "import sys\\nprint(sys.argv[1:])\\n")   # -> the path vt finds

POSIX: the Python source behind a ``#!<this python>`` line, made executable. Windows runs no ``#!`` line and finds a
command on PATH only by a PATHEXT extension (``ingest.find_adapters``), so there it is ``<name>.cmd``, which runs the
source with this Python, the way uv's ``.exe`` shims run the real adapters; the source itself is kept out of PATH. The
returned path is the one ``vt`` finds and runs.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def script(path: Path, source: str) -> Path:
    path = Path(path)
    if os.name == "nt":
        body = path.parent / "_sources" / f"{path.name}.py"
        body.parent.mkdir(exist_ok=True)
        body.write_text(source, encoding="utf-8")
        shim = path.with_name(f"{path.name}.cmd")
        shim.write_text(f'@"{sys.executable}" "{body}" %*\r\n', encoding="utf-8", newline="")
        return shim
    path.write_text(f"#!{sys.executable}\n{source}", encoding="utf-8")
    path.chmod(0o755)
    return path
