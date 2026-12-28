from __future__ import annotations

from pydantic import BaseModel


class GpsUploadResponse(BaseModel):
    video_id: int
    records_imported: int
    alignment: str
    video_start_utc: str
    time_offset_seconds: float
    gps_start_timestamp: str
    gps_end_timestamp: str
    synced_detections: int
    located_detections: int
    unlocated_detections: int
    message: str
