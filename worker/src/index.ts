// The Vibe Tracks Worker on vibetracks.dev: your own tracks after you sign in (PEP 0011a), and view-only shares behind
// Cloudflare Access (PEP 0011 §4).
//
//   GET|HEAD /                           the account page: the same page vt serve shows, plus account.js, which signs
//                                        the person in with Simple Hosted Files and feeds the page the share files
//                                        THEIR machines published into THEIR account. This Worker holds none of it.
//   GET|HEAD /s/<space>/<id>/            the page (the same page vt serve shows), its code from /app/<version>/
//   GET|HEAD /s/<space>/<id>/<path>      exports/<id>/<path> from the writer host's folder-sync manifest
//   GET|HEAD /app/<version>/<path>       the page's code and vendored engines (Workers assets); no data, Access Bypass
//
// WHY the account page reads nothing here (0011a, "The page on vibetracks.dev"): each person's data is in their own
// Simple Hosted Files account and is read in the browser with their own session, so a signed-out visitor, a bug in this
// Worker or a leaked Worker config can show nobody's tracks. There is no R2 binding until a share goes live.
//
// Built on folder-sync's reference reader (./folder-sync-read.ts): a share's file is an EXACT key lookup in the
// writer host's manifest (<project>/hosts/<writer>/manifest.json) for exports/<id>/<path>, then a GET of
// <project>/hosts/<writer>/exports/<id>/<path>, sha256-checked. So a file folder-sync no longer lists (a track that
// left the share, a deleted file) is never served, and a trashed version (_trash/…) can't even be named.
//
// The rules (each a WHY from PEP 0011 §4):
// - every non-public share needs a valid Access token for that share's own app (access.ts); a public one is Bypass;
// - GET and HEAD only: an export is view-only, there is nothing to write;
// - the path is decoded once; an empty, ".", ".." or encoded-dot segment, a backslash or an encoded slash is refused;
// - Range requests, the manifest's sha256 as the ETag, `Cache-Control: private, no-store` for a non-public share,
//   and `Referrer-Policy: no-referrer` on every response;
// - a share's page, tab or report that is HTML or SVG is sandboxed (`Content-Security-Policy: sandbox allow-scripts`),
//   as vt serve does, so a producer's page never runs as this origin.
// Deploy config (wrangler.toml [vars]): ACCOUNTS_SERVER (the Simple Hosted Files server, 0011a), APP_VERSION,
// ACCESS_TEAM_DOMAIN, SHARES = {"<space>/<id>": {writer, project?, public?, aud?}}; `vt share apply` prints the share
// part, and the R2 binding a live share needs.

import { ContractError, type ManifestEntry, Project, type R2BucketLike, type R2ObjectBodyLike, type R2ObjectLike } from "./folder-sync-read.ts";
import { AccessError, verifyAccess } from "./access.ts";

export interface ShareConfig {
	writer: string;
	project?: string;
	public?: boolean;
	aud?: string;
}

/** R2's binding, with the `range` option a Range request uses. */
export interface Bucket extends R2BucketLike {
	get(
		key: string,
		options?: { onlyIf?: { etagDoesNotMatch?: string }; range?: { offset: number; length?: number } },
	): Promise<R2ObjectBodyLike | R2ObjectLike | null>;
}

export interface Env {
	/** folder-sync's bucket: bound only once a share goes live (`vt share apply` prints the block); absent, no share
	 *  file can be read at all. */
	BUCKET?: Bucket;
	ASSETS?: { fetch(request: Request): Promise<Response> };
	ACCESS_TEAM_DOMAIN?: string;
	APP_VERSION?: string;
	SHARES?: string | Record<string, ShareConfig>;
	/** The Simple Hosted Files server the account page signs in with and reads from (PEP 0011a). */
	ACCOUNTS_SERVER?: string;
}

