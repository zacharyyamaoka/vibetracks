// The Worker on bare Node (node --test worker/test/worker.test.ts; no npm modules, no network, no ports, no login).
//
// What must hold:
// - PEP 0011b, the boundary between people: a machine's storage keys cover exactly users/<its person's id>/ (with the
//   trailing slash), only a bearer session gets them, a page reads only the session's own prefix, and with no
//   session or no configuration nothing is served. The mutations at the bottom prove those tests can go red.
// - PEP 0011 §4, shares: a non-public share's files need a valid Access token for that share's own app; a file is an
//   exact manifest lookup under exports/<id>/; ".." and "%2e%2e" are refused; Range, ETag, no-store, no-referrer.
//
// The accounts layer is a stand-in (`fakeDeps`): Better Auth itself is exercised end to end by test/sync-proof.mjs.

import assert from "node:assert/strict";
import { createHash, createHmac } from "node:crypto";
import { readFileSync, unlinkSync, writeFileSync } from "node:fs";
import { after, before, test } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import { forgetKeys } from "../src/access.ts";
import { handle, PAGE_POLICY, rawPath, segments, type Deps, type Env, type Person } from "../src/app.ts";
import { claimsOf, mint, ttlOf, userRoot } from "../src/creds.ts";
import { signUpAllowed } from "../src/signup.ts";
import { MemoryBucket } from "./memory-bucket.ts";
import { MemoryS3 } from "./memory-s3.ts";

const WRITER = "b55e9683-7854-4121-a56a-9bae7c3ab1da";
const SISTER_HOST = "7c9e6679-7425-40de-944b-e07fc1f90ae7";
const TEAM = "fixture-team.cloudflareaccess.com";
const ISS = `https://${TEAM}`;
const AUD_ME = "aud-home-me-0123456789abcdef";
const VERSION = "0.4.0";
const SERIES = "0123456789abcdefghijklmnopqrstuvwxyz\n";
const ENDPOINT = "https://acct0123.r2.cloudflarestorage.com";
// WHY these two ids: the sister's starts with the owner's, so only the trailing slash of a root keeps them apart
const OWNER = { userId: "ownerABC123", email: "owner@example.com", name: "Owner", sessionId: "sess-owner-browser" };
const SISTER = { userId: "ownerABC1234", email: "sister@example.com", name: "Sister", sessionId: "sess-sister-browser" };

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

// ------------------------------------------------------------------------------------------------ people (0011b)

/** Two people's synced spaces in one bucket, each under their own root. */
function people(): MemoryS3 {
	const s3 = new MemoryS3(ENDPOINT, "folder-sync");
	const spaces: [Person, string, Record<string, string>][] = [
		[OWNER, WRITER, { "exports/me/bundle.json": '{"schema": "vt-bundle/1", "who": "owner"}\n', "exports/me/state.json": '{"tracks": ["side-project"]}\n', "exports/me/evidence/x/report.html": "<script>1</script>\n", "tracks/side-project.md": "a note\n" }],
		[SISTER, SISTER_HOST, { "exports/me/bundle.json": '{"schema": "vt-bundle/1", "who": "sister"}\n', "exports/me/state.json": '{"tracks": ["garden-beds"]}\n' }],
	];
	for (const [person, host, files] of spaces) {
		const root = `users/${person.userId}/`;
		s3.put(`${root}home/hosts/${host}/manifest.json`, JSON.stringify(manifest("home", host, files)));
		for (const [path, body] of Object.entries(files)) s3.put(`${root}home/hosts/${host}/${path}`, body);
		s3.put(`${root}_trash/home/${host}/20261009T000000Z/exports/me/bundle.json`, '{"trashed": true}\n');
	}
	return s3;
}

function peopleEnv(): Env {
	const { env } = setup();
	delete env.BUCKET;
	env.SHARES = "{}";
	Object.assign(env, {
		ENVIRONMENT: "production",
		PUBLIC_URL: "https://vibetracks.dev",
		R2_ACCOUNT_ID: "acct0123",
		R2_PARENT_ACCESS_KEY_ID: "parent-key-id",
		R2_PARENT_SECRET_ACCESS_KEY: "parent-secret-not-real",
		SYNC_BUCKET: "folder-sync",
		SYNC_CREDENTIAL_TTL_S: "900",
		BETTER_AUTH_SECRET: "x".repeat(40),
		DB: {},
	});
	return env;
}

