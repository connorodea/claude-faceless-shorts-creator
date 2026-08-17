"""Argv-safe, timeout-bounded subprocess execution and environment isolation."""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

from .base import ProcessResult, SECRET_ENV_RE, StudioError
from .jobs import tail_text


def terminate_process_tree(process: subprocess.Popen[Any], grace_seconds: float = 5.0) -> None:
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        return

    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        process.wait(timeout=grace_seconds)
        return
    except subprocess.TimeoutExpired:
        pass
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        return


def run_logged_process(
    argv: Sequence[str],
    *,
    cwd: Path,
    env: Mapping[str, str],
    timeout_seconds: float,
    stdout_path: Path,
    stderr_path: Path,
) -> ProcessResult:
    if not argv:
        raise StudioError("Cannot run an empty command")
    stdout_path.parent.mkdir(parents=True, exist_ok=True)
    stderr_path.parent.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    timed_out = False

    creationflags = 0
    start_new_session = os.name != "nt"
    if os.name == "nt":
        creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)

    try:
        with stdout_path.open("w", encoding="utf-8") as stdout_handle, stderr_path.open(
            "w", encoding="utf-8"
        ) as stderr_handle:
            process = subprocess.Popen(
                list(argv),
                cwd=str(cwd),
                env=dict(env),
                stdin=subprocess.DEVNULL,
                stdout=stdout_handle,
                stderr=stderr_handle,
                text=True,
                shell=False,
                start_new_session=start_new_session,
                creationflags=creationflags,
            )
            try:
                exit_code = process.wait(timeout=timeout_seconds)
            except subprocess.TimeoutExpired:
                timed_out = True
                terminate_process_tree(process)
                exit_code = process.wait()
            except KeyboardInterrupt:
                terminate_process_tree(process)
                raise
    except FileNotFoundError as exc:
        raise StudioError(f"Executable not found: {argv[0]}") from exc
    except OSError as exc:
        raise StudioError(f"Unable to start {argv[0]}: {exc}") from exc

    duration = time.monotonic() - started
    return ProcessResult(
        argv=tuple(argv),
        exit_code=exit_code,
        timed_out=timed_out,
        duration_seconds=round(duration, 3),
        stdout_tail=tail_text(stdout_path),
        stderr_tail=tail_text(stderr_path),
    )


def resolve_executable(value: str, field: str) -> str:
    candidate = Path(value).expanduser()
    if candidate.is_absolute() or candidate.parent != Path("."):
        candidate = candidate.resolve()
        if not candidate.is_file():
            raise StudioError(f"{field} does not exist or is not a file: {candidate}")
        if os.name != "nt" and not os.access(candidate, os.X_OK):
            raise StudioError(f"{field} is not executable: {candidate}")
        return str(candidate)
    resolved = shutil.which(value)
    if resolved is None:
        raise StudioError(f"{field} was not found on PATH: {value}")
    return resolved


def scrubbed_pencil_env(runtime_dir: Path, headless_mode: str) -> dict[str, str]:
    env: dict[str, str] = {}
    for key, value in os.environ.items():
        if SECRET_ENV_RE.search(key) or key.upper().startswith("DSH_"):
            continue
        env[key] = value

    config_dir = runtime_dir / "config"
    cache_dir = runtime_dir / "cache"
    xdg_runtime = runtime_dir / "runtime"
    config_dir.mkdir(parents=True, exist_ok=True)
    cache_dir.mkdir(parents=True, exist_ok=True)
    xdg_runtime.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        xdg_runtime.chmod(0o700)

    env.update(
        {
            "XDG_CONFIG_HOME": str(config_dir),
            "XDG_CACHE_HOME": str(cache_dir),
            "XDG_RUNTIME_DIR": str(xdg_runtime),
            "QT_LOGGING_RULES": "qt.qpa.*=false",
        }
    )
    if headless_mode == "offscreen":
        env["QT_QPA_PLATFORM"] = "offscreen"
    elif headless_mode == "native":
        env.pop("QT_QPA_PLATFORM", None)
    return env
