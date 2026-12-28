"""Small helper for building synthetic test videos with OpenCV."""

from pathlib import Path

import cv2
import numpy as np


def make_synthetic_video(
    path: Path, *, fps: float = 10.0, seconds: int = 3, width: int = 160, height: int = 120
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), fps, (width, height))
    if not writer.isOpened():
        raise RuntimeError("OpenCV could not create the synthetic test video.")
    total = int(fps * seconds)
    for index in range(total):
        frame = np.full((height, width, 3), 90, dtype=np.uint8)
        x = 10 + int((width - 70) * index / max(1, total - 1))
        cv2.rectangle(frame, (x, 20), (x + 40, 70), (30, 80, 200), -1)
        cv2.putText(
            frame,
            str(index),
            (5, height - 8),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (255, 255, 255),
            1,
            cv2.LINE_AA,
        )
        writer.write(frame)
    writer.release()
    return path
