# 0011b — Sync is built in: sign in once, and your machines sync

> [!important] **Amended 2026-10-27: one identity, and your own view online.** The account moved out of Vibe Tracks
> before it went live. Sign-in, sessions and every person's storage keys are now **folder-sync-accounts**, folder-sync
> PEP 0003, which supersedes Decision 2 and the Worker half of Decision 1 below. vibetracks.dev mounts it at `/fs/`;
> `vt login` is `folder-sync login --server <server>`, and folder-sync is its own credential process. Your own tracks
> are online with no share and no setup. Both changes are in [the dated section at the end](#2026-10-27-one-identity-and-the-owners-view-online).

- **Status:** proposed 2026-10-25, built as a tracer bullet on `claude/vibetracks-0011-sync` (this repo) and
  `claude/folder-sync-builtin` (folder-sync). Final when Zach merges it. Amended 2026-10-27 (the last section).
- **Source:** Zach, Oct 25: "I want this to be more integrated into the application like obsidan sync. the user just
  downloads vibetracsk they don't need to think about the sync feature its already backed in". Then: "The sign in
  shouldn't come from simple hosted files though I think? it should probably be integrated like standalone.. as we
  don't need the other file aspects of this...? Please make a step by step guide of what I need to do once you fix
  this so I don't need to think". Earlier the same day: "for the online thing we need accounts... my sister and I will
  both want to use it and our file information needs to be kept separately", and "deploy this asap and finish
  building it all out".
- **Supersedes** PEP 0011a (accounts on Simple Hosted Files, per-file agent links, `vt publish`).
- **Amends** PEP 0011 §3 (folder-sync's ask 3, per-prefix credentials: done), §4 (who syncs a space), §8 (folder-sync is
  no longer a separate install) and §12 (cloud agents, per-person keys).

## In one sentence

A person installs Vibe Tracks and signs in once with Google; each of their machines then syncs its spaces through
folder-sync with keys that last 15 minutes and open one prefix of the bucket, `users/<their account id>/`, so R2 itself
keeps every person's files apart, and signing a machine out on vibetracks.dev stops it at its next refresh.

## The frame, named

- **"Like Obsidian Sync"** means zero setup: no key, no second tool, no sync settings. It does not mean a sync engine of
  our own or a database: the folder stays the database (PEP 0010), and folder-sync (rclone, R2) stays the engine.
- **Accounts are Vibe Tracks' own** (Zach's correction above): sign-in lives on vibetracks.dev's Worker. Simple Hosted
  Files is prior art only (it runs the same Better Auth on Workers and D1).
- **Sync carries spaces, and the online view rides on it.** A writer host's `vt export` already writes
  `<space>/exports/<share>/`; once spaces sync, those exports are in the person's own prefix, so vibetracks.dev reads them
  there. There is no "Publish from a machine" step and no 7-day link any more.

## Hard gates (pass or fail)

1. **One person can never read or write another person's data**, proven by tests that go red when the separation is
   removed.
2. **A person never handles a storage key.**
3. **A stolen laptop's access can be revoked from the account page.**

## Decision 1: where the files live and how a machine gets keys

| Criterion | Weight | Why this weight |
|---|---|---|
| Zero sync setup for the person (sign in once, then it runs, after a reboot too, through `vt service`) | 25 | Zach's ask, verbatim |
| Least hand-rolled auth | 20 | the boundary between two people is where a bug costs most |
| Linux, macOS and Windows, and headless for cloud agents | 15 | his machines, his sister's, and agents |
| Time to live | 15 | "deploy this asap" |
| Keeps "the folder is the database" | 15 | PEP 0010: plain files any tool reads; folder-sync's bucket contract |
| Cost | 10 | two people today, a few later |