/** Sessions: a browser cookie `s=<sessionId>`, or a machine's bearer `<token>`. Revoking deletes one. */
function fakeDeps(s3: MemoryS3, extra: Partial<Deps> = {}) {
	const browsers = new Map<string, Person>([[OWNER.sessionId, OWNER], [SISTER.sessionId, SISTER]]);
	const machines = new Map<string, Person>([
		["token-owner-laptop", { ...OWNER, sessionId: "sess-owner-laptop" }],
		["token-owner-mac", { ...OWNER, sessionId: "sess-owner-mac" }],
		["token-sister-laptop", { ...SISTER, sessionId: "sess-sister-laptop" }],
	]);
	const authCalls: string[] = [];
	const deps: Deps = {
		async auth(request) {
			authCalls.push(new URL(request.url).pathname);
			return new Response("{}", { status: 200 });
		},
		async person(request, via) {
			if (via === "bearer") {
				const match = /^bearer\s+(\S+)$/i.exec(request.headers.get("Authorization") || "");
				return match ? machines.get(match[1]) ?? null : null;
			}
			const match = /(?:^|;\s*)s=([^;]+)/.exec(request.headers.get("Cookie") || "");
			return match ? browsers.get(match[1]) ?? null : null;
		},
		async devices(person) {
			return [...machines.values()].filter((m) => m.userId === person.userId).map((m) => ({ id: m.sessionId, label: "vt on a machine", kind: "machine" as const, created: "", lastUsed: "", current: false }));
		},
		async revoke(person, id) {
			for (const [token, m] of machines) if (m.sessionId === id && m.userId === person.userId) { machines.delete(token); return true; }
			return false;
		},
		s3: s3.fetch,
		now: () => Date.parse("2026-10-25T20:00:00Z"),
		...extra,
	};
	return { deps, authCalls, machines };
}

function callRaw(h: Handle, env: Env, deps: Deps | null, path: string, init: { method?: string; headers?: Record<string, string>; body?: string } = {}) {
	return h(new Request(`https://vibetracks.dev${path}`, { method: init.method || "GET", headers: init.headers, body: init.body }), env, deps);
}
const call = callRaw;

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
	return h({ method, url: `https://vibetracks.dev${path}`, headers: new Headers(headers) } as unknown as Request, env, null);
}

