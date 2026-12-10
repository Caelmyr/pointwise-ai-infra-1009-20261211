from io import BytesIO
from pathlib import Path
import tempfile
import unittest

from beltstep.gateway.application import Application
from beltstep.gateway.contracts import Request, content_headers, read_json, response_body
from beltstep.lab.contracts import conveyor_window


class TestGateway(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.app = Application(Path(directory.name) / 'requests.sqlite3')

    def test_health_and_routes(self):
        self.assertEqual(self.app.respond('GET', '/healthz', {}), (200, {'status': 'ok'}))
        code, result = self.app.respond('GET', '/routes', {})
        self.assertEqual(code, 200)
        self.assertIn('POST /preview', result)
        self.assertIn('POST /apply', result)

    def test_bad_method_and_missing_resource(self):
        code, result = self.app.respond('GET', '/preview', {})
        self.assertEqual(code, 405)
        self.assertEqual(content_headers(code, result, response_body(result))['Allow'], 'POST')
        self.assertEqual(self.app.respond('GET', '/models?name=missing', {})[0], 404)

    def test_malformed_query_fails_before_lookup(self):
        self.assertEqual(self.app.respond('GET', '/windows?name=x&name=y', {})[0], 400)
        self.assertEqual(self.app.respond('GET', '/windows?name=x&limit=nan', {})[0], 400)
        self.assertEqual(Request.parse('GET', '/windows?limit=3', {}).number('limit', 1), 3)

    def test_read_json_length_contract(self):
        payload = b'{"a": 1}'
        self.assertEqual(read_json(BytesIO(payload), str(len(payload))), {'a': 1})
        for length in (-1, 100, 30_000_000):
            with self.subTest(length=length), self.assertRaises(ValueError):
                read_json(BytesIO(payload), str(length))

    def test_complete_request_path(self):
        spec, packets = conveyor_window()
        self.assertEqual(self.app.respond('POST', '/models', {'model': 'defect-head', 'weights': [0, 0]})[0], 200)
        self.assertEqual(self.app.respond('POST', '/windows', spec)[0], 200)
        document = {'window': spec['window'], 'packets': packets}
        self.assertEqual(self.app.respond('POST', '/preview', document)[1]['mass']['tokens'], 3)
        self.assertEqual(self.app.respond('POST', '/apply', document)[1]['head']['weights'], [-1, 0])
        self.assertEqual(self.app.respond('GET', '/history?name=defect-head', {})[1][0]['window'], 'belt-42')

    def test_empty_apply_keeps_initialized_weights(self):
        spec, _ = conveyor_window()
        self.app.respond('POST', '/models', {'model': 'defect-head', 'weights': [3, 4]})
        self.app.respond('POST', '/windows', spec)
        code, _ = self.app.respond('POST', '/apply', {'window': spec['window'], 'packets': []})
        self.assertEqual(code, 400)
        self.assertEqual(self.app.respond('GET', '/models?name=defect-head', {})[1]['weights'], [3, 4])

    def test_wire_response_uses_byte_length(self):
        reply = {'error': '分拣'}
        encoded = response_body(reply)
        self.assertEqual(content_headers(503, reply, encoded)['Content-Length'], str(len(encoded)))
        self.assertEqual(content_headers(503, reply, encoded)['Retry-After'], '1')
