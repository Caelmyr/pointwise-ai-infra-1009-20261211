from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .application import Application
from .contracts import content_headers, read_json, response_body


def handler(application):
    class WireHandler(BaseHTTPRequestHandler):
        def handle_request(self):
            try:
                payload = read_json(self.rfile, self.headers.get('Content-Length'))
                code, reply = application.respond(self.command, self.path, payload)
            except ValueError as exc:
                code, reply = 400, {'error': str(exc)}
            encoded = response_body(reply)
            self.send_response(code)
            for name, value in content_headers(code, reply, encoded).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(encoded)

        def do_GET(self):
            self.handle_request()

        def do_POST(self):
            self.handle_request()

    return WireHandler


def serve(database, host, port):
    with ThreadingHTTPServer((host, port), handler(Application(database))) as server:
        server.serve_forever()
