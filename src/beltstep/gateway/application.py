from contextlib import closing
import os
import sqlite3

from ..capture.service import inspect_frames
from ..capture.contracts import label
from ..mass.service import combine_documents
from ..limiter.service import projected_cost
from ..drafts.service import Drafts
from ..leases.service import Leases
from ..optimizer.service import Optimizer
from ..settlement.service import Settlement, read_behaviour
from .contracts import Request, error_reply


class Application:
    def __init__(self, database, behaviour=None):
        self.database = database
        self.behaviour = behaviour if behaviour is not None else read_behaviour(os.environ)

    def respond(self, method, target, body):
        try:
            request = Request.parse(method, target, body)
            with closing(sqlite3.connect(self.database, timeout=4)) as conn:
                conn.execute('PRAGMA journal_mode=WAL')
                return self.route(request, conn, self.behaviour)
        except KeyError as exc:
            return 404, error_reply(str(exc))
        except (ValueError, OverflowError) as exc:
            return 400, error_reply(str(exc))
        except sqlite3.OperationalError as exc:
            if 'locked' not in str(exc).lower():
                raise
            return 503, {'error': 'training database is busy'}

    @staticmethod
    def route(request, connection, behaviour=None):
        leases = Leases(connection)
        drafts = Drafts(leases)
        optimizer = Optimizer(connection)
        settlement = Settlement(connection, leases, drafts, optimizer, behaviour or read_behaviour(os.environ))
        body = request.body
        query = request.query
        handlers = {
            ('GET', '/healthz'): lambda: {'status': 'ok'},
            ('GET', '/routes'): lambda: sorted(f'{method} {path}' for method, path in handlers),
            ('POST', '/models'): lambda: optimizer.initialize(body),
            ('GET', '/models'): lambda: _model(optimizer, leases, query.get('name'), query.get('pending') is not None),
            ('GET', '/receipt'): lambda: optimizer.receipt(query.get('name'), query.get('window')),
            ('GET', '/history'): lambda: _history(optimizer, leases, request, query),
            ('POST', '/windows'): lambda: leases.open(body).document(),
            ('GET', '/windows'): lambda: leases.list(query.get('name'), request.number('since', 0), request.number('limit', 20)),
            ('GET', '/window'): lambda: leases.inspect(query.get('window')),
            ('POST', '/preview'): lambda: drafts.preview_document(body),
            ('POST', '/diagnostics'): lambda: drafts.diagnostics(body),
            ('POST', '/rank-comparison'): lambda: drafts.rank_comparison(body),
            ('POST', '/verify'): lambda: drafts.verify(body, body.get('evidence')),
            ('POST', '/score'): lambda: optimizer.score(body.get('model'), body.get('features')),
            ('POST', '/frames/inspect'): lambda: inspect_frames(body.get('packets'), body.get('width')),
            ('POST', '/gradients/merge'): lambda: combine_documents(body.get('masses'), body.get('width')),
            ('POST', '/gradients/budget'): lambda: projected_cost(body.get('values'), body.get('reference'), body.get('blocks'), body.get('limit')),
            ('POST', '/compare'): lambda: drafts.compare_document(body),
            ('POST', '/close'): lambda: settlement.close(body),
            ('POST', '/resume'): lambda: settlement.resume(body.get('window'), (body.get('packets') or [])),
            ('POST', '/apply'): lambda: _apply(optimizer, drafts, body),
        }
        action = handlers.get((request.method, request.path))
        if action is None:
            allowed = sorted(method for method, path in handlers if path == request.path)
            if allowed:
                return 405, {'error': 'method not allowed', 'allow': allowed}
            return 404, {'error': 'unknown route'}
        return 200, action()


def _apply(optimizer, drafts, body):
    draft = drafts.preview(body.get('window'), body.get('packets'))
    delivery = body.get('delivery')
    if delivery is not None:
        delivery = label(delivery, 'delivery')
    return optimizer.apply(draft, request=delivery)


def _model(optimizer, leases, name, pending=False):
    state = optimizer.state(name)
    if not pending:
        return state
    windows = leases.pending(label(name, 'model'))
    flagged = [
        {**entry, 'stale': entry['base'] != state['revision']}
        for entry in windows
    ]
    return {**state, 'pending_windows': flagged}


def _pending(leases, model):
    return leases.pending(model)


def _history(optimizer, leases, request, query):
    name = query.get('name')
    entries = optimizer.history(
        name, request.number('since', 1), request.number('limit', 20), query.get('window'),
    )
    if query.get('pending') is None:
        return entries
    state = optimizer.state(name)
    pending = [
        {**entry, 'stale': entry['base'] != state['revision']}
        for entry in leases.pending(label(name, 'model'))
    ]
    return {'steps': entries, 'pending_windows': pending}
