---
type: decision
id: "0029"
title: "`vt set --why`: a reason on the edit record"
package: vibetracks
status: accepted
date: 2026-11-25
tags: [decision]
---

# 0029 — `vt set --why`: a reason on the edit record

- **Status:** accepted 2026-11-25, on `vt/set-why` (lane W of the Vibe Tracks Agent).
- **Source:** the Agent Activity Agent (`vibetracks_agent`, its PEP 0002) asks Zach in Review whether a dormant legacy
  note track is still important. When he answers "Pause it" it runs the pause for him, and its ruler counts the status
  change as Zach's only when the record's `why` cites his person-signed answer. Legacy note tracks are notes, not boxes,
  so `vt pause` (tree.json, PEP 0024 / 0027) cannot be used; they change status with `vt set <track> status paused`.
- **Builds on:** 0011 §2.5 (the `edit` record, `by` stamped by vt), 0027 (`vt pause --why`), 0020 (parity).
- **Changes:** one optional field on one verb. No new record type, no schema change: `vt-record-1` already has
  `why` (a string, at most 500 characters).

## Decision

1. `vt set <track> <key> <value…> [--unset] --why "<text>"` writes the `edit` record with `"why": "<text>"`, exactly as
   typed (never trimmed or normalised). No `--why`, no `why` key (never an empty one). `by` is still stamped by vt, so an
   agent's session shows `agent` and `sid`.
2. **A key that points at files** (`WRITER_ONLY_KEYS`: `vibe-kpi`, `-readme`, `-tabs`, …) is written straight into the
   note on the writer host and leaves no record. `--why` there is **refused** with a message, and nothing is written. WHY:
   a reason with nowhere to live must not be silently dropped.
3. More than 500 characters is refused before anything is spooled (the schema's bound).
4. The record travels unchanged: spool, ingest, the second host's copy, `vt apply` (which decides on it but never
   rewrites it) and `vt state` (which carries the raw records).

## Parity (principle #1)

- The page's `act/set` accepts the same optional `why` (a string, at most 500), so the write path is the same for a
  person or an agent over HTTP.
- The page has **no why input yet**: the rename control and any status control send no `why`. A person typing in the plain
  file has no record to attach a reason to; that is the same exception as `vt set` itself (an edit is a record, the file
  is the result).

## Proof

`tests/test_core_records.py::SetWhyTest` (byte for byte with a quote, a tab and non-ASCII; agent `by`; no key without the
flag; survives a second host and the writer's apply; refused on a writer-only key; refused over 500) and
`tests/test_schemas.py` (accepts a string, rejects a non-string).
