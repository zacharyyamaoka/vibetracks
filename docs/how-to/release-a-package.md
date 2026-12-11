# How to release a package (ratchet and release)

A package is stable only when it has a release: a gate it passed, a git tag on the commit that passed it, and one note in the release
register ([PEP 0034](../peps/0034-release-register.md)). Three steps, in this order: **define good**, **achieve good**, **release**.
Raising the bar later is a new version, never an edit of a passed one.

Below, `/home/bam/<repo>` is the package, `vX.Y` its new version and `N` the number of tests that passed.

## 1. Define good: a gate that can fail

- [ ] The README has `## API`: one line per public name or command. Each line is a promise.
- [ ] `tests/test_api.py` has one test per promise, named after it. Public imports only, no network, no device.
- [ ] A promise → test table sits in the README's `## Release gate` (or `docs/explanation/release-gate.md`), with **one** re-run line.
- [ ] The gate is committed **before** the work that makes it pass, and whoever implements does not edit it.

An agent box (`~/<name>_agent`) uses its frozen ruler in `OBJECTIVES.md` and its scorecard as the gate instead.

## 2. Achieve good

- [ ] The whole suite is green **twice** from a clean environment:

```bash
env -u VIRTUAL_ENV uv run --isolated --directory /home/bam/<repo> --extra test python -m pytest -q
```

- [ ] The gate was seen to fail: break one promise, see red, restore it, see green. Write down what you broke and how many tests went red.
- [ ] The version in `pyproject.toml` says `X.Y`, and that commit is the one that was green.

## 3. Release: tag, push, note, check

- [ ] An annotated tag on the green commit. The message is always `vX.Y: release gate green, N passed`:

```bash
git -C /home/bam/<repo> tag -a vX.Y -m "vX.Y: release gate green, N passed"
```

- [ ] Push the commit's branch and the tag. **Stop and ask Zach** if the push publishes a package (PyPI) or makes a private repo public.

```bash
git -C /home/bam/<repo> push origin vX.Y
```

- [ ] File the note with `vt release add`. Never write the note by hand, and never edit a passed one.

```bash
vt release add --subassembly "<repo>" --version vX.Y --gate "tests/test_api.py, one test per README API promise, plus the full suite, green twice" --result "N passed x2; gate seen to fail (<what you broke> -> M red)" --evidence "<repo> @ <short sha>, tag vX.Y pushed" --rerun "env -u VIRTUAL_ENV uv run --isolated --directory /home/bam/<repo> --extra test python -m pytest -q" --next "<what the next version needs>" --tracks <track id>
```

- `--evidence` starts with `<repo folder name> @ <short sha>` and names the tag as `tag vX.Y`. The checker reads the repo, the commit and
  the tag from exactly those words.
- `--rerun` is one line that runs from a fresh shell: absolute paths, no `cd`.
- WHY not by hand: a hand-written value that holds `: ` (a colon and a space) is not valid YAML, and the whole note then reads as no
  release at all. `vt release add` quotes it.
- A second `vt release add` for the same version is refused and names the next version. That is the ratchet.

- [ ] Check the register. It reads only and exits non-zero on any finding:

```bash
vt release check --repo /home/bam/<repo>
```

`vt release check` reports a note that can't be parsed, a note with no re-run line, a commit or tag a note names that its repo no longer
has, a tag that moved, and, for each `--repo`, a release-looking tag (`vX.Y`, `<package>-vX.Y`) with no note. A repo a note names is
looked for as `~/<name>`; add `--root <folder>` if it lives elsewhere. Tags older than a repo's first registered release count as
history; `--all-tags` asks for them too. A finding in someone else's note is theirs to fix: report it, don't repair it.

## Hardware packages: the gate runs on the twin

The release gate of a driver, a routine or a robot description runs on the simulated twin: no serial port, no CAN bus, so anyone can
re-run it anywhere. Green on the twin is the release (for example `v0.1`).

Green on the real hardware is a **separate, later version** (for example `v1.0`) with its own gate, its own tag and its own note. Never
edit the twin release's note to say "now also real". Say what the real rung needs in the twin note's `--next`.

## Milestones point at release notes

A milestone cell (`cells/` in [bam_roadmap](https://github.com/zacharyyamaoka/bam_roadmap), moved out of the vault 2026-12-10) does not repeat any gate. Its `needs` list holds one wikilink per release it
stands on, and each link is the release note's file name, `<subassembly> <version>`:

```yaml
needs: ["[[Pendulum CAN 15 (twin) v0.1]]", "[[driver_moteus v0.1]]"]
```

A milestone is reached when every note in `needs` exists, `vt release check` is green for those repos, and the milestone's own gate is
green. A member that raises its bar is a new release note, and the milestone's `needs` moves to it.
