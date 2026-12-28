from datetime import datetime, timedelta, timezone

import pytest

from ai_module.gps_sync import (
    LOCATION_EXACT,
    LOCATION_INTERPOLATED,
    LOCATION_UNAVAILABLE,
    GpsParseError,
    GpsPoint,
    GpsTrack,
    parse_gpx_bytes,
    parse_iso_utc,
)

BASE = datetime(2026, 12, 26, 9, 0, 0)


def gpx_xml(points, extra_ns=True):
    body = []
    for stamp, lat, lon in points:
        time_tag = f"<time>{stamp}</time>" if stamp else ""
        body.append(f'<trkpt lat="{lat}" lon="{lon}">{time_tag}</trkpt>')
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<gpx version="1.1" creator="urbaneye-tests" xmlns="http://www.topografix.com/GPX/1/1">
  <trk><name>Test</name><trkseg>{''.join(body)}</trkseg></trk>
</gpx>""".encode("utf-8")


def test_parse_gpx_sorts_and_deduplicates_utc():
    xml = gpx_xml(
        [
            ("2026-12-26T09:00:10Z", 12.9717, 77.5946),
            ("2026-12-26T09:00:00Z", 12.9716, 77.5945),
            ("2026-12-26T09:00:10Z", 12.9719, 77.5949),
        ]
    )
    points = parse_gpx_bytes(xml)
    assert [p.timestamp for p in points] == [BASE, BASE + timedelta(seconds=10)]
    # Duplicate timestamp keeps the last record.
    assert points[1].latitude == pytest.approx(12.9719)


def test_parse_gpx_handles_offset_timezones_as_utc():
    xml = gpx_xml([("2026-12-26T14:30:00+05:30", 12.97, 77.59)])
    point = parse_gpx_bytes(xml)[0]
    assert point.timestamp == BASE


def test_parse_gpx_rejects_points_without_timestamps():
    xml = gpx_xml([(None, 12.97, 77.59)])
    with pytest.raises(GpsParseError, match="timestamped"):
        parse_gpx_bytes(xml)


def test_parse_gpx_rejects_malformed_xml():
    with pytest.raises(GpsParseError):
        parse_gpx_bytes(b"<gpx><trk>")


def test_parse_gpx_rejects_empty_content():
    with pytest.raises(GpsParseError, match="empty"):
        parse_gpx_bytes(b"   ")


def test_parse_gpx_rejects_out_of_range_coordinates():
    xml = gpx_xml([("2026-12-26T09:00:00Z", 95.0, 77.59)])
    with pytest.raises(GpsParseError, match="latitude"):
        parse_gpx_bytes(xml)


def test_exact_timestamp_match():
    points = [
        GpsPoint(BASE, 12.9716, 77.5946),
        GpsPoint(BASE + timedelta(seconds=10), 12.9720, 77.5950),
    ]
    track = GpsTrack(points, video_start_utc=BASE)
    match = track.locate_video_time(0.0)
    assert match.location_status == LOCATION_EXACT
    assert (match.latitude, match.longitude) == (12.9716, 77.5946)


def test_interpolates_between_close_samples():
    points = [
        GpsPoint(BASE, 12.0, 77.0),
        GpsPoint(BASE + timedelta(seconds=10), 12.1, 77.2),
    ]
    track = GpsTrack(points, video_start_utc=BASE, max_interpolation_gap_seconds=10.0)
    match = track.locate_video_time(2.5)
    assert match.location_status == LOCATION_INTERPOLATED
    assert match.latitude == pytest.approx(12.025)
    assert match.longitude == pytest.approx(77.05)


def test_does_not_guess_across_large_gps_gap():
    points = [
        GpsPoint(BASE, 12.0, 77.0),
        GpsPoint(BASE + timedelta(seconds=60), 12.1, 77.2),
    ]
    track = GpsTrack(points, video_start_utc=BASE, max_interpolation_gap_seconds=10.0)
    match = track.locate_video_time(30.0)
    assert match.location_status == LOCATION_UNAVAILABLE
    assert match.latitude is None and match.longitude is None


def test_does_not_extrapolate_before_or_after_track():
    points = [GpsPoint(BASE + timedelta(seconds=10), 12.0, 77.0)]
    track = GpsTrack(points, video_start_utc=BASE, max_snap_seconds=1.0)
    assert track.locate_video_time(0.0).location_status == LOCATION_UNAVAILABLE
    assert track.locate_video_time(20.0).location_status == LOCATION_UNAVAILABLE
    # Within the snap window a single sample is reused.
    snap = track.locate_video_time(9.5)
    assert snap.location_status == LOCATION_EXACT
    assert snap.latitude == 12.0


def test_without_video_start_time_nothing_is_located():
    points = [GpsPoint(BASE, 12.0, 77.0), GpsPoint(BASE + timedelta(seconds=5), 12.1, 77.1)]
    track = GpsTrack(points)
    match = track.locate_video_time(1.0, video_start_utc=None)
    assert match.location_status == LOCATION_UNAVAILABLE


def test_offset_shifts_video_time_into_gps_window():
    points = [
        GpsPoint(BASE + timedelta(seconds=30), 12.0, 77.0),
        GpsPoint(BASE + timedelta(seconds=40), 12.1, 77.2),
    ]
    track = GpsTrack(points, video_start_utc=BASE, time_offset_seconds=30.0)
    match = track.locate_video_time(0.0)
    assert match.location_status == LOCATION_EXACT
    assert match.latitude == 12.0


def test_iso_8601_parsing_normalises_to_naive_utc():
    assert parse_iso_utc("2026-12-26T09:00:00Z") == BASE
    assert parse_iso_utc("2026-12-26T14:30:00+05:30") == BASE
    aware = datetime(2026, 12, 26, 9, 0, tzinfo=timezone.utc)
    assert parse_iso_utc(aware) == BASE


def test_iso_8601_rejects_garbage():
    with pytest.raises(ValueError):
        parse_iso_utc("not-a-timestamp")
