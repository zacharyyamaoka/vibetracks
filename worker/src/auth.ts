// Vibe Tracks' own accounts (PEP 0011b): Better Auth on this Worker, its users and sessions in D1.
//
// - People sign in with Google (production) or a 6-digit email code (ENVIRONMENT=dev, the local proof only).
// - A machine signs in with the device authorization grant (RFC 8628, Better Auth's deviceAuthorization plugin):
//   `vt login` shows a code, the person approves it at /device while signed in, and the machine receives a session
//   of its own, used as a bearer token (the bearer plugin). That session IS the revocable device grant: deleting it
//   (the account page's Devices, or `vt logout`) stops the machine at its next credentials refresh.
// - Sessions last 90 days and renew while used, so a machine that syncs never has to sign in again.
//
// WHY Better Auth (0011b's decision table): stock sign-in, sessions, OAuth and the device grant, on Workers and D1,
// with nothing per person hand-rolled; the same library Zach's accounts service already runs in production.

import { betterAuth } from "better-auth";
import { APIError } from "better-auth/api";
import { bearer, deviceAuthorization, emailOTP } from "better-auth/plugins";
import type { Deps, Device, Env, Person } from "./app.ts";
import { signUpAllowed } from "./signup.ts";

const DAY_S = 24 * 60 * 60;
export const CLIENT_ID = "vt";

/** Dev only: the last code sent to each email, read by the local proof at /dev/mailbox. */
const mailbox = new Map<string, string>();

export function createAuth(env: Env) {
	const dev = env.ENVIRONMENT === "dev";
	const google = env.GOOGLE_CLIENT_ID && env.GOOGLE_CLIENT_SECRET
		? { clientId: env.GOOGLE_CLIENT_ID, clientSecret: env.GOOGLE_CLIENT_SECRET, prompt: "select_account" as const }
		: null;
	return betterAuth({
		appName: "Vibe Tracks",
		baseURL: env.PUBLIC_URL,
		basePath: "/api/auth",
		secret: env.BETTER_AUTH_SECRET,
		// eslint-disable-next-line @typescript-eslint/no-explicit-any
		database: env.DB as any,
		trustedOrigins: [new URL(env.PUBLIC_URL!).origin],
		session: { expiresIn: 90 * DAY_S, updateAge: DAY_S },
		// Dev signs many people in from one address, so the limiter is off there; in production it is counted in D1,
		// because Workers memory is per isolate.
		rateLimit: { enabled: !dev, storage: "database" },
		advanced: {
			ipAddress: { ipAddressHeaders: ["cf-connecting-ip"] },
			// WHY: Better Auth awaits a schema check before its first request, and on Workers a cancelled first request
			// can leave it hanging (better-auth #11651, met by Simple Hosted Files); migrations/0001 is the schema.
			database: { validateSchema: false },
		},
		socialProviders: google && !dev ? { google } : {},
		databaseHooks: {
			user: {
				create: {
					// vt-mutation: the sign-up list. WHY: an account is storage, so the operator decides who may make one
					// (signup.ts; vibetracks.dev sets "*", anyone, since Zach, Oct 27: "Can you just make it public? so
					// anyone can join?"). WHY throw: Better Auth then answers 403 with this message (and Google's callback
					// lands on the page's errorCallbackURL), where returning false leaves a bare 500
					before: async (user: { email?: string }) => {
						if (!signUpAllowed(user.email, env.SIGN_UP_EMAILS)) {
							throw new APIError("FORBIDDEN", { code: "SIGN_UP_CLOSED", message: "New accounts are not open on this Vibe Tracks right now" });
						}
						return undefined;
					},
				},
			},
		},
		plugins: [
			deviceAuthorization({
				expiresIn: "15m",
				interval: "5s",
				verificationUri: "/device",
				// WHY one client: the only thing that signs a machine in is vt; any other client id is refused
				validateClient: (clientId: string) => clientId === CLIENT_ID,
			}),
			bearer(),
			...(dev
				? [emailOTP({
					otpLength: 6,
					expiresIn: 300,
					sendVerificationOTP: async ({ email, otp }: { email: string; otp: string }) => {
						mailbox.set(email.toLowerCase(), otp);
					},
				})]
				: []),
		],
	});
}

