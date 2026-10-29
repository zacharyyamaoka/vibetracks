// The Worker on bare Node (node --test worker/test/worker.test.ts; no npm modules, no network, no ports, no login).
//
// What must hold:
// - PEP 0011 §4, shares: a non-public share's files need a valid Access token for that share's own app; a file is an
//   exact manifest lookup under exports/<id>/; ".." and "%2e%2e" are refused; Range, ETag, no-store, no-referrer.
// - folder-sync PEP 0003 (one identity, 2026-10-27): every /fs/* request reaches folder-sync-accounts exactly as sent
//   (method, URL, body, cookies, Origin, X-Folder-Sync headers), and its answer comes back as it is (Set-Cookie
//   included); this Worker keeps no sign-in, no session and no storage key: its old routes answer 410 and say where
//   sign-in went, and nothing it serves holds anyone's files.
// - The page is the one vt serve shows plus site/account.js before app.js, under a strict policy, never framed; /privacy
//   and /terms cover the one account across the apps.
//
// The account service itself (its two-people boundary, sessions, keys) is folder-sync's, tested there; the end to end
// of both together is test/owner-view-proof.mjs.

import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { existsSync, readFileSync, unlinkSync, writeFileSync } from "node:fs";
import { after, before, test } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import { forgetKeys } from "../src/access.ts";
import { handle, PAGE_POLICY, rawPath, segments, type Env } from "../src/app.ts";
import { MemoryBucket } from "./memory-bucket.ts";

const WRITER = "b55e9683-7854-4121-a56a-9bae7c3ab1da";
const TEAM = "fixture-team.cloudflareaccess.com";
const ISS = `https://${TEAM}`;
const AUD_ME = "aud-home-me-0123456789abcdef";
const VERSION = "0.4.0";
const SERIES = "0123456789abcdefghijklmnopqrstuvwxyz\n";
const WORKER = new URL("..", import.meta.url);
/** The landing page as build_app.py lays it out: the repo's own file, so the test reads what ships. */
const LANDING = readFileSync(new URL("../site/landing/index.html", WORKER), "utf-8");
/** The one session cookie the fixture account service knows; any other cookie is signed out. */
const SESSION = "fs_session=signed-in-owner";

type Handle = typeof handle;
let signer: CryptoKey;
let stranger: CryptoKey;
let realFetch: typeof fetch;

function manifest(project: string, host: string, files: Record<string, string>) {
	return {
		schema: "folder-sync-manifest/1",
		project,
		host_id: host,
		host_name: host === WRITER ? "ws" : "sister-laptop",
		seq: 1,
		generated_at: "2026-10-09T19:00:00Z",
		files: Object.entries(files).map(([path, text]) => ({
			path,
			size: Buffer.byteLength(text),
			mtime: "2026-10-09T19:00:00Z",
			sha256: createHash("sha256").update(text).digest("hex"),
			written_at: "2026-10-09T19:00:00Z",
		})),
	};
}

function assets() {
	return {
		async fetch(request: Request): Promise<Response> {
			const path = new URL(request.url).pathname;
			if (path === `/app/${VERSION}/index.html`) {
				return new Response('<link rel="stylesheet" href="static/home.css">\n<script src="static/app.js"></script>\n', { headers: { "Content-Type": "text/html" } });
			}
			if (path === `/app/${VERSION}/landing/index.html`) {
				return new Response(LANDING, { headers: { "Content-Type": "text/html" } });
			}
			if (path === `/app/${VERSION}/static/app.js`) return new Response("// the page\n", { headers: { "Content-Type": "text/javascript" } });
			if (path === "/dl/install.sh") return new Response("#!/bin/sh\n", { headers: { "Content-Type": "text/x-sh" } });
			return new Response("no such asset\n", { status: 404 });
		},
	};
}

