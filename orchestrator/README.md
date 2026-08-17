# Autonomous Animation Studio

This directory turns the existing media factory into a scheduler-safe, model-driven animation system.
It combines three distinct responsibilities without coupling their internals:

| Layer | Repository/runtime | Responsibility |
|---|---|---|
| Control plane | DeepSeek Harness | Agent loop, tools, bash/code execution, skills, background jobs, session logs |
| Media product | This repository | Script, beats, Remotion, voice, captions, SFX, collage, generative video, QA |
| Traditional animation engine | Pencil2D | Editable `.pclx`/`.pcl` projects and deterministic headless export |

The control plane does not manipulate a desktop UI. Pencil2D is invoked through its CLI in an
isolated subprocess. Remotion remains the final compositing timeline for the existing TSX,
generative, and collage tracks, and for future hybrid compositions.

## Runtime flow

```text
Cloud scheduler
    |
    v
studio.py run-channel
    |  creates a versioned MediaJob and idempotency slot
    v
DeepSeek Harness --profile headless
    |  loads AGENTS.md + .agents skill + existing production skill
    |  uses bash, code execution, media tools, and background jobs
    v
Engine router
    +-- remotion    -> make-short
    +-- generative -> make-ai-short
    +-- collage    -> make-vox
    +-- pencil2d   -> Pencil2D CLI adapter
    +-- hybrid     -> Pencil2D/generative assets inside a Remotion timeline
    |
    v
Phone-scale frame QA + full render + audio mix
    |
    v
result.json proof contract
    |
    +-- completed
    +-- awaiting-approval
    +-- rejected as failed by the orchestrator
```

A model response is not proof of completion. The orchestrator only accepts a run when
`orchestrator/runs/<job-id>/result.json` points to real, non-empty artifacts, records actual cost
within budget, and includes frame-level QA evidence.

## Requirements

- Python 3.10+
- DeepSeek Harness available as `dsh`, or set `DSH_BIN`
- `DEEPSEEK_API_KEY` in the process environment or repo `.env`
- Existing repo requirements: Node, Remotion dependencies, `ffmpeg`, `ffprobe`
- Pencil2D available as `pencil2d`, or set `PENCIL2D_BIN`
- Linux headless Pencil2D: Qt offscreen plugin, or `xvfb-run` with `headlessMode: "xvfb"`

The existing ElevenLabs, Gemini, and fal.ai keys stay in `.env`. Paid generation is bounded by each
job's `autonomy.maxCostUsd`.

## Simple prompt

Create a job without running it:

```bash
python orchestrator/studio.py create \
  --prompt "Make a 40-second animated short explaining why binary search is fast"
```

Inspect the exact model task without spending anything:

```bash
python orchestrator/studio.py create \
  --id binary-search-demo \
  --prompt "Make a 40-second animated short explaining why binary search is fast" \
  --run --dry-run
```

Run it:

```bash
python orchestrator/studio.py run orchestrator/jobs/generated/binary-search-demo.json
```

Useful commands:

```bash
python orchestrator/studio.py validate path/to/job.json
python orchestrator/studio.py route path/to/job.json
python orchestrator/studio.py prompt path/to/job.json
python orchestrator/studio.py run path/to/job.json --dry-run
python orchestrator/studio.py run path/to/job.json --force
```

`--force` creates a new attempt for an already-finished job. It never bypasses the cost, QA, path,
or proof checks.

## Scheduled channel

A channel file is a recurring brief. The external scheduler owns cron semantics; the orchestrator
owns one idempotent job per scheduler slot.

```bash
python orchestrator/studio.py run-channel orchestrator/channels/example.json --dry-run
python orchestrator/studio.py run-channel orchestrator/channels/example.json
```

The channel prompt can use:

- `{channel_id}`
- `{slot}`
- `{date}`

The default slot is formatted with `slotFormat`. A daily channel therefore generates one stable job
ID per UTC day. Repeated delivery of the same scheduler event does not create duplicate content.
Use `--slot` to replay or backfill a specific slot.

The checked-in example is disabled deliberately. Copy it, customize it, and set `enabled` to `true`
when its budget and brief are correct.

## Media job contract

Jobs follow [`media-job.schema.json`](media-job.schema.json). A minimal job is:

```json
{
  "$schema": "../media-job.schema.json",
  "version": 1,
  "id": "binary-search-demo",
  "prompt": "Make a short explaining binary search.",
  "engine": "auto",
  "autonomy": {
    "publishMode": "disabled",
    "maxCostUsd": 3,
    "maxRuntimeMinutes": 90
  }
}
```

### Deterministic engine routing