before(async () => {
	const pair = (await crypto.subtle.generateKey({ name: "RSASSA-PKCS1-v1_5", modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]), hash: "SHA-256" }, true, ["sign", "verify"])) as CryptoKeyPair;
	const other = (await crypto.subtle.generateKey({ name: "RSASSA-PKCS1-v1_5", modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]), hash: "SHA-256" }, true, ["sign", "verify"])) as CryptoKeyPair;
	signer = pair.privateKey;
	stranger = other.privateKey;
	const jwk = { ...(await crypto.subtle.exportKey("jwk", pair.publicKey)), kid: "k1", alg: "RS256", use: "sig" };
	realFetch = globalThis.fetch;
	// the team's published keys; any other fetch is a test bug (the S3 calls go through deps.s3)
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
	for (const path of ["/s/work/public/bundle.json", "/", "/device", "/me/home/x/me/bundle.json", "/app/0.4.0/static/app.js"]) {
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
		`/me/home/${WRITER}/me/..%2F..%2F..%2Fusers%2Fx%2Fbundle.json`,
		`/me/home/${WRITER}/me/../../../bundle.json`,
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

test("mutation: dropping the token check from the source turns the share boundary test red", async () => {
	const failures = await withMutant([{ file: "app.ts", marker: "await accessDenied(request, env, share); // vt-mutation: the token check", replacement: "null; // MUTANT" }], (m) => tokenBoundary(m.handle));
	assert.ok(failures.length > 0, "the boundary test stayed green with the token check removed");
	assert.ok(failures.some((f) => f.includes("no token")), failures.join("\n"));
});

// ------------------------------------------------------------------------------------------------ the credential (0011b)

test("a minted credential is R2's local signing exactly: HS256 with the parent secret, the derived secret, one prefix", async () => {
	const env = peopleEnv();
	const now = Date.parse("2026-10-25T20:00:00Z");
	const minted = await mint(env, "users/ownerABC123/", "object-read-write", 900, now);
	const jwt = Buffer.from(minted.SessionToken, "base64").toString("utf8");
	assert.ok(jwt.startsWith("jwt/"), "the session token is base64(\"jwt/\" + JWT)");
	const [header, payload, signature] = jwt.slice(4).split(".");
	// an independent oracle: node's own HMAC and SHA-256, not the WebCrypto code under test
	assert.equal(signature, createHmac("sha256", "parent-secret-not-real").update(`${header}.${payload}`).digest("base64url"));
	assert.equal(minted.SecretAccessKey, createHash("sha256").update(jwt.slice(4)).digest("hex"));
	assert.equal(minted.AccessKeyId, "parent-key-id");
	assert.deepEqual(JSON.parse(Buffer.from(header, "base64url").toString()), { alg: "HS256", typ: "JWT" });
	assert.deepEqual(claimsOf(minted.SessionToken), {
		bucket: "folder-sync", scope: "object-read-write", paths: { prefixPaths: ["users/ownerABC123/"], objectPaths: [] },
		sub: "acct0123", iss: "parent-key-id", aud: "acct0123.r2.cloudflarestorage.com", iat: now / 1000, exp: now / 1000 + 900,
	});
	assert.equal(minted.Expiration, "2026-10-25T20:15:00.000Z");
	assert.deepEqual([minted.Endpoint, minted.Bucket, minted.Prefix, minted.Version], [ENDPOINT, "folder-sync", "users/ownerABC123/", 1]);
	await assert.rejects(mint(env, "users/", "object-read-only", 60, now));
	await assert.rejects(mint({ ...env, R2_PARENT_SECRET_ACCESS_KEY: "" }, "users/ownerABC123/", "object-read-only", 60, now));
	assert.deepEqual([ttlOf({}), ttlOf({ SYNC_CREDENTIAL_TTL_S: "5" }), ttlOf({ SYNC_CREDENTIAL_TTL_S: "86400" }), ttlOf({ SYNC_CREDENTIAL_TTL_S: "nope" })], [900, 30, 3600, 900]);
});

test("only the sign-up list may create an account; unset or empty lets nobody new, \"*\" lets anyone", () => {
	// WHY closed when unset (signup.ts): the secrets go in one at a time, and sign-in works before the list is set
	assert.equal(signUpAllowed("a@b.co", ""), false);
	assert.equal(signUpAllowed("a@b.co", undefined), false);
	assert.equal(signUpAllowed("a@b.co", " , ;"), false);
	assert.equal(signUpAllowed("a@b.co", "*"), true);
	assert.equal(signUpAllowed("a@b.co", "x@y.z, *"), true);
	assert.equal(signUpAllowed("A@B.co", "x@y.z, a@b.co"), true, "emails compare without case");
	assert.equal(signUpAllowed("stranger@b.co", "x@y.z a@b.co"), false);
	assert.equal(signUpAllowed("", "x@y.z"), false);
	assert.equal(signUpAllowed(null, "x@y.z"), false);
	const auth = readFileSync(fileURLToPath(new URL("../src/auth.ts", import.meta.url)), "utf-8");
	assert.match(auth, /before: async \(user: \{ email\?: string \}\) => \{\s*if \(!signUpAllowed\(user\.email, env\.SIGN_UP_EMAILS\)\) \{\s*throw new APIError\("FORBIDDEN"/,
		"Better Auth's user-create hook asks the list (the proof signs a stranger in and is refused)");
});

test("a root is users/<id>/ for a well-formed id only, always with its trailing slash", () => {
	assert.equal(userRoot("ownerABC123"), "users/ownerABC123/");
	for (const bad of ["", "short", "../../x", "a/b/cdefgh", "ownerABC123/", "ownerABC123\n", "x".repeat(65)]) assert.throws(() => userRoot(bad), bad);
});

/** The boundary between two people, as a list of what went wrong (empty: it holds). Mutations run it on mutants. */
async function peopleBoundary(h: Handle): Promise<string[]> {
	const failures: string[] = [];
	// WHY every call caught: a mutant may throw on one route; the failures of the others must still be counted
	const call = (...args: Parameters<typeof callRaw>) => callRaw(...args).catch((e) => new Response(`threw: ${e}`, { status: 599 }));
	const env = peopleEnv();
	const s3 = people();
	const { deps } = fakeDeps(s3);
	const as = (who: "owner" | "sister") => ({ Cookie: `s=${(who === "owner" ? OWNER : SISTER).sessionId}` });
	// 1. each machine's keys, then a direct probe of the other person's files with them
	for (const [machine, mine, theirs] of [["token-owner-laptop", OWNER, SISTER], ["token-sister-laptop", SISTER, OWNER]] as const) {
		const answer = await call(h, env, deps, "/api/sync/credentials", { method: "POST", headers: { Authorization: `Bearer ${machine}` } });
		if (answer.status !== 200) { failures.push(`${machine}: credentials ${answer.status}`); continue; }
		const body = await answer.json();
		const prefixes = (claimsOf(body.SessionToken).paths as { prefixPaths?: string[] } | undefined)?.prefixPaths;
		if (JSON.stringify(prefixes) !== JSON.stringify([`users/${mine.userId}/`])) failures.push(`${machine}: prefixPaths ${JSON.stringify(prefixes)}`);
		if (body.Prefix !== `users/${mine.userId}/`) failures.push(`${machine}: Prefix ${body.Prefix}`);
		const host = theirs === SISTER ? SISTER_HOST : WRITER;
		for (const key of [`users/${theirs.userId}/home/hosts/${host}/manifest.json`, `users/${theirs.userId}/home/hosts/${host}/exports/me/bundle.json`]) {
			const probe = await s3.fetch(new Request(`${ENDPOINT}/folder-sync/${key}`, { headers: { "X-Amz-Security-Token": body.SessionToken } }));
			if (probe.status !== 403) failures.push(`${machine} read ${key}: ${probe.status}`);
		}
		const list = await s3.fetch(new Request(`${ENDPOINT}/folder-sync?list-type=2&prefix=${encodeURIComponent(`users/${theirs.userId}/`)}&delimiter=%2F`, { headers: { "X-Amz-Security-Token": body.SessionToken } }));
		if (list.status !== 403) failures.push(`${machine} listed the other root: ${list.status}`);
	}
	// 2. each person's page: their own export only, and nothing of the other's by any address
	for (const [who, mine, theirHost, theirWord] of [["owner", "owner", SISTER_HOST, "sister"], ["sister", "sister", WRITER, "owner"]] as const) {
		const meAnswer = await call(h, env, deps, "/api/me", { headers: as(who) });
		const body = meAnswer.status === 200 ? await meAnswer.json() : null;
		const listed = (body?.shares || []).map((s: { host: string }) => s.host);
		const myHost = who === "owner" ? WRITER : SISTER_HOST;
		if (JSON.stringify(listed) !== JSON.stringify([myHost])) failures.push(`${who}'s /api/me lists hosts ${JSON.stringify(listed)}`);
		const own = await call(h, env, deps, `/me/home/${myHost}/me/bundle.json`, { headers: as(who) });
		const ownText = own.status === 200 ? await own.text() : "";
		if (!ownText.includes(`"who": "${mine}"`)) failures.push(`${who} can't read their own bundle: ${own.status}`);
		const crossed = await call(h, env, deps, `/me/home/${theirHost}/me/bundle.json`, { headers: as(who) });
		const crossedText = await crossed.text();
		if (crossed.status === 200 || crossedText.includes(theirWord)) failures.push(`${who} read the other's bundle: ${crossed.status} ${crossedText.slice(0, 60)}`);
	}
	// 3. signed out: nothing
	for (const path of ["/api/me", `/me/home/${WRITER}/me/bundle.json`]) {
		const answer = await call(h, env, deps, path);
		if (answer.status !== 401) failures.push(`signed out ${path}: ${answer.status}`);
	}
	const anonymous = await call(h, env, deps, "/api/sync/credentials", { method: "POST" });
	if (anonymous.status !== 401) failures.push(`credentials with no session: ${anonymous.status}`);
	// a browser's cookie never gets storage keys
	const cookie = await call(h, env, deps, "/api/sync/credentials", { method: "POST", headers: as("owner") });
	if (cookie.status !== 401) failures.push(`credentials with a browser cookie: ${cookie.status}`);
	return failures;
}

test("two people: each machine's keys and each page cover exactly that person's prefix", async () => {
	assert.deepEqual(await peopleBoundary(handle), []);
});

test("a machine signed out on the account page gets no new keys", async () => {
	const env = peopleEnv();
	const s3 = people();
	const { deps } = fakeDeps(s3);
	const owner = { Cookie: `s=${OWNER.sessionId}`, Origin: "https://vibetracks.dev", "Content-Type": "application/json" };
	const before = await call(handle, env, deps, "/api/sync/credentials", { method: "POST", headers: { Authorization: "Bearer token-owner-mac" } });
	assert.equal(before.status, 200);
	// the sister can't sign the owner's machine out
	const sister = { Cookie: `s=${SISTER.sessionId}`, Origin: "https://vibetracks.dev", "Content-Type": "application/json" };
	assert.equal((await call(handle, env, deps, "/api/devices/revoke", { method: "POST", headers: sister, body: JSON.stringify({ id: "sess-owner-mac" }) })).status, 404);
	// another site's page can't either, even with the owner's cookie
	assert.equal((await call(handle, env, deps, "/api/devices/revoke", { method: "POST", headers: { ...owner, Origin: "https://evil.example" }, body: JSON.stringify({ id: "sess-owner-mac" }) })).status, 403);
	assert.equal((await call(handle, env, deps, "/api/devices/revoke", { method: "POST", headers: owner, body: JSON.stringify({ id: "sess-owner-mac" }) })).status, 200);
	const afterwards = await call(handle, env, deps, "/api/sync/credentials", { method: "POST", headers: { Authorization: "Bearer token-owner-mac" } });
	assert.equal(afterwards.status, 401);
	assert.equal((await afterwards.json()).error, "signed_out");
	assert.equal((await call(handle, env, deps, "/api/sync/credentials", { method: "POST", headers: { Authorization: "Bearer token-owner-laptop" } })).status, 200, "the owner's other machine keeps syncing");
});

test("a page never serves an export's .html, .htm or .svg, a note, or a trashed version", async () => {
	const env = peopleEnv();
	const s3 = people();
	const { deps } = fakeDeps(s3);
	const as = { Cookie: `s=${OWNER.sessionId}` };
	assert.equal((await call(handle, env, deps, `/me/home/${WRITER}/me/evidence/x/report.html`, { headers: as })).status, 404);
	assert.equal((await call(handle, env, deps, `/me/home/${WRITER}/me/tracks/side-project.md`, { headers: as })).status, 404, "a note is not in the export");
	const ok = await call(handle, env, deps, `/me/home/${WRITER}/me/state.json`, { headers: as });
	assert.equal(ok.status, 200);
	assert.equal(ok.headers.get("Cache-Control"), "private, no-store");
	assert.equal(ok.headers.get("Referrer-Policy"), "no-referrer");
	assert.ok(s3.calls.every((c) => !c.key.includes("_trash/")), "a trashed version was read");
	assert.ok(s3.calls.every((c) => !c.allowed || (c.scoped?.length === 1 && c.scoped[0] === `users/${OWNER.userId}/`)), "a read used a credential for another root");
});

test("/privacy and /terms: the shared account's pages, in the account pages' style and policy, before any secret", async () => {
	const env = peopleEnv();
	const shared = /Vibe Tracks[\s\S]*Robot Parts[\s\S]*folder-sync[\s\S]*BAM Robotics/;
	for (const [path, words] of [["/privacy", /What is stored[\s\S]*never stored[\s\S]*Nothing is sold[\s\S]*zach\.yamaoka@gmail\.com/], ["/terms", /as is, without warranty[\s\S]*may change/]] as const) {
		for (const deps of [null, fakeDeps(people()).deps]) {
			const answer = await call(handle, env, deps, path);
			assert.equal(answer.status, 200, path);
			const html = await answer.text();
			assert.match(html, words, path);
			assert.match(html, shared, `${path} covers the one account across the apps, run by BAM Robotics`);
			assert.match(html, /href="\/privacy"[\s\S]*href="\/terms"/, `${path} links both pages`);
			assert.match(html, new RegExp(`/app/${VERSION}/site/account\\.css`), `${path} wears the sign-in card's style`);
			assert.equal(answer.headers.get("Content-Security-Policy"), PAGE_POLICY);
			assert.equal(answer.headers.get("X-Frame-Options"), "DENY");
		}
		const unstyled = await call(handle, { ...env, APP_VERSION: "" }, null, path);
		assert.equal(unstyled.status, 200, `${path} with no APP_VERSION yet`);
		assert.doesNotMatch(await unstyled.text(), /\/app\/\/site/);
		assert.equal((await call(handle, env, null, path, { method: "POST" })).status, 405);
	}
	const signin = readFileSync(fileURLToPath(new URL("../site/signin.js", import.meta.url)), "utf-8");
	assert.match(signin, /href="\/privacy"[\s\S]*href="\/terms"/, "the sign-in card links both");
	assert.doesNotMatch(signin, /invite-only|ask its owner/, "no wording that assumes a closed list (sign-up is open, Oct 27)");
});

test("not configured or signed out, nothing is served: the deployed-before-the-secrets shape", async () => {
	const env = peopleEnv();
	for (const [path, method, want] of [
		["/api/sync/credentials", "POST", 503], ["/api/me", "GET", 503], ["/api/auth/get-session", "GET", 503],
		["/api/devices/revoke", "POST", 503], [`/me/home/${WRITER}/me/bundle.json`, "GET", 401], ["/dev/mailbox?email=x@y.z", "GET", 404],
	] as const) {
		const answer = await call(handle, env, null, path, { method });
		assert.equal(answer.status, want, `${method} ${path}`);
		assert.doesNotMatch(await answer.text(), /owner|sister|users\//);
	}
	const page = await call(handle, env, null, "/");
	assert.equal(page.status, 200);
	assert.match(await page.text(), /site\/account\.js/);
});

test("production never offers email codes or a mailbox; dev offers both, on this machine only", async () => {
	const env = peopleEnv();
	const { deps, authCalls } = fakeDeps(people(), { mailbox: () => "123456" });
	for (const path of ["/api/auth/email-otp/send-verification-otp", "/api/auth/sign-in/email-otp"]) {
		assert.equal((await call(handle, env, deps, path, { method: "POST", body: "{}" })).status, 404, path);
	}
	assert.equal((await call(handle, env, deps, "/dev/mailbox?email=a@b.c")).status, 404);
	assert.deepEqual(authCalls, []);
	const dev = { ...env, ENVIRONMENT: "dev" };
	assert.equal((await call(handle, dev, deps, "/dev/mailbox?email=a@b.c")).status, 404, "not from vibetracks.dev");
	const local = await handle(new Request("http://127.0.0.1:4901/dev/mailbox?email=a@b.c"), dev, deps);
	assert.equal(local.status, 200);
	assert.equal((await local.json()).code, "123456");
	await handle(new Request("http://127.0.0.1:4901/api/auth/email-otp/send-verification-otp", { method: "POST", body: "{}" }), dev, deps);
	assert.deepEqual(authCalls, ["/api/auth/email-otp/send-verification-otp"]);
});

test("the pages: the same page with signin.js and account.js before app.js, a strict policy, never framed", async () => {
	const env = peopleEnv();
	const page = await call(handle, env, null, "/");
	const html = await page.text();
	assert.ok(html.indexOf("site/signin.js") < html.indexOf("site/account.js") && html.indexOf("site/account.js") < html.indexOf("static/app.js"), html);
	assert.match(html, /<meta name="vt-signin" content="none">/, "no Google client yet: sign-in says it is not switched on");
	assert.equal(page.headers.get("Content-Security-Policy"), PAGE_POLICY);
	assert.equal(page.headers.get("X-Frame-Options"), "DENY");
	assert.doesNotMatch(PAGE_POLICY, /https?:/, "no script, connection or frame from anywhere else");
	const google = await call(handle, { ...env, GOOGLE_CLIENT_ID: "id", GOOGLE_CLIENT_SECRET: "secret" }, null, "/");
	assert.match(await google.text(), /content="google"/);
	const device = await call(handle, env, null, "/device?user_code=ABCDEFGH");
	assert.equal(device.status, 200);
	assert.equal(device.headers.get("Content-Security-Policy"), PAGE_POLICY);
	assert.match(await device.text(), /site\/signin\.js[\s\S]*site\/device\.js/);
	assert.equal((await call(handle, env, null, "/install.sh")).status, 200);
});

// ------------------------------------------------------------------------------------------------ mutations

type Edit = { file: "app.ts" | "creds.ts"; marker: string; replacement: string };

/** Imports a copy of app.ts (and creds.ts when an edit names it) with the marked lines changed; always removes the
 *  copies. */
async function withMutant<T>(edits: Edit[], run: (m: { handle: Handle }) => Promise<T>): Promise<T> {
	const dir = new URL("../src/", import.meta.url);
	const tag = `${process.pid}-${Math.random().toString(36).slice(2, 8)}`;
	const written: string[] = [];
	const read = (name: string) => readFileSync(fileURLToPath(new URL(name, dir)), "utf-8");
	const copy = (name: string, text: string) => {
		const path = fileURLToPath(new URL(`.mutant-${tag}-${name}`, dir));
		writeFileSync(path, text);
		written.push(path);
		return path;
	};
	const mutate = (name: string) => {
		let text = read(name);
		for (const edit of edits.filter((e) => e.file === name)) {
			assert.ok(text.includes(edit.marker), `the marker moved in ${name}: ${edit.marker}`);
			text = text.replace(edit.marker, edit.replacement);
		}
		return text;
	};
	try {
		let app = mutate("app.ts");
		if (edits.some((e) => e.file === "creds.ts")) {
			copy("creds.ts", mutate("creds.ts"));
			app = app.replace('from "./creds.ts"', `from "./.mutant-${tag}-creds.ts"`);
		}
		const loaded = (await import(pathToFileURL(copy("app.ts", app)).href)) as { handle: Handle };
		return await run(loaded);
	} finally {
		for (const path of written) unlinkSync(path);
	}
}

test("mutation: minting without the prefix scope lets one person's machine read the other's files (red)", async () => {
	const failures = await withMutant([{ file: "creds.ts", marker: "paths: { prefixPaths: [root], objectPaths: [] as string[] },", replacement: "// MUTANT: no paths, the whole bucket" }],
		(m) => peopleBoundary(m.handle));
	assert.ok(failures.some((f) => f.includes(" read users/")), `the boundary test stayed green without the prefix scope:\n${failures.join("\n")}`);
});

test("mutation: a root without its trailing slash lets users/ownerABC123 cover users/ownerABC1234/ (red)", async () => {
	const slash = { file: "creds.ts" as const, marker: "return `users/${userId}/`;", replacement: "return `users/${userId}`;" };
	const guard = { file: "creds.ts" as const, marker: 'if (!ONE_ROOT.test(root)) throw new Error("a credential is only ever minted for one person\'s root");', replacement: "" };
	// the slash dropped alone: mint's own guard still refuses to sign anything but one person's root
	await withMutant([slash], async (m) => {
		const { deps } = fakeDeps(people());
		await assert.rejects(m.handle(new Request("https://vibetracks.dev/api/sync/credentials", { method: "POST", headers: { Authorization: "Bearer token-owner-laptop" } }), peopleEnv(), deps));
	});
	const failures = await withMutant([slash, guard], (m) => peopleBoundary(m.handle));
	assert.ok(failures.some((f) => f.startsWith("token-owner-laptop read users/ownerABC1234/")), `the boundary test stayed green with users/<id> and no slash:\n${failures.join("\n")}`);
});

test("mutation: storage keys for a browser cookie, with both guards dropped, reach any page (red)", async () => {
	const failures = await withMutant([
		{ file: "app.ts", marker: 'if (!/^bearer\\s+\\S/i.test(request.headers.get("Authorization") || "")) return json(401, { error: "signed_out", why: "a machine signs in with vt login" });', replacement: "" },
		{ file: "app.ts", marker: 'const person = await deps.person(request, "bearer"); // vt-mutation: the session check', replacement: 'const person = (await deps.person(request, "bearer")) ?? (await deps.person(request, "cookie"));' },
	], (m) => peopleBoundary(m.handle));
	assert.ok(failures.some((f) => f.startsWith("credentials with a browser cookie: 200")), `the boundary test stayed green:\n${failures.join("\n")}`);
});

test("mutation: a page reading with a root that is not the session's shows another person's tracks (red)", async () => {
	// the route takes its root from the session; the mutant takes it from the host the URL names (a plausible bug),
	// and its read credential then covers the whole bucket too: the page must show the other person's bundle
	const failures = await withMutant([
		{ file: "app.ts", marker: "const root = userRoot(person.userId); // vt-mutation: the session's root. WHY: never a URL's, a body's or a header's", replacement: `const root = userRoot(host === "${SISTER_HOST}" ? "${SISTER.userId}" : "${OWNER.userId}");` },
		{ file: "creds.ts", marker: "paths: { prefixPaths: [root], objectPaths: [] as string[] },", replacement: "// MUTANT: no paths" },
	], (m) => peopleBoundary(m.handle));
	assert.ok(failures.some((f) => f.startsWith("owner read the other's bundle: 200")), `the boundary test stayed green:\n${failures.join("\n")}`);
});
