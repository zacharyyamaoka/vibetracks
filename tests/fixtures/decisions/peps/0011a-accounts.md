# 0011a — Accounts: each person signs in with Google and sees only what their own machines published

> **Superseded 2026-10-25 by [PEP 0011b](0011b-sync.md)** (sync built in). Zach, the same day: "The sign in shouldn't
> come from simple hosted files though I think? it should probably be integrated like standalone.. as we don't need the
> other file aspects of this". Accounts are now Vibe Tracks' own (Better Auth on this Worker); each person's machines
> sync their spaces under their own prefix with short-lived keys, and vibetracks.dev reads the exports from there. So
> `vt publish`, the per-file agent links, the `vt-pack/1` file, `vibetracks/core/account.py`, `worker/account/` and their
> tests are gone, and `vt login` is the device sign-in. This record stays for its history: the criteria and the hard
> gate carried over unchanged.

- **Status:** superseded 2026-10-25 by 0011b; was proposed 2026-10-25, built as a tracer bullet on
  `claude/vibetracks-0011-accounts`.
- **Source:** Zach, Oct 25: "100% for the online thing we need accounts. please setup an agent to set up oath with
  google. Like my sister and I will both want to use it and our file information eeds to be keep seperatly". Earlier
  the same day: "Yes please deploy this asap and finish building it all out".
- **Amends** PEP 0011: §4 (who sees what online), §12 (the addendum it held for accounts), N5 (the `me` share).
- **Builds on** Simple Hosted Files, Zach's own accounts service (its `SPEC.md` v2.x): Google sign-in, one account
  across his apps, files private to each account. Its rule: never hand-roll sign-in, tokens or storage next to it.

## 1. (body cut for the fixture)
