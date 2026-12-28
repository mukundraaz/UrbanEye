"""Typed configuration loader for the Urban Eye AI module."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent / "config.yaml"


class AIConfigError(ValueError):
    """Raised when the AI configuration file is missing or malformed."""


@dataclass(frozen=True)
class ClassSpec:
    name: str
    display_name: str
    category: str
    base_severity: str
    color: str
    description: str = ""


@dataclass(frozen=True)
class SeverityRules:
    levels: tuple[str, ...]
    base_levels: dict[str, str]
    confidence_boost_threshold: float
    large_bbox_ratio: float


@dataclass(frozen=True)
class UnsupportedCategory:
    key: str
    label: str


@dataclass(frozen=True)
class AIConfig:
    project_root: Path
    config_path: Path
    model_path: Path
    confidence_threshold: float
    iou_threshold: float
    imgsz: int
    device: str
    frame_interval: int
    max_frames: int
    track_iou_threshold: float
    track_max_gap_seconds: float
    gps_max_interpolation_gap_seconds: float
    gps_max_snap_seconds: float
    classes: dict[str, ClassSpec] = field(default_factory=dict)
    unsupported_categories: tuple[UnsupportedCategory, ...] = ()
    severity: SeverityRules | None = None


def _float_env(name: str, fallback: float) -> float:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return fallback
    try:
        return float(raw)
    except ValueError as exc:
        raise AIConfigError(f"Environment variable {name} must be a number.") from exc


def _int_env(name: str, fallback: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return fallback
    try:
        return int(raw)
    except ValueError as exc:
        raise AIConfigError(f"Environment variable {name} must be an integer.") from exc


def _require_mapping(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key)
    if not isinstance(value, dict):
        raise AIConfigError(f"Configuration section '{key}' is missing or invalid.")
    return value


def load_ai_config(config_path: str | Path | None = None, *, apply_env: bool = True) -> AIConfig:
    """Load and validate ``config.yaml``.

    A small set of environment variables (MODEL_PATH, CONFIDENCE_THRESHOLD,
    FRAME_INTERVAL, MAX_FRAMES, YOLO_DEVICE) overrides the YAML values so the
    backend can be configured through the single project-level ``.env`` file.
    """

    path = Path(config_path).resolve() if config_path else DEFAULT_CONFIG_PATH
    if not path.is_file():
        raise AIConfigError(f"AI configuration file not found: {path}")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise AIConfigError(f"Could not parse AI configuration: {exc}") from exc
    if not isinstance(raw, dict):
        raise AIConfigError("AI configuration must be a YAML mapping.")

    model = _require_mapping(raw, "model")
    frames = _require_mapping(raw, "frames")
    tracking = _require_mapping(raw, "tracking")
    gps = _require_mapping(raw, "gps")
    classes_raw = _require_mapping(raw, "classes")
    severity_raw = _require_mapping(raw, "severity")

    model_path_value = model.get("path")
    if apply_env and os.environ.get("MODEL_PATH"):
        model_path_value = os.environ["MODEL_PATH"]
    if not model_path_value or not isinstance(model_path_value, str):
        raise AIConfigError("model.path must be a non-empty string.")
    model_path = Path(model_path_value)
    if not model_path.is_absolute():
        model_path = (PROJECT_ROOT / model_path).resolve()

    confidence = _float_env("CONFIDENCE_THRESHOLD", float(model.get("confidence_threshold", 0.25))) if apply_env else float(model.get("confidence_threshold", 0.25))
    frame_interval = _int_env("FRAME_INTERVAL", int(frames.get("frame_interval", 15))) if apply_env else int(frames.get("frame_interval", 15))
    max_frames = _int_env("MAX_FRAMES", int(frames.get("max_frames", 600))) if apply_env else int(frames.get("max_frames", 600))
    device = (os.environ.get("YOLO_DEVICE") if apply_env else None) or str(model.get("device", "cpu"))

    if not 0.0 < confidence <= 1.0:
        raise AIConfigError("confidence_threshold must be between 0 and 1.")
    if frame_interval < 1:
        raise AIConfigError("frame_interval must be at least 1.")
    if max_frames < 1:
        raise AIConfigError("max_frames must be at least 1.")

    levels_raw = severity_raw.get("levels") or ["low", "medium", "high", "critical"]
    if not isinstance(levels_raw, list) or len(levels_raw) < 2:
        raise AIConfigError("severity.levels must be a list with at least two levels.")
    levels = tuple(str(level).strip().lower() for level in levels_raw)

    classes: dict[str, ClassSpec] = {}
    for name, spec in classes_raw.items():
        if not isinstance(spec, dict):
            raise AIConfigError(f"Class '{name}' must be a mapping.")
        base_severity = str(spec.get("base_severity", "medium")).lower()
        if base_severity not in levels:
            raise AIConfigError(f"Class '{name}' has unknown base_severity '{base_severity}'.")
        classes[str(name)] = ClassSpec(
            name=str(name),
            display_name=str(spec.get("display_name", name)),
            category=str(spec.get("category", "road_damage")),
            base_severity=base_severity,
            color=str(spec.get("color", "#E4572E")),
            description=str(spec.get("description", "")),
        )
    if not classes:
        raise AIConfigError("At least one class must be configured.")

    unsupported: list[UnsupportedCategory] = []
    for item in raw.get("unsupported_categories") or []:
        if isinstance(item, dict) and item.get("key"):
            unsupported.append(
                UnsupportedCategory(key=str(item["key"]), label=str(item.get("label", item["key"])))
            )

    severity = SeverityRules(
        levels=levels,
        base_levels={name: spec.base_severity for name, spec in classes.items()},
        confidence_boost_threshold=float(severity_raw.get("confidence_boost_threshold", 0.70)),
        large_bbox_ratio=float(severity_raw.get("large_bbox_ratio", 0.03)),
    )

    return AIConfig(
        project_root=PROJECT_ROOT,
        config_path=path,
        model_path=model_path,
        confidence_threshold=confidence,
        iou_threshold=float(model.get("iou_threshold", 0.45)),
        imgsz=int(model.get("imgsz", 640)),
        device=device,
        frame_interval=frame_interval,
        max_frames=max_frames,
        track_iou_threshold=float(tracking.get("iou_threshold", 0.30)),
        track_max_gap_seconds=float(tracking.get("max_gap_seconds", 2.5)),
        gps_max_interpolation_gap_seconds=float(gps.get("max_interpolation_gap_seconds", 10.0)),
        gps_max_snap_seconds=float(gps.get("max_snap_seconds", 1.0)),
        classes=classes,
        unsupported_categories=tuple(unsupported),
        severity=severity,
    )
