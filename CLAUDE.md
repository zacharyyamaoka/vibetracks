# Vibe Tracks: notes for agents

Vibe Tracks is a standalone app: `vt serve` is the whole of it, the page and its API, over the bundle `vt state`
writes. Read `README.md` and PEP 0010 / 0011 (`docs/peps/`) before changing behaviour.

The gate (fixtures only; give the run its own temp dir):

```bash
TMPDIR=<your scratch>/tmp PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -q -p no:cacheprovider tests
npm --prefix storybook test
```

## Where a landing goes: `dev`, never `origin`

Land on local `main`, then push the private dev line only: `git push dev main` and
`git push dev main:claude/vibetracks-contracts` (its default branch). **Never push to `origin`**
(github.com/zacharyyamaoka/vibetracks, public): it stays at its Oct 14 tip because the history since has private paths.
Cutting a clean public history is Zach's call, not a landing step.

WHY (2026-11-25): lanes briefed to "push origin main" published 421 private commits to the public repo for six hours
before it was caught. Public `main` was forced back to `7f59d24`; the published tips are tagged locally as
`archive/origin-main-overpush-2026-11-25` and `archive/origin-vt-win-ci-2026-11-25`. The rule had lived only in the
vault's integration-queue note, which no lane read.

## Principle #1: parity

Zach, 2026-10-30: "as a human I can do everything that AI can do, and that the AI can do everything the human can do."
Every write has a CLI verb and a page control, and a person can do it in the plain file too (PEP 0020). A new verb, flag,
`act/*` key or `data-act` goes in `vibetracks/core/parity.py` with its other half, or with its reason in writing;
`tests/test_parity.py` fails otherwise. A page's views are the same rule with no verb in between: `<space>/views/feedback.base` is plain
text, a drag on the page rewrites it (`act/base`) and a hand edit shows on the page within a tick (`core/viewfiles.py`).

## Release channels (Stable / Preview)

The dock icon is the stable-preview-switcher runtime (`sps`, `/home/bam/stable_preview_switcher`; its
`docs/CONTRACT.md` is the interface). This repo holds only `stable-preview.json` and `vibetracks/views/release_channels.py`.

- **Stable**, `http://127.0.0.1:4394/`: the runtime's Stable server. Every path except `/__sps/*` is forwarded to the
  pinned release's own `vt serve` on 4395, so the page and the API both come from the release.
- **Preview**, `http://127.0.0.1:4396/`: `vt serve` itself, from the main checkout, restarted whenever its Python
  changes.
- **Lanes**: `sps dev` in a worktree runs the Preview command there, on a port in 4390-4393.

