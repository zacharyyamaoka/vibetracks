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

## In one sentence

Your machines publish your shares into **your own** Simple Hosted Files account; vibetracks.dev signs you in with
Google and shows only what is in your account; the site itself holds nobody's data.

## Criteria, then options

**The hard gate (pass or fail):** Zach's data and his sister's never cross, proved by a test that goes red when the
isolation is removed.

| Criterion | Weight | Why this weight |
|---|---|---|
| The sister signs up and uses it with nothing configured per person by Zach (an invite at most) | 25 | his words: "my sister and I will both want to use it" |
| Least hand-rolled auth and storage | 20 | the house rule, and the boundary between two people is where bugs cost most |
| Works from each person's machines through the CLI; an agent can do it unaided | 20 | the machines publish; nobody uploads by hand |
| Time to live | 15 | "deploy this asap" |
| Fits the folder and contract model (or says what changes) | 10 | PEP 0010: views read bundles; PEP 0011 §4: exports by allowlist |
| Cost | 10 | two people today, a few later |

| Option | Self-serve 25 | Least hand-rolled 20 | CLI / agent 20 | Time to live 15 | Fits 10 | Cost 10 | Total /500 |
|---|---|---|---|---|---|---|---|
| **(a) Simple Hosted Files accounts**: each machine publishes into its person's account; the page reads it with that person's session | 5 · she signs in with Google, nothing to set up | 5 · sign-in, sessions, storage, per-account isolation, revocation are all the service's | 3 · one pasted line per machine; the link lasts 7 days (5 once the proposed renewing links land) | 4 · one `apps.json` line plus Zach's `deploy-live.mjs`; this Worker deploys today | 4 · the export, its allowlist and leak scan are unchanged; a pack wraps them | 4 · free: 3 Vibe Tracks files, 5 MB each, per person; Pro $4/month across his apps | **425** |
| (b) Cloudflare Access with Google, plus per-person storage the Worker maps | 2 · Zach adds each person to a policy, and each machine needs a write credential he mints | 2 · Access proves who; the write API, prefixes, quotas and versions are ours | 2 · `cloudflared access login` per machine per session, or a service token per machine | 1 · a Zero Trust org, a Google IdP and its OAuth client, the apps: all his clicks (wrangler has no Access scope) | 4 · §4 already assumes Access | 5 · free to 50 users | 235 |
| (c1) Simple Hosted Files sign-in, our own per-person R2 storage | 5 | 1 · storage, writes and quotas next to the service: what its rule forbids | 3 | 3 | 3 | 5 | 330 |
| (c2) Firebase or Supabase (stock auth plus row-level storage) | 5 | 4 · stock, but a second account system beside Zach's one account | 3 | 2 · a new vendor, project and keys | 2 | 4 | 355 |

**Decision: (a).** It is the only option where nothing per person is ours: the sister's isolation from Zach is the same
per-account rule that keeps every Simple Hosted Files user's files apart (`user_id` on every read and write, 404 for
anyone else's), not code we wrote.

## How a machine publishes

The machine credential is decided on its own, because it sits on a machine that runs agents all day.