| Option | Gates | Setup 25 | Hand-rolled 20 | OS 15 | Time 15 | Folder 15 | Cost 10 | Total /500 |
|---|---|---|---|---|---|---|---|---|
| **(a) R2 temporary credentials** the Worker signs per machine (R2's local JWT signing), scoped to `users/<id>/`, 15 min; folder-sync runs `vt sync credentials` as its credential process | pass · pass · pass (a revoked machine keeps its last key until it expires: ≤ 15 min) | 5 | 4 · R2 checks every request; ours is ~60 lines that sign a JWT | 5 · folder-sync and rclone already run on all three; the device code works over SSH | 4 · a Google client, one R2 token, five secrets | 5 · the bucket contract, under a root | 5 · R2's free tier | **465** |
| (b) The Worker proxies every S3 call, checking the session each time | pass · pass · pass (instant) | 5 | 1 · an S3 server for rclone: SigV4, listings, multipart, copies | 5 | 2 | 5 | 2 · every byte through the Worker, CPU-time limits | 345 |
| (c) Simple Hosted Files storage | Zach ruled it out | 4 | 3 | 3 · 7-day links | 3 | 1 · free plan: 3 files of 5 MB per person; a space is ~70 MB and ~1,200 files, so one packed file per space | 3 | 295 |
| (d1) A bucket per person and an R2 API token per machine, made through the Cloudflare API | pass · fail-ish (a long-lived storage key on disk) · pass (instant) | 5 | 2 · bucket and token lifecycles are ours; the Worker holds a token that can create tokens | 5 | 2 | 5 | 5 | 395 |
| (d2) AWS S3 with Cognito identity pools (`${cognito-identity.amazonaws.com:sub}` prefixes): the stock per-user-prefix pattern | pass · pass · pass | 4 | 4 | 5 | 1 · a new vendor, account and IdP | 5 | 3 · egress | 375 |
| (d3) Backblaze B2 application keys restricted to a name prefix, one per machine | pass · fail-ish (long-lived key) · pass (instant) | 5 | 3 | 5 | 2 · a new vendor | 5 | 4 | 405 |

**Decision: (a).** It is the only option where the separation between people is the storage's own check on every
request and nothing long-lived sits on a machine: a machine holds one revocable session token, and the keys it syncs
with are minted for its person's prefix and expire in 15 minutes. It is also what folder-sync's PEP 0001 §9 planned
("a short-lived R2 temporary credential limited to the agent's own prefix. A small Worker mints it").

**What R2 documents and what the stand-in assumes** (developers.cloudflare.com/r2/api/s3/temporary-credentials/, read
2026-10-25): a credential is bound to one bucket; `scope` (`object-read-write` here) or `actions`; `paths.prefixPaths`
("keys starting with any listed prefix"); signed locally as HS256 with the parent secret, the temporary secret being the
hex SHA-256 of the JWT and the session token `base64("jwt/" + JWT)`; it can never exceed its parent token. The page states
no maximum lifetime and does not spell out how a prefix scope treats a listing's `prefix` or a copy's source. The local
stand-in (folder-sync `e2e/r2standin`) assumes the strict reading of both (a listing's prefix and a copy's source must
lie inside the scope), so a client that passes it asks R2 for no more than it was given. Real R2 is verified once with
`node worker/test/check-r2.mjs` (the operator's setup guide, step A3), before the parent key goes into the Worker.

## Decision 2: sign-in

| Criterion | Weight |
|---|---|
| Least hand-rolled auth | 25 |
| Feels like Vibe Tracks' own sign-in, not a gate page | 20 |
| Signs a machine in (CLI, headless) and gives each machine a revocable grant | 20 |
| Time to live | 15 |
| Fits Workers and D1 | 10 |
| Cost | 10 |

| Option | Hand-rolled 25 | Own 20 | Machines 20 | Time 15 | Workers 10 | Cost 10 | Total /500 |
|---|---|---|---|---|---|---|---|
| **Better Auth** on the Worker: Google, D1, `deviceAuthorization` (RFC 8628), `bearer` | 5 | 5 · our card on our page | 5 · a device session per machine, listed and revoked | 4 | 5 · Simple Hosted Files runs it in production on D1 | 5 | **485** |
| Auth.js (`@auth/core`) | 4 · no device grant: RFC 8628 would be ours | 5 | 2 | 3 | 4 | 5 | 375 |
| Lucia's successors (Oslo + Arctic) | 2 · sessions and the device grant ours, by the book | 5 | 3 | 3 | 5 | 5 | 355 |
| Cloudflare Access with Google | 5 | 1 · Access's own login page | 2 · `cloudflared access login`, or long-lived service tokens per machine | 3 · a Zero Trust org and its IdP | 4 | 5 | 320 |
| A hosted IdP (Auth0, WorkOS, Clerk) | 5 | 4 | 4 · Auth0 has the device grant | 3 · a vendor, a tenant | 3 | 2 · per active user past a free tier | 380 |
| Simple Hosted Files | ruled out by Zach | | | | | | |

**Decision: Better Auth.** **How a machine signs in: the device authorization grant (RFC 8628).** `vt login` (or the
page's **Sign in**) shows a code and a link; the person opens the link on any device, signs in with Google, checks the
code and approves. WHY not a loopback redirect (RFC 8252, `vt login` opening a browser at `127.0.0.1:<port>`): it fails
over SSH, on a headless box and in a cloud agent's VM, where a device code works from a phone. WHY not "paste a token":
that is a person handling a secret (gate 2).

## How it works

1. **Sign in on a machine.** `vt login` → `POST /api/auth/device/code {client_id: "vt"}` → it prints `Sign in to sync:
   open https://vibetracks.dev/device?user_code=ABCD-EFGH and approve the code ABCD-EFGH`. The person approves at
   `/device`; `vt` polls `/api/auth/device/token` and receives a Better Auth session of its own: the device grant. It
   lives in `<vt home>/account.json` (0600), never in a space. Better Auth records the poll's User-Agent (`vibetracks/<v>
   (<host name>; <os>)`), which names the machine on the account page.
2. **Invite-only.** An account is storage (a prefix of the operator's bucket), so only the emails in the
   `SIGN_UP_EMAILS` secret can create one (Better Auth's user-create hook, `worker/src/signup.ts`); people who have an
   account always sign in. Unset or empty, nobody new can; `*` lets anyone. WHY closed by default: the operator puts the
   secrets in one at a time, and sign-in works before the list is set. WHY a secret: it holds real emails, and
   `wrangler.toml` is public.
3. **The owner check.** `<vt home>/sync-owner.json` remembers whose account this computer account's spaces sync to; a
   sign-in as someone else is refused (and its new session signed out). WHY: the prefix comes from the credentials, so a
   second person signing in on the same computer account would otherwise copy the first person's folders into their own
   prefix. folder-sync refuses the same thing at its end (a folder never changes account root).
4. **Keys, every round.** folder-sync runs `FOLDER_SYNC_CREDENTIAL_PROCESS` = `vt sync credentials`, which calls
   `POST /api/sync/credentials` with the bearer token. The Worker checks the session and signs, for that session's user
   only: `{bucket: folder-sync, scope: object-read-write, paths: {prefixPaths: ["users/<id>/"]}, sub, iss, aud, iat,
   exp: +15 min}`. folder-sync caches the keys in `~/.folder-sync/session.json` (0600) and asks again when less than
   `min(5 min, a third of their life)` is left: every ~10 minutes.
5. **A next machine joins by itself.** `vt init` on any new machine makes it the writer of an empty `home`. At its first
   sign-in (and every 5 minutes after), vt asks folder-sync which spaces the account holds (`folder-sync projects`): a
   space it lacks is added at `~/vt/<name>`, and a same-named space it only just made (no note of its own, vt init's
   stub `space.yaml`, which is moved to `<vt home>/replaced/`) is unpinned. Once the round has brought the other
   machines' copies, the one copy that holds `space.yaml` and notes becomes the pinned writer. A machine with notes of
   its own is never moved; two writers are left to the person (`vt space set-writer`), and said. WHY: without it the
   person's second machine shows none of their tracks until they run `vt space join`, which is thinking about sync.
6. **The layout.** Everything one person's machines write starts with their root (folder-sync's contract, amended):
   `users/<id>/<space>/hosts/<host-id>/…` (each machine's files and manifest) and `users/<id>/_trash/<space>/…`. Two
   people's `home` spaces never meet.
7. **It runs by itself.** `vt service run` (installed at login on Linux, macOS and Windows) and `vt serve`'s tick run a
   sync pass at most every 30 s, on every machine, in a thread of its own so a long first upload never holds back the
   10 s ingest. `vt sync now` and the first pass after a sign-in also look for new machines at once (`folder-sync sync
   --discover`); otherwise a new machine is found within 5 minutes. One pass at a time per vt home, across processes
   (an OS lock on `<vt home>/sync.lock`): the installer starts the service before `vt login`, so a new machine's first
   pass would otherwise run twice at once.
8. **One status line** in the page's settings menu: `Synced · 2 min ago`, `Syncing…`, `Offline · last synced 12:04`, or
   `Sign in to sync` with a **Sign in** button (it starts the device flow and shows `Approve ABCD-EFGH at <link>`).
9. **Online.** vibetracks.dev signs the person in with Google and reads the exports their machines synced, under their
   root only, with a read-only key it mints per request for that root. The page is the same page `vt serve` shows.
10. **Revoking.** The account page lists every device (machines and browsers); **Sign out this device** deletes that
   session. The machine's next refresh is refused (401 → `vt sync credentials` exits 3 → folder-sync exits 4 and drops
   its cached keys), so it stops within ~10 minutes, and any copy of its last key dies by the key's expiry (15 min). The
   emergency lever, for everyone at once: roll the parent R2 key in the R2 dashboard (every derived key dies at once).

## What holds each gate, and what proves it

| Gate | Layer | Where | Proved by (each mutation-tested red) |
|---|---|---|---|
| 1 | The prefix scope in every minted key | `worker/src/creds.ts` (`vt-mutation: the prefix scope`) | `worker/test/worker.test.ts`: without it, one person's machine reads the other's files; `worker/test/sync-proof.mjs`: a mutant Worker's keys read the other person's manifest through the R2 stand-in (200), the real one is refused (403) |
| 1 | The root's trailing slash, and `mint` refusing anything but one person's root | `creds.ts` (`userRoot`, `ONE_ROOT`) | unit: users `ownerABC123` and `ownerABC1234`; with both guards dropped the first reads the second |
| 1 | The root is the session's, never a URL's | `worker/src/app.ts` (`vt-mutation: the session's root`) | unit: a page reading by the host the URL names, with an unscoped key, shows the other person's tracks (red) |
| 1 | R2 itself (the stand-in in tests) | Cloudflare; folder-sync `e2e/r2standin` | the stand-in's own suite: 10 mutations of its rules, each red; folder-sync `e2e/scoped_test.go`: three machines, two people, every request inside its root |
| 1 | A folder never moves to another root; the owner check | folder-sync `internal/syncer` (`ErrRootChanged`); `vibetracks/core/sync.py` | folder-sync unit and e2e; `tests/test_sync.py` |
| 2 | No key on a person's screen | `vt login` shows a code; `vt sync credentials` refuses a terminal; keys only in 0600 files | `tests/test_sync.py`; the proof: no parent secret anywhere in any HOME, session files 0600 |
| 3 | Revocation | Better Auth sessions; `/api/devices/revoke`; the credentials endpoint checks the session each call | unit: a revoked machine gets 401; the proof (keys living 45 s there): A2 stopped 25 s after it was signed out on the account page, A1 kept syncing |

The end-to-end proof (`worker/test/sync-proof.mjs`) runs two people on three machines (three HOME folders), the real
Worker under `wrangler dev` (Better Auth on a local D1; email codes stand in for Google), the pinned engine installed
from the Worker's `/dl/`, and `rclone serve s3` behind the R2 stand-in, with a headless Chromium for every step a person
takes. A2 is a fresh machine as the installer leaves it (its `vt service` already running, no rclone yet) and joins the
account's spaces by itself. 57 checks, all green (2026-10-25); the run log, screenshots and the hero video (person B's
page sign-in) are in the setup guide's proof section.

## The pinned engine

`vibetracks/sync_engine.json` pins one folder-sync build per platform (linux and darwin on amd64 and arm64, windows on
amd64) by SHA-256. `scripts/build_sync_engine.py` builds them reproducibly from a folder-sync commit (`CGO_ENABLED=0
-trimpath -buildid=`; a second build gives the same bytes) and writes the pins; `worker/build_app.py --engine` puts the
same files on vibetracks.dev under `/dl/folder-sync/<version>/<os>-<arch>/`. `vibetracks install` runs `vt sync engine
--install` (download, check the pin, refuse a mismatch, nothing replaced) and then, in a terminal, `vt login`. So the
person installs Vibe Tracks and signs in; they never install folder-sync.

## Changes to PEP 0011 and 0011a

- **0011 §3, ask 3** ("v1 per-host prefix credentials"): done, as per-person roots with short-lived keys (folder-sync
  PEP 0002).
- **0011 §4, "Sync a space: the owner's machines only… v0 has one key for the whole bucket":** each person's machines
  sync under their own root with keys only for it. Shares to other people (`/s/<space>/<id>/` behind Access) are
  unchanged; a share that goes live names its owner's root in `SHARES` (`"root": "users/<id>/"`).
- **0011 §8, "folder-sync stays a separate install":** folder-sync is bundled (pinned, downloaded by `vibetracks
  install`). Neither imports the other still; the seam is the credential process and `folder-sync status --json`.
- **0011 §12:** cloud agents can now sync: `vt login` works headless (approve from a phone), and the VM holds a revocable
  device session, never a bucket key.
- **0011a:** superseded (its note says so). `vt publish`, the agent links, `vibetracks/core/account.py`,
  `worker/account/` and their tests are deleted; `vt login` is the device sign-in.

## Named limits

- **Revocation is not instant** for a key already handed out: ≤ ~10 min until the machine stops asking, ≤ 15 min until
  its last key expires. Rolling the parent R2 key is the instant, everyone-at-once lever.
- **A new machine is found within 5 minutes** by the others (folder-sync's cost model), at once on `vt sync now`.
- **A space with no note yet has no writer on a next machine** until one of the person's machines writes a note; a
  person who writes notes on two machines of one space first is asked to pick (`vt space set-writer`).
- **One person per computer account.** A second person on the same computer account is refused (gate 1); they use their
  own computer account.
- **The online view needs a share.** Superseded 2026-10-27: your own view is online by default, with no share and no
  setup (the last section).
- **Unverified here:** real R2's handling of a listing's prefix and a copy's source under a prefix scope (the stand-in
  is strict; `check-r2.mjs` checks the real thing); Windows (folder-sync's Windows path is unit-tested, not run there);
  the Workers CPU budget for a large evidence file (files over 1 MB are size-checked, not hashed).
- **The installers need a source until a wheel is published.** vibetracks.dev serves no wheel yet (the wheel still
  carries private paths, PEP 0011 §8/§9), and no one owns `vibetracks` on PyPI, so the served `install.sh` and
  `install.cmd` refuse without `VT_INSTALL_FROM` instead of falling back to that name (`worker/build_app.py`).
- **vibetracks.dev's Cloudflare zone refuses Python-urllib's default User-Agent** (403, measured 2026-10-25). vt sends
  its own on every request, tested; a stricter bot setting on the zone could still challenge machines.
- **Trash under each root** (`users/<id>/_trash/`): R2 lifecycle rules match a fixed prefix, so a 30-day expiry is
  one rule per person.

Decision record: this file. The WHY comments at the seams point here: `worker/src/creds.ts`, `worker/src/app.ts`,
`worker/src/auth.ts`, `vibetracks/core/sync.py`, folder-sync `internal/creds/process.go`.

## 2026-10-27: one identity, and the owner's view online

**Sources.**
- Zach, Oct 27: "What does success look like here for the login? I want it to be user friendly and I should be able to
  like login to vibetracks.dev into my account and see what I see locally".
- The same day, on sign-up: "Can you just make it public? so anyone can join?"
- One identity across Vibe Tracks, Robot Parts and folder-sync: folder-sync PEP 0003. It was agreed between the lanes
  the same day and relayed to this one.

### One identity (supersedes Decision 2 and the Worker half of Decision 1)

- **Sign-in, sessions and keys are folder-sync-accounts'.** vibetracks.dev's Worker forwards `/fs/*` to it unchanged
  through a service binding (`FOLDER_SYNC`; PEP 0003 §3.2). That covers:
  - the sign-in page `/fs/signin` (Google, whose callback is `https://vibetracks.dev/fs/api/auth/callback/google`);
  - the page that approves a machine, `/fs/device`;
  - `/fs/v1/me` and `/fs/v1/folders/…`;
  - a machine's keys, `/fs/v1/credentials`.
- **Vibe Tracks' own accounts are deleted, before they ever went live.** That means Better Auth (`worker/src/auth.ts`),
  the key minter (`creds.ts`), the sign-up list (`signup.ts`), the D1 `vibetracks-accounts`, `/api/*`, `/me/*` and
  `/device`.
  - Their old paths answer 410 with where sign-in went.
  - `/device` redirects to `/fs/device`.
  - The Worker now holds no secret, no database and no storage key.
- **On a machine** (`vibetracks/core/sync.py`):
  - `vt login` runs `folder-sync login --server <server>`. The machine's session is folder-sync's
    `~/.folder-sync/account.json`.
  - folder-sync is its own credential process (`folder-sync credentials --account <id>@<server>`, PEP 0003 §3.5). vt
    sets no `FOLDER_SYNC_CREDENTIAL_PROCESS`, drops any key from what it hands the engine, and has no
    `vt sync credentials` any more.
  - The owner check stays vt's: `sync-owner.json`. A pass signed in as another person syncs nothing.
  - The engine pin moves to folder-sync `v0-23fddac69516`, the build with `login`.
- **Sign-up is open** (`SIGN_UP_EMAILS=*` on folder-sync-accounts). The pages carry no wording that assumes a closed
  list. Each person's storage is capped by PEP 0003 §3.7's quota.
- **`/privacy` and `/terms`** on vibetracks.dev cover the one account across the three apps, operated by BAM Robotics
  (`worker/src/legal.ts`). Google's OAuth review asks for both before the sign-in is published.

### The owner's view online

**The decision (made in the brief).** The owner sees their own data by default, with no share and no setup:
- the machine computes the owner bundle;
- sync puts it in the person's own prefix;
- the Worker side serves it to that signed-in person only;
- the page is the same page in display-only capability (P6).

**How it is built.**

| Part | What | Where |
|---|---|---|
| The copy | The owner bundle as `vt state` writes it: `state.json` and every `tracks/<id>.json` byte for byte. `bundle.json` gets `capabilities: {}` and `online: {host, name}` (vt-bundle-1 gains the optional `online`). | `vibetracks/core/online.py` |
| Where it lives | `users/<id>/vibetracks/hosts/<machine>/bundle/…`: Vibe Tracks' own folder-sync project under the one account (apps.json: vibetracks → project vibetracks). A space named `vibetracks` is now refused. | `online.py` `PROJECT`, `config.RESERVED_SPACES` |
| Who sends it | The pinned writer of the home space, in its sync pass, at most once a minute, after the spaces (so every file its refs name is already up). | `sync.py` `_online_round` |
| How the page reads it | `account.js` maps the page's data seam to the account service, cookie plus `X-Folder-Sync` headers, every read naming `?owner=<the signed-in id>`. | `worker/site/account.js` |
| Freshness | "as of 22:45 (2 min ago), from desktop · laptop as of 18:02 · also from a-mac, sent 22:50". The writer's view is shown; another machine's copy is named, and can be picked in the account pill. | `bundle.js` `B.freshness`, `B.also` |
| Away from its machine | The page draws no part that belongs to a machine: no Sync section, no Sharing. Host-local wording reads "on desktop only". | `bundle.js` `B.online`, `B.onMachine`, `B.machine` |

How the page's data seam maps to the account service:
- `bundle.json`, `state.json` and `tracks/<id>.json` → `/fs/v1/folders/vibetracks/files/<host>/bundle/<path>`;
- a ref `f/<space>/<self|host>/<path>` → `/fs/v1/folders/<space>/files/<host>/<path>`, read from the person's own
  synced spaces;
- `f/local/…` is never asked for: a host-local file stays on its machine and the page says "on desktop only". A
  host-local KPI folder keeps its values (from the track file) and loses its points, and the page says so.

**The owner-audience scan.** It runs before the first write, as vt export's does.
- It refuses:
  - any file but the bundle's own;
  - any document the strict schemas refuse;
  - any bundle that isn't this machine's owner bundle;
  - this machine's session token anywhere.
- Absolute paths, machine names and the owner's emails stay, because only the owner reads them. Shares to other people
  keep the strict scan.
- Prompts and transcripts never go online. Adapters emit metadata only, and no field of the strict schemas can hold
  either. `tests/test_online.py` asserts it: it replays a Claude transcript that plants `VTCANARY-*` in every forbidden
  field through the real adapter, the event files and `vt state`, and finds none in the copy. The copy does hold the
  replay's sessions, so the check isn't vacuous. A planted leak turns the same check red.

**Forks decided here.**

1. **Who sends the view: the home writer only, not every machine.** Weights: see what I see locally 35, no setup 25,
   cost and bandwidth 15, least new mechanism 15, honest freshness 10.

   | Option | Score |
   |---|---|
   | Home writer only | **455** |
   | Every machine | 440 |

   Every machine scores 5 on freshness when the writer is off, but each extra copy is about 1.7 MB changing about 0.3
   MB a minute (measured on Zach's bundle). folder-sync also fetches every other machine's copy. A second copy (a
   writer that moved, two machines each pinned as writer) is still handled: the newest is shown and the others are
   named.
2. **Refs read the synced spaces; they aren't copied.** The page maps `f/<space>/…` to the person's own synced space
   files. Copying evidence into the copy would double the uploads of every series file that changes.
3. **The page learns it is away from its machine from `bundle.json`'s `online`, not from a new capability.** The
   capabilities stay {} (P6). Sync and Sharing are the machine's parts, not writes to tracks, and the act/signin
   "not a capability" decision of 2026-10-25 stands.

**Proof** (`worker/test/owner-view-proof.mjs`, 32 checks, all green on 2026-10-27).
- The setup:
  - one `wrangler dev` runs both Workers, bound as on vibetracks.dev;
  - folder-sync-accounts is a copy of `claude/folder-sync-v0` at 23fddac, with email codes instead of Google;
  - the R2 stand-in sits in front of `rclone serve s3`;
  - there are two people on two machines;
  - the pinned engine installs from the Worker's `/dl/`;
  - `vt login` is approved in a headless browser.
- A's page and A1's own `vt serve` of the same bundle show:
  - the same 14 tracks and states;
  - the same KPI chart points (the headline's mini chart, its drill-down's ECharts series and the 224 series rows);
  - the same waiting counts;
  - the same 36 test-history cells.
- B sees only B's. B's session asking for A's view by five addresses gets 404. Signed out gets 401.
- A copy of the account service with its owner check removed lets B read A's view (red). Restored, it's refused.

**Named limits.**
- **Revocation from a page.**
  - folder-sync-accounts has no device list or revoke route yet, so the Devices dialog is gone from vibetracks.dev.
  - Gate 3 now rests on `folder-sync logout` and the session's expiry.
  - This is written down for folder-sync-accounts' owner.
- **Types.** folder-sync-accounts serves no `.log`, `.mp4` or `.webm` as such, so a run's videos and logs aren't shown
  online. `.html` and `.svg` are served only under its CSP sandbox, so a report runs no script online.
- **A writer that is off** leaves the view as old as its last push. The freshness line says how old.
- **Cost.** About 0.4 GB a day of replaced copies goes into the 30-day `_trash/` for an active writer, measured from
  4.4 changed files every 30 s on Zach's bundle, at the one-a-minute cadence.
- **Locally the sidebar still says "Zach".** Online it names the signed-in person.
