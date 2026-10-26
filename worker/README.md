# worker/: vibetracks.dev (PEP 0011a accounts, PEP 0011 §4 shares)

A Cloudflare Worker on `vibetracks.dev`: your own tracks after you sign in, and view-only shares behind Cloudflare
Access. It holds nobody's data.

| Path | Answer |
|---|---|
| `/` | the account page: the same `index.html` `vt serve` shows, plus `account/account.js`, which signs you in with Simple Hosted Files (Google) and shows the share your machines published into your own account (`vt login`, `vt publish`; PEP 0011a) |
| `/s/<space>/<id>/` | a share's page, its code at `/app/<version>/` |
| `/s/<space>/<id>/<path>` | `exports/<id>/<path>`, an exact key in the writer host's manifest, sha256-checked (needs the R2 binding, added only when a share goes live) |
| `/app/<version>/…`, `/app/vendor/…` | the page's code and vendored engines (Workers assets; no data, Access Bypass) |

- **The account page** reads each person's pack in their own browser with their own session; the Worker reads nothing.
  It carries a strict Content-Security-Policy and is never framed. A pack is drawn only for the account it names and
  only when its share admits that person (the display check).
- Every non-public share needs a valid `Cf-Access-Jwt-Assertion` for that share's own Access app: RS256 against the
  team's keys, its issuer and the share's AUD (`src/access.ts`).
- GET and HEAD only. The path is decoded once; an empty, `.`, `..` or `%2e%2e` segment, a backslash or an encoded
  slash is refused.
- Range requests, the manifest sha256 as the ETag, `Cache-Control: private, no-store` for a non-public share,
  `Referrer-Policy: no-referrer` always. `workers_dev` and `preview_urls` are off; the one route is the custom domain.
- `src/folder-sync-read.ts` is folder-sync's reference reader, vendored unchanged.

**Test** (no network, no login, no ports): `node --test worker/test/worker.test.ts`. It runs against an in-memory
stand-in for the R2 bucket and a test key pair for Access, and includes two mutations that must turn their boundary
tests red: dropping the token check, and dropping the account page's display check. `tests/test_worker.py` runs it in
the Python gate.

**Prove accounts end to end** (local, headless, fixture data, ports 4891-4894; stops what it starts):
`SHF_REPO=<simple-hosted-files checkout> PROOF_DIR=<scratch> node worker/test/accounts-proof.mjs`.

**Deploy:** `python3 worker/build_app.py --version <v>`, then
`npx wrangler deploy --config worker/wrangler.toml --var APP_VERSION:<v>`. Shares also need their Access apps and the
R2 binding first; `vt share apply` prints those steps.
