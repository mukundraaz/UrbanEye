"""End-to-end Urban Eye AI pipeline.

Video -> OpenCV frame sampling -> YOLOv8 inference -> temporal deduplication ->
rule-based severity -> annotated keyframe -> GPX timestamp synchronisation.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Sequence

import cv2
import numpy as np

from .config import AIConfig, load_ai_config
from .detector import Detection, YoloDetector
from .frame_extractor import ExtractedFrame, FrameExtractor
from .gps_sync import (
    LOCATION_UNAVAILABLE,
    GpsMatch,
    GpsPoint,
    GpsTrack,
)
from .severity import assess_severity


class PipelineError(RuntimeError):
    """Raised when a video cannot be processed into validated detections."""


@dataclass(frozen=True)
class DetectionRecord:
    class_name: str
    display_name: str
    category: str
    confidence: float
    bbox_x1: float
    bbox_y1: float
    bbox_x2: float
    bbox_y2: float
    frame_timestamp: float
    frame_index: int
    severity: str
    severity_reasons: tuple[str, ...]
    latitude: float | None
    longitude: float | None
    location_status: str
    annotated_frame_path: str
    occurrences: int = 1

    def as_dict(self) -> dict:
        return {
            "class_name": self.class_name,
            "display_name": self.display_name,
            "category": self.category,
            "confidence": self.confidence,
            "bbox_x1": self.bbox_x1,
            "bbox_y1": self.bbox_y1,
            "bbox_x2": self.bbox_x2,
            "bbox_y2": self.bbox_y2,
            "frame_timestamp": self.frame_timestamp,
            "severity": self.severity,
            "severity_reasons": list(self.severity_reasons),
            "latitude": self.latitude,
            "longitude": self.longitude,
            "location_status": self.location_status,
            "annotated_frame_path": self.annotated_frame_path,
        }


def _iou(box_a: tuple[float, float, float, float], box_b: tuple[float, float, float, float]) -> float:
    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b
    inter_x1, inter_y1 = max(ax1, bx1), max(ay1, by1)
    inter_x2, inter_y2 = min(ax2, bx2), min(ay2, by2)
    inter = max(0.0, inter_x2 - inter_x1) * max(0.0, inter_y2 - inter_y1)
    if inter <= 0:
        return 0.0
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


@dataclass
class _Track:
    best_detection: Detection
    best_frame_index: int
    best_timestamp: float
    best_frame: np.ndarray
    best_frame_detections: list[Detection]
    last_box: tuple[float, float, float, float]
    last_timestamp: float
    last_frame_index: int
    occurrences: int = 1


ProgressCallback = Callable[[int, int | None], None]


class AIPipeline:
    """Detect road defects in one video and produce structured records."""

    def __init__(self, config: AIConfig | None = None, detector: YoloDetector | None = None) -> None:
        self.config = config or load_ai_config()
        self.detector = detector or YoloDetector(self.config)
        self.extractor = FrameExtractor(
            frame_interval=self.config.frame_interval,
            max_frames=self.config.max_frames,
        )

    def _build_gps_track(
        self,
        gps_points: Sequence[GpsPoint] | None,
        video_start_utc: datetime | None,
        time_offset_seconds: float,
    ) -> GpsTrack | None:
        if not gps_points or video_start_utc is None:
            return None
        return GpsTrack(
            gps_points,
            max_interpolation_gap_seconds=self.config.gps_max_interpolation_gap_seconds,
            max_snap_seconds=self.config.gps_max_snap_seconds,
            video_start_utc=video_start_utc,
            time_offset_seconds=time_offset_seconds,
        )

    def process_video(
        self,
        video_path: str | Path,
        *,
        gps_points: Sequence[GpsPoint] | None = None,
        video_start_utc: datetime | None = None,
        time_offset_seconds: float = 0.0,
        progress_callback: ProgressCallback | None = None,
        output_dir: str | Path | None = None,
        public_prefix: str = "uploads/frames",
    ) -> list[DetectionRecord]:
        gps_track = self._build_gps_track(gps_points, video_start_utc, time_offset_seconds)
        target_dir = Path(output_dir) if output_dir else self.config.project_root / "uploads" / "frames"
        try:
            target_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise PipelineError(f"Could not create annotated-frame directory '{target_dir}': {exc}") from exc

        tracks: list[_Track] = []

        for extracted in self.extractor.extract(video_path, progress_callback=progress_callback):
            self._consume_frame(extracted, tracks)

        # Deterministic ordering: chronological, then class, then position.
        tracks.sort(
            key=lambda track: (
                track.best_timestamp,
                track.best_detection.class_name,
                track.best_detection.x1,
                track.best_detection.y1,
            )
        )

        records: list[DetectionRecord] = []
        prefix = public_prefix.strip("/")
        for track in tracks:
            detection = track.best_detection
            frame_height, frame_width = track.best_frame.shape[:2]
            frame_area = float(frame_width * frame_height)
            area_ratio = detection.area / frame_area if frame_area > 0 else 0.0
            severity = assess_severity(
                detection.class_name,
                detection.confidence,
                area_ratio,
                self.config.severity,
            )

            if gps_track is not None:
                match: GpsMatch = gps_track.locate_video_time(track.best_timestamp)
            else:
                match = GpsMatch(None, None, LOCATION_UNAVAILABLE)

            annotated = YoloDetector.annotate(track.best_frame, track.best_frame_detections)
            filename = f"det_{uuid.uuid4().hex}.jpg"
            encoded_ok, encoded = cv2.imencode(
                ".jpg", annotated, [int(cv2.IMWRITE_JPEG_QUALITY), 90]
            )
            if not encoded_ok:
                raise PipelineError(
                    f"OpenCV could not encode the annotated frame for a {detection.class_name} detection."
                )
            try:
                (target_dir / filename).write_bytes(encoded.tobytes())
            except OSError as exc:
                raise PipelineError(f"Could not save annotated frame '{filename}': {exc}") from exc

            records.append(
                DetectionRecord(
                    class_name=detection.class_name,
                    display_name=detection.display_name,
                    category=detection.category,
                    confidence=detection.confidence,
                    bbox_x1=detection.x1,
                    bbox_y1=detection.y1,
                    bbox_x2=detection.x2,
                    bbox_y2=detection.y2,
                    frame_timestamp=round(track.best_timestamp, 3),
                    frame_index=track.best_frame_index,
                    severity=severity.level,
                    severity_reasons=severity.reasons,
                    latitude=match.latitude,
                    longitude=match.longitude,
                    location_status=match.location_status,
                    annotated_frame_path=f"{prefix}/{filename}" if prefix else filename,
                    occurrences=track.occurrences,
                )
            )
        return records

    def _consume_frame(self, extracted: ExtractedFrame, tracks: list[_Track]) -> None:
        detections = self.detector.detect(extracted.image)
        for detection in detections:
            box = (detection.x1, detection.y1, detection.x2, detection.y2)
            best_track: _Track | None = None
            best_iou = self.config.track_iou_threshold
            for track in tracks:
                if track.best_detection.class_name != detection.class_name:
                    continue
                if track.last_frame_index == extracted.frame_index:
                    continue
                gap = extracted.timestamp - track.last_timestamp
                if gap < 0 or gap > self.config.track_max_gap_seconds:
                    continue
                overlap = _iou(track.last_box, box)
                if overlap >= best_iou:
                    best_iou = overlap
                    best_track = track

            if best_track is None:
                tracks.append(
                    _Track(
                        best_detection=detection,
                        best_frame_index=extracted.frame_index,
                        best_timestamp=extracted.timestamp,
                        best_frame=extracted.image.copy(),
                        best_frame_detections=list(detections),
                        last_box=box,
                        last_timestamp=extracted.timestamp,
                        last_frame_index=extracted.frame_index,
                    )
                )
            else:
                best_track.occurrences += 1
                best_track.last_box = box
                best_track.last_timestamp = extracted.timestamp
                best_track.last_frame_index = extracted.frame_index
                if detection.confidence > best_track.best_detection.confidence:
                    best_track.best_detection = detection
                    best_track.best_frame_index = extracted.frame_index
                    best_track.best_timestamp = extracted.timestamp
                    best_track.best_frame = extracted.image.copy()
                    best_track.best_frame_detections = list(detections)
