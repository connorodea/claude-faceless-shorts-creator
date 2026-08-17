"""Media-job normalization, durable paths, state, and bounded log access."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Mapping

from .base import (
    AutonomyPolicy,
    Engine,
    MediaJob,
    PublishMode,
    RunPaths,
    StudioError,
    VideoFormat,
    _boolean,
    _integer,
    _number,
    _object,
    _string,
    _string_list,
    parse_engine,
    parse_publish_mode,
    read_json,
    route_engine,
    utc_now,
    validate_job_id,
    validate_pencil_config,
    ORCHESTRATOR_DIR,
    RUNS_DIR,
    STATE_DIR,
    MAX_LOG_TAIL_BYTES,
)


def load_media_job(path: Path) -> MediaJob:
    source = path.expanduser().resolve()
    data = read_json(source)

    version = _integer(data.get("version"), "version", minimum=1, maximum=1)
    if version != 1:  # Defensive; the bounded validator above already enforces this.
        raise StudioError("Only media job version 1 is supported")

    job_id = validate_job_id(data.get("id"))
    prompt = _string(data.get("prompt"), "prompt")
    if len(prompt) > 100_000:
        raise StudioError("prompt must be no longer than 100,000 characters")

    requested_engine = parse_engine(data.get("engine", Engine.AUTO.value))

    format_data = _object(data.get("format", {}), "format")
    video_format = VideoFormat(
        width=_integer(format_data.get("width", 1080), "format.width", minimum=16, maximum=8192),
        height=_integer(format_data.get("height", 1920), "format.height", minimum=16, maximum=8192),
        fps=_integer(format_data.get("fps", 30), "format.fps", minimum=1, maximum=120),
        duration_seconds=_number(
            format_data.get("durationSeconds", 40),
            "format.durationSeconds",
            minimum=0.1,
            maximum=1800,
        ),
    )

    channel = _object(data.get("channel", {}), "channel")
    if "name" in channel:
        channel["name"] = _string(channel["name"], "channel.name")
    else:
        channel["name"] = "manual"
    if "platforms" in channel:
        channel["platforms"] = list(_string_list(channel["platforms"], "channel.platforms"))
    else:
        channel["platforms"] = ["youtube-shorts"]

    autonomy_data = _object(data.get("autonomy", {}), "autonomy")
    approval_gates = _string_list(
        autonomy_data.get("approvalGates", ["publish"]),
        "autonomy.approvalGates",
    )
    publish_mode = parse_publish_mode(
        autonomy_data.get("publishMode", PublishMode.DISABLED.value),
        "autonomy.publishMode",
    )
    if publish_mode is PublishMode.APPROVAL and "publish" not in approval_gates:
        raise StudioError("autonomy.approvalGates must include 'publish' when publishMode is 'approval'")

    autonomy = AutonomyPolicy(
        research=_boolean(autonomy_data.get("research", True), "autonomy.research"),
        generate_assets=_boolean(
            autonomy_data.get("generateAssets", True),
            "autonomy.generateAssets",
        ),
        render=_boolean(autonomy_data.get("render", True), "autonomy.render"),
        publish_mode=publish_mode,
        max_cost_usd=_number(
            autonomy_data.get("maxCostUsd", 5.0),
            "autonomy.maxCostUsd",
            minimum=0.0,
            maximum=10_000.0,
        ),
        max_runtime_minutes=_integer(
            autonomy_data.get("maxRuntimeMinutes", 120),
            "autonomy.maxRuntimeMinutes",
            minimum=1,
            maximum=1440,
        ),
        approval_gates=approval_gates,
    )

    pencil_value = data.get("pencil2d")
    pencil2d = None if pencil_value is None else validate_pencil_config(pencil_value)
    routed_engine = route_engine(requested_engine, prompt, pencil2d)
    if routed_engine is Engine.PENCIL2D and pencil2d is None:
        raise StudioError(
            "A Pencil2D job requires a pencil2d object with an existing .pclx/.pcl project. "
            "Use the Remotion track for prompt-only generation until the Pencil manifest compiler is added."
        )

    normalized = dict(data)
    normalized["version"] = 1
    normalized["id"] = job_id
    normalized["prompt"] = prompt
    normalized["engine"] = requested_engine.value
    normalized["format"] = {
        "width": video_format.width,
        "height": video_format.height,
        "fps": video_format.fps,
        "durationSeconds": video_format.duration_seconds,
    }
    normalized["channel"] = channel
    normalized["autonomy"] = {
        "research": autonomy.research,
        "generateAssets": autonomy.generate_assets,
        "render": autonomy.render,
        "publishMode": autonomy.publish_mode.value,
        "maxCostUsd": autonomy.max_cost_usd,
        "maxRuntimeMinutes": autonomy.max_runtime_minutes,
        "approvalGates": list(autonomy.approval_gates),
    }
    if pencil2d is not None:
        normalized["pencil2d"] = pencil2d
    normalized["routedEngine"] = routed_engine.value

    return MediaJob(
        source_path=source,
        raw=normalized,
        job_id=job_id,
        prompt=prompt,
        requested_engine=requested_engine,
        routed_engine=routed_engine,
        video_format=video_format,
        autonomy=autonomy,
        channel=channel,
        pencil2d=pencil2d,
    )


def run_paths(job_id: str) -> RunPaths:
    run_dir = RUNS_DIR / job_id
    return RunPaths(
        run_dir=run_dir,
        normalized_job=run_dir / "normalized-job.json",
        task=run_dir / "task.md",
        stdout_log=run_dir / "harness.stdout.log",
        stderr_log=run_dir / "harness.stderr.log",
        result_manifest=run_dir / "result.json",
        state=STATE_DIR / f"{job_id}.json",
    )


def read_state(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    return read_json(path)


def state_record(
    job: MediaJob,
    status: str,
    *,
    attempt: int,
    started_at: str,
    finished_at: str | None = None,
    details: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "version": 1,
        "jobId": job.job_id,
        "engine": job.routed_engine.value,
        "status": status,
        "attempt": attempt,
        "startedAt": started_at,
        "updatedAt": utc_now(),
        "sourceJob": str(job.source_path),
    }
    if finished_at is not None:
        record["finishedAt"] = finished_at
    if details:
        record.update(details)
    return record


def tail_text(path: Path, maximum_bytes: int = MAX_LOG_TAIL_BYTES) -> str:
    try:
        with path.open("rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            handle.seek(max(0, size - maximum_bytes))
            data = handle.read()
    except FileNotFoundError:
        return ""
    except OSError as exc:
        return f"[unable to read log tail: {exc}]"
    text = data.decode("utf-8", errors="replace")
    if size > maximum_bytes:
        return "[tail truncated]\n" + text
    return text
