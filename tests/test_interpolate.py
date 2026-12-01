"""Tests for thermal image interpolation."""

import numpy as np

from custom_components.thermal_vision.interpolate import interpolate


def test_linear_interpolation_rectangular_grid():
    """Interpolate temperatures along both axes, including rectangular grids."""
    result = interpolate(
        np.array([0, 1, 2]),
        np.array([0, 1]),
        np.array([[0, 10, 20], [20, 30, 40]]),
        np.array([0, 1, 2]),
        np.array([0, 0.5, 1]),
        "linear",
    )
    np.testing.assert_array_equal(result, [[0, 10, 20], [10, 20, 30], [20, 30, 40]])
