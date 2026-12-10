import json

from .contracts import Head

_SCHEMA = '''
CREATE TABLE IF NOT EXISTS heads (
    name TEXT PRIMARY KEY,
    revision INTEGER NOT NULL,
    weights TEXT NOT NULL,
    velocity TEXT NOT NULL,
    momentum REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS steps (
    model TEXT NOT NULL REFERENCES heads(name),
    revision INTEGER NOT NULL,
    window TEXT NOT NULL,
    evidence TEXT NOT NULL,
    report TEXT NOT NULL,
    PRIMARY KEY (model, revision)
);
CREATE INDEX IF NOT EXISTS steps_window ON steps (model, window, revision);
'''


class Journal:
    def __init__(self, database):
        self.connection = database
        self.connection.execute('PRAGMA foreign_keys=ON')
        self.connection.executescript(_SCHEMA)

    def create(self, head):
        with self.connection:
            self.connection.execute(
                'INSERT OR IGNORE INTO heads VALUES (?, ?, ?, ?, ?)',
                (head.name, head.revision, json.dumps(head.weights), json.dumps(head.velocity), head.momentum),
            )
            return self.load(head.name)

    def load(self, name):
        row = self.connection.execute('SELECT * FROM heads WHERE name=?', (name,)).fetchone()
        if row is None:
            raise KeyError(name)
        name, revision, weights, velocity, momentum = row
        return Head(name, revision, tuple(json.loads(weights)), tuple(json.loads(velocity)), momentum)

    def install(self, after, window, evidence, request, report):
        """Advance the head and record its step inside the caller's transaction."""
        self.connection.execute(
            'UPDATE heads SET revision=?, weights=?, velocity=? WHERE name=?',
            (after.revision, json.dumps(after.weights), json.dumps(after.velocity), after.name),
        )
        self.connection.execute(
            'INSERT INTO steps VALUES (?, ?, ?, ?, ?)',
            (after.name, after.revision, window, evidence, json.dumps(report, allow_nan=False)),
        )

    def save(self, head, window, evidence, report):
        self.connection.execute(
            'UPDATE heads SET revision=?, weights=?, velocity=? WHERE name=?',
            (head.revision, json.dumps(head.weights), json.dumps(head.velocity), head.name),
        )
        self.connection.execute(
            'INSERT INTO steps VALUES (?, ?, ?, ?, ?)',
            (head.name, head.revision, window, evidence, json.dumps(report, allow_nan=False)),
        )

    def step(self, name, revision):
        row = self.connection.execute(
            'SELECT report FROM steps WHERE model=? AND revision=?', (name, revision),
        ).fetchone()
        return json.loads(row[0]) if row is not None else None

    def history(self, name, since, limit, window=None):
        filters = 'model=? AND revision>=?'
        parameters = [name, since]
        if window is not None:
            filters += ' AND window=?'
            parameters.append(window)
        parameters.append(limit)
        rows = self.connection.execute(
            f'SELECT report FROM steps WHERE {filters} ORDER BY revision DESC LIMIT ?', parameters,
        )
        return [json.loads(record[0]) for record in rows]
