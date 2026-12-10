from dataclasses import dataclass

from ..leases.contracts import Window
from ..limiter.contracts import ClipResult
from ..mass.contracts import Mass


@dataclass(frozen=True)
class Draft:
    window: Window
    mass: Mass
    limited: ClipResult | None
    coverage: dict
    evidence: str
    by_rank: dict[str, int]

    @property
    def values(self):
        if not self.coverage['complete']:
            raise ValueError('window roster is incomplete')
        if self.limited is None:
            raise ValueError('window has no valid training tokens')
        return self.limited.values

    def document(self):
        return {
            'window': self.window.key,
            'model': self.window.model,
            'base': self.window.base,
            'mass': self.mass.document(),
            'clip': self.limited.document() if self.limited else None,
            'coverage': self.coverage,
            'evidence': self.evidence,
            'by_rank': self.by_rank,
        }
