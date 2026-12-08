def clamp_value(value: float, minimum: float, maximum: float) -> float:
    """Return value clamped between minimum and maximum."""
    if minimum > maximum:
        raise ValueError("minimum must not exceed maximum")
    if value < minimum:
        return minimum
    if value > maximum:
        return maximum
    return value
