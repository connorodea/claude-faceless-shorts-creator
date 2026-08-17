"""Simple prompt jobs and scheduler-slot channel job generation."""
from __future__ import annotations

import argparse
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .base import (
    Engine,
    GENERATED_JOBS_DIR,
    StudioError,
    relative_to_root,
    resolve_repo_path,
    slugify,
    validate_job_id,
    write_json_atomic,
    _boolean,
    _integer,
    _string,
    read_json,
)
from .jobs import run_paths


def replace_channel_tokens(prompt: str, *, channel_id: str, slot: str, date: str) -> str:
    return (
        prompt.replace("{channel_id}", channel_id)
        .replace("{slot}", slot)
        .replace("{date}", date)
    )


def channel_to_job(config_path: Path, *, slot: str | None, force: bool) -> tuple[Path, dict[str, Any]] | None:
    config = read_json(config_path)
    _integer(config.get("version"), "channel.version", minimum=1, maximum=1)
    channel_id = validate_job_id(config.get("id"), "channel.id")
    enabled = _boolean(config.get("enabled", False), "channel.enabled")
    if not enabled:
        return None

    slot_format = _string(config.get("slotFormat", "%Y-%m-%d"), "channel.slotFormat")
    effective_slot = slot or datetime.now(UTC).strftime(slot_format)
    safe_slot = slugify(effective_slot, maximum=40)
    job_id = validate_job_id(f"{channel_id}-{safe_slot}", "generated job id")

    prompt_template = _string(config.get("prompt"), "channel.prompt")
    prompt = replace_channel_tokens(
        prompt_template,
        channel_id=channel_id,
        slot=effective_slot,
        date=datetime.now(UTC).date().isoformat(),
    )

    job: dict[str, Any] = {
        "version": 1,
        "id": job_id,
        "prompt": prompt,
        "engine": config.get("engine", Engine.AUTO.value),
        "format": config.get("format", {}),
        "channel": config.get("channel", {"name": channel_id, "platforms": ["youtube-shorts"]}),
        "autonomy": config.get("autonomy", {}),
        "schedule": {
            "channelId": channel_id,
            "slot": effective_slot,
            "source": relative_to_root(config_path),
        },
    }
    if "pencil2d" in config:
        job["pencil2d"] = config["pencil2d"]

    target = run_paths(job_id).run_dir / "channel-job.json"
    if target.exists() and not force:
        existing = read_json(target)
        if existing != job:
            raise StudioError(f"Generated channel job already exists with different content: {target}")
        return target, existing
    write_json_atomic(target, job)
    return target, job


def create_manual_job(args: argparse.Namespace) -> Path:
    job_id = args.id or f"manual-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}-{slugify(args.prompt)}"
    job_id = validate_job_id(job_id)
    job: dict[str, Any] = {
        "version": 1,
        "id": job_id,
        "prompt": args.prompt,
        "engine": args.engine,
        "format": {
            "width": args.width,
            "height": args.height,
            "fps": args.fps,
            "durationSeconds": args.duration,
        },
        "channel": {
            "name": args.channel,
            "platforms": args.platform or ["youtube-shorts"],
        },
        "autonomy": {
            "research": not args.no_research,
            "generateAssets": not args.no_generate_assets,
            "render": not args.no_render,
            "publishMode": args.publish_mode,
            "maxCostUsd": args.max_cost,
            "maxRuntimeMinutes": args.max_runtime_minutes,
            "approvalGates": ["publish"],
        },
    }
    target = resolve_repo_path(args.output, "output") if args.output else GENERATED_JOBS_DIR / f"{job_id}.json"
    if target.exists() and not args.force:
        raise StudioError(f"Job file already exists; pass --force to replace it: {target}")
    write_json_atomic(target, job)
    return target
