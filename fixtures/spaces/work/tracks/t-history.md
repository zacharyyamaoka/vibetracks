---
vibe-track: 1
vibe-id: t-history
vibe-title: History fixture
vibe-parent: t-history-parent
vibe-priority: 1
vibe-spec:
  repo: local/fixture-history
  branch: main
  suites:
    tests:
      runner: pytest
      title: Tests
      start: tests
---

# History fixture

The history fixture: a spec producer folder holding only the frozen view grid (12 first-parent commits).
