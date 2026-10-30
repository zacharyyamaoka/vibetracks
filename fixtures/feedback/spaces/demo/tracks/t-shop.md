---
vibe-track: 1
vibe-id: t-shop
vibe-title: Checkout app
vibe-priority: 1
vibe-goal: Every checkout completes
vibe-kpi:
- producers/app
- producers/nightly
vibe-spec:
  repo: github.com/example/app
  branch: main
  suites:
    unit: {runner: unittest, start: tests, title: Unit tests}
---

# Checkout app

A synthetic track for the issue tracker (PEP 0016): its producers file issues of every kind, its spec producer's
release runs prove them, and two agents hold leases on them.
