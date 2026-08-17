#!/usr/bin/env python3
"""Autonomous animation studio CLI.

DeepSeek Harness control plane + existing media factory + Pencil2D subprocess engine.
Python 3.10+, standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Sequence

# Support both `python orchestrator/studio.py` and package imports in tests.
REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from orchestrator.base import (  # noqa: E402
    Engine,
    MediaJob,
    PublishMode,
    ROOT,
    StudioError,
    relative_to_root,
    resolve_repo_path,
    route_engine,
)
from orchestrator.channels import channel_to_job, create_manual_job  # noqa: E402
from orchestrator.jobs import load_media_job, run_paths  # noqa: E402
from orchestrator.pencil import build_pencil_render_plan, render_pencil_job  # noqa: E402
from orchestrator.processes import scrubbed_pencil_env  # noqa: E402
from orchestrator.proof import build_harness_task, validate_result_manifest  # noqa: E402
from orchestrator.runner import execute_harness_job, load_repo_env  # noqa: E402


def json_print(value: Any) -> None:
    print(json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True))


def add_run_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--dsh-bin", default=os.environ.get("DSH_BIN", "dsh"), help="DeepSeek Harness executable")
    parser.add_argument("--profile", default="headless", help="DeepSeek Harness profile")
    parser.add_argument("--dry-run", action="store_true", help="Write the plan without launching the model")
    parser.add_argument("--force", action="store_true", help="Run a new attempt or replace generated state")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Autonomous animation studio: DeepSeek Harness + Remotion/media tools + Pencil2D",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate_parser = subparsers.add_parser("validate", help="Validate and normalize a media job")
    validate_parser.add_argument("job", type=Path)

    route_parser = subparsers.add_parser("route", help="Print the deterministic engine route")
    route_parser.add_argument("job", type=Path)

    prompt_parser = subparsers.add_parser("prompt", help="Print the exact DeepSeek Harness task")
    prompt_parser.add_argument("job", type=Path)

    pencil_parser = subparsers.add_parser("render-pencil", help="Render an existing Pencil2D project headlessly")
    pencil_parser.add_argument("job", type=Path)
    pencil_parser.add_argument(
        "--pencil-bin",
        default=os.environ.get("PENCIL2D_BIN", "pencil2d"),
        help="Pencil2D executable",
    )
    pencil_parser.add_argument("--force", action="store_true", help="Replace existing outputs")

    run_parser = subparsers.add_parser("run", help="Run one media job through DeepSeek Harness")
    run_parser.add_argument("job", type=Path)
    add_run_options(run_parser)

    create_parser = subparsers.add_parser("create", help="Create a job from a simple prompt")
    create_parser.add_argument("--prompt", required=True)
    create_parser.add_argument("--id")
    create_parser.add_argument("--engine", choices=[engine.value for engine in Engine], default="auto")
    create_parser.add_argument("--channel", default="manual")
    create_parser.add_argument("--platform", action="append", default=None)
    create_parser.add_argument("--width", type=int, default=1080)
    create_parser.add_argument("--height", type=int, default=1920)
    create_parser.add_argument("--fps", type=int, default=30)
    create_parser.add_argument("--duration", type=float, default=40.0)
    create_parser.add_argument("--max-cost", type=float, default=5.0)
    create_parser.add_argument("--max-runtime-minutes", type=int, default=120)
    create_parser.add_argument("--publish-mode", choices=[mode.value for mode in PublishMode], default="disabled")
    create_parser.add_argument("--no-research", action="store_true")
    create_parser.add_argument("--no-generate-assets", action="store_true")
    create_parser.add_argument("--no-render", action="store_true")
    create_parser.add_argument("--output")
    create_parser.add_argument("--run", action="store_true", help="Launch the generated job immediately")
    add_run_options(create_parser)

    channel_parser = subparsers.add_parser("run-channel", help="Create and run the current scheduled channel slot")
    channel_parser.add_argument("channel", type=Path)
    channel_parser.add_argument("--slot", help="Override the scheduler slot/idempotency key")
    add_run_options(channel_parser)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "validate":
            job = load_media_job(args.job)
            json_print(job.raw)
            return 0

        if args.command == "route":
            job = load_media_job(args.job)
            print(job.routed_engine.value)
            return 0

        if args.command == "prompt":
            job = load_media_job(args.job)
            print(build_harness_task(job, run_paths(job.job_id)))
            return 0

        if args.command == "render-pencil":
            job = load_media_job(args.job)
            json_print(render_pencil_job(job, pencil_bin=args.pencil_bin, force=args.force))
            return 0

        if args.command == "run":
            job = load_media_job(args.job)
            json_print(
                execute_harness_job(
                    job,
                    dsh_bin=args.dsh_bin,
                    profile=args.profile,
                    dry_run=args.dry_run,
                    force=args.force,
                )
            )
            return 0

        if args.command == "create":
            job_path = create_manual_job(args)
            if not args.run:
                print(job_path)
                return 0
            job = load_media_job(job_path)
            json_print(
                execute_harness_job(
                    job,
                    dsh_bin=args.dsh_bin,
                    profile=args.profile,
                    dry_run=args.dry_run,
                    force=args.force,
                )
            )
            return 0

        if args.command == "run-channel":
            generated = channel_to_job(args.channel.expanduser().resolve(), slot=args.slot, force=args.force)
            if generated is None:
                json_print({"status": "skipped", "reason": "channel is disabled", "channel": str(args.channel)})
                return 0
            job_path, _ = generated
            job = load_media_job(job_path)
            json_print(
                execute_harness_job(
                    job,
                    dsh_bin=args.dsh_bin,
                    profile=args.profile,
                    dry_run=args.dry_run,
                    force=args.force,
                )
            )
            return 0

        parser.error(f"Unknown command: {args.command}")
        return 2
    except StudioError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("error: interrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
