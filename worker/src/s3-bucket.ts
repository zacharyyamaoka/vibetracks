// folder-sync's reader (./folder-sync-read.ts) over the S3 API, signed with ONE person's read-only temporary
// credential (PEP 0011b). WHY the S3 API and not an R2 binding: the Worker then binds no bucket at all, and every
// read it makes for a page goes through a credential R2 itself scopes to that person's prefix, so a bug in a route
// can at worst read the signed-in person's own files.
//
// The S3 calls are the two the reader needs (docs/CONTRACT.md "How an app lists and reads a project"): a delimiter
// ListObjectsV2 and a GET (conditional on the ETag). Signing is aws4fetch (vendored, MIT), the stock SigV4 signer
// for Workers.

import { AwsClient } from "./vendor/aws4fetch.js";
import type { R2BucketLike, R2ListResultLike, R2ObjectBodyLike, R2ObjectLike } from "./folder-sync-read.ts";
import type { Minted } from "./creds.ts";

/** R2 refused the request (403): the credential does not cover the key. Never shown to the person as anything but
 *  "not found". */
export class Denied extends Error {}

export type FetchLike = (request: Request) => Promise<Response>;

function decodeXml(text: string): string {
	return text.replace(/&(lt|gt|amp|quot|apos|#\d+|#x[0-9a-fA-F]+);/g, (whole, name: string) => {
		const named: Record<string, string> = { lt: "<", gt: ">", amp: "&", quot: '"', apos: "'" };
		if (named[name]) return named[name];
		const code = name.startsWith("#x") ? parseInt(name.slice(2), 16) : parseInt(name.slice(1), 10);
		return Number.isFinite(code) ? String.fromCodePoint(code) : whole;
	});
}

function tagValues(xml: string, tag: string): string[] {
	const out: string[] = [];
	const pattern = new RegExp(`<${tag}>([\\s\\S]*?)</${tag}>`, "g");
	for (let match = pattern.exec(xml); match; match = pattern.exec(xml)) out.push(decodeXml(match[1]));
	return out;
}

export class S3Bucket implements R2BucketLike {
	private readonly client: AwsClient;
	private readonly base: string;
	private readonly send: FetchLike;
	readonly calls: string[] = [];

	constructor(creds: Pick<Minted, "AccessKeyId" | "SecretAccessKey" | "SessionToken" | "Endpoint" | "Bucket">, send: FetchLike) {
		this.client = new AwsClient({
			accessKeyId: creds.AccessKeyId,
			secretAccessKey: creds.SecretAccessKey,
			sessionToken: creds.SessionToken,
			service: "s3",
			region: "auto",
			retries: 0,
		});
		this.base = `${creds.Endpoint}/${encodeURIComponent(creds.Bucket)}`;
		this.send = send;
	}

	private url(key: string): string {
		return `${this.base}/${key.split("/").map(encodeURIComponent).join("/")}`;
	}

	private async call(url: string, headers: Record<string, string> = {}): Promise<Response> {
		const signed = await this.client.sign(url, { method: "GET", headers });
		const answer = await this.send(signed);
		if (answer.status === 403) {
			await answer.body?.cancel();
			throw new Denied("the storage refused this credential");
		}
		return answer;
	}

	async get(key: string, options?: { onlyIf?: { etagDoesNotMatch?: string } }): Promise<R2ObjectBodyLike | R2ObjectLike | null> {
		this.calls.push(`GET ${key}`);
		const etag = options?.onlyIf?.etagDoesNotMatch;
		const answer = await this.call(this.url(key), etag ? { "If-None-Match": `"${etag}"` } : {});
		if (answer.status === 404) {
			await answer.body?.cancel();
			return null;
		}
		const tag = (answer.headers.get("ETag") || "").replace(/^W\//, "").replace(/"/g, "");
		if (answer.status === 304) return { key, etag: tag || etag || "", size: 0 };
		if (!answer.ok) {
			await answer.body?.cancel();
			throw new Error(`the storage answered ${answer.status} for a read`);
		}
		const data = await answer.arrayBuffer();
		return { key, etag: tag, size: data.byteLength, arrayBuffer: async () => data };
	}

	async list(options: { prefix: string; delimiter: string; cursor?: string }): Promise<R2ListResultLike> {
		this.calls.push(`LIST ${options.prefix}`);
		const query = new URLSearchParams({ "list-type": "2", prefix: options.prefix, delimiter: options.delimiter });
		if (options.cursor) query.set("continuation-token", options.cursor);
		const answer = await this.call(`${this.base}?${query}`);
		if (!answer.ok) {
			await answer.body?.cancel();
			throw new Error(`the storage answered ${answer.status} for a listing`);
		}
		const xml = await answer.text();
		const prefixes = [...xml.matchAll(/<CommonPrefixes>([\s\S]*?)<\/CommonPrefixes>/g)].flatMap((m) => tagValues(m[1], "Prefix"));
		const truncated = /<IsTruncated>\s*true\s*<\/IsTruncated>/i.test(xml);
		const cursor = tagValues(xml, "NextContinuationToken")[0];
		return { delimitedPrefixes: prefixes, truncated, ...(truncated && cursor ? { cursor } : {}) };
	}
}
