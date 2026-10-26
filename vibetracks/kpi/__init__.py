"""Runs in, KPIs out: the ``vt-kpi/1`` producer contract read into one model, and its read API (docs/peps/0005).

- ``loader``: a producer directory (``kpi_catalog.json``, ``kpi_series.jsonl``, ``runs_table.jsonl``) or an importer
  (``ruckig-history:<path>``) read into a ``KpiSet``, cached on the files' mtimes.
- ``aggregate``: a KPI recomputed on any set of runs through its catalog ``aggregate`` (ratio, stratified ratio,
  quotient).
- ``api``: the old ``/kpi`` and ``/media`` routes (their HTTP mount went with the plugin backend; spec/api.py reuses
  its Range reading), kept for the PEP 0011 §9 deletions.

Stdlib only.
"""
