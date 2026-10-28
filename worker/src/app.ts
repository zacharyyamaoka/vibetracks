// The Vibe Tracks Worker on vibetracks.dev (PEP 0011b): Vibe Tracks' own sign-in, the short-lived storage keys a
// signed-in machine syncs with, the person's own tracks online, and view-only shares behind Cloudflare Access.
//
//   GET  /                                   the page (the same one vt serve shows) plus site/account.js: sign in with
//                                            Google, then your own tracks, read from YOUR prefix only
//   GET  /device[?user_code=…]               approve a machine that ran `vt login` (RFC 8628 device authorization)
//   GET  /privacy  /terms                    the shared account's privacy policy and terms (legal.ts)
//   *    /api/auth/*                         Better Auth: Google sign-in, sessions, the device flow, sign-out
//   POST /api/sync/credentials               a machine's bearer session -> R2 keys for users/<its person>/ for 15 min
//   GET  /api/me                             your account, the exports your machines synced, your devices
//   POST /api/devices/revoke {id}            sign one device out (a stolen laptop): it stops at its next refresh
//   GET  /me/<space>/<host>/<share>/<path>   one file of one of your exports
//   GET  /app/<version>/…  /dl/…            the page's code, the installers and the pinned sync engine: no data
//   GET  /s/<space>/<id>/…                  a share's export, behind its own Access app (PEP 0011 §4, unchanged)
//
// WHY the separation is R2's (0011b): each person's files live under users/<their account id>/ in the one bucket,
// and every key this Worker hands out or reads with is a temporary credential R2 itself scopes to that prefix. The
// root is only ever taken from the request's session, never from a URL, a body or a header.
//
// This file imports no npm module: Better Auth lives behind `Deps` (auth.ts), so the unit tests run on bare Node.

import { AccessError, verifyAccess } from "./access.ts";
import { mint, NotConfigured, ttlOf, userRoot, type CredsEnv } from "./creds.ts";
import { ContractError, type ManifestEntry, Project, type R2BucketLike, type R2ObjectBodyLike, type R2ObjectLike } from "./folder-sync-read.ts";
import { LINKS, PRIVACY, TERMS } from "./legal.ts";
import { file as myFile, shares as myShares } from "./me.ts";
import { S3Bucket, type FetchLike } from "./s3-bucket.ts";

export interface ShareConfig {
	writer: string;
	project?: string;
	public?: boolean;
	aud?: string;
	/** The owner's account root (users/<id>/) once shares are read from per-person storage; "" = the v0 layout. */
	root?: string;
}

/** R2's binding, with the `range` option a Range request uses (shares only; absent until one goes live). */
export interface Bucket extends R2BucketLike {
	get(
		key: string,
		options?: { onlyIf?: { etagDoesNotMatch?: string }; range?: { offset: number; length?: number } },
	): Promise<R2ObjectBodyLike | R2ObjectLike | null>;
}

export interface Env extends CredsEnv {
	BUCKET?: Bucket;
	ASSETS?: { fetch(request: Request): Promise<Response> };
	ACCESS_TEAM_DOMAIN?: string;
	APP_VERSION?: string;
	SHARES?: string | Record<string, ShareConfig>;
	/** "production" (the committed value) or "dev" (a local proof: email codes instead of Google). */
	ENVIRONMENT?: string;
	PUBLIC_URL?: string;
	DB?: unknown;
	BETTER_AUTH_SECRET?: string;
	GOOGLE_CLIENT_ID?: string;
	GOOGLE_CLIENT_SECRET?: string;
	/** Who may create an account (signup.ts): listed emails, "*" = anyone, unset = nobody new. A secret: real emails. */
	SIGN_UP_EMAILS?: string;
}

/** A signed-in person, as a session proves them. */
export interface Person {
	userId: string;
	email: string;
	name: string | null;
	sessionId: string;
}

export interface Device {
	id: string;
	label: string;
	kind: "machine" | "browser";
	created: string;
	lastUsed: string;
	current: boolean;
}

