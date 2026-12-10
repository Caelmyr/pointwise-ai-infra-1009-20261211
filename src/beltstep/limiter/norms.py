import math

from .contracts import ClipResult, threshold, vector


def norm(values):
    magnitude = max(map(abs, values))
    if not magnitude:
        return 0.0, 0.0
    return magnitude, math.hypot(*(value / magnitude for value in values))


def clip(values, maximum):
    values = vector(values)
    maximum = threshold(maximum)
    magnitude, scaled_norm = norm(values)
    if not magnitude:
        return ClipResult(values, 0.0, 1.0)
    before = magnitude * scaled_norm
    if magnitude <= maximum / scaled_norm:
        return ClipResult(values, before, 1.0)
    radius = maximum / scaled_norm
    factor = radius / magnitude
    clipped = tuple((value / magnitude) * radius for value in values)
    if not math.isfinite(before):
        raise ValueError('gradient norm exceeds the float range')
    return ClipResult(clipped, before, factor)


def angle(left, right):
    left = vector(left)
    right = vector(right)
    if len(left) != len(right):
        raise ValueError('cannot compare vectors of different widths')
    magnitude_left, norm_left = norm(left)
    magnitude_right, norm_right = norm(right)
    if not magnitude_left or not magnitude_right:
        return None
    dot = math.fsum(a / magnitude_left * (b / magnitude_right) for a, b in zip(left, right))
    return min(1.0, max(-1.0, dot / norm_left / norm_right))
