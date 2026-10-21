// Cloudflare Access's token, checked inside the Worker for every non-public share (PEP 0011 §4).
//
// Access puts a signed JWT in the Cf-Access-Jwt-Assertion header of every request it lets through. The Worker
// verifies it itself: the RS256 signature against the team's published keys (https://<team>/cdn-cgi/access/certs),
// the issuer (https://<team>), the share's own AUD tag (one Access app per share path), and the token's times.
//
// WHY check in the Worker as well as in Access: an Access app that is missing, mis-scoped or deleted would otherwise
// leave a share's path open with nothing behind it; with this check a request that did not pass the share's own app
// is refused here too. Erasable TypeScript only, so Node runs it without a build step.

export class AccessError extends Error {}

export interface AccessOptions {
	teamDomain?: string;
	aud?: string;
	/** seconds since the epoch (tests); default: now */
	now?: number;
}

interface Jwk extends JsonWebKey {
	kid?: string;
}

const SKEW_S = 60;
const CERTS_TTL_MS = 10 * 60 * 1000;
const REFETCH_AFTER_MS = 60 * 1000;
const certs = new Map<string, { at: number; keys: Jwk[] }>();
const imported = new Map<string, CryptoKey>();

export function teamOrigin(teamDomain: string): string {
	const host = teamDomain.trim().replace(/^https?:\/\//i, "").replace(/\/+$/, "");
	if (!/^[a-z0-9-]+(\.[a-z0-9-]+)+$/i.test(host)) throw new AccessError(`ACCESS_TEAM_DOMAIN ${JSON.stringify(teamDomain)} is not a host name`);
	return `https://${host.toLowerCase()}`;
}

function b64url(text: string): Uint8Array {
	if (!/^[A-Za-z0-9_-]*$/.test(text)) throw new AccessError("the token is not base64url");
	const pad = text.length % 4 === 0 ? "" : "=".repeat(4 - (text.length % 4));
	const binary = atob(text.replace(/-/g, "+").replace(/_/g, "/") + pad);
	return Uint8Array.from(binary, (c) => c.charCodeAt(0));
}

function part(text: string): Record<string, unknown> {
	try {
		const value = JSON.parse(new TextDecoder().decode(b64url(text)));
		if (value && typeof value === "object" && !Array.isArray(value)) return value as Record<string, unknown>;
	} catch (error) {
		if (error instanceof AccessError) throw error;
	}
	throw new AccessError("the token is not a JWT");
}

async function keysOf(origin: string, refresh: boolean): Promise<Jwk[]> {
	const cached = certs.get(origin);
	const age = cached ? Date.now() - cached.at : Infinity;
	if (cached && age < CERTS_TTL_MS && !(refresh && age > REFETCH_AFTER_MS)) return cached.keys;
	const response = await fetch(`${origin}/cdn-cgi/access/certs`);
	if (!response.ok) throw new AccessError(`the team's keys could not be read (${response.status})`);
	const body = (await response.json()) as { keys?: Jwk[] };
	const keys = Array.isArray(body.keys) ? body.keys : [];
	certs.set(origin, { at: Date.now(), keys });
	return keys;
}

async function keyFor(origin: string, kid: string): Promise<CryptoKey> {
	const id = `${origin} ${kid}`;
	const known = imported.get(id);
	if (known) return known;
	let jwk = (await keysOf(origin, false)).find((k) => k.kid === kid);
	if (!jwk) jwk = (await keysOf(origin, true)).find((k) => k.kid === kid); // keys rotate: look once more
	if (!jwk) throw new AccessError("the token was signed by a key the team does not publish");
	const { kid: _kid, ...material } = jwk;
	const key = await crypto.subtle.importKey("jwk", { ...material, alg: "RS256", ext: true }, { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }, false, ["verify"]);
	imported.set(id, key);
	return key;
}

/** The token's claims when it is a valid Access token for this share's app; AccessError otherwise. */
export async function verifyAccess(token: string | null, options: AccessOptions): Promise<Record<string, unknown>> {
	if (!options.teamDomain || !options.aud) {
		throw new AccessError("this share has no Access app configured (ACCESS_TEAM_DOMAIN and its aud)");
	}
	const origin = teamOrigin(options.teamDomain);
	if (!token) throw new AccessError("no Access token (Cf-Access-Jwt-Assertion)");
	const pieces = token.split(".");
	if (pieces.length !== 3) throw new AccessError("the token is not a JWT");
	const header = part(pieces[0]);
	const claims = part(pieces[1]);
	if (header.alg !== "RS256" || typeof header.kid !== "string") throw new AccessError("the token is not RS256 with a key id");
	const key = await keyFor(origin, header.kid);
	const signed = new TextEncoder().encode(`${pieces[0]}.${pieces[1]}`);
	if (!(await crypto.subtle.verify("RSASSA-PKCS1-v1_5", key, b64url(pieces[2]), signed))) {
		throw new AccessError("the token's signature does not verify");
	}
	if (claims.iss !== origin) throw new AccessError("the token was issued by another team");
	const aud = Array.isArray(claims.aud) ? claims.aud : [claims.aud];
	if (!aud.includes(options.aud)) throw new AccessError("the token is for another Access app (aud)");
	const now = options.now ?? Math.floor(Date.now() / 1000);
	if (typeof claims.exp !== "number" || claims.exp <= now) throw new AccessError("the token has expired");
	if (typeof claims.nbf === "number" && claims.nbf > now + SKEW_S) throw new AccessError("the token is not valid yet");
	if (typeof claims.iat === "number" && claims.iat > now + SKEW_S) throw new AccessError("the token was issued in the future");
	return claims;
}

/** Tests only: forget cached keys (a new key pair per test file). */
export function forgetKeys(): void {
	certs.clear();
	imported.clear();
}
