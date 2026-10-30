# fixtures/feedback: a track's Feedback table (PEP 0018, 0020)

`fixtures/issues`'s space (its track `t-app` written as `t-shop`, so track ids stay unique under `fixtures/`) with the
rows a person and an agent file on the Feedback tab: a producer's positive line with observed and desired, a person's
override of a producer's desired, a negative row with no desired, a positive row, an edited row, a row an agent filed and
the person withdrew, a row an agent filed, a row found in a transcript (a repeat, with its link), a row of pictures alone
(in conflict), and one attachment two rows share. It is the ruler for `tests/test_feedback.py`
and the data of the Storybook story `Pages/Feedback` (`storybook/fixtures/bundle-feedback`, written by
`storybook/scripts/make_bundle.py`). Everything here is synthetic.

- **Regenerate:** `python3 fixtures/feedback/make_feedback.py` (it runs `fixtures/issues/make_issues.py` into this
  folder, then adds the rows in its docstring's table).
- **Check:** `python3 -m vibetracks check --strict fixtures/feedback/spaces/demo` reports 0 errors and 0 warnings.
- **Clock and machine:** `context.json`, the issues fixture's (2026-10-09T18:00Z on the synthetic fixture machine).
