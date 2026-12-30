"""Model lifecycle and background video-analysis orchestration."""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import replace
from pathlib import Path

from ai_module.config import AIConfig, load_ai_config
from ai_module.detector import YoloDetector
from ai_module.gps_sync import GpsPoint, LOCATION_MANUAL, LOCATION_UNAVAILABLE
from ai_module.pipeline import AIPipeline, DetectionRecord, PipelineError
from backend.config import settings
from backend.database.connection import SessionLocal
from backend.models.detection import Detection
from backend.models.gps_record import GpsRecord
from backend.models.issue import Issue
from backend.models.video import UploadedVideo
from backend.services.video_service import annotation_absolute_path, video_absolute_path

logger = logging.getLogger("urbaneye.ai")

_model_lock = threading.RLock()
_analysis_lock = threading.Lock()
_detector: YoloDetector | None = None
_ai_config: AIConfig | None = None
_model_error: str | None = None


def get_ai_config() -> AIConfig:
    """Merge YAML rules with backend environment settings."""

    global _ai_config
    with _model_lock:
        if _ai_config is None:
            base = load_ai_config(apply_env=False)
            _ai_config = replace(
                base,
                model_path=settings.model_path_abs,
                confidence_threshold=float(settings.CONFIDENCE_THRESHOLD),
                frame_interval=int(settings.FRAME_INTERVAL),
                max_frames=int(settings.MAX_FRAMES),
                device=str(settings.YOLO_DEVICE or "cpu"),
            )
        return _ai_config


def get_detector(force_reload: bool = False) -> YoloDetector:
    """Load and cache the trained YOLO detector; never falls back to another model."""

    global _detector, _model_error
    with _model_lock:
        if _detector is not None and not force_reload:
            return _detector
        _detector = None
        try:
            detector = YoloDetector(get_ai_config())
        except Exception as exc:
            _model_error = f"{type(exc).__name__}: {exc}"
            raise
        _detector = detector
        _model_error = None
        logger.info(
            "Loaded trained YOLO model from %s with classes: %s",
            detector.model_path,
            ", ".join(detector.supported_classes),
        )
        return detector


def get_model_status(*, load: bool = True) -> dict:
    """Return AI readiness metadata for health checks and the UI."""

    config = get_ai_config()
    detector: YoloDetector | None = _detector
    error: str | None = _model_error
    if load and detector is None:
        try:
            detector = get_detector()
            error = None
        except Exception as exc:
            detector = None
            error = str(exc)
    supported_names = list(detector.supported_classes) if detector else []
    classes = []
    for name, spec in config.classes.items():
        classes.append(
            {
                "name": name,
                "display_name": spec.display_name,
                "category": spec.category,
                "base_severity": spec.base_severity,
                "color": spec.color,
                "description": spec.description,
                "supported": name in supported_names,
            }
        )
    return {
        "ready": detector is not None,
        "path": str(config.model_path),
        "error": error,
        "supported_classes": supported_names,
        "unsupported_configured_classes": list(detector.unsupported_configured_classes) if detector else [],
        "classes": classes,
        "unsupported_categories": [
            {"key": item.key, "label": item.label} for item in config.unsupported_categories
        ],
        "device": config.device,
        "frame_interval": config.frame_interval,
        "confidence_threshold": config.confidence_threshold,
    }


def _set_progress(video_id: int, processed: int, total: int | None) -> None:
    db = SessionLocal()
    try:
        video = db.get(UploadedVideo, video_id)
        if video is None or video.processing_status != "processing":
            return
        video.processed_frames = processed
        if total:
            video.total_frames = total
            video.processing_progress = max(1, min(95, int(processed * 95 / max(total, 1))))
        db.commit()
    except Exception:  # Progress persistence must never abort analysis.
        db.rollback()
        logger.exception("Could not persist analysis progress for video %s", video_id)
    finally:
        db.close()


def _mark_failed(video_id: int, message: str) -> None:
    db = SessionLocal()
    try:
        video = db.get(UploadedVideo, video_id)
        if video is not None:
            video.processing_status = "failed"
            video.error_message = message[:2000]
            db.commit()
    except Exception:
        db.rollback()
        logger.exception("Could not mark video %s as failed", video_id)
    finally:
        db.close()


def recover_interrupted_analyses() -> int:
    """Mark jobs left queued/processing by a previous server process as failed."""

    db = SessionLocal()
    try:
        videos = (
            db.query(UploadedVideo)
            .filter(UploadedVideo.processing_status.in_(["queued", "processing"]))
            .all()
        )
        for video in videos:
            video.processing_status = "failed"
            video.error_message = (
                "Processing was interrupted by a backend restart. Start analysis again."
            )
        db.commit()
        return len(videos)
    except Exception:
        db.rollback()
        logger.exception("Could not recover interrupted analysis jobs")
        return 0
    finally:
        db.close()


