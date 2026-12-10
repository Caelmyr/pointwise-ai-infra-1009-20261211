from fractions import Fraction
import unittest

from beltstep.limiter.norms import angle, clip
from beltstep.limiter.service import block_comparison, compare_vectors, coordinate_groups, limit_mean, projected_cost, projection_residual
from beltstep.mass.contracts import Mass


class TestLimiter(unittest.TestCase):
    def test_clip_entire_vector(self):
        limited = clip([3, 4], 2.5)
        self.assertEqual(limited.values, (1.5, 2.0))
        self.assertEqual(limited.norm, 5)
        self.assertEqual(limited.factor, 0.5)

    def test_large_finite_norm(self):
        limited = clip([1e300, 1e300], 2.0)
        self.assertAlmostEqual(limited.values[0], 2**0.5)
        self.assertEqual(limited.values[0], limited.values[1])
        self.assertGreater(limited.norm, 1e300)

    def test_zero_and_absent_means(self):
        self.assertEqual(clip([0, 0], 1).factor, 1)
        self.assertIsNone(limit_mean(Mass.empty(2), 1))
        self.assertEqual(limit_mean(Mass(3, (Fraction(0),)), 1).values, (0.0,))
        self.assertIsNone(angle([0], [1]))

    def test_compare_cosine_and_distance(self):
        report = compare_vectors([3, 0], [0, 4], 2)
        self.assertEqual(report['cosine'], 0)
        self.assertAlmostEqual(report['distance'], 8**0.5)
        self.assertEqual(angle([2, 0], [-2, 0]), -1)

    def test_partition_bounds(self):
        self.assertEqual(coordinate_groups([3, 4, -1], [2, 1]), [
            {'start': 0, 'end': 2, 'norm': 5.0}, {'start': 2, 'end': 3, 'norm': 1.0},
        ])
        for partitions in ([2], [1, 4], [0, 3]):
            with self.subTest(partitions=partitions), self.assertRaises(ValueError):
                coordinate_groups([1, 1, 1], partitions)

    def test_proportional_block_cost(self):
        report = projected_cost([6, 8, 0], [1, 0, 2], [2, 1], 5)
        self.assertEqual(report['blocks'][0]['retained_norm'], 0.5)
        self.assertIsNone(report['blocks'][1]['retained_norm'])
        self.assertEqual(report['blocks'][1]['reference_norm'], 2)

    def test_projection_and_observed_shape(self):
        observed = projection_residual([6, 8], [3, 4], 5)
        self.assertTrue(observed['within_budget'])
        self.assertEqual(observed['max_error'], 0)
        self.assertEqual(block_comparison([3, 4], [0, -4], [1, 1])[1]['cosine'], -1)
