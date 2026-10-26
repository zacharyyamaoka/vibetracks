"""``vt share apply``: print the Cloudflare Access and Worker steps that put this machine's shares online
(PEP 0011 §4, "The Access setup"; core build plan step 1, lane G).

    vt share apply [--domain vibetracks.dev] [--json]

It applies nothing. In v1 creating the Access apps and deploying the Worker are the owner's steps, done by hand from
what this prints (a publisher plug-in that applies them itself waits for the sharing addendum, PEP 0011 §12). WHY a
printout: the one boundary between people is Cloudflare Access, and a tool that could silently widen it is the
wrong default.

For each share of each space this machine writes it says: the path (``/s/<space>/<id>/``), the Access app and policy
(Allow its emails or domains, or Bypass when public), whether its export is written yet, and the one ``vt serve --as``
line that shows it exactly as its audience will see it. Then the Worker's deploy config: the ``SHARES`` map the
Worker reads (writer host, folder-sync project, public, the AUD tag Access gives each app), ``workers_dev`` and
``preview_urls`` off, and the deploy command. An expired share is listed with the step that revokes it (remove its
Access app; never delete its export: folder-sync's ``max_delete`` holds bulk deletes, §3).
"""

from __future__ import annotations

import argparse
import json
import sys
import tomllib
from datetime import timezone
from pathlib import Path
from typing import Any

from . import export
from . import state as vt_state

UTC = timezone.utc
DOMAIN = "vibetracks.dev"
WORKER_DIR = Path(__file__).resolve().parents[2] / "worker"


