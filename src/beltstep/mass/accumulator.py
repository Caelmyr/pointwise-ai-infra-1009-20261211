from collections import defaultdict
from fractions import Fraction

from .contracts import Mass


class Accumulator:
    def __init__(self, width):
        Mass.empty(width)
        self.width = width
        self.count = 0
        self.by_scale = defaultdict(lambda: [0] * width)

    def add(self, packet):
        if self.width != packet.width:
            raise ValueError('gradient packet width changed')
        if not packet.tokens:
            return
        totals = self.by_scale[packet.ticket.scale]
        for row in packet.tokens:
            for index, word in enumerate(row):
                totals[index] += word
        self.count += len(packet.tokens)

    def finish(self):
        if self.count == 0:
            return Mass.empty(self.width)
        exponent = max(0, *self.by_scale)
        shifted = [0] * self.width
        for scale, values in self.by_scale.items():
            factor = 1 << (exponent - scale)
            for index, value in enumerate(values):
                shifted[index] += value * factor
        denominator = 1 << exponent
        return Mass(self.count, tuple(Fraction(value, denominator) for value in shifted))

    def clear(self):
        self.count = 0
        self.by_scale.clear()
