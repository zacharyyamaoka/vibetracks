// The share Worker against a stand-in bucket (node --test worker/test/worker.test.ts; no network, no ports, no login).
//
// What must hold (PEP 0011 §4): a non-public share's files need a valid Access token for that share's own app; a
// file is an exact manifest lookup under exports/<id>/ (never a deleted or trashed one, never another share's);
// ".." and "%2e%2e" are refused; GET and HEAD only; Range, ETag, no-store and no-referrer. The token-check mutation
// at the bottom proves the boundary test can go red: with the check dropped from the source, it fails.

import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { unlinkSync, writeFileSync, readFileSync } from "node:fs";
import { after, before, test } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import { forgetKeys } from "../src/access.ts";
import { handle, type Env, rawPath, segments } from "../src/index.ts";
import { MemoryBucket } from "./memory-bucket.ts";

const WRITER = "b55e9683-7854-4121-a56a-9bae7c3ab1da";
const TEAM = "fixture-team.cloudflareaccess.com";
const ISS = `https://${TEAM}`;
const AUD_ME = "aud-home-me-0123456789abcdef";
const VERSION = "0.4.0";
const SERIES = "0123456789abcdefghijklmnopqrstuvwxyz\n";

type Handle = typeof handle;
let signer: CryptoKey;
let stranger: CryptoKey;
let realFetch: typeof fetch;

function manifest(project: string, files: Record<string, string>) {
	return {
		schema: "folder-sync-manifest/1",
		project,
		host_id: WRITER,
		host_name: "ws",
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
		bucket.put(`${project}/hosts/${WRITER}/manifest.json`, JSON.stringify(manifest(project, files)));
		for (const [path, body] of Object.entries(files)) bucket.put(`${project}/hosts/${WRITER}/${path}`, body);
	}
	// still in the bucket, gone from the manifest (a track that left the share), and a trashed version
	bucket.put(`home/hosts/${WRITER}/exports/me/tracks/t-left.json`, '{"left": true}\n');
	bucket.put(`_trash/home/${WRITER}/20261009T000000Z/exports/me/bundle.json`, '{"trashed": true}\n');
	const assets = {
		async fetch(request: Request): Promise<Response> {
			const path = new URL(request.url).pathname;
			if (path === `/app/${VERSION}/index.html`) {
				return new Response('<link rel="stylesheet" href="static/home.css">\n<script src="static/app.js"></script>\n', { headers: { "Content-Type": "text/html" } });
			}
			if (path === `/app/${VERSION}/static/app.js`) return new Response("// the page\n", { headers: { "Content-Type": "text/javascript" } });
			return new Response("no such asset\n", { status: 404 });
		},
	};
	const env: Env = {
		BUCKET: bucket,
		ASSETS: assets,
		ACCESS_TEAM_DOMAIN: TEAM,
		APP_VERSION: VERSION,
		SHARES: JSON.stringify({ "home/me": { writer: WRITER, public: false, aud: AUD_ME }, "work/public": { writer: WRITER, public: true } }),
	};
	return { bucket, env };
}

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
	return h({ method, url: `https://vibetracks.dev${path}`, headers: new Headers(headers) }, env);
}

before(async () => {
	const pair = (await crypto.subtle.generateKey({ name: "RSASSA-PKCS1-v1_5", modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]), hash: "SHA-256" }, true, ["sign", "verify"])) as CryptoKeyPair;
	const other = (await crypto.subtle.generateKey({ name: "RSASSA-PKCS1-v1_5", modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]), hash: "SHA-256" }, true, ["sign", "verify"])) as CryptoKeyPair;
	signer = pair.privateKey;
	stranger = other.privateKey;
	const jwk = { ...(await crypto.subtle.exportKey("jwk", pair.publicKey)), kid: "k1", alg: "RS256", use: "sig" };
	realFetch = globalThis.fetch;
	// the team's published keys; any other fetch is a test bug (the Worker reaches nothing else)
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
	assert.equal(head.headers.get("Content-Length"), String(Buffer.byteLength('{"schema": "vt-bundle/1", "who": "public"}\n')));
});

test("GET and HEAD only: every other method is refused, with no-referrer", async () => {
	const { env } = setup();
	for (const method of ["POST", "PUT", "PATCH", "DELETE", "OPTIONS"]) {
		const answer = await get(handle, env, "/s/work/public/bundle.json", {}, method);
		assert.equal(answer.status, 405, method);
		assert.equal(answer.headers.get("Allow"), "GET, HEAD");
		assert.equal(answer.headers.get("Referrer-Policy"), "no-referrer");
	}
});