function setup(): { bucket: MemoryBucket; env: Env } {
	const bucket = new MemoryBucket();
	const home: Record<string, string> = {
		"exports/me/bundle.json": '{"schema": "vt-bundle/1", "who": "me"}\n',
		"exports/me/state.json": '{"schema": "vt-state/1", "tracks": []}\n',
		"exports/me/evidence/home/tracks/t-a/report.html": "<p>a report</p><script>parent.x = 1</script>\n",
		"exports/secret/bundle.json": '{"secret": "another share in the same space"}\n',
		"tracks/t-a.md": "---\nvibe-track: 1\n---\na note is never served\n",
	};
	const work: Record<string, string> = {
		"exports/public/bundle.json": '{"schema": "vt-bundle/1", "who": "public"}\n',
		"exports/public/evidence/work/producers/syn/kpi_series.jsonl": SERIES,
		"exports/public/evidence/work/producers/syn/run.exe": "MZ",
	};
	for (const [project, files] of [["home", home], ["work", work]] as const) {
		bucket.put(`${project}/hosts/${WRITER}/manifest.json`, JSON.stringify(manifest(project, WRITER, files)));
		for (const [path, body] of Object.entries(files)) bucket.put(`${project}/hosts/${WRITER}/${path}`, body);
	}
	bucket.put(`home/hosts/${WRITER}/exports/me/tracks/t-left.json`, '{"left": true}\n');
	bucket.put(`_trash/home/${WRITER}/20261009T000000Z/exports/me/bundle.json`, '{"trashed": true}\n');
	const env: Env = {
		BUCKET: bucket,
		ASSETS: assets(),
		ACCESS_TEAM_DOMAIN: TEAM,
		APP_VERSION: VERSION,
		SHARES: JSON.stringify({ "home/me": { writer: WRITER, public: false, aud: AUD_ME }, "work/public": { writer: WRITER, public: true } }),
	};
	return { bucket, env };
}

// ------------------------------------------------------------------------------------------------ shares (0011 §4)

function b64url(data: Uint8Array | string): string {
	const bytes = typeof data === "string" ? new TextEncoder().encode(data) : data;
	return Buffer.from(bytes).toString("base64").replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_");
}

async function token(claims: Record<string, unknown>, key: CryptoKey = signer, header: Record<string, unknown> = { alg: "RS256", kid: "k1", typ: "JWT" }): Promise<string> {
	const now = Math.floor(Date.now() / 1000);
	const body = { iss: ISS, aud: [AUD_ME], email: "owner@example.com", iat: now - 10, nbf: now - 10, exp: now + 600, type: "app", ...claims };
	const signed = `${b64url(JSON.stringify(header))}.${b64url(JSON.stringify(body))}`;
	const signature = new Uint8Array(await crypto.subtle.sign("RSASSA-PKCS1-v1_5", key, new TextEncoder().encode(signed)));
	return `${signed}.${b64url(signature)}`;
}

function get(h: Handle, env: Env, path: string, headers: Record<string, string> = {}, method = "GET"): Promise<Response> {
	// a plain object, not a Request: its url keeps the path exactly as sent (no dot-segment resolution)
	return h({ method, url: `https://vibetracks.dev${path}`, headers: new Headers(headers) } as unknown as Request, env);
}

function call(env: Env, path: string, init: { method?: string; headers?: Record<string, string>; body?: string } = {}): Promise<Response> {
	return handle(new Request(`https://vibetracks.dev${path}`, { method: init.method || "GET", headers: init.headers, body: init.body }), env);
}

before(async () => {
	const pair = (await crypto.subtle.generateKey({ name: "RSASSA-PKCS1-v1_5", modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]), hash: "SHA-256" }, true, ["sign", "verify"])) as CryptoKeyPair;
	const other = (await crypto.subtle.generateKey({ name: "RSASSA-PKCS1-v1_5", modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]), hash: "SHA-256" }, true, ["sign", "verify"])) as CryptoKeyPair;
	signer = pair.privateKey;
	stranger = other.privateKey;
	const jwk = { ...(await crypto.subtle.exportKey("jwk", pair.publicKey)), kid: "k1", alg: "RS256", use: "sig" };
	realFetch = globalThis.fetch;
	// the team's published keys; any other fetch is a test bug (the account service is a binding, never a fetch)
	globalThis.fetch = (async (input: string | URL | Request) => {
		const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
		if (url === `${ISS}/cdn-cgi/access/certs`) return Response.json({ keys: [jwk] });
		throw new Error(`unexpected fetch ${url}`);
	}) as typeof fetch;
	forgetKeys();
});

