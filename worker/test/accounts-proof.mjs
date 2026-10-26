// The accounts tracer bullet, end to end and local (PEP 0011a): two people, two machines (two HOME folders), the real
// Simple Hosted Files dev server, this Worker under wrangler dev, and a headless Chromium. Fixture data only.
//
//   SHF_REPO=<simple-hosted-files checkout> PROOF_DIR=<a scratch folder> node worker/test/accounts-proof.mjs [all|up|run|down]
//
//   all   up, run, down (the default)
//   up    a fresh accounts server (its state in PROOF_DIR, never in the service's checkout) and this Worker; pids there
//   run   the journey and every check, against servers that are up; screenshots, a video and proof.json in PROOF_DIR
//   down  stop what up started, by the pids it wrote (the process group of each)
//
// Ports: 4891 the accounts server (inspector 4893), 4892 this Worker (inspector 4894). Sign-in is the dev server's email
// code (/dev/mailbox); production sign-in is Google, the same SDK flow. What it proves, each a line of proof.json:
// - each person signs in, makes a publish link, runs vt login and vt publish on their own machine, and sees ONLY the
//   tracks their own machine published (both directions, read from the page's own state and its text);
// - the other person's file is a 404 to each session, and a signed-out request is refused; a signed-out visitor of the
//   page sees the sign-in card and no track; the Worker serves no data path at all;
// - the wrong link on each machine binds nothing (the real CLI, both directions);
// - each pack is exactly that person's `vt export` and carries no machine id, home path or absolute path;
// - mutations: the CLI without its account binding lets the sister's tracks into the owner's account (red), and the page
//   without its display check then draws them (red); with the real code the page refuses to.

