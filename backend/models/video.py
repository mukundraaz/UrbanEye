from __future__ import annotations

from sqlalchemy import Column, DateTime, Double, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import relationship

from backend.database.connection import Base, utcnow


class UploadedVideo(Base):
    __tablename__ = "uploaded_videos"

    id = Column(Integer, primary_key=True, autoincrement=True)
    filename = Column(String(255), nullable=False)
    original_filename = Column(String(255), nullable=False)
    file_path = Column(String(500), nullable=False)
    file_size_bytes = Column(Integer, nullable=False, default=0)
    duration = Column(Float, nullable=True)
    fps = Column(Float, nullable=True)
    width = Column(Integer, nullable=True)
    height = Column(Integer, nullable=True)
    upload_time = Column(DateTime, nullable=False, default=utcnow)
    processing_status = Column(String(20), nullable=False, default="uploaded", index=True)
    processing_progress = Column(Integer, nullable=False, default=0)
    processed_frames = Column(Integer, nullable=False, default=0)
    total_frames = Column(Integer, nullable=True)
    error_message = Column(Text, nullable=True)
    owner_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)

    # Manual road location coordinates supplied during video upload.
    latitude = Column(Double, nullable=True)
    longitude = Column(Double, nullable=True)

    # GPS synchronisation metadata (the GPS points themselves live in gps_records).
    video_start_utc = Column(DateTime, nullable=True)
    gps_time_offset_seconds = Column(Float, nullable=False, default=0.0)
    gps_alignment = Column(String(20), nullable=True)  # "absolute" or "first_point"
    gps_source_filename = Column(String(255), nullable=True)

    owner = relationship("User", back_populates="videos")
    detections = relationship(
        "Detection",
        back_populates="video",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    gps_records = relationship(
        "GpsRecord",
        back_populates="video",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="GpsRecord.timestamp",
    )

    __table_args__ = (
        Index("ix_uploaded_videos_status_upload_time", "processing_status", "upload_time"),
    )
