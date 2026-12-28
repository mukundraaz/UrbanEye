from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

IssueStatus = Literal["open", "assigned", "in_progress", "resolved"]


class IssueStatusUpdate(BaseModel):
    issue_status: IssueStatus

    @field_validator("issue_status", mode="before")
    @classmethod
    def normalize(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) else value


class IssueAssignRequest(BaseModel):
    department_id: int = Field(gt=0)
