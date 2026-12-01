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


def test_bicubic_interpolation_handles_grid_boundaries():
    """Interpolate at the edges and interior of a square sensor grid."""
    coordinates = np.arange(4, dtype=np.float64)
    values = np.arange(16, dtype=np.float64).reshape((4, 4))
    output_coordinates = np.array([0.5, 1.5, 2.5])

    result = interpolate(
        coordinates,
        coordinates,
        values,
        output_coordinates,
        output_coordinates,
        "bicubic",
    )

    assert result.shape == (3, 3)
    assert np.isfinite(result).all()


def test_interpolation_rejects_unknown_methods():
    """Reject invalid methods instead of returning unusable image data."""
    coordinates = np.arange(3, dtype=np.float64)

    with np.testing.assert_raises_regex(ValueError, "Unsupported interpolation method"):
        interpolate(
            coordinates,
            coordinates,
            np.ones((3, 3)),
            coordinates,
            coordinates,
            "unknown",
        )
