# worker/: vibetracks.dev (PEP 0011b sign-in and sync, PEP 0011 §4 shares)

A Cloudflare Worker on `vibetracks.dev`: Vibe Tracks' own sign-in, the short-lived storage keys a signed-in machine
syncs with, your own tracks online, and view-only shares behind Cloudflare Access. It binds no bucket and stores no
tracks: each person's files live under `users/<their account id>/` in folder-sync's bucket, and everything the Worker
hands out or reads with is a temporary credential R2 scopes to one person's prefix.

| Path | Answer |
|---|---|
| `/` | the same page `vt serve` shows, plus `site/signin.js` and `site/account.js`: sign in with Google, then the exports your machines synced (`/me/…`), your Devices, Sign out |
| `/device?user_code=…` | approve a machine that ran `vt login` (or pressed Sign in in Vibe Tracks): RFC 8628 device authorization |
| `/api/auth/*` | Better Auth (`src/auth.ts`): Google sign-in, sessions in D1, the device grant, the bearer plugin |
| `POST /api/sync/credentials` | a machine's bearer session → R2 keys for `users/<its person>/`, 15 min (`src/creds.ts`); the shape folder-sync's credential process prints |
| `GET /api/me`, `POST /api/devices/revoke` | your account, your synced exports, your devices; sign one device out |
| `/me/<space>/<host>/<share>/<path>` | one file of one of your exports, read with a read-only key for your prefix (`src/me.ts`, `src/s3-bucket.ts`) |
| `/app/<version>/…`, `/dl/…`, `/install.sh`, `/install.cmd` | the page's code, the installers and the pinned sync engine: no data |
| `/s/<space>/<id>/…` | a share's export behind its own Access app (`src/access.ts`; needs the R2 binding, added only when a share goes live) |

- **Signed out, nothing.** `/api/me` and `/me/*` answer 401, the credentials endpoint 401 without a machine's bearer
  token, and every account route 503 until the secrets and the database exist.
- The pages that hold a session carry a strict Content-Security-Policy (this site's own code only, never framed). An
  export's `.html`, `.htm` and `.svg` are never served on this origin.
- `workers_dev` and `preview_urls` are off; the one route is the custom domain.
- `src/folder-sync-read.ts` is folder-sync's reference reader (with account roots) and `src/vendor/aws4fetch.js` the
  stock SigV4 signer, both vendored unchanged.

**Test** (no network, no login, no ports, no npm modules): `node --test worker/test/worker.test.ts`. The two-people
boundary, revocation, the signed-out shape and shares, and the mutations that must turn them red (the prefix scope, the
root's trailing slash, a cookie getting keys, a page reading by a URL's root, the Access token check). `tests/test_worker.py`
runs it in the Python gate.

**Prove sync end to end** (local, headless, fixture data, test keys, ports 4901-4911; stops what it starts):
`SYNC_PROOF_DIR=<scratch> FOLDER_SYNC_REPO=<folder-sync checkout> ENGINE_DIR=<build_sync_engine --out> RCLONE=<pinned rclone> node worker/test/sync-proof.mjs`.

**Check real R2 once** (the operator, with the parent token): `node worker/test/check-r2.mjs` (its header says which
variables it reads). It proves R2 scopes the minted keys the way the Worker relies on.

**Deploy:** `npm install --prefix worker`; the engine, rebuilt byte for byte from the pinned folder-sync commit
(`python3 scripts/build_sync_engine.py --folder-sync <checkout at that commit> --out <dir>`, which must match
`vibetracks/sync_engine.json`); `python3 worker/build_app.py --version <v> --engine <dir> [--wheel <whl>]` (it refuses
without `--engine`: a deploy replaces every asset, and the site would stop serving the engine); then
`npx --prefix worker wrangler deploy --config worker/wrangler.toml --var APP_VERSION:<v>`. The secrets
(`BETTER_AUTH_SECRET`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `R2_PARENT_ACCESS_KEY_ID`,
`R2_PARENT_SECRET_ACCESS_KEY`, and `SIGN_UP_EMAILS`, the invite list: only those emails can create an account, since an
account is storage; unset, nobody new can, and `*` lets anyone) are `wrangler secret put` values, never in
`wrangler.toml`; the D1 tables:
`npx --prefix worker wrangler d1 migrations apply DB --remote --config worker/wrangler.toml`.
