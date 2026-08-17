"""Harness task construction and file-backed proof-of-completion validation."""
from __future__ import annotations

import json
import shlex
from pathlib import Path
from typing import Any

from .base import (
    Engine,
    MediaJob,
    PublishMode,
    ROOT,
    RunPaths,
    StudioError,
    _boolean,
    _integer,
    _number,
    _object,
    _string,
    read_json,
    relative_to_root,
    resolve_repo_path,
)


def engine_skill(engine: Engine) -> str:
    return {
        Engine.REMOTION: "make-short",
        Engine.GENERATIVE: "make-ai-short",
        Engine.COLLAGE: "make-vox",
        Engine.PENCIL2D: "autonomous-animation-studio",
        Engine.HYBRID: "autonomous-animation-studio",
        Engine.AUTO: "autonomous-animation-studio",
    }[engine]


def build_harness_task(job: MediaJob, paths: RunPaths) -> str:
    publish_instruction = (
        "Publishing is disabled. Do not call any social-platform publishing API."
        if job.autonomy.publish_mode is PublishMode.DISABLED
        else "Prepare a publish-ready package, then stop in awaiting-approval state. Do not publish."
    )
    pencil_instruction = ""
    if job.routed_engine in {Engine.PENCIL2D, Engine.HYBRID}:
        pencil_instruction = f"""
## Pencil2D boundary

Pencil2D is a deterministic subprocess engine, never a GUI automation target. Render the configured
project with:

```bash
python orchestrator/studio.py render-pencil {shlex.quote(str(job.source_path))}
```

For a hybrid job, use the Pencil2D render as an input layer in the final Remotion timeline. This
version renders existing `.pclx`/`.pcl` projects; do not pretend it can synthesize a new Pencil2D
project from scratch.
"""

    normalized_json = json.dumps(job.raw, indent=2, ensure_ascii=False, sort_keys=True)
    expected_status = "awaiting-approval" if job.autonomy.publish_mode is PublishMode.APPROVAL else "completed"
    skill = engine_skill(job.routed_engine)

    return f"""# Autonomous animation job: {job.job_id}

You are operating the animation studio in `{ROOT}`. Complete the job, prove completion with files,
and stop. Do not merely describe what you would do.

## Required setup

1. Read `AGENTS.md`, `CLAUDE.md`, and `brand.md`.
2. Load the `autonomous-animation-studio` skill.
3. Load the routed production skill `{skill}` and any skill it explicitly delegates to.
4. Run every command from the repository root. Use argv-safe tools; do not build shell commands from untrusted text.

## Routed execution

- Requested engine: `{job.requested_engine.value}`
- Routed engine: `{job.routed_engine.value}`
- Output: {job.video_format.width}x{job.video_format.height} at {job.video_format.fps} fps
- Target duration: {job.video_format.duration_seconds:g} seconds
- Platforms: {", ".join(job.channel.get("platforms", []))}
- Paid-generation budget: ${job.autonomy.max_cost_usd:.2f} USD maximum
- Runtime budget: {job.autonomy.max_runtime_minutes} minutes

Use existing media and catalogs before generating anything. For any paid operation, calculate and
record the expected cost first; never exceed the job budget. Preserve locked-character references.
Fact-check factual scripts before production. Frame-level phone-scale QA is mandatory before a full
render. A process exit code is not visual QA.

{publish_instruction}
{pencil_instruction}
## Proof-of-completion contract

Before ending, write `{relative_to_root(paths.result_manifest)}` as valid JSON with this exact shape:

```json
{{
  "version": 1,
  "jobId": "{job.job_id}",
  "engine": "{job.routed_engine.value}",
  "status": "{expected_status}",
  "costUsd": 0.0,
  "artifacts": [
    {{"kind": "video", "path": "repository/relative/final.mp4"}}
  ],
  "qa": {{
    "passed": true,
    "inspectedFrames": [0],
    "notes": "Concise evidence of phone-scale visual inspection"
  }},
  "publish": {{
    "mode": "{job.autonomy.publish_mode.value}",
    "packagePath": "repository/relative/publish-package.json"
  }}
}}
```

Every listed artifact and package path must exist inside the repository. At least one non-empty video
artifact is required. `qa.passed` must be true and `inspectedFrames` must be non-empty. Record actual
paid cost. The orchestrator rejects missing files, failed QA, cost overruns, and an invalid status.

## Media job

```json
{normalized_json}
```
"""


