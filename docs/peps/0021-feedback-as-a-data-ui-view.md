---
type: decision
id: "0021"
title: "Feedback is a view: one dataset, one .base, no hand-rolled table"
package: vibetracks
status: accepted
date: 2026-10-30
tags: [decision]
---

# 0021 — Feedback is a view: one dataset, one .base, no hand-rolled table

- **Status:** accepted 2026-10-30.
- **Source:** Zach, 2026-10-30: "lets make this the last time I design a data UI"; "The core underlying model on all of these things in like aunderlying dataset, and then views on that dataset."
- **Builds on:** 0013 (the dataset and the `.base` are the contract with data-ui), 0018, 0020.
- **Supersedes:** 0018 §the plain table.

## The fork

PEP 0018 hand-rolled a `<table>` because data-ui's table could not edit a cell, and so lost column resize, reorder, grouping and saved views. The missing pieces went into data-ui (CONTRACT §37, §38: inline cell edit, `display: media`, add row, `persistView`, the record page), and the tab became `<data-views>` over `<space>/views/feedback.base`.

## Decisions

- **A row is an object with `type` and `track`.** The tab is the base filtered to this track and type, so Spec, Iterations and References can join as more views without another table.
- **Every row write goes through `F.store`.** data-ui knows only the dataset and its hooks. WHY: Zach leans toward one `.md` per row; swapping the store must not touch the view or the `.base`.
- **The `.base` is a plain file, one per machine, seeded once.** The page writes it through `act/base`; an agent edits the file. `act/base` has no CLI verb because the file is the agent's half (Principle #1).
- **An opened row is a page:** short properties on top, long and media properties as sections below.

## Known limits

- A reload within about a tick can open on the old view until the next push corrects it.
- Short properties on the record page are read-only; edit them in the table.
- The record panel's remembered width across a reload is measured in data-ui, not in Vibe Tracks.
