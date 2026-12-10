from contextlib import closing
import sqlite3
import tempfile
import unittest
from pathlib import Path

from beltstep.capture.service import read_packets
from beltstep.lab.contracts import conveyor_window
from beltstep.leases.contracts import read_window
from beltstep.leases.service import Leases, allocation_changes, reconcile


class TestLeases(unittest.TestCase):
    def setUp(self):
        self.database = sqlite3.connect(':memory:')
        self.addCleanup(self.database.close)
        self.leases = Leases(self.database)
        self.spec, self.frames = conveyor_window()

    def test_open_idempotently_and_conflict(self):
        window = self.leases.open(self.spec)
        self.assertEqual(self.leases.open(self.spec), window)
        conflicting = dict(self.spec, base=1)
        with self.assertRaisesRegex(ValueError, 'different allocation'):
            self.leases.open(conflicting)
        self.assertEqual(self.leases.get(window.key).base, 0)

    def test_old_ticket_with_same_tensor(self):
        window = self.leases.open(self.spec)
        _, old_frames = conveyor_window(revision=3)
        self.assertEqual(old_frames[-1]['words'], self.frames[-1]['words'])
        report = reconcile(window, read_packets(old_frames, 2))
        self.assertEqual(report['missing'], {'cold-conveyor': [0]})
        self.assertEqual(report['rejected'][0]['reason'], 'ticket-mismatch')
        self.assertFalse(report['complete'])

    def test_complete_cover_and_order(self):
        window = self.leases.open(self.spec)
        report = reconcile(window, read_packets(list(reversed(self.frames)), 2))
        self.assertEqual(report, {'complete': True, 'missing': {}, 'rejected': []})

    def test_bad_ordinal_and_unknown_worker(self):
        window = self.leases.open(self.spec)
        cold = dict(self.frames[-1], ordinal=3)
        extra = dict(self.frames[0], worker='other')
        report = reconcile(window, read_packets([cold, extra], 2))
        self.assertEqual(report['missing'], {'cold-conveyor': [0], 'east-conveyor': [0]})
        self.assertEqual([r['reason'] for r in report['rejected']], ['ordinal-outside-allocation', 'unknown-worker'])

    def test_list_filters_by_model_and_base(self):
        self.leases.open(self.spec)
        self.leases.open(dict(self.spec, window='belt-43', base=3))
        self.leases.open(dict(self.spec, window='other-42', model='other', base=7))
        self.assertEqual(self.leases.list('defect-head', 2)[0]['window'], 'belt-43')
        self.assertEqual(len(self.leases.list('defect-head', limit=1)), 1)

    def test_book_survives_reopen(self):
        with tempfile.TemporaryDirectory() as directory:
            name = Path(directory) / 'capture.db'
            with closing(sqlite3.connect(name)) as db:
                saved = Leases(db).open(self.spec)
            with closing(sqlite3.connect(name)) as db:
                self.assertEqual(Leases(db).get(saved.key), saved)

    def test_change_report_tracks_ticket_and_size(self):
        before = read_window(self.spec)
        records = [dict(worker) for worker in self.spec['roster']]
        records[0]['revision'] += 1
        records[1]['fragments'] += 1
        after = read_window(dict(self.spec, roster=records, base=1))
        report = allocation_changes(before, after)
        self.assertEqual(report['reissued'], ['east-conveyor'])
        self.assertEqual(report['resized'], ['cold-conveyor'])
        self.assertTrue(report['base_changed'])

    def test_duplicate_roster_is_refused(self):
        with self.assertRaisesRegex(ValueError, 'duplicate worker'):
            self.leases.open(dict(self.spec, roster=[self.spec['roster'][0]] * 2))
