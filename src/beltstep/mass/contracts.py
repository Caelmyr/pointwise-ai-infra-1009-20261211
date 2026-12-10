from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True)
class Mass:
    tokens: int
    sums: tuple[Fraction, ...]

    @classmethod
    def empty(cls, width):
        if not 1 <= width <= 128:
            raise ValueError('invalid gradient width')
        return cls(0, (Fraction(0),) * width)

    def combine(self, other):
        if len(self.sums) != len(other.sums):
            raise ValueError('cannot combine masses of different widths')
        return Mass(self.tokens + other.tokens, tuple(a + b for a, b in zip(self.sums, other.sums)))

    def mean(self):
        if self.tokens == 0:
            return None
        return tuple(total / self.tokens for total in self.sums)

    def document(self):
        return {'tokens': self.tokens, 'sums': [ratio(value) for value in self.sums]}


def ratio(v):
    return [v.numerator, v.denominator]


def from_ratio(v):
    if not isinstance(v, list) or len(v) != 2 or any(type(x) is not int for x in v) or v[1] <= 0:
        raise ValueError('expected a numerator and a positive denominator')
    return Fraction(*v)