after(() => {
	globalThis.fetch = realFetch;
});

/** The share boundary, as a list of what went wrong (empty: it holds). The mutation test runs it on a mutant. */
async function tokenBoundary(h: Handle): Promise<string[]> {
	const { env } = setup();
	const failures: string[] = [];
	const now = Math.floor(Date.now() / 1000);
	const cases: [string, Record<string, string>, number][] = [
		["no token", {}, 403],
		["a token signed by another key", { "Cf-Access-Jwt-Assertion": await token({}, stranger) }, 403],
		["a token for another share's app", { "Cf-Access-Jwt-Assertion": await token({ aud: ["aud-of-another-app"] }) }, 403],
		["an expired token", { "Cf-Access-Jwt-Assertion": await token({ exp: now - 5 }) }, 403],
		["a token from another team", { "Cf-Access-Jwt-Assertion": await token({ iss: "https://evil.cloudflareaccess.com" }) }, 403],
		["an unsigned token (alg none)", { "Cf-Access-Jwt-Assertion": `${b64url('{"alg":"none","kid":"k1"}')}.${b64url(JSON.stringify({ iss: ISS, aud: [AUD_ME], exp: now + 600 }))}.` }, 403],
		["garbage", { "Cf-Access-Jwt-Assertion": "not.a.jwt" }, 403],
		["a valid token", { "Cf-Access-Jwt-Assertion": await token({}) }, 200],
	];
	for (const path of ["/s/home/me/bundle.json", "/s/home/me/"]) {
		for (const [what, headers, want] of cases) {
			const answer = await get(h, env, path, headers);
			if (answer.status !== want) failures.push(`${path} with ${what}: ${answer.status}, want ${want}`);
		}
	}
	return failures;
}

test("a public share's file: the exact bytes, its sha256 as the ETag, public caching, no referrer", async () => {
	const { env } = setup();
	const answer = await get(handle, env, "/s/work/public/evidence/work/producers/syn/kpi_series.jsonl");
	assert.equal(answer.status, 200);
	assert.equal(await answer.text(), SERIES);
	assert.equal(answer.headers.get("ETag"), `"${createHash("sha256").update(SERIES).digest("hex")}"`);
	assert.equal(answer.headers.get("Cache-Control"), "public, max-age=60");
	assert.equal(answer.headers.get("Referrer-Policy"), "no-referrer");
	assert.equal(answer.headers.get("Content-Type"), "application/x-ndjson; charset=utf-8");
	const head = await get(handle, env, "/s/work/public/bundle.json", {}, "HEAD");
	assert.equal(head.status, 200);
	assert.equal(await head.text(), "");
});

test("a share and the page are GET and HEAD only: every other method is refused, with no-referrer", async () => {
	const { env } = setup();
	for (const path of ["/s/work/public/bundle.json", "/", "/privacy", "/app/0.4.0/static/app.js"]) {
		for (const method of ["POST", "PUT", "PATCH", "DELETE", "OPTIONS"]) {
			const answer = await get(handle, env, path, {}, method);
			assert.equal(answer.status, 405, `${method} ${path}`);
			assert.equal(answer.headers.get("Allow"), "GET, HEAD");
			assert.equal(answer.headers.get("Referrer-Policy"), "no-referrer");
		}
	}
});

