import hashlib
import json


def packet_evidence(window, packets):
    digest = hashlib.sha256()
    _feed(digest, window.document())
    for packet in packets:
        _feed(digest, (
            packet.ticket.worker, packet.ticket.revision, packet.ticket.scale,
            packet.ordinal, packet.tokens,
        ))
    return digest.hexdigest()


def _feed(digest, value):
    encoded = json.dumps(value, sort_keys=True, separators=(',', ':')).encode('ascii')
    digest.update(len(encoded).to_bytes(8, 'little'))
    digest.update(encoded)


def compare(left, right):
    roster_left = {record.ticket.worker: record.document() for record in left.window.roster}
    roster_right = {record.ticket.worker: record.document() for record in right.window.roster}
    names = set(roster_left) | set(roster_right)
    roster_changed = sorted(worker for worker in names if roster_left.get(worker) != roster_right.get(worker))
    count_left = left.by_rank
    count_right = right.by_rank
    membership = set(count_left) | set(count_right)
    return {
        'evidence_changed': left.evidence != right.evidence,
        'roster_changed': roster_changed,
        'rank_token_delta': {
            worker: count_right.get(worker, 0) - count_left.get(worker, 0)
            for worker in sorted(membership) if count_left.get(worker, 0) != count_right.get(worker, 0)
        },
    }


def fingerprint_report(drafts):
    """Group independently collected previews by their training evidence."""
    unique = {}
    for draft in drafts:
        identity = draft.evidence
        record = unique.get(identity)
        if record is None:
            unique[identity] = {
                'window': draft.window.key,
                'model': draft.window.model,
                'tokens': draft.mass.tokens,
                'complete': draft.coverage['complete'],
                'observations': 1,
            }
        else:
            record['observations'] += 1
    return unique
