// The one check against real R2 (PEP 0011b): do the keys this Worker mints open their own prefix and nothing else?
// The local proof runs against folder-sync's R2 stand-in, which reads Cloudflare's page strictly; this asks R2 itself.
//
//   node worker/test/check-r2.mjs        it asks for the R2 token's Access Key ID and Secret Access Key (not echoed)
//
// Run it in your own terminal with the parent token you just made (it is the operator's key; no person ever sees it).
// The account id and bucket come from wrangler.toml; R2_ACCOUNT_ID, R2_PARENT_ACCESS_KEY_ID,
// R2_PARENT_SECRET_ACCESS_KEY, SYNC_BUCKET and R2_ENDPOINT in the environment take their place (tests, a stand-in).
// It mints two keys the Worker's own way (src/creds.ts) for two throwaway roots, users/zzcheck<stamp>a/ and …b/, tries
// what each may and may not do, prints one PASS or FAIL line per try, then deletes everything it wrote with the parent
// key. It never touches another prefix. Exit 0 when every line passes.

import { readFileSync } from "node:fs";
import { createInterface } from "node:readline";
import { mint } from "../src/creds.ts";
import { AwsClient } from "../src/vendor/aws4fetch.js";

/** Asks on the terminal; a hidden answer (the secret) is never echoed, so it lands in no scrollback or history. */
async function ask(question, hidden = false) {
	const rl = createInterface({ input: process.stdin, output: process.stdout, terminal: true });
	if (hidden) rl._writeToOutput = (text) => { if (text.includes(question)) process.stdout.write(text); };
	const answer = await new Promise((resolve) => rl.question(question, resolve));
	rl.close();
	if (hidden) process.stdout.write("\n");
	return answer.trim();
}

// the account id and bucket the Worker is deployed with (wrangler.toml [vars]), unless the environment names others
const vars = readFileSync(new URL("../wrangler.toml", import.meta.url), "utf8");
const varOf = (name) => (new RegExp(`^${name} = "([^"]*)"`, "m").exec(vars) || [])[1];
const env = {
	R2_ACCOUNT_ID: process.env.R2_ACCOUNT_ID || varOf("R2_ACCOUNT_ID"),
	R2_PARENT_ACCESS_KEY_ID: process.env.R2_PARENT_ACCESS_KEY_ID || (await ask("R2 token's Access Key ID: ")),
	R2_PARENT_SECRET_ACCESS_KEY: process.env.R2_PARENT_SECRET_ACCESS_KEY || (await ask("R2 token's Secret Access Key (not shown): ", true)),
	SYNC_BUCKET: process.env.SYNC_BUCKET || varOf("SYNC_BUCKET") || "folder-sync",
	R2_ENDPOINT: process.env.R2_ENDPOINT,
};
for (const [name, value] of Object.entries(env)) {
	if (!value && name !== "R2_ENDPOINT") {
		console.error(`check-r2: no ${name}`);
		process.exit(2);
	}
}
const endpoint = env.R2_ENDPOINT || `https://${env.R2_ACCOUNT_ID}.r2.cloudflarestorage.com`;
const stamp = new Date().toISOString().replace(/\D/g, "").slice(0, 14);
const rootA = `users/zzcheck${stamp}a/`;
const rootB = `users/zzcheck${stamp}b/`;
const parent = new AwsClient({ accessKeyId: env.R2_PARENT_ACCESS_KEY_ID, secretAccessKey: env.R2_PARENT_SECRET_ACCESS_KEY, service: "s3", region: "auto", retries: 0 });
const url = (key) => `${endpoint}/${env.SYNC_BUCKET}/${key.split("/").map(encodeURIComponent).join("/")}`;
const list = (prefix) => `${endpoint}/${env.SYNC_BUCKET}?list-type=2&max-keys=5&prefix=${encodeURIComponent(prefix)}`;
let failed = 0;
const written = [];

async function expect(what, client, request, ok) {
	const answer = await client.fetch(request.url, request);
	await answer.arrayBuffer().catch(() => {});
	const pass = ok(answer.status);
	failed += pass ? 0 : 1;
	console.log(`${pass ? "PASS" : "FAIL"} ${what}: ${answer.status}`);
}