def validate_result_manifest(job: MediaJob, path: Path) -> dict[str, Any]:
    data = read_json(path)
    if _integer(data.get("version"), "result.version", minimum=1, maximum=1) != 1:
        raise StudioError("Only result manifest version 1 is supported")
    if _string(data.get("jobId"), "result.jobId") != job.job_id:
        raise StudioError("result.jobId does not match the media job")
    if _string(data.get("engine"), "result.engine") != job.routed_engine.value:
        raise StudioError("result.engine does not match the routed engine")

    expected_status = "awaiting-approval" if job.autonomy.publish_mode is PublishMode.APPROVAL else "completed"
    status = _string(data.get("status"), "result.status")
    if status != expected_status:
        raise StudioError(f"result.status must be {expected_status!r} for this job")

    cost = _number(data.get("costUsd", 0), "result.costUsd", minimum=0, maximum=10_000_000)
    if cost > job.autonomy.max_cost_usd + 1e-9:
        raise StudioError(
            f"result.costUsd (${cost:.2f}) exceeds autonomy.maxCostUsd (${job.autonomy.max_cost_usd:.2f})"
        )

    qa = _object(data.get("qa"), "result.qa")
    if not _boolean(qa.get("passed"), "result.qa.passed"):
        raise StudioError("result.qa.passed must be true")
    inspected = qa.get("inspectedFrames")
    if not isinstance(inspected, list) or not inspected:
        raise StudioError("result.qa.inspectedFrames must contain at least one inspected frame")
    for index, frame in enumerate(inspected):
        _integer(frame, f"result.qa.inspectedFrames[{index}]", minimum=0, maximum=10_000_000)

    artifacts_value = data.get("artifacts")
    if not isinstance(artifacts_value, list) or not artifacts_value:
        raise StudioError("result.artifacts must contain at least one artifact")
    artifacts: list[dict[str, Any]] = []
    video_count = 0
    for index, value in enumerate(artifacts_value):
        artifact = _object(value, f"result.artifacts[{index}]")
        kind = _string(artifact.get("kind"), f"result.artifacts[{index}].kind")
        artifact_path = resolve_repo_path(
            _string(artifact.get("path"), f"result.artifacts[{index}].path"),
            f"result.artifacts[{index}].path",
            must_exist=True,
        )
        if artifact_path.is_file() and artifact_path.stat().st_size <= 0:
            raise StudioError(f"result.artifacts[{index}] is empty: {artifact_path}")
        if kind == "video":
            if not artifact_path.is_file():
                raise StudioError(f"Video artifact must be a file: {artifact_path}")
            video_count += 1
        artifacts.append({**artifact, "path": relative_to_root(artifact_path)})
    if video_count == 0:
        raise StudioError("result.artifacts must include at least one video")

    publish = _object(data.get("publish"), "result.publish")
    mode = _string(publish.get("mode"), "result.publish.mode")
    if mode != job.autonomy.publish_mode.value:
        raise StudioError("result.publish.mode does not match autonomy.publishMode")
    package_path = resolve_repo_path(
        _string(publish.get("packagePath"), "result.publish.packagePath"),
        "result.publish.packagePath",
        must_exist=True,
    )
    if not package_path.is_file() or package_path.stat().st_size <= 0:
        raise StudioError("result.publish.packagePath must be a non-empty file")

    normalized = dict(data)
    normalized["costUsd"] = cost
    normalized["artifacts"] = artifacts
    normalized["publish"] = {**publish, "packagePath": relative_to_root(package_path)}
    return normalized
