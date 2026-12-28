from dataclasses import replace

import pytest

from ai_module.config import load_ai_config
from ai_module.severity import assess_severity


@pytest.fixture(scope="module")
def rules():
    return load_ai_config(apply_env=False).severity


def test_config_lists_four_levels_and_class_bases(rules):
    assert rules.levels == ("low", "medium", "high", "critical")
    assert rules.base_levels == {
        "pothole": "high",
        "alligator_crack": "high",
        "transverse_crack": "medium",
        "longitudinal_crack": "low",
    }


def test_low_confidence_small_longitudinal_crack_is_low(rules):
    result = assess_severity("longitudinal_crack", 0.30, 0.001, rules)
    assert result.level == "low"
    assert any("no boost" in reason for reason in result.reasons)


def test_high_confidence_small_longitudinal_crack_is_medium(rules):
    assert assess_severity("longitudinal_crack", 0.90, 0.001, rules).level == "medium"


def test_high_confidence_large_longitudinal_crack_is_high(rules):
    assert assess_severity("longitudinal_crack", 0.90, 0.10, rules).level == "high"


def test_low_confidence_small_pothole_stays_high(rules):
    # Low confidence must never downgrade the class base severity.
    assert assess_severity("pothole", 0.26, 0.001, rules).level == "high"


def test_high_confidence_large_pothole_is_critical(rules):
    result = assess_severity("pothole", 0.80, 0.10, rules)
    assert result.level == "critical"
    assert result.score == 3
    assert result.reasons[0].startswith("base severity for pothole")
    assert any("confidence" in reason and "+1 level" in reason for reason in result.reasons)
    assert any("bbox covers" in reason and "+1 level" in reason for reason in result.reasons)
    assert any("capped" in reason for reason in result.reasons)


def test_severity_is_capped_at_highest_level(rules):
    result = assess_severity("pothole", 0.99, 0.90, rules)
    assert result.level == "critical"
    assert any("capped" in reason for reason in result.reasons)


def test_thresholds_are_configurable(rules):
    custom = replace(rules, confidence_boost_threshold=0.95, large_bbox_ratio=0.5)
    assert assess_severity("transverse_crack", 0.90, 0.10, custom).level == "medium"
    assert assess_severity("transverse_crack", 0.96, 0.10, custom).level == "high"


def test_unknown_class_is_rejected(rules):
    with pytest.raises(ValueError, match="No severity rule"):
        assess_severity("waterlogging", 0.9, 0.1, rules)


@pytest.mark.parametrize("confidence", [-0.1, 1.2, float("nan")])
def test_invalid_confidence_is_rejected(rules, confidence):
    with pytest.raises(ValueError):
        assess_severity("pothole", confidence, 0.01, rules)


def test_negative_area_ratio_is_rejected(rules):
    with pytest.raises(ValueError):
        assess_severity("pothole", 0.5, -0.01, rules)
