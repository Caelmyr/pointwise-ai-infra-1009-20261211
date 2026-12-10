from dataclasses import dataclass
import json
from urllib.parse import parse_qs, urlsplit


@dataclass(frozen=True)
class Request:
    method: str
    path: str
    query: dict
    body: dict

    @classmethod
    def parse(cls, method, target, body):
        parts = urlsplit(target)
        query = parse_qs(parts.query, keep_blank_values=True, max_num_fields=16)
        if any(len(values) != 1 for values in query.values()):
            raise ValueError('duplicate query parameter')
        if not isinstance(body, dict):
            raise ValueError('expected a JSON object')
        return cls(method, parts.path, {key: values[0] for key, values in query.items()}, body)

    def number(self, key, default):
        value = self.query.get(key)
        if value is None:
            return default
        if not value.isascii() or not value.isdigit() or len(value) > 16:
            raise ValueError(f'{key} must be a positive decimal integer')
        return int(value)


def read_json(stream, length):
    try:
        size = int(length or 0)
    except ValueError as exc:
        raise ValueError('invalid content length') from exc
    if not 0 <= size <= 16 * 1024 * 1024:
        raise ValueError('request body exceeds 16 MiB')
    if not size:
        return {}
    payload = stream.read(size)
    if len(payload) != size:
        raise ValueError('truncated request body')
    try:
        return json.loads(payload)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError('invalid JSON body') from exc


def error_reply(message, field=None):
    result = {"error": message}
    if field is not None:
        result["field"] = field
    return result

def response_body(reply):
    return json.dumps(reply, allow_nan=False, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


def content_headers(code, reply, encoded):
    headers = {
        'Content-Type': 'application/json; charset=utf-8',
        'Content-Length': str(len(encoded)),
        'Cache-Control': 'no-store',
    }
    if code == 405:
        headers['Allow'] = ', '.join(reply['allow'])
    if code == 503:
        headers['Retry-After'] = '1'
    return headers