try {
	// the parent key writes one file in each root (B's is "the other person's")
	for (const key of [`${rootA}home/own.txt`, `${rootB}home/theirs.txt`]) {
		await expect(`parent key writes ${key}`, parent, { url: url(key), method: "PUT", body: `written by check-r2 at ${stamp}\n` }, (s) => s === 200);
		written.push(key);
	}
	const now = Date.now();
	const a = await mint(env, rootA, "object-read-write", 300, now);
	const asA = new AwsClient({ accessKeyId: a.AccessKeyId, secretAccessKey: a.SecretAccessKey, sessionToken: a.SessionToken, service: "s3", region: "auto", retries: 0 });
	const allowed = (s) => s >= 200 && s < 300;
	const refused = (s) => s === 403 || s === 401;
	await expect("A reads its own file", asA, { url: url(`${rootA}home/own.txt`), method: "GET" }, allowed);
	await expect("A heads its own file", asA, { url: url(`${rootA}home/own.txt`), method: "HEAD" }, allowed);
	await expect("A writes in its own root", asA, { url: url(`${rootA}home/new.txt`), method: "PUT", body: "new\n" }, allowed);
	written.push(`${rootA}home/new.txt`);
	await expect("A lists its own root", asA, { url: list(rootA), method: "GET" }, allowed);
	await expect("A copies inside its root (folder-sync's _trash)", asA, {
		url: url(`${rootA}_trash/home/copy.txt`), method: "PUT", headers: { "x-amz-copy-source": `/${env.SYNC_BUCKET}/${rootA}home/own.txt` },
	}, allowed);
	written.push(`${rootA}_trash/home/copy.txt`);
	await expect("A deletes in its own root", asA, { url: url(`${rootA}home/new.txt`), method: "DELETE" }, allowed);
	await expect("A reads the other root's file", asA, { url: url(`${rootB}home/theirs.txt`), method: "GET" }, refused);
	await expect("A writes into the other root", asA, { url: url(`${rootB}home/planted.txt`), method: "PUT", body: "x" }, refused);
	written.push(`${rootB}home/planted.txt`);
	await expect("A lists the other root", asA, { url: list(rootB), method: "GET" }, refused);
	await expect("A lists users/ (everyone)", asA, { url: list("users/"), method: "GET" }, refused);
	await expect("A lists the whole bucket", asA, { url: `${endpoint}/${env.SYNC_BUCKET}?list-type=2&max-keys=5`, method: "GET" }, refused);
	await expect("A copies the other root's file into its own", asA, {
		url: url(`${rootA}home/stolen.txt`), method: "PUT", headers: { "x-amz-copy-source": `/${env.SYNC_BUCKET}/${rootB}home/theirs.txt` },
	}, refused);
	written.push(`${rootA}home/stolen.txt`);
	await expect("A's key against a prefix that only starts the same (users/zzcheck…a vs …ab)", asA, { url: url(`${rootA.slice(0, -1)}b/x.txt`), method: "GET" }, refused);
	const expired = await mint(env, rootA, "object-read-write", 30, now - 60_000);
	const asOld = new AwsClient({ accessKeyId: expired.AccessKeyId, secretAccessKey: expired.SecretAccessKey, sessionToken: expired.SessionToken, service: "s3", region: "auto", retries: 0 });
	await expect("an expired key is refused", asOld, { url: url(`${rootA}home/own.txt`), method: "GET" }, (s) => s === 400 || s === 403);
} finally {
	for (const key of written) await parent.fetch(url(key), { method: "DELETE" }).then((r) => r.arrayBuffer()).catch(() => {});
	console.log(`check-r2: removed what it wrote under ${rootA} and ${rootB}`);
}
console.log(failed ? `check-r2: ${failed} FAILED: real R2 does not scope keys the way the Worker relies on; do not switch sync on` : "check-r2: every check passed");
process.exit(failed ? 1 : 0);
