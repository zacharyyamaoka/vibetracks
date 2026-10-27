# fixtures/hist: a KPI's distribution, a producer's group, a write that is no activity

One synthetic space, `demo`, with one track, `t-speed`, and two producer folders: `producers/live` (an app's own live
timings: `"group": "Live timings"`, `"activity": false`, the KPI `open_ms` whose p50 points carry `hist`) and
`producers/bench` (a build bench, no group). It is the ruler for PEP 0011 §2.2 items 7-9 (`tests/test_kpi_hist.py`)
and the data of the Storybook story `Pages/Track · KPI histogram` (`storybook/fixtures/bundle-hist`, written by
`storybook/scripts/make_bundle.py`). Everything here is synthetic.

- **Regenerate:** `python3 fixtures/hist/make_hist.py` (its docstring says which rule each part exercises).
- **Check:** `python3 -m vibetracks check --strict fixtures/hist/spaces/demo` reports 0 errors and 0 warnings.
- **Clock and machine:** `context.json`, the same synthetic clock and machine as `fixtures/lines/context.json`.

## The contract it exercises

- A catalog KPI may declare `"histogram": {"scale": "log" | "linear", "of": "<what one sample is>"}`; its points may
  carry `hist`: `edges` (ascending), `counts` (one fewer than edges), `under` and `over` (the samples outside the
  edges), `from` and `to` (the window the samples came from) and `marks` (values drawn across it, in the KPI's unit).
  The drill-down draws the newest point's under the KPI's head; a point's page draws its own (a lines KPI may carry it
  on one line's point: the other line's point at the same time shows it too). Nothing is binned by the page.
- A catalog may say `"group": "<name>"`: its KPIs are drawn as their own head, and its level 0 is never the track's
  headline unless `vibe-headline` names it (here the bench's `build_s` is the headline though `producers/live` is
  listed first).
- A catalog may say `"activity": false`: its writes never make the track working, moving or not stale, and its runs
  are no timeline entries (here the live write ten minutes before the clock leaves the track idle).
