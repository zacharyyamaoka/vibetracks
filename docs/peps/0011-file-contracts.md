---
type: decision
id: "0011"
title: "The file contracts: track, event, state; sharing, briefs and memory"
package: vibetracks
status: proposed
date: 2026-10-20
tags: [decision]
---

# 0011 — The file contracts: track, event, state; sharing, briefs and memory

- **Status:** proposed 2026-10-20 (final after the verify pass). It fills in PEP 0010's interface table and corrects one row of it (§3).
  **Amended 2026-10-25 (§14): one concept, a track.** There is no project any more: a track can have sub-tracks, and a
  top-level track is a track like any other (its page, its row, its memory). Where the text below still says project, §14 governs.
  **Amended 2026-10-26 (§15): an agent may add a track.** Its new track is written without an accept; the page says an
  agent added it, and a reject archives it.
  **Amended 2026-10-26 (§16): agents have no limitations.** Every verb works the same for an agent as for a person;
  `by` records which one did it. There are no person-only verbs and no proposals; where the text below says otherwise,
  §16 governs.
  **Amended by 0020 (2026-10-30):** a space also holds `feedback/<track>.csv`, `spec/<track>.csv` (each machine's raw file) and
  `attachments/` (images and video, stored once); `vt-record/1` gains the type `relation`.
- **Builds on:**
  - 0010: the scope;
  - 0005 and its addenda: `vt-kpi/1`, kept, with five optional fields added;
  - 0006: tabs, the side peek, the README;
  - 0007 and 0009: the spec runner; the tree is the spec;
  - 0008: projects are top-level rows (superseded by §14: a top-level track is a row like any other);
  - 0003: another machine is "as of", never live.
- **Zach's picks it implements (Oct 20):**
  - **Do now:** P1, P2, P3 with per-project memory, P4, P6 as display only, P7, P8. In his words for P3: "the agent is the engine, Vibe Tracks is the driver (and you the human set the destination)".
  - **Later:** P9.
  - **Not P5:** no separate allowlisted page; the page looks the same everywhere. Instead, tracks are shared between people, and public company dashboards are easy to make.
  - **Not P10.**
  - The research note's Q1–Q9 keep their defaults, except where a pick overrides one (§13). New questions are N1–N12, in the handoff.
- **What this PEP is:** v1, the part that can ship and be tested now. The parts that only make sense with a second person or with folder-sync's per-person keys are listed in §12 and wait for an addendum (0011a). WHY: a contract nobody can exercise yet is the part most likely to be wrong (verify pass, lens "sharing and scope").
- **Evidence:** the 14 schema files in `schemas/` pass 221 checks: 4 real producer folders (6.8k lines, 0 invalid); today's 12 notes (every old note refused, every migrated note accepted) and the project notes made from the 5 descriptors; 27 real needs items from two loops, which all validate and whose computed groups equal today's `needs.py` for every item it lists (20), with the same waiting-on-you and blocking counts; and hand-built cases, most of them mutations that must be refused.

## Decision

1. **A track is files, and adding one takes zero app commits.** It is a note, `tracks/<id>.md`, plus optionally a producer folder.
2. **Four kinds of input, one computed output:**
   - people *declare*: notes, `space.yaml`, shares;
   - producers *measure*: `vt-kpi/1`, plus `needs.jsonl`;
   - adapters *observe*: `vt-event/1` (history) and `vt-live/1` (what is running now);
   - people and agents *say* things: `vt-record/1`.

   `vt state` folds them into a **bundle**: `bundle.json`, `state.json` and one file per track. Views only ever read bundles.
3. **What was said never becomes what was measured.** The state word, health, KPIs, gates and the headline come from events, live files and producer files only. Records feed four things: the waiting-on-you count (answers), the brief and memory, a "claimed" column (claims are checked, never trusted), and note changes, which only the writer host applies.
4. **A space is one folder-sync project.** In v1 only the owner's machines sync a space. Sharing with other people is view-only and online.
5. **One writer per file.** Each machine writes only its own folder. Notes, `space.yaml`, shares and exports have one writer per space: the **writer host**, which every machine pins in its own config.
6. **Display only, and the same page everywhere.** One static page reads `bundle.json`. Locally, `vt serve` adds capabilities (re-run, stop, rename, answer, edit). An export has none, and their controls are absent, not greyed out. An export carries fewer bytes, never a different page.
7. **Ids never move.** `vibe-id` is the note's file name; a rename changes the title only. A machine's id is folder-sync's host id, shared from the first run.

## Words used here

- **Space:** a data folder that is one folder-sync project, for example `~/vt/work`.
- **Writer host:** the one machine that writes a space's notes, `space.yaml`, shares and exports. Each machine pins it per space in `~/.vibetracks/config.toml`.
- **Producer:** code in the tracked work's own repo that writes a `vt-kpi/1` folder.
- **Adapter:** `vt-adapter-<agent>`, which turns one agent's logs into `vt-event/1` lines and a status line.
- **Event:** a line recording what was observed. **Record:** a line recording what was said.
- **Proposal:** retired 2026-10-26 (§16). It was an edit or new note made by an agent, shown on the page and changing
  nothing until a person accepted it; an agent's change is now applied as a person's is.
- **Bundle:** the folder a page reads: `bundle.json`, `state.json`, `tracks/<id>.json` and evidence.
- **Share:** a view-only bundle for an audience, written to `exports/<id>/`.

## 1. Layout

```
~/vt/<space>/                          one space = one folder-sync project
  .folder-sync.toml                    folder-sync's own (peers_dir = "hosts")
  space.yaml                           vt-space/1    writer host only
  tracks/<id>.md                       vt-track/1    writer host only; vibe-parent makes it a sub-track (§14)
  tracks/<id>/…                        files a note points at: custom tabs, reports
  producers/<name>/                    vt-kpi/1 (+ needs.jsonl: vt-need/1); one writer host per folder
  events/<host>/<YYYY-MM-DD>.jsonl     vt-event/1    UTC day; only `vt ingest` on <host>
  events/<host>/live.json              vt-live/1     rewritten in place; only `vt ingest` on <host>
  records/<host>/<YYYY-MM-DD>.jsonl    vt-record/1   UTC day; only `vt ingest` on <host>
  shares/<id>.yaml                     vt-share/1    writer host only
  exports/<id>/                        vt-bundle/1   the writer host's `vt export` only
  hosts/<peer>/…                       peers' copies, read-only, kept by folder-sync; vt never writes here
~/.vibetracks/                         local, never synced (%USERPROFILE%\.vibetracks on Windows, never AppData)
  config.toml                          person; [spaces.<name>] path, writer; home; [repos] repo id → checkout path
  live.json  pending.jsonl             this host's current live file and its not-yet-flushed events
  spool/  cursors/  processes/  ingest.lock
  bundle/                              the owner bundle vt serve shows
~/.folder-sync/host.json               the machine id (folder-sync-host/1), shared with folder-sync
```

**Rules:**

- **Reading.** Notes, `space.yaml` and shares come from the pinned writer host's folder only (this one, or `hosts/<writer>/`); a copy under any other host is ignored and reported. Events, live files, records and producer folders come from this host's folder and from every `hosts/*/`.
- **This host reads its own current files.** For itself, `vt state` reads `~/.vibetracks/live.json` and `pending.jsonl` (updated every 10 s), so local views are never behind the minute-long flush. Peers are read from their synced copies, "as of".
- **Line checks.** A line's `host` must equal its folder name. Readers dedupe on `(host, id)`, first line wins. They skip a last line with no newline. A bad line is a counted problem, never fatal.
- **Paths.** Paths in notes are relative to the space root; paths in producer files are relative to the producer folder. A relative path is at most 150 characters, which leaves room for `hosts/<uuid>/` and a Windows profile under 260. A `{repo, path}` or `{local}` ref resolves only on hosts that have it, and `vt check` says so.
- **Time.** Time is read only from inside records. File modification times are never read. File names carry the UTC day; readers filter on the time inside each line and use names only to skip files, with a day of slack.
- **Names.** Every name must be legal on Windows. `vt check` refuses `:`, reserved characters and names that differ only in case.
- **No secrets** in a space. folder-sync doesn't encrypt.

## 2. The contracts

| Contract | File | Written by | Schema |
|---|---|---|---|
| `vt-space/1` | `space.yaml` | a person, on the writer host | `vt-space-1` |
| `vt-track/1` | `tracks/<id>.md` front matter | a person, `vt new` or `vt apply`, on the writer host | `vt-track-1` |
| `vt-kpi/1` | `producers/<name>/kpi_catalog.json`, `kpi_series.jsonl`, `runs_table.jsonl` | the producer | `vt-kpi-catalog-1`, `vt-kpi-point-1`, `vt-run-1` |
| `vt-need/1` | `producers/<name>/needs.jsonl` | the producer | `vt-need-1` |
| `vt-event/1` | `events/<host>/<date>.jsonl` | `vt ingest`, fed by adapters and the spool | `vt-event-1` |
| `vt-live/1` | `events/<host>/live.json` | `vt ingest` | `vt-live-1` |
| `vt-record/1` | `records/<host>/<date>.jsonl` | `vt ingest`, fed by the spool | `vt-record-1` |
| `vt-share/1` | `shares/<id>.yaml` | a person, on the writer host | `vt-share-1` |
| `vt-state/1` | a bundle's `state.json`, `tracks/<id>.json` | `vt state`, `vt export` | `vt-state-1`, `vt-state-track-1` |
| `vt-bundle/1` | `bundle.json` | `vt state`, `vt export` | `vt-bundle-1` |
| `vt-adapter/1` | the last stdout line of `vt-adapter-<agent> poll` | the adapter | `vt-adapter-1` |

**Versioning:**

- Every JSON document and JSONL line carries `schema: "<name>/<major>"`. A note carries `vibe-track: 1`.
- A new optional field or a new event or record type keeps the major version. Anything an older reader would misread is `/2`.
- **Two modes, because machines upgrade at different times.**
  - **Strict** is `vt check` on files this host wrote: an unknown field, type or `vibe-*` key is an error, so typos never silently do nothing.
  - **Read** is how `vt state` and `vt ingest` read peers' files: unknown fields are ignored, unknown event or record types are skipped and counted as "newer than me", and a note with an unknown `vibe-*` key still loads, with a warning. A file with an unknown major version is refused with a plain message.
  - The read schemas are the strict ones with every `additionalProperties: false` relaxed, generated, never hand-kept.
- Kept as they are: `vt-spec-tree/1`, `vt-process/1`, `vt-facet-catalog/1`.

### 2.1 `vt-track/1`: the note

```yaml
---
vibe-track: 1                               # marker and major version (replaces worktrack | activity)
vibe-id: arm                                # = the file name; never changes
vibe-title: Arm tracking
vibe-parent: robot                          # absent = a top-level track; same space only (§14: tracks have sub-tracks)
vibe-priority: 2                            # row order on the home; not a ticket field
vibe-goal: Pick up one real object          # the destination, set by a person
vibe-done-when: ["gate:twin_gap", "kpi:rungs_green >= 22"]
vibe-target: "2026-10-22"
vibe-stall-hours: 48                        # default 24
vibe-kpi: [producers/arm, producers/arm-history]
vibe-headline: twin_gap                     # optional; default: the first folder's level-0 KPI
vibe-readme: producers/arm/README.md        # optional; default: this note's body
vibe-tabs: [{title: Matrix, path: tracks/arm/matrix.html}]
vibe-reports: ["tracks/arm/reports/*.html"]
vibe-spec:
  repo: github.com/example/robot            # paths below are relative to this repo, resolved per host
  branch: main                              # only clean runs on it count toward the headline
  suites: {twin: {runner: pytest, start: arm/tests, title: Twin tests}}
vibe-sessions:
  branches: [claude/arm-*, vt/arm-*]
  titles: [arm tracking]
  repos: [github.com/example/robot]         # whole repos only: the catch-all
---
README body (Markdown).
```

- **Required keys:** `vibe-track`, `vibe-id` and `vibe-title`.
- **Unknown keys.** An unknown `vibe-*` key is refused in strict mode and warned in read mode. Keys without the `vibe-` prefix are ignored (Obsidian's `tags`), and `x-*` keys are free.
- **Retired keys.** `vt check` names these:
  - `vibe-adapter`, `vibe-sources`, `vibe-roadmap`, `vibe-children`, `vibe-heartbeat`, `vibe-loop-files`, `vibe-owner`;
  - `vibe-audits`: use audit claims (§2.5);
  - the `<importer>:<path>` form of `vibe-kpi`;
  - a `repos` entry with a `:<path>` part. WHY: a session's cwd is almost always the repo or worktree root, so path rules never matched; a session that starts in a subfolder is joined by `cwds`.
- **Deprecated keys** (amended 2026-10-25, §14). `vt check` warns and never refuses; read mode loads the note:
  - `vibe-project` (retired until Oct 25): a note with no `vibe-parent` is read as a sub-track of the track in its space
    whose id or title it names; beside a `vibe-parent` it is ignored. New notes never write it (`vt new` refuses it).
- **Status.** `vibe-status` is a person's verdict only: `paused`, `done` or `archived`. "Running" is computed.
- **The destination** is `vibe-goal`, `vibe-done-when`, `vibe-target` and `vibe-targets`. A person or an agent sets it with `vt set` (§16); the record says which.
- **Reading from a descendant.** A `vibe-done-when` condition or `vibe-headline` may end in ` in <track>`, for example `kpi:real_picks >= 1 in arm`. It is read from that track's computed state. `vt check` refuses a track outside the note's subtree. WHY: a parent's number usually lives in one of its sub-tracks, and copying the sub-track's producer folder onto the parent counted its needs twice.
- **The due date** is `vibe-target`; else the earliest `due` of the gates the done-when names; else the earliest due of the destinations of the descendants it names.
- **The headline** is `vibe-headline`, else the level-0 KPI of the first `vibe-kpi` folder. A track with neither has no headline: null, never 0.
- **Several folders** in `vibe-kpi` merge: a KPI or gate id defined twice takes the first folder's entry; series and runs are unioned; a run is identified by `(folder, run_id)`.
- **`vibe-spec`** keeps PEP 0007's allowlist (a suite never carries a command) and adds `repo` and `branch`.
  - Each host resolves `repo` through its config's `[repos]`, never from where the note sits, so suites can live in any repo.
  - Runners: `unittest`, `pytest` (new), `vitest` and `harness`. A repo whose tests use another tool wraps them in a harness file in that repo, so a new tool never needs an app commit.
  - Results go to `producers/spec-<slug>/` in the track's space. Every run is stamped with its branch, sha and whether the tree was dirty. Only clean runs on `branch` (default: the repo's default branch) are labelled `release` and count toward the headline; every other run is a **lane run**, shown and never counted.
- **Repo ids** are the normalised origin (`github.com/<owner>/<name>`), or `local/<name>` for a repo with no remote, where `<name>` is the folder name of the main checkout, found from the realpath of git's common dir. WHY: a symlinked folder or an outside worktree must give the same id. `vt check` flags two different repos that map to one `local/` id.

### 2.2 `vt-kpi/1` and `vt-need/1`: what was measured

**`vt-kpi/1` is unchanged** (PEP 0005 and its addenda), apart from these optional, additive changes:

1. The catalog's `generated_at`. It is for display only and never counts as activity.
2. A KPI's `headline_role`. When set, only points whose `labels.role` equals it are headline points.
3. A gate's `order`, `due` and `milestone`. The rung ladder is the gates sorted by `order`, and the brief's "next leg" is the failing gate with the lowest order.
4. In anything exported, item and media paths are relative to the producer folder (addendum K already allows it). Absolute paths stay legal but show only on their own host.
5. An optional `needs.jsonl`.
6. A KPI's `lines_by` and `line_values` (VT-076, added Oct 25): one chart line per value of a facet, the values the producer expects listed in legend order. A line is the KPI's points sliced exactly `{<facet>: value}`, read with the headline-point rule; the KPI's own latest keeps that rule. A gate on such a KPI evaluated per line reads as its worst line. `fixtures/lines/README.md` has the details.
7. A KPI's `histogram` and a point's `hist` (added Oct 27; Zach: "I can see like a distribution histogram for how long things actually are taking!"). `hist` is the producer's own bins of the samples behind the point: `edges` (ascending), `counts` (one fewer), `under` and `over` (the samples outside the edges, so none is clipped), `from` and `to` (the window), `marks` (values drawn across it, such as the p50 and p95). The KPI's page draws its newest point's as a histogram and a point's page its own; nothing is binned by a reader, and `vt check` names a `hist` whose shape cannot be read. `histogram.scale` (`log` or `linear`) picks the axis the bins are drawn on. First producer: ClaudeParty's live timings.
8. A catalog's `group` (added Oct 27): its folder's KPIs are drawn as their own head on the track page, apart from the note's own, as the spec producer's are under "Tests". A grouped folder's level-0 KPI is the track's headline only when `vibe-headline` names it.
9. A catalog's `activity: false` (added Oct 27): the folder's writes are not the track's activity. WHY: a product's own telemetry writes whenever the product is used; read as activity, ClaudeParty's live timings kept its track "working" and "moving" whenever Zach clicked a row, and never stale, while nobody worked on it. Its points chart as any other; none of them makes the track working, moving or not stale, and its runs are not timeline entries. `fixtures/hist/README.md` has items 7-9's ruler.

**Which points count.** A **headline point** is a series point of the headline KPI with no `slice`, a `value` that isn't null, a `labels.role` other than `reference`, and the KPI's `headline_role` if it declares one. The headline, its 7-day change and "improving" use headline points only. WHY: a bench that logs reference runs, candidates and its champion in one series would otherwise flip "improving" every time a weak candidate finishes.

**What counts as a producer write.** A folder's last write is the newest `t` among its series points, runs and needs lines. The catalog's `generated_at` never counts. WHY: a loop that rewrites its catalog every hour would read "moving" forever, and a one-shot converter would make a dead loop look alive the day it was converted. A converter sets `generated_at` to the newest time in its source, so converting twice gives the same bytes.

**How producers write:**

- Atomically: a temp file, then rename.
- Series and runs are appended to, never rewritten.
- A file is rewritten only when its content changes, ignoring `generated_at`.
- A folder may hold only `needs.jsonl`.

**One writer host per producer folder.** A producer on another machine writes its own folder (for example `producers/cad-fusion` beside `producers/cad`), and the note lists both. If two hosts do hold the same producer path, the core reads them as two listed folders, the writer host's first, and `vt check` warns.

**`vt-need/1`** is a decision the loop wants from a person. Its fields are `id`, `t`, `created`, `ask` (one line, at most 300 characters), `question_md` (the full question), `recommendation_md`, `options`, `default {text, option, applies_at, applies_when}`, `blocking`, `evidence`, `media`, `answered`, `applied_default` and `closed`.

- The latest line per `id` wins.
- `answered`, `applied_default` and `closed` are a time, or `true` when the producer knows it happened but not when, or absent.
- `blocking` means the loop can't climb a rung, package or gate until this is answered. An approval that holds only its own cell or download is not blocking.
- `default: null` means there is no default, so silence never moves the loop. `applies_when` says in the loop's words when the default takes effect ("after wave 4"); the producer sets `applied_default` when it does. `applies_at` is a time the core can check itself.
- The core computes the group, first match wins:
  1. `done`: `closed` is set.
  2. `answered`: `answered` is set, or a person's answer record exists.
  3. `defaulted`: `applied_default` is set, or `applies_at` has passed. An answer is still welcome.
  4. `blocking`.
  5. `no_default`: `default` is null.
  6. `waiting`.
- **Waiting on you** = `blocking` + `no_default` + `waiting`.
- A null `created` reads "age unknown", never now.
- Answers given on the page are records. A loop reads them with `vt answers <track> --json`. Nothing writes into a producer folder except its producer.
- **This replaces** `needs.py`'s per-track builders, the loops' own triage-file parser and the scraping of vault-note sections. The groups above reproduce today's on two real loops, for every item today's code lists.

### 2.3 `vt-event/1` and `vt-live/1`: what was observed

**`vt-event/1` is history.** Every line has `schema`, `id`, `ts`, `host`, `src`, `sid` and `type`.

- `id` is a stable hash of the agent's own key, so re-running a backfill changes nothing. A `session.start`'s key includes its incarnation (the process start time, or the agent's own start time), so a resumed session gets a fresh start line.
- `sid` is `<agent>:<native id>` and is opaque to the core. A subagent's sid is `<agent>:<parent>/<agent id>`.

| Type | Carries | Feeds |
|---|---|---|
| `session.start` / `.update` | agent, account label, kind, parent, prev, cwd, repo {id, worktree}, branch, title, model, `open[]` | the join, the Agents tab, the "Open" links |
| `session.end` | reason `exit` / `gone` / `unknown`, last_seen | the timeline |
| `turn.start` / `turn.end` | turn, by; outcome `done` / `interrupted` / `error`, error {kind, resets_at} | busy, the error rule |
| `beat` | t0, t1, n: one per session per closed minute with agent activity | worked time |
| `ask.open` / `ask.close` | ask, kind, label (at most 40 characters) / how | waiting on you |
| `bind` | track or null, by `human` / `env` / `agent` | the join |

- `prev` names the session this one continues in the same process, after a clear. Binds carry over to it.
- **Metadata only.** Adapters never emit prompts, assistant text, tool input or output, commands, question bodies or edited paths.
  - Ask text is off by default; one host can opt in with `--ask-text`, at most 120 characters.
  - Each adapter has a canary test that plants strings in those fields and fails if any comes out. It is mutation-tested red once.
- **Ids and cadence.** An adapter emits a beat only for a minute that has closed. Turn ids come from one source per agent (Claude: the transcript's prompt id; Codex: its turn id); a status-file change only marks the session busy, it is never a second turn event. A test polls one fixture at three cadences and gets byte-identical files.
- **Worked time** is today's 15-minute gap rule over the union of all beats' `t0` and `t1`. One beat per minute reproduces today's number exactly, because the bucket is no longer than the gap. That makes it a golden test.
  - **Amended 2026-10-25 (round 3): an error is not work.** A session whose only activity is an error (each of its beats
    is a zero-length beat at the moment one of its turns ended in an error: a rate limit, an API error) adds no worked
    time and does not make a track moving; the moving why says how many it left out. A session that worked and then
    hit the limit keeps its time. WHY: grasping's 84 loop sessions each hit a rate limit within a second of starting,
    and their zero-length beats, bridged across four staggered hourly loops, read "5 h 11 min of agent time in 24 h"
    while no agent worked.

**`vt-live/1` is now.** `events/<host>/live.json` holds `ts`, `ttl_s` (600), `host`, `host_name`, `os`, `vt` and each adapter's latest status: `name`, `ok`, `problem`, `sees_all`, `open` (sids running, with process proof) and `unsure` (believed running, no proof).

- **A session is live** when its sid is in a fresh live file's `open` list (`ts + ttl_s` ≥ the reader's now). It is **null** (unknown) when it is in `unsure`, when the file is stale or missing, or when its adapter doesn't see all sessions. It is **false** otherwise.
- WHY a list, not start/end history: a resumed session, a reloaded app or a missed end can never strand a session as dead or alive. A backfill of old transcripts can't make old sessions look live, because they aren't listed.
- The adapter does the process checks on its own host: `/proc` on Linux, `GetProcessTimes` on Windows. A pid it can't verify (no start time, a foreign pid namespace) goes in `unsure`, never ends the session.
- `ok` is false only when the adapter can't read its agent at all. One unreadable file is a `problem`, so one bad transcript never flaps every session.
- The host keeps its own copy in `~/.vibetracks/live.json`, rewritten on the poll that changes it and otherwise refreshed at least once a minute (2026-11-25: an idle poll every 10 s rewrote only its `ts`; `ttl_s` is 600), and copies it into the space at most once a minute, or within 10 s when an `open` list changes. A session on another host reads "current as of 3 min ago" (PEP 0003).

### 2.4 Joining a session to a track

The core does the joining and never names an agent. It tries these in order:

1. A `bind` on this session or its `prev` chain by a human or by the environment (`VT_TRACK` at launch). The latest wins.
2. A `bind` on this session or its `prev` chain by an agent. Running `vt brief <track>` inside a session spools one.
3. The note rules' `branches`.
4. The parent session's track. This covers subagents, and a Codex run launched from Claude (`parent` / `parent_hint`).
5. `cwds`, longest prefix first.
6. `titles`.
7. `repos`: the catch-all.
8. The adapter's `track_hint`.
9. Otherwise, "Other sessions". They are a count only, never in an export.

On a tie: the deepest track wins, then the longest pattern, then the track id. Each session records `join.by`.

WHY branch before parent: a lane agent launched from a dispatcher that is bound to its own track must join the track its branch names, not the dispatcher's. Lane branches are named `vt/<track>-…`, and every note's `branches` lists `vt/<track>-*`.

**Amended 2026-11-25 (lane H): who is a subagent, for the bind.** A subagent's shell names its parent's session, so its `vt brief` must not bind (fix round C-13: the orchestrator would follow whichever lane briefed last). C-13 read that from Claude Code's `CLAUDE_CODE_CHILD_SESSION`, but Claude Code 2.1.3xx sets it in every Bash shell, a top-level chat's included. Every chat's brief was refused: one bind reached the log from Nov 12 to Nov 25, and a headless `claude -p` that ran `vt brief pick-place-r1` was live and working on the bam_ws `repos` catch-all, never on its track.

- The adapter's `session-env` now says `child: true` only on evidence. The flag must be set, one of the session's subagents must have a command running (its transcript ends in a tool call with no result, written in the last 15 minutes), and the shell must not be shown to be the parent's own. It is the parent's own when the parent has no command running, or when the running shell's command (`/proc`) is the parent's and not a subagent's.
- When it can't be told, it is a child. A wrong refusal costs one bind, which the next brief or `vt bind --sid` gives back; a wrong bind moves the orchestrator.
- Nothing depends on the entrypoint (desktop, CLI, `claude -p`, remote control) or the account: every `~/.claude*` home is searched when `CLAUDE_CONFIG_DIR` is unset.
- `vt brief` spools its bind before it prints. WHY: `vt brief x | head` can close the pipe first, and the process then ends at the write.
- Liveness is unchanged. A headless chat was always proved live by its session file; it only joined the wrong track.

### 2.5 `vt-record/1`: what was said

**Every line** has `schema`, `id`, `ts`, `host`, `type`, `track` and `by {person, agent?, model?, sid?, via?}`.

| Type | Written by | Who may | What the core does with it |
|---|---|---|---|
| `memory` (decision · dead_end · gotcha · convention) | `vt remember` | the owner and the owner's agents | Shown in the brief and on the Overview. Superseded, never deleted, never rewritten by an LLM. Marked stale when its cited test or gate now says otherwise. |
| `claim` (done · audit · note) | `vt claim` | the owner and the owner's agents | Shown in its own "claimed" column; never colours a dot. A `done` claim names a target and is checked: agrees, disagrees, unchecked or uncheckable. The Auditor tab is the `audit` claims. A `note` is one line, with no status. |
| `answer` | `vt answer`, the page | the owner and the owner's agents (§16) | Closes a need as `answered` until the producer acts. |
| `edit` | `vt set`, the page's rename | the owner and the owner's agents (§16) | Applied by the writer host only if the record came from an `owner_hosts` machine, `base` equals the note's current sha256, and the key is allowed. A rejected edit is shown, never dropped. |
| `create` | `vt new` on a non-writer host, or by an agent | the owner and the owner's agents (§15) | The writer host checks the note and writes `tracks/<id>.md`. Until then the page shows "pending on <writer>". A reject of the create that wrote a note archives it. |
| `accept` / `reject` | `vt accept` / `vt reject`, the page | the owner and the owner's agents (§16) | A reject stops an edit or create the writer has not applied, and archives a track its create wrote; an accept keeps it. |
| `ack` | `vt ack`, the page | the owner and the owner's agents (§16) | Dismisses a need or an ask, or retires a memory entry. |

- **No person-only verbs, no proposals** (§16, amended 2026-10-26; until then every agent edit was a proposal that changed nothing until a person accepted it, and an agent's own `accept` was ignored and flagged). An agent's record is decided exactly as a person's is; its `by` says it was an agent's, and the page and the timeline say so.
- **The keys an edit may set** are title, status, priority, parent, goal, done-when, target, targets, stall-hours and headline. Keys that point at files (`vibe-kpi`, `-readme`, `-tabs`, `-reports`, `-spec`) and `vibe-sessions` are edited on the writer host only. WHY: a remote edit could otherwise point an export at any local file.
- **`ack`, `answer`, `accept` and `reject` name their target as an object**: `{kind: need, track, id}`, `{kind: record, id}` or `{kind: ask, sid, ask}`. WHY: a subagent's sid contains a `/`, so a joined string can't be split.
- **How authorship is stamped.** vt stamps `by`, never the caller.
  - `person` comes from the host's config.
  - `agent`, `model` and `sid` are added when a CLI command runs inside an agent session, detected by the env var the adapter names.
  - Nothing refuses because of it (§16): the stamp is provenance, never a permission.
  - `vt serve` clears the adapters' session env vars when it starts, so a page started from an agent session still stamps clicks as the person, with `via: page`. Its POSTs need the page's per-launch token, which stops drive-by requests from other local tools.
  - **This is honest-actor, not authentication.** An agent running as the same OS user can clear its env var or drive the local page, so the stamp records who acted as far as vt can see, and every record shows when, where and how it was made. The real boundary between people is folder-sync's per-person keys plus Cloudflare Access (§4, §12).
- **Records are read across spaces.** The core reads a track's records from every space this host syncs, so moving a note to another space keeps its memory and answers.

### 2.6 `vt-state/1`: computed, never edited

Each track's record answers PEP 0010's one question in three parts, each with a plain "why":

- **Moving:** `moving` when there was agent time or a producer write in the last 24 h, else `still`. Null when nothing could be observed (no join rules and no producer). It carries worked time over 24 h and 7 d and the last activity.
- **Improving:** the direction-aware change of the headline over 7 days, from headline points only.
  - Null, "no measurement in the last 7 d", when the newest headline point is older than the window. WHY: a frozen folder is unknown, not flat.
  - Null with fewer than two points.
  - Otherwise the newest point against the latest one at or before 7 days ago, or, if there is none, the first one inside the window: `improving` or `worse` past ±1 %, `flat` within it.
- **Waiting:** the count from §2.2, plus asks from the last 7 days that are neither closed nor acked. It also carries how many are blocking, how many are live (blocking a running session now) and the oldest.
  - When a session is no longer live (false, not null), its open asks of kind permission, plan, input or auth close as `gone`: nobody can answer them. Only a question stays, as "unanswered, session ended".
  - In log-only mode the adapter closes its synthetic ask when the waiting reason changes or the session stops waiting.

**The state word** keeps `derive.track_state`'s rule order, with `paused` added as a person's verdict:

1. `paused` / `done` / `archived` (a person's verdict);
2. `needs_you`;
3. `error`, including not reporting;
4. `stale`: no activity of any kind for longer than the stall rule;
5. `working`;
6. `idle`.

Health is unchanged: needs_you is yellow; error and stale are red; working and idle are green; the person's verdicts have none.

**Other rules:**

- **Every why names the declared parameter it used**, for example "no activity for 52 h (vibe-stall-hours 48)", so a changed threshold shows beside the verdict it changed.
- **No totals across tracks.** Each track record stands alone; roll-ups cover a subtree only.
- **No compute time in state files.** `state.json` and `tracks/<id>.json` carry data times only (`as_of` is the newest input time behind a record); the compute time lives in `bundle.json`. WHY: an export's files then change bytes only when their content changes, so folder-sync uploads, and copies to its trash, only real changes.
- **Precomputed slices.** For each facet a catalog declares, KPI slices are computed in advance, capped, with "N more" stated. This replaces `/kpi/slice`.
- **What a track's file holds:** the destination (each condition met, unmet or unknown; open proposals until §16); who added it when an agent did (`added_by`, §15); KPIs (latest, best, change, trend, slices, and for a `lines_by` KPI each line's latest, best, change, trend and points); gates in order; needs with their groups; sessions with `join.by`; worked time per day; a timeline of at most 200 entries (each session's churn folded into one entry per day, its subagents' into it; producer and test runs as entries, amended 2026-10-25); memory and claims, in separate arrays; the spec counts and lane runs (of the suites the note declares); refs.
- **Refs are bundle-relative.** In the owner bundle a ref reads `f/<space>/<host|self>/<path>`, and `vt serve` maps it to the file. In an export it reads `evidence/…`, a copy. The page treats both the same.

### 2.7 `vt-bundle/1` and `vt-adapter/1`

- **`bundle.json`** is the page's only entry point and the only file rewritten on every pass. It holds `generated_at`, `audience` (owner or share), `capabilities {rerun, stop, rename, answer, edit, open_links, processes}`, `state: "state.json"` and `as_of` per machine (names in the owner bundle only).
  - The page refuses an unknown major version.
  - There is no "recompute" capability, ever.
- **`vt-adapter-<agent> poll`** prints `vt-event/1` lines, then one status line: `{schema: vt-adapter/1, name, ok, problem, sees_all, open, unsure, session_env}`. `vt ingest` copies it into the live file.
  - Adapters are found as executables on PATH, the way git finds `git-<cmd>` (on Windows, through PATHEXT).
  - The adapter has four modes: `poll`, `hook`, `session-env` and `doctor`.
  - A hook writes one spool file and prints nothing. The one exception is the opt-in SessionStart pointer (§5).

## 3. Sync rules: what folder-sync carries

- **The event-log path is fixed.** PEP 0010's table moves from `hosts/<host>/events/<date>.jsonl` to `events/<host>/<date>.jsonl`. `hosts/` is folder-sync's `peers_dir`, which it never publishes (`internal/syncer/round.go:61-67`), so under the old path a machine's events would never have left it, and nothing would have complained.
- **One machine id.** A machine's id is the one in `~/.folder-sync/host.json`. When that file is absent, `vt init` writes it in folder-sync's own format (`folder-sync-host/1`), with the same temp-file-and-link write, and folder-sync adopts it later (`internal/host/host.go`, `Ensure`). WHY: otherwise a space made before folder-sync is installed would name every file after an id that later changes.
- **Writes are batched.** folder-sync re-uploads every changed file and copies the old version to `_trash/` (`round.go:193-205`). So:
  - `vt ingest` appends events to the synced day file at most once a minute; `ask.*`, `session.end` and error turn ends go out within the next 10 s poll. Records are few, so they are appended as the spool drains;
  - files roll to `<date>.1.jsonl` past 4 MB;
  - a file is opened, appended and closed, never held open (Windows rclone skips deletes when it is).
- **Ingest is crash-safe.** It holds an OS lock on an open handle (`flock`, or `msvcrt.locking` on Windows), released by the kernel if it dies, never a lock file's existence. Every id is minted when the spool file is written, so a crash between append and delete duplicates nothing (readers dedupe). A failed append stays in the spool and is retried; repeated failures show in the live file's `problem`.
- **Spool writes are best-effort.** `vt brief` always prints even when it can't spool its bind, and says so on stderr. `VT_SPOOL` names another spool folder (for example under `$TMPDIR`) for sandboxed sessions; ingest drains it too.
- **State is not synced.** Every host computes its own bundle from the synced inputs. Exports are written by the writer host only: an export's `bundle.json` at most once a minute, its other files only when their bytes change.
- **Routing in v1:** events go to the home space; records go to the space of the track they name.
- **`max_delete` (default 50) holds bulk deletes** (`round.go:185-191`), so revoking a share is done in Access (§4), never by deleting its export.
- **Asks of folder-sync** (filed with its lane; vt works without them):
  1. an `append_only` glob that skips the `_trash/` copy when a file only grew;
  2. selective pull, so a laptop can skip peers' heavy media and items;
  3. v1 per-host prefix credentials, which multi-person sharing and cloud agents need (§12);
  4. name `host.json`'s format in `CONTRACT.md`, since vt reads it and may write it;
  5. a per-project way to keep replaced export files out of the locked `_trash/`.

## 4. Sharing and permissions

**What v1 gives Zach:** view-only sharing online, with any person, any company domain, or the public, and a public company dashboard in one file. Editing by other people waits for folder-sync's per-person keys (§12).

| Boundary | v1 | Held by | Vibe Tracks code |
|---|---|---|---|
| Sync a space (read all of it locally) | the owner's machines only | folder-sync credentials. v0 has one key for the whole bucket, so a second person holding it could read every space and write as any machine | none |
| Edit a track | the owner and the owner's agents, on any owner machine (§16) | the writer host's `vt apply` (§2.5) | about 150 lines, pure |
| View online | `shares/<id>.yaml`: `public`, `emails` or `domains` | Cloudflare Access on `/s/<space>/<id>/*`, the Worker's token check, and an export holding only the shared tracks | the Worker: about 150 lines |

- **People are emails.** Cloudflare Access proves them online; the config's `person` names them locally. Vibe Tracks keeps no accounts.
- **A share** lists its tracks one by one. `subtree: true` (children included as they come and go) is allowed only for an `emails` audience. WHY: re-parenting a track must never publish it on a public or company page. `vt check` warns when a public or domain share's track has an unshared child. Archived tracks are left out unless named.
- **A share sets what it includes:** sessions `none`, `counts` (default) or `rows`; needs `none`, `counts` (default) or `items`; memory and claims (off by default); evidence `summary` (charts), `runs` (default; adds the pivot) or `media`; the README (on); tabs and reports (off).
- **Which tracks a share may name.** A share in the home space may name tracks from any space, because nobody else syncs the home space; that is how `shares/me.yaml` shows Zach everything on his phone. A share in any other space may name only that space's tracks.

**The export is built by allowlist, never by stripping.** `vt export` runs the owner's computation restricted to the share's tracks (so roll-ups count only shared tracks), then copies into `exports/<id>/` only these fields:

| Part | In an export |
|---|---|
| `bundle.json` | audience share, `capabilities: {}`, `as_of` without machine names |
| `state.json` | the shared tracks' summaries only; no `generated_on`, `inputs`, `other_sessions` or `problems` |
| destination | goal, due, conditions; no proposals (they carry who) |
| KPIs, gates, slices | yes; catalog `links` never |
| needs | `none`: dropped; `counts`: the summary counts; `items`: ask, question, group, created, recommendation, options, default; media only at evidence `media` |
| sessions | `none`: dropped, and so are the timeline entries made from sessions; `counts`: the summary counts and worked time; `rows`: agent, kind, title, branch, model, word, live, as of, join, worked, with the sid hashed to `<agent>:<12 hex>`; never host, machine name, account, cwd or open links |
| memory, claims | only if included; `by` keeps agent and model, never the person's email |
| evidence | `summary`: catalog and series; `runs`: plus runs with their `source` and `labels` dropped; `media`: plus media and item files |
| README, tabs, reports | only if included |

- **Before the first write, a leak scan** refuses the export if it finds an absolute path (`/home/`, `/Users/`, a drive letter, `~/`), an email outside the share's own audience, a machine id, a raw sid, or a field outside the table. A canary test plants strings in every dropped field of a fixture and fails if any reaches the export. WHY: the page not drawing a field doesn't stop someone fetching the JSON. This is not P5: the page is the same; the export just carries fewer bytes.
- **The Worker** (`worker/`, on folder-sync's `readers/worker`) maps `/s/<space>/<id>/<path>` to `exports/<id>/<path>`:
  - `workers_dev = false` and `preview_urls = false`, so no route skips Access;
  - for every non-public share it verifies `Cf-Access-Jwt-Assertion` against the team's certs and that share path's AUD, both from its deploy config;
  - GET and HEAD only; the path is decoded once, and an empty, `.`, `..` or backslash segment is refused; the file is an exact key lookup in the writer host's manifest under `exports/<id>/`; trashed versions are never served;
  - Range requests, the manifest sha256 as the ETag, `Cache-Control: private, no-store` for non-public responses, `Referrer-Policy: no-referrer` always;
  - tests include a mutation that drops the token check and must go red.
- **The Access setup:** a default-deny app on `vibetracks.dev/*`; one app per share path, Allow for its emails or domains, or Bypass when public; page assets at `/app/<version>/` on Bypass, since they hold no data. In v1 Zach applies these from the steps `vt share apply` prints.
- **Revoking** a share means removing its Access app; the default-deny rule then covers the path, and the export is cleaned up afterwards. Copies already viewed can't be recalled. Access logs who viewed what.
- **The safeguard before a share goes live:** `vt serve --as <share>` renders exactly that export locally.
- **Public company dashboard:** one file, for example `shares/public.yaml` in the company space: `audience: {public: true}`, `tracks: [company, <each track, listed>]`, `include: {sessions: none, evidence: summary}`, served at `vibetracks.dev/s/<space>/public/`. A custom domain is one Worker route plus one Access app.
- **Honest limits:**
  - A leaked file stops being served as soon as its export is rewritten, but its old bytes stay in folder-sync's locked `_trash/` for 30 days, readable by bucket-key holders only. That is why the scan runs before the first write.
  - folder-sync's raw-file viewer (R2-Explorer) stays owner-only, because it shows every file.

## 5. Briefs, claims and memory: the driver

"The agent is the engine, Vibe Tracks is the driver, you set the destination." The agent reads one command and writes small, attributed lines. Vibe Tracks computes the position. The human owns the destination.

**`vt brief <track> [--full] [--json]`** is a pure render of the track's state plus the memory of every track above it (§14). It merges `spec brief` with the Aug 25 `track_briefing`. Its sections, in order:

1. **Destination:** the goal, each done-when condition (met, unmet or unknown), and the due date. If none is set: "unset — ask <owner>, or set it with vt set" (open proposals until §16).
2. **Position:** the state word and its why; moving, improving and waiting; each L0 and L1 KPI against its gate; failing tests; open needs and asks.
3. **Next leg:** the failing gate with the lowest order, else the first failing test, else the first unmet condition.
4. **Rules of the road:** the memory of the tracks above it first (top-level first), then the track's own (conventions, gotchas, decisions), newest first.
5. **Dead ends.**
6. **How to verify:** `vt spec run <track>`, `vt check`.
7. **How to report:** `vt claim`, `vt remember`; changes to the note go through `vt set`, applied as a person's are (§16).

It is about 80 lines by default, with "N more → --full" past the budget. It is deterministic and tested against a stored copy. Agents pull it; Vibe Tracks never pushes it. It prints even in a read-only sandbox.

**How agents find it:**

- `vt agents-md <repo>` is opt-in and idempotent. It writes a block of at most 5 lines between markers pointing at `vt brief`, and never copies state into AGENTS.md or CLAUDE.md.
- An opt-in Claude SessionStart hook prints a 3-line pointer when a session is bound (N6). It is the only hook that prints anything.
- An MCP server, if one ever exists, mirrors the CLI one to one.

**Memory flows down the tree** (§14; "per-project memory" until Oct 25): a track's brief and Overview show the memory records filed on every track above it, top-level first, then its own; `vt remember <track> … --top` files one on the top-level track. Memory never changes a computed number, and never holds prompts or transcripts: short lines plus links such as `session:<sid>` or `commit:<sha>`.

**Reaching the destination.** When every done-when condition is met, the core raises a need: "destination reached — raise it or retire it?".

**Who records what an audit or a cloud agent found.** A sandboxed judge or a cloud VM can't write records in v1. The session that launched it records the result (`vt claim <track> audit --verdict … --file …`).

## 6. Display only, everywhere

- **One page bundle**, shipped in the wheel with its vendor files: ECharts, Perspective, marked, DOMPurify, ansi_up. It reads `bundle.json`, then `state.json`, `tracks/<id>.json` and the evidence refs. Today's dozen computed GETs become files written ahead of time.
- **`vt serve`** is local and loopback-only, with today's Origin check plus the per-launch token.
  - It serves the owner bundle and maps `f/…` refs to files.
  - It adds `POST act/{rerun, stop, set, answer, accept, reject, ack}`. Each one writes a spool file or launches a declared suite, nothing else.
  - It absorbs `clank/backend`'s mounts and its 3 POSTs. `/projection`, `/media/<id>` and `/kpi/slice` go.
- **Exports** carry `capabilities: {}`: no Processes tab, Stop, re-run, rename, Accept, `claude://` links, or links to a producer's own viewer. The run panel shows Test results and Output only when the bundle holds them.
- **The browser never** folds events, computes a state word, headline or needs count, or runs checks. It may pivot rows it was given, with Perspective, labelled "from rows", and it formats times it was given as ages.
- **Freshness is always shown.** Locally: "computed on <machine> as of 22:45; laptop last seen 18:02". In an export: "as of 22:45". With no host online the page shows its age and never claims anything is live.
- **The same look everywhere:** the same code and page locally, in an export, online and on a phone. Only the data present and the capabilities differ.

## 7. Commands

- **Plumbing** (stable `--json`):
  - `vt state`
  - `vt check [paths] [--strict] [--summary] [--sync] [--publishable]`
  - `vt ingest [--once]`
  - `vt apply`
  - `vt export [--share id] [--to dir]`
  - `vt tick`: one pass of ingest, apply, state and export
  - `vt spec run [--checkout path] | gaps | brief`
- **Porcelain:** `vt status [track]`, `vt serve [--as share]`, `vt init`, `vt space join <path> --writer <machine>`, `vt space set-writer <machine>`, `vt doctor`, `vt service install | run`, `vt new <space> <id> --title …`, `vt share apply` (prints the Access and Worker steps).
- **Agent and person verbs:** `vt brief`, `vt bind`, `vt claim`, `vt remember`; `vt answer`, `vt answers --json`, `vt set`, `vt accept`, `vt reject`, `vt ack`; `vt agents-md`.

**The writer host.** `vt init` on the first machine pins itself as the writer of the spaces it creates. Another machine runs `vt space join <path> --writer <machine>` once; `vt doctor` shows each pin. To move the writer, run `vt space set-writer <machine>` on each machine; on the new writer it first copies the old writer's notes, `space.yaml` and shares into its own folder. WHY a local pin: a new machine can't learn the writer from `space.yaml` without already knowing which copy of it to trust.

**What `vt check` validates:**

- every schema (strict on this host's files, read mode on peers');
- relative paths, their length, and Windows-legal names;
- null, never 0, for unmeasured points;
- unknown and retired keys;
- the tree: parent exists in the same space, no cycles, ids unique across spaces, every ` in <track>` inside the subtree;
- the single-writer rule: a note, `space.yaml` or share found at a non-writer machine's root is an error that names the file and the command to use instead (`vt new`, `vt set`);
- a producer path held by two machines (a warning);
- each line's host matching its folder;
- timestamps more than 2 minutes in the future;
- refs that resolve on one host only;
- `--summary <producer folder>`: the latest L0 and L1 values, points in the last 7 days, gate verdicts, needs groups and the newest `t`. This is how a lane proves its graphs are tracking before the new page exists;
- `--publishable`: fails on private paths, names or ids anywhere in the tree and in `git log --all -p` (§9).

## 8. Install anywhere

- **One line, given uv:** `uvx vibetracks install`. It runs, in order:
  1. `uv tool install vibetracks`;
  2. `vt init`: the config, the machine id, the home space folder;
  3. `vt doctor`: which agents and adapters are present, whether folder-sync is there;
  4. `vt service install`: a systemd user unit, a launchd agent, or a Task Scheduler at-logon task running the long-lived `vt service run`. It ingests every 10 s and recomputes state on change (a change that is only agent events, at most every 30 s); on the writer host it also exports, at most once a minute.
- **Without uv:**
  - Linux and macOS: `curl -LsSf https://vibetracks.dev/install.sh | sh`
  - Windows, the same line in cmd.exe or PowerShell 5.1: `cmd /c "cd /d %USERPROFILE% && curl.exe -fsSLo vt-install.cmd https://vibetracks.dev/install.cmd && vt-install.cmd"`. WHY `cd /d` instead of a quoted path: PowerShell 5.1 mangles nested quotes, and a profile path may contain a space.
- **On Windows:**
  - install.cmd uses no PowerShell script, so AllSigned doesn't apply. It fetches uv's standalone zip with the built-in curl and tar, and deletes itself when done.
  - It sets `UV_TOOL_DIR`, `UV_TOOL_BIN_DIR`, `UV_PYTHON_INSTALL_DIR` and `UV_CACHE_DIR` under `%USERPROFILE%\.vibetracks`, never AppData.
  - The installer (`vibetracks install`, which every line runs) refuses to run inside a packaged app's process (Claude Desktop's MSIX, detected with `GetCurrentPackageFullName`), and says to run the line in your own terminal. WHY: the package virtualizes AppData and the registry, so the tools and the PATH change would be invisible to Task Scheduler and new terminals.
  - The scheduled task and any hook line call the absolute path of the `vt` shim, never a PATH lookup. `vt doctor` checks that `vt` resolves from a fresh process and reports whether long paths are enabled.
- **Cloud VM:** `uvx vibetracks install --no-service`, then `vt tick` at the start and end of a session. Syncing from a VM waits for folder-sync's per-prefix credentials (§12).
- **The wheel:**
  - It ships `static/vendor/**` (5.4 MB, 23 files) and the adapters `vt-adapter-claude-code` and `vt-adapter-codex` as console scripts. One install line gets everything.
  - An import-lint test proves the core never imports `vt_adapters`.
  - No Node, no Clank, and no git calls at import time.
- **Data path:** `--space PATH` > `$VT_HOME/config.toml` > `~/.vibetracks/config.toml`. This replaces the five `parents[2]/workspace` defaults.
- **folder-sync stays a separate install.** Neither tool imports the other; the only file they share is `host.json` (§3).
- **When to publish.** Only after the split, from a fresh history, once `vt check --publishable` passes (§9, N8). A PyPI version can't be replaced.

## 9. Repo split and deletions (P1)

| Place | Holds |
|---|---|
| `vibetracks` (this repo; public only from a fresh history) | `vibetracks/core` (contracts, state, check, ingest, apply, export, brief and the record verbs; derive, join and nest kept), `vibetracks/views` (vt serve, the page, vt status), `vt_adapters/claude_code`, `vt_adapters/codex`, `schemas/`, `worker/`, `fixtures/spaces/` (synthetic goldens), `storybook/` (dev gate), `docs/` |
| `vibetracks-bam` (new, private) | the migration and its plan, the per-track briefs, `migrate_workspace.py`, `oracles/<date>/` (today's numbers frozen before anything is deleted), converters for dead or foreign sources, the answers bridge, the needs-mapping goldens on real loop files, the live-data tests, and the one-time backfill of audit files into audit claims |
| each producer's own repo | its producer, writing into a space |
| the spaces | notes, producer folders, events, live files, records, shares, exports; folder-sync, never git |

**Deleted**, each piece only after its track's oracle matches on the new core. About 27k lines in all, plus the Clank plugin:

- the project adapters and the bench bridge, `dashboard/build.py` and `sources.py` (17 literal home-folder paths), and `needs.py`'s per-track builders;
- the roadmap projectors and their roadmap schema, after `roadmap_axes` moves into `spec/`;
- the kpi importer;
- the git share, after a real second machine runs on folder-sync: `remote/`, `home/remote.py`, `setup-machine`, `remote-demo`, `open-hub`, `docs/remote`, and the share branches in compose, derive and api;
- the Aug 25 panel and `clank/` (whose mounts and POSTs move into `vt serve`), tagged first (N3);
- `workspace/`, which moves to the spaces.

**Moved to the Claude Code adapter:** `activity/harness.py`, compose's `claude://` and `--resume` links, `ERROR_KINDS` and `parse_reset`, and `detail.agents()`'s provider literal.

**Kept on purpose:** `notes`, `descriptor`, `edits`, `safe_open` (the fenced writes `vt apply` uses), `errors`, `rename`, `trackfile`, `vendor`; `processes` (`vt-process/1`); `kpi/` without the importer; `spec/` with the Clank launch cut; `derive`, `join` and nest.

**Publishing.** The public `vibetracks` is published from a new history whose first commit is the split tree, never by making the existing repo public: its history holds real notes, private paths and bench figures. `vt check --publishable` scans the tree and `git log --all -p` for private paths, the private repo and email names, and real machine ids. The plan, the per-track briefs and anything naming a private track live in `vibetracks-bam`; this PEP's examples are synthetic. Older PEPs are scrubbed or moved before the first public commit.

## 10. Order of work

1. **Barrier, alone and first:** this PEP and `schemas/`; `vt check` (strict, read and `--summary`); the synthetic golden spaces; `vibetracks-bam` with `migrate_workspace.py`, which writes both spaces and every note from main at a named sha; the frozen oracles, including a snapshot of today's session joins. After this, the contracts change only additively or as `/2`.
2. **In parallel, once the barrier lands:**
   - one lane per track, which writes only its producer repo (on a new `vt/<track>-…` branch) and its files in a space;
   - the core lanes: state, the two adapters, spaces with ingest and spec, views with `vt serve`, records, shares, packaging. Each owns separate files (see the build plan).
3. **Switch-over, track by track.** When a track's producer branch is on its repo's main (N2) and its oracle matches on the new core, its old adapter is deleted. When every track has switched, Stable moves to `vt serve`, `workspace/` leaves git, and the Clank and Aug 25 tags are cut (N3).
4. **The bar (P8).** The gate runs fixtures only, with zero known reds. There is one view per pick, so the switchers are removed. Stable is promoted only from a green feature tree, and the README is rewritten around the scope card.

Nothing merges to main without Zach's word. Every lane ends on its branch, with its checks shown.

## 11. Trade-offs, named

- **Sharing is view-only in v1.** Editing by another person needs keys that can't write as someone else, which folder-sync v0 doesn't have.
- **An edit made on another machine waits for the writer host.** That keeps one writer per note. If the writer is off, the page shows "pending on <writer>".
- **No agent change waits for an accept** (§16; until Oct 26 every agent change was a proposal, more clicks for Zach in exchange for "you set the destination" being true). Fewer clicks, in exchange for trusting the agents and reading who did what in the records.
- **Every host recomputes state** instead of syncing it: CPU instead of uploads and trash churn.
- **Exports copy evidence.** Storage grows with shares × evidence level; the defaults (runs, no media) keep it small, and copies are made only on change.
- **One Access app per share.** The per-account cap is unchecked; if it bites, shares can group under one Access path.
- **Authorship is honest-actor.** An agent that clears its env var or drives the local page is recorded as the person (§2.5); since §16 that changes only the record, never what the agent may do.
- **Richness moves to producers.** Bespoke header tiles become L1 KPIs; proof trees become ordered gates plus a custom tab. The page loses some polish there, and the churn stops for every other track.
- **Old leaked bytes can't be purged early.** folder-sync's trash lock keeps them 30 days (§4); the leak scan runs first for that reason.

## 12. Held for the sharing addendum (0011a)

**Accounts landed first, as 0011a (2026-10-25, `0011a-accounts.md`), then sync built in, as 0011b (the same day, `0011b-sync.md`, superseding 0011a):** each person signs in with Google on vibetracks.dev (Vibe Tracks' own accounts), their machines sync their spaces under their own prefix with short-lived keys (folder-sync's per-prefix credentials, §3's ask 3), and vibetracks.dev shows them the exports their machines synced. What follows still waits.

These wait until folder-sync has per-person, per-prefix credentials, or the first collaborator syncs a space, whichever comes first. Each is additive to the v1 schemas.

- **Members and roles in `space.yaml`** (edit, view; per-person machines; edit limited to some tracks), and the writer host applying other people's edits.
- **Owner proposals for other people's edits** of status, stall rule, headline and targets, and a re-check of share membership when someone else re-parents a track.
- **Per-space event routing**, so a collaborator who syncs a company space sees its sessions and none of Zach's others, with a backfill when a session is bound late; and copying a moved track's live records into its new space.
- **Link shares** (an unguessable id as a bearer secret), with their Referer handling.
- **A publisher plug-in** that applies Access and Worker steps itself, holding its token in the OS keyring.
- **Cloud agents writing records**: a stable machine id per cloud environment, or a spool file imported by an owner machine. Until then the launching session records what a cloud agent found (§5).
- **Agent-filed needs** (`vt ask`), and **claim precision** per agent and model.

## 13. Changes to PEP 0010 and to earlier defaults

- **PEP 0010's table:** the events path is corrected (§3), and its four contracts become the eleven in §2.
- **Q2 is already done:** `cleanupPeriodDays` is 36500 in the settings every account shares.
- **Q7's "after Nov 13"** is overridden by "do now". The split is built on branches now and lands when its oracles match.
- **Q8's allowlist** is replaced by shares and the export allowlist (§4).
- **Q9's tripwire** pointed at P10, which is now a No. It becomes "stop and re-plan with Zach" (N9).
- **Q4 and Q6 stand:** branches are listed and never deleted, and main stays unpushed until Zach says so.

## 14. One concept, a track (amended 2026-10-25)

Zach, Oct 25, verbatim: "Right now we have this concept of Projects. Let the BAM robotics page looks different from the
other tracks. Please get rid of that. for me lets just have one concept. that of a track. tracks can have children
tracks. that is all that is needed to know."

This supersedes PEP 0008's "a project is its top-level row" and every place above that said project.

- **There is one concept: a track.** A track can have sub-tracks (`vibe-parent`, any depth). A top-level track is a
  track with no parent and nothing more: no other name, page, row or memory rule.
- **One page.** A track with sub-tracks uses the track page every track has, its Overview in the same order (README,
  Define, destination, KPIs, gates, rules of the road), plus a Sub-tracks section at the end. What the old project page
  added lives there, for every parent at any depth: the subtree's roll-up in one line (vt state's word, its counts, what
  waits on you, the newest activity), then each direct sub-track with the Home's moving, improving and waiting. A
  headline read ` in <track>` is a tile in the KPIs section that names the sub-track it is read in; a click on it opens
  that KPI's drill-down on the sub-track's page, the one its own tile opens (the runs, items, model pages and hover cards
  under it are that track's). The Lead/Lag Ledger page and project.js are gone; the lagging/leading chart that
  project.js held went with it (its last version: `vibetracks/home/static/project.js` at `edacfda`).
- **One route.** A track's page is `#/track/<id>`, with or without sub-tracks; no other route names one. A link written
  before Oct 25, `#/project/<id>` (or Review's `&project=<id>`), is rewritten in place to `#/track/<id>` (`&top=<id>`),
  its query kept, on load and on every hash change (core.js `VT.canonicalHash`, `VT.redirectOld`), so the address bar,
  a copied link and Back name the one page. WHY rewritten, not routed (the coordinator's re-check, Oct 25, measured on
  claudeparty, objectdb and pyblocks): on the old route a top-level track's KPI tiles, features and tests opened no
  drill-down, because the side peek's views open on a track page; with one route every peek works on a parent exactly
  as on a leaf.
- **The sidebar is one tree of tracks.** A top-level track is a row like any other (same weight, same height). "New
  track" prints `vt new <space> <id> --title … [--parent <id>]`; a row's ··· offers "New sub-track…". A leaf is simply a
  row: no chevron and no "No sub-tracks" line. Home groups by "Tree"; Review has one line per top-level track (`?top=`).
- **Memory flows down the tree.** A track's file holds the memory of every track above it, top-level first, then its
  own; each entry names the track it is filed on (`track`) with `scope: ancestor` or `track`. WHY every ancestor and not
  only the top-level one: a top-level track is no longer a second kind of thing, so a parent's rules of the road reach
  every track under it. `vt remember … --top` files on the top-level track (`--project` still works, hidden).
- **Old files still read; new files never write the old forms.** The schemas mark them `deprecated: true` and accept
  them in both modes; `vt check` warns wherever one appears and never refuses it:
  - a note's `vibe-project` (§2.1, "Deprecated keys") is read as its parent, by id or title, and `vt check` names the
    track it is read under;
  - a bundle's memory `scope: project` reads as an ancestor's (the page says "from its top-level track").
- **What stays a different word.** folder-sync calls its sync unit a project (`folder-sync init --project`), and a
  vitest suite may name a vitest project (`vibe-spec.suites.*.project`): those are other tools' names, kept.
- **Proof.** `tests/test_tracks_only.py` (the page's own files and every `vt <command> --help` never say project outside a
  comment, the one constant old links are read with aside; vt state writes no project scope; an old note and an old
  bundle still read); the Storybook story `Pages/Track · with sub-tracks` (a parent's sections measured against the same
  track with its sub-tracks cut off; a top-level parent's KPI tile, feature and test opening the same peek, at the same
  place, as the same track's do as a leaf; old links rewritten); and the live-page ruler
  `node tests/browser/one_page_per_track.mjs` (app.js's own rewrite on load and on a hash change, Back, the drill-downs).

## 15. An agent may add a track (amended 2026-10-26)

Zach, Oct 26, verbatim: "You have my permission to run these yourself, and in the future no need to ask my permission
of course to add new vibe tracks."

This amends §2.5's `create` row and its "every agent-created note is a proposal".

- **Adding a track is an agent's verb.** `vt new` inside an agent session still writes a `create` record, stamped with
  the agent, model and session as every record is; the writer host applies it on its next pass without an accept (on
  the writer host itself, at once, as a person's own edit lands). Every check a person's create passes still applies:
  the strict schema, a parent in the same space, an id no space uses, `owner_hosts`, and no key that points at files or
  steers the join (an agent's note may not set `vibe-kpi`, `-readme`, `-tabs`, `-reports`, `-spec`, nor
  `vibe-sessions` beyond the default branch rule). WHY a record even on the writer host, never a direct write: the
  record is the provenance the page shows and the person's undo names.
- **The undo.** The track file carries `added_by` (the first create record of its id, its `by`, and the latest accept
  or reject of it), and the track's Overview opens with "added by agent", who and when, and Reject. A reject
  (`vt reject <record>`, or the page; a person's or, since §16, an agent's) archives the note: the writer host sets
  `vibe-status: archived`, while the note carries no status of its own. Accepting the record again keeps the track
  (the person then unsets the status). WHY archive, never delete: a rejected track keeps its records, memory and
  producer, and nothing is lost to a click; the person can still delete the file on the writer host.
- **Superseded the same day by §16**, which removed the rest of the person-only rules this section kept (the person's
  verbs refusing inside an agent session, agent edits as proposals, `vibe-kpi` set by a person only).
- **Proof.** `tests/test_core_records.py`, `AgentAddsATrackTest`: an agent's `vt new` on the writer host is applied at
  once and on a second host after the writer's pass, with no accept; its record and the track file's `added_by` carry
  the agent, model and session; a reject archives the note once (a person's or an agent's), a later accept keeps it,
  and a note that already has a status keeps it.

## 16. Agents have no limitations (amended 2026-10-26)

Zach, Oct 26, verbatim: "Completely remove all agent-blocking permissions from Vibe Tracks. Agents should be able to do
everything a human can do." And: "Yes, agents have no limitations with Vibe Tracks."

This amends §2.5 (the "Who may" column, "every agent edit is a proposal", the person-only CLI verbs), §5's brief, §6's
Accept and Reject, §11's trade-off and §15's "everything else is unchanged". Where any of them still reads otherwise,
this section governs.

- **No verb refuses an agent.** `vt answer`, `accept`, `reject`, `ack`, `set` (every key, `vibe-kpi` and the other
  keys that point at files included), `new`, `apply` and every other verb work inside an agent session exactly as in
  the person's terminal. Exit 3 now means one thing: a key that points at files, set from a machine that is not the
  space's writer host. WHY that rule stays: it is about machines, not agents (a remote edit could point an export at
  any local file).
- **No proposals.** An agent's `edit` is applied by the writer host as a person's is (at once on the writer host);
  `vt state` writes no `destination.proposals` and no `proposed` status, and the schema keeps both as deprecated so an
  older bundle still reads. An agent's `answer` counts (`vt answers` lists it, its `ignored` is always empty), its
  `ack` dismisses, and its `accept` and `reject` decide; none is flagged in `problems`.
- **Provenance stays.** vt still stamps `by` with the agent, model and session inside an agent session. The record
  says so, the track's timeline appends "· by <agent>" to an agent's edit, create, answer, accept, reject or ack, and
  a track an agent added opens with "added by agent" (§15). `vt serve` still clears the session variables, so a click
  on the page is stamped as the person with `via: page`.
- **The brief and `vt agents-md`** no longer tell agents to stay off any verb; they say every verb is theirs too.
- **Proof.** `tests/test_core_records.py`: `AgentVerbsTest` runs answer, ack (a need and a record), accept, set
  (`priority` and `vibe-kpi`), new, remember, claim and apply inside an agent session, each exiting 0, and checks that
  every record carries the agent, model and session; `AgentAcceptTest` (an agent's reject stops an edit), `AgentEditTest`
  (an agent's set is applied and named on the timeline; an agent's edits chain), and `RemoteKpiEditTest` (an agent on
  the writer host sets `vibe-kpi`; from another machine, exit 3). `tests/test_state.py`: an agent's answer counts and
  is never flagged; an agent's edit is never a proposal. The Storybook story `Pages/Track · AddedByAgent` replaces
  `Proposal`.
