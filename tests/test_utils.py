"""Tests for Thermal Vision value conversion helpers."""

import pytest

from custom_components.thermal_vision.utils import constrain, map_value


@pytest.mark.parametrize(
    ("value", "expected"),
    [(5, 5), (-1, 0), (11, 10)],
)
def test_constrain_clamps_values(value, expected):
    """Keep mapped color indexes inside their expected range."""
    assert constrain(value, 0, 10) == expected


def test_map_value_accepts_numeric_strings():
    """Convert string pixel values before mapping them to the color range."""
    assert map_value("5", 0, 10, 0, 100) == 50
