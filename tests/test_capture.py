import unittest

from beltstep.capture.contracts import Ticket, integer, label
from beltstep.capture.service import frame_batches, inspect_frames, packet_counts, read_packets
from beltstep.capture.wire import pack, unpack


class TestCapture(unittest.TestCase):
    def setUp(self):
        self.ticket = Ticket('line-1', 2, 1)

    def test_noncontiguous_mask(self):
        frame = pack(self.ticket, 0, [(1,), None, (3,)], 1)
        words = bytearray.fromhex(frame['words'])
        words[4:8] = bytes.fromhex('ffffff7f')
        frame['words'] = words.hex()
        packet = unpack(frame, 1)
        self.assertEqual(packet.tokens, ((1,), (3,)))
        self.assertEqual(packet.slots, 3)

    def test_tail_flush(self):
        frames = list(frame_batches(self.ticket, [(n,) for n in range(7)], 1, 3, 4))
        self.assertEqual([f['slots'] for f in frames], [4, 4, 4])
        self.assertEqual([f['ordinal'] for f in frames], [0, 1, 2])
        self.assertEqual(unpack(frames[-1], 1).tokens, ((6,),))

    def test_high_bitmap_bits_rejected(self):
        frame = pack(self.ticket, 0, [(1,)], 1)
        frame['valid'] = '81'
        with self.assertRaisesRegex(ValueError, 'unused bits'):
            unpack(frame, 1)

    def test_duplicate_and_conflict(self):
        frame = pack(self.ticket, 0, [(1,)], 1)
        other = pack(self.ticket, 0, [(2,)], 1)
        self.assertEqual(len(read_packets([frame, frame], 1)), 1)
        with self.assertRaisesRegex(ValueError, 'conflicting'):
            read_packets([other, frame], 1)

    def test_width_validation(self):
        frame = pack(self.ticket, 0, [(1, -2)], 2)
        self.assertEqual(unpack(frame, 2).tokens, ((1, -2),))
        with self.assertRaisesRegex(ValueError, 'tensor length'):
            unpack(frame, 1)

    def test_worker_report(self):
        frame = pack(self.ticket, 0, [None, (-3,)], 1)
        decoded = read_packets([frame], 1)
        self.assertEqual(packet_counts(decoded), {'line-1': 1})
        self.assertEqual(inspect_frames([frame, frame], 1), {
            'received': 2, 'unique': 1, 'duplicates': 1,
            'workers': {'line-1': {'slots': 2, 'active': 1, 'fragments': [0], 'padding': 1}},
        })

    def test_invalid_identifiers_and_integer_types(self):
        for value in ('a/b', 'é', '', 'a b'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                label(value, 'rank')
        for value in (True, 1.0, -1):
            with self.subTest(value=value), self.assertRaises(ValueError):
                integer(value, 'ordinal', 0, 10)

    def test_empty_packet_and_inconsistent_tensor(self):
        frame = pack(self.ticket, 7, [], 2)
        self.assertEqual(unpack(frame, 2).tokens, ())
        frame['words'] = 'ab'
        with self.assertRaises(ValueError):
            unpack(frame, 2)
