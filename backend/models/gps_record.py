from __future__ import annotations

from sqlalchemy import Column, DateTime, Double, ForeignKey, Index, Integer, UniqueConstraint
from sqlalchemy.orm import relationship

from backend.database.connection import Base, utcnow


class GpsRecord(Base):
    __tablename__ = "gps_records"

    id = Column(Integer, primary_key=True, autoincrement=True)
    video_id = Column(Integer, ForeignKey("uploaded_videos.id", ondelete="CASCADE"), nullable=False, index=True)
    timestamp = Column(DateTime, nullable=False)
    latitude = Column(Double, nullable=False)
    longitude = Column(Double, nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow)

    video = relationship("UploadedVideo", back_populates="gps_records")

    __table_args__ = (
        UniqueConstraint("video_id", "timestamp", name="uq_gps_records_video_timestamp"),
        Index("ix_gps_records_video_time", "video_id", "timestamp"),
    )
