// The Vibe Tracks Worker on vibetracks.dev: the page, its code and installers, view-only shares behind Cloudflare Access,
// and the one account across Zach's apps mounted at /fs/ (folder-sync PEP 0003; Vibe Tracks PEP 0011b, amended
// 2026-10-27).
//
//   GET  /                                   signed in: the page (the same one vt serve shows) plus site/account.js, your
//                                            own view online, read through /fs/ with your session (worker/site/account.js);
//                                            signed out: the landing page (site/landing/index.html), with a Sign in link
//   GET  /privacy  /terms                    the shared account's privacy policy and terms (legal.ts)
//   *    /fs/*                               folder-sync-accounts through the FOLDER_SYNC service binding, unchanged
//                                            (method, URL, body, cookies, Origin): its sign-in (/fs/signin, Google), the
//                                            page that approves `vt login` (/fs/device), /fs/v1/me, /fs/v1/folders/…, and
//                                            a machine's short-lived keys (/fs/v1/credentials)
//   GET  /app/<version>/…  /dl/…  /install.sh  /install.cmd   the page's code, the installers, the pinned engine: no data
//   GET  /s/<space>/<id>/…                  a share's export, behind its own Access app (PEP 0011 §4, unchanged)
//
// WHY no sign-in, session or storage key here any more (Zach, Oct 27; folder-sync PEP 0003): one identity across Vibe
// Tracks, Robot Parts and folder-sync, so the accounts, the sessions and the minting of every person's keys are
// folder-sync-accounts', in one place, and this Worker holds none of it. WHY mounted at /fs/ on vibetracks.dev and not
// called on another domain (PEP 0003 §3.2): the page calls only its own origin, and the session cookie is host-only
// here, so no third-party cookie and no token in page JavaScript. The separation between people stays R2's own check,
// now made by the key folder-sync-accounts scopes to the session's own users/<id>/ on every read.
//
// This file imports no npm module, so the unit tests run on bare Node.

import { AccessError, verifyAccess } from "./access.ts";
import { ContractError, type ManifestEntry, Project, type R2BucketLike, type R2ObjectBodyLike, type R2ObjectLike } from "./folder-sync-read.ts";
import { LINKS, PRIVACY, TERMS } from "./legal.ts";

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

/** A Worker another one is bound to (a service binding), or the assets. */
export interface Fetcher {
	fetch(request: Request): Promise<Response>;
}

