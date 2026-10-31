# 0013 — Vibe Tracks on data-ui: the dataset and the .base are the contract, the kit is vendored

- **Status:** proposed 2026-10-26; stage 1 built on lane `claude/vibetracks-dataui` (not merged). Stages 2-4 are plans.
- **Source:** Zach, 2026-10-26: "Yes, you can start migrating Vibe Tracks onto data-ui, although note that data-ui will
  continue to update… but at least the back end of data-ui, the dataset and .base, should be fairly fixed. What we are
  adding is all just add-on on top!"
- **Builds on:** 0006 (tabs, the side peek), 0011 (views only read bundles; P6: nothing computed in a view), 0012 (the
  Tests group, the history grid). data-ui's own contract: `/home/bam/data-ui/docs/CONTRACT.md` and SPEC.md; its
  dashboards (PEP 0004 there) and the gallery's four Vibe Tracks cases (`vibetracks-kpis`, `-dashboard`, `-runs`,
  `-track`), which rebuilt these screens on real data first.
- **Evidence:** `reports/media/vibetracks-on-data-ui-2026-10-26.html` (main checkout; real data, not in git).

## 1. (body cut for the fixture)
