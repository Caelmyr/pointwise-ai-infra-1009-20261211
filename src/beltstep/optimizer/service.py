from ..capture.contracts import integer, label
from .contracts import Head
from .journal import Journal


class Optimizer:
    def __init__(self, connection):
        self.connection = connection
        self.journal = Journal(connection)

    def initialize(self, document):
        if not isinstance(document, dict):
            raise ValueError('model specification must be an object')
        head = Head.new(document.get('model'), document.get('weights'), document.get('momentum', 0.0))
        saved = self.journal.create(head)
        if len(saved.weights) != len(head.weights) or saved.momentum != head.momentum:
            raise ValueError('model already exists with different optimizer settings')
        return saved.document()

    def state(self, name):
        return self.journal.load(label(name, 'model')).document()

    def history(self, name, since=1, limit=20, window=None):
        model = label(name, 'model')
        self.journal.load(model)
        return self.journal.history(
            model, integer(since, 'since', 0, 2**53), integer(limit, 'limit', 1, 1000),
            label(window, 'window') if window is not None else None,
        )

    def apply(self, draft):
        vector = draft.values
        window = draft.window
        with self.connection:
            self.connection.execute('BEGIN IMMEDIATE')
            before = self.journal.load(window.model)
            after = before.descend(vector, window.rate)
            report = {
                'window': window.key, 'evidence': draft.evidence, 'before': before.revision,
                'tokens': draft.mass.tokens, 'gradient': list(vector), 'head': after.document(),
            }
            self.journal.save(after, window.key, draft.evidence, report)
        return report

    def score(self, name, rows):
        head = self.state(name)
        if not isinstance(rows, list) or len(rows) > 10_000:
            raise ValueError('expected at most 10000 feature rows')
        return {
            'model': name,
            'revision': head['revision'],
            'scores': [_score_row(head['weights'], row) for row in rows],
        }


def _score_row(weights, row):
    from math import fsum
    from ..limiter.contracts import vector

    features = vector(row)
    if len(features) != len(weights):
        raise ValueError('feature width differs from the model head')
    result = fsum(weight * feature for weight, feature in zip(weights, features))
    if not -float('inf') < result < float('inf'):
        raise ValueError('nonfinite model response')
    return result
