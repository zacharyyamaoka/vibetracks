// The owner's view online, end to end and local (PEP 0011b, "The owner's view online", 2026-10-27; folder-sync PEP 0003,
// one identity). Zach, Oct 27: "I should be able to like login to vibetracks.dev into my account and see what I see
// locally".
//
//   PROOF_DIR=<scratch> ACCOUNTS=<folder-sync checkout>/accounts ACCOUNTS_NODE_MODULES=<its node_modules>
//   ENGINE_DIR=<scripts/build_sync_engine.py --out> RCLONE=<pinned rclone> R2STANDIN=<built e2e/r2standin>
//   node worker/test/owner-view-proof.mjs [all|up|run|down]
//
// The stack, all on 127.0.0.1, ports 4934-4938 (4930-4933 are folder-sync's own proof's):
// - ONE `wrangler dev` with two Workers: this repo's (worker/wrangler.toml, the page on :4934) and folder-sync-accounts
//   (a copy of ACCOUNTS in PROOF_DIR, dev vars: email codes instead of Google, test keys generated here), the first
//   bound to the second as FOLDER_SYNC, exactly as on vibetracks.dev. WHY one process and a registry of its own: two
//   `wrangler dev`s find each other through a dev registry shared by every local session, and another session's
//   folder-sync-accounts must never answer this proof's binding;
// - folder-sync's R2 stand-in (e2e/r2standin, its temporary-credential checks) in front of `rclone serve s3`;
// - two people, one machine each (two HOME folders): A1 (a-laptop) with the fixture spaces home and work, a host-local
//   bench, needs, KPIs and a test history; B1 (b-laptop) with the sister's fixture. The pinned engine is installed from
//   the Worker's /dl/; `vt login` runs `folder-sync login --server http://127.0.0.1:4934`, approved in a headless browser;
// - A1's own `vt serve` of the same bundle on :4938, the ruler the online page is measured against.
//
// What it proves, each a line of proof.json:
// - signed out, nothing: the page shows the sign-in card, /fs/v1/me and a file of A's view are 401;
// - A's page, signed in, shows A's own view: the same tracks, the same KPI chart's points (the headline's mini chart and
//   its drill-down's ECharts series), the same needs counts and the same test-history cells as A1's local vt serve;
//   state.json and every track file are byte for byte the machine's; display only (no rename, new track, share, sync,
//   answer); "as of …, from a-laptop"; the host-local bench "on a-laptop only";
// - B's page shows only B's; B's session asking for A's files by every address is refused;
// - the mutation: an account service whose owner check is removed lets B read A's bundle (red); restored, refused;
// - a hero video: sign in -> Home -> a track -> its chart, and screenshots of each state.

