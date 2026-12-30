"""Validated video upload storage and metadata probing."""

from __future__ import annotations

import asyncio
import math
import uuid
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy.orm import Session

from ai_module.frame_extractor import VideoOpenError, probe_video
from backend.config import Settings, settings as default_settings
from backend.models.video import UploadedVideo

ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".avi", ".mov"}
CHUNK_SIZE = 1024 * 1024


class VideoValidationError(ValueError):
    """The uploaded file is not an acceptable road video."""


def validate_coordinates(
    latitude: float | None,
    longitude: float | None,
) -> tuple[float | None, float | None]:
    """Validate optional manual road coordinates for an uploaded video."""

    if latitude is None and longitude is None:
        return None, None
    if latitude is None or longitude is None:
        raise VideoValidationError("Both latitude and longitude must be provided together.")
    lat = float(latitude)
    lon = float(longitude)
    if not (math.isfinite(lat) and math.isfinite(lon)):
        raise VideoValidationError("Latitude and longitude must be finite numbers.")
    if not -90.0 <= lat <= 90.0:
        raise VideoValidationError("Latitude must be between -90 and 90 degrees.")
    if not -180.0 <= lon <= 180.0:
        raise VideoValidationError("Longitude must be between -180 and 180 degrees.")
    return lat, lon


def video_absolute_path(video: UploadedVideo, app_settings: Settings | None = None) -> Path:
    app_settings = app_settings or default_settings
    relative = Path(video.file_path)
    if relative.is_absolute():
        return relative
    return (app_settings.upload_root / relative).resolve()


def annotation_absolute_path(path: str, app_settings: Settings | None = None) -> Path | None:
    app_settings = app_settings or default_settings
    if not path:
        return None
    relative = Path(path)
    if relative.is_absolute():
        return relative
    # Accept both "frames/file.jpg" (current format) and legacy "uploads/frames/file.jpg".
    parts = relative.parts
    if parts and parts[0] == "uploads":
        relative = Path(*parts[1:])
    return (app_settings.upload_root / relative).resolve()


def clean_original_filename(filename: str | None) -> str:
    raw = (filename or "").replace("\\", "/").split("/")[-1].strip()
    raw = "".join(ch for ch in raw if ch.isprintable() and ch not in {'"', "<", ">", "|", ":", "*", "?"})
    if not raw:
        raise VideoValidationError("The uploaded file has no usable filename.")
    return raw[:255]


async def save_video_upload(
    upload: UploadFile,
    *,
    app_settings: Settings | None = None,
) -> dict:
    """Stream an upload to disk, enforce limits and probe it with OpenCV."""

    app_settings = app_settings or default_settings
    original_name = clean_original_filename(upload.filename)
    extension = Path(original_name).suffix.lower()
    if extension not in ALLOWED_VIDEO_EXTENSIONS:
        allowed = ", ".join(sorted(ext.lstrip(".").upper() for ext in ALLOWED_VIDEO_EXTENSIONS))
        shown = extension or "(none)"
        raise VideoValidationError(f"Unsupported video format '{shown}'. Allowed formats: {allowed}.")

    videos_dir = app_settings.videos_dir
    videos_dir.mkdir(parents=True, exist_ok=True)
    stored_filename = f"{uuid.uuid4().hex}{extension}"
    final_path = videos_dir / stored_filename
    temp_path = videos_dir / f".{stored_filename}.part"
    max_bytes = app_settings.max_video_bytes
    total = 0

    try:
        with temp_path.open("wb") as target:
            while True:
                chunk = await upload.read(CHUNK_SIZE)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise VideoValidationError(
                        f"Video is larger than the {app_settings.MAX_FILE_SIZE_MB} MB upload limit."
                    )
                target.write(chunk)
        if total == 0:
            raise VideoValidationError("The uploaded video file is empty.")

        try:
            info = await asyncio.to_thread(probe_video, temp_path)
        except VideoOpenError as exc:
            raise VideoValidationError(f"Invalid or corrupted video: {exc}") from exc

        temp_path.replace(final_path)
    except Exception:
        for candidate in (temp_path, final_path):
            try:
                candidate.unlink(missing_ok=True)
            except OSError:
                pass
        raise
    finally:
        await upload.close()

    return {
        "filename": stored_filename,
        "original_filename": original_name,
        "file_path": f"videos/{stored_filename}",
        "file_size_bytes": total,
        "duration": info.duration,
        "fps": info.fps if info.fps > 0 else None,
        "width": info.width,
        "height": info.height,
    }


def create_video_record(
    db: Session,
    saved: dict,
    owner_id: int | None,
    *,
    latitude: float | None = None,
    longitude: float | None = None,
) -> UploadedVideo:
    video = UploadedVideo(
        filename=saved["filename"],
        original_filename=saved["original_filename"],
        file_path=saved["file_path"],
        file_size_bytes=saved["file_size_bytes"],
        duration=saved["duration"],
        fps=saved["fps"],
        width=saved["width"],
        height=saved["height"],
        processing_status="uploaded",
        processing_progress=0,
        processed_frames=0,
        owner_id=owner_id,
        latitude=latitude,
        longitude=longitude,
    )
    db.add(video)
    db.commit()
    db.refresh(video)
    return video


def remove_video_file(video: UploadedVideo, app_settings: Settings | None = None) -> None:
    try:
        video_absolute_path(video, app_settings).unlink(missing_ok=True)
    except OSError:
        pass