type Auth = ReturnType<typeof createAuth>;
const cache = new WeakMap<object, Auth>();

function authFor(env: Env): Auth {
	let auth = cache.get(env);
	if (!auth) {
		auth = createAuth(env);
		cache.set(env, auth);
	}
	return auth;
}

/** "vt on a-laptop (linux)" for a machine's session (vt sends User-Agent vibetracks/<v> (<host>; <os>)), else the
 *  browser's family. */
export function deviceLabel(userAgent: string | null | undefined): { label: string; kind: "machine" | "browser" } {
	const ua = userAgent || "";
	const vt = /^vibetracks\/\S+\s+\(([^;)]{1,80});\s*([^)]{1,40})\)/.exec(ua);
	if (vt) return { label: `vt on ${vt[1].trim()} (${vt[2].trim()})`, kind: "machine" };
	const browser = /Edg\//.test(ua) ? "Edge" : /Firefox\//.test(ua) ? "Firefox" : /Chrome\//.test(ua) ? "Chrome" : /Safari\//.test(ua) ? "Safari" : "A browser";
	const os = /Windows/.test(ua) ? "Windows" : /Mac OS X|Macintosh/.test(ua) ? "macOS" : /Android/.test(ua) ? "Android" : /iPhone|iPad/.test(ua) ? "iOS" : /Linux/.test(ua) ? "Linux" : "";
	return { label: os ? `${browser} on ${os}` : browser, kind: "browser" };
}

/** The live accounts layer, or null while the Worker has no database or secret (every account route then says so). */
export function liveDeps(env: Env): Deps | null {
	if (!env.DB || !env.BETTER_AUTH_SECRET || !env.PUBLIC_URL) return null;
	const auth = authFor(env);
	const sessionOf = async (request: Request, via: "cookie" | "bearer") => {
		const sent = new Headers();
		if (via === "bearer") {
			const authorization = request.headers.get("Authorization");
			if (!authorization || !/^bearer\s+\S/i.test(authorization)) return null;
			sent.set("Authorization", authorization);
		} else {
			// WHY the cookie alone: a page request never authenticates through a bearer it was handed
			const cookie = request.headers.get("Cookie");
			if (!cookie) return null;
			sent.set("Cookie", cookie);
		}
		const ua = request.headers.get("User-Agent");
		if (ua) sent.set("User-Agent", ua);
		return auth.api.getSession({ headers: sent });
	};
	return {
		auth: (request) => auth.handler(request),
		async person(request, via): Promise<Person | null> {
			const found = await sessionOf(request, via);
			if (!found?.user?.id || !found.session?.id) return null;
			return { userId: found.user.id, email: found.user.email, name: found.user.name || null, sessionId: found.session.id };
		},
		async devices(person): Promise<Device[]> {
			const ctx = await auth.$context;
			const now = Date.now();
			const sessions = await ctx.internalAdapter.listSessions(person.userId);
			return sessions
				.filter((s) => new Date(s.expiresAt).getTime() > now)
				.map((s) => ({ id: s.id, ...deviceLabel(s.userAgent), created: new Date(s.createdAt).toISOString(), lastUsed: new Date(s.updatedAt).toISOString(), current: s.id === person.sessionId }))
				.sort((a, b) => (a.lastUsed < b.lastUsed ? 1 : -1));
		},
		async revoke(person, deviceId): Promise<boolean> {
			const ctx = await auth.$context;
			// WHY found among this person's own sessions: an id never reaches another person's session
			const target = (await ctx.internalAdapter.listSessions(person.userId)).find((s) => s.id === deviceId);
			if (!target) return false;
			await ctx.internalAdapter.deleteSession(target.token);
			return true;
		},
		s3: (request) => fetch(request),
		now: () => Date.now(),
		mailbox: env.ENVIRONMENT === "dev" ? (email) => mailbox.get(email.toLowerCase()) ?? null : undefined,
	};
}