def _new_detection(
    record: DetectionRecord,
    video_id: int,
    frame_index: int | None = None,
    *,
    fallback_latitude: float | None = None,
    fallback_longitude: float | None = None,
) -> Detection:
    latitude = record.latitude
    longitude = record.longitude
    location_status = record.location_status
    if (
        (latitude is None or longitude is None or location_status == LOCATION_UNAVAILABLE)
        and fallback_latitude is not None
        and fallback_longitude is not None
    ):
        latitude = float(fallback_latitude)
        longitude = float(fallback_longitude)
        location_status = LOCATION_MANUAL
    return Detection(
        video_id=video_id,
        class_name=record.class_name,
        confidence=record.confidence,
        bbox_x1=record.bbox_x1,
        bbox_y1=record.bbox_y1,
        bbox_x2=record.bbox_x2,
        bbox_y2=record.bbox_y2,
        frame_timestamp=record.frame_timestamp,
        frame_index=frame_index if frame_index is not None else getattr(record, "frame_index", None),
        latitude=latitude,
        longitude=longitude,
        location_status=location_status,
        severity=record.severity,
        annotated_frame_path=record.annotated_frame_path,
    )


def analyze_video(video_id: int, *, force: bool = False) -> None:
    """Background job: run the real YOLO/OpenCV pipeline and persist its results."""

    started = time.time()
    written_paths: list[Path] = []
    db = SessionLocal()
    try:
        with _analysis_lock:
            db.expire_all()
            video = db.get(UploadedVideo, video_id)
            if video is None:
                logger.warning("Analysis requested for missing video %s", video_id)
                return
            if video.processing_status == "completed" and not force:
                logger.info("Video %s is already completed; skipping duplicate analysis", video_id)
                return

            video.processing_status = "processing"
            video.processing_progress = 0
            video.processed_frames = 0
            video.total_frames = None
            video.error_message = None
            db.commit()

            video_path = video_absolute_path(video)
            if not video_path.is_file():
                raise PipelineError("The stored video file is missing from the uploads directory.")

            gps_rows = (
                db.query(GpsRecord)
                .filter(GpsRecord.video_id == video_id)
                .order_by(GpsRecord.timestamp.asc())
                .all()
            )
            gps_points = [
                GpsPoint(row.timestamp, float(row.latitude), float(row.longitude))
                for row in gps_rows
            ]
            video_start_utc = video.video_start_utc
            offset_seconds = float(video.gps_time_offset_seconds or 0.0)

            detector = get_detector()
            pipeline = AIPipeline(config=get_ai_config(), detector=detector)
            progress_state = {"processed": 0, "total": None}

            def on_progress(processed: int, total: int | None) -> None:
                progress_state["processed"] = processed
                progress_state["total"] = total
                _set_progress(video_id, processed, total)

            logger.info("Starting analysis for video %s (%s)", video_id, video_path)
            records = pipeline.process_video(
                video_path,
                gps_points=gps_points,
                video_start_utc=video_start_utc,
                time_offset_seconds=offset_seconds,
                progress_callback=on_progress,
                output_dir=settings.frames_dir,
                public_prefix="frames",
            )
            written_paths = [
                path
                for path in (annotation_absolute_path(record.annotated_frame_path) for record in records)
                if path is not None
            ]

            db.expire_all()
            video = db.get(UploadedVideo, video_id)
            if video is None:
                raise PipelineError("The video was removed while analysis was running.")

            old_detections = db.query(Detection).filter(Detection.video_id == video_id).all()
            old_paths = [
                path
                for path in (
                    annotation_absolute_path(detection.annotated_frame_path)
                    for detection in old_detections
                )
                if path is not None
            ]
            if old_detections:
                old_ids = [detection.id for detection in old_detections]
                db.query(Issue).filter(Issue.detection_id.in_(old_ids)).delete(
                    synchronize_session=False
                )
                db.query(Detection).filter(Detection.video_id == video_id).delete(
                    synchronize_session=False
                )
                db.flush()

            for record in records:
                detection = _new_detection(
                    record,
                    video_id,
                    fallback_latitude=video.latitude,
                    fallback_longitude=video.longitude,
                )
                db.add(detection)
                db.flush()
                db.add(Issue(detection_id=detection.id, issue_status="open"))

            video.processing_status = "completed"
            video.processing_progress = 100
            video.processed_frames = int(progress_state["processed"] or 0)
            if progress_state["total"]:
                video.total_frames = int(progress_state["total"])
            video.error_message = None
            db.commit()

            # Old annotated images are removed only after the replacement committed.
            new_path_set = set(written_paths)
            for old_path in old_paths:
                if old_path not in new_path_set:
                    try:
                        old_path.unlink(missing_ok=True)
                    except OSError:
                        logger.warning("Could not remove old annotated frame %s", old_path)

            logger.info(
                "Analysis completed for video %s: %d detections in %.1fs",
                video_id,
                len(records),
                time.time() - started,
            )
    except Exception as exc:
        db.rollback()
        message = str(exc) or type(exc).__name__
        logger.exception("Analysis failed for video %s: %s", video_id, message)
        if not written_paths:
            # A failure before DB hand-off can still leave annotation files if
            # the error occurred while returning records.
            pass
        for path in written_paths:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        _mark_failed(video_id, message)
    finally:
        db.close()
