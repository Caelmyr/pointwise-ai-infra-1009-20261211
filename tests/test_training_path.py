from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from io import StringIO
from pathlib import Path
import json
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from beltstep.__main__ import cli
from beltstep.capture.contracts import Ticket
from beltstep.capture.service import frame_batches
from beltstep.capture.wire import pack
from beltstep.gateway.application import Application
from beltstep.lab.contracts import conveyor_window, window_for


class TestTrainingPath(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name) / 'head.sqlite3'
        self.app = Application(self.state)
        self.config = {'model': 'defect-head', 'weights': [10, 2], 'momentum': 0.5}
        self.call('POST', '/models', self.config)

    def call(self, method, path, body=None, expected=200):
        status, data = self.app.respond(method, path, {} if body is None else body)
        self.assertEqual(status, expected, data)
        return data

    def send_window(self, key, base=0):
        spec, packets = conveyor_window(key=key, base=base)
        self.call('POST', '/windows', spec)
        return {'window': key, 'packets': packets}

    def test_ticket_metadata_changes_preview_without_changing_words(self):
        correct = self.send_window('handover')
        stale_frames = correct['packets'][:1] + [dict(correct['packets'][1], revision=3)]
        mixed = {'window': 'handover', 'packets': stale_frames}
        before = self.call('POST', '/preview', mixed)
        after = self.call('POST', '/preview', correct)
        self.assertEqual(before['coverage']['rejected'], [
            {'ordinal': 0, 'reason': 'ticket-mismatch', 'worker': 'cold-conveyor'},
        ])
        self.assertEqual(before['mass'], {'sums': [[4, 1], [0, 1]], 'tokens': 2})
        self.assertEqual(after['mass'], {'sums': [[12, 1], [0, 1]], 'tokens': 3})
        divergence = self.call('POST', '/rank-comparison', correct)
        self.assertEqual([r['distance_from_window'] for r in divergence['ranks']], [4.0, 2.0])
        self.call('POST', '/apply', mixed, expected=400)
        self.assertEqual(self.call('GET', '/history?name=defect-head'), [])
        applied = self.call('POST', '/apply', correct)
        self.assertEqual(applied['head']['weights'], [9.0, 2.0])

    def test_equal_tokens_through_different_aligned_frame_sizes(self):
        rank = Ticket('west-line', 4, 1)
        rows = [(12, 0), (16, -4), None, (-4, 8), (0, 2), (8, 2)]
        results = []
        for batch_size in (1, 2, 7):
            with self.subTest(batch_size=batch_size):
                packets = list(frame_batches(rank, rows, 2, batch_size, align=8))
                key = f'west-{batch_size}'
                self.call('POST', '/windows', window_for(key, (rank,), (packets,)))
                self.assertEqual(sum(p['slots'] for p in packets), 8 * len(packets))
                preview = self.call('POST', '/preview', {'window': key, 'packets': packets[::-1]})
                results.append(preview)
        self.assertEqual([p['mass']['tokens'] for p in results], [5, 5, 5])
        self.assertEqual(results[0]['mass'], results[2]['mass'])
        self.assertEqual(results[0]['clip'], results[1]['clip'])

    def test_two_models_do_not_share_optimizer_history(self):
        alternate = dict(self.config, model='scratch-head', weights=[0, 3])
        self.call('POST', '/models', alternate)
        spec, packets = conveyor_window(key='scratch-window')
        spec['model'] = 'scratch-head'
        self.call('POST', '/windows', spec)
        applied = self.call('POST', '/apply', {'window': 'scratch-window', 'packets': packets})
        self.assertEqual(applied['head']['weights'], [-1, 3])
        self.assertEqual(self.call('GET', '/history?name=defect-head'), [])
        self.assertEqual(self.call('GET', '/models?name=defect-head')['weights'], [10, 2])

    def test_concurrent_distinct_base_steps_are_journalled_atomically(self):
        first = self.send_window('shifts-early')
        early_result = self.call('POST', '/apply', first)
        self.assertEqual(early_result['before'], 0)
        second = self.send_window('shifts-middle', base=1)
        documents = [second, {'model': 'defect-head', 'features': [[1, 0]]}]
        with ThreadPoolExecutor(max_workers=2) as pool:
            update = pool.submit(self.call, 'POST', '/apply', documents[0])
            query = pool.submit(self.call, 'POST', '/score', documents[1])
            result, score = update.result(), query.result()
        self.assertEqual(result['head']['revision'], 2)
        expected = 9.0 if score['revision'] == 1 else 7.5
        self.assertEqual(score['scores'], [expected])
        self.assertEqual(len(self.call('GET', '/history?name=defect-head')), 2)

    def test_broken_write_never_leaves_partial_weights_or_history(self):
        request = self.send_window('headspace')
        with closing(sqlite3.connect(self.state)) as connection:
            connection.execute("CREATE TRIGGER block_step BEFORE INSERT ON steps BEGIN SELECT RAISE(ABORT, 'locked-out'); END")
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'locked-out'):
            self.call('POST', '/apply', request)
        self.assertEqual(self.call('GET', '/history?name=defect-head'), [])
        state = self.call('GET', '/models?name=defect-head')
        self.assertEqual(state['weights'], self.config['weights'])
        self.assertEqual(state['velocity'], [0.0, 0.0])

    def test_budget_applies_to_model_input_not_raw_worker_frames(self):
        ticket = Ticket('norm-check', 2, 0)
        packet = pack(ticket, 0, [(12, 16), (12, 16)], 2)
        spec = window_for('norm-budget', (ticket,), ([packet],))
        spec['max_norm'] = 5
        self.call('POST', '/windows', spec)
        data = {'window': spec['window'], 'packets': [packet]}
        preview = self.call('POST', '/preview', data)
        self.assertEqual(preview['clip']['norm'], 20.0)
        self.assertEqual(preview['clip']['values'], [3.0, 4.0])
        applied = self.call('POST', '/apply', data)
        self.assertEqual(applied['head']['weights'], [9.25, 1.0])
        self.assertEqual(applied['gradient'], preview['clip']['values'])

    def test_apply_through_cli_and_check_via_second_cli_call(self):
        data = self.send_window('readback')
        request = Path(self.temp.name) / 'packets.json'
        request.write_text(json.dumps(data), encoding='utf-8')
        captures = []
        for arguments in (
            ['POST', '/apply', str(request)],
            ['GET', '/history?name=defect-head&window=readback'],
            ['GET', '/models?name=defect-head'],
        ):
            with patch('sys.stdout', new_callable=StringIO) as output:
                code = cli(['--db', str(self.state), 'request', *arguments])
                self.assertEqual(code, 0)
                captures.append(json.loads(output.getvalue()))
        receipt, history, model = captures
        self.assertEqual(history, [receipt])
        self.assertEqual(model, receipt['head'])
        self.assertEqual(receipt['gradient'], [4.0, 0.0])
