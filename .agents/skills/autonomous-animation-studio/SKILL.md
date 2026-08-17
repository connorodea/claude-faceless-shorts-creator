---
name: autonomous-animation-studio
description: Orchestrate a complete animation job from a versioned MediaJob using DeepSeek Harness tools, deterministic engine routing, existing faceless-shorts production skills, Pencil2D headless rendering, cost limits, frame QA, durable artifacts, and a proof-of-completion manifest. Use for scheduled channels, simple prompt-to-video requests, multi-engine or hybrid animation, Pencil2D project rendering, autonomous content production, and recovery of an interrupted studio run.
---

# Autonomous Animation Studio

Operate through `python orchestrator/studio.py`. The CLI is the stable policy and execution boundary;
do not recreate its routing, state, path validation, subprocess, or result checks ad hoc.

## Start

1. Read `AGENTS.md`, `CLAUDE.md`, `brand.md`, the media job, and
   `orchestrator/README.md`.
2. Confirm the routed engine with `python orchestrator/studio.py route <job>`.
3. Load the exact production skill for that engine:
   - `remotion` -> `.claude/skills/make-short/SKILL.md`
   - `generative` -> `.claude/skills/make-ai-short/SKILL.md`
   - `collage` -> `.claude/skills/make-vox/SKILL.md`
   - `pencil2d` -> this skill and `render-pencil`
   - `hybrid` -> this skill plus every participating engine skill
4. Load `vidtsx-2d-generator` for any Remotion timeline and `suggest-sfx` for sound design.

## Execution contract

- Treat the normalized MediaJob as authoritative for prompt, format, platforms, budget, runtime,
  engine, and publishing policy.
- Reuse media-library assets before generating new ones.
- Fact-check factual scripts before writing the final beats.
- State and record the expected cost before each paid operation. Stop before exceeding the job's
  total budget.
- Preserve the existing artifact layout and production-track conventions.
- Run registry generation before Remotion frame or full renders.
- Inspect representative frames at phone scale. Check frame 0, every major beat boundary, payoff,
  captions/safe areas, and the final loop frame.
- Publishing is outside version 1. Produce metadata and a publish package only.

## Pencil2D

Render the job's existing project with:

```bash
python orchestrator/studio.py render-pencil <job-path>
```

Never drive Pencil2D's GUI. Do not unzip and hand-edit `.pclx` internals. The adapter supplies the
project, repeated exports, camera, dimensions, frame range, transparency, isolated Qt state,
timeout, process-tree cleanup, and output verification.

For `hybrid`, render Pencil2D first and import the resulting video or image sequence into one final
Remotion composition. Remotion owns final captions, audio, format, and delivery render.

## Completion proof

Create `orchestrator/runs/<job-id>/publish-package.json` with platform-ready copy, thumbnail frame,
media path, provenance, cost, and rights notes.

Then create `orchestrator/runs/<job-id>/result.json` exactly as requested in the headless task. It
must list real repository-relative artifacts, actual cost, QA evidence, publish mode, and the publish
package. At least one non-empty video and one inspected frame are required.

Do not end with a prose-only success claim. The orchestrator treats a missing or invalid result file
as failure even when the model process exits successfully.