export interface Env {
	BUCKET?: Bucket;
	ASSETS?: Fetcher;
	/** folder-sync-accounts, the one account (wrangler.toml `services`): everything under /fs/ goes to it unchanged */
	FOLDER_SYNC?: Fetcher;
	ACCESS_TEAM_DOMAIN?: string;
	APP_VERSION?: string;
	SHARES?: string | Record<string, ShareConfig>;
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
 *  a person's files never become scripts: folder-sync-accounts serves no .js as script, and an .html or .svg only
 *  under its own CSP sandbox (/fs/v1/folders/…/files/…). */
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

function pageHeaders(): Headers {
	return headers({ "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store", "Content-Security-Policy": PAGE_POLICY, "X-Frame-Options": "DENY" });
}

async function accountPage(env: Env, head: boolean): Promise<Response> {
	const page = await pageHtml(env);
	if (page instanceof Response) return page;
	// WHY right before app.js: bundle.js has made VT.B by then, and app.js's first read must already go to the person's
	// own view (account.js sets VT.B.base, VT.B.urlFor and VT.B.source, the page's own data seam; the page is unchanged)
	const boot = `<script src="/app/${page.version}/static/app.js"></script>`;
	if (!page.html.includes(boot)) return text(503, "the page has no app.js to put the account before");
	const account = `<link rel="stylesheet" href="/app/${page.version}/site/account.css">\n<script src="/app/${page.version}/site/account.js"></script>\n`;
	return new Response(head ? null : page.html.replace(boot, account + boot), { status: 200, headers: pageHeaders() });
}

/** Is this request signed in? Asked of the account service itself (GET /fs/v1/me with the request's own cookie), so
 *  this Worker still reads no session: true (200 with a user), false (no cookie at all, or 401), null (it can't say:
 *  not bound, down, any other answer). WHY no cookie means signed out without asking: the session is a cookie on this
 *  site, so a request without one carries no session, and a first-time visitor costs no call. */
export async function signedIn(request: Request, env: Env): Promise<boolean | null> {
	const cookie = request.headers.get("Cookie");
	if (!cookie) return false;
	if (!env.FOLDER_SYNC) return null;
	try {
		// WHY the request's own origin: the account service decides which app a request is for from its URL (apps.json)
		const answer = await env.FOLDER_SYNC.fetch(new Request(new URL("/fs/v1/me", request.url), { headers: { Cookie: cookie, Accept: "application/json" } }));
		if (answer.status === 401) return false;
		if (answer.status !== 200) return null;
		const body = (await answer.json().catch(() => null)) as { user?: { id?: unknown } } | null;
		return !!(body && body.user && body.user.id) || null;
	} catch {
		return null;
	}
}

/** The landing page (site/landing/index.html, laid out by build_app.py): what a signed-out visitor gets at /. It is
 *  self-contained (no script, no file of its own), so the account pages' strict policy holds it as it is. */
async function landingPage(env: Env, head: boolean): Promise<Response> {
	const version = env.APP_VERSION ?? "";
	if (!env.ASSETS || !VERSION.test(version)) return text(503, "the page is not deployed with this Worker (APP_VERSION and its assets)");
	const answer = await env.ASSETS.fetch(new Request(new URL(`/app/${version}/landing/index.html`, "https://assets.invalid/")));
	if (!answer.ok) return text(503, `the landing page /app/${version}/landing/index.html is not in the Worker's assets`);
	const out = pageHeaders();
	out.set("Vary", "Cookie");
	return new Response(head ? null : await answer.text(), { status: 200, headers: out });
}

/** /: signed out, the landing page; signed in, your own view (accountPage). WHY your own view when the account service
 *  can't say: that is what / was before the landing page, and its own card says what is wrong (account.js). */
async function frontPage(request: Request, env: Env, head: boolean): Promise<Response> {
	if ((await signedIn(request, env)) === false) return landingPage(env, head); // vt-mutation: signed out gets the landing page
	const page = await accountPage(env, head);
	page.headers.set("Vary", "Cookie");
	return page;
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

// ------------------------------------------------------------------------------------------------ the one account

/** /fs/*: folder-sync-accounts, exactly as asked. WHY unchanged (method, URL, body, cookies, Origin): its CSRF rule reads
 *  the Origin and X-Folder-Sync, its sign-in callback reads the cookies, and it decides which app a request is for
 *  from the request's own URL (apps.json: https://vibetracks.dev is the app vibetracks). */
function accounts(request: Request, env: Env): Promise<Response> | Response {
	if (!env.FOLDER_SYNC) return json(503, { error: "not_configured", why: "the account service is not bound to this Worker yet" });
	return env.FOLDER_SYNC.fetch(request);
}

/** What the routes this Worker no longer has answer. WHY 410 with a sentence: a vt older than the switch reads "why"
 *  and shows it; it must say what to do, not look like an outage. */
function moved(): Response {
	return json(410, { error: "gone", why: "sign-in and sync keys moved to folder-sync accounts at /fs/: update Vibe Tracks, then run vt login" });
}

// ------------------------------------------------------------------------------------------------ the routes

export async function handle(request: Request, env: Env): Promise<Response> {
	// WHY first and before any check of ours: the account service checks its own paths, methods and origins
	if (rawPath(request.url).startsWith("/fs/")) return accounts(request, env);
	const method = request.method.toUpperCase();
	const parts = segments(rawPath(request.url));
	if (parts === null) return text(400, "refused: an empty, '.' or '..' segment (encoded or not), a backslash or an encoded slash");
	const head = method === "HEAD";
	const read = method === "GET" || head;
	if (parts[0] === "api" || parts[0] === "me" || (parts[0] === "dev" && parts[1] === "mailbox")) return moved();
	if (!read) return text(405, "GET and HEAD only here", { Allow: "GET, HEAD" });
	if (parts.length === 1 && parts[0] === "") return frontPage(request, env, head);
	if (parts.length === 1 && (parts[0] === "privacy" || parts[0] === "terms")) return legalPage(env, parts[0], head);
	if (parts.length === 1 && parts[0] === "device") {
		// an old `vt login` link: the page that approves a machine is the account service's now
		return redirect(302, `/fs/device${new URL(request.url).search}`, "no-store");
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
