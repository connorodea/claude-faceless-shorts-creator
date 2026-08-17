"""Core types, validation helpers, paths, and deterministic engine routing."""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
ORCHESTRATOR_DIR = ROOT / "orchestrator"
RUNS_DIR = ORCHESTRATOR_DIR / "runs"
STATE_DIR = ORCHESTRATOR_DIR / "state"
GENERATED_JOBS_DIR = ORCHESTRATOR_DIR / "jobs" / "generated"

JOB_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,127}$")
SECRET_ENV_RE = re.compile(r"KEY|PASSWORD|SECRET|TOKEN", re.IGNORECASE)
MOVIE_EXTENSIONS = {".avi", ".gif", ".mkv", ".mov", ".mp4", ".webm"}
IMAGE_EXTENSIONS = {".bmp", ".jpeg", ".jpg", ".png", ".tif", ".tiff", ".webp"}
MAX_LOG_TAIL_BYTES = 32 * 1024


class StudioError(RuntimeError):
    """A user-actionable studio validation or execution failure."""


class Engine(str, Enum):
    AUTO = "auto"
    REMOTION = "remotion"
    GENERATIVE = "generative"
    COLLAGE = "collage"
    PENCIL2D = "pencil2d"
    HYBRID = "hybrid"


class PublishMode(str, Enum):
    DISABLED = "disabled"
    APPROVAL = "approval"


@dataclass(frozen=True)
class VideoFormat:
    width: int
    height: int
    fps: int
    duration_seconds: float


@dataclass(frozen=True)
class AutonomyPolicy:
    research: bool
    generate_assets: bool
    render: bool
    publish_mode: PublishMode
    max_cost_usd: float
    max_runtime_minutes: int
    approval_gates: tuple[str, ...]


@dataclass(frozen=True)
class MediaJob:
    source_path: Path
    raw: dict[str, Any]
    job_id: str
    prompt: str
    requested_engine: Engine
    routed_engine: Engine
    video_format: VideoFormat
    autonomy: AutonomyPolicy
    channel: dict[str, Any]
    pencil2d: dict[str, Any] | None


@dataclass(frozen=True)
class RunPaths:
    run_dir: Path
    normalized_job: Path
    task: Path
    stdout_log: Path
    stderr_log: Path
    result_manifest: Path
    state: Path


@dataclass(frozen=True)
class ProcessResult:
    argv: tuple[str, ...]
    exit_code: int
    timed_out: bool
    duration_seconds: float
    stdout_tail: str
    stderr_tail: str


