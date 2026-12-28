from __future__ import annotations

from sqlalchemy import Column, DateTime, Double, Float, ForeignKey, Index, Integer, String
from sqlalchemy.orm import relationship

from backend.database.connection import Base, utcnow


class Detection(Base):
    __tablename__ = "detections"

    id = Column(Integer, primary_key=True, autoincrement=True)
    video_id = Column(Integer, ForeignKey("uploaded_videos.id", ondelete="CASCADE"), nullable=False, index=True)
    class_name = Column(String(64), nullable=False, index=True)
    confidence = Column(Float, nullable=False)
    bbox_x1 = Column(Float, nullable=False)
    bbox_y1 = Column(Float, nullable=False)
    bbox_x2 = Column(Float, nullable=False)
    bbox_y2 = Column(Float, nullable=False)
    frame_timestamp = Column(Float, nullable=False)
    frame_index = Column(Integer, nullable=True)
    # DOUBLE keeps sub-metre GPS precision; single-precision FLOAT rounds
    # coordinates to ~1 m at typical latitudes.
    latitude = Column(Double, nullable=True)
    longitude = Column(Double, nullable=True)
    location_status = Column(String(24), nullable=False, default="unavailable", index=True)
    severity = Column(String(16), nullable=False, index=True)
    annotated_frame_path = Column(String(500), nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow)

    video = relationship("UploadedVideo", back_populates="detections")
    issue = relationship(
        "Issue",
        back_populates="detection",
        uselist=False,
        cascade="all, delete-orphan",
        single_parent=True,
        passive_deletes=True,
    )

    __table_args__ = (
        Index("ix_detections_video_class", "video_id", "class_name"),
        Index("ix_detections_coordinates", "latitude", "longitude"),
    )