def _folder_sync(space: vt_state.Space) -> dict[str, str]:
    """The space's folder-sync project and bucket (``.folder-sync.toml``); the space name and a placeholder if none."""

    try:
        data = tomllib.loads((space.path / ".folder-sync.toml").read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        data = {}
    return {"project": str(data.get("project") or space.name), "bucket": str(data.get("bucket") or "<folder-sync's bucket>")}


def plan(ctx: vt_state.Context, domain: str = DOMAIN) -> dict[str, Any]:
    shares, problems = export.load_shares(ctx)
    today = ctx.now.astimezone(UTC).date().isoformat()
    spaces = {s.name: s for s in ctx.spaces}
    rows, buckets = [], set()
    for share in shares:
        if not export.is_writer(ctx, share):
            continue                     # another machine writes this space; its shares are applied from there
        space = spaces[share.space]
        sync = _folder_sync(space)
        buckets.add(sync["bucket"])
        audience = share.audience
        if share.public:
            policy = {"action": "bypass", "include": "everyone", "text": "Bypass, Include Everyone (public)"}
        elif audience.get("emails"):
            policy = {"action": "allow", "include": {"emails": audience["emails"]},
                      "text": "Allow, Include Emails: " + ", ".join(audience["emails"])}
        else:
            policy = {"action": "allow", "include": {"email_domains": audience.get("domains") or []},
                      "text": "Allow, Include Emails ending in: " + ", ".join("@" + d for d in audience.get("domains") or [])}
        exported = (export.export_dir(ctx, share) / "bundle.json").is_file()
        rows.append({"share": share.key, "title": share.data.get("title"), "path": f"/s/{share.space}/{share.id}/",
                     "url": f"https://{domain}/s/{share.space}/{share.id}/", "public": share.public, "policy": policy,
                     "writer": space.writer or ctx.host, "project": sync["project"], "exported": exported,
                     "expired": bool(share.expired and share.expired < today), "expires": share.expired})
    live = [r for r in rows if not r["expired"]]
    shares_var = {r["share"]: {"writer": r["writer"], "project": r["project"], "public": r["public"],
                               **({} if r["public"] else {"aud": f"<AUD tag of the Access app for {r['path']}*>"})}
                  for r in live}
    return {"domain": domain, "shares": rows, "problems": problems, "app_version": ctx.vt,
            "worker": {"dir": str(WORKER_DIR), "SHARES": shares_var, "buckets": sorted(buckets),
                       "workers_dev": False, "preview_urls": False}}


def render(p: dict[str, Any]) -> str:
    domain, rows = p["domain"], p["shares"]
    live = [r for r in rows if not r["expired"]]
    out = [f"vt share apply: {len(rows)} share(s) this machine writes. Nothing below has been applied: creating the "
           "Access apps and deploying the Worker are your steps (PEP 0011 §4, v1)."]
    for problem in p["problems"]:
        out.append(f"  problem: {problem}")
    if not rows:
        out.append("No shares yet: a share is <space>/shares/<id>.yaml (vt-share/1) on the space's writer host.")
        return "\n".join(out)
    out += ["", "0. Look at each one first, exactly as its audience will (local, never synced):"]
    for r in live:
        out.append(f"     python3 -m vibetracks.views serve --as {r['share']}")
    missing = [r["share"] for r in live if not r["exported"]]
    if missing:
        out.append(f"   Then write the exports into the spaces (folder-sync uploads them): vt export   "
                   f"(not written yet: {', '.join(missing)})")
    out += ["", f"1. Cloudflare Access (Zero Trust > Access > Applications > Add > Self-hosted), on {domain}:",
            f"   a. \"vibetracks: deny by default\": {domain}/*, with no policy that lets anyone in. Every path not "
            "listed below is then refused.",
            f"   b. \"vibetracks: page\": {domain}/app/*, policy Bypass, Include Everyone. The page's code; it holds no "
            "data."]
    letter = ord("c")
    for r in live:
        title = f" ({r['title']})" if r["title"] else ""
        aud = "" if r["public"] else " Copy its Application Audience (AUD) tag into step 2."
        out.append(f"   {chr(letter)}. \"vibetracks: {r['share']}\"{title}: {domain}{r['path']}*, policy "
                   f"{r['policy']['text']}.{aud}")
        letter += 1
    worker = p["worker"]
    shares_json = json.dumps(worker["SHARES"], indent=1, ensure_ascii=False)
    out += ["", f"2. The Worker ({worker['dir']}): in its wrangler.toml keep workers_dev = false and preview_urls = false "
            f"(so no route skips Access) and its one route, the custom domain {domain} (the account page, PEP 0011a), "
            "and set:",
            "     [vars]",
            "     ACCESS_TEAM_DOMAIN = \"<your team>.cloudflareaccess.com\"",
            "     SHARES = '''" + shares_json.replace("\n", "\n     ") + "'''",
            "     [[r2_buckets]]",
            "     binding = \"BUCKET\"",
            f"     bucket_name = \"{worker['buckets'][0] if len(worker['buckets']) == 1 else '<folder-sync bucket>'}\"",
            "   WHY the bucket only now: until a share is live the Worker reads no bucket at all (PEP 0011a).",
            "",
            "3. Build the page into the Worker's assets, then deploy (your own terminal; it needs your Cloudflare login):",
            f"     python3 {worker['dir']}/build_app.py --version {p['app_version']} --engine <the pinned sync engine's "
            "folder: worker/README.md, Deploy>",
            f"     npx wrangler deploy --config {worker['dir']}/wrangler.toml --var APP_VERSION:{p['app_version']}",
            "",
            "4. Check from a private window: each URL below asks for the audience's sign-in (a public one opens), and "
            f"{domain}/s/<space>/<an id that is not listed>/ is refused."]
    for r in live:
        out.append(f"     {r['url']}")
    expired = [r for r in rows if r["expired"]]
    if expired:
        out += ["", "Expired (vt export no longer writes them). Revoke each by removing its Access app; the deny-by-"
                "default app then covers its path. Never delete the export to revoke it (folder-sync's max_delete):"]
        for r in expired:
            out.append(f"     {r['share']}: expired {r['expires']}, path {domain}{r['path']}*")
    return "\n".join(out)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vt share", description="Shares: print the steps that put them online.")
    sub = parser.add_subparsers(dest="verb", required=True)
    apply = sub.add_parser("apply", help="print the Cloudflare Access and Worker steps (applies nothing)")
    apply.add_argument("--domain", default=DOMAIN)
    apply.add_argument("--json", action="store_true")
    apply.add_argument("--config", type=Path, help="config.toml (default: $VT_HOME or ~/.vibetracks)")
    apply.add_argument("--now", help="as of this RFC 3339 time (tests)")
    apply.add_argument("--host-id", help="this machine's id (default: ~/.folder-sync/host.json)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    ctx = export.context(args.config, args.now, args.host_id)
    if ctx.host is None:
        print("vt share: no machine id (~/.folder-sync/host.json); run vt init", file=sys.stderr)
        return 2
    p = plan(ctx, args.domain)
    if args.json:
        sys.stdout.write(json.dumps(p, indent=1, ensure_ascii=False) + "\n")
    else:
        print(render(p))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
