"""Rule-based severity assessment for Urban Eye detections.

YOLO predicts only class and confidence. Severity is calculated afterwards by
this module from attributes that actually exist: the detected class, the
confidence score and the bounding-box area relative to the frame.

Rules (all thresholds live in ``ai_module/config.yaml``):

1. Start at the class's configured base severity
   (pothole/high, alligator_crack/high, transverse_crack/medium,
   longitudinal_crack/low).
2. Add one level when confidence >= ``confidence_boost_threshold`` (strong
   evidence of the defect).
3. Add one level when the bounding box covers at least ``large_bbox_ratio`` of
   the frame (a large, close, more consequential defect).
4. Cap at the highest configured level (``critical``). Low confidence never
   reduces the class base level, so a low-confidence pothole is not silently
   downgraded.

The result includes human-readable reasons so the rule output can be audited.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable

from .config import SeverityRules


@dataclass(frozen=True)
class SeverityResult:
    level: str
    score: int
    reasons: tuple[str, ...]


def assess_severity(
    class_name: str,
    confidence: float,
    bbox_area_ratio: float,
    rules: SeverityRules,
) -> SeverityResult:
    """Classify a detection into a configured severity level."""

    if class_name not in rules.base_levels:
        raise ValueError(f"No severity rule configured for class '{class_name}'.")
    if not math.isfinite(confidence) or not 0.0 <= confidence <= 1.0:
        raise ValueError("confidence must be a finite number between 0 and 1.")
    if not math.isfinite(bbox_area_ratio) or bbox_area_ratio < 0.0:
        raise ValueError("bbox_area_ratio must be a finite, non-negative number.")

    levels: Iterable[str] = rules.levels
    level_list = list(levels)
    base_level = rules.base_levels[class_name]
    score = level_list.index(base_level)
    reasons = [f"base severity for {class_name} is {base_level}"]
    starting_score = score

    if confidence >= rules.confidence_boost_threshold:
        score += 1
        reasons.append(
            f"confidence {confidence:.2f} >= {rules.confidence_boost_threshold:.2f} (+1 level)"
        )
    else:
        reasons.append(
            f"confidence {confidence:.2f} < {rules.confidence_boost_threshold:.2f} (no boost)"
        )

    if bbox_area_ratio >= rules.large_bbox_ratio:
        score += 1
        reasons.append(
            f"bbox covers {bbox_area_ratio * 100:.1f}% of frame >= "
            f"{rules.large_bbox_ratio * 100:.1f}% (+1 level)"
        )
    else:
        reasons.append(
            f"bbox covers {bbox_area_ratio * 100:.1f}% of frame < "
            f"{rules.large_bbox_ratio * 100:.1f}% (no boost)"
        )

    top = len(level_list) - 1
    if score > top:
        reasons.append("capped at highest configured severity")
        score = top

    return SeverityResult(level=level_list[score], score=score, reasons=tuple(reasons))
