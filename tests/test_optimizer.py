from contextlib import closing
import sqlite3
import tempfile
import unittest
from pathlib import Path

from beltstep.drafts.service import Drafts
from beltstep.lab.contracts import conveyor_window
from beltstep.leases.service import Leases
from beltstep.optimizer.contracts import Head
from beltstep.optimizer.service import Optimizer


class TestOptimizer(unittest.TestCase):
    def setUp(self):
        self.connection = sqlite3.connect(':memory:')
        self.addCleanup(self.connection.close)
        self.optimizer = Optimizer(self.connection)
        self.config = {'model': 'defect-head', 'weights': [10, 2], 'momentum': 0.5}
        self.optimizer.initialize(self.config)

    @staticmethod
    def candidate(connection, key='belt-42', base=0):
        leases = Leases(connection)
        spec, frames = conveyor_window(key=key, base=base)
        leases.open(spec)
        return Drafts(leases).preview(key, frames)

    def test_momentum_tracks_two_distinct_steps(self):
        first = self.optimizer.apply(self.candidate(self.connection))
        second = self.optimizer.apply(self.candidate(self.connection, key='belt-43', base=1))
        self.assertEqual(first['head']['weights'], [9, 2])
        self.assertEqual(second['head']['weights'], [7.5, 2])
        self.assertEqual(second['head']['velocity'], [6, 0])

    def test_initialization_is_nondestructive(self):
        result = self.optimizer.apply(self.candidate(self.connection))
        same = self.optimizer.initialize(self.config)
        self.assertEqual(same, result['head'])
        with self.assertRaises(ValueError):
            self.optimizer.initialize(dict(self.config, momentum=0.8))

    def test_historical_step_read_after_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'head.sqlite3'
            with closing(sqlite3.connect(path)) as connection:
                optimizer = Optimizer(connection)
                optimizer.initialize(self.config)
                saved = optimizer.apply(self.candidate(connection))
            with closing(sqlite3.connect(path)) as connection:
                other = Optimizer(connection)
                self.assertEqual(other.history('defect-head'), [saved])
                self.assertEqual(other.state('defect-head'), saved['head'])

    def test_history_is_scoped_and_ordered(self):
        a = self.optimizer.apply(self.candidate(self.connection))
        b = self.optimizer.apply(self.candidate(self.connection, 'belt-43', 1))
        self.assertEqual(self.optimizer.history('defect-head'), [b, a])
        self.assertEqual(self.optimizer.history('defect-head', window='belt-42'), [a])
        self.assertEqual(self.optimizer.history('defect-head', since=2), [b])

    def test_width_and_nonfinite_updates_are_invalid(self):
        state = Head.new('wide', [1, 2], 0.1)
        with self.assertRaisesRegex(ValueError, 'width'):
            state.descend((1,), 1)
        with self.assertRaisesRegex(ValueError, 'nonfinite'):
            state.descend((float('inf'), 0), 1)

    def test_scores_reflect_committed_weights(self):
        self.assertEqual(self.optimizer.score('defect-head', [[2, 3]])['scores'], [26])
        self.optimizer.apply(self.candidate(self.connection))
        self.assertEqual(self.optimizer.score('defect-head', [[2, 3]])['scores'], [24])
        with self.assertRaisesRegex(ValueError, 'feature width'):
            self.optimizer.score('defect-head', [[2]])

    def test_transaction_rolls_back_state_when_step_cannot_be_recorded(self):
        candidate = self.candidate(self.connection)
        self.connection.execute("CREATE TRIGGER deny_step BEFORE INSERT ON steps BEGIN SELECT RAISE(ABORT, 'storage denied'); END")
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'storage denied'):
            self.optimizer.apply(candidate)
        self.assertEqual(self.optimizer.state('defect-head')['revision'], 0)
        self.assertEqual(self.optimizer.history('defect-head'), [])
