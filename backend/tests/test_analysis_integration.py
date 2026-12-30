"""End-to-end integration test: real YOLO model, real MySQL, real API flow.

Uses a trimmed clip of sample_videos/pothole_video.mp4 so the CPU inference
finishes quickly. Covers: upload -> background analysis -> detections ->
annotated frames -> GPX upload + re-sync -> map -> issues -> reports -> re-analysis.
"""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cv2
import pytest

from backend.services import ai_service
from backend.services.video_service import video_absolute_path
from backend.tests.helpers import PROJECT_ROOT, TestingSessionLocal

SAMPLE_VIDEO = PROJECT_ROOT / "sample_videos" / "pothole_video.mp4"
CLIP_SECONDS = 12
GPX_START = datetime(2026, 12, 26, 9, 0, 0)


@pytest.fixture(scope="module")
def short_pothole_clip(tmp_path_factory) -> Path:
    assert SAMPLE_VIDEO.is_file(), f"Sample video missing: {SAMPLE_VIDEO}"
    output = tmp_path_factory.mktemp("clip") / "pothole_clip.mp4"
    capture = cv2.VideoCapture(str(SAMPLE_VIDEO))
    assert capture.isOpened()
    fps = capture.get(cv2.CAP_PROP_FPS)
    width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
    writer = cv2.VideoWriter(
        str(output), cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height)
    )
    total = int(fps * CLIP_SECONDS)
    written = 0
    for _ in range(total):
        ok, frame = capture.read()
        if not ok:
            break
        writer.write(frame)
        written += 1
    writer.release()
    capture.release()
    assert written >= int(fps * (CLIP_SECONDS - 1)), "Could not trim sample video"
    return output


def gpx_bytes(start: datetime, count: int, step_seconds: int = 1) -> bytes:
    rows = []
    for index in range(count):
        stamp = start + timedelta(seconds=index * step_seconds)
        lat = 12.971600 + index * 0.00010
        lon = 77.594600 + index * 0.00012
        rows.append(
            f'<trkpt lat="{lat:.7f}" lon="{lon:.7f}">'
            f"<time>{stamp.isoformat().replace('+00:00', 'Z')}</time></trkpt>"
        )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<gpx version="1.1" creator="urbaneye-tests" xmlns="http://www.topografix.com/GPX/1/1">'
        f"<trk><name>pothole drive</name><trkseg>{''.join(rows)}</trkseg></trk></gpx>"
    )
    return xml.encode("utf-8")


def upload_clip(client, auth, clip: Path):
    with clip.open("rb") as handle:
        return client.post(
            "/api/videos/upload",
            headers=auth,
            files={"file": ("pothole_clip.mp4", handle, "video/mp4")},
        )


