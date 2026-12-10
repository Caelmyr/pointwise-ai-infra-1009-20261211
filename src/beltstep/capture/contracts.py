from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Ticket:
    worker: str
    revision: int
    scale: int

    @classmethod
    def read(cls, value):
        if not isinstance(value, dict):
            raise ValueError('worker ticket must be an object')
        return cls(
            worker=label(value.get('worker'), 'worker'),
            revision=integer(value.get('revision'), 'revision', 0, 2**31 - 1),
            scale=integer(value.get('scale'), 'scale', -20, 20),
        )


@dataclass(frozen=True)
class Packet:
    ticket: Ticket
    ordinal: int
    tokens: tuple[tuple[int, ...], ...]
    width: int
    slots: int

    @property
    def key(self):
        return (self.ticket.worker, self.ordinal)

    @property
    def identity(self):
        """Wire identity, including the lease and scale that produced the frame."""
        return (self.ticket.worker, self.ticket.revision, self.ticket.scale, self.ordinal)


def integer(value: Any, name: str, lower: int, upper: int) -> int:
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError(f'{name} must be an integer in [{lower}, {upper}]')
    return value


def label(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value or len(value) > 96:
        raise ValueError(f'{name} must be a nonempty identifier')
    if any(not (char.isascii() and (char.isalnum() or char in '_.-')) for char in value):
        raise ValueError(f'{name} contains an unsupported character')
    return value
