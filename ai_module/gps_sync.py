"""GPX parsing and timestamp-to-coordinate synchronisation for Urban Eye.

A video has only relative frame timestamps (seconds from the start). To attach
real coordinates we need an absolute mapping supplied by the user:

    video_start_utc + frame_timestamp + time_offset_seconds = GPS target time

GPX samples are then matched to that target time:

* exact timestamp match (or within ``max_snap_seconds`` of a sample) -> gps_exact
* between two samples no more than ``max_interpolation_gap_seconds`` apart
  -> linearly interpolated -> gps_interpolated
* anything else -> unavailable (no coordinates, never a guess)

No random coordinates and no extrapolation are ever produced.
"""

from __future__ import annotations

import math
from bisect import bisect_left
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable, Sequence

try:  # gpxpy is a declared dependency; keep import errors readable.
    import gpxpy
except Exception as exc:  # pragma: no cover - import guard
    gpxpy = None  # type: ignore[assignment]
    _GPX_IMPORT_ERROR = exc
else:
    _GPX_IMPORT_ERROR = None


LOCATION_EXACT = "gps_exact"
LOCATION_INTERPOLATED = "gps_interpolated"
LOCATION_MANUAL = "manual"
LOCATION_UNAVAILABLE = "unavailable"
VALID_LOCATION_STATUSES = {LOCATION_EXACT, LOCATION_INTERPOLATED, LOCATION_MANUAL, LOCATION_UNAVAILABLE}


class GpsParseError(ValueError):
    """Raised when a GPX file cannot be parsed or contains invalid coords."""


@dataclass(frozen=True)
class GpsPoint:
    timestamp: datetime  # naive UTC
    latitude: float
    longitude: float


@dataclass(frozen=True)
class GpsMatch:
    latitude: float | None
    longitude: float | None
    location_status: str

    @property
    def located(self) -> bool:
        return self.latitude is not None and self.longitude is not None


