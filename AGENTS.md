# AGENTS.md — Autonomous Animation Studio

This repository is a media production system, not a generic coding sandbox. Read `CLAUDE.md`,
`brand.md`, and the relevant production skill before changing or rendering a video.

## Entry point

Use `python orchestrator/studio.py` for autonomous or scheduled work. Do not bypass its job,
budget, timeout, path, state, or proof-of-completion checks.

## Engine boundaries

| Engine | Canonical instructions |
|---|---|
| Remotion/TSX | `.claude/skills/make-short/SKILL.md` and `.claude/skills/vidtsx-2d-generator/SKILL.md` |
| Generative video | `.claude/skills/make-ai-short/SKILL.md` |
| Collage documentary | `.claude/skills/make-vox/SKILL.md` |
| Pencil2D | `.agents/skills/autonomous-animation-studio/SKILL.md` plus `studio.py render-pencil` |
| Sound design | `.claude/skills/suggest-sfx/SKILL.md` |

Pencil2D is a subprocess engine. Never automate its desktop UI. Version 1 renders existing `.pclx`
or `.pcl` projects only. Do not claim prompt-to-Pencil project synthesis is implemented.

## Non-negotiable rules

- Run commands from the repository root.
- Reuse catalogs and existing media before paid generation.
- Calculate and record expected cost before a paid call; never exceed `autonomy.maxCostUsd`.
- Never regenerate a locked character from text.
- Render and inspect representative frames at phone scale before a full render.
- Never publish in version 1. Produce a publish package and stop at the policy-selected state.
- Keep projects and outputs inside the repository. Never use `..` to escape the workspace.
- Use argv-safe subprocess calls. Do not interpolate untrusted prompts into shell commands.
- Preserve paid, non-reproducible assets and their provenance sidecars.
- Do not report completion until `orchestrator/runs/<job-id>/result.json` satisfies the contract in
  `orchestrator/README.md` and every listed artifact exists.

## Verification

For orchestrator changes:

```bash
python -m py_compile orchestrator/studio.py
python -m unittest discover -s orchestrator/tests -v
python orchestrator/studio.py run-channel orchestrator/channels/example.json --dry-run
```

For media changes, also run the QA and render commands required by the selected production skill.
