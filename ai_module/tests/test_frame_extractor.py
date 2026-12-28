import cv2
import numpy as np
import pytest

from ai_module.frame_extractor import (
    FrameExtractor,
    VideoOpenError,
    preprocess_frame,
    probe_video,
)


@pytest.fixture(scope="module")
def synthetic_video(tmp_path_factory):
    path = tmp_path_factory.mktemp("video") / "sample.avi"
    fps = 10.0
    width, height = 160, 120
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), fps, (width, height))
    for index in range(50):  # 5 seconds of video
        frame = np.full((height, width, 3), index * 4 % 255, dtype=np.uint8)
        cv2.rectangle(frame, (10 + index, 20), (40 + index, 60), (0, 0, 255), -1)
        writer.write(frame)
    writer.release()
    assert path.is_file() and path.stat().st_size > 0
    return path


def test_probe_video_reports_metadata(synthetic_video):
    info = probe_video(synthetic_video)
    assert info.fps == pytest.approx(10.0, abs=0.1)
    assert info.width == 160 and info.height == 120
    assert info.frame_count >= 45
    assert info.duration == pytest.approx(info.frame_count / info.fps)


def test_extract_preserves_real_timestamps(synthetic_video):
    extractor = FrameExtractor(frame_interval=5, max_frames=100)
    frames = list(extractor.extract(synthetic_video))
    indices = [frame.frame_index for frame in frames]
    timestamps = [frame.timestamp for frame in frames]
    assert indices[:3] == [0, 5, 10]
    assert timestamps[:3] == [0.0, 0.5, 1.0]
    assert all(t == pytest.approx(i / 10.0) for i, t in zip(indices, timestamps))


def test_extract_respects_max_frames(synthetic_video):
    frames = list(FrameExtractor(frame_interval=2, max_frames=3).extract(synthetic_video))
    assert len(frames) == 3
    assert frames[-1].frame_index == 4


def test_extract_reports_progress(synthetic_video):
    seen = []
    list(
        FrameExtractor(frame_interval=10, max_frames=10).extract(
            synthetic_video, progress_callback=lambda done, total: seen.append((done, total))
        )
    )
    assert seen[0] == (1, 5)
    assert seen[-1][0] == 5


def test_corrupt_file_raises(synthetic_video, tmp_path):
    bad = tmp_path / "broken.mp4"
    bad.write_bytes(b"this is definitely not a video")
    with pytest.raises(VideoOpenError):
        probe_video(bad)
    with pytest.raises(VideoOpenError):
        list(FrameExtractor().extract(bad))


def test_missing_file_raises(tmp_path):
    with pytest.raises(VideoOpenError, match="not found"):
        probe_video(tmp_path / "missing.mp4")


def test_preprocess_handles_grayscale_and_empty():
    gray = np.zeros((20, 30), dtype=np.uint8)
    converted = preprocess_frame(gray)
    assert converted.shape == (20, 30, 3)
    with pytest.raises(ValueError):
        preprocess_frame(np.array([], dtype=np.uint8))
