// Built-in sync, end to end and local (PEP 0011b): two people, three machines (three HOME folders), the real Worker
// under `wrangler dev` (Better Auth on a local D1, email codes instead of Google), the real sync engine (folder-sync,
// installed by `vt sync engine --install` from the Worker's /dl/ and checked against its pin), a stand-in for R2's
// temporary-credential checks (folder-sync's e2e/r2standin) in front of `rclone serve s3`, and a headless Chromium for
// every step a person takes. Fixture data only; test keys generated here; nothing leaves this machine.
//
//   SYNC_PROOF_DIR=<scratch> FOLDER_SYNC_REPO=<folder-sync checkout> ENGINE_DIR=<scripts/build_sync_engine.py --out>
//   RCLONE=<pinned rclone> [GO=<go binary>] node worker/test/sync-proof.mjs [all|up|run|down]
//
// Ports (all 127.0.0.1): 4901 the Worker (inspector 4902), 4905 B1's vt serve, 4910 the R2 stand-in, 4911 the store.
// What it proves, each a line of proof.json:
// - person A signs two machines in with `vt login` (a code, approved in the browser), person B one machine with the
//   page's Sign in button; nobody types a key. A2 is a fresh machine as the installer leaves it: its vt service already
//   running (it races the sign-in for the first pass) and no rclone yet (folder-sync downloads the pinned one);
// - A's two machines converge both ways (a note from A1 reaches A2; a memory written on A2 reaches A1's state);
// - B never sees A and A never sees B: in the store (each root holds one person's machines), in each machine's folder,
//   through each person's own keys (direct S3 probes refused), and online (each page shows only its person's tracks);
// - signed out, nothing: the page, /api/me, /me/*, the credentials endpoint;
// - revoking A2 on the account page stops A2 within one refresh (measured), while A1 keeps syncing;
// - the mutation: a Worker that mints without the prefix scope lets B's keys read A's files (red); restored, refused.

