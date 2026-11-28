# How an agent works here

You are the {{name}} agent (or one of its lanes). Read [`OBJECTIVES.md`](OBJECTIVES.md) first: it is the whole outside view.

Read [`AGENT.md`](AGENT.md) for this track's role and behavioral guidance. Use the matching procedure under [`skills/`](skills/) when the assignment calls for it.

**Run the blackbox loop**: read, propose, evaluate, rebuild the page, commit. The loop is [the `blackbox` skill](https://github.com/zacharyyamaoka/blackbox_agent/blob/main/skill/SKILL.md); print it
with `uvx --from git+https://github.com/zacharyyamaoka/blackbox_agent@v0 blackbox skill`. This file says only what is
specific to this box; where the two differ, this file wins.

For a continuing worker assignment, use the skill's persistent Goal workflow. Pick a verifiable milestone,
start an experiment, and keep going while the milestone is unmet and work is available. A briefing or one-off
change keeps its requested scope.

## This box

- **Evaluate one solution**: `<the command that scores solutions/<id>/ on dev and appends ledger.jsonl>` (fill in).
- **The ruler**: [`OBJECTIVES.md`](OBJECTIVES.md) and `<the ruler's code>`. Never edit either; a ruler change is a new version.
- **The per-task breakdown**: every scorecard the ruler writes carries `tasks`, one entry per case it scored (`task` id, the case's own `objective`, its `kind`, its `verdicts`); the Iterations tab's × Dataset views read it and `blackbox check` fails without it (blackbox_agent viewer/CONTRACT.md §29).
- **What a solution may know**: `<the boundary: what goes in, what comes out>` (fill in).
