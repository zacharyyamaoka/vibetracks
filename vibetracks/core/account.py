"""``vt login`` · ``vt publish`` · ``vt logout``: a share's view-only export, published into its person's OWN account
online, where vibetracks.dev shows it to that person and nobody else (PEP 0011a, docs/peps/0011a-accounts.md).

    vt login <link>             bind this machine to one file in your account: the publish link vibetracks.dev made
                                for <space>.<share> ("Publish from a machine"; a Simple Hosted Files agent link)
    vt publish [--share ID]     build each bound share's export exactly as vt export does (allowlist, then the leak
                                scan), pack it into one file and push it through its link; nothing changed, nothing sent
    vt logout [--share ID]      forget a link on this machine (revoke it online: your account page, Agent links)

**Whose account.** Accounts, sign-in and storage are Simple Hosted Files' (app id ``vibetracks``): Google sign-in,
one account across Zach's apps, every file private to its account. Vibe Tracks keeps no accounts and no tokens of its
own (PEP 0010: "host accounts" is not its job; the house rule: never hand-roll sign-in or storage next to it).

**How a machine publishes.** Through the one file's link, never an account session. WHY (0011a, "How a machine
publishes"): a Simple Hosted Files session is account-wide, across every app of the person's (their ArUco Studio files
too), and a machine that runs agents all day should hold the least it needs. A link reads and replaces one file and
nothing else; the person revokes it online without touching the machine. Its limit: it lasts at most 7 days, so the
person makes a new one each week until the renewing links proposed to Simple Hosted Files land.

**The binding: data never lands in the wrong person's account.** ``vt login`` reads whose account the link's file is
in (``account``: the signed-in person's email, written into the file by the vibetracks.dev page that made the link)
and refuses unless the share's audience admits that person; ``vt publish`` checks it again on every push, because the
share file can change. With that, a link pasted on the wrong machine (the sister's link on Zach's laptop) publishes
nothing.

**One writer per file, online too** (PEP 0011 §1). Each push names the version this machine last wrote
(``If-Match``); a file another machine wrote since is refused, never overwritten. ``vt login`` again is the take-over.

**The pack** (``vt-pack/1``, one gzip of one JSON document): ``account``, ``share``, ``title``, ``audience`` and
``files`` (each export file by its path: text as a string, anything else ``{"base64": …}``). The files are the
export's, byte for byte, so the page online reads exactly what ``vt serve --as <share>`` shows (§6: one page
everywhere). The link lives in ``<VT_HOME>/accounts.json`` (mode 0600), never in a space: folder-sync doesn't
encrypt (§1, "No secrets in a space").
"""

from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from . import export
from . import state as vt_state

UTC = timezone.utc
APP_ID = "vibetracks"
PACK = "vt-pack/1"
STORE = "accounts.json"
STORE_SCHEMA = "vt-accounts/1"
PACK_TYPE = "application/gzip"
#: An agent link: <server>/a/<token>. https anywhere; plain http only on this machine (a dev server).
LINK = re.compile(r"^(https://[A-Za-z0-9.-]+(?::\d{1,5})?|http://(?:localhost|127\.0\.0\.1)(?::\d{1,5})?)/a/"
                  r"([A-Za-z0-9_-]{16,128})/?$")
#: The file a share is published as: <space>.<share> (ids never hold a dot, so the split is exact).
FILE_NAME = re.compile(r"^([a-z0-9][a-z0-9-]{0,62})\.([a-z0-9][a-z0-9-]{1,62})$")
TIMEOUT_S = 30
EXPIRY_WARNING = timedelta(hours=48)


class AccountError(Exception):
    """A login or publish that can't go ahead: the message says why and what to do."""


# ---------------------------------------------------------------- the binding


def admits(share: export.Share, account: str) -> bool:
    """Whether a share's audience admits the person whose account a file is in: public, or the email (or its domain)
    is in the audience. WHY (0011a, the hard gate): this is what keeps Zach's tracks out of his sister's account."""

    return share.public or share.allows_email(account)


def file_name(share: export.Share) -> str:
    return f"{share.space}.{share.id}"


def audience_of(share: export.Share) -> dict[str, Any]:
    audience = share.audience
    return {key: audience[key] for key in ("public", "emails", "domains") if key in audience}


# ---------------------------------------------------------------- the store (<VT_HOME>/accounts.json, mode 0600)


