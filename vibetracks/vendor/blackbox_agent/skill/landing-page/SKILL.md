---
name: landing-page
description: Build or improve a Blackbox agent landing page with actual task evidence, interactive 3D for spatial behavior, and traceable original prompts.
---

# Build a Blackbox landing page

1. Read the track's objective, agent guide, progress and last admissible result. Identify what the visitor came to understand, which evidence supports it and what remains to be measured.
2. Keep the stock site and dashboard entrance. Use `site/nav.json`, existing landing settings, stocked evidence components and an authored agent guide. Reach for a landing or component override when a stock slot cannot express the requirement.
3. Lead with the track's current answer and the evidence that explains it. For spatial behavior, show the real model, scene and relevant motion in an orbitable 3D view. Use saved playback from the displayed evaluation when it exists. Explain what playback shows, which controls matter, and whether the evidence is simulated or physical. For an interaction, capture a short muted film from the actual verified journey and provide controls and a fallback.
4. Place compact progress and diagnostic views beside the explanation where they help an immediate decision. Link each diagnostic to its underlying result or report. Let the stock dashboard hold history and full scoring. Mark planned, pending and unmeasured results explicitly.
5. Link the source that shaped the objective. Register relevant original sessions in [`sources/transcripts.json`](https://github.com/zacharyyamaoka/blackbox_agent#original-session-transcripts) by full session ID and real start time. Use the local Agents view to verify the prompt. Keep exports, access paths and raw runs outside the published build. Cite only approved public material on a public landing.
6. Build the committed ref and run `blackbox check`. Drive the landing in Chromium at desktop and phone widths. Play and orbit any 3D evidence, open an underlying result, follow the dashboard entrance and inspect the screenshots. If the track has transcript references, follow one to its original words locally and confirm the public build omits those bytes.

## Scenario checks

- A scored spatial warm-up track leads with recorded 3D motion and explains the two warm-up decisions. Its measured simulation and physical status are distinct.
- A pre-evaluation track explains the planned verification and links to the ruler. It displays no invented score or synthetic proof.
- A track with mixed source availability gives local readers the right session and displays a clear unavailable state when the export is absent. Its public output carries only cleared references.
- An existing landing missing one kind of evidence adds the smallest stock extension that answers the question and verifies the goal, evidence and navigation on the displayed ref.
