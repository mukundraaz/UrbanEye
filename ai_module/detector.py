"""YOLOv8 detector for Urban Eye.

The detector only loads the trained weight file configured in
``ai_module/config.yaml``. It never silently downloads or falls back to a
generic YOLO checkpoint. If the trained weights are missing or expose classes
that are not configured, a clear exception is raised.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import cv2
import numpy as np

from .config import AIConfig, ClassSpec, PROJECT_ROOT, load_ai_config
from .frame_extractor import preprocess_frame


class ModelNotFoundError(FileNotFoundError):
    """The configured trained YOLO weights do not exist."""


class ModelLoadError(RuntimeError):
    """Ultralytics or torch could not load the model."""


class UnsupportedModelError(RuntimeError):
    """The weight file is not a detection model or has unconfigured classes."""


class InferenceError(RuntimeError):
    """YOLO inference failed for a frame."""


@dataclass(frozen=True)
class Detection:
    class_id: int
    class_name: str
    display_name: str
    category: str
    confidence: float
    x1: float
    y1: float
    x2: float
    y2: float
    color_hex: str

    @property
    def width(self) -> float:
        return self.x2 - self.x1

    @property
    def height(self) -> float:
        return self.y2 - self.y1

    @property
    def area(self) -> float:
        return max(0.0, self.width) * max(0.0, self.height)


def hex_to_bgr(color: str) -> tuple[int, int, int]:
    value = color.strip().lstrip("#")
    if len(value) != 6:
        return (46, 87, 228)  # safe default BGR for #E4572E
    try:
        red, green, blue = (int(value[i : i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return (46, 87, 228)
    return (blue, green, red)


class YoloDetector:
    """Thin, validated wrapper around an Ultralytics YOLOv8 detection model."""

    def __init__(self, config: AIConfig | None = None, model_path: str | Path | None = None) -> None:
        self.config = config or load_ai_config()
        self.model_path = Path(model_path).resolve() if model_path else self.config.model_path
        self._model = None
        self.class_names: dict[int, str] = {}
        self.supported_classes: tuple[str, ...] = ()
        self.unsupported_configured_classes: tuple[str, ...] = ()

        if not self.model_path.is_file():
            raise ModelNotFoundError(
                "Trained YOLO weights were not found at "
                f"'{self.model_path}'. Place the trained urbaneye_yolov8.pt file there "
                "or update MODEL_PATH. A random pretrained model will not be substituted."
            )

        config_dir = Path(os.environ.get("YOLO_CONFIG_DIR", PROJECT_ROOT / "ai_module" / ".ultralytics"))
        config_dir.mkdir(parents=True, exist_ok=True)
        os.environ.setdefault("YOLO_CONFIG_DIR", str(config_dir))

        self._load_model()

    def _load_model(self) -> None:
        try:
            from ultralytics import YOLO
        except Exception as exc:  # pragma: no cover - environment dependent
            raise ModelLoadError(
                f"Ultralytics could not be imported ({exc}). Install ai_module/requirements.txt."
            ) from exc

        try:
            model = YOLO(str(self.model_path))
        except Exception as exc:
            raise ModelLoadError(
                f"Could not load YOLO weights from '{self.model_path}': {exc}"
            ) from exc

        task = str(getattr(model, "task", "detect"))
        if task != "detect":
            raise UnsupportedModelError(
                f"Expected an object-detection model but '{self.model_path}' has task '{task}'."
            )

        raw_names = getattr(model, "names", None)
        if isinstance(raw_names, dict):
            names = {int(key): str(value) for key, value in raw_names.items()}
        elif isinstance(raw_names, (list, tuple)):
            names = {index: str(value) for index, value in enumerate(raw_names)}
        else:
            names = {}
        if not names:
            raise UnsupportedModelError("The YOLO weight file does not define any class names.")

        unknown = sorted(name for name in names.values() if name not in self.config.classes)
        if unknown:
            raise UnsupportedModelError(
                "The model reports classes that are not configured in ai_module/config.yaml: "
                + ", ".join(unknown)
            )

        supported = tuple(name for name in names.values() if name in self.config.classes)
        if not supported:
            raise UnsupportedModelError("The model does not contain any configured Urban Eye classes.")

        self._model = model
        self.class_names = names
        self.supported_classes = supported
        self.unsupported_configured_classes = tuple(
            name for name in self.config.classes if name not in supported
        )

    @property
    def device(self) -> str:
        return self.config.device

    def detect(
        self,
        frame: np.ndarray,
        *,
        confidence_threshold: float | None = None,
    ) -> list[Detection]:
        if self._model is None:
            raise InferenceError("The YOLO model is not loaded.")
        processed = preprocess_frame(frame)
        threshold = (
            self.config.confidence_threshold
            if confidence_threshold is None
            else float(confidence_threshold)
        )
        try:
            results = self._model.predict(
                source=processed,
                conf=threshold,
                iou=self.config.iou_threshold,
                imgsz=self.config.imgsz,
                device=self.config.device or None,
                verbose=False,
            )
        except Exception as exc:
            raise InferenceError(f"YOLO inference failed: {exc}") from exc

        if results is None or len(results) == 0:
            raise InferenceError("YOLO returned no result object for the frame.")
        result = results[0]
        boxes = getattr(result, "boxes", None)
        if boxes is None:
            return []

        frame_height, frame_width = processed.shape[:2]
        detections: list[Detection] = []
        for box in boxes:
            try:
                class_id = int(box.cls[0].item())
                confidence = float(box.conf[0].item())
                x1, y1, x2, y2 = (float(value) for value in box.xyxy[0].tolist())
            except Exception as exc:
                raise InferenceError(f"Could not decode a YOLO result box: {exc}") from exc

            class_name = self.class_names.get(class_id)
            spec: ClassSpec | None = self.config.classes.get(class_name or "")
            if spec is None or class_name is None:
                # Unknown classes are not expected because of validation at load
                # time, but they must never be invented or mapped by position.
                continue

            x1 = max(0.0, min(float(frame_width), x1))
            y1 = max(0.0, min(float(frame_height), y1))
            x2 = max(0.0, min(float(frame_width), x2))
            y2 = max(0.0, min(float(frame_height), y2))
            if x2 - x1 < 1.0 or y2 - y1 < 1.0:
                continue

            detections.append(
                Detection(
                    class_id=class_id,
                    class_name=class_name,
                    display_name=spec.display_name,
                    category=spec.category,
                    confidence=round(confidence, 4),
                    x1=round(x1, 2),
                    y1=round(y1, 2),
                    x2=round(x2, 2),
                    y2=round(y2, 2),
                    color_hex=spec.color,
                )
            )
        return detections

    @staticmethod
    def annotate(frame: np.ndarray, detections: Sequence[Detection]) -> np.ndarray:
        """Return a copy of ``frame`` with labelled bounding boxes drawn."""

        annotated = frame.copy()
        height, width = annotated.shape[:2]
        font = cv2.FONT_HERSHEY_SIMPLEX
        font_scale = float(max(0.5, min(0.85, max(width, height) / 1800.0)))
        thickness = max(1, int(round(min(width, height) / 600.0)))
        text_thickness = max(1, thickness - 1)

        for detection in detections:
            x1, y1, x2, y2 = (
                int(round(detection.x1)),
                int(round(detection.y1)),
                int(round(detection.x2)),
                int(round(detection.y2)),
            )
            color = hex_to_bgr(detection.color_hex)
            cv2.rectangle(annotated, (x1, y1), (x2, y2), color, thickness + 1)

            label = f"{detection.display_name} {detection.confidence * 100:.0f}%"
            (text_width, text_height), baseline = cv2.getTextSize(
                label, font, font_scale, text_thickness
            )
            box_width = min(width, text_width + 14)
            box_height = text_height + baseline + 12
            # Prefer the label above the box; place it inside when there is no room.
            header_top = y1 - box_height
            if header_top < 0:
                header_top = min(height - box_height, y1)
            header_top = max(0, header_top)
            header_bottom = min(height, header_top + box_height)
            cv2.rectangle(annotated, (x1, header_top), (min(width, x1 + box_width), header_bottom), color, -1)
            cv2.putText(
                annotated,
                label,
                (x1 + 7, header_bottom - baseline - 4 if header_top > 0 else header_bottom - 5),
                font,
                font_scale,
                (255, 255, 255),
                text_thickness,
                cv2.LINE_AA,
            )
        return annotated
