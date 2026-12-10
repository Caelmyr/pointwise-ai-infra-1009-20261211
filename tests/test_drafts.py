import sqlite3
import unittest

from beltstep.drafts.evidence import fingerprint_report
from beltstep.drafts.service import Drafts
from beltstep.lab.contracts import conveyor_window
from beltstep.leases.service import Leases


class TestDrafts(unittest.TestCase):
    def setUp(self):
        self.connection = sqlite3.connect(':memory:')
        self.addCleanup(self.connection.close)
        self.leases = Leases(self.connection)
        self.drafts = Drafts(self.leases)
        self.spec, self.frames = conveyor_window()
        self.key = self.leases.open(self.spec).key

    def test_complete_draft(self):
        candidate = self.drafts.preview(self.key, self.frames)
        self.assertEqual(candidate.values, (4.0, 0.0))
        self.assertEqual(candidate.mass.tokens, 3)
        self.assertEqual(candidate.by_rank, {'cold-conveyor': 1, 'east-conveyor': 2})

    def test_contextual_ticket_rejection(self):
        _, earlier = conveyor_window(revision=3)
        candidate = self.drafts.preview(self.key, earlier)
        self.assertEqual(candidate.limited.values, (2.0, 0.0))
        self.assertEqual(candidate.mass.tokens, 2)
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            _ = candidate.values

    def test_evidence_is_independent_of_arrival_order(self):
        a = self.drafts.preview(self.key, self.frames)
        b = self.drafts.preview(self.key, list(reversed(self.frames)))
        self.assertEqual(a.evidence, b.evidence)
        collected = fingerprint_report([a, b])
        self.assertEqual(collected[a.evidence]['observations'], 2)

    def test_compare_distinguishes_changed_worker_only(self):
        _, earlier = conveyor_window(revision=3)
        result = self.drafts.compare(self.key, earlier, self.key, self.frames)
        self.assertEqual(result['numeric']['token_delta'], 1)
        self.assertEqual(result['changes']['rank_token_delta'], {'cold-conveyor': 1})
        self.assertEqual(result['clipped']['distance'], 2.0)

    def test_absent_frames_have_readable_empty_diagnostics(self):
        report = self.drafts.diagnostics({'window': self.key, 'packets': []})
        self.assertFalse(report['coverage']['complete'])
        self.assertEqual(report['mean']['tokens'], 0)
        self.assertEqual(report['contributions']['total']['sums'], [[0, 1], [0, 1]])

    def test_verification_binds_evidence(self):
        document = {'window': self.key, 'packets': self.frames}
        preview = self.drafts.preview_document(document)
        self.assertTrue(self.drafts.verify(document, preview['evidence'])['matches'])
        self.assertFalse(self.drafts.verify(document, 'invalid')['matches'])

    def test_all_padding_cannot_be_applied(self):
        padded = [dict(frame, valid='00') for frame in self.frames]
        candidate = self.drafts.preview(self.key, padded)
        self.assertTrue(candidate.coverage['complete'])
        self.assertIsNone(candidate.limited)
        with self.assertRaisesRegex(ValueError, 'no valid'):
            _ = candidate.values