def store_path(ctx: vt_state.Context) -> Path:
    # WHY the machine's own VT_HOME (vt-mutation: the per-person store): each person's machines hold their own links,
    # so two people (or two HOMEs on one box) never publish through each other's
    return (ctx.local_dir or vt_state.config_dir()) / STORE


def read_store(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"schema": STORE_SCHEMA, "links": {}}
    if not isinstance(data, dict) or data.get("schema") != STORE_SCHEMA or not isinstance(data.get("links"), dict):
        return {"schema": STORE_SCHEMA, "links": {}}
    return data


def write_store(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    # WHY 0600 from the first byte: the file holds links that can replace the person's online files
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    if hasattr(os, "fchmod"):
        os.fchmod(fd, 0o600)  # a temp file left by a crash keeps its old mode otherwise
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def shown(url: str) -> str:
    """A link as it may be printed: the server and the first 6 characters of its token. The token is the credential."""

    match = LINK.match(url)
    return f"{match.group(1)}/a/{match.group(2)[:6]}…" if match else "a link"


# ---------------------------------------------------------------- the link (Simple Hosted Files SPEC v2.8)


class Link:
    """One file's agent link: ``GET /meta``, ``GET /content``, ``PUT /content`` with ``If-Match``."""

    def __init__(self, url: str) -> None:
        match = LINK.match(url.strip())
        if not match:
            raise AccountError("not a publish link: it looks like https://<accounts server>/a/<token> (vibetracks.dev,"
                               " Publish from a machine, makes one)")
        self.origin, self.token = match.group(1), match.group(2)
        self.url = f"{self.origin}/a/{self.token}"

    def _call(self, method: str, path: str, body: bytes | None = None,
              headers: dict[str, str] | None = None) -> tuple[int, dict[str, str], bytes]:
        request = urllib.request.Request(self.url + path, data=body, method=method,
                                         headers={"User-Agent": "vibetracks", **(headers or {})})
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_S) as answer:  # noqa: S310 - https or loopback only
                return answer.status, {k.lower(): v for k, v in answer.headers.items()}, answer.read()
        except urllib.error.HTTPError as error:
            return error.code, {k.lower(): v for k, v in (error.headers or {}).items()}, error.read()
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise AccountError(f"{self.origin} did not answer ({getattr(error, 'reason', error)}); nothing was "
                               "changed") from error

    def meta(self) -> dict[str, Any]:
        status, _headers, body = self._call("GET", "/meta")
        if status == 404:
            raise AccountError(f"the link {shown(self.url)} has expired or was revoked: make a new one on vibetracks.dev"
                               " (Publish from a machine), then run vt login <link>")
        if status != 200:
            raise AccountError(f"{self.origin} answered {status} for the link's details")
        data = _json(body)
        if not isinstance(data, dict):
            raise AccountError(f"{self.origin} answered something that is not a link's details")
        return data

    def content(self) -> tuple[int, bytes]:
        status, headers, body = self._call("GET", "/content")
        if status != 200:
            raise AccountError(f"{self.origin} answered {status} for the file behind {shown(self.url)}")
        return int(headers.get("x-version") or 0), body

    def push(self, data: bytes, base: int) -> dict[str, Any]:
        status, _headers, body = self._call("PUT", "/content", data,
                                            {"If-Match": f'"{base}"', "Content-Type": PACK_TYPE})
        answer = _json(body)
        if status == 200 and isinstance(answer, dict):
            return answer
        error = (answer or {}).get("error") if isinstance(answer, dict) else None
        code = error.get("code") if isinstance(error, dict) else None
        if status == 404:
            raise AccountError(f"the link {shown(self.url)} has expired or was revoked: make a new one on vibetracks.dev"
                               " (Publish from a machine), then run vt login <link>")
        if code == "conflict" or status == 409:
            # WHY refuse, never "ours on top": one writer per file (PEP 0011 §1); two machines publishing one share would
            # flip the page between their two bundles
            raise AccountError("the file was written online since this machine last published it: another machine "
                               "publishes this share too. Keep one writer; to make this machine the writer, run "
                               "vt login <link> again")
        if code == "too_large" or status == 413:
            limit = error.get("maxFileBytes") if isinstance(error, dict) else None
            raise AccountError(f"the pack is {len(data) / 1e6:.1f} MB, over this account's file limit"
                               f"{f' ({limit / 1e6:.0f} MB)' if isinstance(limit, (int, float)) else ''}: lower the "
                               "share's include.evidence (summary is the smallest)")
        if code == "locked" or status == 423:
            raise AccountError("the file is view-only on the account's free plan: free a file or upgrade, then publish")
        if code == "storage_full" or status == 507:
            raise AccountError("the account's storage is full")
        if code == "read_only" or status == 403:
            raise AccountError("this is a read-only link: make an Edit link on vibetracks.dev")
        if status == 429:
            raise AccountError("too many pushes through this link in a minute: wait, then publish once")
        message = error.get("message") if isinstance(error, dict) else None
        raise AccountError(f"{self.origin} refused the push ({status}{f': {message}' if message else ''})")


