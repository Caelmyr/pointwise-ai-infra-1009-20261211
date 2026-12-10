from fractions import Fraction
import unittest

from beltstep.capture.contracts import Ticket
from beltstep.capture.service import frame_batches, read_packets
from beltstep.capture.wire import pack
from beltstep.mass.service import (combine_documents, contribution_report, normalization_report, read_mass, reconcile_masses, reduce_packets)


class TestMass(unittest.TestCase):
    def test_scale_and_token_weight(self):
        a = pack(Ticket('a', 1, 3), 0, [(16,), (16,)], 1)
        b = pack(Ticket('b', 1, -1), 0, [(4,)], 1)
        total = reduce_packets(read_packets([a, b], 1), 1)
        self.assertEqual(total.sums, (Fraction(12),))
        self.assertEqual(total.mean(), (Fraction(4),))
        self.assertEqual(total.tokens, 3)

    def test_variable_microbatch_partition(self):
        rows = [(i, i - 1) for i in range(19)]
        ticket = Ticket('conveyor', 2, 2)
        masses = []
        for size in (1, 3, 11, 19):
            frames = list(frame_batches(ticket, rows, 2, size, 8))
            packets = read_packets(list(reversed(frames)), 2)
            masses.append(reduce_packets(packets, 2))
        self.assertTrue(all(value == masses[0] for value in masses[1:]))
        self.assertEqual(masses[0].tokens, 19)

    def test_empty_mass_is_distinct_from_zero_mass(self):
        ticket = Ticket('conveyor', 2, 2)
        empty = reduce_packets(read_packets([pack(ticket, 0, [None], 1)], 1), 1)
        zero = reduce_packets(read_packets([pack(ticket, 0, [(0,)], 1)], 1), 1)
        self.assertIsNone(empty.mean())
        self.assertEqual(zero.mean(), (0,))
        self.assertIsNone(normalization_report(empty)['exact_mean'])

    def test_rational_records_merge(self):
        a = {'tokens': 1, 'sums': [[1, 2], [1, 4]]}
        b = {'tokens': 2, 'sums': [[1, 3], [3, 4]]}
        merged = combine_documents([a, b], 2)
        self.assertEqual(merged, {'tokens': 3, 'sums': [[5, 6], [1, 1]]})
        self.assertEqual(normalization_report(read_mass(merged))['exact_mean'], [[5, 18], [1, 3]])

    def test_rank_cancellation_is_observable(self):
        a = pack(Ticket('a', 1, 0), 0, [(32,), (32,)], 1)
        b = pack(Ticket('b', 1, 0), 0, [(-64,)], 1)
        report = contribution_report(read_packets([a, b], 1), 1)
        self.assertEqual(report['cancelled'], [[128, 1]])
        self.assertEqual(report['rank_contributions']['a']['token_share'], [2, 3])
        self.assertEqual(report['total']['sums'], [[0, 1]])

    def test_impossible_mass_rejected(self):
        for row in ({'tokens': 0, 'sums': [[1, 2]]}, {'tokens': 1, 'sums': [[1, 0]]}, {'tokens': True, 'sums': [[1, 1]]}):
            with self.subTest(row=row), self.assertRaises(ValueError):
                read_mass(row)

    def test_expected_residual_normalizes_independently(self):
        wanted = {'tokens': 2, 'sums': [[8, 1]]}
        observed = {'tokens': 1, 'sums': [[8, 1]]}
        report = reconcile_masses(wanted, observed)
        self.assertEqual(report['numerator_difference'], [[0, 1]])
        self.assertEqual(report['mean_residual'], [[4, 1]])
        self.assertEqual(report['token_delta'], -1)
