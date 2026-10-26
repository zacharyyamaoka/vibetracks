# Open questions from PEP 0011 (Oct 20)

### N1. Spaces: `zach` (private: vibetracks, pyblocks, aruco-studio, bernini3d, mag) and `bam` (BAM Robotics with grasping, rig and ruckig, kinsim, detection, fivebar, kincal, scantunnel; objectdb; tycoon with tycoon-crm). Is that the split?

- **Recommendation:** Yes. Put anything you might ever share with BAM people in `bam`, and keep personal work in `zach`.
- **Default if Zach says nothing:** As listed. A track can move later by moving its note file; its id, shares, memory and answers survive.

### N2. Each per-track lane leaves its producer change on a new `vt/<track>-producer` branch in that track's own repo (bam_ws, bam_ruckig, pyblocks, aruco-studio, bernini3d, object-database, tycoon). A track keeps tracking only once that branch is on the repo's main, or wherever its loop runs. Land each branch when its row's checks are green?

- **Recommendation:** Yes, row by row after you read its handoff. Land rig first (deadline Oct 22). Land grasping and aruco-studio only with their owners, whose loops and agent are live.
- **Default if Zach says nothing:** Nothing is merged without your word. Each track shows its one verification run, then reads stale (truthfully). Its old adapter keeps today's page working until the branch lands.

### N3. At the end of P1, tag and remove the Aug 25 panel (vibetracks/static, server.py, tracks.py, model.py) and the Clank plugin (clank/, 16.9k lines of TS)? The plugin can't run once /projection goes.

- **Recommendation:** Yes. Tag `archive/aug25-panel` and `archive/clank-plugin-2026-10`, then remove both from the tree.
- **Default if Zach says nothing:** Tagged and removed at the end of P1, after the per-track switch-overs. Either can be restored from its tag.
- **Decided (Zach, Oct 25):** the plugin is removed; tagged archive/clank-plugin-2026-10 (local). The Aug 25 panel half stays open.

### N4. The frozen test tests/test_home_live.py:233 has a bug (it indexes tuples as dicts), and it reads live sessions. Fix it, or retire it into the live-data suite?

- **Recommendation:** Retire it into the non-gate 'live' suite. Core lane A's fixture golden and the oracle's join snapshot replace what it measured.
- **Default if Zach says nothing:** Quarantined from the gate and named in every handoff until you say.
- **Moot (Oct 25):** the test ran the plugin's backend, so it was removed with the plugin (N3).

### N5. Sharing in v1 is view-only: a share shows an export to you, named people, a company domain or the public, behind Cloudflare Access. Editing by other people waits for folder-sync's per-person keys (addendum 0011a), because v0's one bucket key would let a second person read every space and write as any machine. The first share is `me`; the public company dashboard waits until a producer writes a company number (0 of 11 are measured). OK?

- **Recommendation:** Yes. When you want the company page, it is one file (`shares/public.yaml` in `bam`, tracks listed one by one), previewed with `vt serve --as public` before anything goes out.
- **Default if Zach says nothing:** As stated: no public share, and only your machines sync or edit.

### N6. Two opt-in hooks, both standing config. (a) One line in the settings your accounts share, so a Claude session bound to a track prints a 3-line pointer to `vt brief <track>`. (b) Codex hooks, trusted once per machine in Codex, which give Codex liveness and asks.

- **Recommendation:** (a) Yes, once core lane F ships `vt brief`: it is the cheapest way to make every agent start from the brief. (b) Yes, on the workstation first, after checking whether Codex runs hooks inside its sandbox (if it does, they can't write the spool).
- **Default if Zach says nothing:** Neither. Claude sessions are read from logs. Codex liveness and asks show as unknown, never idle. Agents find the brief through `vt agents-md` blocks in the repos you opt in.

### N7. The Auditor tab becomes the claims of kind `audit`. Add one line to your llm-judge skill so the session that runs an audit records `vt claim <track> audit --verdict … --file …` after each round? (The sandboxed judge itself can't write.)

- **Recommendation:** Yes. It is one agent-neutral line, and it retires the core's audit-file parser.
- **Default if Zach says nothing:** The skill is unchanged. Existing audit files are backfilled once, and new audits appear only when someone records them.

### N8. The one-line install needs the code on GitHub or PyPI. Publish from a new public history made from the split tree (never by making the existing repo public: its history holds real notes, private paths and bench figures), once `vt check --publishable` passes on the tree and on `git log --all -p`?

- **Recommendation:** Yes, both push and PyPI at that point. A PyPI version can't be replaced, so not before.
- **Default if Zach says nothing:** Nothing is published (research Q6 stands). This machine installs from the checkout with `uv tool install --editable /home/bam/vibetracks`.

### N9. The research note's tripwire (Q9) said 'adopt P10 if the split isn't merged within 4 weeks'. P10 is now a No. Change it to 'stop and re-plan with you'?

- **Recommendation:** Yes.
- **Default if Zach says nothing:** Changed to 'stop and re-plan with you'.

### N10. Three person verdicts the lanes will propose. kinsim: paused (its loop has been dead for 16 days). mag: archived (14 days, no KPIs). can12 and can16: retired as tracks, with their history kept as a deployment facet of rig. Accept?

- **Recommendation:** Yes to all three.
- **Default if Zach says nothing:** can12 and can16 are retired as tracks (PEP 0005 already says a deployment isn't a track) and their numbers live on under rig. kinsim and mag stay computed (stale) until you accept the proposals.

### N11. Grasping's headline: sppm from the champion's whole-bench points (the bench's own level-0 KPI), or picks_per_hour (today's north-star tile, but marked retired, level null, in the bench's live catalog)?

- **Recommendation:** sppm, with `headline_role: champion`, so reference runs and weak candidates never move it. Keep picks_per_hour as an L1 KPI if the bench still computes it.
- **Default if Zach says nothing:** sppm (champion), named as the expected difference in grasping's oracle check.

### N12. This branch (claude/vibetracks-bottom-panel) is not based on main 6ca26f2, which adds aruco-studio's note, descriptor and a tests/test_home_live.py edit. Merge main into the branch before the core lanes start? Nothing lands on main either way.

- **Recommendation:** Yes: it only updates your feature branch, and every core lane then starts from the same tests.
- **Default if Zach says nothing:** No merge. The barrier reads notes and descriptors from main at a named sha (asserting 12 and 5), so no data is missed, and the two branches meet when you land them.
