"""Utils."""


def constrain(val, min_val, max_val):
    """Restrict a value to the given range."""
    return min(max_val, max(min_val, val))


def map_value(x, in_min, in_max, out_min, out_max):
    """Map a value from one range to another."""
    if type(x) is str:
        x = float(x)
    return (x - in_min) * (out_max - out_min) / (in_max - in_min) + out_min