test("a non-public share needs a valid Access token for its own app, page and files alike", async () => {
	assert.deepEqual(await tokenBoundary(handle), []);
	const { env } = setup();
	const ok = await get(handle, env, "/s/home/me/bundle.json", { "Cf-Access-Jwt-Assertion": await token({}) });
	assert.equal(await ok.text(), '{"schema": "vt-bundle/1", "who": "me"}\n');
	assert.equal(ok.headers.get("Cache-Control"), "private, no-store");
	const refused = await get(handle, env, "/s/home/me/bundle.json");
	assert.equal(refused.headers.get("Cache-Control"), "no-store");
	assert.doesNotMatch(await refused.text(), /who/);
});

test("a share with no aud configured is refused even with a valid token", async () => {
	const { env } = setup();
	env.SHARES = { "home/me": { writer: WRITER, public: false } };
	assert.equal((await get(handle, env, "/s/home/me/bundle.json", { "Cf-Access-Jwt-Assertion": await token({}) })).status, 403);
});

test("exact manifest lookup: a file that left the export, a trashed version, another share and a note are never served", async () => {
	const { env, bucket } = setup();
	const auth = { "Cf-Access-Jwt-Assertion": await token({}) };
	assert.equal((await get(handle, env, "/s/home/me/tracks/t-left.json", auth)).status, 404, "in the bucket, not in the manifest");
	assert.equal((await get(handle, env, "/s/home/secret/bundle.json", auth)).status, 404, "a share the Worker isn't configured for");
	assert.equal((await get(handle, env, "/s/work/public/evidence/work/producers/syn/run.exe")).status, 404, "a type a share never holds");
	assert.equal((await get(handle, env, "/s/nowhere/me/bundle.json")).status, 404);
	assert.equal((await get(handle, env, "/tracks/t-a.md")).status, 404);
	const keys = bucket.calls.filter((c) => c.startsWith("GET ")).map((c) => c.split(" ")[1]);
	assert.ok(keys.every((k) => !k.startsWith("_trash/") && !k.endsWith("t-left.json") && !k.includes("exports/secret")), keys.join("\n"));
});

test("'..' and '%2e%2e' never leave a share or a person's prefix: refused before any lookup", async () => {
	const { env, bucket } = setup();
	const auth = { "Cf-Access-Jwt-Assertion": await token({}) };
	for (const path of [
		"/s/home/me/../secret/bundle.json",
		"/s/home/me/%2e%2e/secret/bundle.json",
		"/s/home/me/%2E%2e/secret/bundle.json",
		"/s/home/me/.%2e/secret/bundle.json",
		"/s/home/me/./bundle.json",
		"/s/home/me/evidence%2F..%2F..%2Fsecret%2Fbundle.json",
		"/s/home/me/a%5C..%5Cbundle.json",
		"/s/home//me/bundle.json",
		"/s/home/me/%00.json",
		"/%2e%2e/s/home/me/bundle.json",
	]) {
		bucket.calls.length = 0;
		const answer = await get(handle, env, path, auth);
		assert.equal(answer.status, 400, path);
		assert.deepEqual(bucket.calls, [], `${path} reached the bucket`);
	}
	assert.equal(rawPath("https://vibetracks.dev/s/a/b/%2e%2e/c?x=1#y"), "/s/a/b/%2e%2e/c");
	assert.equal(segments("/s/a/b/%2e%2e/c"), null);
	assert.deepEqual(segments("/s/a/b/"), ["s", "a", "b", ""]);
});

test("Range, If-None-Match and a sandboxed report", async () => {
	const { env } = setup();
	const auth = { "Cf-Access-Jwt-Assertion": await token({}) };
	const path = "/s/work/public/evidence/work/producers/syn/kpi_series.jsonl";
	const part = await get(handle, env, path, { Range: "bytes=4-9" });
	assert.equal(part.status, 206);
	assert.equal(await part.text(), SERIES.slice(4, 10));
	assert.equal((await get(handle, env, path, { Range: "bytes=999-" })).status, 416);
	const etag = (await get(handle, env, path)).headers.get("ETag") ?? "";
	assert.equal((await get(handle, env, path, { "If-None-Match": etag })).status, 304);
	const report = await get(handle, env, "/s/home/me/evidence/home/tracks/t-a/report.html", auth);
	assert.equal(report.headers.get("Content-Security-Policy"), "sandbox allow-scripts");
});