import { spawn, spawnSync } from "node:child_process";
import { createHash, randomBytes, randomUUID } from "node:crypto";
import { cpSync, existsSync, mkdirSync, openSync, readFileSync, readdirSync, renameSync, rmSync, statSync, symlinkSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { AwsClient } from "../src/vendor/aws4fetch.js";

const REPO = resolve(fileURLToPath(new URL("../..", import.meta.url)));
const WORKER = join(REPO, "worker");
const DIR = process.env.SYNC_PROOF_DIR ? resolve(process.env.SYNC_PROOF_DIR) : null;
const FS_REPO = process.env.FOLDER_SYNC_REPO ? resolve(process.env.FOLDER_SYNC_REPO) : null;
const ENGINE_DIR = process.env.ENGINE_DIR ? resolve(process.env.ENGINE_DIR) : null;
const RCLONE = process.env.RCLONE ? resolve(process.env.RCLONE) : null;
const GO = process.env.GO || "go";
const SITE = "http://127.0.0.1:4901";
const GATE = "127.0.0.1:4910";
const STORE = "127.0.0.1:4911";
const B1_PAGE = "http://127.0.0.1:4905";
const VERSION = "0.4.0-sync-proof";
const BUCKET = "folder-sync";
const TTL_S = 45;
const PEOPLE = {
	A: { email: "owner@example.com", tracks: ["Side project", "Fixture Robotics"] },
	B: { email: "sister@example.com", tracks: ["Garden beds", "Piano practice"] },
};
const MACHINES = {
	A1: { person: "A", id: "b55e9683-7854-4121-a56a-9bae7c3ab1da", name: "a-laptop", writer: true },
	A2: { person: "A", id: null, name: "a-mac", writer: false },
	B1: { person: "B", id: "7c9e6679-7425-40de-944b-e07fc1f90ae7", name: "b-laptop", writer: true },
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const checks = [];
function check(name, ok, detail = "") {
	checks.push({ name, ok: !!ok, detail: typeof detail === "string" ? detail : JSON.stringify(detail) });
	console.log(`${ok ? "PASS" : "FAIL"} ${name}${detail ? ` · ${typeof detail === "string" ? detail.slice(0, 200) : JSON.stringify(detail).slice(0, 200)}` : ""}`);
	return !!ok;
}

function need() {
	for (const [name, value] of Object.entries({ SYNC_PROOF_DIR: DIR, FOLDER_SYNC_REPO: FS_REPO, ENGINE_DIR, RCLONE })) {
		if (!value) throw new Error(`${name} must be set`);
	}
	if (!existsSync(join(WORKER, "node_modules", "wrangler", "bin", "wrangler.js"))) throw new Error("worker/node_modules is missing: npm install --prefix worker");
	mkdirSync(DIR, { recursive: true });
}
const P = (...parts) => join(DIR, ...parts);
const wrangler = () => join(WORKER, "node_modules", "wrangler", "bin", "wrangler.js");

// ------------------------------------------------------------------------------------------------ the stack

function keys() {
	const path = P("keys.json");
	if (!existsSync(path)) {
		// test values for this run only: the stand-in's parent key, its account id, Better Auth's secret
		const k = { account: `acct${randomBytes(8).toString("hex")}`, parentId: `parent${randomBytes(8).toString("hex")}`, parentSecret: randomBytes(24).toString("hex"), authSecret: randomBytes(32).toString("hex") };
		writeFileSync(path, JSON.stringify(k), { mode: 0o600 });
	}
	return JSON.parse(readFileSync(path, "utf8"));
}

function start(name, argv, cwd, env = {}) {
	const log = openSync(P(`${name}.log`), "a");
	// WHY detached: the pid is a process group (wrangler and its workerd), so down stops exactly what this started
	const child = spawn(argv[0], argv.slice(1), { cwd, detached: true, stdio: ["ignore", log, log], env: { ...process.env, ...env } });
	child.unref();
	writeFileSync(P(`${name}.pid`), String(child.pid));
	return child.pid;
}

function stop(name) {
	const file = P(`${name}.pid`);
	if (!existsSync(file)) return;
	const pid = Number(readFileSync(file, "utf8"));
	try { process.kill(-pid, "SIGTERM"); } catch { /* gone */ }
	rmSync(file, { force: true });
}

async function ready(url, seconds = 120) {
	const until = Date.now() + seconds * 1000;
	while (Date.now() < until) {
		try {
			const answer = await fetch(url);
			if (answer.status < 500 || answer.status === 503) return true;
		} catch { /* not yet */ }
		await sleep(400);
	}
	throw new Error(`${url} did not answer within ${seconds} s`);
}

function workerArgs(k, config = join(WORKER, "wrangler.toml")) {
	const vars = {
		ENVIRONMENT: "dev", PUBLIC_URL: SITE, APP_VERSION: VERSION, R2_ENDPOINT: `http://${GATE}`, R2_ACCOUNT_ID: k.account,
		SYNC_BUCKET: BUCKET, SYNC_CREDENTIAL_TTL_S: String(TTL_S), BETTER_AUTH_SECRET: k.authSecret,
		R2_PARENT_ACCESS_KEY_ID: k.parentId, R2_PARENT_SECRET_ACCESS_KEY: k.parentSecret,
		SIGN_UP_EMAILS: `${PEOPLE.A.email},${PEOPLE.B.email}`,
	};
	// WHY --local-upstream: with a custom-domain route, wrangler dev otherwise rewrites the request's URL and Origin to
	// vibetracks.dev, and Better Auth then (rightly) refuses every sign-in from 127.0.0.1 as a foreign origin
	return [process.execPath, wrangler(), "dev", "--config", config, "--port", "4901", "--ip", "127.0.0.1", "--inspector-port", "4902",
		"--local-upstream", "127.0.0.1:4901", "--upstream-protocol", "http",
		"--persist-to", P("site-state"), "--show-interactive-dev-session=false", ...Object.entries(vars).flatMap(([a, b]) => ["--var", `${a}:${b}`])];
}

async function up() {
	need();
	const k = keys();
	for (const sub of ["s3", "homes", "shots", "video", "bin", "tmp"]) mkdirSync(P(sub), { recursive: true });
	mkdirSync(P("s3", BUCKET), { recursive: true });
	const build = spawnSync("python3", [join(WORKER, "build_app.py"), "--version", VERSION, "--engine", ENGINE_DIR, "--public-url", SITE], { encoding: "utf8" });
	if (build.status !== 0) throw new Error(`build_app failed:\n${build.stdout}${build.stderr}`);
	const migrate = spawnSync(process.execPath, [wrangler(), "d1", "migrations", "apply", "DB", "--local", "--persist-to", P("site-state"), "--config", join(WORKER, "wrangler.toml")], {
		cwd: WORKER, encoding: "utf8", env: { ...process.env, CI: "1", WRANGLER_SEND_METRICS: "false" },
	});
	if (migrate.status !== 0) throw new Error(`migrations failed:\n${migrate.stdout}${migrate.stderr}`);
	const standin = P("bin", "r2standin");
	const go = spawnSync(GO, ["-C", FS_REPO, "build", "-o", standin, "./e2e/r2standin"], { encoding: "utf8" });
	if (go.status !== 0) throw new Error(`r2standin build failed: ${go.stderr}`);
	start("store", [RCLONE, "serve", "s3", "--addr", STORE, "--config", "/dev/null", "--cache-dir", P("store-cache"), P("s3")], DIR);
	start("gate", [standin, "serve", "--listen", GATE, "--backend", STORE, "--account", k.account, "--parent", `${k.parentId}:${k.parentSecret}`, "--log", P("gate.jsonl")], DIR);
	start("site", workerArgs(k), WORKER, { WRANGLER_SEND_METRICS: "false", FORCE_COLOR: "0", CI: "1" });
	await ready(`http://${GATE}/`);
	await ready(`${SITE}/`);
	console.log(`up: the Worker ${SITE}, the R2 stand-in ${GATE} in front of the store ${STORE}; state in ${DIR}`);
}

async function down() {
	need();
	for (const name of ["a2-service", "b1-serve", "site", "gate", "store"]) stop(name);
	console.log("down: stopped what up started (by its recorded process groups)");
}

// ------------------------------------------------------------------------------------------------ the machines

function homeOf(m) { return P("homes", m); }

function envOf(m) {
	const home = homeOf(m);
	return {
		PATH: "/usr/bin:/bin", HOME: home, USERPROFILE: home, LANG: "C.UTF-8", TMPDIR: P("tmp"),
		PYTHONPATH: REPO, PYTHONDONTWRITEBYTECODE: "1", VT_SERVER: SITE, VT_ENGINE_BASE: `${SITE}/dl`,
		// WHY A2 gets no rclone: it is the fresh machine, so folder-sync installs the pinned rclone itself
		// (downloads.rclone.org, checksum-pinned) in its first command, as on a person's new Mac
		...(m === "A2" ? {} : { FOLDER_SYNC_RCLONE: RCLONE }),
	};
}

/** `vt <args>` on machine m: python3 -m vibetracks from this checkout, its own HOME. */
function vt(m, args, { input, timeout = 300_000 } = {}) {
	const done = spawnSync("python3", ["-m", "vibetracks", ...args], { cwd: P("tmp"), env: envOf(m), encoding: "utf8", input, timeout });
	return { code: done.status, out: done.stdout || "", err: done.stderr || "" };
}

function mustVt(m, args, opts) {
	const done = vt(m, args, opts);
	if (done.code !== 0) throw new Error(`${m}: vt ${args.join(" ")} exited ${done.code}\n${done.out}\n${done.err}`);
	return done;
}

function hostFile(m) {
	const spec = MACHINES[m];
	if (!spec.id) spec.id = randomUUID();
	const path = join(homeOf(m), ".folder-sync", "host.json");
	mkdirSync(dirname(path), { recursive: true, mode: 0o700 });
	// folder-sync's own host.json (folder-sync-host/1): the machine id every file is named after, and its name
	writeFileSync(path, JSON.stringify({ schema: "folder-sync-host/1", id: spec.id, name: spec.name, created_at: "2026-10-25T12:00:00Z" }, null, 2) + "\n", { mode: 0o600 });
}

function copySpace(from, to) {
	mkdirSync(to, { recursive: true });
	for (const item of ["space.yaml", "tracks", "shares", "producers", "events", "records"]) {
		if (existsSync(join(from, item))) cpSync(join(from, item), join(to, item), { recursive: true });
	}
}

function setUpMachines() {
	for (const m of Object.keys(MACHINES)) {
		rmSync(homeOf(m), { recursive: true, force: true });
		mkdirSync(homeOf(m), { recursive: true });
		hostFile(m);
		const person = PEOPLE[MACHINES[m].person];
		const space = (name) => join(homeOf(m), "vt", name);
		mustVt(m, ["init", "--person", person.email, "--home", "home", "--home-path", space("home"), "--no-scan"]);
		if (m === "A1") {
			copySpace(join(REPO, "fixtures", "spaces", "home"), space("home"));
			copySpace(join(REPO, "fixtures", "spaces", "work"), space("work"));
			mustVt(m, ["space", "join", space("work"), "--writer", "self", "--name", "work"]);
		} else if (m === "B1") {
			copySpace(join(REPO, "fixtures", "accounts", "sister", "home"), space("home"));
		}
		// A2, A's second machine, gets nothing else: vt init made it the writer of an empty home, as on any new machine,
		// and its first sign-in must join it to A's spaces (home and work) and follow A1, with nothing typed
		const engine = mustVt(m, ["sync", "engine", "--install", "--json"]);
		const info = JSON.parse(engine.out.trim().split("\n").pop());
		check(`${m}: the pinned engine installs from the Worker's /dl/ and checks out`, info.installed_now && info.path.startsWith(homeOf(m)) && /folder-sync v0-/.test(info.version || ""), info);
	}
}

// ------------------------------------------------------------------------------------------------ the people

async function browserKit() {
	const require = createRequire(join(REPO, "storybook", "package.json"));
	const { chromium } = require("playwright");
	return chromium.launch({ headless: true });
}

async function code(email) {
	const answer = await fetch(`${SITE}/dev/mailbox?email=${encodeURIComponent(email)}`);
	return (await answer.json()).code;
}

/** On vibetracks.dev (the local Worker): sign in with the dev email code if the card asks, then approve the code.
 *  `pace` (ms) is for the recorded hero only: a beat on each state and typing a person can follow. */
async function approve(page, url, email, shot, pace = 0) {
	const beat = () => (pace ? sleep(pace) : null);
	const enter = (selector, text) => (pace ? page.locator(selector).pressSequentially(text, { delay: 35 }) : page.fill(selector, text));
	await page.goto(url);
	await page.waitForSelector('[data-testid="vt-signin-email"], [data-testid="vt-device-approve"], [data-testid="vt-device-done"]', { timeout: 30_000 });
	if (await page.$('[data-testid="vt-signin-email"]')) {
		await beat();
		await enter('[data-testid="vt-signin-email"]', email);
		await page.click('[data-testid="vt-signin-send"]');
		await page.waitForSelector('[data-testid="vt-signin-code-step"]:not([hidden])');
		await beat();
		await enter('[data-testid="vt-signin-code"]', await code(email));
		await page.click('[data-testid="vt-signin-verify"]');
		await page.waitForSelector('[data-testid="vt-device-approve"]', { timeout: 30_000 });
	}
	await beat();
	if (shot) await page.screenshot({ path: P("shots", shot) });
	await page.click('[data-testid="vt-device-approve"]');
	await page.waitForSelector('[data-testid="vt-device-done"]', { timeout: 30_000 });
	await beat();
	return page.textContent('[data-testid="vt-device-done"]');
}

/** `vt login` on machine m, approved in `page` as `email`: the CLI path. */
async function cliLogin(m, page, email, shot) {
	const child = spawn("python3", ["-m", "vibetracks", "login"], { cwd: P("tmp"), env: envOf(m) });
	let out = "";
	let err = "";
	child.stdout.on("data", (b) => { out += b; });
	child.stderr.on("data", (b) => { err += b; });
	const exited = new Promise((r) => child.on("exit", r));
	const until = Date.now() + 30_000;
	while (!/open (\S+) and approve the code (\S+)/.test(out) && Date.now() < until) await sleep(200);
	const [, url, userCode] = /open (\S+) and approve the code (\S+)/.exec(out) || [];
	if (!url) throw new Error(`${m}: vt login printed no code:\n${out}\n${err}`);
	const done = await approve(page, url, email, shot);
	const exit = await Promise.race([exited, sleep(120_000).then(() => "timeout")]);
	return { exit, out, err, url, userCode, done };
}

function readJson(path) {
	try { return JSON.parse(readFileSync(path, "utf8")); } catch { return null; }
}

function modeOf(path) { return statSync(path).mode & 0o777; }

function walk(root) {
	const out = [];
	if (!existsSync(root)) return out;
	for (const entry of readdirSync(root, { withFileTypes: true })) {
		const path = join(root, entry.name);
		if (entry.isDirectory()) out.push(...walk(path)); else out.push(path);
	}
	return out;
}

async function s3Probe(creds, method, key, query = "") {
	const client = new AwsClient({ accessKeyId: creds.AccessKeyId, secretAccessKey: creds.SecretAccessKey, sessionToken: creds.SessionToken, service: "s3", region: "auto", retries: 0 });
	const url = query ? `http://${GATE}/${BUCKET}?${query}` : `http://${GATE}/${BUCKET}/${key.split("/").map(encodeURIComponent).join("/")}`;
	const answer = await client.fetch(url, { method, body: method === "PUT" ? "planted" : undefined });
	return answer.status;
}

function credentialsOf(m) {
	const done = vt(m, ["sync", "credentials"]);
	if (done.code !== 0) throw new Error(`${m}: vt sync credentials exited ${done.code}: ${done.err}`);
	return JSON.parse(done.out);
}

// ------------------------------------------------------------------------------------------------ the journey

async function run() {
	need();
	const k = keys();
	setUpMachines();
	const browser = await browserKit();
	const VIEW = { width: 1280, height: 800 };
	const personA = await browser.newContext({ viewport: VIEW });
	const pageA = await personA.newPage();
	// WHY person B's browser is recorded for step 3 alone: that video is the review's hero (the page's Sign in, the
	// approval, Synced), so it starts at the page and ends at Synced; the rest of B's steps run in a context that
	// carries the same sign-in and records nothing
	let hero = null;
	let personB = null;
	let pageB = null;
	const roots = {};
	try {
		// 0. signed out: nothing
		const anon = await browser.newContext();
		const anonPage = await anon.newPage();
		await anonPage.goto(`${SITE}/`);
		await anonPage.waitForSelector('[data-testid="vt-signin-email"]', { timeout: 30_000 });
		await anonPage.screenshot({ path: P("shots", "00-signed-out.png") });
		const anonText = await anonPage.textContent("body");
		check("signed out, the page shows the sign-in card and no track", !PEOPLE.A.tracks.concat(PEOPLE.B.tracks).some((t) => anonText.includes(t)));
		for (const [method, path] of [["GET", "/api/me"], ["GET", `/me/home/${MACHINES.A1.id}/me/bundle.json`], ["POST", "/api/sync/credentials"]]) {
			const answer = await fetch(`${SITE}${path}`, { method });
			check(`signed out, ${method} ${path} is ${answer.status}`, answer.status === 401);
		}
		// a stranger (not on the sign-up list) gets no account, so no storage
		await anonPage.fill('[data-testid="vt-signin-email"]', "stranger@example.com");
		await anonPage.click('[data-testid="vt-signin-send"]');
		await anonPage.waitForSelector('[data-testid="vt-signin-code-step"]:not([hidden])');
		await anonPage.fill('[data-testid="vt-signin-code"]', await code("stranger@example.com"));
		await anonPage.click('[data-testid="vt-signin-verify"]');
		await anonPage.waitForSelector('[data-testid="vt-signin-error"]:not([hidden])', { timeout: 15_000 });
		const refusal = await anonPage.textContent('[data-testid="vt-signin-error"]');
		const strangerSession = await anonPage.evaluate(async () => (await fetch("/api/auth/get-session")).json());
		await anonPage.screenshot({ path: P("shots", "00b-stranger-refused.png") });
		check("a stranger not on the sign-up list gets no account (and so no storage)", /invite-only/.test(refusal || "") && !strangerSession, refusal);
		await anon.close();

		// 1. A1 is the writer: its first pass computes and exports, signed out (sync waits for a sign-in)
		const tick = mustVt("A1", ["tick", "--json"]);
		check("A1 before sign-in: the tick exports, and sync says sign in", existsSync(join(homeOf("A1"), "vt", "home", "exports", "me", "bundle.json")) && /signed_out/.test(tick.out), tick.out.slice(-300));
		mustVt("B1", ["tick", "--json"]);

		// 2. person A signs A1 in from the command line
		const a1 = await cliLogin("A1", pageA, PEOPLE.A.email, "01-device-approve.png");
		const account = readJson(join(homeOf("A1"), ".vibetracks", "account.json"));
		check("A1: vt login exits 0 once the code is approved in the browser", a1.exit === 0, `${a1.out.split("\n")[0]} · ${a1.done}`);
		check("A1: the session token is kept in account.json, mode 0600, and printed nowhere", account && modeOf(join(homeOf("A1"), ".vibetracks", "account.json")) === 0o600 && !a1.out.includes(account.token) && !a1.err.includes(account.token));
		roots.A = `users/${account.user.id}/`;

		// 3. person B signs B1 in from the Vibe Tracks page's Sign in button (vt serve on B1)
		start("b1-serve", ["python3", "-m", "vibetracks.views", "serve", "--port", "4905"], P("tmp"), envOf("B1"));
		await ready(`${B1_PAGE}/health`);
		hero = await browser.newContext({ viewport: VIEW, recordVideo: { dir: P("video"), size: VIEW } });
		pageB = await hero.newPage();
		const BEAT = 1200;
		await pageB.goto(`${B1_PAGE}/`);
		await pageB.waitForSelector('[data-testid="vt-home-account"]', { timeout: 30_000 });
		await sleep(BEAT);
		await pageB.click('[data-testid="vt-home-account"]');
		await pageB.waitForSelector('[data-testid="vt-sync-line"]', { timeout: 30_000 });
		await pageB.waitForSelector('[data-testid="vt-sync-signin"]', { timeout: 30_000 });
		check("B1's page before sign-in: the status line says Sign in to sync", /Sign in to sync/.test(await pageB.textContent('[data-testid="vt-sync-line"]')));
		await sleep(BEAT);
		await pageB.screenshot({ path: P("shots", "02-page-sign-in-to-sync.png") });
		await pageB.click('[data-testid="vt-sync-signin"]');
		await pageB.waitForSelector('[data-testid="vt-sync-approve"]', { timeout: 30_000 });
		await sleep(BEAT * 1.5);
		await pageB.screenshot({ path: P("shots", "03-page-approve-link.png") });
		const link = await pageB.getAttribute('[data-testid="vt-sync-approve"]', "href");
		check("B1's page: Sign in shows the approve link (a code, never a key)", /\/device\?user_code=/.test(link || ""), link);
		await approve(pageB, link, PEOPLE.B.email, "04-device-approve-b.png", BEAT);
		const b1Account = await (async () => {
			const until = Date.now() + 60_000;
			while (Date.now() < until) {
				const a = readJson(join(homeOf("B1"), ".vibetracks", "account.json"));
				if (a) return a;
				await sleep(500);
			}
			return null;
		})();
		check("B1: the page's sign-in thread stored its own account.json, mode 0600", b1Account && modeOf(join(homeOf("B1"), ".vibetracks", "account.json")) === 0o600);
		roots.B = `users/${b1Account.user.id}/`;
		await pageB.goto(`${B1_PAGE}/`);
		await pageB.click('[data-testid="vt-home-account"]');
		const synced = await (async () => {
			const until = Date.now() + 90_000;
			while (Date.now() < until) {
				const text = (await pageB.textContent('[data-testid="vt-sync-line"]').catch(() => "")) || "";
				if (/Synced/.test(text)) return text;
				await sleep(1500);
				if (!(await pageB.$('[data-testid="vt-sync-line"]'))) await pageB.click('[data-testid="vt-home-account"]').catch(() => {});
			}
			return null;
		})();
		await sleep(BEAT * 2);
		await pageB.screenshot({ path: P("shots", "05-page-synced.png") });
		check("B1's page after approval: the status line says Synced", !!synced, synced || "never");
		stop("b1-serve");
		// the hero ends at Synced: close its context (that writes the video), then carry B's sign-in on unrecorded
		const heroVideo = pageB.video();
		const signedIn = await hero.storageState();
		await hero.close();
		hero = null;
		if (heroVideo) renameSync(await heroVideo.path(), P("video", "hero-sign-in-from-the-page.webm"));
		personB = await browser.newContext({ viewport: VIEW, storageState: signedIn });
		pageB = await personB.newPage();

		// 4. person A signs A2 in (already signed in in the browser: straight to Approve), the way the installer leaves a
		// new machine: its vt service already running, so the service and the sign-in race for the first pass, and no
		// rclone yet, so folder-sync's first command installs it
		start("a2-service", ["python3", "-m", "vibetracks", "service", "run"], P("tmp"), envOf("A2"));
		const a2 = await cliLogin("A2", pageA, PEOPLE.A.email);
		check("A2: vt login exits 0", a2.exit === 0, a2.out.split("\n").slice(-2).join(" · "));
		const pinnedIn = (text, name) => (new RegExp(`\\[spaces\\.${name}\\][^\\[]*writer = "([^"]+)"`).exec(text) || [])[1];
		const a2Config = await (async () => {
			// whichever process got the first pass joins: wait for it
			const until = Date.now() + 180_000;
			let text = "";
			while (Date.now() < until) {
				text = readFileSync(join(homeOf("A2"), ".vibetracks", "config.toml"), "utf8");
				if (pinnedIn(text, "home") && pinnedIn(text, "work")) break;
				await sleep(1000);
			}
			return text;
		})();
		const pinned = (name) => pinnedIn(a2Config, name);
		check("A2's first sign-in joined A's spaces (home and work) and follows A1, with nothing typed, its service running",
			pinned("home") === MACHINES.A1.id && pinned("work") === MACHINES.A1.id && !existsSync(join(homeOf("A2"), "vt", "home", "space.yaml")),
			{ home: pinned("home"), work: pinned("work") });
		check("A2: folder-sync installed the pinned rclone itself (its first command on a fresh machine)",
			existsSync(join(homeOf("A2"), ".folder-sync", "bin", "rclone")) && !readdirSync(join(homeOf("A2"), ".folder-sync", "bin")).some((n) => n.endsWith(".download")),
			readdirSync(join(homeOf("A2"), ".folder-sync", "bin")));
		stop("a2-service");
		await sleep(1500);

		// 5. converge: A1 -> A2 (notes, the export), then A2 -> A1 (a memory written on A2)
		mustVt("A1", ["sync", "now"]);
		mustVt("A2", ["sync", "now"]);
		const a2Copy = join(homeOf("A2"), "vt", "home", "hosts", MACHINES.A1.id);
		check("A1 -> A2: A2 holds A1's note and its export, read-only copies", existsSync(join(a2Copy, "tracks", "side-project.md")) && existsSync(join(a2Copy, "exports", "me", "bundle.json")));
		mustVt("A2", ["remember", "side-project", "decision", "Learned on the Mac (A2): sync is built in"]);
		mustVt("A2", ["tick"]);
		mustVt("A2", ["sync", "now"]);
		mustVt("A1", ["sync", "now"]);
		mustVt("A1", ["tick"]);
		const brief = mustVt("A1", ["brief", "side-project", "--full"]);
		check("A2 -> A1: the memory written on A2 is in A1's brief", brief.out.includes("Learned on the Mac (A2)"), brief.out.split("\n").find((l) => l.includes("Learned")) || "");
		mustVt("A1", ["sync", "now"]); // the export with the memory goes up too

		// 6. B never sees A, and A never sees B
		const store = P("s3", BUCKET);
		const under = (root) => readdirSync(join(store, root, "home", "hosts")).sort();
		check("the store: A's root holds exactly A's two machines", JSON.stringify(under(roots.A)) === JSON.stringify([MACHINES.A1.id, MACHINES.A2.id].sort()), under(roots.A));
		check("the store: B's root holds exactly B's machine", JSON.stringify(under(roots.B)) === JSON.stringify([MACHINES.B1.id]), under(roots.B));
		check("the store: nothing outside the two roots", readdirSync(join(store, "users")).sort().join() === [roots.A, roots.B].map((r) => r.split("/")[1]).sort().join() && readdirSync(store).join() === "users", readdirSync(store));
		const peers = (m) => (existsSync(join(homeOf(m), "vt", "home", "hosts")) ? readdirSync(join(homeOf(m), "vt", "home", "hosts")) : []);
		check("the folders: B1 holds no copy of anyone", peers("B1").length === 0, peers("B1"));
		check("the folders: A1 and A2 hold only each other", JSON.stringify(peers("A1")) === JSON.stringify([MACHINES.A2.id]) && JSON.stringify(peers("A2")) === JSON.stringify([MACHINES.A1.id]), { A1: peers("A1"), A2: peers("A2") });
		const credB = credentialsOf("B1");
		const credA = credentialsOf("A1");
		check("each machine's keys name its person's root", credA.Prefix === roots.A && credB.Prefix === roots.B && !credA.User && !credB.User, { A: credA.Prefix, B: credB.Prefix });
		const probes = [
			["B reads A1's manifest", credB, "GET", `${roots.A}home/hosts/${MACHINES.A1.id}/manifest.json`, "", 403],
			["B reads A's export", credB, "GET", `${roots.A}home/hosts/${MACHINES.A1.id}/exports/me/bundle.json`, "", 403],
			["B lists A's root", credB, "GET", "", `list-type=2&prefix=${encodeURIComponent(roots.A)}`, 403],
			["B lists every person", credB, "GET", "", "list-type=2&prefix=users%2F", 403],
			["B writes into A's root", credB, "PUT", `${roots.A}home/hosts/${MACHINES.A1.id}/planted.md`, "", 403],
			["A reads B1's manifest", credA, "GET", `${roots.B}home/hosts/${MACHINES.B1.id}/manifest.json`, "", 403],
			["A reads its own manifest (the control)", credA, "GET", `${roots.A}home/hosts/${MACHINES.A1.id}/manifest.json`, "", 200],
			["B reads its own manifest (the control)", credB, "GET", `${roots.B}home/hosts/${MACHINES.B1.id}/manifest.json`, "", 200],
		];
		for (const [what, creds, method, key, query, want] of probes) {
			const got = await s3Probe(creds, method, key, query);
			check(`direct probe: ${what} -> ${got}`, got === want, `want ${want}`);
		}
		const gateLog = readFileSync(P("gate.jsonl"), "utf8").trim().split("\n").map((l) => JSON.parse(l));
		const synced0 = gateLog.filter((e) => e.temporary && e.allowed);
		const outside = synced0.filter((e) => [e.object, e.list_prefix, (e.copy_from || "").replace(`${BUCKET}/`, "")].some((key) => key && !key.startsWith(e.prefixes?.[0] ?? "\u0000")));
		check("the R2 stand-in: every request it let through stayed inside its own credential's root", synced0.length > 50 && outside.length === 0, `${synced0.length} allowed, ${outside.length} outside`);
		// (the only other entries are this script's own unsigned readiness probes, which the stand-in refuses)
		check("the R2 stand-in: everything it let through used a short-lived key, never the parent key", gateLog.filter((e) => e.allowed).every((e) => e.temporary), gateLog.filter((e) => e.allowed && !e.temporary).length);

		// 7. online: each person's page shows only that person's tracks
		for (const [who, page, ctx] of [["A", pageA, personA], ["B", pageB, personB]]) {
			await page.goto(`${SITE}/`);
			await page.waitForFunction((titles) => titles.some((t) => document.body.innerText.includes(t)), PEOPLE[who].tracks, { timeout: 60_000 }).catch(() => {});
			const text = await page.textContent("body");
			const other = who === "A" ? "B" : "A";
			await page.screenshot({ path: P("shots", `06-online-${who}.png`) });
			check(`online: ${who}'s page shows ${who}'s tracks`, PEOPLE[who].tracks.some((t) => text.includes(t)), PEOPLE[who].tracks.filter((t) => text.includes(t)));
			check(`online: ${who}'s page shows none of ${other}'s`, !PEOPLE[other].tracks.some((t) => text.includes(t)));
			const otherHost = who === "A" ? MACHINES.B1.id : MACHINES.A1.id;
			const crossed = await page.evaluate(async (host) => (await fetch(`/me/home/${host}/me/bundle.json`)).status, otherHost);
			check(`online: ${who}'s session asking for the other person's export by its address gets ${crossed}`, crossed === 404);
			const me = await page.evaluate(async () => (await fetch("/api/me")).json());
			check(`online: ${who}'s /api/me lists only ${who}'s machines`, me.shares.every((s) => (who === "A" ? [MACHINES.A1.id, MACHINES.A2.id] : [MACHINES.B1.id]).includes(s.host)), me.shares.map((s) => s.host));
			void ctx;
		}
		// 8. no key ever reached a person: no parent secret on any machine; secrets only in 0600 files
		for (const m of Object.keys(MACHINES)) {
			const files = walk(homeOf(m));
			const leaked = files.filter((f) => readFileSync(f).includes(k.parentSecret));
			check(`${m}: the R2 parent secret is nowhere in its HOME`, leaked.length === 0, leaked);
			const session = join(homeOf(m), ".folder-sync", "session.json");
			check(`${m}: the short-lived keys sit only in ~/.folder-sync/session.json, mode 0600`, existsSync(session) && modeOf(session) === 0o600);
		}

		// 9. revoke A2 on the account page: it stops within one refresh, A1 keeps going
		await pageA.goto(`${SITE}/`);
		await pageA.waitForSelector('[data-testid="vt-acct-devices-open"]', { timeout: 30_000 });
		await pageA.click('[data-testid="vt-acct-devices-open"]');
		await pageA.waitForSelector('[data-testid="vt-acct-device"]');
		await pageA.screenshot({ path: P("shots", "07-devices.png") });
		const row = await pageA.$(`[data-testid="vt-acct-device"]:has-text("a-mac")`);
		check("the Devices dialog names each machine (vt on a-mac, vt on a-laptop)", !!row && !!(await pageA.$(`[data-testid="vt-acct-device"]:has-text("a-laptop")`)));
		await row.$eval('[data-testid="vt-acct-revoke"]', (b) => b.click());
		await pageA.waitForFunction(() => ![...document.querySelectorAll('[data-testid="vt-acct-device"]')].some((d) => d.textContent.includes("a-mac")), null, { timeout: 15_000 });
		await pageA.screenshot({ path: P("shots", "08-devices-after-revoke.png") });
		const revokedAt = Date.now();
		let stoppedAfter = null;
		let lastText = "";
		while (Date.now() - revokedAt < (TTL_S + 30) * 1000) {
			const pass = vt("A2", ["sync", "now", "--json"]);
			const doc = readJson(join(homeOf("A2"), ".vibetracks", "sync.json"));
			lastText = doc?.text || pass.out;
			if (doc?.state === "signed_out") { stoppedAfter = (Date.now() - revokedAt) / 1000; break; }
			await sleep(3000);
		}
		check(`revocation: A2 stops syncing within one refresh (TTL ${TTL_S} s)`, stoppedAfter !== null && stoppedAfter <= TTL_S + 5, `stopped after ${stoppedAfter} s · ${lastText}`);
		check("revocation: A2's cached keys are gone", !existsSync(join(homeOf("A2"), ".folder-sync", "session.json")));
		const a1After = vt("A1", ["sync", "now"]);
		check("revocation: A1 keeps syncing", a1After.code === 0, a1After.out.trim());
	} finally {
		if (hero) await hero.close(); // a run that failed inside step 3 still writes what the video caught
		if (personB) await personB.close();
		await personA.close();
		await browser.close();
		stop("b1-serve");
		stop("a2-service");
	}

	// 10. the mutation: a Worker that mints without the prefix scope lets B's keys read A's files
	const mutant = P("mutant-worker");
	rmSync(mutant, { recursive: true, force: true });
	cpSync(join(WORKER, "src"), join(mutant, "src"), { recursive: true });
	const credsPath = join(mutant, "src", "creds.ts");
	const marker = "paths: { prefixPaths: [root], objectPaths: [] as string[] },";
	const original = readFileSync(credsPath, "utf8");
	check("mutation: the prefix-scope marker is in creds.ts", original.includes(marker));
	writeFileSync(credsPath, original.replace(marker, "// MUTANT: no paths, the whole bucket"));
	const toml = readFileSync(join(WORKER, "wrangler.toml"), "utf8").replace('directory = "./public"', `directory = "${join(WORKER, "public")}"`);
	writeFileSync(join(mutant, "wrangler.toml"), toml);
	mkdirSync(join(mutant, "migrations"), { recursive: true });
	cpSync(join(WORKER, "migrations"), join(mutant, "migrations"), { recursive: true });
	symlinkSync(join(WORKER, "node_modules"), join(mutant, "node_modules"));
	stop("site");
	await sleep(1500);
	rmSync(join(homeOf("B1"), ".folder-sync", "session.json"), { force: true });
	start("site", workerArgs(k, join(mutant, "wrangler.toml")), mutant, { WRANGLER_SEND_METRICS: "false", FORCE_COLOR: "0", CI: "1" });
	await ready(`${SITE}/`);
	const mutantCreds = credentialsOf("B1");
	const leaked = await s3Probe(mutantCreds, "GET", `${roots.A}home/hosts/${MACHINES.A1.id}/manifest.json`);
	check(`mutation: with the prefix scope dropped, B's keys read A's manifest (${leaked}): the separation test goes red`, leaked === 200);
	stop("site");
	await sleep(1500);
	start("site", workerArgs(k), WORKER, { WRANGLER_SEND_METRICS: "false", FORCE_COLOR: "0", CI: "1" });
	await ready(`${SITE}/`);
	const restored = await s3Probe(credentialsOf("B1"), "GET", `${roots.A}home/hosts/${MACHINES.A1.id}/manifest.json`);
	check(`mutation undone: B's keys are refused again (${restored})`, restored === 403);

	const failed = checks.filter((c) => !c.ok);
	writeFileSync(P("proof.json"), JSON.stringify({ when: new Date().toISOString(), roots, machines: MACHINES, checks, passed: checks.length - failed.length, failed: failed.length }, null, 1));
	console.log(`\n${checks.length - failed.length}/${checks.length} checks passed; proof.json, shots/ and video/ in ${DIR}`);
	return failed.length ? 1 : 0;
}

const verb = process.argv[2] || "all";
let code0 = 0;
try {
	if (verb === "up" || verb === "all") await up();
	if (verb === "run" || verb === "all") code0 = await run();
} catch (error) {
	console.error(error);
	code0 = 1;
} finally {
	if (verb === "down" || verb === "all") await down();
}
process.exit(code0);
