from datetime import datetime, timezone

from ..capture.service import merge_packets, read_packets
from ..drafts.service import Drafts
from ..errors import StaleBase
from ..leases.service import partition

SUBMIT_COMPLETE = 'submit-complete'
HOLD_INCOMPLETE = 'hold-incomplete'
BEHAVIOURS = (SUBMIT_COMPLETE, HOLD_INCOMPLETE)

OPEN = 'open'
CLOSED = 'closed'
FILLED = 'filled'


def _timestamp():
    return datetime.now(timezone.utc).isoformat(timespec='microseconds')


def validate_behaviour(value):
    if value not in BEHAVIOURS:
        raise ValueError(f'close behaviour must be one of {SUBMIT_COMPLETE!r} or {HOLD_INCOMPLETE!r}')
    return value


class Settlement:
    """Explicit window closing and model delivery.

    Chosen product behaviour: ``submit-complete``. Closing a window submits
    every belt that has already delivered all of its allocated fragments, even
    when another belt is still waiting for a correction. Frames from a belt
    that is itself incomplete never enter that sum. The window then settles for
    good: one window yields at most one optimizer update and a later legal
    correction can only be recorded, never applied again.

    ``hold-incomplete`` is the alternative behaviour kept available per
    request: an incomplete close keeps the window open, leaves the model
    untouched, and lets a legal correction complete the same window later.

    The behaviour is echoed in the close result together with which belts were
    used, which are still missing, and whether the model moved.
    """

    def __init__(self, connection, leases, drafts, optimizer, behaviour=SUBMIT_COMPLETE):
        self.connection = connection
        self.leases = leases
        self.drafts = drafts
        self.optimizer = optimizer
        self.behaviour = validate_behaviour(behaviour)

    # -- explicit close -------------------------------------------------
    def close(self, request):
        if not isinstance(request, dict):
            raise ValueError('close request must be an object')
        meta = request.get('window')
        if isinstance(meta, dict):
            self.leases.open(meta)
            key = meta.get('window')
        else:
            key = meta
        behaviour = validate_behaviour(request.get('behaviour', self.behaviour))
        record = self.leases.record(key)
        window = record['window']
        settled = record['result'] or {}
        frames = request.get('packets') or []
        if record['state'] == FILLED or settled.get('applied') is not None:
            if not frames:
                return settled
            accepted, coverage = self._partition(
                window, self._with_arrived(key, window, frames), decoded=True,
            )
            if Drafts.build(window, accepted, coverage).evidence == settled.get('evidence'):
                return settled
            return self.resume(key, frames)
        if record['state'] == CLOSED and settled.get('applied') is None:
            # A settled window that never moved the model may still be closed
            # again with more evidence, but only by the same behaviour.
            behaviour = settled.get('behaviour', behaviour)
        elif record['state'] == OPEN and record['style'] is not None:
            # A held window keeps waiting under the behaviour it was closed with.
            behaviour = record['style']

        accepted, coverage = self._partition(
            window, self._with_arrived(key, window, frames), decoded=True,
        )
        self.leases.remember(key, accepted)
        if coverage['complete']:
            return self._deliver(key, window, accepted, coverage, behaviour)
        if behaviour == HOLD_INCOMPLETE:
            return self._hold(key, window, accepted, coverage)
        return self._deliver(key, window, accepted, coverage, behaviour)

    def _hold(self, key, window, accepted, coverage):
        draft = Drafts.build(window, accepted, coverage)
        result = self._report(
            key, window, draft, coverage, HOLD_INCOMPLETE, OPEN, 'holding', None,
            'window held open for outstanding belts; model unchanged',
        )
        self.leases.book.settle(key, OPEN, HOLD_INCOMPLETE, result, None)
        return result

    # -- correction after close ----------------------------------------
    def resume(self, key, frames):
        record = self.leases.record(key)
        window = record['window']
        state = record['state']
        if state == OPEN and record['style'] is None:
            raise ValueError('window is still open; send corrections through the window itself')
        accepted, coverage = self._partition(
            window, self._with_arrived(key, window, frames or []), decoded=True,
        )
        self.leases.remember(key, accepted)
        draft = Drafts.build(window, accepted, coverage)
        settled = record['result'] or {}
        if state == FILLED or settled.get('applied') is not None:
            if not coverage['complete']:
                return self._report(
                    key, window, draft, coverage, settled.get('behaviour', self.behaviour), FILLED,
                    'waiting', settled.get('applied'),
                    'correction does not yet cover every belt',
                )
            return self._report(
                key, window, draft, coverage, settled.get('behaviour', self.behaviour), FILLED,
                'late-correction', settled['applied'],
                'window already delivered; correction is recorded only',
            )
        if state == CLOSED:
            if not coverage['complete']:
                return self._report(
                    key, window, draft, coverage, settled.get('behaviour', self.behaviour), CLOSED,
                    'waiting', None, 'correction does not yet cover every belt',
                )
            head = self.optimizer.journal.load(window.model)
            if head.revision != window.base:
                return self._report(
                    key, window, draft, coverage, settled.get('behaviour', self.behaviour), CLOSED,
                    'lost-eligibility', None,
                    'model advanced past this window; correction cannot apply',
                )
            return self._fill(key, window, draft, coverage, settled)
        # A held window: only a fully covering correction completes it.
        if not coverage['complete']:
            return self._report(
                key, window, draft, coverage, HOLD_INCOMPLETE, OPEN, 'holding', None,
                'correction does not yet cover every belt; model unchanged',
            )
        return self._fill(key, window, draft, coverage, settled)

    def _fill(self, key, window, draft, coverage, settled):
        receipt = None
        status, detail, applied = 'not-applied', 'window has no numerical update', None
        if draft.mass.tokens:
            try:
                receipt = self.optimizer.apply(draft, request=draft.evidence)
            except StaleBase as exc:
                status, detail = 'stale-base', str(exc)
            except ValueError as exc:
                status, detail = 'not-applied', str(exc)
            else:
                applied, status = receipt['revision'], 'applied'
                detail = 'window delivered to the model'
        state = FILLED if applied is not None else CLOSED
        result = self._report(
            key, window, draft, coverage, settled.get('behaviour', self.behaviour), state,
            status, applied, detail,
        )
        if receipt is not None:
            result['receipt'] = receipt
        result['filled_at'] = _timestamp()
        if applied is not None:
            self.leases.book.mark_filled(key, result)
        return result

    # -- delivery ------------------------------------------------------
    def _deliver(self, key, window, accepted, coverage, behaviour):
        ready = self._ready(window, coverage)
        receipt = None
        applied = None
        if not ready:
            status, detail = 'waiting', 'no belt is complete; nothing was submitted'
            numeric = Drafts.build(window, (), coverage)
        elif coverage['complete']:
            numeric = Drafts.build(window, accepted, coverage)
            if not numeric.mass.tokens:
                status, detail = 'empty', 'window has no valid training tokens; model left unchanged'
            else:
                status, detail = 'applied', 'window delivered to the model'
        else:
            # Only fully covered belts enter a partial submission.
            chosen = tuple(packet for packet in accepted if packet.ticket.worker in ready)
            numeric = Drafts.build(window, chosen, {**coverage, 'complete': True})
            if not numeric.mass.tokens:
                status, detail = 'empty', 'complete belts carry no valid training tokens; model left unchanged'
            else:
                status, detail = 'not-applied', 'window was not delivered'
        if numeric.mass.tokens:
            try:
                receipt = self.optimizer.apply(numeric, request=numeric.evidence)
            except StaleBase as exc:
                status, detail = 'stale-base', str(exc)
            except ValueError as exc:
                status, detail = 'not-applied', str(exc)
            else:
                applied, status = receipt['revision'], 'applied'
                detail = 'window delivered to the model'
        state = FILLED if applied is not None else CLOSED
        result = self._report(
            key, window, numeric, coverage, behaviour, state, status, applied, detail,
        )
        if receipt is not None:
            result['receipt'] = receipt
        result['closed_at'] = _timestamp()
        self.leases.book.settle(key, state, behaviour, result, result['closed_at'])
        return result

    # -- shared --------------------------------------------------------
    def _partition(self, window, frames, decoded=False):
        if not isinstance(frames, (list, tuple)):
            raise ValueError('packets must be an array of frames')
        packets = list(frames) if decoded else read_packets(list(frames), window.width)
        return partition(window, packets)

    def _with_arrived(self, key, window, frames):
        """Combine previously stored eligible frames with this delivery."""
        delivered = read_packets(list(frames), window.width)
        return merge_packets(self.leases.arrived(key) + delivered)

    def _report(self, key, window, draft, coverage, behaviour, state, status, applied, detail):
        missing = {
            record.ticket.worker: coverage['missing'].get(record.ticket.worker, [])
            for record in window.roster
        }
        return {
            'window': key,
            'model': window.model,
            'base': window.base,
            'state': state,
            'behaviour': behaviour,
            'status': status,
            'detail': detail,
            'applied': applied,
            'belts': {
                'used': [worker for worker, gaps in missing.items() if not gaps],
                'waiting': [
                    {'worker': worker, 'missing': gaps}
                    for worker, gaps in missing.items() if gaps
                ],
            },
            'coverage': coverage,
            'evidence': draft.evidence,
            'tokens': draft.mass.tokens,
        }

    @staticmethod
    def _ready(window, coverage):
        missing = coverage['missing']
        return [
            record.ticket.worker for record in window.roster
            if not missing.get(record.ticket.worker, [])
        ]


def read_behaviour(environment, default=SUBMIT_COMPLETE):
    return validate_behaviour(environment.get('BELTSTEP_CLOSE_BEHAVIOUR', default))
