"""DeepSeek Harness execution, .env loading, state transitions, and proof enforcement."""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from .base import MediaJob, ROOT, RunPaths, StudioError, relative_to_root, utc_now, write_json_atomic, write_text_atomic
from .jobs import read_state, run_paths, state_record
from .processes import resolve_executable, run_logged_process
from .proof import build_harness_task, validate_result_manifest


def load_repo_env(path: Path | None = None) -> dict[str, str]:
    """Load the repo .env without overriding explicit process variables."""
    env_path = path or (ROOT / ".env")
    if not env_path.exists():
        return {}
    values: dict[str, str] = {}
    try:
        lines = env_path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise StudioError(f"Unable to read {env_path}: {exc}") from exc
    for line_number, raw_line in enumerate(lines, start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        if "=" not in line:
            raise StudioError(f"Invalid .env entry at {env_path}:{line_number}: expected NAME=value")
        key, value = line.split("=", 1)
        key = key.strip()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            raise StudioError(f"Invalid .env name at {env_path}:{line_number}: {key!r}")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        values[key] = value
    return values


def harness_environment(job: MediaJob, paths: RunPaths) -> dict[str, str]:
    env = {**load_repo_env(), **os.environ}
    env.update(
        {
            "DSH_ANIMATION_JOB_ID": job.job_id,
            "DSH_ANIMATION_ENGINE": job.routed_engine.value,
            "DSH_ANIMATION_RUN_DIR": str(paths.run_dir),
            "DSH_ANIMATION_RESULT": str(paths.result_manifest),
            "PYTHONUNBUFFERED": "1",
        }
    )
    return env


def execute_harness_job(
    job: MediaJob,
    *,
    dsh_bin: str,
    profile: str,
    dry_run: bool,
    force: bool,
) -> dict[str, Any]:
    paths = run_paths(job.job_id)
    paths.run_dir.mkdir(parents=True, exist_ok=True)
    existing = read_state(paths.state)
    if existing is not None and existing.get("status") in {"completed", "awaiting-approval"} and not force:
        raise StudioError(
            f"Job {job.job_id} already finished with status {existing.get('status')}; pass --force to run a new attempt"
        )

    attempt = int(existing.get("attempt", 0)) + 1 if existing else 1
    started_at = utc_now()
    write_json_atomic(paths.normalized_job, job.raw)
    task = build_harness_task(job, paths)
    write_text_atomic(paths.task, task)

    executable = dsh_bin if dry_run else resolve_executable(dsh_bin, "DeepSeek Harness executable")
    argv = (executable, "--profile", profile, task)
    plan = {
        "version": 1,
        "jobId": job.job_id,
        "engine": job.routed_engine.value,
        "command": list(argv),
        "cwd": str(ROOT),
        "task": relative_to_root(paths.task),
        "resultManifest": relative_to_root(paths.result_manifest),
        "dryRun": dry_run,
    }
    write_json_atomic(paths.run_dir / "execution-plan.json", plan)

    if dry_run:
        write_json_atomic(
            paths.state,
            state_record(
                job,
                "planned",
                attempt=attempt,
                started_at=started_at,
                finished_at=utc_now(),
                details={"executionPlan": relative_to_root(paths.run_dir / "execution-plan.json")},
            ),
        )
        return plan

    if force and paths.result_manifest.exists():
        paths.result_manifest.unlink()

    write_json_atomic(
        paths.state,
        state_record(
            job,
            "running",
            attempt=attempt,
            started_at=started_at,
            details={"pid": None, "executionPlan": relative_to_root(paths.run_dir / "execution-plan.json")},
        ),
    )

    result = run_logged_process(
        argv,
        cwd=ROOT,
        env=harness_environment(job, paths),
        timeout_seconds=job.autonomy.max_runtime_minutes * 60,
        stdout_path=paths.stdout_log,
        stderr_path=paths.stderr_log,
    )

    process_details = {
        "exitCode": result.exit_code,
        "timedOut": result.timed_out,
        "durationSeconds": result.duration_seconds,
        "logs": {
            "stdout": relative_to_root(paths.stdout_log),
            "stderr": relative_to_root(paths.stderr_log),
        },
        "stdoutTail": result.stdout_tail,
        "stderrTail": result.stderr_tail,
    }

    if result.timed_out or result.exit_code != 0:
        reason = (
            f"DeepSeek Harness timed out after {job.autonomy.max_runtime_minutes} minute(s)"
            if result.timed_out
            else f"DeepSeek Harness exited with code {result.exit_code}"
        )
        failure = state_record(
            job,
            "failed",
            attempt=attempt,
            started_at=started_at,
            finished_at=utc_now(),
            details={**process_details, "error": reason},
        )
        write_json_atomic(paths.state, failure)
        raise StudioError(f"{reason}. See {relative_to_root(paths.stderr_log)}")

    try:
        proof = validate_result_manifest(job, paths.result_manifest)
    except StudioError as exc:
        failure = state_record(
            job,
            "failed",
            attempt=attempt,
            started_at=started_at,
            finished_at=utc_now(),
            details={**process_details, "error": f"Proof-of-completion failed: {exc}"},
        )
        write_json_atomic(paths.state, failure)
        raise StudioError(f"DeepSeek Harness returned success, but proof-of-completion failed: {exc}") from exc

    final_status = str(proof["status"])
    final = state_record(
        job,
        final_status,
        attempt=attempt,
        started_at=started_at,
        finished_at=utc_now(),
        details={
            **process_details,
            "resultManifest": relative_to_root(paths.result_manifest),
            "costUsd": proof["costUsd"],
            "artifacts": proof["artifacts"],
        },
    )
    write_json_atomic(paths.state, final)
    return final
