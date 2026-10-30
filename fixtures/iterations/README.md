# fixtures/iterations: black-box design (PEP 0019)

One synthetic space whose track `t-chart` (a made-up score chart) has a spec item of every verb and verification method,
feedback rows that became spec items, and iterations of every source (commits on main, a bench rig's
`iterations.jsonl`, a declared lane candidate) and every verdict (failed, kept, discarded). A second track, `t-plain`,
has none of it, so its track file shows what every track without PEP 0019 stays. It is the ruler for
`tests/test_spec_items.py` and `tests/test_iterations.py`, and the data of the four-tab track page's stories
(`storybook/fixtures/bundle-iterations`, written by `storybook/scripts/make_bundle.py`). Everything here is synthetic.

- **The tables:** the docstring of `make_iterations.py` lists every run, KPI point, spec item, iteration and feedback row,
  with the result or verdict each must get, written by hand.
- **Regenerate:** `python3 fixtures/iterations/make_iterations.py`, then `python3 storybook/scripts/make_bundle.py`.
- **Check:** `python3 -m vibetracks check --strict fixtures/iterations/spaces/demo` reports 0 errors and 0 warnings.
- **Clock and machine:** `context.json`, the fixtures' shared one (2026-10-09T18:00Z on the synthetic fixture machine).
