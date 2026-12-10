import json

_SCHEMA = '''
CREATE TABLE IF NOT EXISTS head_commits (
    model TEXT NOT NULL REFERENCES heads(name),
    window TEXT NOT NULL,
    base INTEGER NOT NULL,
    evidence TEXT NOT NULL,
    request TEXT NOT NULL,
    revision INTEGER NOT NULL,
    report TEXT NOT NULL,
    PRIMARY KEY (model, window)
);
CREATE INDEX IF NOT EXISTS head_commit_request ON head_commits (model, request);
'''


class Commits:
    """Durable receipts for the single delivery each window may make."""

    def __init__(self, connection):
        self.connection = connection
        self.connection.executescript(_SCHEMA)

    def receipt(self, model, window):
        row = self.connection.execute(
            'SELECT report FROM head_commits WHERE model=? AND window=?', (model, window),
        ).fetchone()
        return json.loads(row[0]) if row is not None else None

    def find(self, model, request):
        row = self.connection.execute(
            'SELECT report FROM head_commits WHERE model=? AND request=?', (model, request),
        ).fetchone()
        return json.loads(row[0]) if row is not None else None

    def remember(self, model, window, base, evidence, request, revision, report):
        self.connection.execute(
            'INSERT INTO head_commits VALUES (?, ?, ?, ?, ?, ?, ?)',
            (model, window, base, evidence, request, revision, json.dumps(report, allow_nan=False)),
        )
