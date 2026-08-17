"""Pencil2D headless render planning, execution, and artifact verification."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any, Sequence

from .base import (
    Engine,
    IMAGE_EXTENSIONS,
    MOVIE_EXTENSIONS,
    MediaJob,
    PencilRenderPlan,
    ROOT,
    RunPaths,
    StudioError,
    relative_to_root,
    resolve_repo_path,
    utc_now,
    write_json_atomic,
)
from .jobs import run_paths
from .processes import resolve_executable, run_logged_process, scrubbed_pencil_env


def pencil_outputs(job: MediaJob, paths: RunPaths) -> tuple[Path, ...]:
    assert job.pencil2d is not None
    configured = job.pencil2d.get("outputs", [])
    if configured:
        return tuple(resolve_repo_path(value, f"pencil2d.outputs[{index}]") for index, value in enumerate(configured))
    return (paths.run_dir / "pencil2d.mp4",)


def build_pencil_render_plan(job: MediaJob, pencil_bin: str) -> PencilRenderPlan:
    if job.pencil2d is None:
        raise StudioError("This job has no pencil2d configuration")
    paths = run_paths(job.job_id)
    config = job.pencil2d
    project = resolve_repo_path(config["project"], "pencil2d.project", must_exist=True)
    if project.suffix.lower() not in {".pcl", ".pclx"}:
        raise StudioError("pencil2d.project must end in .pcl or .pclx")

    executable = resolve_executable(pencil_bin, "Pencil2D executable")
    outputs = pencil_outputs(job, paths)
    for output in outputs:
        output.parent.mkdir(parents=True, exist_ok=True)

    argv: list[str] = [executable, str(project)]
    for output in outputs:
        argv.extend(["--export", str(output)])
    if "camera" in config:
        argv.extend(["--camera", str(config["camera"])])
    argv.extend(["--width", str(job.video_format.width)])
    argv.extend(["--height", str(job.video_format.height)])
    argv.extend(["--start", str(config["startFrame"])])
    argv.extend(["--end", str(config["endFrame"])])
    if config["transparent"]:
        argv.append("--transparency")

    headless_mode = str(config["headlessMode"])
    if headless_mode == "xvfb":
        xvfb = resolve_executable(os.environ.get("XVFB_RUN_BIN", "xvfb-run"), "xvfb-run executable")
        argv = [xvfb, "-a", "--server-args=-screen 0 1920x1080x24", *argv]

    return PencilRenderPlan(
        argv=tuple(argv),
        project=project,
        outputs=outputs,
        headless_mode=headless_mode,
    )


def output_candidates(output: Path) -> list[Path]:
    if output.exists():
        return [output]
    suffix = output.suffix.lower()
    if suffix in MOVIE_EXTENSIONS:
        return []
    pattern_suffix = output.suffix if suffix in IMAGE_EXTENSIONS else ".*"
    pattern = f"{output.stem}*{pattern_suffix}"
    return sorted(path for path in output.parent.glob(pattern) if path.is_file())


def verify_outputs(outputs: Sequence[Path]) -> list[dict[str, Any]]:
    artifacts: list[dict[str, Any]] = []
    for requested in outputs:
        candidates = output_candidates(requested)
        nonempty = [path for path in candidates if path.stat().st_size > 0]
        if not nonempty:
            raise StudioError(f"Pencil2D reported success but produced no non-empty output for {requested}")
        for path in nonempty:
            artifacts.append(
                {
                    "kind": "video" if path.suffix.lower() in MOVIE_EXTENSIONS else "image",
                    "path": relative_to_root(path),
                    "bytes": path.stat().st_size,
                }
            )
    return artifacts


def render_pencil_job(job: MediaJob, *, pencil_bin: str, force: bool) -> dict[str, Any]:
    paths = run_paths(job.job_id)
    paths.run_dir.mkdir(parents=True, exist_ok=True)
    plan = build_pencil_render_plan(job, pencil_bin)

    existing = [path for output in plan.outputs for path in output_candidates(output)]
    if existing and not force:
        rendered = ", ".join(relative_to_root(path) for path in existing[:5])
        raise StudioError(f"Pencil2D output already exists; pass --force to replace it: {rendered}")
    if force:
        for path in existing:
            path.unlink()

    stdout_log = paths.run_dir / "pencil2d.stdout.log"
    stderr_log = paths.run_dir / "pencil2d.stderr.log"
    runtime_parent = paths.run_dir / ".pencil-runtime"
    runtime_parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="qt-", dir=runtime_parent) as temp_dir:
        env = scrubbed_pencil_env(Path(temp_dir), plan.headless_mode)
        result = run_logged_process(
            plan.argv,
            cwd=ROOT,
            env=env,
            timeout_seconds=job.autonomy.max_runtime_minutes * 60,
            stdout_path=stdout_log,
            stderr_path=stderr_log,
        )

    if result.timed_out:
        raise StudioError(
            f"Pencil2D timed out after {job.autonomy.max_runtime_minutes} minute(s). "
            f"See {relative_to_root(stderr_log)}"
        )
    if result.exit_code != 0:
        detail = result.stderr_tail.strip() or result.stdout_tail.strip() or "no diagnostic output"
        raise StudioError(f"Pencil2D exited with code {result.exit_code}:\n{detail}")

    artifacts = verify_outputs(plan.outputs)
    manifest = {
        "version": 1,
        "jobId": job.job_id,
        "engine": Engine.PENCIL2D.value,
        "status": "rendered",
        "createdAt": utc_now(),
        "project": relative_to_root(plan.project),
        "command": list(plan.argv),
        "durationSeconds": result.duration_seconds,
        "artifacts": artifacts,
        "logs": {
            "stdout": relative_to_root(stdout_log),
            "stderr": relative_to_root(stderr_log),
        },
    }
    write_json_atomic(paths.run_dir / "pencil-render.json", manifest)
    return manifest
