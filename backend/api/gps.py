from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session

from backend.api.deps import get_current_user
from backend.database.connection import get_db
from backend.models.user import User
from backend.models.video import UploadedVideo
from backend.services.gps_service import (
    GpsUploadError,
    get_gps_status,
    get_gps_summary,
    upload_gps_for_video,
)

router = APIRouter()


def _get_video_or_404(db: Session, video_id: int) -> UploadedVideo:
    video = db.get(UploadedVideo, video_id)
    if video is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video not found.")
    return video


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_gps(
    video_id: int = Form(..., ge=1),
    file: UploadFile = File(...),
    video_start_utc: str | None = Form(None),
    time_offset_seconds: float = Form(0.0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Upload a GPX track for an existing video and re-sync its detections.

    ``video_start_utc`` is the absolute UTC time corresponding to video
    timestamp 0 (after applying ``time_offset_seconds``). When omitted, video
    t=0 is explicitly aligned to the first GPX point ("first_point").
    """

    video = _get_video_or_404(db, video_id)
    max_bytes = 5 * 1024 * 1024 + 1
    chunks: list[bytes] = []
    total = 0
    try:
        while True:
            chunk = await file.read(1024 * 256)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail="The GPX file exceeds the upload size limit.",
                )
            chunks.append(chunk)
    finally:
        await file.close()

    content = b"".join(chunks)
    # The settings-aware limit is enforced inside upload_gps_for_video.
    if video_start_utc is not None and not video_start_utc.strip():
        video_start_utc = None
    try:
        result = upload_gps_for_video(
            db,
            video,
            content=content,
            filename=file.filename,
            video_start_utc_raw=video_start_utc,
            time_offset_seconds=time_offset_seconds,
        )
    except GpsUploadError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return result


@router.get("/status")
def gps_status(
    video_id: int | None = Query(None, ge=1),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """GPS attachment/sync status for all videos or one specific video."""

    video = _get_video_or_404(db, video_id) if video_id is not None else None
    return get_gps_status(db, video)


@router.get("/{video_id}")
def get_gps(
    video_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    video = _get_video_or_404(db, video_id)
    return get_gps_summary(db, video)
