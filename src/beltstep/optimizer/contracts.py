from dataclasses import dataclass
import math

from ..capture.contracts import label
from ..limiter.contracts import vector


@dataclass(frozen=True)
class Head:
    name: str
    revision: int
    weights: tuple[float, ...]
    velocity: tuple[float, ...]
    momentum: float

    def document(self):
        return {'model': self.name, 'revision': self.revision, 'weights': list(self.weights),
                'velocity': list(self.velocity), 'momentum': self.momentum}

    @classmethod
    def new(cls, name, weights, momentum):
        name = label(name, 'model')
        weights = vector(weights)
        if type(momentum) not in (int, float) or not 0 <= momentum < 1:
            raise ValueError('momentum must be in [0, 1)')
        return cls(name, 0, weights, (0.0,) * len(weights), float(momentum))

    def descend(self, values, rate):
        if len(values) != len(self.weights):
            raise ValueError('optimizer width differs from gradient')
        velocity = tuple(self.momentum * a + b for a, b in zip(self.velocity, values))
        weights = tuple(before - rate * change for before, change in zip(self.weights, velocity))
        if not all(map(math.isfinite, weights + velocity)):
            raise ValueError('optimizer step would produce nonfinite state')
        return Head(self.name, self.revision + 1, weights, velocity, self.momentum)