// ------------------------------------------------------------------------------------------------ the one account (PEP 0003)

/** folder-sync-accounts as a binding: records every request it is handed, answers like the service. */
function accountService() {
	const seen: { method: string; url: string; headers: Record<string, string>; body: string }[] = [];
	const service = {
		async fetch(request: Request): Promise<Response> {
			seen.push({ method: request.method, url: request.url, headers: Object.fromEntries(request.headers), body: request.method === "GET" || request.method === "HEAD" ? "" : await request.text() });
			const path = new URL(request.url).pathname;
			if (path === "/fs/v1/me") {
				if ((request.headers.get("Cookie") || "").split(/;\s*/).includes(SESSION)) {
					return Response.json({ user: { id: "ownerABC123", email: "owner@example.com", name: "Owner" }, root: "users/ownerABC123/", app: null });
				}
				return Response.json({ error: "signed_out", why: "not signed in" }, { status: 401 });
			}
			return new Response("from the account service", { status: 200, headers: { "Set-Cookie": "fs_session=abc; HttpOnly; Path=/; SameSite=Lax", "X-From": "folder-sync-accounts" } });
		},
	};
	return { service, seen };
}

function pageEnv(): Env {
	const { env } = setup();
	delete env.BUCKET;
	env.SHARES = "{}";
	return env;
}

test("/fs/*: every request reaches folder-sync-accounts exactly as sent, and its answer comes back as it is", async () => {
	const env = pageEnv();
	const { service, seen } = accountService();
	env.FOLDER_SYNC = service;
	const cases: [string, string, Record<string, string>, string | undefined][] = [
		["GET", "/fs/v1/me", { Cookie: "fs_session=abc" }, undefined],
		["GET", "/fs/signin?return=%2F", {}, undefined],
		["GET", "/fs/device?user_code=ABCD-EFGH", {}, undefined],
		["POST", "/fs/api/auth/sign-in/social", { "Content-Type": "application/json", Origin: "https://vibetracks.dev" }, '{"provider":"google","callbackURL":"/"}'],
		["POST", "/fs/v1/sign-out", { Cookie: "fs_session=abc", Origin: "https://vibetracks.dev", "X-Folder-Sync": "1", "X-Folder-Sync-User": "ownerABC123", "Content-Type": "application/json" }, "{}"],
		["POST", "/fs/v1/credentials", { Authorization: "Bearer tok" }, ""],
		["GET", "/fs/v1/folders/vibetracks/files/b55e9683-7854-4121-a56a-9bae7c3ab1da/bundle/bundle.json?owner=ownerABC123", { Cookie: "fs_session=abc" }, undefined],
		["GET", "/fs/v1/folders/vibetracks?owner=ownerABC123&x=%2Fy", { "X-Folder-Sync": "1", "X-Folder-Sync-User": "ownerABC123" }, undefined],
	];
	for (const [method, path, sentHeaders, body] of cases) {
		const answer = await call(env, path, { method, headers: sentHeaders, body });
		const got = seen[seen.length - 1];
		assert.equal(got.method, method, path);
		assert.equal(got.url, `https://vibetracks.dev${path}`, "no path rewrite: the service decides the app from this URL");
		for (const [name, value] of Object.entries(sentHeaders)) assert.equal(got.headers[name.toLowerCase()], value, `${path}: ${name}`);
		if (body !== undefined) assert.equal(got.body, body, path);
		if (path === "/fs/v1/me") {
			assert.equal(answer.status, 401);
			assert.deepEqual(await answer.json(), { error: "signed_out", why: "not signed in" });
		} else {
			assert.equal(answer.status, 200, path);
			assert.equal(answer.headers.get("Set-Cookie"), "fs_session=abc; HttpOnly; Path=/; SameSite=Lax", "the session cookie is set on vibetracks.dev itself");
			assert.equal(answer.headers.get("X-From"), "folder-sync-accounts");
		}
	}
	assert.equal(seen.length, cases.length, "one forward per request, and nothing else");
});

