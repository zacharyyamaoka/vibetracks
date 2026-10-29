# fixtures/robotdx_classic: sample bench files for the RobotDx lag KPI

`bench/classic/` holds three synthetic files in the shape `tools/bench_classic.js` (io-diagnostics) writes, the ruler for
`tests/test_robotdx_classic.py`. None is a measurement.

- `2026-10-29-abc1234-run.json`: the newest; loaded lag p95 820 ms, every field present.
- `2026-10-27-0f0f0f0-run.json`: an older one; loaded lag p95 430 ms, only the fields the gates need.
- `2026-10-28-bad-run.json`: cut off mid-object (a crashed run): not a reading, never read as 0.