/** What the routes need from the accounts layer (auth.ts builds the live one over Better Auth and D1). */
export interface Deps {
	auth(request: Request): Promise<Response>;
	/** The person whose session this request carries: by its cookie (a browser) or its bearer token (a machine). */
	person(request: Request, via: "cookie" | "bearer"): Promise<Person | null>;
	devices(person: Person): Promise<Device[]>;
	revoke(person: Person, deviceId: string): Promise<boolean>;
	/** Requests to the S3 endpoint (tests and the proof answer them locally). */
	s3: FetchLike;
	now(): number;
	/** Dev only: the last sign-in code sent to an email. */
	mailbox?(email: string): string | null;
}

export interface RequestLike {
	method: string;
	url: string;
	headers: Headers;
}

const ID = /^[a-z0-9][a-z0-9-]{0,62}$/;
const HOST_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const VERSION = /^[A-Za-z0-9][A-Za-z0-9._+-]{0,40}$/;
/** What a share's file may be served as: vt serve's own allowlist (vibetracks/views/refs.py TYPES). */
const TYPES: Record<string, string> = {
	".json": "application/json; charset=utf-8",
	".jsonl": "application/x-ndjson; charset=utf-8",
	".md": "text/markdown; charset=utf-8",
	".txt": "text/plain; charset=utf-8",
	".log": "text/plain; charset=utf-8",
	".csv": "text/csv; charset=utf-8",
	".yaml": "text/plain; charset=utf-8",
	".yml": "text/plain; charset=utf-8",
	".html": "text/html; charset=utf-8",
	".htm": "text/html; charset=utf-8",
	".svg": "image/svg+xml",
	".png": "image/png",
	".jpg": "image/jpeg",
	".jpeg": "image/jpeg",
	".webp": "image/webp",
	".gif": "image/gif",
	".mp4": "video/mp4",
	".webm": "video/webm",
	".pdf": "application/pdf",
};
const ACTIVE = new Set([".html", ".htm", ".svg"]);
const READ_TTL_S = 300;

// ------------------------------------------------------------------------------------------------ answers

function headers(extra: Record<string, string> = {}): Headers {
	const out = new Headers(extra);
	out.set("Referrer-Policy", "no-referrer");
	out.set("X-Content-Type-Options", "nosniff");
	if (!out.has("Cache-Control")) out.set("Cache-Control", "no-store");
	return out;
}

function text(status: number, message: string, extra: Record<string, string> = {}): Response {
	return new Response(`${message}\n`, { status, headers: headers({ "Content-Type": "text/plain; charset=utf-8", ...extra }) });
}

function json(status: number, body: unknown, extra: Record<string, string> = {}): Response {
	return new Response(JSON.stringify(body), { status, headers: headers({ "Content-Type": "application/json; charset=utf-8", ...extra }) });
}

function redirect(status: number, location: string, cache: string): Response {
	return new Response(null, { status, headers: headers({ Location: location, "Cache-Control": cache }) });
}

// ------------------------------------------------------------------------------------------------ the path