def _json(data: bytes) -> Any:
    try:
        return json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None


def read_pack(data: bytes) -> dict[str, Any] | None:
    """A ``vt-pack/1`` file's document, or None when the bytes are not one."""

    try:
        text = gzip.decompress(data)
    except (OSError, EOFError, gzip.BadGzipFile):
        return None
    doc = _json(text)
    return doc if isinstance(doc, dict) and doc.get("schema") == PACK else None


# ---------------------------------------------------------------- the pack


def pack_of(share: export.Share, built: export.Built, account: str) -> dict[str, Any]:
    files: dict[str, Any] = {}
    for path, data in sorted(built.files.items()):
        if Path(path).suffix.lower() in export.TEXT_TYPES:
            try:
                files[path] = data.decode("utf-8")
                continue
            except UnicodeDecodeError:
                pass
        files[path] = {"base64": base64.b64encode(data).decode("ascii")}
    return {"schema": PACK, "account": account, "share": share.key,
            "title": share.data.get("title") if isinstance(share.data.get("title"), str) else None,
            "audience": audience_of(share), "files": files}


def pack_bytes(pack: dict[str, Any]) -> bytes:
    # WHY mtime 0: the same pack gives the same bytes, so the server's identical-bytes check sees an unchanged pack
    return gzip.compress(json.dumps(pack, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), mtime=0)


def content_hash(pack: dict[str, Any]) -> str:
    """The pack's hash without the compute time (bundle.json's ``generated_at``). WHY: a pass that changed nothing but
    the clock must not push a new version (§3: a file is rewritten only when its content changes)."""

    files = dict(pack["files"])
    bundle = _json(files["bundle.json"].encode("utf-8")) if isinstance(files.get("bundle.json"), str) else None
    if isinstance(bundle, dict):
        bundle.pop("generated_at", None)
        files["bundle.json"] = json.dumps(bundle, sort_keys=True)
    return hashlib.sha256(json.dumps({**pack, "files": files}, sort_keys=True).encode("utf-8")).hexdigest()


def scan_envelope(built: export.Built, pack: dict[str, Any]) -> list[dict[str, str]]:
    """The leak scan over what the pack adds around the export's (already scanned) files: its share, title and
    audience. Defence in depth: none of it may carry a path, a machine's id or name, or a session id. ``account`` is
    left to :func:`admits`: it is the account owner's own address, in their own account."""

    envelope = {k: v for k, v in pack.items() if k not in ("files", "account")}
    probe = export.Built(built.share, {"pack.json": json.dumps(envelope, ensure_ascii=False).encode("utf-8")})
    return export.scan(probe, built.secrets or export.Secrets())


# ---------------------------------------------------------------- the verbs


def _share_for(ctx: vt_state.Context, key: str) -> export.Share:
    shares, _problems = export.load_shares(ctx)
    space, _, sid = key.partition("/")
    found = [s for s in shares if s.space == space and s.id == sid]
    if not found:
        raise AccountError(f"this machine has no share {key} (a share is <space>/shares/<id>.yaml on the space's "
                           "writer host)")
    share = found[0]
    if not export.is_writer(ctx, share):
        raise AccountError(f"this machine is not the writer of space {share.space}: a share is published from its "
                           "writer host (vt space set-writer)")
    return share


