# worker/: shares online, view-only (PEP 0011 §4)

A Cloudflare Worker that serves a share's export from folder-sync's bucket, behind Cloudflare Access.

| Path | Answer |
|---|---|
| `/s/<space>/<id>/` | the page (the same `index.html` `vt serve` shows), its code at `/app/<version>/` |
| `/s/<space>/<id>/<path>` | `exports/<id>/<path>`, an exact key in the writer host's manifest, sha256-checked |
| `/app/<version>/…`, `/app/vendor/…` | the page's code and vendored engines (Workers assets; no data, Access Bypass) |

- Every non-public share needs a valid `Cf-Access-Jwt-Assertion` for that share's own Access app: RS256 against the
  team's keys, its issuer and the share's AUD (`src/access.ts`).
- GET and HEAD only. The path is decoded once; an empty, `.`, `..` or `%2e%2e` segment, a backslash or an encoded
  slash is refused.
- Range requests, the manifest sha256 as the ETag, `Cache-Control: private, no-store` for a non-public share,
  `Referrer-Policy: no-referrer` always. `workers_dev` and `preview_urls` are off (`wrangler.toml`).
- `src/folder-sync-read.ts` is folder-sync's reference reader, vendored unchanged.

**Test** (no network, no login, no ports): `node --test worker/test/worker.test.ts`. It runs against an in-memory
stand-in for the R2 bucket and a test key pair for Access, and includes a mutation that drops the token check from
the source and must turn the boundary test red. `tests/test_worker.py` runs it in the Python gate.

**Deploy** is the owner's step, never an agent's: `vt share apply` prints the Access apps to create, the `[vars]` to
set (`ACCESS_TEAM_DOMAIN`, `APP_VERSION`, `SHARES`), `python3 worker/build_app.py --version <v>` and the
`wrangler deploy` line.
