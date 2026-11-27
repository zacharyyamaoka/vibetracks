"""The one stock bundle that this Vibe Tracks copy can serve at an immutable URL."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

PREFIX = "/__vt_stock/"
_BUNDLE = "native-dashboard.bundle.js"
_PACKAGE = Path(__file__).resolve().parents[1] / "vendor" / "blackbox_agent"


@dataclass(frozen=True)
class StockDashboard:
    digest: str
    body: bytes

    @property
    def path(self) -> str:
        return f"{PREFIX}{self.digest}/viewer/site/dashboard.bundle.js"

    @property
    def advertisement(self) -> bytes:
        return f'<meta name="vt-stock-dashboard" content="{self.digest}">\n'.encode("ascii")


def installed(package: Path = _PACKAGE) -> StockDashboard | None:
    """Take the fixed asset and its manifest together so a process keeps serving the bytes it advertised."""

    try:
        manifest = json.loads((package / "VENDOR.json").read_bytes())
        if manifest["package"] != "blackbox-agent":
            return None
        digest = manifest["files"][_BUNDLE]
        body = (package / _BUNDLE).read_bytes()
    except (KeyError, OSError, TypeError, ValueError):
        return None
    if digest != hashlib.sha256(body).hexdigest():
        return None
    return StockDashboard(digest, body)