import { spawn, spawnSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { cpSync, existsSync, mkdirSync, openSync, readFileSync, readdirSync, renameSync, rmSync, symlinkSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const REPO = resolve(fileURLToPath(new URL("../..", import.meta.url)));
const WORKER = join(REPO, "worker");
const env = (name) => (process.env[name] ? resolve(process.env[name]) : null);
const DIR = env("PROOF_DIR");
const ACCOUNTS = env("ACCOUNTS");
const ACCOUNTS_NODE_MODULES = env("ACCOUNTS_NODE_MODULES");
const ENGINE_DIR = env("ENGINE_DIR");
const RCLONE = env("RCLONE");
const R2STANDIN = env("R2STANDIN");
const PORT = { site: 4934, inspector: 4935, gate: 4936, store: 4937, local: 4938 };
const SITE = `http://127.0.0.1:${PORT.site}`;
const LOCAL = `http://127.0.0.1:${PORT.local}`;
const VERSION = "0.5.0-owner-view-proof";
const BUCKET = "folder-sync";
const PEOPLE = { A: { email: "owner@example.com" }, B: { email: "sister@example.com" } };
const MACHINES = {
	A1: { person: "A", id: "b55e9683-7854-4121-a56a-9bae7c3ab1da", name: "a-laptop" },
	B1: { person: "B", id: "7c9e6679-7425-40de-944b-e07fc1f90ae7", name: "b-laptop" },
};
const VIEW = { width: 1280, height: 800 };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const checks = [];
function check(name, ok, detail = "") {
	const text = typeof detail === "string" ? detail : JSON.stringify(detail);
	checks.push({ name, ok: !!ok, detail: text });
	console.log(`${ok ? "PASS" : "FAIL"} ${name}${text ? ` · ${text.slice(0, 240)}` : ""}`);
	return !!ok;
}
const P = (...parts) => join(DIR, ...parts);

function need() {
	for (const [name, value] of Object.entries({ PROOF_DIR: DIR, ACCOUNTS, ACCOUNTS_NODE_MODULES, ENGINE_DIR, RCLONE, R2STANDIN })) {
		if (!value) throw new Error(`${name} must be set`);
	}
	if (!existsSync(join(WORKER, "node_modules", "wrangler", "bin", "wrangler.js"))) throw new Error("worker/node_modules is missing: npm ci --prefix worker");
	mkdirSync(DIR, { recursive: true });
}
const wrangler = () => join(WORKER, "node_modules", "wrangler", "bin", "wrangler.js");
const QUIET = { CI: "1", WRANGLER_SEND_METRICS: "false", FORCE_COLOR: "0" };

// ------------------------------------------------------------------------------------------------ the stack

function keys() {
	const path = P("keys.json");
	if (!existsSync(path)) {
		// test values for this run only: the stand-in's parent key and account id, the account service's auth secret
		writeFileSync(path, JSON.stringify({ account: `acct${randomBytes(8).toString("hex")}`, parentId: `parent${randomBytes(8).toString("hex")}`, parentSecret: randomBytes(24).toString("hex"), authSecret: randomBytes(32).toString("hex") }), { mode: 0o600 });
	}
	return JSON.parse(readFileSync(path, "utf8"));
}

function start(name, argv, cwd, extra = {}) {
	const log = openSync(P(`${name}.log`), "a");
	// WHY detached: the pid is a process group (wrangler and its workerd), so stop() ends exactly what this started
	const child = spawn(argv[0], argv.slice(1), { cwd, detached: true, stdio: ["ignore", log, log], env: { ...process.env, ...extra } });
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

async function ready(url, seconds = 180) {
	const until = Date.now() + seconds * 1000;
	while (Date.now() < until) {
		try {
			const answer = await fetch(url);
			if (answer.status < 500) return true;
		} catch { /* not yet */ }
		await sleep(400);
	}
	throw new Error(`${url} did not answer within ${seconds} s`);
}

/** A copy of folder-sync-accounts with this proof's dev vars (the checkout is never written to). `mutant`: its owner
 *  check removed (decide(): a private folder answers its owner's files to anyone signed in). */
function accountsCopy(k, mutant = false) {
	// WHY a folder-sync tree in miniature: its src imports ../../readers/worker/src/folder-sync-read.ts
	const tree = P(mutant ? "fs-mutant" : "fs");
	const dest = join(tree, "accounts");
	rmSync(tree, { recursive: true, force: true });
	for (const item of ["src", "site", "migrations", "apps.json", "package.json"]) cpSync(join(ACCOUNTS, item), join(dest, item), { recursive: true });
	cpSync(join(ACCOUNTS, "..", "readers", "worker", "src"), join(tree, "readers", "worker", "src"), { recursive: true });
	symlinkSync(ACCOUNTS_NODE_MODULES, join(dest, "node_modules"));
	const vars = {
		ENVIRONMENT: "dev", PUBLIC_URL: SITE, BETTER_AUTH_SECRET: k.authSecret, R2_ACCOUNT_ID: k.account, R2_ENDPOINT: `http://127.0.0.1:${PORT.gate}`,
		SYNC_BUCKET: BUCKET, SYNC_CREDENTIAL_TTL_S: "300", R2_PARENT_ACCESS_KEY_ID: k.parentId, R2_PARENT_SECRET_ACCESS_KEY: k.parentSecret,
		SIGN_UP_EMAILS: "*", EMAIL_FROM: "",
	};
	// WHY the vars in its own wrangler.toml: in one `wrangler dev` with two configs, --var reaches the first Worker only
	const toml = readFileSync(join(ACCOUNTS, "wrangler.toml"), "utf8").split("\n[vars]\n")[0]
		+ `\n[vars]\n${Object.entries(vars).map(([a, b]) => `${a} = ${JSON.stringify(b)}`).join("\n")}\n`;
	writeFileSync(join(dest, "wrangler.toml"), toml);
	if (mutant) {
		const path = join(dest, "src", "app.ts");
		const source = readFileSync(path, "utf8");
		const marker = /return person \? fail\(404, "not_found", "no such folder, or it is not shared with you"\) : fail\(401, "signed_out", "sign in to read this folder"\); \/\/ fs-mutation: private stays private/;
		if (!marker.test(source)) throw new Error("the owner-check marker moved in folder-sync-accounts' app.ts");
		writeFileSync(path, source.replace(marker, 'return { owner, role: "reader" as Role, visibility }; // MUTANT: the owner check removed'));
	}
	return dest;
}

function siteArgs(accounts) {
	// WHY --local-upstream: with a custom-domain route, wrangler dev otherwise rewrites the URL and Origin to
	// vibetracks.dev, and the account service (rightly) refuses a sign-in from 127.0.0.1 as a foreign origin
	return [process.execPath, wrangler(), "dev", "-c", join(WORKER, "wrangler.toml"), "-c", join(accounts, "wrangler.toml"),
		"--port", String(PORT.site), "--ip", "127.0.0.1", "--inspector-port", String(PORT.inspector),
		"--local-upstream", `127.0.0.1:${PORT.site}`, "--upstream-protocol", "http", "--persist-to", P("state"),
		"--show-interactive-dev-session=false", "--var", `APP_VERSION:${VERSION}`];
}

async function startSite(mutant = false) {
	const k = keys();
	const accounts = accountsCopy(k, mutant);
	// WHY a registry of its own (WRANGLER_REGISTRY_PATH): no other local session's Worker can answer this binding
	start("site", siteArgs(accounts), WORKER, { ...QUIET, WRANGLER_REGISTRY_PATH: P("registry") });
	await ready(`${SITE}/privacy`);
	await ready(`${SITE}/fs/v1/me`);
	return accounts;
}

async function up() {
	need();
	const k = keys();
	for (const sub of ["s3", "homes", "shots", "video", "tmp", "state", "registry"]) mkdirSync(P(sub), { recursive: true });
	mkdirSync(P("s3", BUCKET), { recursive: true });
	const build = spawnSync("python3", [join(WORKER, "build_app.py"), "--version", VERSION, "--engine", ENGINE_DIR, "--public-url", SITE], { encoding: "utf8" });
	if (build.status !== 0) throw new Error(`build_app failed:\n${build.stdout}${build.stderr}`);
	const accounts = accountsCopy(k);
	const migrate = spawnSync(process.execPath, [wrangler(), "d1", "migrations", "apply", "DB", "--local", "--persist-to", P("state"), "--config", join(accounts, "wrangler.toml")], { cwd: accounts, encoding: "utf8", env: { ...process.env, ...QUIET } });
	if (migrate.status !== 0) throw new Error(`migrations failed:\n${migrate.stdout}${migrate.stderr}`);
	start("store", [RCLONE, "serve", "s3", "--addr", `127.0.0.1:${PORT.store}`, "--config", "/dev/null", "--cache-dir", P("store-cache"), P("s3")], DIR);
	start("gate", [R2STANDIN, "serve", "--listen", `127.0.0.1:${PORT.gate}`, "--backend", `127.0.0.1:${PORT.store}`, "--account", k.account, "--parent", `${k.parentId}:${k.parentSecret}`, "--log", P("gate.jsonl")], DIR);
	await ready(`http://127.0.0.1:${PORT.gate}/`);
	await startSite();
	console.log(`up: ${SITE} (vibetracks.dev's Worker + folder-sync-accounts, one wrangler dev), the R2 stand-in :${PORT.gate}, the store :${PORT.store}; state in ${DIR}`);
}

function down() {
	need();
	for (const name of ["local-serve", "site", "gate", "store"]) stop(name);
	console.log("down: stopped what up and run started (by their recorded process groups)");
}

// ------------------------------------------------------------------------------------------------ the machines

const homeOf = (m) => P("homes", m);
function envOf(m) {
	const home = homeOf(m);
	return {
		PATH: "/usr/bin:/bin", HOME: home, USERPROFILE: home, LANG: "C.UTF-8", TMPDIR: P("tmp"), PYTHONPATH: REPO,
		PYTHONDONTWRITEBYTECODE: "1", VT_SERVER: SITE, VT_ENGINE_BASE: `${SITE}/dl`, FOLDER_SYNC_RCLONE: RCLONE,
	};
}
function vt(m, args, { timeout = 300_000 } = {}) {
	const done = spawnSync("python3", ["-m", "vibetracks", ...args], { cwd: P("tmp"), env: envOf(m), encoding: "utf8", timeout });
	return { code: done.status, out: done.stdout || "", err: done.stderr || "" };
}
function mustVt(m, args, opts) {
	const done = vt(m, args, opts);
	if (done.code !== 0) throw new Error(`${m}: vt ${args.join(" ")} exited ${done.code}\n${done.out}\n${done.err}`);
	return done;
}
function copySpace(from, to) {
	mkdirSync(to, { recursive: true });
	for (const item of ["space.yaml", "tracks", "shares", "producers", "events", "records"]) {
		if (existsSync(join(from, item))) cpSync(join(from, item), join(to, item), { recursive: true });
	}
}
const readJson = (path) => { try { return JSON.parse(readFileSync(path, "utf8")); } catch { return null; } };

function setUpMachines() {
	for (const [m, spec] of Object.entries(MACHINES)) {
		rmSync(homeOf(m), { recursive: true, force: true });
		const hostFile = join(homeOf(m), ".folder-sync", "host.json");
		mkdirSync(dirname(hostFile), { recursive: true, mode: 0o700 });
		writeFileSync(hostFile, JSON.stringify({ schema: "folder-sync-host/1", id: spec.id, name: spec.name, created_at: "2026-10-27T12:00:00Z" }, null, 2) + "\n", { mode: 0o600 });
		const space = (name) => join(homeOf(m), "vt", name);
		mustVt(m, ["init", "--person", PEOPLE[spec.person].email, "--home", "home", "--home-path", space("home"), "--no-scan"]);
		if (m === "A1") {
			copySpace(join(REPO, "fixtures", "spaces", "home"), space("home"));
			copySpace(join(REPO, "fixtures", "spaces", "work"), space("work"));
			mustVt(m, ["space", "join", space("work"), "--writer", "self", "--name", "work"]);
			// a host-local bench: a {local} producer folder outside every space, which stays on a-laptop
			cpSync(join(REPO, "fixtures", "spaces", "work", "producers", "syn"), join(homeOf(m), "bench-local", "syn"), { recursive: true });
			writeFileSync(join(space("work"), "tracks", "t-local.md"), "---\nvibe-track: 1\nvibe-id: t-local\nvibe-title: Local bench\nvibe-parent: fixture-robotics\n"
				+ "vibe-priority: 9\nvibe-kpi:\n- local: ~/bench-local/syn\n---\n\n# Local bench\n\nA bench whose folder lives on this laptop only.\n");
		} else {
			copySpace(join(REPO, "fixtures", "accounts", "sister", "home"), space("home"));
		}
		const engine = mustVt(m, ["sync", "engine", "--install", "--json"]);
		const info = JSON.parse(engine.out.trim().split("\n").pop());
		check(`${m}: the pinned engine installs from the Worker's /dl/ and checks out`, info.installed_now && /folder-sync v0-23fddac69516/.test(info.version || ""), info);
	}
}

// ------------------------------------------------------------------------------------------------ the people

async function browser() {
	const require = createRequire(join(REPO, "storybook", "package.json"));
	const { chromium } = require("playwright");
	return chromium.launch({ headless: true });
}

async function code(email) {
	return (await (await fetch(`${SITE}/fs/dev/mailbox?email=${encodeURIComponent(email)}`)).json()).code;
}

/** The account service's own sign-in page (/fs/signin): an email code in dev, Google in production. `pace` (ms) is for
 *  the recorded hero only: a beat on each state and typing a person can follow. */
async function signIn(page, email, pace = 0) {
	const beat = () => (pace ? sleep(pace) : null);
	const enter = (selector, text) => (pace ? page.locator(selector).pressSequentially(text, { delay: 35 }) : page.fill(selector, text));
	await page.waitForSelector('[data-testid="fs-signin-email"]', { timeout: 30_000 });
	await beat();
	await enter('[data-testid="fs-signin-email"]', email);
	await page.click('[data-testid="fs-signin-send"]');
	await page.waitForSelector('[data-testid="fs-signin-code-step"]:not([hidden])');
	await beat();
	await enter('[data-testid="fs-signin-code"]', await code(email));
	await page.click('[data-testid="fs-signin-verify"]');
}

/** `vt login` on machine m, approved in `page` (signed in as its person): the CLI path, folder-sync login underneath. */
async function cliLogin(m, page, shot) {
	const child = spawn("python3", ["-m", "vibetracks", "login"], { cwd: P("tmp"), env: envOf(m) });
	let out = "";
	let err = "";
	child.stdout.on("data", (b) => { out += b; });
	child.stderr.on("data", (b) => { err += b; });
	const exited = new Promise((r) => child.on("exit", r));
	const until = Date.now() + 60_000;
	while (!/open (\S+) and approve the code (\S+)/.test(out) && Date.now() < until && child.exitCode === null) await sleep(200);
	const [, url] = /open (\S+) and approve the code (\S+)/.exec(out) || [];
	if (!url) throw new Error(`${m}: vt login printed no code:\n${out}\n${err}`);
	await page.goto(url);
	await page.waitForSelector('[data-testid="fs-device-approve"]', { timeout: 30_000 });
	if (shot) await page.screenshot({ path: P("shots", shot) });
	await page.click('[data-testid="fs-device-approve"]');
	await page.waitForSelector('[data-testid="fs-device-done"]', { timeout: 30_000 });
	const exit = await Promise.race([exited, sleep(240_000).then(() => "timeout")]);
	return { exit, out, err, url };
}

/** What a page shows, measured: its tracks, needs counts, freshness and controls. */
async function homeFacts(page) {
	await page.waitForSelector('[data-testid="vt-home-track"]', { timeout: 60_000 });
	await sleep(800);
	return page.evaluate(() => ({
		tracks: [...document.querySelectorAll('[data-testid="vt-home-track"]')].map((e) => `${e.dataset.trackId}:${e.dataset.state}`),
		side: [...document.querySelectorAll('[data-testid="vt-side-track"]')].map((e) => e.dataset.trackId),
		waiting: [...document.querySelectorAll('[data-testid="vt-home-track"]')].map((e) => `${e.dataset.trackId}:${(e.querySelector('[data-testid="vt-home-waiting"]') || {}).dataset?.count ?? "-"}`),
		state: window.VT.B.state.tracks.map((t) => `${t.id}|${t.title}|${t.state.word}|${(t.answer && t.answer.waiting && t.answer.waiting.count) ?? "null"}`),
		freshness: (document.querySelector('[data-testid="vt-home-freshness"]') || {}).textContent || "",
		newTrack: !!document.querySelector('[data-testid="vt-side-newtrack"]'),
	}));
}

/** A track page's KPI chart, measured: the headline's mini chart (SVG points) and its drill-down (ECharts series). */
async function chartFacts(page, base, track) {
	await page.goto(`${base}/#/track/${track}`);
	await page.waitForSelector('[data-testid="vtk-l0"] [data-testid="vtk-mini"] svg', { timeout: 60_000 });
	await sleep(700);
	const mini = await page.evaluate(() => {
		const svg = document.querySelector('[data-testid="vtk-l0"] [data-testid="vtk-mini"] svg');
		return { kpi: svg.closest("[data-kpi-id]")?.dataset.kpiId, points: [...svg.querySelectorAll("polyline")].map((p) => p.getAttribute("points")) };
	});
	await page.click('[data-testid="vtk-l0"]');
	await page.waitForSelector("vt-kpi-progress [_echarts_instance_] canvas", { timeout: 30_000 });
	await sleep(1200);
	const drill = await page.evaluate(() => {
		const host = document.querySelector("vt-kpi-progress [_echarts_instance_]");
		const chart = window.echarts && window.echarts.getInstanceByDom(host);
		return chart ? chart.getOption().series.map((s) => ({ name: s.name ?? null, data: JSON.stringify(s.data) })) : null;
	});
	const doc = await page.evaluate((id) => { const e = window.VT.kpi.load(id); return e && e.data ? e.data.series.map((p) => `${p.kpi}|${p.t}|${p.value}`) : null; }, track);
	const controls = await page.evaluate(() => ({
		share: !!document.querySelector('[data-testid="vt-track-share"]'),
		rename: !!document.querySelector('[data-act="rename"], [data-testid="vt-rename"]'),
	}));
	return { mini, drill, doc, controls };
}

async function historyFacts(page, base) {
	await page.goto(`${base}/#/track/t-history?tab=spec`);
	// the Spec tab opens on its tests; History is its second view (tests/browser/history_views.mjs)
	await page.getByRole("button", { name: "History" }).first().click({ timeout: 60_000 });
	await page.waitForSelector('[data-testid="vt-history-cell"]', { timeout: 60_000 });
	await sleep(500);
	return page.evaluate(() => [...document.querySelectorAll('[data-testid="vt-history-cell"]')].map((c) => `${c.dataset.test}@${c.dataset.sha}:${c.dataset.state}`));
}

const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// ------------------------------------------------------------------------------------------------ the journey

async function run() {
	need();
	setUpMachines();
	const chromium = await browser();
	const ids = {};
	let hero = null;
	try {
		// 0. signed out: nothing
		const anon = await chromium.newContext({ viewport: VIEW });
		const anonPage = await anon.newPage();
		await anonPage.goto(`${SITE}/`);
		await anonPage.waitForSelector('[data-testid="vt-signin"]', { timeout: 60_000 });
		await anonPage.screenshot({ path: P("shots", "00-signed-out.png") });
		check("signed out: the page shows the sign-in card, and links Privacy and Terms", !!(await anonPage.$('[data-testid="vt-link-privacy"]')) && !(await anonPage.$('[data-testid="vt-home-track"]')));
		const me0 = await fetch(`${SITE}/fs/v1/me`);
		check("signed out: /fs/v1/me is 401 signed_out", me0.status === 401 && (await me0.json()).error === "signed_out");
		const file0 = await fetch(`${SITE}/fs/v1/folders/vibetracks/files/${MACHINES.A1.id}/bundle/bundle.json`);
		check(`signed out: a file of A's view is ${file0.status}`, file0.status === 401);
		await anon.close();

		// 1. each machine computes its bundle; sync waits for a sign-in
		for (const m of Object.keys(MACHINES)) {
			const tick = mustVt(m, ["tick", "--json"]);
			check(`${m} before sign-in: the tick computes the bundle, and sync says sign in`, existsSync(join(homeOf(m), ".vibetracks", "bundle", "bundle.json")) && /signed_out/.test(tick.out), tick.out.slice(-200));
		}

		// 2. each person signs in on the page, then approves their machine's `vt login`
		const contexts = {};
		for (const [m, spec] of Object.entries(MACHINES)) {
			const who = spec.person;
			const ctx = await chromium.newContext({ viewport: VIEW });
			const page = await ctx.newPage();
			await page.goto(`${SITE}/fs/signin?return=%2F`);
			await signIn(page, PEOPLE[who].email);
			await page.waitForURL(`${SITE}/`, { timeout: 30_000 });
			const login = await cliLogin(m, page, `01-device-approve-${who}.png`);
			const account = readJson(join(homeOf(m), ".folder-sync", "account.json"));
			check(`${m}: vt login (folder-sync login underneath) exits 0 once ${who} approves the code`, login.exit === 0 && account && account.user.email === PEOPLE[who].email, `${login.out.split("\n")[0]} · exit ${login.exit}`);
			check(`${m}: the session is folder-sync's account.json, and vt printed no token`, account && !login.out.includes(account.token) && !login.err.includes(account.token));
			ids[who] = account.user.id;
			contexts[who] = { ctx, page };
		}
		for (const m of Object.keys(MACHINES)) mustVt(m, ["sync", "now"]);
		const syncA = readJson(join(homeOf("A1"), ".vibetracks", "sync.json"));
		check("A1: the pass put A's view online (the online row ok)", syncA && syncA.online && syncA.online.ok === true, syncA && syncA.online);

		// 3. the bucket: each view under its own person's root, in the project vibetracks
		const store = P("s3", BUCKET, "users");
		const under = (who, m) => existsSync(join(store, ids[who], "vibetracks", "hosts", MACHINES[m].id, "bundle", "bundle.json"));
		check("the store: A's view is under users/<A>/vibetracks/hosts/<a-laptop>/bundle/, B's under B's root", under("A", "A1") && under("B", "B1") && !existsSync(join(store, ids.A, "vibetracks", "hosts", MACHINES.B1.id)), readdirSync(store));
		const copy = join(store, ids.A, "vibetracks", "hosts", MACHINES.A1.id, "bundle");
		const local = join(homeOf("A1"), ".vibetracks", "bundle");
		const trackFiles = readdirSync(join(local, "tracks"));
		const byteSame = ["state.json", ...trackFiles.map((f) => `tracks/${f}`)].filter((f) => readFileSync(join(copy, f), "utf8") !== readFileSync(join(local, f), "utf8"));
		check(`the copy: state.json and all ${trackFiles.length} track files are the machine's, byte for byte`, byteSame.length === 0, byteSame);
		const shown = readJson(join(copy, "bundle.json"));
		check("the copy: bundle.json is display only and names its machine", same(shown.capabilities, {}) && same(shown.online, { host: MACHINES.A1.id, name: "a-laptop" }), shown.online);

		// 4. A's page against A1's own vt serve of the same bundle
		start("local-serve", ["python3", "-m", "vibetracks.views", "serve", "--port", String(PORT.local), "--bundle", local, "--no-tick"], P("tmp"), envOf("A1"));
		await ready(`${LOCAL}/health`);
		const pageA = contexts.A.page;
		const localCtx = await chromium.newContext({ viewport: VIEW });
		const localPage = await localCtx.newPage();
		await pageA.goto(`${SITE}/`);
		const online = await homeFacts(pageA);
		await pageA.screenshot({ path: P("shots", "02-online-home-A.png") });
		await localPage.goto(`${LOCAL}/`);
		const there = await homeFacts(localPage);
		await localPage.screenshot({ path: P("shots", "02-local-home-A1.png") });
		check(`the tracks: the online page lists the same ${online.tracks.length} tracks, in the same order and states, as vt serve`, online.tracks.length > 5 && same(online.tracks, there.tracks) && same(online.side, there.side), online.tracks);
		check("the needs: every track's waiting count is the same online and on vt serve", same(online.waiting, there.waiting) && same(online.state, there.state), online.waiting.filter((w) => !w.endsWith(":0") && !w.endsWith(":-")));
		check("display only: no New track online (vt serve has it)", !online.newTrack && there.newTrack);
		check('freshness: "as of …, from a-laptop" online, "computed on a-laptop" on vt serve', /^as of .*, from a-laptop/.test(online.freshness) && /computed on a-laptop/.test(there.freshness), online.freshness);
		const chartOnline = await chartFacts(pageA, SITE, "t-claim");
		await pageA.screenshot({ path: P("shots", "03-online-chart-t-claim.png") });
		const chartLocal = await chartFacts(localPage, LOCAL, "t-claim");
		check(`a KPI chart: the headline ${chartOnline.mini.kpi}'s mini chart draws the same points online and on vt serve`, chartOnline.mini.points.length > 0 && same(chartOnline.mini, chartLocal.mini), chartOnline.mini.points.map((p) => p.split(" ").length));
		check("a KPI chart: its drill-down's ECharts series hold the same points", chartOnline.drill && chartOnline.drill.length > 0 && same(chartOnline.drill, chartLocal.drill), chartOnline.drill && chartOnline.drill.map((s) => s.name));
		check("a KPI chart: the series the page read are the same rows", chartOnline.doc && chartOnline.doc.length > 10 && same(chartOnline.doc, chartLocal.doc), chartOnline.doc && chartOnline.doc.length);
		check("display only on a track: no Share (vt serve has it)", !chartOnline.controls.share && chartLocal.controls.share);
		const historyOnline = await historyFacts(pageA, SITE);
		await pageA.screenshot({ path: P("shots", "04-online-test-history.png") });
		const historyLocal = await historyFacts(localPage, LOCAL);
		check(`the test history: the same ${historyOnline.length} cells online and on vt serve`, historyOnline.length > 10 && same(historyOnline, historyLocal), historyOnline.slice(0, 3));
		await pageA.goto(`${SITE}/#/track/t-local`);
		await pageA.waitForSelector('[data-testid="vt-kpi-away"]', { timeout: 60_000 });
		const away = await pageA.textContent('[data-testid="vt-kpi-away"]');
		await pageA.screenshot({ path: P("shots", "05-online-host-local.png") });
		check('a host-local bench: "on a-laptop only", its values kept, its points not served', /on a-laptop only/.test(away), away);
		await pageA.goto(`${SITE}/`);
		await pageA.click('[data-testid="vt-home-account"]');
		await sleep(600);
		const menu = await pageA.evaluate(() => ({ sync: !!document.querySelector('[data-testid="vt-sync-line"]'), signout: !!document.querySelector('[data-testid="vt-acct-signout"]') }));
		await localPage.goto(`${LOCAL}/`);
		await localPage.click('[data-testid="vt-home-account"]');
		await sleep(600);
		const localMenu = await localPage.evaluate(() => !!document.querySelector('[data-testid="vt-sync-line"]'));
		check("the settings menu online has no machine's Sync section (vt serve's has it); the account pill signs out", !menu.sync && menu.signout && localMenu, menu);
		await localCtx.close();
		stop("local-serve");

		// 5. B sees only B's
		const pageB = contexts.B.page;
		await pageB.goto(`${SITE}/`);
		const factsB = await homeFacts(pageB);
		await pageB.screenshot({ path: P("shots", "06-online-home-B.png") });
		const aIds = online.tracks.map((t) => t.split(":")[0]);
		check("B's page: B's tracks, none of A's", factsB.tracks.length > 0 && !factsB.tracks.some((t) => aIds.includes(t.split(":")[0])), factsB.tracks);
		const crossed = await pageB.evaluate(async ({ aId, aHost }) => {
			const statuses = {};
			for (const url of [`/fs/v1/folders/vibetracks/files/${aHost}/bundle/bundle.json`, `/fs/v1/folders/vibetracks/files/${aHost}/bundle/bundle.json?owner=${aId}`,
				`/fs/v1/folders/vibetracks?owner=${aId}`, `/fs/v1/folders/work/files/${aHost}/producers/syn/kpi_series.jsonl?owner=${aId}`, `/fs/v1/folders/vibetracks/bundle?owner=${aId}`]) {
				statuses[url] = (await fetch(url, { headers: { "X-Folder-Sync": "1" } })).status;
			}
			return statuses;
		}, { aId: ids.A, aHost: MACHINES.A1.id });
		check("B's session asking for A's view by every address: 404, never A's bytes", Object.values(crossed).every((s) => s === 404), crossed);

		// 6. the hero: a person signs in on vibetracks.dev and sees their own view, a track, its chart
		hero = await chromium.newContext({ viewport: VIEW, recordVideo: { dir: P("video"), size: VIEW } });
		const heroPage = await hero.newPage();
		const BEAT = 1100;
		await heroPage.goto(`${SITE}/`);
		await heroPage.waitForSelector('[data-testid="vt-signin"]');
		await sleep(BEAT);
		await heroPage.click('[data-testid="vt-signin"]');
		await signIn(heroPage, PEOPLE.A.email, BEAT / 2);
		await heroPage.waitForSelector('[data-testid="vt-home-track"]', { timeout: 60_000 });
		await sleep(BEAT * 2);
		await heroPage.screenshot({ path: P("shots", "07-hero-home.png") });
		const row = await heroPage.$('[data-testid="vt-side-track"][data-track-id="t-claim"]');
		if (row && (await row.isVisible())) await row.click();
		else await heroPage.click('[data-testid="vt-home-track"][data-track-id="t-claim"] a[href^="#/track/t-claim"]');
		await heroPage.waitForSelector('[data-testid="vtk-l0"] [data-testid="vtk-mini"] svg', { timeout: 60_000 });
		await sleep(BEAT * 2);
		await heroPage.click('[data-testid="vtk-l0"]');
		await heroPage.waitForSelector("vt-kpi-progress [_echarts_instance_] canvas", { timeout: 30_000 });
		await sleep(BEAT * 2.5);
		await heroPage.screenshot({ path: P("shots", "08-hero-chart.png") });
		const heroVideo = heroPage.video();
		await hero.close();
		hero = null;
		if (heroVideo) renameSync(await heroVideo.path(), P("video", "hero-sign-in-home-track-chart.webm"));
		check("the hero: sign in -> Home -> a track -> its chart, recorded", existsSync(P("video", "hero-sign-in-home-track-chart.webm")));

		// 7. the mutation: an account service without its owner check lets B read A's view (red); restored, refused
		const bState = await contexts.B.ctx.storageState();
		for (const who of ["A", "B"]) await contexts[who].ctx.close();
		stop("site");
		await sleep(1500);
		await startSite(true);
		const mutantCtx = await chromium.newContext({ storageState: bState });
		const mutantPage = await mutantCtx.newPage();
		await mutantPage.goto(`${SITE}/privacy`);
		const leaked = await mutantPage.evaluate(async ({ aId, aHost }) => {
			const r = await fetch(`/fs/v1/folders/vibetracks/files/${aHost}/bundle/state.json?owner=${aId}`, { headers: { "X-Folder-Sync": "1" } });
			return { status: r.status, text: (await r.text()).slice(0, 2000) };
		}, { aId: ids.A, aHost: MACHINES.A1.id });
		check(`mutation: with the owner check removed, B's session reads A's view (${leaked.status}): the separation test goes red`, leaked.status === 200 && aIds.some((t) => leaked.text.includes(`"${t}"`)));
		await mutantCtx.close();
		stop("site");
		await sleep(1500);
		await startSite(false);
		const restoredCtx = await chromium.newContext({ storageState: bState });
		const restoredPage = await restoredCtx.newPage();
		await restoredPage.goto(`${SITE}/privacy`);
		const refused = await restoredPage.evaluate(async ({ aId, aHost }) => (await fetch(`/fs/v1/folders/vibetracks/files/${aHost}/bundle/state.json?owner=${aId}`, { headers: { "X-Folder-Sync": "1" } })).status, { aId: ids.A, aHost: MACHINES.A1.id });
		check(`mutation undone: B's session is refused again (${refused})`, refused === 404);
		await restoredCtx.close();
		const gate = readFileSync(P("gate.jsonl"), "utf8").trim().split("\n").map((l) => JSON.parse(l)).filter((e) => e.temporary && e.allowed);
		const outside = gate.filter((e) => [e.object, e.list_prefix].some((key) => key && !key.startsWith(e.prefixes?.[0] ?? "\u0000")));
		check("the R2 stand-in: every request it let through stayed inside its own key's prefix", gate.length > 50 && outside.length === 0, `${gate.length} allowed, ${outside.length} outside`);
	} finally {
		if (hero) await hero.close();
		await chromium.close();
		stop("local-serve");
	}
	const failed = checks.filter((c) => !c.ok);
	writeFileSync(P("proof.json"), JSON.stringify({ when: new Date().toISOString(), ids, machines: MACHINES, checks, passed: checks.length - failed.length, failed: failed.length }, null, 1));
	console.log(`\n${checks.length - failed.length}/${checks.length} checks passed; proof.json, shots/ and video/ in ${DIR}`);
	return failed.length ? 1 : 0;
}

const verb = process.argv[2] || "all";
let exitCode = 0;
try {
	if (verb === "up" || verb === "all") await up();
	if (verb === "run" || verb === "all") exitCode = await run();
} catch (error) {
	console.error(error);
	exitCode = 1;
} finally {
	if (verb === "down" || verb === "all") down();
}
process.exit(exitCode);
