# Vibe Tracks

**Vibe Tracks computes, from files, whether each work track is moving, improving and waiting on you.**

A track is a Markdown note plus, optionally, a folder of measurements that the work's own code writes, and a track
can have sub-tracks: that is the whole model (one concept, a track: PEP 0011 §14). Agents' logs are read
through adapters. `vt state` folds all of it into one computed `state.json`, and every view, from the page to an export,
only reads that file.

**The test of the scope:** adding a track takes zero app commits. Vibe Tracks defines the file contracts, and
everything else implements them ([PEP 0010](docs/peps/0010-scope-files-in-state-out.md),
[PEP 0011](docs/peps/0011-file-contracts.md)).

## Install

One line, given [uv](https://docs.astral.sh/uv/):

```bash
uvx vibetracks install
```

It runs, in order: `uv tool install vibetracks`; `vt init` (your config, this machine's id and your home space folder);
`vt doctor` (which agents, adapters and folder-sync it finds); and `vt service install` (a systemd user unit, a
launchd agent, or a Task Scheduler at-logon task) that keeps `vt service run` going. On a cloud VM, add `--no-service`
and run `vt tick` at a session's start and end.

Without uv, the same installer from one line:

```bash
curl -LsSf https://vibetracks.dev/install.sh | sh
```

```bat
cmd /c "cd /d %USERPROFILE% && curl.exe -fsSLo vt-install.cmd https://vibetracks.dev/install.cmd && vt-install.cmd"
```

The second line is for Windows: paste it into cmd.exe or PowerShell 5.1. It keeps everything under
`%USERPROFILE%\.vibetracks`.

**Not published yet.** Nothing is on PyPI or vibetracks.dev until the public history is cut (PEP 0011 §9, N8). Until
then, install from a checkout (`<checkout>` is its absolute path):

```bash
uvx --from <checkout> vibetracks install --from <checkout>
```

`install/install.sh` and `install/install.cmd` take the same source through `VT_INSTALL_FROM`.

## The scope card

| Vibe Tracks does | Vibe Tracks does not |
|---|---|
| Keep a registry of tracks as files: a track is a note, `tracks/<id>.md` (`vt-track/1`) | Sync files across machines: that is folder-sync's job, a separate tool that shares one file with it (`host.json`) |
| Take in activity through adapters: one per agent, each turning that agent's logs into one neutral event log (`vt-event/1`); the core never names an agent | Run, launch or steer agents |
| Compute state: `vt state` is a pure function, files in, `state.json` out (`vt-state/1`) | Hold a number typed by hand: producers measure (`vt-kpi/1`) |
| Show state: the page from `vt serve`, a static export, an Obsidian Base; each reads the bundle only | Act as a ticket tracker: issues are filed by producers (`vt-issue/1`) and both their states are computed, never typed or moved ([PEP 0016](docs/peps/0016-issue-tracker.md)); a person types feedback (two boxes, words and pictures) and it gets the same computed states ([PEP 0018](docs/peps/0018-feedback.md), [PEP 0020](docs/peps/0020-feedback-media-parity.md)); a spec item's result and an iteration's verdict are computed from what was measured, never typed ([PEP 0019](docs/peps/0019-black-box-design.md)) |
| Re-run a track's declared checks: it launches them, the runner writes the results, the core reads them | Contain any repo's code or data; count tokens itself; store prompts, transcripts or code (a mined feedback row keeps the person's own sentence and a link to it, PEP 0020) |

### Layers

| Layer | What | Where |
|---|---|---|
| Core | the contracts, `vt state`, `vt check`, ingest, apply, export; stdlib Python plus PyYAML; no network, no agent names, no absolute paths, no code of the work it tracks | `vibetracks/core` |
| Adapters | `vt-adapter-claude-code`, `vt-adapter-codex`: each prints `vt-event/1` lines and a status line; `vt-adapter-notes`: what a person typed into a vault, for `vt feedback mine` (off until `[feedback.notes] vault` names one) | `vt_adapters/` (shipped as console scripts; the core never imports them) |
| Views | `vt serve` (the page and its side panel), `vt export`; they read the bundle only, never recompute | `vibetracks/views`, `vibetracks/home/static` |
| Data | track notes, producer folders, the event log, records, shares | a space, `~/vt/<space>/`, kept in step by folder-sync, never in git |

## Files in, state out

People **declare** (notes, `space.yaml`, shares), producers **measure** (`vt-kpi/1` folders, `needs.jsonl`), adapters
**observe** (`vt-event/1`, `vt-live/1`), and people and agents **say** things (`vt-record/1`). `vt state` folds them
into a bundle: `bundle.json`, `state.json` and one `tracks/<id>.json` per track. What was said never becomes what was
measured: the state word, the KPIs and the headline come from events, live files and producer files only.

```
~/vt/<space>/                     one space = one folder-sync project
  space.yaml  tracks/<id>.md      written by the space's writer machine only
  producers/<name>/               vt-kpi/1 (+ needs.jsonl), written by the work's own code
  events/<host>/<day>.jsonl       vt-event/1, written by `vt ingest` on that host
  records/<host>/<day>.jsonl      vt-record/1: answers, claims, memory, feedback, spec items, what syncs
  feedback/*.md                   one Markdown note per row of the feedback registry, unless config names a folder (PEP 0023)
  spec/<track>.csv                the same for its spec items
  attachments/<hash>.<ext>        images and video, stored once, rows name them
  shares/<id>.yaml  exports/<id>/ view-only shares and their exports
~/.vibetracks/                    this machine only: config.toml, live.json, spool/, bundle/
```

Every contract is a JSON Schema in [`schemas/`](schemas/); `vt check` validates a space against them.

## Commands

| | |
|---|---|
| Set up | `vt init`, `vt doctor`, `vt space join <path> --writer <machine>`, `vt space set-writer <machine>`, `vt service install` |
| Plumbing (stable `--json`) | `vt state`, `vt check [--strict] [--summary] [--publishable]`, `vt ingest`, `vt apply`, `vt export`, `vt tick` (one pass of all four), `vt spec run` |
| Views | `vt serve` (loopback only; `--as <share>` shows a share exactly as its audience will), `vt export`, `vt share apply` |
| Briefs and memory | `vt brief [<track>]` (where a track stands and its next leg), `vt bind`, `vt claim`, `vt remember`, `vt agents-md` |
| Decisions and notes | `vt answer`, `vt answers --json`, `vt set`, `vt accept`, `vt reject`, `vt ack`, `vt new <space> <id> --title …` |
| Boxes are the tracks ([PEP 0024](docs/peps/0024-boxes-are-the-tracks.md), [PEP 0026](docs/peps/0026-new-track-makes-a-box.md)) | `vt new "<title>" [--parent <track>] [--dir] [--from <track>] [--publish [--public]]` (a new box from blackbox_agent's `blackbox new`, one first commit; GitHub only with `--publish`, private unless `--public`), `vt add <folder \| git url> [--parent]`, `vt tree list\|move\|pin\|aliases\|archive\|section\|remove …`, `vt tree discover [--add]` (boxes on this machine the tree does not list; vt serve lists a new one by itself, [PEP 0032](docs/peps/0032-vibe-tracks-finds-the-boxes.md)) |
| Black-box design ([PEP 0019](docs/peps/0019-black-box-design.md), [PEP 0020](docs/peps/0020-feedback-media-parity.md)) | `vt feedback [<track>] add\|edit\|withdraw\|restore\|file\|history` (one Markdown note per row, [PEP 0023](docs/peps/0023-feedback-is-a-folder-of-notes.md); `[feedback] folder` in config.toml names the folder), `vt feedback migrate --to <folder> [--dry-run]` (turns the older rows into notes), `vt feedback mine [--dry-run]` (finds feedback in what you said to your agents), `vt spec <track> add\|edit\|defer\|activate\|withdraw\|repeat\|conflict\|list\|file` (a requirement: shall or should, how it is verified, where it came from), `vt iteration <track> add\|edit\|withdraw\|list` (a candidate; its verdict is computed) |
| Releases ([PEP 0034](docs/peps/0034-release-register.md); recipe: [How to release a package](docs/how-to/release-a-package.md)) | `vt release add --subassembly … --version … --gate … --evidence … --rerun …` (one note per release; a version that has a note is refused), `vt release list`, `vt release check [--repo <path>]…` (is the register still true: every note reads, its commit and tag resolve, no release tag without a note; exit 1 on any finding, writes nothing) |

A track uses its repository README title. In its sidebar menu, **Edit aliases** adds alternate names for Ctrl+K search.
The CLI equivalent is `vt tree aliases <track> "First alias" "Second alias"`. Existing sidebar labels are searchable aliases.
[Watch the alias search and editor](/reports/track-aliases-2026-11-27.html).

`vt <command> --help` says what each takes. Every verb works the same for an agent as for a person (PEP 0011 §16):
vt stamps who ran it, and the record and the page say "by agent" where it was one. **Principle #1** (PEP 0020): every write
has a CLI verb and a page control; a row of feedback is a Markdown note (PEP 0023) and a spec item a line in a plain CSV file, both
a person can edit with no tool; a hand edit reaches the page within a tick, and a bad one is named, never lost.

From an agent chat's box checkout or linked worktree, `vt bind --box . --peers --json` registers the current session
and returns the observed active peers on that track. Use their native session messaging to introduce your intended lane.

## Start a new track with an agent

The installed `/vibetrack` skill gives Codex and Claude Code the same onboarding checklist. The agent starts with
the request, attachments and chat context available in the session. It checks the vault including imported Sources,
existing tracks and related repository history, then researches online primary sources. The track records the request
and the meaning of any references to the chat or attachments. It links the evidence, decisions and active sprint from
`AGENTS.md`. A [worker brief](agent/claude/vibetrack/references/new-track.md#dispatch-a-worker) gives each delegate a
scoped assignment and the exact evidence to return.
Before freezing the ruler it shares three ways to define success with gates, the five most influential source lessons,
and its working choice in chat. It keeps working, shares at least ten ordered experiments and three measurable sprint
goals, and works the selected one. The creating session binds to the box and continues through successive
milestones until it verifies the track's success criteria, reaches the user's requested boundary, or exhausts the
authorized paths forward. The choices and rationale live in **Black box → Analysis → New Track Report**.
The same review is available as HTML from the dashboard switcher. [Onboarding checklist](agent/claude/vibetrack/references/new-track.md) ·
[Review source](reports/vibetrack-onboarding.html) ·
[Local walkthrough](http://127.0.0.1:38205/37b5e19c4eff9778335bf108ae53404df5698f47/reports/vibetrack-onboarding.html)

`vt create` and the sidebar’s **New track → Create** make the local scaffold. Run `/vibetrack <track-id>` to fill it in
or resume interrupted onboarding in the same registered box. Run `vt check` from that track's folder or use
`vt check --onboarding` for all newly created local tracks.
The linter checks for a committed Analysis entry titled **New Track Report**, with a local visual in each format.
New registrations also require 3 success proposals, at least 5 prior-art entries,
at least 10 ideas, 3 sprint goals, and a selected proposal and sprint in the HTML report. The latest report contract
also follows the ideas into the committed `ideas.md` queue and checks the selected goal note with the same format
reader used by Goals. Its due time must be after its set time and within seven days. For new tracks the check also
resolves the selected sprint's criteria against the committed objective, gates, dev diagnostics, goal measurements
and spec. Each prior-art entry needs a visible citation, with at least five distinct sources across the report.
Citations can point to original web pages or files committed under `site/` for offline review. The linter checks
external link structure locally. The agent verifies the external sources during research. Earlier registrations
keep their original checks. New tracks also need a committed dashboard switcher entry for the full HTML review.
A missing or invalid report fails the next check at or after 24 hours by default. Set
`report_after_hours` under `[onboarding]` in the local Vibe Tracks `config.toml` to change the grace period.

## The page

`vt serve` serves the owner bundle on loopback: Home, Review, Feedback (PEP 0016, 0018), and each track's Overview, Results, Spec, Activity,
Agents, Auditor, Reports and Feedback, with the side peek and the run panel. It is display only: the browser never folds events
or computes a state word. Controls follow the bundle's capabilities, so an export shows the same page with no
Stop, re-run, rename or Accept; they are absent, not greyed out. [`docs/VIEWS.md`](docs/VIEWS.md) is the view set, one
view per pick.

The owner sidebar supports dragging tracks across sections and into parents. [See the sidebar walkthrough](reports/sidebar-reordering-2026-11-25.html).

Package-backed Blackbox dashboards update together when a newer local Blackbox builder is available. [Site version parity](docs/peps/0028-a-box-opens-on-its-own-site.md#13-amendment-2026-11-25-every-blackbox-dashboard-uses-the-current-package) · [Copy for AI verification](reports/blackbox-site-versions-2026-11-25.html)

Local Blackbox workspaces include **Files** and **Skills**. Browse the displayed commit, read the agent overview, and open skill instructions and their supporting files. [Workspace walkthrough](reports/agent-context-2026-11-27.html) · [Five Agent Context proposals](reports/agent-context-proposals-2026-11-27.html)

## Develop

```bash
python3 -m pytest -q tests
```

That is the gate, and it runs fixtures only. Tests that read this machine's real data (live agent sessions, a
loop's own folders, a stored snapshot) live in `tests/live/`, a separate suite outside the gate:

```bash
VT_LIVE=1 python3 -m pytest -q tests/live
```

The page's parts are built and checked in Storybook, on synthetic fixture bundles: `npm --prefix storybook test`. The
golden spaces in `fixtures/spaces/` pass `vt check --strict`.

Vibe Tracks is a standalone app: `vt serve` is the whole of it, page and API. On the maintainer's machine it also
runs as Stable / Preview release channels (`stable-preview.json`, read by the stable-preview-switcher runtime);
[`CLAUDE.md`](CLAUDE.md) says what each channel runs and why.

[Dashboard switching benchmark and capture](reports/dashboard-revisits-2026-11-25.html) · [First-open architecture and benchmarks](reports/dashboard-first-open-2026-11-25.html)

## Status

Version 0.4.0, on the PEP 0011 branch. Built: the contracts and `vt check`, `vt state`, both adapters, spaces and
ingest, the record verbs and `vt brief`, the page and `vt serve`, view-only shares with `vt export`, and packaging.
Not yet: `vt status` (a terminal reader of the bundle), publishing (N8), and removing the Aug 25 panel and the git
share, which wait on their own steps (PEP 0011 §9). Until then, `vibetracks serve`, `init` and `new` under the old
name are still the Aug 25 panel's; `vt` is always PEP 0011's.
