import json
import sqlite3

from .contracts import read_window

_SCHEMA = '''
CREATE TABLE IF NOT EXISTS windows (
    id TEXT PRIMARY KEY,
    model TEXT NOT NULL,
    base INTEGER NOT NULL,
    spec TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS window_lookup ON windows (model, base, id);
'''


class Book:
    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection
        connection.executescript(_SCHEMA)

    def insert(self, window):
        spec = json.dumps(window.document(), separators=(',', ':'), sort_keys=True)
        with self.connection:
            result = self.connection.execute(
                'INSERT OR IGNORE INTO windows(id, model, base, spec) VALUES (?, ?, ?, ?)',
                (window.key, window.model, window.base, spec),
            )
            if result.rowcount == 0 and self.lookup(window.key) != window:
                raise ValueError('window already exists with a different allocation')
        return window

    def lookup(self, key):
        row = self.connection.execute('SELECT spec FROM windows WHERE id=?', (key,)).fetchone()
        if row is None:
            raise KeyError(key)
        return read_window(json.loads(row[0]))

    def recent(self, model, since, limit):
        query = '''SELECT spec FROM windows WHERE model=? AND base>=?
                   ORDER BY base DESC, id LIMIT ?'''
        for (spec,) in self.connection.execute(query, (model, since, limit)):
            yield read_window(json.loads(spec))

    def discard(self, key, model):
        with self.connection:
            result = self.connection.execute('DELETE FROM windows WHERE id=? AND model=?', (key, model))
        return result.rowcount == 1