def test_full_detection_gps_map_issue_report_flow(client, auth, short_pothole_clip):
    # 1. Upload the real road clip.
    upload = upload_clip(client, auth, short_pothole_clip)
    assert upload.status_code == 201, upload.text
    video = upload.json()
    video_id = video["id"]
    assert video["processing_status"] == "uploaded"
    assert video["fps"] == pytest.approx(30.0, abs=0.5)
    assert video["width"] == 474 and video["height"] == 854

    # 2. Queue analysis; the job runs in the background and is polled via status.
    queued = client.post(f"/api/analysis/{video_id}", headers=auth)
    assert queued.status_code == 202, queued.text
    assert queued.json()["processing_status"] == "queued"

    status = client.get(f"/api/analysis/{video_id}/status", headers=auth)
    assert status.status_code == 200
    status_body = status.json()
    assert status_body["processing_status"] == "completed", status_body
    assert status_body["error_message"] is None
    assert status_body["processed_frames"] > 10
    detection_count = status_body["detection_count"]
    assert detection_count > 0, "Expected the trained pothole model to find defects in this clip"

    # 3. Results contain every required field and real files.
    results = client.get(f"/api/analysis/{video_id}/results", headers=auth)
    assert results.status_code == 200
    payload = results.json()
    assert payload["detection_count"] == detection_count
    items = payload["items"]
    supported_classes = {"longitudinal_crack", "transverse_crack", "alligator_crack", "pothole"}
    for item in items:
        assert item["class_name"] in supported_classes
        assert 0.25 <= item["confidence"] <= 1.0
        assert item["bbox"]["x2"] > item["bbox"]["x1"]
        assert item["bbox"]["y2"] > item["bbox"]["y1"]
        assert 0.0 <= item["bbox"]["x1"] <= 474 and 0.0 <= item["bbox"]["x2"] <= 474
        assert 0.0 <= item["bbox"]["y1"] <= 854 and 0.0 <= item["bbox"]["y2"] <= 854
        assert 0.0 <= item["frame_timestamp"] <= video["duration"] + 0.5
        assert item["severity"] in {"low", "medium", "high", "critical"}
        # Without GPS upload, nothing is located (no fabricated coordinates).
        assert item["location_status"] == "unavailable"
        assert item["latitude"] is None and item["longitude"] is None
        assert item["gps_timestamp"] is None
        assert item["detection_class"] == item["class_name"]
        assert item["frame_number"] == item["frame_index"]
        assert item["video_timestamp"] == item["frame_timestamp"]
        assert item["annotated_frame_url"].startswith("/uploads/frames/")
        # Server-side mapping check that the stored path matches a real saved file.
        db = TestingSessionLocal()
        try:
            from backend.models.detection import Detection

            detection_row = db.get(Detection, item["id"])
            assert detection_row is not None
            assert detection_row.issue is not None
            assert detection_row.issue.issue_status == "open"
        finally:
            db.close()
        frame_response = client.get(item["annotated_frame_url"])
        assert frame_response.status_code == 200
        assert frame_response.headers["content-type"] == "image/jpeg"
        assert len(frame_response.content) > 1000
        decoded = cv2.imdecode(
            __import__("numpy").frombuffer(frame_response.content, dtype="uint8"),
            cv2.IMREAD_COLOR,
        )
        assert decoded is not None
        assert decoded.shape[0] == 854 and decoded.shape[1] == 474
        assert item["issue"]["id"] is not None
        assert item["issue"]["issue_status"] == "open"
        assert item["issue"]["department_id"] is None

    # Timestamps are ordered and unique annotated files exist per detection.
    timestamps = [item["frame_timestamp"] for item in items]
    assert timestamps == sorted(timestamps)
    assert len({item["annotated_frame_url"] for item in items}) == len(items)

    # 4. Duplicate analysis is prevented while completed.
    duplicate = client.post(f"/api/analysis/{video_id}", headers=auth)
    assert duplicate.status_code == 409

    # 5. No GPX yet -> the map is truthfully empty.
    empty_map = client.get("/api/map/detections", headers=auth)
    assert empty_map.status_code == 200
    assert empty_map.json()["total"] == 0

    # 6. Without GPS, an empty GPS summary is returned.
    no_gps = client.get(f"/api/gps/{video_id}", headers=auth).json()
    assert no_gps["record_count"] == 0 and no_gps["records"] == []

    # 7. Upload a real GPX track aligned to the video start time.
    gpx = gpx_bytes(GPX_START, count=30, step_seconds=1)
    gps_upload = client.post(
        "/api/gps/upload",
        headers=auth,
        data={"video_id": str(video_id), "video_start_utc": "2026-12-26T09:00:00Z"},
        files={"file": ("drive.gpx", gpx, "application/gpx+xml")},
    )
    assert gps_upload.status_code == 201, gps_upload.text
    gps_body = gps_upload.json()
    assert gps_body["records_imported"] == 30
    assert gps_body["synced_detections"] == detection_count
    assert gps_body["located_detections"] == detection_count
    assert gps_body["unlocated_detections"] == 0
    assert gps_body["alignment"] == "absolute"

    # Detections were re-synced with moving, per-timestamp coordinates.
    synced = client.get(f"/api/analysis/{video_id}/results", headers=auth).json()["items"]
    coordinates = [(item["latitude"], item["longitude"]) for item in synced]
    for item, (lat, lon) in zip(synced, coordinates):
        assert item["location_status"] in {"gps_exact", "gps_interpolated"}
        assert 12.9716 <= lat <= 12.9716 + 30 * 0.00010 + 1e-6
        assert 77.5946 <= lon <= 77.5946 + 30 * 0.00012 + 1e-6
        # Each coordinate is inside the GPX window shifted by the frame timestamp.
        expected_steps = item["frame_timestamp"]
        assert abs((lat - 12.9716) / 0.00010 - expected_steps) < 0.05
        assert abs((lon - 77.5946) / 0.00012 - expected_steps) < 0.05
    assert len(set(coordinates)) >= min(2, len(coordinates)), "A moving video must not reuse one stamp"

    # 8. GPS summary reflects the uploaded track and the sync result.
    gps_summary = client.get(f"/api/gps/{video_id}", headers=auth).json()
    assert gps_summary["record_count"] == 30
    assert gps_summary["source_filename"] == "drive.gpx"
    assert gps_summary["alignment"] == "absolute"
    assert gps_summary["video_start_utc"] == "2026-12-26T09:00:00Z"
    assert gps_summary["located_detections"] == detection_count
    assert gps_summary["unlocated_detections"] == 0
    assert len(gps_summary["records"]) == 30

    # 9. Map endpoint returns every located detection with valid coordinates.
    map_response = client.get("/api/map/detections", headers=auth)
    assert map_response.status_code == 200
    map_body = map_response.json()
    assert map_body["total"] == detection_count
    for item in map_body["items"]:
        assert -90 <= item["latitude"] <= 90
        assert -180 <= item["longitude"] <= 180
        assert item["location_status"] in {"gps_exact", "gps_interpolated"}
        # Requested map/detection fields are present with real values.
        assert item["detection_class"] == item["class_name"]
        assert item["frame_number"] == item["frame_index"]
        assert item["video_timestamp"] == item["frame_timestamp"]
        assert item["video_name"] == "pothole_clip.mp4"
        assert item["gps_timestamp"] is not None
        assert item["gps_timestamp"].endswith("Z")

    mapped_detail = client.get(f"/api/map/detections/{map_body['items'][0]['id']}", headers=auth)
    assert mapped_detail.status_code == 200
    assert mapped_detail.json()["id"] == map_body["items"][0]["id"]
    assert mapped_detail.json()["latitude"] == map_body["items"][0]["latitude"]
    assert client.get("/api/map/detections/999999", headers=auth).status_code == 404

    map_stats = client.get("/api/map/statistics", headers=auth).json()
    assert map_stats["total_detections"] == detection_count
    assert map_stats["mapped_detections"] == detection_count
    assert map_stats["located_detections"] == detection_count
    assert map_stats["unlocated_detections"] == 0
    assert map_stats["gps_coverage_percent"] == 100.0
    assert map_stats["videos_with_gps"] == 1
    assert map_stats["total_gps_records"] == 30
    assert sum(map_stats["by_severity"].values()) == detection_count
    assert sum(map_stats["by_class"].values()) == detection_count
    assert sum(map_stats["by_category"].values()) == detection_count
    lats = [item["latitude"] for item in map_body["items"]]
    lons = [item["longitude"] for item in map_body["items"]]
    assert map_stats["bounds"]["min_latitude"] == min(lats)
    assert map_stats["bounds"]["max_latitude"] == max(lats)
    assert map_stats["bounds"]["min_longitude"] == min(lons)
    assert map_stats["bounds"]["max_longitude"] == max(lons)

    gps_status = client.get("/api/gps/status", headers=auth).json()
    assert gps_status["videos_with_gps"] == 1
    assert gps_status["total_gps_records"] == 30
    entry = next(item for item in gps_status["videos"] if item["video_id"] == video_id)
    assert entry["record_count"] == 30
    assert entry["alignment"] == "absolute"
    assert entry["video_start_utc"] == "2026-12-26T09:00:00Z"
    assert entry["located_detections"] == detection_count
    assert entry["unlocated_detections"] == 0

    # Filters: severity, category and class
    severities = {item["severity"] for item in map_body["items"]}
    some_severity = sorted(severities)[0]
    filtered = client.get(f"/api/map/detections?severity={some_severity}", headers=auth).json()
    assert filtered["total"] == sum(1 for item in map_body["items"] if item["severity"] == some_severity)
    assert all(item["severity"] == some_severity for item in filtered["items"])
    category = "pothole" if any(item["category"] == "pothole" for item in map_body["items"]) else "road_damage"
    filtered_cat = client.get(f"/api/map/detections?category={category}", headers=auth).json()
    assert filtered_cat["total"] == sum(1 for item in map_body["items"] if item["category"] == category)
    assert all(item["category"] == category for item in filtered_cat["items"])
    class_name = map_body["items"][0]["class_name"]
    filtered_class = client.get(f"/api/map/detections?class_name={class_name}", headers=auth).json()
    assert filtered_class["total"] == sum(1 for item in map_body["items"] if item["class_name"] == class_name)
    assert filtered_class["total"] >= 1

    # 10. Detections listing + detail endpoint + filters.
    listing = client.get(f"/api/detections?video_id={video_id}&limit=200", headers=auth).json()
    assert listing["total"] == detection_count
    first = listing["items"][0]
    detail = client.get(f"/api/detections/{first['id']}", headers=auth)
    assert detail.status_code == 200
    assert detail.json()["id"] == first["id"]
    assert detail.json()["annotated_frame_url"] == first["annotated_frame_url"]
    assert client.get(f"/api/detections?video_id={video_id}&severity={some_severity}", headers=auth).json()["total"] == filtered["total"]
    assert client.get(f"/api/detections?video_id={video_id}&location_status=unavailable", headers=auth).json()["total"] == 0

    # 11. Dashboard reflects the database truth.
    stats = client.get("/api/dashboard/stats", headers=auth).json()
    assert stats["total_detections"] == detection_count
    assert stats["total_videos"] == 1
    assert stats["completed_videos"] == 1
    assert stats["total_issues"] == detection_count
    assert stats["resolved_issues"] == 0
    assert stats["open_issues"] == detection_count
    assert stats["located_detections"] == detection_count
    assert stats["unlocated_detections"] == 0
    assert stats["gps_coverage_percent"] == 100.0
    assert stats["total_gps_records"] == 30
    assert sum(stats["by_severity"].values()) == detection_count
    assert sum(stats["by_class"].values()) == detection_count
    assert stats["total_potholes"] == stats["by_class"].get("pothole", 0)
    crack_total = sum(
        stats["by_class"].get(name, 0)
        for name in ("longitudinal_crack", "transverse_crack", "alligator_crack")
    )
    assert stats["total_road_damage"] == crack_total
    assert stats["total_potholes"] + stats["total_road_damage"] == detection_count
    assert stats["total_waterlogging"] is None

    # 12. Issue management: auto-created issues, assignment and status updates.
    departments = client.get("/api/departments").json()["items"]
    assert len(departments) >= 1
    public_works = next(d for d in departments if d["department_name"] == "Public Works Department")

    issues_response = client.get("/api/issues?limit=200", headers=auth)
    assert issues_response.status_code == 200
    issues_body = issues_response.json()
    assert issues_body["total"] == detection_count
    issue = issues_body["items"][0]
    issue_id = issue["id"]
    assert issue["issue_status"] == "open"
    assert issue["department_id"] is None
    assert issue["detection"]["id"] == issue["detection_id"]

    assigned = client.put(
        f"/api/issues/{issue_id}/assign",
        headers=auth,
        json={"department_id": public_works["id"]},
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["department_id"] == public_works["id"]
    assert assigned.json()["department_name"] == "Public Works Department"
    assert assigned.json()["issue_status"] == "assigned"

    in_progress = client.put(
        f"/api/issues/{issue_id}/status", headers=auth, json={"issue_status": "in_progress"}
    )
    assert in_progress.status_code == 200
    assert in_progress.json()["issue_status"] == "in_progress"
    assert in_progress.json()["department_id"] == public_works["id"]

    resolved = client.put(
        f"/api/issues/{issue_id}/status", headers=auth, json={"issue_status": "resolved"}
    )
    assert resolved.status_code == 200
    assert resolved.json()["issue_status"] == "resolved"
    assert resolved.json()["updated_at"] >= resolved.json()["created_at"]

    resolved_list = client.get("/api/issues?issue_status=resolved", headers=auth).json()
    assert resolved_list["total"] == 1 and resolved_list["items"][0]["id"] == issue_id
    assert client.get("/api/issues?department_id=999999", headers=auth).json()["total"] == 0

    # Validation and missing-entity errors
    assert client.put(f"/api/issues/{issue_id}/status", headers=auth, json={"issue_status": "closed"}).status_code == 422
    assert client.put(f"/api/issues/{issue_id}/assign", headers=auth, json={"department_id": 999999}).status_code == 404
    assert client.put("/api/issues/999999/status", headers=auth, json={"issue_status": "open"}).status_code == 404

    stats_after = client.get("/api/dashboard/stats", headers=auth).json()
    assert stats_after["resolved_issues"] == 1
    assert stats_after["open_issues"] == detection_count - 1

    # 13. CSV and JSON report exports contain the real rows.
    csv_response = client.get("/api/reports/detections.csv", headers=auth)
    assert csv_response.status_code == 200
    rows = list(csv.DictReader(io.StringIO(csv_response.text)))
    assert len(rows) == detection_count
    row_ids = {int(row["id"]) for row in rows}
    assert first["id"] in row_ids
    for row in rows:
        assert row["class_name"] in supported_classes
        assert row["severity"] in {"low", "medium", "high", "critical"}
        assert row["latitude"] != "" and row["longitude"] != ""
        assert row["location_status"] in {"gps_exact", "gps_interpolated"}
        assert row["annotated_frame_path"].startswith("frames/")
    resolved_row = next(row for row in rows if int(row["id"]) == issue["detection_id"])
    assert resolved_row["issue_status"] == "resolved"
    assert resolved_row["department_name"] == "Public Works Department"

    json_response = client.get("/api/reports/detections.json", headers=auth)
    assert json_response.status_code == 200
    report = json.loads(json_response.text)
    assert report["count"] == detection_count
    assert len(report["detections"]) == detection_count
    assert report["generated_at"].endswith("Z")
    assert report["detections"][0]["class_name"] in supported_classes

    filtered_csv = client.get(f"/api/reports/detections.csv?severity={some_severity}", headers=auth)
    assert len(list(csv.DictReader(io.StringIO(filtered_csv.text)))) == filtered["total"]

    issues_csv = client.get("/api/reports/issues.csv?issue_status=resolved", headers=auth)
    issue_rows = list(csv.DictReader(io.StringIO(issues_csv.text)))
    assert len(issue_rows) == 1
    assert issue_rows[0]["issue_status"] == "resolved"
    assert issue_rows[0]["department_name"] == "Public Works Department"
    issues_json = client.get("/api/reports/issues.json", headers=auth).json()
    assert issues_json["count"] == detection_count

    # 14. A GPX that does not cover the video clears coordinates instead of guessing.
    far_gpx = gpx_bytes(datetime(2030, 1, 1, 0, 0, 0, tzinfo=timezone.utc), count=10)
    far_upload = client.post(
        "/api/gps/upload",
        headers=auth,
        data={"video_id": str(video_id), "video_start_utc": "2026-12-26T09:00:00Z"},
        files={"file": ("far.gpx", far_gpx, "application/gpx+xml")},
    )
    assert far_upload.status_code == 201
    assert far_upload.json()["located_detections"] == 0
    assert far_upload.json()["unlocated_detections"] == detection_count
    assert client.get("/api/map/detections", headers=auth).json()["total"] == 0
    assert client.get(f"/api/map/detections/{first['id']}", headers=auth).status_code == 404
    far_stats = client.get("/api/map/statistics", headers=auth).json()
    assert far_stats["located_detections"] == 0
    assert far_stats["unlocated_detections"] == detection_count
    assert far_stats["bounds"] is None
    after_far = client.get(f"/api/analysis/{video_id}/results", headers=auth).json()["items"]
    assert all(item["latitude"] is None and item["location_status"] == "unavailable" for item in after_far)
    assert all(item["gps_timestamp"] is None for item in after_far)

    # 15. Re-uploading the correct GPX restores the coordinates.
    re_upload = client.post(
        "/api/gps/upload",
        headers=auth,
        data={"video_id": str(video_id), "video_start_utc": "2026-12-26T09:00:00Z"},
        files={"file": ("drive.gpx", gpx, "application/gpx+xml")},
    )
    assert re_upload.status_code == 201
    assert re_upload.json()["located_detections"] == detection_count
    assert client.get("/api/map/detections", headers=auth).json()["total"] == detection_count

    # 16. Forced re-analysis replaces detections and issues without duplicates.
    reanalyze = client.post(f"/api/analysis/{video_id}?force=true", headers=auth)
    assert reanalyze.status_code == 202, reanalyze.text
    after_status = client.get(f"/api/analysis/{video_id}/status", headers=auth).json()
    assert after_status["processing_status"] == "completed", after_status
    after_results = client.get(f"/api/analysis/{video_id}/results", headers=auth).json()
    # Model is deterministic on CPU for the same clip, so the count should match.
    assert after_results["detection_count"] == detection_count
    all_issues = client.get("/api/issues?limit=200", headers=auth).json()
    assert all_issues["total"] == detection_count
    # Re-analysis resets issues to open and re-syncs the already uploaded GPX.
    assert all(item["issue_status"] == "open" for item in all_issues["items"])
    assert all(item["detection"]["issue"]["issue_status"] == "open" for item in all_issues["items"])
    assert all(item["location_status"] in {"gps_exact", "gps_interpolated"} for item in after_results["items"])
    stats_final = client.get("/api/dashboard/stats", headers=auth).json()
    assert stats_final["total_detections"] == detection_count
    assert stats_final["total_issues"] == detection_count


def test_analysis_failure_for_corrupted_stored_file(client, auth, tmp_path):
    """If the stored video becomes unreadable after upload, analysis must fail visibly."""

    sample = tmp_path / "clip.avi"
    from ai_module.tests.backend_helpers import make_synthetic_video

    make_synthetic_video(sample, fps=10.0, seconds=1, width=160, height=120)
    upload = client.post(
        "/api/videos/upload",
        headers=auth,
        files={"file": ("short.avi", sample.read_bytes(), "video/x-msvideo")},
    )
    assert upload.status_code == 201
    video = upload.json()

    # Corrupt the stored file after upload (simulating storage damage).
    db = TestingSessionLocal()
    try:
        from backend.models.video import UploadedVideo

        row = db.get(UploadedVideo, video["id"])
        stored = video_absolute_path(row)
    finally:
        db.close()
    stored.write_bytes(b"corrupted after upload")
    assert stored.is_file()

    queued = client.post(f"/api/analysis/{video['id']}", headers=auth)
    assert queued.status_code == 202
    status = client.get(f"/api/analysis/{video['id']}/status", headers=auth).json()
    assert status["processing_status"] == "failed"
    assert status["error_message"], "Failure must be reported, never silently marked complete"
    assert status["detection_count"] == 0

    # A failed video can be analyzed again.
    retry = client.post(f"/api/analysis/{video['id']}", headers=auth)
    assert retry.status_code == 202
    assert client.get(f"/api/analysis/{video['id']}/status", headers=auth).json()["processing_status"] == "failed"


def test_missing_model_returns_clear_503(client, auth, tmp_path, monkeypatch):
    sample = tmp_path / "clip.avi"
    from ai_module.tests.backend_helpers import make_synthetic_video

    make_synthetic_video(sample, fps=10.0, seconds=1, width=160, height=120)
    upload = client.post(
        "/api/videos/upload",
        headers=auth,
        files={"file": ("short.avi", sample.read_bytes(), "video/x-msvideo")},
    )
    assert upload.status_code == 201
    video_id = upload.json()["id"]

    def broken_detector(*args, **kwargs):
        raise FileNotFoundError(
            "Trained YOLO weights were not found at 'ai_module/models/urbaneye_yolov8.pt'."
        )

    monkeypatch.setattr("backend.api.analysis.get_detector", broken_detector)
    response = client.post(f"/api/analysis/{video_id}", headers=auth)
    assert response.status_code == 503
    assert "Trained YOLO weights were not found" in response.json()["detail"]
    # The video was not left in a "queued" limbo state.
    status = client.get(f"/api/analysis/{video_id}/status", headers=auth).json()
    assert status["processing_status"] == "uploaded"


def test_recover_interrupted_analyses_marks_jobs_failed(client, auth, tmp_path):
    sample = tmp_path / "clip.avi"
    from ai_module.tests.backend_helpers import make_synthetic_video

    make_synthetic_video(sample, fps=10.0, seconds=1, width=160, height=120)
    upload = client.post(
        "/api/videos/upload",
        headers=auth,
        files={"file": ("short.avi", sample.read_bytes(), "video/x-msvideo")},
    )
    assert upload.status_code == 201
    video_id = upload.json()["id"]
    db = TestingSessionLocal()
    try:
        from backend.models.video import UploadedVideo

        row = db.get(UploadedVideo, video_id)
        row.processing_status = "processing"
        db.commit()
    finally:
        db.close()

    # recover_interrupted_analyses uses the application SessionLocal bound to the
    # same test engine (env DATABASE_URL was pointed at TEST_DATABASE_URL).
    recovered = ai_service.recover_interrupted_analyses()
    assert recovered == 1
    status = client.get(f"/api/analysis/{video_id}/status", headers=auth).json()
    assert status["processing_status"] == "failed"
    assert "interrupted" in status["error_message"].lower()


def test_manual_coordinate_upload_validation(client, auth, tmp_path):
    sample = tmp_path / "coord_check.avi"
    from ai_module.tests.backend_helpers import make_synthetic_video

    make_synthetic_video(sample, fps=10.0, seconds=1, width=160, height=120)
    raw = sample.read_bytes()

    # Only latitude without longitude
    res = client.post(
        "/api/videos/upload",
        headers=auth,
        data={"latitude": "23.2599"},
        files={"file": ("coord.avi", raw, "video/x-msvideo")},
    )
    assert res.status_code == 422

    # Out-of-range latitude
    res = client.post(
        "/api/videos/upload",
        headers=auth,
        data={"latitude": "95.0", "longitude": "77.4126"},
        files={"file": ("coord.avi", raw, "video/x-msvideo")},
    )
    assert res.status_code == 422

    # Out-of-range longitude
    res = client.post(
        "/api/videos/upload",
        headers=auth,
        data={"latitude": "23.2599", "longitude": "-185.0"},
        files={"file": ("coord.avi", raw, "video/x-msvideo")},
    )
    assert res.status_code == 422


def test_manual_coordinates_connect_yolo_detections_to_map(client, auth, short_pothole_clip):
    video_path = short_pothole_clip
    lat = 23.2599
    lon = 77.4126

    with video_path.open("rb") as handle:
        upload = client.post(
            "/api/videos/upload",
            headers=auth,
            data={"latitude": str(lat), "longitude": str(lon)},
            files={"file": (video_path.name, handle, "video/mp4")},
        )
    assert upload.status_code == 201, upload.text
    uploaded = upload.json()
    assert uploaded["latitude"] == pytest.approx(lat)
    assert uploaded["longitude"] == pytest.approx(lon)
    video_id = uploaded["id"]

    start = client.post(f"/api/analysis/{video_id}", headers=auth)
    assert start.status_code == 202, start.text

    status_payload = client.get(f"/api/analysis/{video_id}/status", headers=auth).json()
    assert status_payload["processing_status"] == "completed"
    assert status_payload["detection_count"] > 0

    results = client.get(f"/api/analysis/{video_id}/results", headers=auth).json()
    assert len(results["items"]) == status_payload["detection_count"]
    for item in results["items"]:
        assert item["latitude"] == pytest.approx(lat)
        assert item["longitude"] == pytest.approx(lon)
        assert item["location_status"] == "manual"
        assert item["video_name"] == video_path.name
        assert item["frame_number"] is not None
        assert item["video_timestamp"] is not None

    mapped = client.get("/api/map/detections", headers=auth).json()
    assert mapped["total"] == len(results["items"])
    assert len(mapped["items"]) == len(results["items"])
    for item in mapped["items"]:
        assert item["latitude"] == pytest.approx(lat)
        assert item["longitude"] == pytest.approx(lon)
        assert item["location_status"] == "manual"

    # Also verify Detection Details API (/api/detections/{id}) returns video coordinates
    # even if detection-level GPS columns are NULL in the DB.
    first_id = results["items"][0]["id"]
    detail = client.get(f"/api/detections/{first_id}", headers=auth)
    assert detail.status_code == 200
    detail_json = detail.json()
    assert detail_json["latitude"] == pytest.approx(lat)
    assert detail_json["longitude"] == pytest.approx(lon)
    assert detail_json["location_status"] == "manual"

    db = TestingSessionLocal()
    try:
        from backend.models.detection import Detection

        det_row = db.get(Detection, first_id)
        det_row.latitude = None
        det_row.longitude = None
        det_row.location_status = "unavailable"
        db.commit()
    finally:
        db.close()

    fallback_detail = client.get(f"/api/detections/{first_id}", headers=auth)
    assert fallback_detail.status_code == 200
    fb_json = fallback_detail.json()
    assert fb_json["latitude"] == pytest.approx(lat)
    assert fb_json["longitude"] == pytest.approx(lon)
    assert fb_json["location_status"] == "manual"
