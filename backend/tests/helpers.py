"""Test helpers and test-environment bootstrap (MySQL only, no SQLite)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv(PROJECT_ROOT / ".env")

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
if not TEST_DATABASE_URL:
    raise RuntimeError(
        "TEST_DATABASE_URL must be set to a dedicated MySQL database before running the tests."
    )
if not TEST_DATABASE_URL.startswith(("mysql+pymysql://", "mysql://")):
    raise RuntimeError("TEST_DATABASE_URL must be a MySQL URL; SQLite is not supported.")

# Point the application at the test schema and an isolated upload directory.
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
TEST_UPLOAD_DIR = PROJECT_ROOT / ".test-uploads"
os.environ["UPLOAD_DIR"] = str(TEST_UPLOAD_DIR)
os.environ.setdefault("YOLO_CONFIG_DIR", str(PROJECT_ROOT / "ai_module" / ".ultralytics"))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from backend.database.connection import Base, engine, get_db, init_db  # noqa: E402
from backend.main import app  # noqa: E402

TestingSessionLocal = sessionmaker(
    bind=engine, autocommit=False, autoflush=False, expire_on_commit=False
)


def reset_test_database() -> None:
    """Delete rows between tests and restore the seeded reference departments."""

    from backend.database.connection import DEFAULT_DEPARTMENTS

    with engine.begin() as connection:
        connection.execute(text("SET FOREIGN_KEY_CHECKS=0"))
        for table in (
            "issues",
            "detections",
            "gps_records",
            "uploaded_videos",
            "departments",
            "users",
        ):
            connection.execute(text(f"DELETE FROM {table}"))
        connection.execute(text("ALTER TABLE departments AUTO_INCREMENT = 1"))
        for name in DEFAULT_DEPARTMENTS:
            connection.execute(
                text("INSERT INTO departments (department_name) VALUES (:name)"),
                {"name": name},
            )
        connection.execute(text("SET FOREIGN_KEY_CHECKS=1"))


def register_user(
    client: TestClient,
    *,
    email: str,
    password: str = "StrongPass123!",
    full_name: str = "Test Engineer",
):
    return client.post(
        "/api/auth/register",
        json={"full_name": full_name, "email": email, "password": password},
    )


def login_headers(
    client: TestClient, *, email: str, password: str = "StrongPass123!"
) -> dict[str, str]:
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