test("a non-public share needs a valid Access token for its own app, page and files alike", async () => {
	assert.deepEqual(await tokenBoundary(handle), []);
	const { env } = setup();
	const ok = await get(handle, env, "/s/home/me/bundle.json", { "Cf-Access-Jwt-Assertion": await token({}) });
	assert.equal(await ok.text(), '{"schema": "vt-bundle/1", "who": "me"}\n');
	assert.equal(ok.headers.get("Cache-Control"), "private, no-store");
	const refused = await get(handle, env, "/s/home/me/bundle.json");
	assert.equal(refused.headers.get("Referrer-Policy"), "no-referrer");
	assert.equal(refused.headers.get("Cache-Control"), "no-store");
	assert.doesNotMatch(await refused.text(), /who/);
});

test("a share with no aud configured is refused even with a valid token", async () => {
	const { env } = setup();
	env.SHARES = { "home/me": { writer: WRITER, public: false } };
	const answer = await get(handle, env, "/s/home/me/bundle.json", { "Cf-Access-Jwt-Assertion": await token({}) });
	assert.equal(answer.status, 403);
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

test("'..' and '%2e%2e' never leave the share: refused before any lookup", async () => {
	const { env, bucket } = setup();
	const auth = { "Cf-Access-Jwt-Assertion": await token({}) };
	for (const path of [
		"/s/home/me/../secret/bundle.json",
		"/s/home/me/%2e%2e/secret/bundle.json",
		"/s/home/me/%2E%2e/secret/bundle.json",
		"/s/home/me/.%2e/secret/bundle.json",
		"/s/home/me/./bundle.json",
		"/s/home/me/%2e/bundle.json",
		"/s/home/me/evidence%2F..%2F..%2Fsecret%2Fbundle.json",
		"/s/home/me/a%5C..%5Cbundle.json",
		"/s/home//me/bundle.json",
		"/s/home/me/%00.json",
		"/s/home/me/%E0%A4%A.json",
		"/%2e%2e/s/home/me/bundle.json",
	]) {
		bucket.calls.length = 0;
		const answer = await get(handle, env, path, auth);
		assert.equal(answer.status, 400, path);
		assert.deepEqual(bucket.calls, [], `${path} reached the bucket`);
	}
	// A real Request resolves dot segments itself: whatever path that leaves still meets that path's own share rule.
	const normalized = await handle(new Request("https://vibetracks.dev/s/work/public/%2e%2e/%2e%2e/home/me/bundle.json"), env);
	assert.equal(normalized.status, 403);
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
	assert.equal(part.headers.get("Content-Range"), `bytes 4-9/${SERIES.length}`);
	assert.equal((await get(handle, env, path, { Range: "bytes=999-" })).status, 416);
	const etag = (await get(handle, env, path)).headers.get("ETag") ?? "";
	assert.equal((await get(handle, env, path, { "If-None-Match": etag })).status, 304);
	const report = await get(handle, env, "/s/home/me/evidence/home/tracks/t-a/report.html", auth);
	assert.equal(report.status, 200);
	assert.equal(report.headers.get("Content-Security-Policy"), "sandbox allow-scripts");
});

test("the page: the same index.html, its code from /app/<version>/, a folder URL and the static/ redirect", async () => {
	const { env } = setup();
	const pageAnswer = await get(handle, env, "/s/work/public/");
	assert.equal(pageAnswer.status, 200);
	const html = await pageAnswer.text();
	assert.match(html, /href="\/app\/0\.4\.0\/static\/home\.css"/);
	assert.match(html, /src="\/app\/0\.4\.0\/static\/app\.js"/);
	const bare = await get(handle, env, "/s/work/public");
	assert.equal(bare.status, 301);
	assert.equal(bare.headers.get("Location"), "/s/work/public/");
	const lazy = await get(handle, env, "/s/work/public/static/vendor/echarts/echarts.common.min.js");
	assert.equal(lazy.status, 302);
	assert.equal(lazy.headers.get("Location"), "/app/0.4.0/static/vendor/echarts/echarts.common.min.js");
	const code = await get(handle, env, "/app/0.4.0/static/app.js");
	assert.equal(code.status, 200);
	assert.equal(code.headers.get("Referrer-Policy"), "no-referrer");
	assert.equal((await get(handle, env, "/s/home/me/static/app.js")).status, 403, "even a redirect needs the share's token");
});

test("mutation: dropping the token check from the source turns the boundary test red", async () => {
	const source = fileURLToPath(new URL("../src/index.ts", import.meta.url));
	const text = readFileSync(source, "utf-8");
	const marker = "await accessDenied(request, env, share); // vt-mutation: the token check";
	assert.ok(text.includes(marker), "the token check's marker moved: update this mutation");
	const mutant = fileURLToPath(new URL(`../src/.mutant-${process.pid}.ts`, import.meta.url));
	writeFileSync(mutant, text.replace(marker, "null; // MUTANT: the token check dropped"));
	try {
		const loaded = (await import(pathToFileURL(mutant).href)) as { handle: Handle };
		const failures = await tokenBoundary(loaded.handle);
		assert.ok(failures.length > 0, "the boundary test stayed green with the token check removed");
		assert.ok(failures.some((f) => f.includes("no token")), failures.join("\n"));
	} finally {
		unlinkSync(mutant);
	}
});