test("/fs/* with no binding yet is a 503 that says so; /fs alone and other prefixes are never forwarded", async () => {
	const env = pageEnv();
	const answer = await call(env, "/fs/v1/me");
	assert.equal(answer.status, 503);
	assert.equal((await answer.json()).error, "not_configured");
	const { service, seen } = accountService();
	env.FOLDER_SYNC = service;
	for (const path of ["/fs", "/fsx/v1/me", "/api/fs/v1/me", "/s/fs/v1/me"]) await call(env, path);
	assert.equal(seen.length, 0);
});

test("the old sign-in, key and file routes are gone: 410 with where sign-in went, and nothing from anyone's storage", async () => {
	const env = pageEnv();
	const { service, seen } = accountService();
	env.FOLDER_SYNC = service;
	for (const [method, path] of [
		["POST", "/api/auth/device/code"], ["GET", "/api/auth/get-session"], ["POST", "/api/sync/credentials"], ["GET", "/api/me"],
		["POST", "/api/devices/revoke"], [`GET`, `/me/home/${WRITER}/me/bundle.json`], ["GET", "/dev/mailbox?email=a@b.c"],
	] as const) {
		const answer = await call(env, path, { method, body: method === "POST" ? "{}" : undefined });
		assert.equal(answer.status, 410, `${method} ${path}`);
		const body = await answer.json();
		assert.equal(body.error, "gone");
		assert.match(body.why, /folder-sync accounts at \/fs\/[\s\S]*vt login/);
	}
	assert.equal(seen.length, 0, "an old route is never forwarded");
	const device = await call(env, "/device?user_code=ABCD-EFGH");
	assert.equal(device.status, 302);
	assert.equal(device.headers.get("Location"), "/fs/device?user_code=ABCD-EFGH", "an old vt login link lands on the account service's page");
});

test("this Worker holds no sign-in, session or key: no such source, no auth library, no database, the binding instead", async () => {
	for (const gone of ["auth.ts", "creds.ts", "signup.ts", "me.ts", "s3-bucket.ts"]) {
		assert.equal(existsSync(new URL(`src/${gone}`, WORKER)), false, `worker/src/${gone} is retired (PEP 0003)`);
	}
	const pkg = JSON.parse(readFileSync(new URL("package.json", WORKER), "utf-8"));
	assert.equal(JSON.stringify(pkg).includes("better-auth"), false, "no auth library");
	const toml = readFileSync(new URL("wrangler.toml", WORKER), "utf-8");
	assert.doesNotMatch(toml, /d1_databases|R2_PARENT|BETTER_AUTH|SYNC_BUCKET|GOOGLE_CLIENT/, "no database, no storage key, no sign-in secret");
	assert.match(toml, /services = \[\{ binding = "FOLDER_SYNC", service = "folder-sync-accounts" \}\]/);
	const source = readFileSync(new URL("src/app.ts", WORKER), "utf-8");
	assert.doesNotMatch(source, /crypto\.subtle\.sign|prefixPaths|getSession/, "nothing here signs a key or reads a session");
});

// ------------------------------------------------------------------------------------------------ the pages