def ensure_utc_naive(value: datetime) -> datetime:
    """Normalise a datetime to naive UTC (MySQL DATETIME has no timezone)."""

    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def parse_iso_utc(value: str | datetime) -> datetime:
    """Parse an ISO-8601 string (or datetime) into naive UTC.

    Strings without an offset are interpreted as UTC. A trailing ``Z`` is
    accepted in addition to explicit offsets such as ``+05:30``.
    """

    if isinstance(value, datetime):
        return ensure_utc_naive(value)
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Video start time must be a non-empty ISO-8601 timestamp.")
    raw = value.strip()
    if raw.endswith(("Z", "z")):
        raw = raw[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError(
            "Invalid video start time. Use ISO-8601, for example 2026-12-26T09:30:00Z."
        ) from exc
    return ensure_utc_naive(parsed)


def format_utc(value: datetime | None) -> str | None:
    if value is None:
        return None
    return ensure_utc_naive(value).replace(microsecond=0).isoformat() + "Z"


def _validate_coordinate(latitude: float, longitude: float, index: int) -> None:
    if not (isinstance(latitude, (int, float)) and isinstance(longitude, (int, float))):
        raise GpsParseError(f"GPX point {index} has non-numeric coordinates.")
    if not (math.isfinite(latitude) and math.isfinite(longitude)):
        raise GpsParseError(f"GPX point {index} has non-finite coordinates.")
    if not -90.0 <= latitude <= 90.0:
        raise GpsParseError(f"GPX point {index} has invalid latitude {latitude}.")
    if not -180.0 <= longitude <= 180.0:
        raise GpsParseError(f"GPX point {index} has invalid longitude {longitude}.")


def _normalise_points(points: Iterable[GpsPoint]) -> list[GpsPoint]:
    """Validate, sort and de-duplicate GPS points by timestamp."""

    by_time: dict[datetime, GpsPoint] = {}
    for index, point in enumerate(points, start=1):
        _validate_coordinate(point.latitude, point.longitude, index)
        timestamp = ensure_utc_naive(point.timestamp)
        by_time[timestamp] = GpsPoint(
            timestamp=timestamp,
            latitude=float(point.latitude),
            longitude=float(point.longitude),
        )
    ordered = [by_time[key] for key in sorted(by_time)]
    if not ordered:
        raise GpsParseError("No GPS points with timestamps were found.")
    return ordered


def parse_gpx_bytes(content: bytes) -> list[GpsPoint]:
    """Parse GPX bytes into time-ordered, validated GPS points (UTC)."""

    if _GPX_IMPORT_ERROR is not None:
        raise GpsParseError(f"GPX support is unavailable: {_GPX_IMPORT_ERROR}")
    if not content or not content.strip():
        raise GpsParseError("The uploaded GPX file is empty.")
    try:
        xml = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise GpsParseError("The GPX file must be UTF-8 encoded XML.") from exc
    try:
        gpx = gpxpy.parse(xml)
    except Exception as exc:
        raise GpsParseError(f"Could not parse GPX XML: {exc}") from exc

    sampled: list[GpsPoint] = []
    missing_timestamps = 0
    for track in gpx.tracks:
        for segment in track.segments:
            for point in segment.points:
                if point.time is None:
                    missing_timestamps += 1
                    continue
                sampled.append(
                    GpsPoint(
                        timestamp=ensure_utc_naive(point.time),
                        latitude=float(point.latitude),
                        longitude=float(point.longitude),
                    )
                )
    if not sampled:
        for route in gpx.routes:
            for point in route.points:
                if point.time is None:
                    missing_timestamps += 1
                    continue
                sampled.append(
                    GpsPoint(
                        timestamp=ensure_utc_naive(point.time),
                        latitude=float(point.latitude),
                        longitude=float(point.longitude),
                    )
                )
    if not sampled:
        # Some handheld exports only contain timestamped waypoints.
        for point in gpx.waypoints:
            if point.time is None:
                missing_timestamps += 1
                continue
            sampled.append(
                GpsPoint(
                    timestamp=ensure_utc_naive(point.time),
                    latitude=float(point.latitude),
                    longitude=float(point.longitude),
                )
            )

    if not sampled:
        detail = " Points without timestamps were ignored." if missing_timestamps else ""
        raise GpsParseError(
            "The GPX file does not contain any timestamped track, route or waypoint coordinates."
            + detail
        )
    return _normalise_points(sampled)


def _unavailable() -> GpsMatch:
    return GpsMatch(latitude=None, longitude=None, location_status=LOCATION_UNAVAILABLE)


class GpsTrack:
    """Indexed GPS samples with deterministic interpolation rules."""

    def __init__(
        self,
        points: Sequence[GpsPoint],
        *,
        max_interpolation_gap_seconds: float = 10.0,
        max_snap_seconds: float = 1.0,
        video_start_utc: datetime | None = None,
        time_offset_seconds: float = 0.0,
    ) -> None:
        if max_interpolation_gap_seconds < 0 or max_snap_seconds < 0:
            raise ValueError("GPS gap and snap thresholds must be non-negative.")
        self.points = _normalise_points(points)
        self._times = [p.timestamp for p in self.points]
        self.max_interpolation_gap_seconds = float(max_interpolation_gap_seconds)
        self.max_snap_seconds = float(max_snap_seconds)
        self.video_start_utc = ensure_utc_naive(video_start_utc) if video_start_utc else None
        self.time_offset_seconds = float(time_offset_seconds)

    @classmethod
    def from_records(
        cls,
        records: Iterable[object],
        **kwargs: object,
    ) -> "GpsTrack":
        """Build a track from ORM objects or objects exposing timestamp/lat/lon."""

        points = []
        for record in records:
            timestamp = getattr(record, "timestamp", None)
            latitude = getattr(record, "latitude", None)
            longitude = getattr(record, "longitude", None)
            if timestamp is None or latitude is None or longitude is None:
                continue
            points.append(GpsPoint(ensure_utc_naive(timestamp), float(latitude), float(longitude)))
        return cls(points, **kwargs)  # type: ignore[arg-type]

    def locate_utc(self, target_utc: datetime) -> GpsMatch:
        target = ensure_utc_naive(target_utc)
        first, last = self.points[0], self.points[-1]

        if target < first.timestamp:
            if (first.timestamp - target).total_seconds() <= self.max_snap_seconds:
                return GpsMatch(first.latitude, first.longitude, LOCATION_EXACT)
            return _unavailable()
        if target > last.timestamp:
            if (target - last.timestamp).total_seconds() <= self.max_snap_seconds:
                return GpsMatch(last.latitude, last.longitude, LOCATION_EXACT)
            return _unavailable()

        right = bisect_left(self._times, target)
        if right < len(self._times) and self._times[right] == target:
            point = self.points[right]
            return GpsMatch(point.latitude, point.longitude, LOCATION_EXACT)

        # target is strictly between left (right - 1) and right.
        left = right - 1
        p1, p2 = self.points[left], self.points[right]
        gap = (p2.timestamp - p1.timestamp).total_seconds()
        d1 = (target - p1.timestamp).total_seconds()
        d2 = (p2.timestamp - target).total_seconds()

        if gap > self.max_interpolation_gap_seconds:
            # Do not bridge a long GPS dropout. Only a close single sample may
            # be used as a snapped match.
            if d1 <= self.max_snap_seconds and d1 <= d2:
                return GpsMatch(p1.latitude, p1.longitude, LOCATION_EXACT)
            if d2 <= self.max_snap_seconds:
                return GpsMatch(p2.latitude, p2.longitude, LOCATION_EXACT)
            return _unavailable()

        ratio = d1 / gap if gap > 0 else 0.0
        latitude = p1.latitude + ratio * (p2.latitude - p1.latitude)
        longitude = p1.longitude + ratio * (p2.longitude - p1.longitude)
        return GpsMatch(
            latitude=round(latitude, 7),
            longitude=round(longitude, 7),
            location_status=LOCATION_INTERPOLATED,
        )

    def locate_video_time(
        self,
        video_timestamp_seconds: float,
        *,
        video_start_utc: datetime | None = None,
        time_offset_seconds: float | None = None,
    ) -> GpsMatch:
        start = ensure_utc_naive(video_start_utc) if video_start_utc else self.video_start_utc
        if start is None:
            return _unavailable()
        offset = self.time_offset_seconds if time_offset_seconds is None else float(time_offset_seconds)
        target = start + timedelta(seconds=float(video_timestamp_seconds) + offset)
        return self.locate_utc(target)


def match_detection_timestamp(
    video_timestamp_seconds: float,
    *,
    gps_points: Sequence[GpsPoint],
    video_start_utc: datetime | None,
    time_offset_seconds: float = 0.0,
    max_interpolation_gap_seconds: float = 10.0,
    max_snap_seconds: float = 1.0,
) -> GpsMatch:
    """Convenience function used by unit tests and small scripts."""

    if not gps_points or video_start_utc is None:
        return _unavailable()
    track = GpsTrack(
        gps_points,
        max_interpolation_gap_seconds=max_interpolation_gap_seconds,
        max_snap_seconds=max_snap_seconds,
        video_start_utc=video_start_utc,
        time_offset_seconds=time_offset_seconds,
    )
    return track.locate_video_time(video_timestamp_seconds)
