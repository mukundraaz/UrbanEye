from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.database.connection import get_db
from backend.models.department import Department
from backend.services.serializers import serialize_department

router = APIRouter()


@router.get("")
def list_departments(db: Session = Depends(get_db)):
    """Public reference list of municipal departments (no sensitive data)."""

    departments = db.query(Department).order_by(Department.department_name.asc()).all()
    return {"items": [serialize_department(item) for item in departments], "total": len(departments)}


@router.post("", status_code=status.HTTP_201_CREATED)
def create_department(payload: dict, db: Session = Depends(get_db)):
    name = str(payload.get("department_name", "")).strip()
    if len(name) < 2 or len(name) > 160:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="department_name must be between 2 and 160 characters.",
        )
    existing = db.query(Department).filter(Department.department_name == name).first()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A department with that name already exists.",
        )
    department = Department(department_name=name)
    db.add(department)
    db.commit()
    db.refresh(department)
    return serialize_department(department)
