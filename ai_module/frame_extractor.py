"""OpenCV video probing and configurable frame extraction."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator

import cv2
import numpy as np


class VideoOpenError(RuntimeError):
    """Raised when OpenCV cannot open, probe or decode a video."""


@dataclass(frozen=True)
class VideoInfo:
    fps: float
    frame_count: int
    width: int
    height: int
    duration: float | None

    @property
    def has_timing(self) -> bool:
        return self.fps > 0 and self.frame_count > 0


@dataclass(frozen=True)
class ExtractedFrame:
    frame_index: int
    timestamp: float
    image: np.ndarray
    processed_ordinal: int
    estimated_total: int | None


def probe_video(video_path: str | Path) -> VideoInfo:
    """Read basic metadata and verify that at least one frame is decodable."""

    path = Path(video_path)
    if not path.is_file():
        raise VideoOpenError(f"Video file not found: {path}")
    capture = cv2.VideoCapture(str(path))
    if not capture.isOpened():
        raise VideoOpenError(
            "OpenCV could not open the video. The file may be corrupted or use an unsupported codec."
        )
    try:
        fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
        frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        ok, frame = capture.read()
        if not ok or frame is None or frame.size == 0:
            raise VideoOpenError(
                "The video contains no decodable frames. It may be corrupted or in an unsupported format."
            )
        if width <= 0 or height <= 0:
            height, width = frame.shape[:2]
        duration = frame_count / fps if frame_count > 0 and fps > 0 else None
    finally:
        capture.release()

    return VideoInfo(
        fps=fps,
        frame_count=frame_count,
        width=width,
        height=height,
        duration=duration,
    )


def preprocess_frame(frame: np.ndarray) -> np.ndarray:
    """Normalise a frame into a contiguous 3-channel BGR array.

    Ultralytics performs letterbox resizing and pixel normalisation internally.
    This step guards against grayscale frames, BGRA frames and non-contiguous
    views so the model always receives a predictable input.
    """

    if frame is None or not isinstance(frame, np.ndarray) or frame.size == 0:
        raise ValueError("Cannot preprocess an empty frame.")
    if frame.ndim == 2:
        frame = cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR)
    elif frame.ndim == 3 and frame.shape[2] == 4:
        frame = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
    elif frame.ndim != 3 or frame.shape[2] != 3:
        raise ValueError(f"Unsupported frame shape: {frame.shape}")
    if frame.dtype != np.uint8:
        frame = np.clip(frame, 0, 255).astype(np.uint8)
    return np.ascontiguousarray(frame)


class FrameExtractor:
    """Read every Nth frame from a video while preserving real timestamps."""

    def __init__(self, frame_interval: int = 15, max_frames: int = 600) -> None:
        if frame_interval < 1:
            raise ValueError("frame_interval must be at least 1.")
        if max_frames < 1:
            raise ValueError("max_frames must be at least 1.")
        self.frame_interval = int(frame_interval)
        self.max_frames = int(max_frames)

    def _estimated_total(self, info: VideoInfo) -> int | None:
        if info.frame_count <= 0:
            return None
        sampled = math.ceil(info.frame_count / self.frame_interval)
        return max(1, min(sampled, self.max_frames))

    def extract(
        self,
        video_path: str | Path,
        progress_callback: Callable[[int, int | None], None] | None = None,
    ) -> Iterator[ExtractedFrame]:
        info = probe_video(video_path)
        if info.fps <= 0:
            raise VideoOpenError("The video does not report a valid frame rate (FPS).")
        estimated_total = self._estimated_total(info)

        capture = cv2.VideoCapture(str(video_path))
        if not capture.isOpened():
            raise VideoOpenError("OpenCV could not open the video for frame extraction.")
        frame_index = 0
        produced = 0
        try:
            while produced < self.max_frames:
                grabbed = capture.grab()
                if not grabbed:
                    break
                if frame_index % self.frame_interval == 0:
                    ok, frame = capture.retrieve()
                    if not ok or frame is None or frame.size == 0:
                        frame_index += 1
                        continue
                    produced += 1
                    timestamp = frame_index / info.fps
                    if progress_callback is not None:
                        progress_callback(produced, estimated_total)
                    yield ExtractedFrame(
                        frame_index=frame_index,
                        timestamp=float(timestamp),
                        image=preprocess_frame(frame),
                        processed_ordinal=produced,
                        estimated_total=estimated_total,
                    )
                frame_index += 1
        finally:
            capture.release()

        if produced == 0:
            raise VideoOpenError(
                "No frames could be decoded from the video. The file may be corrupted."
            )