test("the page: the same page with site/account.js before app.js, a strict policy, never framed", async () => {
	const env = pageEnv();
	env.FOLDER_SYNC = accountService().service;
	const page = await call(env, "/", { headers: { Cookie: SESSION } });
	assert.equal(page.status, 200);
	const html = await page.text();
	assert.ok(html.includes(`/app/${VERSION}/site/account.js`) && html.indexOf("site/account.js") < html.indexOf("static/app.js"), html);
	assert.doesNotMatch(html, /signin\.js|vt-signin/, "the sign-in page is the account service's (/fs/signin)");
	assert.equal(page.headers.get("Content-Security-Policy"), PAGE_POLICY);
	assert.equal(page.headers.get("X-Frame-Options"), "DENY");
	assert.doesNotMatch(PAGE_POLICY, /https?:/, "no script, connection or frame from anywhere else");
	assert.equal((await call(env, "/install.sh")).status, 200);
	const site = readFileSync(new URL("site/account.js", WORKER), "utf-8");
	assert.match(site, /\/fs\/v1\/me/, "who is signed in comes from the account service");
	assert.match(site, /'X-Folder-Sync': '1'[\s\S]*'X-Folder-Sync-User'/, "its requests name the user the page shows (PEP 0003 §3.3)");
	assert.match(site, /\/fs\/signin\?return=/, "signing in is the account service's page");
	assert.doesNotMatch(site, /\/api\/|\/me\//, "no route this Worker retired");
});

test("/ signed out is the landing page with a Sign in link; signed in it is your own view, never the landing page", async () => {
	const env = pageEnv();
	const { service, seen } = accountService();
	env.FOLDER_SYNC = service;
	const landing = (html: string) => /data-testid="vt-landing-signin"/.test(html) && !html.includes("site/account.js");
	// signed out: no cookie at all (never asks the account service), and a cookie the service answers 401 for
	for (const headers of [{}, { Cookie: "fs_session=expired; theme=dark" }] as Record<string, string>[]) {
		const before = seen.length;
		const answer = await call(env, "/", { headers });
		assert.equal(answer.status, 200);
		const html = await answer.text();
		assert.ok(landing(html), `signed out (${JSON.stringify(headers)}) gets the landing page`);
		assert.equal(html, LANDING, "the landing page as it ships, unchanged");
		assert.match(html, /<a class="signin" href="\/fs\/signin\?return=%2F"[^>]*>Sign in<\/a>/, "its Sign in goes to the account service's sign-in, back to /");
		assert.doesNotMatch(html, /<script/i, "self-contained: no script, so the strict policy holds it as it is");
		assert.equal(answer.headers.get("Content-Security-Policy"), PAGE_POLICY);
		assert.equal(answer.headers.get("Cache-Control"), "no-store");
		assert.equal(answer.headers.get("Vary"), "Cookie", "a cache must never hand the landing page to someone signed in, or the reverse");
		assert.equal(seen.length - before, headers.Cookie ? 1 : 0, "the account service is asked only when there is a cookie");
	}
	const head = await call(env, "/", { method: "HEAD" });
	assert.equal(head.status, 200);
	assert.equal(await head.text(), "");
	// signed in: your own view, exactly as before
	const mine = await call(env, "/", { headers: { Cookie: `theme=dark; ${SESSION}` } });
	assert.equal(mine.status, 200);
	const html = await mine.text();
	assert.ok(!landing(html), "signed in never gets the landing page");
	assert.ok(html.includes(`/app/${VERSION}/site/account.js`), "signed in gets the page with account.js");
	assert.equal(mine.headers.get("Vary"), "Cookie");
	const asked = seen[seen.length - 1];
	assert.equal(asked.url, "https://vibetracks.dev/fs/v1/me", "who is signed in comes from the account service, on this site's own URL");
	assert.equal(asked.headers.cookie, `theme=dark; ${SESSION}`);
	// it can't say (not bound, or down): / stays what it was, your own view, whose card says what is wrong
	for (const broken of [undefined, { fetch: async () => new Response("down", { status: 503 }) }, { fetch: async () => { throw new Error("unreachable"); } }]) {
		const answer = await call({ ...env, FOLDER_SYNC: broken }, "/", { headers: { Cookie: SESSION } });
		assert.ok((await answer.text()).includes("site/account.js"));
	}
	// the landing page is laid out with the build, and the routes beside / are unchanged
	assert.equal((await call({ ...env, ASSETS: { fetch: async () => new Response("no", { status: 404 }) } }, "/")).status, 503);
	assert.equal((await call(env, "/api/me")).status, 410);
	assert.equal((await call(env, "/fs/v1/me")).status, 401);
});

test("mutation: serving / as before (no landing page) turns the signed-out test red", async () => {
	await withMutant([{ marker: "=== false) return landingPage(env, head); // vt-mutation: signed out gets the landing page", replacement: "=== 'never') return landingPage(env, head);" }], async (m) => {
		const env = pageEnv();
		env.FOLDER_SYNC = accountService().service;
		const html = await (await m.handle(new Request("https://vibetracks.dev/"), env)).text();
		assert.ok(!html.includes('data-testid="vt-landing-signin"'), "the mutant still served the landing page");
		assert.ok(html.includes("site/account.js"));
	});
});

test("/privacy and /terms: the shared account's pages, in the account pages' style and policy, before any secret", async () => {
	const env = pageEnv();
	const shared = /Vibe Tracks[\s\S]*Robot Parts[\s\S]*folder-sync[\s\S]*BAM Robotics/;
	for (const [path, words] of [["/privacy", /What is stored[\s\S]*never stored[\s\S]*Nothing is sold[\s\S]*zach\.yamaoka@gmail\.com/], ["/terms", /as is, without warranty[\s\S]*may change/]] as const) {
		const answer = await call(env, path);
		assert.equal(answer.status, 200, path);
		const html = await answer.text();
		assert.match(html, words, path);
		assert.match(html, shared, `${path} covers the one account across the apps, run by BAM Robotics`);
		assert.match(html, /href="\/privacy"[\s\S]*href="\/terms"/, `${path} links both pages`);
		assert.match(html, new RegExp(`/app/${VERSION}/site/account\\.css`), `${path} wears the account cards' style`);
		assert.equal(answer.headers.get("Content-Security-Policy"), PAGE_POLICY);
		assert.equal(answer.headers.get("X-Frame-Options"), "DENY");
		const unstyled = await call({ ...env, APP_VERSION: "" }, path);
		assert.equal(unstyled.status, 200, `${path} with no APP_VERSION yet`);
		assert.doesNotMatch(await unstyled.text(), /\/app\/\/site/);
		assert.equal((await call(env, path, { method: "POST" })).status, 405);
	}
	const site = readFileSync(new URL("site/account.js", WORKER), "utf-8");
	assert.match(site, /href="\/privacy"[\s\S]*href="\/terms"/, "the page's cards link both");
	assert.doesNotMatch(site, /invite-only|ask its owner/, "no wording that assumes a closed list (sign-up is open, Oct 27)");
});

// ------------------------------------------------------------------------------------------------ mutations

type Edit = { marker: string; replacement: string };

/** Imports a copy of app.ts with the marked lines changed; always removes the copy. */
async function withMutant<T>(edits: Edit[], run: (m: { handle: Handle }) => Promise<T>): Promise<T> {
	const dir = new URL("../src/", import.meta.url);
	const path = fileURLToPath(new URL(`.mutant-${process.pid}-${Math.random().toString(36).slice(2, 8)}-app.ts`, dir));
	let text = readFileSync(fileURLToPath(new URL("app.ts", dir)), "utf-8");
	for (const edit of edits) {
		assert.ok(text.includes(edit.marker), `the marker moved in app.ts: ${edit.marker}`);
		text = text.replace(edit.marker, edit.replacement);
	}
	writeFileSync(path, text);
	try {
		return await run((await import(pathToFileURL(path).href)) as { handle: Handle });
	} finally {
		unlinkSync(path);
	}
}

test("mutation: dropping the token check from the source turns the share boundary test red", async () => {
	const failures = await withMutant([{ marker: "await accessDenied(request, env, share); // vt-mutation: the token check", replacement: "null; // MUTANT" }], (m) => tokenBoundary(m.handle));
	assert.ok(failures.length > 0, "the boundary test stayed green with the token check removed");
	assert.ok(failures.some((f) => f.includes("no token")), failures.join("\n"));
});