def login(ctx: vt_state.Context, url: str) -> dict[str, Any]:
    link = Link(url)
    meta = link.meta()
    if meta.get("app") != APP_ID:
        raise AccountError(f"this link is for a file of another app ({meta.get('app')!r}), not Vibe Tracks")
    if meta.get("mode") != "edit":
        raise AccountError("this is a read-only link: a machine needs an Edit link to publish (vibetracks.dev makes one)")
    named = FILE_NAME.match(str(meta.get("name") or ""))
    if not named:
        raise AccountError(f"the link's file {meta.get('name')!r} is not named <space>.<share>")
    key = f"{named.group(1)}/{named.group(2)}"
    share = _share_for(ctx, key)
    version, data = link.content()
    held = read_pack(data)
    account = held.get("account") if held else None
    if not isinstance(account, str) or "@" not in account:
        raise AccountError(f"the file {meta.get('name')} is not a Vibe Tracks publish file (no account in it): make the"
                           " link from vibetracks.dev's Publish from a machine")
    if held.get("share") not in (None, key):
        raise AccountError(f"the file {meta.get('name')} holds share {held.get('share')!r}, not {key}")
    if not admits(share, account):  # vt-mutation: the account binding at login
        raise AccountError(f"this link's file is in {account}'s account, and share {key} is not shared with "
                           f"{account} (its audience: {json.dumps(audience_of(share))}). Publishing it there would show "
                           "it to someone it wasn't shared with: nothing was changed")
    path = store_path(ctx)
    store = read_store(path)
    store["links"][key] = {"url": link.url, "origin": link.origin, "file": meta["name"], "account": account,
                           "expires": meta.get("expiresAt"), "version": version or int(meta.get("version") or 0),
                           "sha": None}
    write_store(path, store)
    return {"share": key, "account": account, "server": link.origin, "file": meta["name"],
            "expires": meta.get("expiresAt"), "store": str(path)}


def _expiry_note(expires: Any, now: datetime) -> str | None:
    if not isinstance(expires, str):
        return None
    try:
        when = datetime.fromisoformat(expires.replace("Z", "+00:00"))
    except ValueError:
        return None
    if when - now <= EXPIRY_WARNING:
        return (f"the link expires at {expires}: make a new one on vibetracks.dev (Publish from a machine) and run "
                "vt login <link> before then")
    return None


def publish(ctx: vt_state.Context, names: list[str] | None = None, dry_run: bool = False) -> list[dict[str, Any]]:
    path = store_path(ctx)
    store = read_store(path)
    links = store["links"]
    keys = sorted(links)
    if names:
        wanted = []
        for name in names:
            hits = [k for k in keys if k == name or k.split("/", 1)[1] == name]
            if len(hits) != 1:
                raise AccountError(f"no linked share {name!r} on this machine (linked: {', '.join(keys) or 'none'}); "
                                   "vt login <link> links one")
            wanted.append(hits[0])
        keys = wanted
    rows = []
    for key in keys:
        entry = links[key]
        row: dict[str, Any] = {"share": key, "account": entry.get("account"), "server": entry.get("origin")}
        try:
            share = _share_for(ctx, key)
            account = str(entry.get("account") or "")
            if not admits(share, account):  # vt-mutation: the account binding at publish
                raise AccountError(f"share {key} is no longer shared with {account}, whose account this link writes "
                                   "to: nothing was sent (vt logout --share forgets the link)")
            built = export.build(ctx, share)
            if built.findings:
                row.update(status="refused", findings=built.findings,
                           text=f"the leak scan found {len(built.findings)} problem(s); nothing was sent")
                rows.append(row)
                continue
            pack = pack_of(share, built, account)
            findings = scan_envelope(built, pack)
            if findings:
                row.update(status="refused", findings=findings, text="the pack's own fields failed the leak scan")
                rows.append(row)
                continue
            data = pack_bytes(pack)
            digest = content_hash(pack)
            row.update(files=len(pack["files"]), bytes=len(data), notes=built.notes)
            if dry_run:
                row.update(status="dry run", text=f"would push {len(data) / 1024:.0f} KB")
                rows.append(row)
                continue
            link = Link(entry["url"])
            meta = link.meta()
            if meta.get("app") != APP_ID or meta.get("name") != entry.get("file") or meta.get("mode") != "edit":
                raise AccountError("the link now points at another file or mode: run vt login <link> again")
            entry["expires"] = meta.get("expiresAt")
            head = int(meta.get("version") or 0)
            if digest == entry.get("sha") and head == entry.get("version"):
                row.update(status="unchanged", text="nothing changed since the last publish; nothing was sent")
            else:
                answer = link.push(data, int(entry.get("version") or 0))
                entry["version"] = int(answer.get("version") or head)
                entry["sha"] = digest
                row.update(status="done", version=entry["version"],
                           text=f"pushed {len(data) / 1024:.0f} KB as version {entry['version']}"
                                + (" (the same bytes: no new version)" if answer.get("unchanged") else ""))
            note = _expiry_note(entry.get("expires"), ctx.now.astimezone(UTC))
            if note:
                row["warning"] = note
            write_store(path, store)
        except AccountError as error:
            row.update(status="refused", text=str(error))
        rows.append(row)
    return rows


