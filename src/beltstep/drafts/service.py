from ..capture.service import packet_counts, read_packets
from ..leases.service import allocation_changes, reconcile
from ..limiter.service import compare_vectors, limit_mean
from ..mass.service import comparison, contribution_report, normalization_report, reduce_packets
from .contracts import Draft
from .evidence import compare, packet_evidence


class Drafts:
    def __init__(self, leases):
        self.leases = leases

    def preview(self, key, frames):
        window, accepted, allocation = self._evidence(key, frames)
        mass = reduce_packets(accepted, window.width)
        limited = limit_mean(mass, window.max_norm)
        return Draft(window, mass, limited, allocation, packet_evidence(window, accepted), packet_counts(accepted))

    def _evidence(self, key, frames):
        window = self.leases.get(key)
        packets = read_packets(frames, window.width)
        allocation = reconcile(window, packets)
        rejected = {(record['worker'], record['ordinal']) for record in allocation['rejected']}
        accepted = tuple(packet for packet in packets if packet.key not in rejected)
        return window, accepted, allocation

    def compare(self, before_key, before_frames, after_key, after_frames):
        before = self.preview(before_key, before_frames)
        after = self.preview(after_key, after_frames)
        numeric = comparison(after.mass, before.mass)
        report = compare(before, after)
        clipped = None
        if after.limited is not None and before.limited is not None:
            clipped = compare_vectors(after.limited.values, before.limited.values, after.window.max_norm)
        return {
            'before': before.document(), 'after': after.document(),
            'allocation': allocation_changes(before.window, after.window),
            'numeric': numeric, 'changes': report, 'clipped': clipped,
        }

    def preview_document(self, request):
        if not isinstance(request, dict):
            raise ValueError('draft request must be an object')
        return self.preview(request.get('window'), request.get('packets')).document()

    def compare_document(self, request):
        if not isinstance(request, dict) or not all(isinstance(request.get(key), dict) for key in ('before', 'after')):
            raise ValueError('expected two draft specifications')
        before = request['before']
        after = request['after']
        return self.compare(before.get('window'), before.get('packets'), after.get('window'), after.get('packets'))

    def diagnostics(self, request):
        if not isinstance(request, dict):
            raise ValueError('diagnostics request must be an object')
        key = request.get('window')
        frames = request.get('packets')
        window, accepted, coverage = self._evidence(key, frames)
        report = contribution_report(accepted, window.width)
        return {
            'window': key, 'coverage': coverage, 'contributions': report,
            'mean': normalization_report(reduce_packets(accepted, window.width)),
            'budget': window.max_norm,
        }

    def verify(self, request, evidence):
        draft = self.preview(request.get('window'), request.get('packets'))
        return {
            'matches': draft.evidence == evidence,
            'complete': draft.coverage['complete'],
            'evidence': draft.evidence,
            'window': draft.window.key,
            'tokens': draft.mass.tokens,
        }

    def rank_comparison(self, request):
        if not isinstance(request, dict):
            raise ValueError('rank comparison request must be an object')
        window, accepted, coverage = self._evidence(request.get('window'), request.get('packets'))
        from ..mass.service import rank_masses

        per_worker = rank_masses(accepted, window.width)
        overall = reduce_packets(accepted, window.width)
        full = limit_mean(overall, window.max_norm)
        detail = []
        for record in window.roster:
            worker = record.ticket.worker
            candidate = per_worker.get(worker)
            if candidate is None:
                detail.append({'worker': worker, 'status': 'unobserved'})
                continue
            local = limit_mean(candidate, window.max_norm)
            if local is None:
                detail.append({'worker': worker, 'status': 'empty'})
                continue
            comparison = compare_vectors(local.values, full.values, window.max_norm)
            detail.append({
                'worker': worker,
                'status': 'observed',
                'local_tokens': candidate.tokens,
                'distance_from_window': comparison['distance'],
                'cosine_to_window': comparison['cosine'],
                'rank_norm': local.norm,
            })
        return {'window': window.key, 'coverage': coverage, 'tokens': overall.tokens, 'ranks': detail}
