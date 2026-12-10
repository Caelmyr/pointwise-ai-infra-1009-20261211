from random import Random
import sqlite3
from contextlib import closing

from ..capture.contracts import integer
from ..capture.service import frame_batches
from ..drafts.service import Drafts
from ..leases.service import Leases
from ..optimizer.service import Optimizer
from .contracts import FIXED_WORKERS, conveyor_window, parameters, window_for, workload
from .timing import measure


class Lab:
    def __init__(self, database):
        self.database = database

    def demo(self):
        with closing(sqlite3.connect(self.database)) as connection:
            leases = Leases(connection)
            drafts = Drafts(leases)
            optimizer = Optimizer(connection)
            head = optimizer.initialize({'model': 'defect-head', 'weights': [10, 2], 'momentum': 0.5})
            spec, frames = conveyor_window(key=f'belt-demo-{head["revision"]}', base=head['revision'])
            leases.open(spec)
            draft = drafts.preview(spec['window'], frames)
            return {'preview': draft.document(), 'applied': optimizer.apply(draft)}

    def bench(self, size, seed, repetitions):
        size, seed = parameters(size, seed)
        integer(repetitions, 'repetitions', 1, 100)
        rows = workload(size, seed)
        ticket = FIXED_WORKERS[0]
        frames = list(frame_batches(ticket, rows, 2, 256, 8))
        spec = window_for('bench-window', (ticket,), (frames,))
        with closing(sqlite3.connect(':memory:')) as connection:
            leases = Leases(connection)
            leases.open(spec)
            drafts = Drafts(leases)
            return measure(lambda: drafts.preview(spec['window'], frames).mass.document(), size, repetitions)

    def fuzz(self, size, seed, trials):
        size, seed = parameters(size, seed)
        integer(trials, 'trials', 1, 250)
        if size > 4096:
            raise ValueError('replay supports at most 4096 synthetic tokens')
        rows = workload(size, seed)
        random = Random(seed ^ 0xB317)
        ticket = FIXED_WORKERS[0]
        baseline = None
        failures = []
        with closing(sqlite3.connect(':memory:')) as connection:
            leases = Leases(connection)
            drafts = Drafts(leases)
            for attempt in range(trials + 1):
                cut = min(256, size) if not attempt else random.randint(1, min(256, size))
                frames = list(frame_batches(ticket, rows, 2, cut, 8))
                random.shuffle(frames)
                key = f'cut-{attempt}'
                leases.open(window_for(key, (ticket,), (frames,)))
                outcome = drafts.preview(key, frames).mass
                if baseline is None:
                    baseline = outcome
                elif outcome != baseline:
                    failures.append({'attempt': attempt, 'cut': cut, 'actual': outcome.document()})
        return {'trials': trials, 'seed': seed, 'equal': not failures, 'failures': failures, 'baseline': baseline.document()}

    def inspect(self, key='belt-42', revision=4):
        valid, corrected = conveyor_window(key, base=0)
        _, received = conveyor_window(key, revision=revision, base=0)
        with closing(sqlite3.connect(':memory:')) as connection:
            leases = Leases(connection)
            leases.open(valid)
            drafts = Drafts(leases)
            return drafts.compare(key, received, key, corrected)

    def sweep(self, size, seed, repetitions):
        from .timing import compare_measurements

        if not 1 <= size <= 50_000:
            raise ValueError('sweep size must be between 1 and 50000 tokens')
        smaller = self.bench(size, seed, repetitions)
        larger = self.bench(size * 2, seed, repetitions)
        return {'small': smaller, 'large': larger, 'comparison': compare_measurements(smaller, larger)}