| Machine credential | Least privilege 35 | Revocable without the machine 20 | No weekly human step 20 | Exists today 25 | Total /500 |
|---|---|---|---|---|---|
| **(i) the file's agent link, edit mode** (SPEC v2.8): read and replace ONE file | 5 | 5 · Agent links on the account page | 1 · 168 h at most | 5 | **420** |
| (ii) a session from an email code | 1 · a session is account-wide, across every app (its ArUco Studio designs too) | 2 | 5 | 1 · production has no email sender | 200 |
| (iii) a device code (Better Auth's `device-authorization` plugin) giving a session | 1 | 3 | 5 | 2 · the plugin ships; the service must adopt it | 245 |
| (iv) a **renewing** agent link (proposed to Simple Hosted Files) | 5 | 5 | 5 | 2 | 425 |

**v1 is (i); the target is (iv).** The gap is written as a proposal in the service's own style,
`simple-hosted-files/docs/proposals/v2.12-renewing-agent-links.md` (uncommitted there, Zach's call): `renew: true`
makes a link's expiry slide while the machine uses it; revoking still cuts it at once. Nothing in Vibe Tracks works
around the 7 days: `vt publish` warns 48 h before, and the person makes a new link.

**The flow.**

1. On vibetracks.dev, signed in: **Publish from a machine**, a space and a share (default `home` / `me`). The page
   creates the file `<space>.<share>` in the person's account (app `vibetracks`) if it is not there, holding only
   whose account it is (`account`, their email), then makes a 7-day edit link and shows one line: `vt login <link>`.
2. On the machine that writes that space: `vt login <link>`. It refuses unless the link is for app `vibetracks`, an
   edit link, a file named `<space>.<share>` for a share this machine writes, and **the account the file is in is
   admitted by that share's audience**. The link is kept in `<VT_HOME>/accounts.json` (mode 0600), never in a space.
3. `vt publish`: the share's export exactly as `vt export` builds it (owner computation restricted to the share, the
   §4 allowlist, the leak scan before anything leaves), packed into one file and pushed with `If-Match`. It checks the
   binding again; sends nothing when only the compute time changed; refuses a file another machine wrote since (one
   writer per file, §1; `vt login` again is the take-over).

## The pack: `vt-pack/1`

One gzip of one JSON document: `{schema, account, share, title, audience, files}`. `files` maps each export path to
its text, or `{"base64": …}` for anything that is not text. The files are the export's, byte for byte, so the page
online reads exactly what `vt serve --as <share>` shows (§6: one page everywhere). Content type `application/gzip`,
extension `.vtpack.gz`. Its own code checks it (`vibetracks/core/account.py`, `worker/account/account.js`), as with
`vt-spec-tree/1` (§2), so no schema file is added.

## The page on vibetracks.dev

- `/` is the same page `vt serve` shows, plus `worker/account/account.js`, put in before the page's `app.js`. It signs
  the person in with the Simple Hosted Files SDK (its sign-in flow, drawn as a small card: Google in production, the
  email code in dev), lists their `vibetracks` files, and feeds the page the chosen pack through the page's own data
  seam (`VT.B.source`, `VT.B.urlFor`, the hooks Storybook uses). The page is unchanged and display only (P6): the
  bundle is a share bundle, `capabilities: {}`.
- **The display check:** a pack is drawn only when its `account` is the signed-in person and its share's audience
  admits them. It is the independent half of `vt login`'s binding.
- **The Worker holds nobody's data.** Each person's pack is read in their own browser with their own session. The
  Worker serves the page's code, binds **no** bucket until a share goes live, and answers 404 for every data path.
  `/` carries a strict Content-Security-Policy (scripts from this site and the accounts server only; never framed),
  because the page holds the person's session.
- An `.html`, `.htm` or `.svg` evidence file is never made a `blob:` URL there (it would run as this origin, beside
  the session); reports and tabs stay on `vt serve` and on share links.
- Sign-out reloads the page, so nothing of one person's pack outlives their session in a tab.

## What holds the hard gate, and what proves it

| Layer | Where | Proved by (each mutation-tested red once) |
|---|---|---|
| 1. Every file is its account's | Simple Hosted Files (`findOwnedFile`, `user_id = ?`) | `worker/test/accounts-proof.mjs`: each session gets 404 for the other's file, 401 signed out |
| 2. The binding: a link is bound only when the share admits the account the file is in; checked again at each push | `vibetracks/core/account.py` (`admits`, `vt-mutation: the account binding`) | `tests/test_account.py`: both directions; dropping it lets each person's tracks into the other's account (red) |
| 3. Each machine holds only its own links | `<VT_HOME>/accounts.json`, 0600 (`vt-mutation: the per-person store`) | `tests/test_account.py`: one store for both homes turns the gate red |
| 4. The display check | `worker/account/account.js` (`vt-mutation: the display check`) | `worker/test/worker.test.ts` and the proof: without it, a crossed pack is drawn (red); with it, refused |
| 5. The Worker holds nothing | `worker/src/index.ts`, `wrangler.toml` (no R2 binding) | `worker.test.ts`: every data path 404, signed out; the deployed site checked with curl, signed out |

The end-to-end proof runs two people on two machines (two HOME folders), the real Simple Hosted Files dev server, this
Worker under `wrangler dev` and a headless Chromium, fixture data only (`fixtures/accounts/`). It checks both
directions, the signed-out visitor, the wrong link on each machine, each pack against `vt export` byte for byte and for
machine ids and paths, and both mutations, then puts everything back:

    SHF_REPO=<simple-hosted-files checkout> PROOF_DIR=<scratch> node worker/test/accounts-proof.mjs

## Changes to PEP 0011

- **§4, "People are emails… Vibe Tracks keeps no accounts."** Still true: the accounts are Simple Hosted Files'. Your
  own tracks online are no longer a `shares/me.yaml` behind an Access app: the `me` share is published into your
  account and shown to you signed in (N5's "the first share is `me`" becomes this).
- **§4, shares to other people** (named emails, a domain, the public) stay as written: an export in the space, served
  by this Worker behind Cloudflare Access. Until the first one goes live the Worker binds no bucket; `vt share apply`
  prints the R2 block with the other steps.
- **The Worker** has one route, the custom domain `vibetracks.dev` (its front page is the account page); `workers_dev`
  and `preview_urls` stay off.
- **§12** is partly answered: "a publisher that holds its own credential" is `vt publish` with a per-file link (not a
  token in the keyring). Members and roles in `space.yaml`, per-person folder-sync keys, editing by other people and
  link shares still wait.

## Named limits

- **A link lasts 7 days** until the renewing links proposal lands; then it renews while used.
- **The free plan** holds 3 Vibe Tracks files per person (one per published share) and 5 MB per file. A bigger share
  lowers `include.evidence`; more shares need Pro, or an `apps.json` free override (Zach's pricing call).
- **Versions:** each push is a kept version (kind `agent`) until the service's 30-day thinning; the proposal's
  `X-Save-Kind: auto` fixes that too. `vt publish` sends nothing when nothing changed.
- **Google's consent screen** names the accounts server's domain until vibetracks.dev gets its own sign-in host
  (SPEC v2.9: a Google OAuth client of Zach's, plus a proxy here).
- **Reports and tabs** (HTML) are not shown on vibetracks.dev (see above); the default share level leaves them out.
- **Publishing is a command** (`vt publish`); running it from `vt tick` / the service at the export cadence is next.
- **Sharing between two accounts** (Zach showing his sister a track) is not built: Simple Hosted Files has no sharing
  (its v1 §9). The binding already allows it safely: a share whose audience names her may be published into a file in
  her account through a link she makes.
