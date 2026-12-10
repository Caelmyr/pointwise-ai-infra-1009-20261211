from ..capture.contracts import integer, label
from ..errors import StaleBase
from .contracts import Head
from .commits import Commits
from .journal import Journal


class Optimizer:
    def __init__(self, connection):
        self.connection = connection
        self.journal = Journal(connection)
        self.commits = Commits(connection)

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

    def receipt(self, name, window):
        model = label(name, 'model')
        window = label(window, 'window')
        self.journal.load(model)
        recorded = self.commits.receipt(model, window)
        if recorded is None:
            raise KeyError(f'window {window} has no delivery')
        step = self.journal.step(model, recorded['revision'])
        return {
            'model': model,
            'window': window,
            'revision': recorded['revision'],
            'receipt': recorded,
            'history': step,
            'state': self.journal.load(model).document(),
        }

    def apply(self, draft, request=None):
        window = draft.window
        request = request or draft.evidence
        self.connection.execute('BEGIN IMMEDIATE')
        try:
            model = window.model
            existing = self.commits.receipt(model, window.key)
            if existing is not None:
                # The same window may deliver at most once. A repeat request
                # (even after a lost reply and a restart) reads the original
                # receipt and never advances weights, momentum or revision.
                self.connection.execute('COMMIT')
                return existing
            previous = self.commits.find(model, request)
            if previous is not None:
                # The same delivery request is already recorded. Return the
                # stored receipt so a lost reply can be retried idempotently.
                self.connection.execute('COMMIT')
                return previous
            vector = draft.values
            before = self.journal.load(model)
            if before.revision != window.base:
                raise StaleBase(
                    f'window {window.key} expects base {window.base}, model is at revision {before.revision}'
                )
            after = before.descend(vector, window.rate)
            report = {
                'window': window.key, 'evidence': draft.evidence, 'request': request,
                'base': window.base, 'before': before.revision, 'revision': after.revision,
                'tokens': draft.mass.tokens, 'gradient': list(vector), 'head': after.document(),
            }
            self.journal.install(after, window.key, draft.evidence, request, report)
            self.commits.remember(
                model, window.key, window.base, draft.evidence, request, after.revision, report,
            )
            self.connection.execute('COMMIT')
        except BaseException:
            if self.connection.in_transaction:
                self.connection.execute('ROLLBACK')
            raise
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
