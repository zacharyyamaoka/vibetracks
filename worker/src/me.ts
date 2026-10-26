// The signed-in person's own tracks online (PEP 0011b): the share exports their machines synced, read from THEIR
// prefix only. Sync replaced publish: a writer host's `vt export` writes <space>/exports/<share>/ as before, folder-sync
// carries it to users/<id>/<space>/hosts/<writer>/exports/<share>/, and this file reads it from there.
//
//   shares(bucket, root)                         every exports/<share>/bundle.json any of their machines published
//   file(bucket, root, space, host, share, path) one file of one export, an exact manifest entry, sha256-checked
//
// `bucket` is an S3Bucket signed with a read-only credential minted for `root`: what keeps one person's page out of
// another's prefix is R2's own check, and the root here is only ever the session's (app.ts).

import { ContractError, Project, type R2BucketLike } from "./folder-sync-read.ts";
import { Denied } from "./s3-bucket.ts";

const SPACE = /^[a-z0-9][a-z0-9-]{0,62}$/;
const SHARE = /^[a-z0-9][a-z0-9-]{1,62}$/;
const HOST = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const EXPORT_BUNDLE = /^exports\/([a-z0-9][a-z0-9-]{1,62})\/bundle\.json$/;
/** Larger files are size-checked only. WHY: hashing costs Worker CPU time, and a free-plan request has 10 ms. */
const HASH_UP_TO = 1 << 20;

/** What an export file may be served as here: vt serve's allowlist minus the active types. WHY no .html, .htm or
 *  .svg: on this origin they would run beside the person's session; reports and tabs stay on vt serve. */
export const TYPES: Record<string, string> = {
	".json": "application/json; charset=utf-8",
	".jsonl": "application/x-ndjson; charset=utf-8",
	".md": "text/markdown; charset=utf-8",
	".txt": "text/plain; charset=utf-8",
	".log": "text/plain; charset=utf-8",
	".csv": "text/csv; charset=utf-8",
	".yaml": "text/plain; charset=utf-8",
	".yml": "text/plain; charset=utf-8",
	".png": "image/png",
	".jpg": "image/jpeg",
	".jpeg": "image/jpeg",
	".webp": "image/webp",
	".gif": "image/gif",
	".mp4": "video/mp4",
	".webm": "video/webm",
	".pdf": "application/pdf",
};

export interface ShareEntry {
	space: string;
	host: string;
	hostName: string;
	share: string;
	updated: string;
}

async function prefixesUnder(bucket: R2BucketLike, prefix: string): Promise<string[]> {
	const out: string[] = [];
	let cursor: string | undefined;
	do {
		const page = await bucket.list({ prefix, delimiter: "/", cursor });
		out.push(...page.delimitedPrefixes.map((p) => p.slice(prefix.length).replace(/\/$/, "")));
		cursor = page.truncated ? page.cursor : undefined;
	} while (cursor);
	return out;
}

/** Every export any of this person's machines synced, newest first. A space or machine that can't be read is skipped. */
export async function shares(bucket: R2BucketLike, root: string): Promise<ShareEntry[]> {
	const found: ShareEntry[] = [];
	for (const space of await prefixesUnder(bucket, root)) {
		if (!SPACE.test(space)) continue; // _trash and anything that is not a space
		const project = new Project(bucket, space, root);
		let hosts: string[] = [];
		try {
			hosts = await project.hosts();
		} catch (error) {
			if (error instanceof ContractError || error instanceof Denied) continue;
			throw error;
		}
		for (const host of hosts) {
			let manifest;
			try {
				manifest = await project.manifest(host);
			} catch (error) {
				if (error instanceof ContractError || error instanceof Denied) continue;
				throw error;
			}
			for (const entry of manifest?.files || []) {
				const named = EXPORT_BUNDLE.exec(entry.path);
				if (named) found.push({ space, host, hostName: manifest!.host_name, share: named[1], updated: entry.written_at });
			}
		}
	}
	return found.sort((a, b) => (a.updated < b.updated ? 1 : a.updated > b.updated ? -1 : 0));
}

export type FileAnswer = { ok: true; data: ArrayBuffer; type: string; sha256: string } | { ok: false; status: 400 | 404; why: string };

/** One file of one export, by an exact manifest lookup under exports/<share>/. */
export async function file(bucket: R2BucketLike, root: string, space: string, host: string, share: string, rest: string[]): Promise<FileAnswer> {
	if (!SPACE.test(space) || !HOST.test(host) || !SHARE.test(share) || !rest.length || rest.some((p) => !p || p === "." || p === "..")) {
		return { ok: false, status: 400, why: "not an export file's address" };
	}
	const name = rest[rest.length - 1];
	const dot = name.lastIndexOf(".");
	const type = TYPES[dot > 0 ? name.slice(dot).toLowerCase() : ""];
	if (!type) return { ok: false, status: 404, why: "not a file this page shows" };
	const path = `exports/${share}/${rest.join("/")}`;
	const project = new Project(bucket, space, root);
	try {
		const manifest = await project.manifest(host);
		const entry = manifest?.files.find((e) => e.path === path); // exact: never a prefix, never a trashed version
		if (!entry) return { ok: false, status: 404, why: "not in this export" };
		const data = await project.read(host, path, entry.size <= HASH_UP_TO);
		if (data.byteLength !== entry.size) return { ok: false, status: 404, why: "the file is changing; try again" };
		return { ok: true, data, type, sha256: entry.sha256 };
	} catch (error) {
		if (error instanceof ContractError || error instanceof Denied) return { ok: false, status: 404, why: "not in this export" };
		throw error;
	}
}
