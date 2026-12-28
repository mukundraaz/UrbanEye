"""Shared pytest fixtures for the Urban Eye backend integration tests.

The tests run against a real, dedicated MySQL database (TEST_DATABASE_URL).
SQLite is intentionally never used. Environment is configured in helpers.py
before any backend module is imported so the app engine points at the test schema.
"""

from __future__ import annotations

import shutil

import pytest
from fastapi.testclient import TestClient

from backend.tests.helpers import (  # noqa: F401  (import order matters: sets env first)
    PROJECT_ROOT,
    TEST_UPLOAD_DIR,
    TestingSessionLocal,
    app,
    engine,
    get_db,
    init_db,
    login_headers,
    register_user,
    reset_test_database,
)
from backend.database.connection import Base  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def database_schema():
    """Recreate the schema in the dedicated MySQL test database once."""

    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with engine.connect() as connection:
        assert connection.dialect.name == "mysql"
    init_db()
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture(autouse=True)
def clean_tables():
    """Reset data between tests while keeping the seeded departments."""

    yield
    reset_test_database()


@pytest.fixture(scope="session", autouse=True)
def clean_upload_dir():
    if TEST_UPLOAD_DIR.exists():
        shutil.rmtree(TEST_UPLOAD_DIR)
    TEST_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    yield
    shutil.rmtree(TEST_UPLOAD_DIR, ignore_errors=True)


def _override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@pytest.fixture(scope="session")
def client(database_schema, clean_upload_dir):
    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def db_session():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture()
def auth(client):
    assert register_user(client, email="engineer@urbaneye.example.com").status_code == 201
    return login_headers(client, email="engineer@urbaneye.example.com")


@pytest.fixture()
def other_auth(client):
    assert register_user(
        client, email="viewer@urbaneye.example.com", full_name="Second Viewer"
    ).status_code == 201
    return login_headers(client, email="viewer@urbaneye.example.com")