import { spawn, spawnSync } from "node:child_process";
import { cpSync, existsSync, mkdirSync, openSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { gunzipSync } from "node:zlib";

const REPO = resolve(fileURLToPath(new URL("../..", import.meta.url)));
const SHF = process.env.SHF_REPO ? resolve(process.env.SHF_REPO) : null;
const DIR = process.env.PROOF_DIR ? resolve(process.env.PROOF_DIR) : null;
const ACCOUNTS_PORT = 4891;
const SITE_PORT = 4892;
const ACCOUNTS = `http://localhost:${ACCOUNTS_PORT}`;
const SITE = `http://127.0.0.1:${SITE_PORT}`;
const VERSION = "0.4.0-proof";
const NOW = "2026-10-09T19:00:00Z";
const APP = "vibetracks";
// WHY the state in PROOF_DIR: a fresh accounts server each run, and nothing written into the service's checkout
const STATE = DIR ? join(DIR, "accounts-state") : null;
const PEOPLE = {
	owner: {
		email: "owner@example.com",
		host: "b55e9683-7854-4121-a56a-9bae7c3ab1da",
		machine: "ws",
		spaces: { home: "b55e9683-7854-4121-a56a-9bae7c3ab1da", work: "b55e9683-7854-4121-a56a-9bae7c3ab1da" },
		own: ["Side project", "Fixture Robotics"],
		ids: ["side-project", "fixture-robotics", "t-claim"],
	},
	sister: {
		email: "sister@example.com",
		host: "7c9e6679-7425-40de-944b-e07fc1f90ae7",
		machine: "sister-laptop",
		spaces: { home: "7c9e6679-7425-40de-944b-e07fc1f90ae7" },
		own: ["Garden beds", "Piano practice"],
		ids: ["garden-beds", "piano"],
	},
};
const OTHER = { owner: "sister", sister: "owner" };
const ABSOLUTE = /(?:(?<=[\s"'(\[{=,<>`|:;])|^)(?:\/(?:home|Users|root)\/|~\/|[A-Za-z]:(?:\\\\|\\|\/)|file:\/\/)/m;

function need() {
	if (!SHF || !existsSync(join(SHF, "node_modules", "wrangler", "bin", "wrangler.js"))) throw new Error("SHF_REPO must name a Simple Hosted Files checkout with its node_modules");
	if (!DIR) throw new Error("PROOF_DIR must name a scratch folder");
	mkdirSync(DIR, { recursive: true });
}
const wrangler = () => join(SHF, "node_modules", "wrangler", "bin", "wrangler.js");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// ------------------------------------------------------------------------------------------------ the stack

function start(name, args, cwd) {
	const log = openSync(join(DIR, `${name}.log`), "a");
	// WHY detached: the pid is a process group (wrangler and its workerd), so down stops exactly what this started
	const child = spawn(process.execPath, [wrangler(), ...args], {
		cwd,
		detached: true,
		stdio: ["ignore", log, log],
		env: { ...process.env, WRANGLER_SEND_METRICS: "false", FORCE_COLOR: "0", CI: "1" },
	});
	child.unref();
	writeFileSync(join(DIR, `${name}.pid`), String(child.pid));
	return child.pid;
}

async function ready(url, seconds = 180) {
	const until = Date.now() + seconds * 1000;
	while (Date.now() < until) {
		try {
			const answer = await fetch(url);
			if (answer.status < 500) return true;
		} catch {}
		await sleep(500);
	}
	throw new Error(`${url} did not answer within ${seconds} s`);
}

async function up() {
	need();
	// a fresh accounts server: its own state folder inside PROOF_DIR, never anything outside it
	if (!STATE.startsWith(DIR + sep)) throw new Error(`refusing to reset ${STATE}`);
	rmSync(STATE, { recursive: true, force: true });
	const migrate = spawnSync(process.execPath, [wrangler(), "d1", "migrations", "apply", "DB", "--local", "--persist-to", STATE], {
		cwd: SHF, encoding: "utf8", env: { ...process.env, CI: "1", WRANGLER_SEND_METRICS: "false" },
	});
	if (migrate.status !== 0) throw new Error(`migrations failed:\n${migrate.stdout}${migrate.stderr}`);
	// the dev-only values Simple Hosted Files' own scripts/dev.mjs passes (they only work on a localhost request)
	const vars = { ENVIRONMENT: "dev", BILLING_PROVIDER: "dev", PUBLIC_URL: ACCOUNTS, BETTER_AUTH_SECRET: "cloudsave-dev-secret-not-for-production-0123456789", ADMIN_TOKEN: "cloudsave-dev-admin-token" };
	start("accounts", ["dev", "--port", String(ACCOUNTS_PORT), "--ip", "127.0.0.1", "--inspector-port", "4893", "--persist-to", STATE, "--show-interactive-dev-session=false", ...Object.entries(vars).flatMap(([k, v]) => ["--var", `${k}:${v}`])], SHF);
	const build = spawnSync("python3", [join(REPO, "worker", "build_app.py"), "--version", VERSION], { encoding: "utf8" });
	if (build.status !== 0) throw new Error(`build_app failed:\n${build.stdout}${build.stderr}`);
	start("site", ["dev", "--config", join(REPO, "worker", "wrangler.toml"), "--port", String(SITE_PORT), "--ip", "127.0.0.1", "--inspector-port", "4894", "--persist-to", join(DIR, "site-state"), "--show-interactive-dev-session=false", "--var", `ACCOUNTS_SERVER:${ACCOUNTS}`, "--var", `APP_VERSION:${VERSION}`], join(REPO, "worker"));
	await ready(`${ACCOUNTS}/sdk/simple-hosted-files.js`);
	await ready(`${SITE}/`);
	console.log(`up: accounts ${ACCOUNTS} (pid ${readFileSync(join(DIR, "accounts.pid"), "utf8")}), site ${SITE} (pid ${readFileSync(join(DIR, "site.pid"), "utf8")})`);
}

async function down() {
	need();
	for (const name of ["site", "accounts"]) {
		const file = join(DIR, `${name}.pid`);
		if (!existsSync(file)) continue;
		const pid = Number(readFileSync(file, "utf8"));
		try {
			process.kill(-pid, "SIGTERM");
		} catch {}
		for (let i = 0; i < 40; i++) {
			try {
				process.kill(-pid, 0);
			} catch {
				break;
			}
			await sleep(250);
		}
		try {
			process.kill(-pid, "SIGKILL");
		} catch {}
		rmSync(file, { force: true });
		console.log(`down: ${name} (process group ${pid}) stopped`);
	}
}

// ------------------------------------------------------------------------------------------------ two machines

const homeOf = (who) => join(DIR, `home-${who}`);

function machine(who) {
	const person = PEOPLE[who];
	const home = homeOf(who);
	rmSync(home, { recursive: true, force: true });
	mkdirSync(join(home, ".folder-sync"), { recursive: true });
	mkdirSync(join(home, ".vibetracks"), { recursive: true });
	writeFileSync(join(home, ".folder-sync", "host.json"), JSON.stringify({ schema: "folder-sync-host/1", id: person.host, name: person.machine, created_at: "2026-10-01T00:00:00Z" }, null, 1) + "\n");
	if (who === "owner") cpSync(join(REPO, "fixtures", "spaces"), join(home, "vt"), { recursive: true });
	else cpSync(join(REPO, "fixtures", "accounts", "sister", "home"), join(home, "vt", "home"), { recursive: true });
	const lines = [`person = "${person.email}"`, 'home = "home"', 'tz = "UTC"'];
	for (const [space, writer] of Object.entries(person.spaces)) lines.push(`[spaces.${space}]`, `path = "${join(home, "vt", space)}"`, `writer = "${writer}"`);
	writeFileSync(join(home, ".vibetracks", "config.toml"), lines.join("\n") + "\n");
}

// The CLI with its account binding removed, in memory only (the mutation; the file on disk is never changed).
const MUTANT = [
	"import pathlib, sys, types",
	"import vibetracks.core as core, vibetracks.core.account as real",
	"src = pathlib.Path(real.__file__).read_text(encoding='utf-8')",
	"for old in ('if not admits(share, account):  # vt-mutation: the account binding at login', 'if not admits(share, account):  # vt-mutation: the account binding at publish'):",
	"    assert old in src, old",
	"    src = src.replace(old, 'if False:')",
	"mod = types.ModuleType('vibetracks.core.account'); mod.__package__ = 'vibetracks.core'; mod.__file__ = real.__file__",
	"exec(compile(src, real.__file__, 'exec'), mod.__dict__)",
	"sys.modules['vibetracks.core.account'] = mod; core.account = mod",
	"from vibetracks.cli import vibetracks_main",
	"sys.argv = ['vibetracks', *sys.argv[1:]]",
	"vibetracks_main()",
].join("\n");

function vt(who, args, { mutant = false } = {}) {
	const env = { ...process.env, HOME: homeOf(who) };
	delete env.VT_HOME;
	const argv = mutant ? ["-c", MUTANT, ...args] : ["-m", "vibetracks", ...args];
	const run = spawnSync("python3", argv, { cwd: REPO, env, encoding: "utf8", timeout: 180_000 });
	return { code: run.status, out: `${run.stdout}${run.stderr}`.trim() };
}

// ------------------------------------------------------------------------------------------------ the journey

const checks = [];
function check(name, ok, detail = "") {
	checks.push({ name, ok: !!ok, detail });
	console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? `  · ${String(detail).slice(0, 220)}` : ""}`);
	return !!ok;
}

async function mailbox(email) {
	for (let i = 0; i < 60; i++) {
		const answer = await fetch(`${ACCOUNTS}/dev/mailbox?email=${encodeURIComponent(email)}`);
		if (answer.ok) {
			const { otp } = await answer.json();
			if (/^\d{6}$/.test(otp)) return otp;
		}
		await sleep(250);
	}
	throw new Error(`no code for ${email}`);
}

async function signIn(page, email) {
	await page.goto(`${SITE}/`);
	await page.getByTestId("vt-acct-signin").click();
	const dialog = page.getByTestId("shf-signin-dialog");
	await dialog.getByTestId("shf-signin-email-input").fill(email);
	await dialog.getByTestId("shf-signin-email-continue").click();
	await dialog.getByTestId("shf-signin-code-input").fill(await mailbox(email));
	await dialog.getByTestId("shf-signin-code-verify").click();
	await dialog.waitFor({ state: "detached", timeout: 20_000 });
	await page.getByTestId("vt-acct-email").waitFor({ timeout: 20_000 });
}

async function makeLink(page, shot) {
	await page.getByTestId("vt-acct-publish-open").first().click();
	await page.getByTestId("vt-acct-make-link").click();
	const line = page.getByTestId("vt-acct-login-line");
	await line.waitFor({ timeout: 20_000 });
	if (shot) await page.screenshot({ path: join(DIR, shot) });
	const text = (await line.textContent()).trim();
	await page.getByTestId("vt-acct-publish-close").click();
	return text.replace(/^vt login /, "");
}

async function shown(page) {
	await page.reload();
	await page.waitForFunction(() => document.getElementById("vt-home")?.dataset.ready === "1" || document.querySelector('[data-testid="vt-acct-refused"]'), null, { timeout: 30_000 });
	return page.evaluate(() => ({
		ids: (window.__vtHomeDoc?.tracks || []).map((t) => t.id),
		text: document.body.innerText,
		refused: document.querySelector('[data-testid="vt-acct-refused"]')?.textContent || null,
		audience: window.VT?.B?.bundle?.audience || null,
		caps: window.VT?.B?.bundle?.capabilities || null,
	}));
}

const api = (token, path) => fetch(`${ACCOUNTS}${path}`, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
async function packIn(token) {
	const { files } = await (await api(token, `/v1/files?app=${APP}`)).json();
	const file = files.find((f) => f.name === "home.me");
	const body = Buffer.from(await (await api(token, `/v1/files/${file.id}/content`)).arrayBuffer());
	const text = gunzipSync(body).toString("utf8");
	return { file, files, text, pack: JSON.parse(text) };
}

function exported(who) {
	const out = join(DIR, `export-${who}`);
	rmSync(out, { recursive: true, force: true });
	const run = vt(who, ["export", "--share", "home/me", "--to", out, "--now", NOW]);
	if (run.code !== 0) throw new Error(run.out);
	const files = {};
	const walk = (dir, prefix) => {
		for (const entry of readdirSync(dir, { withFileTypes: true })) {
			const rel = prefix ? `${prefix}/${entry.name}` : entry.name;
			if (entry.isDirectory()) walk(join(dir, entry.name), rel);
			else files[rel] = readFileSync(join(dir, entry.name));
		}
	};
	walk(out, "");
	return files;
}

async function run() {
	need();
	const require = createRequire(join(REPO, "storybook", "package.json"));
	const { chromium } = require("playwright");
	const browser = await chromium.launch({ headless: true });
	const people = {};
	try {
		for (const who of ["owner", "sister"]) machine(who);

		// 1. each person: sign in, make a link, vt login + vt publish on their own machine, see their own tracks
		for (const who of ["owner", "sister"]) {
			const person = PEOPLE[who];
			const context = await browser.newContext({ viewport: { width: 1280, height: 820 }, ...(who === "owner" ? { recordVideo: { dir: join(DIR, "video"), size: { width: 1280, height: 820 } } } : {}) });
			const page = await context.newPage();
			const errors = [];
			page.on("pageerror", (e) => errors.push(String(e)));
			// a failed load is named by its URL below; every other console error counts (a refused script, a CSP block)
			page.on("console", (m) => { if (m.type() === "error" && !m.text().startsWith("Failed to load resource")) errors.push(m.text()); });
			// WHY the font is let off: Anthropic Sans is a local copy only and never ships (build_app.py); the page falls back
			page.on("response", (r) => { if (r.status() >= 400 && !/\/font\/anthropic-sans(-italic)?\.woff2$/.test(r.url())) errors.push(`${r.status()} ${r.url()}`); });
			await page.goto(`${SITE}/`);
			await page.getByTestId("vt-acct-signin").waitFor();
			if (who === "owner") await page.screenshot({ path: join(DIR, "1-signed-out.png") });
			await signIn(page, person.email);
			await page.screenshot({ path: join(DIR, `2-${who}-signed-in-nothing-yet.png`) });
			check(`${who}: signed in with nothing published, sign-out is still in reach`, await page.getByTestId("vt-acct-signout").isVisible());
			const link = await makeLink(page, `3-${who}-publish-link.png`);
			const login = vt(who, ["login", link, "--now", NOW]);
			check(`${who}: vt login binds their own link`, login.code === 0, login.out);
			const publish = vt(who, ["publish", "--now", NOW]);
			check(`${who}: vt publish pushes their share`, publish.code === 0 && /home\/me: done/.test(publish.out), publish.out);
			const view = await shown(page);
			await page.screenshot({ path: join(DIR, `4-${who}-their-tracks.png`) });
			const theirs = PEOPLE[OTHER[who]];
			check(`${who} sees their own tracks`, person.ids.every((id) => view.ids.includes(id)) && person.own.every((t) => view.text.includes(t)), view.ids.join(", "));
			check(`${who} sees none of the ${OTHER[who]}'s tracks`, !theirs.ids.some((id) => view.ids.includes(id)) && !theirs.own.some((t) => view.text.includes(t)), view.ids.join(", "));
			check(`${who}'s page is a view-only share bundle (no capabilities)`, view.audience?.kind === "share" && view.caps && Object.keys(view.caps).length === 0, JSON.stringify(view.audience));
			if (who === "owner") {
				// a track page under the account page's policy: its KPI chart, README and the pivot over its runs
				for (const [route, shot] of [["#/track/t-claim", "4b-owner-track-overview.png"], ["#/track/t-claim?tab=results", "4c-owner-track-results.png"]]) {
					await page.goto(`${SITE}/${route}`);
					await page.waitForFunction(() => document.getElementById("vt-home")?.dataset.ready === "1", null, { timeout: 30_000 });
					await page.getByTestId("vt-track-page").waitFor({ timeout: 30_000 });
					await sleep(4000);
					await page.screenshot({ path: join(DIR, shot) });
				}
				const drawn = await page.evaluate(() => document.querySelectorAll("canvas, perspective-viewer, svg").length);
				check("owner: a track's overview and results draw under the policy (charts, pivot)", drawn > 0 && errors.length === 0, `${drawn} drawn parts; ${errors.join(" | ") || "no errors"}`);
			}
			const token = await page.evaluate((app) => localStorage.getItem(`shf:${app}:token`), APP);
			people[who] = { context, page, link, token, errors };
		}

		// 2. the other person's file, through each session and with none
		const owned = {};
		for (const who of ["owner", "sister"]) owned[who] = await packIn(people[who].token);
		for (const who of ["owner", "sister"]) {
			const other = OTHER[who];
			const theirs = owned[other].file.id;
			const meta = await api(people[who].token, `/v1/files/${theirs}`);
			const body = await api(people[who].token, `/v1/files/${theirs}/content`);
			check(`${who}'s session gets 404 for the ${other}'s file (meta and content)`, meta.status === 404 && body.status === 404, `${meta.status}, ${body.status}`);
			check(`${who}'s file list holds only their own file`, owned[who].files.length === 1 && owned[who].files[0].id !== theirs, owned[who].files.map((f) => f.name).join(", "));
		}
		const anonList = await api(null, `/v1/files?app=${APP}`);
		const anonFile = await api(null, `/v1/files/${owned.owner.file.id}/content`);
		check("a signed-out request to the accounts server is refused", anonList.status === 401 && anonFile.status === 401, `${anonList.status}, ${anonFile.status}`);
		const paths = ["/s/home/me/bundle.json", "/s/home/me/", "/bundle.json", "/state.json", "/tracks/side-project.json", "/evidence/home/producers/garden/kpi_series.jsonl"];
		const statuses = await Promise.all(paths.map(async (p) => (await fetch(`${SITE}${p}`)).status));
		check("the Worker serves no data path to anyone", statuses.every((s) => s === 404), paths.map((p, i) => `${p} ${statuses[i]}`).join(", "));

		// 3. a signed-out visitor of the page
		const stranger = await browser.newContext({ viewport: { width: 1280, height: 820 } });
		const blank = await stranger.newPage();
		await blank.goto(`${SITE}/`);
		await blank.getByTestId("vt-acct-signin").waitFor();
		await sleep(1500);
		const seen = await blank.evaluate(() => ({ text: document.body.innerText, ready: document.getElementById("vt-home")?.dataset.ready, doc: !!window.__vtHomeDoc }));
		const anyTrack = [...PEOPLE.owner.own, ...PEOPLE.sister.own].filter((t) => seen.text.includes(t));
		check("a signed-out visitor sees the sign-in card and no track", seen.ready === "0" && !seen.doc && anyTrack.length === 0, `ready=${seen.ready}, tracks=${anyTrack.join(",") || "none"}`);
		// the site before the accounts server accepts it (production until deploy-live): a plain card, no sign-in to fail
		await blank.route(`${ACCOUNTS}/v1/session/methods*`, (route) => route.abort());
		await blank.reload();
		await blank.getByTestId("vt-acct-closed").waitFor({ timeout: 20_000 });
		check("before the accounts server accepts the site, the page says so and offers no sign-in", !(await blank.getByTestId("vt-acct-signin").count()), await blank.getByTestId("vt-acct-closed").textContent());
		await blank.screenshot({ path: join(DIR, "1b-site-not-accepted-yet.png") });
		await stranger.close();

		// 4. the wrong link on each machine binds nothing (the real CLI)
		for (const who of ["owner", "sister"]) {
			const before = (await packIn(people[OTHER[who]].token)).file.version;
			const wrong = vt(who, ["login", people[OTHER[who]].link, "--now", NOW]);
			const after = (await packIn(people[OTHER[who]].token)).file.version;
			check(`${who}'s machine refuses the ${OTHER[who]}'s link, and their file is untouched`, wrong.code === 1 && /wasn't shared with|is not shared with/.test(wrong.out) && before === after, wrong.out);
		}

		// 5. the leak scan: each pack is exactly that person's vt export, and carries no machine id or path
		for (const who of ["owner", "sister"]) {
			const { pack, text } = await packIn(people[who].token);
			const files = exported(who);
			const same = Object.keys(files).length === Object.keys(pack.files).length && Object.entries(files).every(([path, data]) => {
				const held = pack.files[path];
				const bytes = typeof held === "string" ? Buffer.from(held, "utf8") : held ? Buffer.from(held.base64, "base64") : null;
				return bytes && bytes.equals(data);
			});
			check(`${who}'s pack is byte for byte their vt export (${Object.keys(files).length} files)`, same);
			const secrets = [PEOPLE.owner.host, PEOPLE.sister.host, "0f1e2d3c-4b5a-4968-8776-5a4b3c2d1e0f", DIR, homeOf(who)];
			const leaks = secrets.filter((s) => text.includes(s));
			const absolute = Object.entries(pack.files).filter(([, v]) => typeof v === "string" && ABSOLUTE.test(v)).map(([p]) => p);
			check(`${who}'s pack carries no machine id, home folder or absolute path`, leaks.length === 0 && absolute.length === 0, [...leaks, ...absolute].join(", ") || "clean");
			check(`${who}'s pack names their own account and audience`, pack.account === PEOPLE[who].email && JSON.stringify(pack.audience) === JSON.stringify({ emails: [PEOPLE[who].email] }), `${pack.account} ${JSON.stringify(pack.audience)}`);
		}
		for (const who of ["owner", "sister"]) check(`${who}'s page logged no errors`, people[who].errors.length === 0, people[who].errors.join(" | "));

		// 6. mutations: each must turn the isolation red
		const m1Login = vt("sister", ["login", people.owner.link, "--now", NOW], { mutant: true });
		const m1Publish = vt("sister", ["publish", "--now", NOW], { mutant: true });
		const crossed = await packIn(people.owner.token);
		const m1Red = m1Login.code === 0 && PEOPLE.sister.own.some((t) => crossed.text.includes(t));
		check("mutation: without the CLI's account binding, the sister's tracks land in the owner's account (red)", m1Red, `${m1Login.out.split("\n")[0]} | ${m1Publish.out.split("\n")[0]}`);
		const held = await shown(people.owner.page);
		await people.owner.page.screenshot({ path: join(DIR, "5-owner-refuses-the-crossed-pack.png") });
		check("with the real page, the owner's view refuses that pack and draws none of it", !!held.refused && !PEOPLE.sister.own.some((t) => held.text.includes(t)), held.refused);
		const real = readFileSync(join(REPO, "worker", "account", "account.js"), "utf8");
		const broken = real.replace("if (lower(pack.account) !== lower(email)) return", "if (false) return").replace("if (!admits(pack.audience, email)) return", "if (false) return");
		await people.owner.page.route(`**/app/${VERSION}/account/account.js`, (route) => route.fulfill({ status: 200, contentType: "text/javascript", body: broken }));
		const leaked = await shown(people.owner.page);
		await people.owner.page.screenshot({ path: join(DIR, "6-mutant-page-draws-the-crossed-pack.png") });
		check("mutation: without the page's display check, the owner's view draws the sister's tracks (red)", PEOPLE.sister.own.some((t) => leaked.text.includes(t)), leaked.ids.join(", "));
		await people.owner.page.unroute(`**/app/${VERSION}/account/account.js`);

		// 7. put it back: the owner's machine takes its file over again; the sister forgets the owner's link
		const retake = vt("owner", ["login", people.owner.link, "--now", NOW]);
		const republish = vt("owner", ["publish", "--now", NOW]);
		const forget = vt("sister", ["logout"]);
		const again = vt("sister", ["login", people.sister.link, "--now", NOW]);
		const restored = await shown(people.owner.page);
		check("restored: the owner's machine re-publishes and the owner sees only their own tracks again", retake.code === 0 && republish.code === 0 && forget.code === 0 && again.code === 0 && PEOPLE.owner.ids.every((id) => restored.ids.includes(id)) && !PEOPLE.sister.ids.some((id) => restored.ids.includes(id)), restored.ids.join(", "));
		await people.owner.page.screenshot({ path: join(DIR, "7-owner-restored.png") });
	} finally {
		for (const who of Object.keys(people)) await people[who].context.close();
		await browser.close();
	}
	const failed = checks.filter((c) => !c.ok);
	writeFileSync(join(DIR, "proof.json"), JSON.stringify({ at: new Date().toISOString(), checks }, null, 1) + "\n");
	console.log(`\n${checks.length - failed.length} of ${checks.length} checks pass${failed.length ? `; FAILED: ${failed.map((c) => c.name).join("; ")}` : ""}`);
	return failed.length === 0;
}

const verb = process.argv[2] || "all";
try {
	if (verb === "up") await up();
	else if (verb === "down") await down();
	else if (verb === "run") process.exitCode = (await run()) ? 0 : 1;
	else if (verb === "all") {
		try {
			await up();
			process.exitCode = (await run()) ? 0 : 1;
		} finally {
			await down();
		}
	} else throw new Error(`unknown verb ${verb}: all | up | run | down`);
} catch (error) {
	console.error(`accounts-proof: ${error.message}`);
	process.exitCode = 2;
}
