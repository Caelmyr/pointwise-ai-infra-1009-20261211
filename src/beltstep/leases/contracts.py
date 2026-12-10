from dataclasses import asdict, dataclass
import math

from ..capture.contracts import Ticket, integer, label


@dataclass(frozen=True)
class Allocation:
    ticket: Ticket
    fragments: int

    def document(self):
        return {**asdict(self.ticket), 'fragments': self.fragments}


@dataclass(frozen=True)
class Window:
    key: str
    model: str
    base: int
    width: int
    rate: float
    max_norm: float
    roster: tuple[Allocation, ...]

    def document(self):
        return {
            'window': self.key, 'model': self.model, 'base': self.base,
            'width': self.width, 'rate': self.rate, 'max_norm': self.max_norm,
            'roster': [record.document() for record in self.roster],
        }


def positive(value, name, maximum):
    if type(value) not in (int, float) or not 0 < value <= maximum or not math.isfinite(value):
        raise ValueError(f'{name} must be finite and between zero and {maximum}')
    return float(value)


def read_window(value):
    if not isinstance(value, dict):
        raise ValueError('window must be an object')
    raw = value.get('roster')
    if not isinstance(raw, list) or not 1 <= len(raw) <= 256:
        raise ValueError('roster must contain between 1 and 256 ranks')
    roster = [Allocation(Ticket.read(item), integer(item.get('fragments'), 'fragments', 1, 4096)) for item in raw]
    if len({row.ticket.worker for row in roster}) != len(roster):
        raise ValueError('duplicate worker on roster')
    return Window(
        label(value.get('window'), 'window'), label(value.get('model'), 'model'),
        integer(value.get('base'), 'base', 0, 2**53), integer(value.get('width'), 'width', 1, 128),
        positive(value.get('rate'), 'rate', 1), positive(value.get('max_norm'), 'max_norm', 2**60),
        tuple(sorted(roster, key=lambda row: row.ticket.worker)),
    )
