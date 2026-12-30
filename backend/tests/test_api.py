"""Integration tests for auth, video validation, GPS endpoints, and error handling.

These tests use the real FastAPI app and the dedicated MySQL test database.
AI inference is exercised separately in test_analysis_integration.py.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from ai_module.tests.backend_helpers import make_synthetic_video
from backend.tests.helpers import TestingSessionLocal, register_user


def make_gpx(points):
    rows = "".join(
        f'<trkpt lat="{lat}" lon="{lon}"><time>{stamp}</time></trkpt>'
        for stamp, lat, lon in points
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<gpx version="1.1" creator="urbaneye-tests" xmlns="http://www.topografix.com/GPX/1/1">'
        f"<trk><trkseg>{rows}</trkseg></trk></gpx>"
    ).encode("utf-8")


def upload_video(client, headers, filename="road.avi", content: bytes | None = None, tmp_path=None):
    if content is None:
        path = tmp_path / filename
        make_synthetic_video(path, fps=10.0, seconds=2, width=160, height=120)
        content = path.read_bytes()
    return client.post(
        "/api/videos/upload",
        headers=headers,
        files={"file": (filename, content, "application/octet-stream")},
    )


# --------------------------------------------------------------------------- auth


def test_register_login_and_me(client):
    response = register_user(client, email="Alice@Example.com", full_name="  Alice   Engineer ")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["email"] == "alice@example.com"
    assert body["full_name"] == "Alice Engineer"
    assert body["role"] == "user"
    assert "password" not in body and "password_hash" not in body

    login = client.post(
        "/api/auth/login", json={"email": "alice@example.com", "password": "StrongPass123!"}
    )
    assert login.status_code == 200
    payload = login.json()
    assert payload["token_type"] == "bearer"
    assert payload["user"]["email"] == "alice@example.com"

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {payload['access_token']}"})
    assert me.status_code == 200
    assert me.json()["email"] == "alice@example.com"


def test_password_is_hashed_in_database(client):
    register_user(client, email="hashcheck@example.com", password="VerySecret99!")
    db = TestingSessionLocal()
    try:
        row = db.execute(
            text("SELECT password_hash FROM users WHERE email = :email"),
            {"email": "hashcheck@example.com"},
        ).first()
    finally:
        db.close()
    assert row is not None
    assert row[0] != "VerySecret99!"
    assert row[0].startswith("$2")


def test_duplicate_registration_is_rejected(client):
    assert register_user(client, email="dup@example.com").status_code == 201
    second = register_user(client, email="dup@example.com")
    assert second.status_code == 409


def test_invalid_registration_payloads_are_rejected(client):
    bad_email = client.post(
        "/api/auth/register",
        json={"full_name": "Bad Email", "email": "not-an-email", "password": "StrongPass123!"},
    )
    assert bad_email.status_code == 422
    short_password = client.post(
        "/api/auth/register",
        json={"full_name": "Short Pass", "email": "short@example.com", "password": "short"},
    )
    assert short_password.status_code == 422


def test_login_with_wrong_password_is_rejected(client):
    register_user(client, email="wrongpass@example.com")
    response = client.post(
        "/api/auth/login", json={"email": "wrongpass@example.com", "password": "NopeNope123!"}
    )
    assert response.status_code == 401


def test_protected_endpoints_require_a_valid_token(client):
    assert client.get("/api/dashboard/stats").status_code == 401
    assert client.get("/api/videos").status_code == 401
    bad = client.get("/api/videos", headers={"Authorization": "Bearer not.a.token"})
    assert bad.status_code == 401


# --------------------------------------------------------------------------- videos


def test_video_upload_validation_and_listing(client, auth, tmp_path):
    # Unsupported extension
    bad_ext = upload_video(client, auth, filename="notes.txt", content=b"hello", tmp_path=tmp_path)
    assert bad_ext.status_code == 400
    assert "Unsupported video format" in bad_ext.json()["detail"]

    # Corrupt video with an allowed extension
    corrupt = upload_video(
        client, auth, filename="corrupt.mp4", content=b"not a real mp4 file", tmp_path=tmp_path
    )
    assert corrupt.status_code == 400
    assert "Invalid or corrupted video" in corrupt.json()["detail"]

    # Empty video
    empty = upload_video(client, auth, filename="empty.mp4", content=b"", tmp_path=tmp_path)
    assert empty.status_code == 400

    # Valid small synthetic video
    good = upload_video(client, auth, filename="My Road Clip.avi", tmp_path=tmp_path)
    assert good.status_code == 201, good.text
    video = good.json()
    assert video["original_filename"] == "My Road Clip.avi"
    assert video["processing_status"] == "uploaded"
    assert video["fps"] > 0
    assert video["duration"] > 0
    assert video["width"] == 160 and video["height"] == 120
    assert video["detection_count"] == 0 and video["gps_record_count"] == 0

    listing = client.get("/api/videos", headers=auth)
    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    assert listing.json()["items"][0]["id"] == video["id"]

    detail = client.get(f"/api/videos/{video['id']}", headers=auth)
    assert detail.status_code == 200
    assert detail.json()["original_filename"] == "My Road Clip.avi"

    assert client.get("/api/videos/999999", headers=auth).status_code == 404


def test_analysis_rejects_missing_video_and_unknown_status(client, auth):
    numbered = client.post("/api/analysis/999999", headers=auth)
    assert numbered.status_code == 404
    assert client.get("/api/analysis/999999/status", headers=auth).status_code == 404
    assert client.get("/api/analysis/999999/results", headers=auth).status_code == 404


# --------------------------------------------------------------------------- gps


def test_gps_upload_parse_errors_and_success(client, auth, tmp_path):
    video = upload_video(client, auth, filename="gps.avi", tmp_path=tmp_path).json()
    video_id = video["id"]
    start = datetime(2026, 12, 26, 9, 0, 0, tzinfo=timezone.utc)
    points = [
        ((start + timedelta(seconds=offset)).isoformat().replace("+00:00", "Z"), 12.97 + offset * 0.0001, 77.59 + offset * 0.0001)
        for offset in range(0, 12, 2)
    ]
    good_gpx = make_gpx(points)

    # Wrong extension
    bad_ext = client.post(
        "/api/gps/upload",
        headers=auth,
        data={"video_id": str(video_id)},
        files={"file": ("track.txt", good_gpx, "text/plain")},
    )
    assert bad_ext.status_code == 400

    # Unparseable XML
    bad_xml = client.post(
        "/api/gps/upload",
        headers=auth,
        data={"video_id": str(video_id)},
        files={"file": ("track.gpx", b"<gpx><broken", "application/gpx+xml")},
    )
    assert bad_xml.status_code == 400

    # GPX without timestamps
    no_time = make_gpx([("", 12.97, 77.59)]).replace(b"<time></time>", b"")
    missing_time = client.post(
        "/api/gps/upload",
        headers=auth,
        data={"video_id": str(video_id)},
        files={"file": ("track.gpx", no_time, "application/gpx+xml")},
    )
    assert missing_time.status_code == 400

    # Invalid start time
    bad_start = client.post(
        "/api/gps/upload",
        headers=auth,
        data={"video_id": str(video_id), "video_start_utc": "yesterday"},
        files={"file": ("track.gpx", good_gpx, "application/gpx+xml")},
    )
    assert bad_start.status_code == 400

    # Missing video
    missing_video = client.post(
        "/api/gps/upload",
        headers=auth,
        data={"video_id": "999999"},
        files={"file": ("track.gpx", good_gpx, "application/gpx+xml")},
    )
    assert missing_video.status_code == 404

    # Success with explicit video start time
    ok = client.post(
        "/api/gps/upload",
        headers=auth,
        data={"video_id": str(video_id), "video_start_utc": "2026-12-26T09:00:00Z"},
        files={"file": ("track.gpx", good_gpx, "application/gpx+xml")},
    )
    assert ok.status_code == 201, ok.text
    body = ok.json()
    assert body["records_imported"] == 6
    assert body["alignment"] == "absolute"
    assert body["video_start_utc"] == "2026-12-26T09:00:00Z"
    assert body["synced_detections"] == 0

    fetched = client.get(f"/api/gps/{video_id}", headers=auth)
    assert fetched.status_code == 200
    summary = fetched.json()
    assert summary["record_count"] == 6
    assert summary["start_timestamp"] == "2026-12-26T09:00:00Z"
    assert summary["end_timestamp"] == "2026-12-26T09:00:10Z"
    assert len(summary["records"]) == 6
    assert summary["records"][0]["latitude"] == 12.97

    # Re-upload replaces the previous rows instead of duplicating them
    default_align = client.post(
        "/api/gps/upload",
        headers=auth,
        data={"video_id": str(video_id)},
        files={"file": ("track.gpx", good_gpx, "application/gpx+xml")},
    )
    assert default_align.status_code == 201
    assert default_align.json()["alignment"] == "first_point"
    again = client.get(f"/api/gps/{video_id}", headers=auth).json()
    assert again["record_count"] == 6
    db = TestingSessionLocal()
    try:
        count = db.execute(text("SELECT COUNT(*) FROM gps_records WHERE video_id = :vid"), {"vid": video_id}).scalar()
    finally:
        db.close()
    assert count == 6

    # No GPS uploaded for a different video gives a truthful empty summary
    other = upload_video(client, auth, filename="nogps.avi", tmp_path=tmp_path).json()
    empty = client.get(f"/api/gps/{other['id']}", headers=auth)
    assert empty.status_code == 200
    assert empty.json()["record_count"] == 0
    assert empty.json()["records"] == []
    assert client.get("/api/gps/999999", headers=auth).status_code == 404

    # Global GPS status reports which videos have tracks and location counts.
    status = client.get("/api/gps/status", headers=auth)
    assert status.status_code == 200
    status_body = status.json()
    assert status_body["videos_total"] == 2
    assert status_body["videos_with_gps"] == 1
    assert status_body["videos_without_gps"] == 1
    assert status_body["total_gps_records"] == 6
    by_video = {entry["video_id"]: entry for entry in status_body["videos"]}
    assert by_video[video_id]["has_gps"] is True
    assert by_video[video_id]["record_count"] == 6
    assert by_video[video_id]["alignment"] == "first_point"
    assert by_video[video_id]["video_id"] == video_id
    assert by_video[other["id"]]["has_gps"] is False
    assert by_video[other["id"]]["record_count"] == 0
    single_status = client.get(f"/api/gps/status?video_id={video_id}", headers=auth)
    assert single_status.status_code == 200
    assert single_status.json()["video_id"] == video_id
    assert len(single_status.json()["videos"]) == 1
    assert client.get("/api/gps/status?video_id=999999", headers=auth).status_code == 404
    assert client.get("/api/gps/status").status_code == 401


def test_duplicate_gps_timestamps_are_collapsed(client, auth, tmp_path):
    video = upload_video(client, auth, filename="dupgps.avi", tmp_path=tmp_path).json()
    gpx = make_gpx(
        [
            ("2026-12-26T09:00:00Z", 12.97, 77.59),
            ("2026-12-26T09:00:00Z", 12.975, 77.595),
            ("2026-12-26T09:00:01Z", 12.98, 77.60),
        ]
    )
    ok = client.post(
        "/api/gps/upload",
        headers=auth,
        data={"video_id": str(video["id"]), "video_start_utc": "2026-12-26T09:00:00Z"},
        files={"file": ("track.gpx", gpx, "application/gpx+xml")},
    )
    assert ok.status_code == 201
    assert ok.json()["records_imported"] == 2
    summary = client.get(f"/api/gps/{video['id']}", headers=auth).json()
    assert summary["records"][0]["latitude"] == 12.975


# --------------------------------------------------------------------------- empty states


def test_empty_dashboard_map_detections_issues_and_reports(client, auth):
    stats = client.get("/api/dashboard/stats", headers=auth)
    assert stats.status_code == 200
    body = stats.json()
    assert body["total_detections"] == 0
    assert body["total_videos"] == 0
    assert body["total_issues"] == 0
    assert body["total_potholes"] == 0
    assert body["by_severity"] == {"low": 0, "medium": 0, "high": 0, "critical": 0}
    # Unsupported categories are null, not a fake zero.
    assert body["total_waterlogging"] is None
    assert body["total_missing_zebra_crossings"] is None
    assert body["total_road_obstructions"] is None
    assert body["unavailable_dashboard_fields"] == [
        "total_missing_zebra_crossings",
        "total_road_obstructions",
        "total_waterlogging",
    ]
    assert body["model_supported_categories"] == ["pothole", "road_damage"]

    map_response = client.get("/api/map/detections", headers=auth)
    assert map_response.status_code == 200
    assert map_response.json()["items"] == []
    assert map_response.json()["total"] == 0
    assert client.get("/api/map/detections/1", headers=auth).status_code == 404
    assert client.get("/api/map/detections/1").status_code == 401

    map_stats = client.get("/api/map/statistics", headers=auth)
    assert map_stats.status_code == 200
    map_stats_body = map_stats.json()
    assert map_stats_body["total_detections"] == 0
    assert map_stats_body["located_detections"] == 0
    assert map_stats_body["unlocated_detections"] == 0
    assert map_stats_body["mapped_detections"] == 0
    assert map_stats_body["bounds"] is None
    assert map_stats_body["by_class"] == {}
    assert map_stats_body["by_category"] == {"pothole": 0, "road_damage": 0}
    assert map_stats_body["by_severity"] == {"low": 0, "medium": 0, "high": 0, "critical": 0}
    assert client.get("/api/map/statistics").status_code == 401

    gps_status = client.get("/api/gps/status", headers=auth)
    assert gps_status.status_code == 200
    assert gps_status.json()["videos_total"] == 0
    assert gps_status.json()["videos_with_gps"] == 0
    assert gps_status.json()["videos"] == []

    detections = client.get("/api/detections", headers=auth)
    assert detections.status_code == 200 and detections.json()["total"] == 0
    assert client.get("/api/detections/1", headers=auth).status_code == 404

    issues = client.get("/api/issues", headers=auth)
    assert issues.status_code == 200 and issues.json()["total"] == 0
    assert client.get("/api/issues/1", headers=auth).status_code == 404
    assert client.put("/api/issues/1/status", headers=auth, json={"issue_status": "resolved"}).status_code == 404

    for path in (
        "/api/reports/detections.csv",
        "/api/reports/detections.json",
        "/api/reports/issues.csv",
        "/api/reports/issues.json",
    ):
        response = client.get(path, headers=auth)
        assert response.status_code == 200, (path, response.text)

    csv_response = client.get("/api/reports/detections.csv", headers=auth)
    assert "text/csv" in csv_response.headers["content-type"]
    assert "attachment" in csv_response.headers["content-disposition"]
    header = csv_response.text.splitlines()[0]
    assert header.startswith("id,detection_code,video_id")
    json_response = client.get("/api/reports/detections.json", headers=auth)
    payload = json_response.json()
    assert payload["count"] == 0 and payload["detections"] == []


def test_health_and_model_info(client):
    health = client.get("/api/health")
    assert health.status_code == 200
    body = health.json()
    assert body["database"]["connected"] is True
    assert body["model"]["ready"] is True
    assert set(body["model"]["supported_classes"]) == {
        "longitudinal_crack",
        "transverse_crack",
        "alligator_crack",
        "pothole",
    }

    info = client.get("/api/model/info")
    assert info.status_code == 200
    payload = info.json()
    assert payload["ready"] is True
    assert payload["severity_module"]["type"] == "rule_based"
    assert {item["key"] for item in payload["unsupported_categories"]} == {
        "waterlogging",
        "missing_zebra_crossing",
        "road_obstruction",
    }
    assert sorted(c["name"] for c in payload["supported_classes"]) == [
        "alligator_crack",
        "longitudinal_crack",
        "pothole",
        "transverse_crack",
    ]


def test_invalid_filter_values_are_rejected(client, auth):
    assert client.get("/api/detections?severity=extreme", headers=auth).status_code == 422
    assert client.get("/api/detections?location_status=maybe", headers=auth).status_code == 422
    assert client.get("/api/detections?issue_status=closed", headers=auth).status_code == 422
    assert client.get("/api/map/detections?severity=extreme", headers=auth).status_code == 422
    assert client.get("/api/map/detections?category=waterlogging", headers=auth).status_code == 422
    assert client.get("/api/issues?issue_status=closed", headers=auth).status_code == 422
    assert client.get("/api/reports/detections.csv?severity=extreme", headers=auth).status_code == 422


def test_departments_are_seeded_and_can_be_added(client):
    listing = client.get("/api/departments")
    assert listing.status_code == 200
    names = {item["department_name"] for item in listing.json()["items"]}
    assert "Public Works Department" in names
    assert "Road Maintenance Authority" in names
    created = client.post("/api/departments", json={"department_name": "Bridge & Structures Cell"})
    assert created.status_code == 201
    assert created.json()["department_name"] == "Bridge & Structures Cell"
    assert client.post("/api/departments", json={"department_name": "Bridge & Structures Cell"}).status_code == 409
