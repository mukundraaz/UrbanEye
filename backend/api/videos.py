from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session, selectinload

from backend.api.deps import get_current_user
from backend.database.connection import get_db
from backend.models.user import User
from backend.models.video import UploadedVideo
from backend.services.serializers import serialize_video
from backend.services.video_service import (
    VideoValidationError,
    create_video_record,
    save_video_upload,
    validate_coordinates,
)

router = APIRouter()


def _get_video_or_404(db: Session, video_id: int) -> UploadedVideo:
    video = db.get(UploadedVideo, video_id)
    if video is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video not found.")
    return video


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_video(
    file: UploadFile = File(...),
    latitude: float | None = Form(None),
    longitude: float | None = Form(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        validated_lat, validated_lon = validate_coordinates(latitude, longitude)
    except VideoValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    try:
        saved = await save_video_upload(file)
    except VideoValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    try:
        video = create_video_record(
            db,
            saved,
            current_user.id,
            latitude=validated_lat,
            longitude=validated_lon,
        )
    except Exception:
        from backend.config import settings

        try:
            (settings.upload_root / saved["file_path"]).unlink(missing_ok=True)
        except OSError:
            pass
        raise
    payload = serialize_video(video, detection_count=0, gps_record_count=0)
    payload["message"] = "Video uploaded successfully."
    return payload


@router.get("")
def list_videos(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    processing_status: str | None = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.query(UploadedVideo).options(
        selectinload(UploadedVideo.detections),
        selectinload(UploadedVideo.gps_records),
    )
    if processing_status:
        query = query.filter(UploadedVideo.processing_status == processing_status)
    total = query.count()
    videos = (
        query.order_by(UploadedVideo.upload_time.desc(), UploadedVideo.id.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )
    return {
        "items": [
            serialize_video(
                video,
                detection_count=len(video.detections),
                gps_record_count=len(video.gps_records),
            )
            for video in videos
        ],
        "total": total,
        "skip": skip,
        "limit": limit,
    }


@router.get("/{video_id}")
def get_video(
    video_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    video = _get_video_or_404(db, video_id)
    return serialize_video(
        video,
        detection_count=len(video.detections),
        gps_record_count=len(video.gps_records),
    )
