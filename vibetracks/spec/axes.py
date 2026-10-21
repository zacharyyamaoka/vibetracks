"""The area titles a descriptor declares: ``vibetracks.roadmap.axes`` (area id -> title, in declared order).

Moved here from ``vibetracks/roadmap/projector/features.py`` (PEP 0011 §9): the feature tree is the one reader left
once the roadmap projectors go (build plan step 3.2), so the spec tree never imports the roadmap package. The key keeps
its old name, so every descriptor that declares it reads the same.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import yaml


class AxesError(ValueError):
    """The descriptor can't be read."""


def roadmap_axes(descriptor: Path) -> dict[str, str]:
    """``vibetracks.roadmap.axes`` of the descriptor: area id -> axis title, in declared order (empty when absent)."""

    try:
        raw = yaml.safe_load(Path(descriptor).read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as error:
        raise AxesError(f"cannot read {descriptor}: {error}") from error
    meta = raw.get("vibetracks") if isinstance(raw, Mapping) else None
    roadmap = meta.get("roadmap") if isinstance(meta, Mapping) else None
    axes = roadmap.get("axes") if isinstance(roadmap, Mapping) else None
    if not isinstance(axes, Mapping):
        return {}
    return {str(area): str(title or area) for area, title in axes.items()}


__all__ = ["AxesError", "roadmap_axes"]
