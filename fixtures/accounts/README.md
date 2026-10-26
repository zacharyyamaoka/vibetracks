# fixtures/accounts/: a second person, for the accounts proof (PEP 0011a)

Two people, each with their own machine and their own space, all synthetic:

| Person | Email | Machine id | Space | Tracks |
|---|---|---|---|---|
| the owner | `owner@example.com` | `b55e9683-…` (`ws`) | `fixtures/spaces/home` + `work` | Side project, Fixture Robotics and its tracks |
| the sister | `sister@example.com` | `7c9e6679-7425-40de-944b-e07fc1f90ae7` | `sister/home` (here) | Garden beds, Piano practice |

Each person's `shares/me.yaml` names only their own email. The tests (`tests/test_account.py`) and the end-to-end proof
(`worker/test/accounts-proof.mjs`) copy both into two HOME folders, so the two never share a file, a link or a session.
The track titles and ids are distinct on purpose: an isolation check can then name which person a byte came from.

The sister's KPI points sit in the week before the fixture clock (`2026-10-09T19:00:00Z`, `fixtures/README.md`).
