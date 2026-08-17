# CLAUDE.md — claude-faceless-shorts-creator

A **faceless-shorts factory** driven by coding agents. Three proven production tracks live in this
repo; the autonomous control plane can route to them or to an external Pencil2D project renderer.

| The user asks for… | Skill | Pixels come from | Projects live in |
|---|---|---|---|
| "make a short about X" (default) | `/make-short` | 100% TSX (Remotion animation) | `shorts/short-N-<niche>/` |
| "make an AI video short", "blue-man video" | `/make-ai-short` | a fal video model (locked recurring character) | `ai-shorts/<series>/` |
| "vox style / documentary / explainer short" | `/make-vox` | layered paper-collage (AI images + cutouts) | `vox-shorts/vox-N-<topic>/` |
| existing Pencil2D project or hybrid | `autonomous-animation-studio` | headless Pencil2D CLI, optionally composited in Remotion | configured `.pclx`/`.pcl` + `orchestrator/runs/` |

All production tracks share the same backbone: a `beats.json` contract, ElevenLabs voice with
word-exact captions (`gen_voice.py`), frame-by-frame QA at phone scale, library-first SFX
(`/suggest-sfx`), optional music bed, seamless frame-0==last-frame loops, no CTA outros. TSX crash
rules live in `/vidtsx-2d-generator`.

## Autonomous control plane

Use `python orchestrator/studio.py` for prompt-driven, scheduled, Pencil2D, or multi-engine work.
Read `AGENTS.md`, `.agents/skills/autonomous-animation-studio/SKILL.md`, and
`orchestrator/README.md`. The orchestrator owns deterministic routing, budgets, timeouts, durable
state, Pencil2D process isolation, and proof-of-completion. Do not bypass it for an autonomous run.

Pencil2D is never GUI-automated. Version 1 renders existing `.pclx`/`.pcl` projects only. The job is
not complete until `orchestrator/runs/<job-id>/result.json` points to real video artifacts and records
frame-level QA and actual cost.

## Layout

```text
tools/            Python tools: gen_voice, gen_sfx, gen_music, mix_sfx, mix_music, gen_chords,
                  gen_image, gen_clip, bakeoff_clip, cutout, capture_web
remotion/         the Remotion project — src/lib/ (shared + niche kits incl. collage.tsx),
                  src/shots/{short-N, ai-N, vox-N}/
media/            Remotion's public root: library/ (reusable: sfx, music, logos)
                  + projects/<proj>/ (media for ONE video — incl. committed AI clips & layers)
shorts/           TSX shorts: script.md, beats.json, sfx-plan.json each
ai-shorts/        generative shorts: + character.json (LOCKED reference), shot sidecars, IDEAS.md
vox-shorts/       collage shorts: + DESIGN.md (the visual language — read before any vox work)
brand.md          the style contract every skill reads (palette, motion, safe areas, SFX taste)
IDEAS.md          the TSX-shorts idea bank + niche ranking
.claude/skills/   make-short, make-ai-short, make-vox, vidtsx-2d-generator, suggest-sfx
.agents/skills/   provider-neutral autonomous studio instructions for DeepSeek Harness
orchestrator/     media jobs, scheduler entrypoint, Pencil2D adapter, state/proof contracts, deploy
```

## Conventions (hard rules)

- **Run everything from the repo root.** Tools resolve engine paths (media/library, catalogs)
  against their own location, but project paths (`shorts/...`) against the CWD.
- **Python:** any Python 3.10+ — the core pipeline is stdlib-only. Only vox layer production
  needs extras: `pip install pillow rembg` (cutout.py) and `pip install playwright &&
  playwright install chromium` (capture_web.py). `ffmpeg`/`ffprobe` and `node`/`npx` on PATH.
- **API keys** live in `.env` at the repo root (copy `.env.example`). Never commit `.env`.
  DEEPSEEK_API_KEY = Harness · ELEVENLABS_API_KEY = voice/SFX/music · FAL_KEY = AI clips + images ·
  GEMINI_API_KEY = images.
- **Registry is generated:** after adding/renaming a shot, `cd remotion && npm run gen`
  (`frames.mjs`/`render-all.mjs` do NOT run it themselves).
- **Media rules:** `media/library/` is for CROSS-VIDEO reusable assets only (each with a
  catalog). Anything generated FOR ONE video (story frames, AI clips, collage layers) goes in
  `media/projects/<proj>/`, referenced as `staticFile('projects/<proj>/x')`. Reuse before you
  generate — check the catalogs first.
- **Committed vs gitignored media:** AI-generated clips and collage layers in
  `media/projects/` ARE committed (paid, non-reproducible pixels). `*/voice/` and `*/output/`
  are gitignored everywhere (regenerable); `ai-shorts/*/shots/*.mp4` working copies too — the
  canonical clip lives in `media/projects/<name>/`.
- **Costs (ai-shorts only):** state the derived generation cost BEFORE spending it, and never
  regenerate a locked character from text (see `/make-ai-short`'s iron rules). Autonomous jobs
  additionally enforce a total `maxCostUsd`.
- **QA is not optional:** render frames at phone scale and READ them before any full render.
- **Publishing is not implemented in orchestrator v1:** create a publish package and stop at
  `completed` or `awaiting-approval`; do not call platform APIs.
