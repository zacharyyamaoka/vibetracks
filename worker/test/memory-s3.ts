// An in-memory S3 endpoint for the Worker's unit tests: GET, HEAD and ListObjectsV2, path style, and R2's
// temporary-credential scope (the session token's claims: bucket, scope, paths.prefixPaths) enforced on every key
// and listing prefix, as R2 enforces it. The signature itself is not checked here: folder-sync's r2standin does
// that in the end-to-end proof. What this checks is the part the Worker decides: which prefix it asked for.

import { createHash } from "node:crypto";

export class MemoryS3 {
	readonly objects = new Map<string, Uint8Array>();
	readonly calls: { method: string; key: string; prefix?: string; allowed: boolean; scoped: string[] | null }[] = [];

	readonly endpoint: string;
	readonly bucket: string;

	constructor(endpoint: string, bucket: string) {
		this.endpoint = endpoint;
		this.bucket = bucket;
	}

	put(key: string, data: string | Uint8Array): void {
		this.objects.set(key, typeof data === "string" ? new TextEncoder().encode(data) : data);
	}

	private claims(request: Request): Record<string, any> | null {
		const token = request.headers.get("X-Amz-Security-Token");
		if (!token) return null;
		const jwt = Buffer.from(token, "base64").toString("utf8").replace(/^jwt\//, "");
		return JSON.parse(Buffer.from(jwt.split(".")[1], "base64url").toString("utf8"));
	}

	private inScope(claims: Record<string, any> | null, key: string): boolean {
		if (!claims) return false; // only temporary credentials ever reach this endpoint in these tests
		const prefixes: string[] | undefined = claims.paths?.prefixPaths;
		if (!prefixes) return true;
		return prefixes.some((p) => p && key.startsWith(p));
	}

	readonly fetch = async (request: Request): Promise<Response> => {
		const url = new URL(request.url);
		if (`${url.origin}` !== this.endpoint) return new Response("wrong endpoint", { status: 400 });
		const path = decodeURIComponent(url.pathname.slice(1));
		const [bucket, ...rest] = path.split("/");
		const key = rest.join("/");
		const claims = this.claims(request);
		const scoped: string[] | null = claims?.paths?.prefixPaths ?? null;
		const deny = (what: string) => {
			this.calls.push({ method: request.method, key: what, allowed: false, scoped });
			return new Response("<Error><Code>AccessDenied</Code></Error>", { status: 403 });
		};
		if (!claims || bucket !== this.bucket || claims.bucket !== this.bucket) return deny(key);
		if (!key && url.searchParams.get("list-type") === "2") {
			const prefix = url.searchParams.get("prefix") || "";
			if (!this.inScope(claims, prefix) || !prefix) return deny(`LIST ${prefix}`);
			this.calls.push({ method: "LIST", key: "", prefix, allowed: true, scoped });
			const delimiter = url.searchParams.get("delimiter") || "";
			const common = new Set<string>();
			for (const name of this.objects.keys()) {
				if (!name.startsWith(prefix)) continue;
				const after = name.slice(prefix.length);
				const cut = delimiter ? after.indexOf(delimiter) : -1;
				if (cut >= 0) common.add(prefix + after.slice(0, cut + 1));
			}
			const xml = `<ListBucketResult><IsTruncated>false</IsTruncated>${[...common].sort().map((p) => `<CommonPrefixes><Prefix>${p}</Prefix></CommonPrefixes>`).join("")}</ListBucketResult>`;
			return new Response(xml, { status: 200, headers: { "Content-Type": "application/xml" } });
		}
		if (!this.inScope(claims, key)) return deny(key);
		this.calls.push({ method: request.method, key, allowed: true, scoped });
		if (request.method !== "GET" && request.method !== "HEAD") return new Response("read only", { status: 405 });
		const data = this.objects.get(key);
		if (!data) return new Response("", { status: 404 });
		const etag = `"${createHash("md5").update(data).digest("hex")}"`;
		if (request.headers.get("If-None-Match") === etag) return new Response(null, { status: 304, headers: { ETag: etag } });
		return new Response(request.method === "HEAD" ? null : data, { status: 200, headers: { ETag: etag, "Content-Length": String(data.length) } });
	};
}
