from contextlib import closing
import sqlite3

from ..capture.service import inspect_frames
from ..mass.service import combine_documents
from ..limiter.service import projected_cost
from ..drafts.service import Drafts
from ..leases.service import Leases
from ..optimizer.service import Optimizer
from .contracts import Request, error_reply


class Application:
    def __init__(self, database):
        self.database = database

    def respond(self, method, target, body):
        try:
            request = Request.parse(method, target, body)
            with closing(sqlite3.connect(self.database, timeout=4)) as conn:
                conn.execute('PRAGMA journal_mode=WAL')
                return self.route(request, conn)
        except KeyError as exc:
            return 404, error_reply(str(exc))
        except (ValueError, OverflowError) as exc:
            return 400, error_reply(str(exc))
        except sqlite3.OperationalError as exc:
            if 'locked' not in str(exc).lower():
                raise
            return 503, {'error': 'training database is busy'}

    @staticmethod
    def route(request, connection):
        leases = Leases(connection)
        drafts = Drafts(leases)
        optimizer = Optimizer(connection)
        body = request.body
        query = request.query
        handlers = {
            ('GET', '/healthz'): lambda: {'status': 'ok'},
            ('GET', '/routes'): lambda: sorted(f'{method} {path}' for method, path in handlers),
            ('POST', '/models'): lambda: optimizer.initialize(body),
            ('GET', '/models'): lambda: optimizer.state(query.get('name')),
            ('GET', '/history'): lambda: optimizer.history(query.get('name'), request.number('since', 1), request.number('limit', 20), query.get('window')),
            ('POST', '/windows'): lambda: leases.open(body).document(),
            ('GET', '/windows'): lambda: leases.list(query.get('name'), request.number('since', 0), request.number('limit', 20)),
            ('POST', '/preview'): lambda: drafts.preview_document(body),
            ('POST', '/diagnostics'): lambda: drafts.diagnostics(body),
            ('POST', '/rank-comparison'): lambda: drafts.rank_comparison(body),
            ('POST', '/verify'): lambda: drafts.verify(body, body.get('evidence')),
            ('POST', '/score'): lambda: optimizer.score(body.get('model'), body.get('features')),
            ('POST', '/frames/inspect'): lambda: inspect_frames(body.get('packets'), body.get('width')),
            ('POST', '/gradients/merge'): lambda: combine_documents(body.get('masses'), body.get('width')),
            ('POST', '/gradients/budget'): lambda: projected_cost(body.get('values'), body.get('reference'), body.get('blocks'), body.get('limit')),
            ('POST', '/compare'): lambda: drafts.compare_document(body),
            ('POST', '/apply'): lambda: optimizer.apply(drafts.preview(body.get('window'), body.get('packets'))),
        }
        action = handlers.get((request.method, request.path))
        if action is None:
            allowed = sorted(method for method, path in handlers if path == request.path)
            if allowed:
                return 405, {'error': 'method not allowed', 'allow': allowed}
            return 404, {'error': 'unknown route'}
        return 200, action()
