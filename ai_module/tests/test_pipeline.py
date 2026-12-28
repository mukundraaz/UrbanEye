"""Pipeline unit tests with a deterministic fake detector.

Real YOLO inference is exercised in backend/tests/test_analysis_integration.py
against the trained weights and a real road video.
"""

from dataclasses import replace

import cv2
import numpy as np
import pytest

from ai_module.config import load_ai_config
from ai_module.detector import Detection, ModelNotFoundError, YoloDetector
from ai_module.gps_sync import GpsPoint
from ai_module.pipeline import AIPipeline
from ai_module.tests.backend_helpers import make_synthetic_video


class FakeDetector:
    """Returns one pothole box on every second sampled frame."""

    def __init__(self, class_name="pothole"):
        self.class_name = class_name
        self.calls = 0

    def detect(self, frame):
        self.calls += 1
        height, width = frame.shape[:2]
        if self.calls % 2 == 0:
            return []
        color = "#E4572E"
        return [
            Detection(
                class_id=0,
                class_name=self.class_name,
                display_name=self.class_name.replace("_", " ").title(),
                category="pothole" if self.class_name == "pothole" else "road_damage",
                confidence=0.80,
                x1=20.0,
                y1=20.0,
                x2=80.0,
                y2=80.0,
                color_hex=color,
            )
        ]


@pytest.fixture(scope="module")
def video_path(tmp_path_factory):
    path = tmp_path_factory.mktemp("pipe") / "road.avi"
    make_synthetic_video(path, fps=10.0, seconds=3, width=160, height=120)
    return path


@pytest.fixture(scope="module")
def config():
    return replace(
        load_ai_config(apply_env=False),
        frame_interval=5,
        max_frames=50,
        # Disable temporal merging for these tests so every sampled detection is
        # kept as its own record with its own timestamp.
        track_iou_threshold=1.01,
        track_max_gap_seconds=2.5,
        gps_max_interpolation_gap_seconds=10.0,
        gps_max_snap_seconds=1.0,
    )


def test_pipeline_without_gps_marks_detections_unavailable(config, video_path, tmp_path):
    pipeline = AIPipeline(config=config, detector=FakeDetector())
    records = pipeline.process_video(
        video_path,
        output_dir=tmp_path / "frames",
        public_prefix="frames",
    )
    assert len(records) == 3
    for record in records:
        assert record.class_name == "pothole"
        assert record.location_status == "unavailable"
        assert record.latitude is None and record.longitude is None
        assert record.severity in {"high", "critical"}
        assert record.annotated_frame_path.startswith("frames/")
        annotated = tmp_path / "frames" / record.annotated_frame_path.split("/")[-1]
        assert annotated.is_file()
        image = cv2.imread(str(annotated))
        assert image is not None and image.shape[:2] == (120, 160)
    # 6 sampled frames at 0.5s spacing; the fake detector fires on frames
    # 0, 10 and 20 => timestamps 0.0, 1.0 and 2.0 seconds.
    assert [round(r.frame_timestamp, 1) for r in records] == [0.0, 1.0, 2.0]


def test_pipeline_attaches_distinct_interpolated_gps_per_detection(config, video_path, tmp_path):
    from datetime import datetime, timedelta

    start = datetime(2026, 12, 26, 9, 0, 0)
    points = [
        GpsPoint(start, 12.0000, 77.0000),
        GpsPoint(start + timedelta(seconds=3), 12.0030, 77.0060),
    ]
    pipeline = AIPipeline(config=config, detector=FakeDetector())
    records = pipeline.process_video(
        video_path,
        gps_points=points,
        video_start_utc=start,
        output_dir=tmp_path / "frames2",
        public_prefix="frames",
    )
    assert [r.location_status for r in records] == ["gps_exact", "gps_interpolated", "gps_interpolated"]
    # t=0s matches the first GPS point exactly; 1s and 2s are 1/3 and 2/3 of
    # the way along the 3-second track.
    assert records[0].latitude == pytest.approx(12.0000, abs=1e-6)
    assert records[1].latitude == pytest.approx(12.0010, abs=1e-6)
    assert records[2].latitude == pytest.approx(12.0020, abs=1e-6)
    assert records[0].longitude == pytest.approx(77.0000, abs=1e-6)
    assert records[1].longitude == pytest.approx(77.0020, abs=1e-6)
    # A moving video must never stamp the same starting coordinate on all rows.
    assert len({r.latitude for r in records}) == len(records)


def test_pipeline_leaves_out_of_window_detections_unlocated(config, video_path, tmp_path):
    from datetime import datetime

    points = [
        GpsPoint(datetime(2026, 1, 1, 0, 0, 0), 12.0, 77.0),
        GpsPoint(datetime(2026, 1, 1, 0, 0, 5), 12.01, 77.01),
    ]
    pipeline = AIPipeline(config=config, detector=FakeDetector())
    records = pipeline.process_video(
        video_path,
        gps_points=points,
        video_start_utc=datetime(2026, 12, 26, 0, 0, 0),
        output_dir=tmp_path / "frames3",
        public_prefix="frames",
    )
    assert records and all(r.location_status == "unavailable" for r in records)


def test_missing_weights_raise_clear_error_without_fallback(tmp_path):
    config = replace(load_ai_config(apply_env=False), model_path=tmp_path / "missing.pt")
    with pytest.raises(ModelNotFoundError, match="Trained YOLO weights were not found"):
        YoloDetector(config)


def test_trained_weights_expose_exactly_the_configured_classes():
    config = load_ai_config(apply_env=False)
    detector = YoloDetector(config)
    assert set(detector.supported_classes) == {
        "longitudinal_crack",
        "transverse_crack",
        "alligator_crack",
        "pothole",
    }
    assert detector.unsupported_configured_classes == ()
    # Categories requested in the brief but absent from the weights stay disabled.
    assert {item.key for item in config.unsupported_categories} == {
        "waterlogging",
        "missing_zebra_crossing",
        "road_obstruction",
    }
    assert not any(
        item.key in config.classes for item in config.unsupported_categories
    )


def test_real_model_returns_no_detections_on_blank_frame():
    detector = YoloDetector(load_ai_config(apply_env=False))
    blank = np.full((240, 320, 3), 127, dtype=np.uint8)
    assert detector.detect(blank) == []
