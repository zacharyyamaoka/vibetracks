---
type: decision
id: "0009"
title: "Process: the tree is the spec; intake fills it"
package: vibetracks
status: accepted
date: 2026-10-16
tags: [decision]
---

# 0009 — Process: the tree is the spec; intake fills it

- **Status:** accepted 2026-10-16. Zach: "ok let's start with that for now".
- **Builds on:** [0007](0007-feature-tree-computed-spec.md), the feature tree, with its Bugs and "Views and debug runs" addenda.
- **Research:** the vault note "Vibe Tracks — Software Process Prior Art for AI-Built Features, Bugs and Context (2026-10-16)" and the proposals report (`reports/media/vibetracks-process-proposals-2026-10-16/`, not in git). This was Proposal E, scored 86/100. The runner-up, executable Given/When/Then scenarios, scored 71.

## Why

Zach: "I feel there is nothing new here. This is agile development, Jira, etc." Decades of practice agree:

- A requirement is a short card, the conversation behind it, and a test that confirms it (Jeffries, 2001).
- Every bug fix ships with a test that would have caught it.

What AI changes is the cost of each part. Estimates, sprints for agents, ticket states and triage meetings coordinated people, and they are dropped. Tests with a purpose, regression tests and decision records hold memory, and they are kept and made worth more. Both humans and LLMs remember lossily ("prompts are loose, tests are not").

## Decision

Every input from Zach ends as exactly one of four things, and never as a ticket. The full procedure is the "Intake" section of `agent/claude/vibetrack/SKILL.md`.

| Input | Ends as |
|---|---|
| Feature request | Tests with `@proves(feature, purpose=…)`. A feature with no test yet is a gap the tree shows. |
| Bug | A test that is seen failing first, carrying his words (`bug=`, `reported=`, `source=`). It lands in its own commit before the fix; then the fix; then the sibling paths are swept. A bug that can't be reproduced yet becomes a 🐞 callout on the feature note and stays visible until a test exists. |
| Feedback a machine can check | A test whose purpose is his sentence. |
| Feedback that is taste | An approved screenshot, or a `WHY:` line at the code seam. |
| A real design fork | A PEP at merge. |

- **Pass and fail are computed.** `spec run` runs headless or in debug mode, is stamped with HEAD, and rolls up over distinct tests.
- **Open work is a query, not a list:** failing tests, features with no test, 🐞 reports not yet reproduced, and bug tests never seen red.
- **A fresh agent reads `spec brief VT-0xx`, not old chat.**
- **The agent that fixes a bug can't grade its own test.** A fix whose commit range edited its own bug test is flagged.

## Rejected for now

- Story points, estimates, severity or priority fields, and bug ids.
- A tracker integration. It waits for a second person filing reports, and then GitHub Issues is used as intake only.
- Migrating existing tests to Gherkin.
- Verified/validated badges (Zach: "just pass or fail").
- Mutation testing.
