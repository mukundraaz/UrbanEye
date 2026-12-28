from __future__ import annotations

from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.orm import relationship

from backend.database.connection import Base, utcnow


class Issue(Base):
    __tablename__ = "issues"

    id = Column(Integer, primary_key=True, autoincrement=True)
    detection_id = Column(
        Integer,
        ForeignKey("detections.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    issue_status = Column(String(24), nullable=False, default="open", index=True)
    department_id = Column(
        Integer, ForeignKey("departments.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_at = Column(DateTime, nullable=False, default=utcnow)
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    detection = relationship("Detection", back_populates="issue")
    department = relationship("Department", back_populates="issues")

    __table_args__ = (Index("ix_issues_status_department", "issue_status", "department_id"),)
