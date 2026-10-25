# fixtures/lines: several KPI lines in one chart (VT-076)

One synthetic space, `demo`, with one track, `t-parity`, whose producer (`producers/parity`) declares two KPIs with
`lines_by: platform` and one without. It is the ruler for the per-line fold (`tests/test_kpi_lines.py`) and the data of
the Storybook story `Pages/Track · KPI lines` (`storybook/fixtures/bundle-lines`, written by
`storybook/scripts/make_bundle.py`). Everything here is synthetic.

- **Regenerate:** `python3 fixtures/lines/make_lines.py` (its docstring says which rule each line exercises).
- **Check:** `python3 -m vibetracks check --strict fixtures/lines/spaces/demo` reports 0 errors and 0 warnings.
- **Clock and machine:** `context.json`, the same synthetic clock and machine as `fixtures/expected/context.json`.

It is a folder of its own, not a third space under `fixtures/spaces`, so the golden bundle there (and every story that
picks "the richest track" of it) stays exactly as it was.

## The contract it exercises

- A catalog KPI may say `"lines_by": "<facet>"`: one chart line per value of that facet. A line is the KPI's points
  whose `slice` is exactly `{<facet>: value}`, read with the headline-point rule (a number, not a reference, the
  KPI's `headline_role` if it declares one).
- `"line_values": [...]` (optional) lists the values the producer expects, in legend order, so a value that has not
  been measured yet still reads "not measured". Other values follow by their first point's time, so a new line takes
  the next colour and never repaints the others.
- `vt state` writes each line's `latest`, `best`, `change`, `trend`, `why` and `points` into the track file's
  `kpis[].lines` (at most 8 lines, `lines_omitted` beyond; at most 500 points a line, `points_omitted` beyond). The
  KPI's own `latest` keeps the headline rule: null when every point is sliced.
- A gate that `applies_to` a lines KPI and is evaluated per line (its points sliced the same way) carries `lines`
  (each line's latest verdict) and reads as its worst line: fail if any fails, else not evaluated if any is not, else
  pass.
