# fixtures/issues: the issue tracker (PEP 0016)

One synthetic space, `demo`, with one track, `t-app`, whose producers file an issue of every kind (bug, failure,
regression, customer, feedback, and two stale producers vt state files by itself), in every proof state (unguarded,
red, green, closed, regressed) and every work state (ready, claimed, in progress, in review, done), with two agents'
leases and their observed activity. It is the ruler for `tests/test_issues.py` and the data of the Storybook story
`Pages/Issues` (`storybook/fixtures/bundle-issues`, written by `storybook/scripts/make_bundle.py`). Everything here is
synthetic.

- **Regenerate:** `python3 fixtures/issues/make_issues.py` (its docstring's table says which rule each issue exercises).
- **Check:** `python3 -m vibetracks check --strict fixtures/issues/spaces/demo` reports 0 errors and 0 warnings.
- **Clock and machine:** `context.json`, 2026-10-09T18:00Z on the synthetic fixture machine (the fixtures' shared
  calendar, so `vt check --strict fixtures` at the golden clock finds nothing in the future).

It is a folder of its own, not a third space under `fixtures/spaces`, so the golden bundle there (and every story that
picks "the richest track" of it) stays exactly as it was.