/** The path exactly as sent: no URL parser has resolved dot segments or decoded anything yet. */
export function rawPath(url: string): string {
	const afterHost = url.replace(/^[A-Za-z][A-Za-z0-9+.-]*:\/\/[^/?#]*/, "");
	return afterHost.split(/[?#]/, 1)[0] || "/";
}

/** The path's segments, each percent-decoded exactly once; null when any is refused. A trailing "" means a folder. */
export function segments(raw: string): string[] | null {
	if (!raw.startsWith("/")) return null;
	const parts = raw.slice(1).split("/");
	const out: string[] = [];
	for (let i = 0; i < parts.length; i++) {
		const piece = parts[i];
		const last = i === parts.length - 1;
		if (piece === "") {
			if (last) {
				out.push("");
				continue;
			}
			return null; // an empty segment inside the path
		}
		let decoded: string;
		try {
			decoded = decodeURIComponent(piece);
		} catch {
			return null;
		}
		// WHY all of these: ".." or "%2e%2e" would climb out of a prefix; an encoded "/" or "\" would split a
		// segment after the check; a control character has no business in a file name.
		if (decoded === "." || decoded === ".." || /[\/\\\u0000-\u001f\u007f]/.test(decoded)) return null;
		out.push(decoded);
	}
	return out;
}

function shareMap(env: Env): Map<string, ShareConfig> {
	let raw: unknown = env.SHARES ?? {};
	if (typeof raw === "string") {
		try {
			raw = JSON.parse(raw || "{}");
		} catch {
			raw = {};
		}
	}
	const out = new Map<string, ShareConfig>();
	if (raw && typeof raw === "object") {
		for (const [key, value] of Object.entries(raw as Record<string, unknown>)) {
			if (value && typeof value === "object") out.set(key, value as ShareConfig);
		}
	}
	return out;
}

function parseRange(header: string | null, size: number): { offset: number; length: number } | null | "unsatisfiable" {
	if (!header) return null;
	const match = /^\s*bytes=(\d*)-(\d*)\s*$/.exec(header);
	if (!match || (!match[1] && !match[2])) return null;
	let start: number;
	let end: number;
	if (match[1]) {
		start = Number(match[1]);
		end = match[2] ? Math.min(Number(match[2]), size - 1) : size - 1;
	} else {
		const length = Number(match[2]);
		if (length === 0) return "unsatisfiable";
		start = Math.max(0, size - length);
		end = size - 1;
	}
	if (start >= size || start > end) return "unsatisfiable";
	return { offset: start, length: end - start + 1 };
}

function hasBody(object: R2ObjectBodyLike | R2ObjectLike | null): object is R2ObjectBodyLike {
	return !!object && typeof (object as R2ObjectBodyLike).arrayBuffer === "function";
}

// ------------------------------------------------------------------------------------------------ shares (PEP 0011 §4)

/** Refuses a request that did not pass this share's own Access app; null lets it through. */
export async function accessDenied(request: RequestLike, env: Env, share: ShareConfig): Promise<Response | null> {
	try {
		await verifyAccess(request.headers.get("Cf-Access-Jwt-Assertion"), { teamDomain: env.ACCESS_TEAM_DOMAIN, aud: share.aud });
		return null;
	} catch (error) {
		if (error instanceof AccessError) return text(403, `refused: ${error.message}`);
		throw error;
	}
}

async function pageHtml(env: Env): Promise<{ html: string; version: string } | Response> {
	const version = env.APP_VERSION ?? "";
	if (!env.ASSETS || !VERSION.test(version)) return text(503, "the page is not deployed with this Worker (APP_VERSION and its assets)");
	const answer = await env.ASSETS.fetch(new Request(new URL(`/app/${version}/index.html`, "https://assets.invalid/")));
	if (!answer.ok) return text(503, `the page /app/${version}/index.html is not in the Worker's assets`);
	// The page is the same file vt serve sends; its own static/ references point at the versioned code here.
	return { html: (await answer.text()).replace(/(\s(?:href|src)=")static\//g, `$1/app/${version}/static/`), version };
}

async function sharePage(env: Env, cache: string, head: boolean): Promise<Response> {
	const page = await pageHtml(env);
	if (page instanceof Response) return page;
	return new Response(head ? null : page.html, { status: 200, headers: headers({ "Content-Type": "text/html; charset=utf-8", "Cache-Control": cache }) });
}

async function shareFile(request: RequestLike, env: Env, share: ShareConfig, space: string, id: string, rest: string[], cache: string, head: boolean): Promise<Response> {
	const name = rest[rest.length - 1];
	const dot = name.lastIndexOf(".");
	const suffix = dot > 0 ? name.slice(dot).toLowerCase() : "";
	const type = TYPES[suffix];
	if (!type) return text(404, "not a file a share holds");
	const bucket = env.BUCKET;
	if (!bucket) return text(503, "no bucket is bound to this Worker, so no share file can be read");
	const project = new Project(bucket, share.project || space, share.root || "");
	const path = `exports/${id}/${rest.join("/")}`;
	let entry: ManifestEntry | undefined;
	try {
		const manifest = await project.manifest(share.writer);
		entry = manifest?.files.find((e) => e.path === path); // exact: never a prefix, never a trashed version
	} catch (error) {
		if (error instanceof ContractError) return text(503, "the writer's manifest could not be read");
		throw error;
	}
	if (!entry) return text(404, "not in this share's export");
	const etag = `"${entry.sha256}"`;
	const base: Record<string, string> = { "Content-Type": type, ETag: etag, "Accept-Ranges": "bytes", "Cache-Control": cache };
	if (ACTIVE.has(suffix)) base["Content-Security-Policy"] = "sandbox allow-scripts";
	if ((request.headers.get("If-None-Match") || "") === etag) return new Response(null, { status: 304, headers: headers(base) });
	const range = parseRange(request.headers.get("Range"), entry.size);
	if (range === "unsatisfiable") {
		return new Response(null, { status: 416, headers: headers({ ...base, "Content-Range": `bytes */${entry.size}` }) });
	}
	if (range) {
		const key = `${share.root || ""}${share.project || space}/hosts/${share.writer}/${path}`;
		const object = await bucket.get(key, { range });
		if (!hasBody(object) || object.size !== entry.size) return text(503, "the file is changing; try again");
		const body = await object.arrayBuffer();
		return new Response(head ? null : body, {
			status: 206,
			headers: headers({ ...base, "Content-Range": `bytes ${range.offset}-${range.offset + range.length - 1}/${entry.size}`, "Content-Length": String(range.length) }),
		});
	}
	let data: ArrayBuffer;
	try {
		data = await project.read(share.writer, path); // sha256-checked against the manifest, re-read once on a race
	} catch (error) {
		if (error instanceof ContractError) return text(404, "not in this share's export");
		throw error;
	}
	return new Response(head ? null : data, { status: 200, headers: headers({ ...base, "Content-Length": String(data.byteLength) }) });
}

async function assets(env: Env, parts: string[], head: boolean): Promise<Response> {
	if (!env.ASSETS || parts.length < 2 || parts.slice(1).some((p) => p === "" || p.startsWith("."))) return text(404, "no such file");
	const url = new URL(`/${parts.map(encodeURIComponent).join("/")}`, "https://assets.invalid/");
	const answer = await env.ASSETS.fetch(new Request(url, { method: head ? "HEAD" : "GET" }));
	const out = new Headers(answer.headers);
	out.set("Referrer-Policy", "no-referrer");
	out.set("X-Content-Type-Options", "nosniff");
	return new Response(head ? null : answer.body, { status: answer.status, headers: out });
}

// ------------------------------------------------------------------------------------------------ the person's pages

/** The policy of the pages that hold a session: this site's own code only, never framed, nothing else.
 *  'wasm-unsafe-eval' and blob: scripts are the pivot's (Perspective loads its WebAssembly glue from a blob it makes);
 *  an export's files never become scripts (no .js is served from /me/, and no .html/.svg at all). */
export const PAGE_POLICY = [
	"default-src 'none'",
	"script-src 'self' 'wasm-unsafe-eval' blob:",
	"style-src 'self' 'unsafe-inline'",
	"img-src 'self' data: blob:",
	"font-src 'self' data:",
	"connect-src 'self' blob: data:",
	"worker-src 'self' blob:",
	"frame-src 'self' blob:",
	"media-src 'self' blob:",
	"manifest-src 'self'",
	"base-uri 'none'",
	"form-action 'self'",
	"frame-ancestors 'none'",
	"object-src 'none'",
].join("; ");

function signInMethod(env: Env): "google" | "email" | "none" {
	if (env.ENVIRONMENT === "dev") return "email";
	return env.GOOGLE_CLIENT_ID && env.GOOGLE_CLIENT_SECRET ? "google" : "none";
}

function pageHeaders(): Headers {
	return headers({ "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store", "Content-Security-Policy": PAGE_POLICY, "X-Frame-Options": "DENY" });
}

async function accountPage(env: Env, head: boolean): Promise<Response> {
	const page = await pageHtml(env);
	if (page instanceof Response) return page;
	// WHY right before app.js: bundle.js has made VT.B by then, and app.js's first read must already go to the
	// person's own export (account.js sets VT.B.source, the page's own data seam; the page itself is unchanged)
	const boot = `<script src="/app/${page.version}/static/app.js"></script>`;
	if (!page.html.includes(boot)) return text(503, "the page has no app.js to put the account before");
	const account =
		`<meta name="vt-signin" content="${signInMethod(env)}">\n` +
		`<link rel="stylesheet" href="/app/${page.version}/site/account.css">\n` +
		`<script src="/app/${page.version}/site/signin.js"></script>\n` +
		`<script src="/app/${page.version}/site/account.js"></script>\n`;
	return new Response(head ? null : page.html.replace(boot, account + boot), { status: 200, headers: pageHeaders() });
}

function devicePage(env: Env, head: boolean): Response {
	const version = env.APP_VERSION ?? "";
	if (!VERSION.test(version)) return text(503, "the page is not deployed with this Worker (APP_VERSION)");
	const html = `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sign in a machine · Vibe Tracks</title>
<link rel="icon" href="data:,">
<meta name="vt-signin" content="${signInMethod(env)}">
<link rel="stylesheet" href="/app/${version}/static/tokens.css">
<link rel="stylesheet" href="/app/${version}/site/account.css">
</head>
<body class="vt-device-page">
<main class="vt-acct-cover" data-testid="vt-device"><div class="vt-acct-card" role="status"><p class="vt-acct-small">Loading…</p></div></main>
<script src="/app/${version}/site/signin.js"></script>
<script src="/app/${version}/site/device.js"></script>
</body>
</html>
`;
	return new Response(head ? null : html, { status: 200, headers: pageHeaders() });
}

/** /privacy and /terms: static text in the sign-in card's style (legal.ts). WHY served even before APP_VERSION is
 *  set: Google's review reads them, and they hold no data; without a version they are drawn unstyled. */
function legalPage(env: Env, which: "privacy" | "terms", head: boolean): Response {
	const version = VERSION.test(env.APP_VERSION ?? "") ? env.APP_VERSION : null;
	const styles = version
		? `<link rel="stylesheet" href="/app/${version}/static/tokens.css">\n<link rel="stylesheet" href="/app/${version}/site/account.css">\n`
		: "";
	const html = `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${which === "privacy" ? "Privacy" : "Terms"} · BAM Robotics</title>
<meta name="description" content="${which === "privacy" ? "What the account behind Vibe Tracks, Robot Parts and folder-sync stores, why, and how to have it deleted." : "The terms of the account behind Vibe Tracks, Robot Parts and folder-sync."}">
<link rel="icon" href="data:,">
${styles}</head>
<body class="vt-device-page">
<main class="vt-legal" data-testid="vt-legal-${which}"><article class="vt-acct-card vt-legal-card">
${which === "privacy" ? PRIVACY : TERMS}
<p class="vt-acct-foot"><a href="/">Vibe Tracks</a> · ${LINKS}</p>
</article></main>
</body>
</html>
`;
	return new Response(head ? null : html, { status: 200, headers: pageHeaders() });
}

// ------------------------------------------------------------------------------------------------ the person's data

function readBucket(env: Env, deps: Deps, root: string): Promise<S3Bucket> {
	// WHY a read-only credential for each request: what this request may read is exactly the session's prefix,
	// enforced by R2, whatever a route below does with the path
	return mint(env, root, "object-read-only", READ_TTL_S, deps.now()).then((creds) => new S3Bucket(creds, deps.s3));
}

function sameOrigin(request: RequestLike, env: Env): boolean {
	const origin = request.headers.get("Origin");
	try {
		return !!origin && !!env.PUBLIC_URL && origin === new URL(env.PUBLIC_URL).origin;
	} catch {
		return false;
	}
}

async function credentials(request: Request, env: Env, deps: Deps): Promise<Response> {
	// WHY a bearer only: these are a machine's keys; a browser's cookie never gets storage credentials
	if (!/^bearer\s+\S/i.test(request.headers.get("Authorization") || "")) return json(401, { error: "signed_out", why: "a machine signs in with vt login" });
	const person = await deps.person(request, "bearer"); // vt-mutation: the session check
	if (!person) return json(401, { error: "signed_out", why: "this machine is signed out (signed out or revoked)" });
	let minted;
	try {
		minted = await mint(env, userRoot(person.userId), "object-read-write", ttlOf(env), deps.now());
	} catch (error) {
		if (error instanceof NotConfigured) return json(503, { error: "not_configured", why: "sync storage is not set up on vibetracks.dev yet" });
		throw error;
	}
	return json(200, { ...minted, User: { id: person.userId, email: person.email } });
}

async function me(request: Request, env: Env, deps: Deps): Promise<Response> {
	const person = await deps.person(request, "cookie");
	if (!person) return json(401, { error: "signed_out" });
	let found: Awaited<ReturnType<typeof myShares>> = [];
	let storage: "ok" | "not_configured" = "ok";
	try {
		found = await myShares(await readBucket(env, deps, userRoot(person.userId)), userRoot(person.userId));
	} catch (error) {
		if (!(error instanceof NotConfigured)) throw error;
		storage = "not_configured";
	}
	return json(200, { user: { email: person.email, name: person.name }, storage, shares: found, devices: await deps.devices(person) });
}

async function revoke(request: Request, env: Env, deps: Deps): Promise<Response> {
	// WHY the Origin check: a cookie rides along on any site's form post; only this site's own page may revoke
	if (!sameOrigin(request, env)) return json(403, { error: "forbidden", why: "only vibetracks.dev itself can sign a device out" });
	if (!(request.headers.get("Content-Type") || "").toLowerCase().startsWith("application/json")) return json(415, { error: "json_only" });
	const person = await deps.person(request, "cookie");
	if (!person) return json(401, { error: "signed_out" });
	let id: unknown;
	try {
		id = ((await request.json()) as { id?: unknown }).id;
	} catch {
		return json(400, { error: "bad_request" });
	}
	if (typeof id !== "string" || !/^[A-Za-z0-9_-]{8,128}$/.test(id)) return json(400, { error: "bad_request" });
	return (await deps.revoke(person, id)) ? json(200, { ok: true }) : json(404, { error: "not_found" });
}

async function myFileRoute(request: Request, env: Env, deps: Deps, parts: string[], head: boolean): Promise<Response> {
	const person = await deps.person(request, "cookie");
	if (!person) return text(401, "sign in on vibetracks.dev to see your tracks");
	const [, space, host, share, ...rest] = parts;
	const root = userRoot(person.userId); // vt-mutation: the session's root. WHY: never a URL's, a body's or a header's
	let answer;
	try {
		answer = await myFile(await readBucket(env, deps, root), root, space || "", host || "", share || "", rest);
	} catch (error) {
		if (error instanceof NotConfigured) return text(503, "sync storage is not set up on vibetracks.dev yet");
		throw error;
	}
	if (!answer.ok) return text(answer.status, answer.why);
	return new Response(head ? null : answer.data, {
		status: 200,
		headers: headers({ "Content-Type": answer.type, ETag: `"${answer.sha256}"`, "Cache-Control": "private, no-store", "Content-Length": String(answer.data.byteLength) }),
	});
}

function loopback(request: RequestLike): boolean {
	const host = new URL(request.url).hostname;
	return host === "127.0.0.1" || host === "localhost" || host === "[::1]";
}

// ------------------------------------------------------------------------------------------------ the routes

export async function handle(request: Request, env: Env, deps: Deps | null): Promise<Response> {
	const method = request.method.toUpperCase();
	const parts = segments(rawPath(request.url));
	if (parts === null) return text(400, "refused: an empty, '.' or '..' segment (encoded or not), a backslash or an encoded slash");
	const head = method === "HEAD";
	const read = method === "GET" || head;

	if (parts[0] === "api") {
		if (parts[1] === "auth") {
			if (!deps) return json(503, { error: "not_configured", why: "sign-in is not set up on this Worker yet" });
			// WHY a second guard: the email-code plugin is only loaded in dev; a production request for it is a 404 here
			// even if a config mistake loaded it
			if (env.ENVIRONMENT !== "dev" && parts.slice(2).some((p) => p.includes("email-otp"))) return json(404, { error: "not_found" });
			return deps.auth(request);
		}
		if (!deps) return json(503, { error: "not_configured", why: "sign-in is not set up on this Worker yet" });
		if (parts[1] === "sync" && parts[2] === "credentials" && parts.length === 3) {
			return method === "POST" ? credentials(request, env, deps) : json(405, { error: "post_only" }, { Allow: "POST" });
		}
		if (parts[1] === "me" && parts.length === 2) return read ? me(request, env, deps) : json(405, { error: "get_only" }, { Allow: "GET, HEAD" });
		if (parts[1] === "devices" && parts[2] === "revoke" && parts.length === 3) {
			return method === "POST" ? revoke(request, env, deps) : json(405, { error: "post_only" }, { Allow: "POST" });
		}
		return json(404, { error: "not_found" });
	}
	if (parts[0] === "dev" && parts[1] === "mailbox" && parts.length === 2) {
		// the local proof reads its sign-in codes here; production has no mailbox (and no email codes) at all
		if (env.ENVIRONMENT !== "dev" || !loopback(request) || !deps?.mailbox) return text(404, "not found");
		const email = new URL(request.url).searchParams.get("email") || "";
		return json(200, { email, code: deps.mailbox(email) });
	}
	if (!read) return text(405, "GET and HEAD only here", { Allow: "GET, HEAD" });
	if (parts.length === 1 && parts[0] === "") return accountPage(env, head);
	if (parts.length === 1 && parts[0] === "device") return devicePage(env, head);
	if (parts.length === 1 && (parts[0] === "privacy" || parts[0] === "terms")) return legalPage(env, parts[0], head);
	if (parts[0] === "me") {
		if (!deps) return text(401, "sign in on vibetracks.dev to see your tracks");
		return myFileRoute(request, env, deps, parts, head);
	}
	if (parts[0] === "app" || parts[0] === "dl") return assets(env, parts, head);
	if (parts.length === 1 && (parts[0] === "install.sh" || parts[0] === "install.cmd")) return assets(env, ["dl", parts[0]], head);
	if (parts[0] === "static" && parts.length > 1 && VERSION.test(env.APP_VERSION ?? "")) {
		// the page's own relative static/ URLs (its scripts compute a few): the versioned code, which holds no data
		return redirect(302, `/app/${env.APP_VERSION}/static/${parts.slice(1).map(encodeURIComponent).join("/")}`, "no-store");
	}
	if (parts[0] !== "s" || parts.length < 3) return text(404, "not found");
	const [, space, id, ...rest] = parts;
	const share = shareMap(env).get(`${space}/${id}`);
	if (!share || !ID.test(space) || !ID.test(id) || !HOST_ID.test(String(share.writer))) return text(404, "no such share");
	if (share.public !== true) {
		const denied = await accessDenied(request, env, share); // vt-mutation: the token check
		if (denied) return denied;
	}
	// WHY no-store for a non-public share: an intermediary or the browser must not keep a copy Access can't revoke
	const cache = share.public === true ? "public, max-age=60" : "private, no-store";
	if (rest.length === 0) return redirect(301, `/s/${space}/${id}/`, cache);
	if (rest.length === 1 && (rest[0] === "" || rest[0] === "index.html")) return sharePage(env, cache, head);
	if (rest.includes("")) return text(404, "not found");
	if (rest[0] === "static" && VERSION.test(env.APP_VERSION ?? "")) {
		return redirect(302, `/app/${env.APP_VERSION}/static/${rest.slice(1).map(encodeURIComponent).join("/")}`, cache);
	}
	return shareFile(request, env, share, space, id, rest, cache, head);
}
