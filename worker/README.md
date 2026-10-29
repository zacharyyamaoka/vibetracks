# worker/: vibetracks.dev

A Cloudflare Worker on `vibetracks.dev`. It serves the page, its code and installers, and view-only shares behind
Cloudflare Access. It also mounts the one account across Vibe Tracks, Robot Parts and folder-sync at `/fs/`
(folder-sync-accounts, folder-sync PEP 0003; Vibe Tracks PEP 0011b, amended 2026-10-27).

It holds no sign-in, no session, no database and no storage key. Every person's files live under
`users/<their account id>/` in folder-sync's bucket. folder-sync-accounts reads them for the signed-in person only,
with a key it scopes to that person's own folder.

| Path | Answer |
|---|---|
| `/` | The same page `vt serve` shows, plus `site/account.js`. Signed in, it shows your own view: the owner bundle the machine that writes your home space put online (`users/<id>/vibetracks/hosts/<machine>/bundle/`), read through `/fs/v1/folders/…` with your session. Signed out, it is the landing page (`site/landing/index.html`), with a Sign in link to `/fs/signin`: who is signed in is asked of the account service (`/fs/v1/me` with the request's cookie; no cookie at all is signed out without asking), and when it can't say, `/` is the page as above. |
| `/fs/*` | folder-sync-accounts through the `FOLDER_SYNC` service binding, unchanged (method, URL, body, cookies, Origin). It covers sign-in (`/fs/signin`, Google), approving a `vt login` (`/fs/device`), `/fs/v1/me`, `/fs/v1/folders/…` and a machine's keys (`/fs/v1/credentials`). |
| `/privacy`, `/terms` | The shared account's privacy policy and terms (`src/legal.ts`), operated by BAM Robotics. |
| `/app/<version>/…`, `/dl/…`, `/install.sh`, `/install.cmd` | The page's code, the installers and the pinned sync engine. No data. |
| `/s/<space>/<id>/…` | A share's export behind its own Access app (`src/access.ts`). It needs the R2 binding, which is added only when a share goes live. |
| `/api/*`, `/me/*` | 410. Vibe Tracks' own accounts were retired before they went live. `/device` redirects to `/fs/device`. |

- **Signed out, nothing.** The account service answers `/fs/v1/me` and every folder read with 401.
- **The page holds a session**, so it carries a strict Content-Security-Policy (this site's own code only, never
  framed). A person's `.html` or `.svg` is served only under the account service's own CSP sandbox.
- `workers_dev` and `preview_urls` are off; the one route is the custom domain.

**Test** (no network, no login, no ports, no npm modules): `node --test worker/test/worker.test.ts`. It covers the
`/fs/` mount (forwarded exactly as sent, the answer as it is), the retired routes, the page and its policy, the legal
pages, and shares, with the Access token mutation that must go red. `tests/test_worker.py` runs it in the Python gate.

**Prove the owner's view end to end** (local, headless, fixture data, test keys, ports 4934-4938; it stops what it
starts):

```
PROOF_DIR=<scratch> ACCOUNTS=<folder-sync checkout>/accounts ACCOUNTS_NODE_MODULES=<its node_modules> \
ENGINE_DIR=<scripts/build_sync_engine.py --out> RCLONE=<pinned rclone> R2STANDIN=<built e2e/r2standin> \
node worker/test/owner-view-proof.mjs
```

**Deploy:**
1. `npm ci --prefix worker`.
2. Rebuild the engine byte for byte from the pinned folder-sync commit:
   `python3 scripts/build_sync_engine.py --folder-sync <checkout at that commit> --out <dir>`. It must match
   `vibetracks/sync_engine.json`.
3. `python3 worker/build_app.py --version <v> --engine <dir>`. It refuses without `--engine`, because a deploy replaces
   every asset and the site would stop serving the engine.
4. `npx --prefix worker wrangler deploy --config worker/wrangler.toml --var APP_VERSION:<v>`.

folder-sync-accounts must already be deployed on the same Cloudflare account (the service binding names it), with its
secrets set: until they are, `/fs/v1/me` answers 503.