@dataclass(frozen=True)
class PencilRenderPlan:
    argv: tuple[str, ...]
    project: Path
    outputs: tuple[Path, ...]
    headless_mode: str


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def read_json(path: Path) -> dict[str, Any]:
    try:
        with path.open("r", encoding="utf-8") as handle:
            value = json.load(handle)
    except FileNotFoundError as exc:
        raise StudioError(f"JSON file does not exist: {path}") from exc
    except json.JSONDecodeError as exc:
        raise StudioError(f"Invalid JSON in {path}: line {exc.lineno}, column {exc.colno}: {exc.msg}") from exc
    except OSError as exc:
        raise StudioError(f"Unable to read {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise StudioError(f"Expected a JSON object in {path}")
    return value


def write_json_atomic(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with temp_path.open("w", encoding="utf-8") as handle:
            json.dump(value, handle, indent=2, ensure_ascii=False, sort_keys=True)
            handle.write("\n")
        os.replace(temp_path, path)
    finally:
        try:
            temp_path.unlink()
        except FileNotFoundError:
            pass


def write_text_atomic(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with temp_path.open("w", encoding="utf-8") as handle:
            handle.write(value)
            if not value.endswith("\n"):
                handle.write("\n")
        os.replace(temp_path, path)
    finally:
        try:
            temp_path.unlink()
        except FileNotFoundError:
            pass


def _object(value: Any, field: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise StudioError(f"{field} must be an object")
    return dict(value)


def _string(value: Any, field: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise StudioError(f"{field} must be a string")
    text = value.strip()
    if not allow_empty and not text:
        raise StudioError(f"{field} must not be empty")
    return text


def _boolean(value: Any, field: str) -> bool:
    if not isinstance(value, bool):
        raise StudioError(f"{field} must be a boolean")
    return value


def _integer(value: Any, field: str, *, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise StudioError(f"{field} must be an integer")
    if value < minimum or value > maximum:
        raise StudioError(f"{field} must be between {minimum} and {maximum}")
    return value


def _number(value: Any, field: str, *, minimum: float, maximum: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise StudioError(f"{field} must be a number")
    result = float(value)
    if not (minimum <= result <= maximum):
        raise StudioError(f"{field} must be between {minimum} and {maximum}")
    return result


def _string_list(value: Any, field: str, *, minimum_items: int = 0) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise StudioError(f"{field} must be an array")
    result: list[str] = []
    for index, item in enumerate(value):
        result.append(_string(item, f"{field}[{index}]"))
    if len(result) < minimum_items:
        raise StudioError(f"{field} must contain at least {minimum_items} item(s)")
    if len(set(result)) != len(result):
        raise StudioError(f"{field} must not contain duplicates")
    return tuple(result)


def resolve_repo_path(value: str | Path, field: str, *, must_exist: bool = False) -> Path:
    candidate = Path(value).expanduser()
    if not candidate.is_absolute():
        candidate = ROOT / candidate
    candidate = candidate.resolve()
    try:
        candidate.relative_to(ROOT)
    except ValueError as exc:
        raise StudioError(f"{field} must stay inside the repository root ({ROOT}): {candidate}") from exc
    if must_exist and not candidate.exists():
        raise StudioError(f"{field} does not exist: {candidate}")
    return candidate


def relative_to_root(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path.resolve())


def slugify(value: str, *, maximum: int = 48) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    slug = slug[:maximum].rstrip("-")
    return slug or "animation"


def validate_job_id(value: Any, field: str = "id") -> str:
    job_id = _string(value, field).lower()
    if not JOB_ID_RE.fullmatch(job_id):
        raise StudioError(
            f"{field} must match {JOB_ID_RE.pattern}; use lowercase letters, digits, dot, underscore, or hyphen"
        )
    return job_id


def parse_engine(value: Any, field: str = "engine") -> Engine:
    text = _string(value, field).lower()
    try:
        return Engine(text)
    except ValueError as exc:
        allowed = ", ".join(engine.value for engine in Engine)
        raise StudioError(f"{field} must be one of: {allowed}") from exc


def parse_publish_mode(value: Any, field: str) -> PublishMode:
    text = _string(value, field).lower()
    try:
        return PublishMode(text)
    except ValueError as exc:
        allowed = ", ".join(mode.value for mode in PublishMode)
        raise StudioError(f"{field} must be one of: {allowed}") from exc


def validate_pencil_config(value: Any, field: str = "pencil2d") -> dict[str, Any]:
    config = _object(value, field)
    project = _string(config.get("project"), f"{field}.project")

    outputs_value = config.get("outputs", [])
    outputs = _string_list(outputs_value, f"{field}.outputs") if outputs_value != [] else ()

    camera_value = config.get("camera")
    camera = None if camera_value is None else _string(camera_value, f"{field}.camera")

    start_frame = _integer(config.get("startFrame", 1), f"{field}.startFrame", minimum=1, maximum=1_000_000)
    end_value = config.get("endFrame", "last")
    if isinstance(end_value, bool):
        raise StudioError(f"{field}.endFrame must be an integer, 'last', or 'last-sound'")
    if isinstance(end_value, int):
        if end_value < start_frame:
            raise StudioError(f"{field}.endFrame must be greater than or equal to startFrame")
        end_frame: int | str = end_value
    elif isinstance(end_value, str) and end_value in {"last", "last-sound"}:
        end_frame = end_value
    else:
        raise StudioError(f"{field}.endFrame must be an integer, 'last', or 'last-sound'")

    transparency = _boolean(config.get("transparent", False), f"{field}.transparent")
    headless_mode = _string(config.get("headlessMode", "offscreen"), f"{field}.headlessMode").lower()
    if headless_mode not in {"offscreen", "xvfb", "native"}:
        raise StudioError(f"{field}.headlessMode must be one of: offscreen, xvfb, native")

    result: dict[str, Any] = {
        "project": project,
        "outputs": list(outputs),
        "startFrame": start_frame,
        "endFrame": end_frame,
        "transparent": transparency,
        "headlessMode": headless_mode,
    }
    if camera is not None:
        result["camera"] = camera
    return result


def route_engine(requested: Engine, prompt: str, pencil2d: dict[str, Any] | None) -> Engine:
    if requested is not Engine.AUTO:
        return requested
    if pencil2d is not None:
        return Engine.PENCIL2D

    text = prompt.casefold()
    if any(token in text for token in ("pencil2d", ".pclx", ".pcl project")):
        return Engine.PENCIL2D
    if any(
        token in text
        for token in (
            "vox-style",
            "vox style",
            "paper collage",
            "paper-collage",
            "archival collage",
            "cutout documentary",
        )
    ):
        return Engine.COLLAGE
    if any(
        token in text
        for token in (
            "ai video short",
            "video model",
            "locked character",
            "recurring character",
            "text-to-video",
            "image-to-video",
        )
    ):
        return Engine.GENERATIVE
    return Engine.REMOTION
