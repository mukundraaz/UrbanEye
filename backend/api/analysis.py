from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, selectinload

from backend.api.deps import get_current_user
from backend.database.connection import get_db
from backend.models.detection import Detection
from backend.models.issue import Issue
from backend.models.user import User
from backend.models.video import UploadedVideo
from backend.services.ai_service import analyze_video, get_ai_config, get_detector
from backend.services.serializers import serialize_detection

router = APIRouter()


def _get_video_or_404(db: Session, video_id: int) -> UploadedVideo:
    video = db.get(UploadedVideo, video_id)
    if video is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video not found.")
    return video


@router.post("/{video_id}", status_code=status.HTTP_202_ACCEPTED)
def start_analysis(
    video_id: int,
    background_tasks: BackgroundTasks,
    force: bool = Query(False, description="Replace results if this video was already completed."),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    video = _get_video_or_404(db, video_id)
    if video.processing_status in {"queued", "processing"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This video is already queued for analysis or being processed.",
        )
    if video.processing_status == "completed" and not force:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Analysis already completed for this video. Use force=true to re-analyze and replace its results.",
        )

    # Fail fast with a clear 503 if the trained weights are missing or invalid.
    try:
        get_detector()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"AI model unavailable: {exc}",
        ) from exc

    video.processing_status = "queued"
    video.processing_progress = 0
    video.processed_frames = 0
    video.total_frames = None
    video.error_message = None
    db.commit()

    background_tasks.add_task(analyze_video, video_id, force=force)
    return {
        "video_id": video_id,
        "processing_status": "queued",
        "message": "AI analysis queued. Poll the status endpoint for progress.",
    }


@router.get("/{video_id}/status")
def analysis_status(
    video_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    video = _get_video_or_404(db, video_id)
    detection_count = db.query(Detection).filter(Detection.video_id == video_id).count()
    return {
        "video_id": video.id,
        "processing_status": video.processing_status,
        "processing_progress": video.processing_progress,
        "processed_frames": video.processed_frames,
        "total_frames": video.total_frames,
        "error_message": video.error_message,
        "detection_count": detection_count,
        "frame_interval": int(get_ai_config().frame_interval),
    }


@router.get("/{video_id}/results")
def analysis_results(
    video_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    video = _get_video_or_404(db, video_id)
    detections = (
        db.query(Detection)
        .options(
            selectinload(Detection.video),
            selectinload(Detection.issue).selectinload(Issue.department),
        )
        .filter(Detection.video_id == video_id)
        .order_by(Detection.frame_timestamp.asc(), Detection.id.asc())
        .all()
    )
    return {
        "video_id": video.id,
        "processing_status": video.processing_status,
        "processing_progress": video.processing_progress,
        "error_message": video.error_message,
        "detection_count": len(detections),
        "items": [serialize_detection(detection) for detection in detections],
    }