def logout(ctx: vt_state.Context, names: list[str] | None = None) -> list[str]:
    path = store_path(ctx)
    store = read_store(path)
    keys = sorted(store["links"])
    gone = [k for k in keys if not names or k in names or k.split("/", 1)[1] in names]
    for key in gone:
        store["links"].pop(key, None)
    write_store(path, store)
    return gone


# ---------------------------------------------------------------- the commands


def _common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--json", action="store_true", help="one JSON document on stdout")
    parser.add_argument("--config", type=Path, help="config.toml (default: $VT_HOME or ~/.vibetracks)")
    parser.add_argument("--now", help="compute as of this RFC 3339 time (tests, replays)")
    parser.add_argument("--host-id", help="this machine's id (default: ~/.folder-sync/host.json)")


def _context(args: argparse.Namespace, verb: str) -> vt_state.Context:
    ctx = export.context(args.config, args.now, args.host_id)
    if ctx.host is None:
        raise AccountError(f"vt {verb}: no machine id (~/.folder-sync/host.json); run vt init")
    return ctx


def _say(row: dict[str, Any]) -> str:
    text = f"vt publish {row['share']}: {row['status']} · {row.get('text', '')}"
    lines = [text]
    for finding in row.get("findings") or []:
        lines.append(f"  {finding['file']}: {finding['kind']}: {finding['what'][:120]}")
    for note in row.get("notes") or []:
        lines.append(f"  note: {note}")
    if row.get("warning"):
        lines.append(f"  warning: {row['warning']}")
    return "\n".join(lines)


def login_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vt login", description="Bind this machine to one share's file in your "
                                     "account online, through the publish link vibetracks.dev made (PEP 0011a).")
    parser.add_argument("link", help="the publish link: https://<accounts server>/a/<token>")
    _common(parser)
    args = parser.parse_args(argv)
    try:
        done = login(_context(args, "login"), args.link)
    except AccountError as error:
        print(f"vt login: {error}", file=sys.stderr)
        return 1
    if args.json:
        sys.stdout.write(json.dumps(done, indent=1) + "\n")
    else:
        print(f"vt login: this machine now publishes {done['share']} into {done['account']}'s account "
              f"({done['server']}, file {done['file']}; the link expires {done['expires']}). Run vt publish.")
    return 0


def publish_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vt publish", description="Publish each linked share's export into its "
                                     "person's account online (PEP 0011a): the export vt export builds, packed.")
    parser.add_argument("--share", action="append", default=[], metavar="ID", help="one linked share (<space>/<id> "
                        "or <id>; default: every share this machine has a link for)")
    parser.add_argument("--dry-run", action="store_true", help="build, scan and pack; send nothing")
    _common(parser)
    args = parser.parse_args(argv)
    try:
        rows = publish(_context(args, "publish"), args.share, args.dry_run)
    except AccountError as error:
        print(f"vt publish: {error}", file=sys.stderr)
        return 1
    if args.json:
        sys.stdout.write(json.dumps({"published": rows}, indent=1, ensure_ascii=False) + "\n")
    elif not rows:
        print("vt publish: no share is linked on this machine. On vibetracks.dev: sign in, Publish from a machine, "
              "then run the vt login line it gives you here.")
    for row in rows if not args.json else []:
        print(_say(row), file=sys.stderr if row["status"] == "refused" else sys.stdout)
    return 1 if any(r["status"] == "refused" for r in rows) else 0


def logout_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vt logout", description="Forget this machine's publish links (PEP 0011a). "
                                     "Revoke them online too: your account page, Agent links.")
    parser.add_argument("--share", action="append", default=[], metavar="ID", help="one share (default: every link)")
    _common(parser)
    args = parser.parse_args(argv)
    try:
        gone = logout(_context(args, "logout"), args.share)
    except AccountError as error:
        print(f"vt logout: {error}", file=sys.stderr)
        return 1
    if args.json:
        sys.stdout.write(json.dumps({"forgotten": gone}) + "\n")
    else:
        print(f"vt logout: forgot {len(gone)} link(s) on this machine ({', '.join(gone) or 'none'}). They still work "
              "until they expire: revoke them on your account page (Agent links).")
    return 0


if __name__ == "__main__":
    raise SystemExit(publish_main())
