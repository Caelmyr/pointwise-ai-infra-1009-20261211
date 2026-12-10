from dataclasses import dataclass
import math


@dataclass(frozen=True)
class ClipResult:
    values: tuple[float, ...]
    norm: float
    factor: float

    def document(self):
        return {'values': list(self.values), 'norm': self.norm, 'factor': self.factor}


def finite_number(value, field):
    if type(value) not in (int, float):
        raise ValueError(f'{field} must be numeric')
    try:
        value = float(value)
    except OverflowError as exc:
        raise ValueError(f'{field} is outside float range') from exc
    if not math.isfinite(value):
        raise ValueError(f'{field} must be finite')
    return value


def vector(values):
    if not isinstance(values, (tuple, list)) or not 1 <= len(values) <= 128:
        raise ValueError('gradient must contain between 1 and 128 coordinates')
    return tuple(finite_number(value, 'gradient coordinate') for value in values)


def threshold(value):
    value = finite_number(value, 'norm limit')
    if value <= 0:
        raise ValueError('norm limit must be positive')
    return value
