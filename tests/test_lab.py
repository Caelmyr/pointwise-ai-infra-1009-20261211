from pathlib import Path
import tempfile
import unittest

from beltstep.lab.contracts import conveyor_window, workload
from beltstep.lab.service import Lab
from beltstep.lab.timing import compare_measurements, measure, percentile


class TestLab(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.lab = Lab(Path(directory.name) / 'lab.db')

    def test_demo_applies_to_disk(self):
        first = self.lab.demo()
        second = self.lab.demo()
        self.assertEqual(first['applied']['head']['revision'], 1)
        self.assertEqual(second['applied']['head']['revision'], 2)
        self.assertEqual(first['preview']['clip']['values'], [4, 0])

    def test_replay_and_baseline(self):
        a = self.lab.fuzz(23, 4, 5)
        b = self.lab.fuzz(23, 4, 5)
        self.assertEqual(a, b)
        self.assertTrue(a['equal'])
        self.assertEqual(a['baseline']['tokens'], 23)

    def test_bench_observes_actual_passes(self):
        result = self.lab.bench(17, 12, 2)
        self.assertEqual(result['last']['tokens'], 17)
        self.assertEqual(result['passes'], 2)
        self.assertGreater(result['units_per_second'], 0)
        self.assertGreater(result['peak_bytes'], 0)

    def test_inspect_shows_mismatched_revision(self):
        result = self.lab.inspect(revision=1)
        self.assertEqual(result['before']['mass']['tokens'], 2)
        self.assertEqual(result['after']['mass']['tokens'], 3)
        self.assertFalse(result['before']['coverage']['complete'])

    def test_percentile_rank_and_measure(self):
        self.assertEqual(percentile([9, 2, 3, 4], 0.5), 3)
        calls = []
        result = measure(lambda: calls.append(len(calls)) or calls[-1], 1, 4)
        self.assertEqual(result['last'], 3)
        self.assertEqual(calls, [0, 1, 2, 3])

    def test_seed_and_sample_layout(self):
        self.assertNotEqual(workload(17, 0), workload(17, 1))
        spec, packets = conveyor_window()
        self.assertEqual(len(spec['roster']), len(packets))
        self.assertEqual([p['slots'] for p in packets], [4, 4])

    def test_sweep_uses_two_sizes(self):
        result = self.lab.sweep(12, 3, 1)
        self.assertEqual(result['comparison']['size_ratio'], 2)
        self.assertEqual(result['large']['last']['tokens'], 24)
        with self.assertRaises(ValueError):
            compare_measurements(result['large'], result['small'])