An explicit engine always wins. `auto` uses these stable rules:

1. A `pencil2d` object, `Pencil2D`, or `.pclx` routes to `pencil2d`.
2. Vox/paper-collage language routes to `collage`.
3. AI-video, video-model, or locked-character language routes to `generative`.
4. Everything else routes to `remotion`.

This routing is code, not an unobservable model preference. It can be tested and versioned.

## Pencil2D

Pencil2D currently renders an existing editable project or template. It does not yet compile a new
`.pclx` file from a scene manifest.

```json
{
  "version": 1,
  "id": "pencil-template-demo",
  "prompt": "Render the configured hand-drawn animation for vertical social delivery.",
  "engine": "pencil2d",
  "format": {
    "width": 1080,
    "height": 1920,
    "fps": 24,
    "durationSeconds": 15
  },
  "pencil2d": {
    "project": "pencil-projects/template.pclx",
    "outputs": ["orchestrator/runs/pencil-template-demo/final.mp4"],
    "camera": "Camera Layer",
    "startFrame": 1,
    "endFrame": "last",
    "transparent": false,
    "headlessMode": "offscreen"
  }
}
```

Validate and render without an LLM call:

```bash
python orchestrator/studio.py render-pencil path/to/job.json
```

The adapter:

- uses an argv array, never shell interpolation;
- confines projects and outputs to the repository;
- strips credential-shaped and `DSH_*` variables from the Pencil2D child;
- gives each render isolated Qt/XDG state;
- terminates the entire process group on timeout;
- supports repeated `--export` outputs, camera, dimensions, frame ranges, and transparency;
- verifies that every requested output produced non-empty files.

For cloud Linux, use `headlessMode: "offscreen"` when the Qt offscreen plugin is present. Use
`"xvfb"` when the image provides `xvfb-run`. `"native"` is intended for an attended workstation.

## Proof-of-completion

The headless agent must create:

```text
orchestrator/runs/<job-id>/result.json
orchestrator/runs/<job-id>/publish-package.json
```

The result must contain:

- the exact job ID and routed engine;
- `completed` or `awaiting-approval`, as dictated by policy;
- actual paid cost at or below the job budget;
- at least one real, non-empty video artifact inside the repository;
- `qa.passed: true` and at least one inspected frame;
- a real publish-package file.

The publish package should contain platform-ready title, description, caption, hashtags, thumbnail
frame, media path, content provenance, and any rights/cost notes. Version 1 never calls a social
publishing API. `publishMode: "approval"` stops at `awaiting-approval`; `"disabled"` produces the
package for manual use.

## State and idempotency

Runtime files are intentionally gitignored:

```text
orchestrator/jobs/generated/   prompt-created jobs
orchestrator/runs/<job-id>/    task, logs, artifacts, proof
orchestrator/state/<job-id>.json
```

State transitions are:

```text
planned -> running -> completed
                  \-> awaiting-approval
                  \-> failed
```

A completed scheduler slot is not run twice unless `--force` is supplied. Long-running commands are
bounded by `maxRuntimeMinutes`, and their stdout/stderr are persisted rather than held unboundedly in
memory.

## Cloud deployment

[`deploy/kubernetes/cronjob.yaml`](deploy/kubernetes/cronjob.yaml) is the reference scheduler. The
runtime image must contain the tools listed above, and `/workspace` must be a persistent checked-out
copy of this repository. Store API keys in a Kubernetes Secret, not in the image or channel file.

Production recommendations:

- `concurrencyPolicy: Forbid` per channel;
- one workspace/PVC or isolated worktree per channel;
- object-storage upload after completion;
- separate platform publisher service with scoped OAuth credentials;
- egress policy that only allows required model/media APIs;
- CPU/memory/ephemeral-storage limits;
- alert on `failed` state or budget rejection;
- retain result manifests and provenance even after large render artifacts expire.

## Next phases

1. **Pencil manifest compiler**: compile a versioned scene/keyframe manifest into a new `.pclx`
   project through a supported Pencil2D import command, rather than editing archive internals.
2. **Typed Harness tools**: promote `studio.py` operations into model-facing Cordis tools while
   preserving this CLI as the stable execution boundary.
3. **Publisher adapters**: YouTube, TikTok, Instagram, and LinkedIn adapters with scoped credentials,
   idempotency keys, draft mode, approval records, and post-publish reconciliation.
4. **Content memory**: channel topic ledger, duplicate detection, performance feedback, and
   experiment selection.
5. **Distributed render workers**: queue-backed Remotion/Pencil workers, artifact storage, retries,
   and per-stage observability.