Never start anything on 4394-4397, and never run `sps promote`, `sps rollback` or `sps install-desktop` against the
real state: they change what Zach uses. A change to the channels is proved in a scratch clone where the branch is
`main`, with `SPS_STATE_HOME`, `SPS_PORTS` (every port), `SPS_NO_WINDOW=1` and
`SPS_RUNTIME=/home/bam/stable_preview_switcher/python/sps.py` (the runtime's skill, step 3).

### `stable-preview.json`, key by key (JSON has no comments)

- **`app`, `name`, `icon`, the ports 4394 and 4396**: unchanged since the channels first existed, so the dock entry,
  its icon, the window class and Zach's muscle memory stay the same. `sps install-desktop` writes the same entry.
- **`stable.processes[serve]`**: `/usr/bin/python3 -m vibetracks.views serve --port 4395`, run by the runtime from the
  release's `source/` (its working directory), so `-m` imports the release's own `vibetracks` and its bundled
  adapters. It serves the owner bundle and keeps it current while it runs (the tick: ingest, apply, state), exactly as
  a `vt serve` started by hand. WHY `/usr/bin/python3`: the dock and a terminal must run the same interpreter, and it
  has the one dependency (PyYAML).
- **`stable.proxy: {"/": "serve"}`**: the whole page goes through vt serve, never a copied static page. WHY: the page
  carries this launch's token (`<meta name="vt-token">`), which only vt serve can write into it; a static copy would
  have no token and every `POST act/*` would be refused. The runtime's Stable server still answers `/__sps/*` itself
  and adds the chip and the release meta to the page it forwards (CONTRACT §10.12).
- **`stable.build` / `stable.output`**: an empty `.sps-site`. The runtime requires a site; with everything proxied it
  is never read. The release id still changes with the source (a release with processes keeps and hashes its source).
- **`VT_SERVE_PAGE_ORIGINS`** (on `serve` only): the Stable server forwards with `Host` rewritten to 4395, so the
  page's `Origin` is `http://127.0.0.1:4394`, not vt serve's own. vt serve accepts the loopback origins named here,
  and only while the runtime runs it as Stable on that port (`release_channels.page_origins`). The token and the Host
  check are unchanged.
- **`preview.command`**: vt serve itself is Preview's web server, so it does the three duties of a non-Vite Preview
  server (CONTRACT §10.7) in `release_channels.py`: `/__sps/*` to `sps api`, the runtime's `chip.js`, and the chip tag
  in its page. Only while the runtime runs it as Preview or a lane on the port it gave it (`SPS_CHANNEL`, `SPS_PORT`);
  run any other way, nothing changes. WHY the port too: a re-run's suites and the `vt serve` a spec run starts inherit
  the runtime's variables, and they must behave exactly as from a terminal.
- **`preview.watch`**: `vibetracks/**/*.py`, `vt_adapters/**/*.py` and `schemas/*.json` (the schemas are cached after
  the first read). The runtime restarts Preview when a merge changes them (CONTRACT §10.11). The page's own files
  (`vibetracks/home/static/`) are read on every request and need no restart. Anchored patterns, so the watcher never
  walks `reports/` or `storybook/node_modules`.
- **`{env.VT_SERVE_TICK}`**: `--tick` on Preview (`preview.env`), `--no-tick` on a lane (`lanes.env`). WHY: an agent's
  lane must never ingest into the synced event log, apply note edits, or write the owner bundle with work in
  progress. A lane shows the owner bundle as Stable and Preview compute it; to show a lane's own computation, run
  `vt state --out <dir>` and `vt serve --bundle <dir> --no-tick` there.
- **`PYTHONUNBUFFERED`** on both channels: the process logs (`<state>/run/*/*.log`) get each line as it is printed.
  Both channels name it because the runtime removes every key a config names from what it passes down.
- **`snapshot.exclude`**: `tests/`, `reports/`, `docs/`, `features/`, `storybook/`, the root `site/` (vibetracks.dev's
  landing page, which only `worker/build_app.py` reads) and the root `README.md`,
  `CLAUDE.md` and `Project.vibetrack`. The release never reads them (the spec runner reads features from the repo's
  own checkout), so a commit that touches only them does not make the chip say "Stable is behind".
- **`chip`**: bottom-right, Zach's pick. `avoid` names the run panel's bottom dock, which the page no longer has (the
  panel docks right), so it matches nothing today and the chip sits 6 px above the corner. Measured on Home, a track
  page, Agents and Spec at 1400x900 and 1280x720: it covers only the last visible row of a scrolling list, never fixed
  chrome.
- **PATH** is not set: the channels inherit the starter's, as before, so a re-run finds `uv`, `node` and `git`.

### Open: both channels tick the one owner bundle

Stable and Preview each run vt serve over `~/.vibetracks/bundle`, and each ticks it. Ingest takes the host's lock,
so the synced files keep one writer at a time. But when Preview's state code differs from Stable's, the bundle
holds whichever computed last, so both pages can alternate between the two versions' numbers. This is vt serve's
contract (one owner bundle per machine); the fix is a vt serve option that computes a channel's state into its own
bundle, which is a contract change for Zach to take.

@AGENTS.md