/** What the Worker needs of a request; a real Request has all three. */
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
		// WHY all of these: ".." or "%2e%2e" would climb out of the share; an encoded "/" or "\" would split a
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

const projects = new WeakMap<object, Map<string, Project>>();

function projectOf(bucket: Bucket, name: string): Project {
	let byName = projects.get(bucket);
	if (!byName) {
		byName = new Map();
		projects.set(bucket, byName);
	}
	let project = byName.get(name);
	if (!project) {
		project = new Project(bucket, name);
		byName.set(name, project);
	}
	return project;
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

// ------------------------------------------------------------------------------------------------ the routes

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

async function page(request: RequestLike, env: Env, cache: string, head: boolean): Promise<Response> {
	const version = env.APP_VERSION ?? "";
	if (!env.ASSETS || !VERSION.test(version)) return text(503, "the page is not deployed with this Worker (APP_VERSION and its assets)");
	const answer = await env.ASSETS.fetch(new Request(new URL(`/app/${version}/index.html`, "https://assets.invalid/")));
	if (!answer.ok) return text(503, `the page /app/${version}/index.html is not in the Worker's assets`);
	// The page is the same file vt serve sends; its own static/ references point at the versioned code here.
	const html = (await answer.text()).replace(/(\s(?:href|src)=")static\//g, `$1/app/${version}/static/`);
	return new Response(head ? null : html, { status: 200, headers: headers({ "Content-Type": "text/html; charset=utf-8", "Cache-Control": cache }) });
}

// ------------------------------------------------------------------------------------------------ the account page

/** ACCOUNTS_SERVER as an origin: https anywhere, plain http only on this machine (a dev server); null otherwise. */
export function accountsOrigin(raw: string | undefined): string | null {
	if (!raw) return null;
	let url: URL;
	try {
		url = new URL(raw);
	} catch {
		return null;
	}
	const local = url.hostname === "localhost" || url.hostname === "127.0.0.1";
	if (url.protocol !== "https:" && !(url.protocol === "http:" && local)) return null;
	return url.origin;
}

/** The account page's policy: its own code, the accounts server's SDK and API, the page's blob: refs, nothing else.
 *  WHY (0011a): the page holds the person's session for their own account, so no script from anywhere else may run
 *  beside it, and nothing may frame it. 'wasm-unsafe-eval' and blob: scripts are the pivot's (Perspective loads its
 *  WebAssembly glue from a blob it makes); a pack's own files never become scripts (no .js evidence, and account.js
 *  makes no blob of an .html/.svg). 'unsafe-inline' styles are the page's style attributes; scripts stay strict. */
export function accountPolicy(server: string): string {
	return [
		"default-src 'none'",
		`script-src 'self' 'wasm-unsafe-eval' blob: ${server}`,
		"style-src 'self' 'unsafe-inline'",
		`img-src 'self' data: blob: ${server}`,
		"font-src 'self' data:",
		`connect-src 'self' blob: data: ${server}`,
		"worker-src 'self' blob:",
		"frame-src 'self' blob:",
		"media-src 'self' blob:",
		"manifest-src 'self'",
		"base-uri 'none'",
		"form-action 'none'",
		"frame-ancestors 'none'",
		"object-src 'none'",
	].join("; ");
}

async function accountPage(env: Env, head: boolean): Promise<Response> {
	const server = accountsOrigin(env.ACCOUNTS_SERVER);
	if (!server) return text(503, "accounts are not set up on this Worker (ACCOUNTS_SERVER)");
	const version = env.APP_VERSION ?? "";
	if (!env.ASSETS || !VERSION.test(version)) return text(503, "the page is not deployed with this Worker (APP_VERSION and its assets)");
	const answer = await env.ASSETS.fetch(new Request(new URL(`/app/${version}/index.html`, "https://assets.invalid/")));
	if (!answer.ok) return text(503, `the page /app/${version}/index.html is not in the Worker's assets`);
	const html = (await answer.text()).replace(/(\s(?:href|src)=")static\//g, `$1/app/${version}/static/`);
	// WHY right before app.js: bundle.js has made VT.B by then, and app.js's first read must already go to the account
	// (account.js sets VT.B.source, the page's own data seam; the page itself is unchanged, §6)
	const boot = `<script src="/app/${version}/static/app.js"></script>`;
	if (!html.includes(boot)) return text(503, "the page has no app.js to put the account before");
	const account =
		`<meta name="vt-accounts" content="${server}">\n` +
		`<link rel="stylesheet" href="/app/${version}/account/account.css">\n` +
		`<script src="/app/${version}/account/account.js"></script>\n`;
	return new Response(head ? null : html.replace(boot, account + boot), {
		status: 200,
		headers: headers({
			"Content-Type": "text/html; charset=utf-8",
			"Cache-Control": "no-store",
			"Content-Security-Policy": accountPolicy(server),
			"X-Frame-Options": "DENY",
		}),
	});
}

async function file(request: RequestLike, env: Env, share: ShareConfig, space: string, id: string, rest: string[], cache: string, head: boolean): Promise<Response> {
	const name = rest[rest.length - 1];
	const dot = name.lastIndexOf(".");
	const suffix = dot > 0 ? name.slice(dot).toLowerCase() : "";
	const type = TYPES[suffix];
	if (!type) return text(404, "not a file a share holds");
	const bucket = env.BUCKET;
	if (!bucket) return text(503, "no bucket is bound to this Worker, so no share file can be read");
	const project = projectOf(bucket, share.project || space);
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
		const key = `${share.project || space}/hosts/${share.writer}/${path}`;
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

async function assets(request: RequestLike, env: Env, parts: string[], head: boolean): Promise<Response> {
	if (!env.ASSETS || parts.length < 2 || parts.slice(1).some((p) => p === "" || p.startsWith("."))) return text(404, "no such page file");
	const url = new URL(`/${parts.map(encodeURIComponent).join("/")}`, "https://assets.invalid/");
	const answer = await env.ASSETS.fetch(new Request(url, { method: head ? "HEAD" : "GET" }));
	const out = new Headers(answer.headers);
	out.set("Referrer-Policy", "no-referrer");
	out.set("X-Content-Type-Options", "nosniff");
	return new Response(head ? null : answer.body, { status: answer.status, headers: out });
}

export async function handle(request: RequestLike, env: Env): Promise<Response> {
	const method = request.method.toUpperCase();
	if (method !== "GET" && method !== "HEAD") return text(405, "a share is view-only: GET and HEAD only", { Allow: "GET, HEAD" });
	const head = method === "HEAD";
	const parts = segments(rawPath(request.url));
	if (parts === null) return text(400, "refused: an empty, '.' or '..' segment (encoded or not), a backslash or an encoded slash");
	if (parts.length === 1 && parts[0] === "") return accountPage(env, head);
	if (parts[0] === "app") return assets(request, env, parts, head);
	if (parts[0] === "static" && parts.length > 1 && VERSION.test(env.APP_VERSION ?? "")) {
		// the account page's own relative static/ URLs (its scripts compute a few): the versioned code, which holds no data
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
	if (rest.length === 1 && (rest[0] === "" || rest[0] === "index.html")) return page(request, env, cache, head);
	if (rest.includes("")) return text(404, "not found");
	if (rest[0] === "static" && VERSION.test(env.APP_VERSION ?? "")) {
		// the page's own relative static/ URLs (its scripts compute a few): the versioned code, which holds no data
		return redirect(302, `/app/${env.APP_VERSION}/static/${rest.slice(1).map(encodeURIComponent).join("/")}`, cache);
	}
	return file(request, env, share, space, id, rest, cache, head);
}

export default {
	async fetch(request: Request, env: Env): Promise<Response> {
		return handle(request, env);
	},
};
