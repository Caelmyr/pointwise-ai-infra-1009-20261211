import json
import sqlite3

from ..capture.contracts import Packet, Ticket
from .contracts import read_window

_SCHEMA = '''
CREATE TABLE IF NOT EXISTS windows (
    id TEXT PRIMARY KEY,
    model TEXT NOT NULL,
    base INTEGER NOT NULL,
    spec TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'open',
    style TEXT,
    result TEXT,
    closed_at TEXT
);
CREATE INDEX IF NOT EXISTS window_lookup ON windows (model, base, id);
CREATE TABLE IF NOT EXISTS window_frames (
    window TEXT NOT NULL,
    worker TEXT NOT NULL,
    revision INTEGER NOT NULL,
    scale INTEGER NOT NULL,
    ordinal INTEGER NOT NULL,
    slots INTEGER NOT NULL,
    tokens TEXT NOT NULL,
    PRIMARY KEY (window, worker, revision, scale, ordinal)
);
'''


class Book:
    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection
        connection.executescript(_SCHEMA)
        self._migrate()

    def _migrate(self):
        columns = {row[1] for row in self.connection.execute('PRAGMA table_info(windows)')}
        for name, declaration in (
            ('state', "TEXT NOT NULL DEFAULT 'open'"),
            ('style', 'TEXT'),
            ('result', 'TEXT'),
            ('closed_at', 'TEXT'),
        ):
            if name not in columns:
                self.connection.execute(f'ALTER TABLE windows ADD COLUMN {name} {declaration}')

    def insert(self, window):
        spec = json.dumps(window.document(), separators=(',', ':'), sort_keys=True)
        with self.connection:
            result = self.connection.execute(
                'INSERT OR IGNORE INTO windows(id, model, base, spec, state) VALUES (?, ?, ?, ?, ?)',
                (window.key, window.model, window.base, spec, 'open'),
            )
            if result.rowcount == 0 and self.lookup(window.key) != window:
                raise ValueError('window already exists with a different allocation')
        return window

    def lookup(self, key):
        row = self.connection.execute('SELECT spec FROM windows WHERE id=?', (key,)).fetchone()
        if row is None:
            raise KeyError(key)
        return read_window(json.loads(row[0]))

    def record(self, key):
        row = self.connection.execute(
            'SELECT spec, state, style, result, closed_at FROM windows WHERE id=?', (key,),
        ).fetchone()
        if row is None:
            raise KeyError(key)
        return {
            'window': read_window(json.loads(row[0])),
            'state': row[1],
            'style': row[2],
            'result': json.loads(row[3]) if row[3] is not None else None,
            'closed_at': row[4],
        }

    def pending(self, model):
        query = '''SELECT spec, state, style, result, closed_at FROM windows
                   WHERE model=? AND state!='filled' ORDER BY base, id'''
        for spec, state, style, result, closed_at in self.connection.execute(query, (model,)):
            yield {
                'window': read_window(json.loads(spec)),
                'state': state,
                'style': style,
                'result': json.loads(result) if result is not None else None,
                'closed_at': closed_at,
            }

    def recent(self, model, since, limit):
        query = '''SELECT spec, state, style, result, closed_at FROM windows
                   WHERE model=? AND base>=? ORDER BY base DESC, id LIMIT ?'''
        for spec, state, style, result, closed_at in self.connection.execute(query, (model, since, limit)):
            yield {
                'window': read_window(json.loads(spec)),
                'state': state,
                'style': style,
                'result': json.loads(result) if result is not None else None,
                'closed_at': closed_at,
            }

    def settle(self, key, state, style, result, closed_at):
        with self.connection:
            updated = self.connection.execute(
                'UPDATE windows SET state=?, style=?, result=?, closed_at=? WHERE id=? AND state!=?',
                (state, style, json.dumps(result, sort_keys=True), closed_at, key, 'filled'),
            ).rowcount
        return updated == 1

    def mark_filled(self, key, result):
        with self.connection:
            updated = self.connection.execute(
                'UPDATE windows SET state=?, result=? WHERE id=? AND state!=?',
                ('filled', json.dumps(result, sort_keys=True), key, 'filled'),
            ).rowcount
        return updated == 1

    def arrive(self, key, packets):
        """Remember eligible frame bytes so a later partial delivery can resume."""
        packets = list(packets)
        if not packets:
            return
        with self.connection:
            for packet in packets:
                ticket = packet.ticket
                row = self.connection.execute(
                    '''SELECT tokens FROM window_frames
                       WHERE window=? AND worker=? AND revision=? AND scale=? AND ordinal=?''',
                    (key, ticket.worker, ticket.revision, ticket.scale, packet.ordinal),
                ).fetchone()
                tokens = json.dumps(packet.tokens)
                if row is not None:
                    if row[0] != tokens:
                        raise ValueError(f'conflicting packet {(ticket.worker, packet.ordinal)}')
                    continue
                self.connection.execute(
                    'INSERT INTO window_frames VALUES (?, ?, ?, ?, ?, ?, ?)',
                    (key, ticket.worker, ticket.revision, ticket.scale, packet.ordinal,
                     packet.slots, tokens),
                )

    def arrived(self, key, width):
        query = '''SELECT worker, revision, scale, ordinal, slots, tokens
                   FROM window_frames WHERE window=?
                   ORDER BY worker, revision, scale, ordinal'''
        for worker, revision, scale, ordinal, slots, tokens in self.connection.execute(query, (key,)):
            yield Packet(Ticket(worker, revision, scale), ordinal, tuple(map(tuple, json.loads(tokens))), width, slots)

    def discard(self, key, model):
        with self.connection:
            result = self.connection.execute('DELETE FROM windows WHERE id=? AND model=?', (key, model))
        return result.rowcount == 1
