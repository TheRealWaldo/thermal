"""Utils."""


def constrain(val: int, min_val: int, max_val: int) -> int:
    """Restrict a value to the given range."""
    return min(max_val, max(min_val, val))


def map_value(
    x: float | str,
    in_min: float,
    in_max: float,
    out_min: float,
    out_max: float,
) -> float:
    """Map a value from one range to another."""
    if isinstance(x, str):
        x = float(x)
    return (x - in_min) * (out_max - out_min) / (in_max - in_min) + out_min
