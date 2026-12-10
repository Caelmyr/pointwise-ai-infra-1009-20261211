import json
from pathlib import Path
import tempfile
import unittest

from beltstep.capture.contracts import Ticket
from beltstep.capture.service import frame_batches
from beltstep.gateway.application import Application


FIXTURES = Path(__file__).resolve().parent.parent / 'fixtures'


def fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding='utf-8'))


class SettlementCase(unittest.TestCase):
    """Short regression for window closing and model delivery."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'settle.sqlite3'
        self.app = Application(self.path)
        self.call('POST', '/models', fixture('defect-head.json'))
        self.call('POST', '/windows', fixture('belt-42.json'))

    def call(self, method, path, body=None, expected=200):
        status, data = self.app.respond(method, path, {} if body is None else body)
        self.assertEqual(status, expected, data)
        return data

    def restart(self):
        self.app = Application(self.path)

    def test_complete_window_per_frame_batched_and_reversed(self):
        capture = fixture('complete-packets.json')
        frames = capture['packets']
        per_frame = [
            self.call('POST', '/preview', {'window': 'belt-42', 'packets': [frame]})
            for frame in frames
        ]
        self.assertEqual([item['mass']['tokens'] for item in per_frame], [2, 1])
        combined = self.call('POST', '/preview', capture)
        reversed_capture = {'window': 'belt-42', 'packets': frames[::-1]}
        backwards = self.call('POST', '/preview', reversed_capture)
        self.assertEqual(combined['mass']['tokens'], 3)
        numerator, denominator = combined['mass']['sums'][0]
        self.assertEqual(numerator / denominator / combined['mass']['tokens'], 4)
        self.assertEqual(combined['clip']['values'], [4.0, 0.0])
        self.assertEqual(combined['mass'], backwards['mass'])
        self.assertEqual(combined['evidence'], backwards['evidence'])
        result = self.call('POST', '/close', reversed_capture)
        self.assertEqual(result['status'], 'applied')
        self.assertEqual(result['belts'], {'used': ['cold-conveyor', 'east-conveyor'], 'waiting': []})
        self.assertEqual(result['receipt']['gradient'], [4.0, 0.0])
        self.assertEqual(self.call('GET', '/models?name=defect-head')['weights'], [9.0, 2.0])

    def test_batched_delivery_of_the_same_evidence(self):
        capture = fixture('complete-packets.json')
        per_frame = {"window": "belt-42", "packets": capture['packets']}
        first = self.call('POST', '/close', per_frame)
        self.assertEqual(first['receipt']['gradient'], [4.0, 0.0])
        self.assertEqual(self.call('GET', '/models?name=defect-head')['weights'], [9.0, 2.0])

    def test_padding_bytes_do_not_change_evidence(self):
        capture = fixture('complete-packets.json')
        baseline = self.call('POST', '/preview', capture)
        tampered = json.loads(json.dumps(capture))
        for frame in tampered['packets']:
            words = bytearray.fromhex(frame['words'])
            for slot in range(4):
                if not (bytes.fromhex(frame['valid'])[0] >> slot) & 1:
                    words[slot * 8:slot * 8 + 8] = bytes.fromhex('ffffff7f01000000')
            frame['words'] = words.hex()
        altered = self.call('POST', '/preview', tampered)
        self.assertEqual(altered['evidence'], baseline['evidence'])
        self.assertEqual(altered['mass'], baseline['mass'])
        self.assertEqual(altered['clip'], baseline['clip'])

    def test_stale_lease_ticket_is_isolated_from_the_sum(self):
        field = fixture('field-capture.json')
        correct = fixture('complete-packets.json')
        stale_cold = field['packets'][1]
        current_cold = correct['packets'][1]
        self.assertEqual(stale_cold['words'], current_cold['words'])  # bytes match, lease does not
        self.assertNotEqual(stale_cold['revision'], current_cold['revision'])
        stale = self.call('POST', '/preview', field)
        self.assertEqual(stale['coverage']['rejected'], [
            {'worker': 'cold-conveyor', 'ordinal': 0, 'reason': 'stale-lease'},
        ])
        self.assertEqual(stale['coverage']['missing'], {'cold-conveyor': [0]})
        self.assertFalse(stale['coverage']['complete'])
        self.assertEqual(stale['mass']['tokens'], 2)
        self.assertEqual(stale['by_rank'], {'east-conveyor': 2})
        self.assertEqual(stale['clip']['values'], [2.0, 0.0])

    def test_close_submits_complete_belt_and_late_correction_is_recorded(self):
        result = self.call('POST', '/close', fixture('field-capture.json'))
        self.assertEqual(result['state'], 'filled')
        self.assertEqual(result['status'], 'applied')
        self.assertEqual(result['belts']['used'], ['east-conveyor'])
        self.assertEqual(result['belts']['waiting'], [{'worker': 'cold-conveyor', 'missing': [0]}])
        self.assertEqual(result['tokens'], 2)
        self.assertEqual(self.call('GET', '/models?name=defect-head')['weights'], [9.5, 2.0])

        corrected = fixture('complete-packets.json')
        late = self.call('POST', '/resume', corrected)
        self.assertEqual(late['status'], 'late-correction')
        self.assertEqual(late['applied'], 1)
        self.assertEqual(late['tokens'], 3)
        state = self.call('GET', '/models?name=defect-head')
        self.assertEqual(state['weights'], [9.5, 2.0])
        self.assertEqual(state['velocity'], [2.0, 0.0])
        self.assertEqual(state['revision'], 1)
        stored = self.call('GET', '/window?window=belt-42')
        self.assertEqual(stored['state'], 'filled')

    def test_hold_keeps_model_and_accepts_the_original_window_later(self):
        result = self.call('POST', '/close', {
            **fixture('field-capture.json'), 'behaviour': 'hold-incomplete',
        })
        self.assertEqual(result['state'], 'open')
        self.assertEqual(result['status'], 'holding')
        self.assertEqual(result['belts']['waiting'], [{'worker': 'cold-conveyor', 'missing': [0]}])
        self.assertEqual(self.call('GET', '/models?name=defect-head')['weights'], [10.0, 2.0])

        # A stale correction keeps waiting; only the current lease completes it.
        partial = self.call('POST', '/resume', fixture('field-capture.json'))
        self.assertEqual(partial['status'], 'holding')
        self.assertEqual(self.call('GET', '/models?name=defect-head')['weights'], [10.0, 2.0])

        filled = self.call('POST', '/resume', fixture('complete-packets.json'))
        self.assertEqual(filled['state'], 'filled')
        self.assertEqual(filled['status'], 'applied')
        self.assertEqual(filled['coverage']['complete'], True)
        self.assertEqual(self.call('GET', '/models?name=defect-head')['weights'], [9.0, 2.0])

    def test_replay_after_restart_returns_the_original_delivery(self):
        capture = fixture('complete-packets.json')
        first = self.call('POST', '/close', capture)
        self.restart()
        again = self.call('POST', '/close', capture)
        self.assertEqual(again, first)
        replay = self.call('POST', '/apply', {**capture, 'delivery': first['receipt']['request']})
        self.assertEqual(replay, first['receipt'])
        state = self.call('GET', '/models?name=defect-head')
        self.assertEqual(state['revision'], 1)
        self.assertEqual(state['weights'], [9.0, 2.0])
        self.assertEqual(state['velocity'], [4.0, 0.0])
        history = self.call('GET', '/history?name=defect-head')
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0], first['receipt'])
        receipt = self.call('GET', '/receipt?name=defect-head&window=belt-42')
        self.assertEqual(receipt['revision'], 1)
        self.assertEqual(receipt['state']['revision'], 1)

    def test_a_second_window_on_the_original_base_cannot_advance(self):
        first = self.call('POST', '/close', fixture('complete-packets.json'))
        alternate = json.loads(json.dumps(fixture('belt-42.json')))
        alternate['window'] = 'belt-42-retry'
        self.call('POST', '/windows', alternate)
        other = {'window': 'belt-42-retry', 'packets': fixture('complete-packets.json')['packets']}
        regression = self.call('POST', '/apply', other, expected=400)
        self.assertIn('base 0', regression['error'])
        stale_close = self.call('POST', '/close', other)
        self.assertEqual(stale_close['status'], 'stale-base')
        state = self.call('GET', '/models?name=defect-head')
        self.assertEqual(state['revision'], 1)
        self.assertEqual(state['weights'], [9.0, 2.0])
        self.assertEqual(len(self.call('GET', '/history?name=defect-head')), 1)
        flagged = self.call('GET', '/models?name=defect-head&pending=1')
        self.assertEqual(flagged['pending_windows'], [
            {'window': 'belt-42-retry', 'base': 0, 'state': 'closed', 'style': 'submit-complete', 'stale': True},
        ])
        # A different window that is mathematically correct but still built on
        # the old base cannot move the model either.
        fresh = json.loads(json.dumps(fixture('belt-42.json')))
        fresh['window'] = 'belt-42-correct'
        self.call('POST', '/windows', fresh)
        correct = {'window': 'belt-42-correct', 'packets': fixture('complete-packets.json')['packets']}
        self.call('POST', '/apply', correct, expected=400)
        self.call('POST', '/close', correct)
        state = self.call('GET', '/models?name=defect-head')
        self.assertEqual(state, {'model': 'defect-head', 'revision': 1, 'weights': [9.0, 2.0],
                                 'velocity': [4.0, 0.0], 'momentum': 0.5})
        self.assertEqual(len(self.call('GET', '/history?name=defect-head')), 1)
        history = self.call('GET', '/history?name=defect-head&pending=1')
        self.assertEqual(len(history['steps']), 1)
        self.assertEqual({entry['window'] for entry in history['pending_windows']},
                         {'belt-42-retry', 'belt-42-correct'})
        self.assertTrue(all(entry['stale'] for entry in history['pending_windows']))

    def test_partial_belt_never_enters_the_submitted_sum(self):
        spec = fixture('belt-42.json')
        for record in spec['roster']:
            if record['worker'] == 'east-conveyor':
                record['fragments'] = 2
        self.call('POST', '/windows', {**spec, 'window': 'belt-split'})
        cold = dict(fixture('complete-packets.json')['packets'][1])
        east = fixture('complete-packets.json')['packets'][0]
        result = self.call('POST', '/close', {
            'window': 'belt-split', 'packets': [cold, east],
        })
        self.assertEqual(result['belts']['used'], ['cold-conveyor'])
        self.assertEqual(result['belts']['waiting'], [{'worker': 'east-conveyor', 'missing': [1]}])
        self.assertEqual(result['tokens'], 1)
        self.assertEqual(result['receipt']['gradient'], [8.0, 0.0])
        self.assertEqual(self.call('GET', '/models?name=defect-head')['weights'], [8.0, 2.0])

    def test_empty_valid_set_does_not_update_the_model(self):
        padded = [dict(frame, valid='00') for frame in fixture('complete-packets.json')['packets']]
        result = self.call('POST', '/close', {'window': 'belt-42', 'packets': padded})
        self.assertEqual(result['state'], 'closed')
        self.assertEqual(result['status'], 'empty')
        self.assertIsNone(result['applied'])
        self.assertEqual(result['coverage']['complete'], True)
        self.assertEqual(self.call('GET', '/models?name=defect-head')['weights'], [10.0, 2.0])
        self.assertEqual(self.call('GET', '/history?name=defect-head'), [])

    def test_conflicting_resend_is_refused(self):
        frame = fixture('complete-packets.json')['packets'][0]
        altered = json.loads(json.dumps(frame))
        altered['words'] = '00' * len(bytes.fromhex(altered['words']))
        conflict = self.call(
            'POST', '/preview', {'window': 'belt-42', 'packets': [frame, altered]}, expected=400,
        )
        self.assertIn('conflicting', conflict['error'])
        resend = self.call('POST', '/preview', {'window': 'belt-42', 'packets': [frame, frame]})
        self.assertEqual(resend['mass']['tokens'], 2)

    def test_out_of_range_ordinal_gets_its_own_status(self):
        frame = dict(fixture('complete-packets.json')['packets'][1], ordinal=1)
        result = self.call('POST', '/preview', {'window': 'belt-42', 'packets': [frame]})
        self.assertEqual(result['coverage']['rejected'], [
            {'worker': 'cold-conveyor', 'ordinal': 1, 'reason': 'ordinal-outside-allocation'},
        ])

    def test_equal_evidence_through_different_batching(self):
        ticket = Ticket('east-conveyor', 2, 2)
        rows = [(8, 0), (0, 0), (8, 0)]
        base = fixture('belt-42.json')
        east = [record for record in base['roster'] if record['worker'] == 'east-conveyor']
        for size in (1, 2, 3):
            with self.subTest(size=size):
                frames = list(frame_batches(ticket, rows, 2, size, align=4))
                key = f'belt-batch-{size}'
                roster = [dict(east[0], fragments=len(frames))]
                self.call('POST', '/windows', {**base, 'window': key, 'roster': roster})
                preview = self.call('POST', '/preview', {'window': key, 'packets': frames[::-1]})
                self.assertEqual(preview['mass']['tokens'], 3)
                self.assertEqual(preview['mass'], {'tokens': 3, 'sums': [[4, 1], [0, 1]]})
                self.assertTrue(preview['coverage']['complete'])


if __name__ == '__main__':
    unittest.main()
