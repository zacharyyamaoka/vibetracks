// The Worker's entry: every route is app.ts. Deploy config (wrangler.toml): vars APP_VERSION, ACCESS_TEAM_DOMAIN,
// SHARES; the service binding FOLDER_SYNC (folder-sync-accounts, the one account, mounted at /fs/); the ASSETS binding;
// an R2 binding BUCKET only once a share goes live. No secret, no database and no storage key: sign-in, sessions and
// every person's keys are folder-sync-accounts' (folder-sync PEP 0003), so nothing here can read anyone's files.

import { handle, type Env } from "./app.ts";

export type { Env } from "./app.ts";

export default {
	async fetch(request: Request, env: Env): Promise<Response> {
		return handle(request, env);
	},
};
