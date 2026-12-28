"""GPX upload, video/GPS alignment and re-synchronisation of stored detections."""

from __future__ import annotations

import math
from datetime import datetime
from pathlib import Path

from sqlalchemy.orm import Session

from ai_module.gps_sync import (
    GpsParseError,
    GpsPoint,
    GpsTrack,
    LOCATION_EXACT,
    LOCATION_INTERPOLATED,
    LOCATION_UNAVAILABLE,
    ensure_utc_naive,
    format_utc,
    parse_gpx_bytes,
    parse_iso_utc,
)
from backend.config import settings
from backend.models.detection import Detection
from backend.models.gps_record import GpsRecord
from backend.models.video import UploadedVideo
from backend.services.ai_service import get_ai_config


class GpsUploadError(ValueError):
    """The GPX upload or its alignment parameters are invalid."""


def _validate_offset(value: float) -> float:
    try:
        offset = float(value)
    except (TypeError, ValueError) as exc:
        raise GpsUploadError("time_offset_seconds must be a number.") from exc
    if not math.isfinite(offset):
        raise GpsUploadError("time_offset_seconds must be finite.")
    if abs(offset) > 86400 * 7:
        raise GpsUploadError("time_offset_seconds is unreasonably large (limit: 7 days).")
    return offset


def upload_gps_for_video(
    db: Session,
    video: UploadedVideo,
    *,
    content: bytes,
    filename: str | None,
    video_start_utc_raw: str | None,
    time_offset_seconds: float,
) -> dict:
    """Replace a video's GPS points and re-sync all existing detections."""

    original_name = Path((filename or "track.gpx").replace("\\", "/").split("/")[-1]).name
    if Path(original_name).suffix.lower() != ".gpx":
        raise GpsUploadError("Only .gpx files are accepted.")
    if not content:
        raise GpsUploadError("The uploaded GPX file is empty.")
    if len(content) > settings.max_gpx_bytes:
        raise GpsUploadError(f"GPX file is larger than the {settings.MAX_GPX_SIZE_MB} MB limit.")

    offset = _validate_offset(time_offset_seconds)
    try:
        points = parse_gpx_bytes(content)
    except GpsParseError as exc:
        raise GpsUploadError(str(exc)) from exc

    if video_start_utc_raw is not None and str(video_start_utc_raw).strip():
        try:
            video_start_utc = parse_iso_utc(str(video_start_utc_raw))
            alignment = "absolute"
        except ValueError as exc:
            raise GpsUploadError(str(exc)) from exc
    else:
        # Explicit, documented fallback: video t=0 is aligned to the first GPX
        # point. This is not a guessed coordinate - it is the user's upload.
        video_start_utc = points[0].timestamp
        alignment = "first_point"

    config = get_ai_config()
    track = GpsTrack(
        points,
        max_interpolation_gap_seconds=config.gps_max_interpolation_gap_seconds,
        max_snap_seconds=config.gps_max_snap_seconds,
        video_start_utc=video_start_utc,
        time_offset_seconds=offset,
    )

    try:
        db.query(GpsRecord).filter(GpsRecord.video_id == video.id).delete(synchronize_session=False)
        db.execute(
            GpsRecord.__table__.insert(),
            [
                {
                    "video_id": video.id,
                    "timestamp": point.timestamp,
                    "latitude": point.latitude,
                    "longitude": point.longitude,
                }
                for point in points
            ],
        )
        video.video_start_utc = video_start_utc
        video.gps_time_offset_seconds = offset
        video.gps_alignment = alignment
        video.gps_source_filename = original_name[:255]

        detections = (
            db.query(Detection).filter(Detection.video_id == video.id).all()
        )
        located = 0
        for detection in detections:
            match = track.locate_video_time(detection.frame_timestamp)
            detection.latitude = match.latitude
            detection.longitude = match.longitude
            detection.location_status = match.location_status
            if match.located:
                located += 1
        db.commit()
    except Exception:
        db.rollback()
        raise

    return {
        "video_id": video.id,
        "records_imported": len(points),
        "alignment": alignment,
        "video_start_utc": format_utc(video_start_utc),
        "time_offset_seconds": offset,
        "gps_start_timestamp": format_utc(points[0].timestamp),
        "gps_end_timestamp": format_utc(points[-1].timestamp),
        "synced_detections": len(detections),
        "located_detections": located,
        "unlocated_detections": len(detections) - located,
        "message": (
            f"Imported {len(points)} GPS point(s). "
            f"{located} of {len(detections)} detection(s) received coordinates."
        ),
    }


def get_gps_summary(db: Session, video: UploadedVideo, *, sample_limit: int = 500) -> dict:
    from backend.services.serializers import serialize_gps_record

    records = (
        db.query(GpsRecord)
        .filter(GpsRecord.video_id == video.id)
        .order_by(GpsRecord.timestamp.asc())
        .all()
    )
    located = (
        db.query(Detection)
        .filter(
            Detection.video_id == video.id,
            Detection.location_status.in_([LOCATION_EXACT, LOCATION_INTERPOLATED]),
        )
        .count()
    )
    unlocated = db.query(Detection).filter(Detection.video_id == video.id).count() - located
    return {
        "video_id": video.id,
        "record_count": len(records),
        "start_timestamp": format_utc(records[0].timestamp) if records else None,
        "end_timestamp": format_utc(records[-1].timestamp) if records else None,
        "video_start_utc": format_utc(video.video_start_utc),
        "time_offset_seconds": video.gps_time_offset_seconds,
        "alignment": video.gps_alignment,
        "source_filename": video.gps_source_filename,
        "located_detections": located,
        "unlocated_detections": unlocated,
        "records": [serialize_gps_record(record) for record in records[:sample_limit]],
        "records_truncated": len(records) > sample_limit,
    }
