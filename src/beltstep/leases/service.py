from collections import defaultdict

from ..capture.contracts import integer, label
from .book import Book
from .contracts import read_window


class Leases:
    def __init__(self, connection):
        self.connection = connection
        self.book = Book(connection)

    def open(self, document):
        return self.book.insert(read_window(document))

    def get(self, key):
        return self.book.lookup(label(key, 'window'))

    def record(self, key):
        return self.book.record(label(key, 'window'))

    def inspect(self, key):
        stored = self.record(key)
        return {**stored, 'window': stored['window'].document()}

    def list(self, model, since=0, limit=20):
        name = label(model, 'model')
        first = integer(since, 'since', 0, 2**53)
        count = integer(limit, 'limit', 1, 1000)
        entries = []
        for stored in self.book.recent(name, first, count):
            entries.append({
                **stored['window'].document(),
                'state': stored['state'],
                'style': stored['style'],
                'closed_at': stored['closed_at'],
                'disposition': stored['result'],
            })
        return entries

    def close_unapplied(self, key, model):
        return self.book.discard(label(key, 'window'), label(model, 'model'))

    def remember(self, key, accepted):
        self.book.arrive(label(key, 'window'), accepted)

    def pending(self, model):
        """Windows that have not delivered yet, newest base last."""
        name = label(model, 'model')
        return [
            {
                'window': stored['window'].key,
                'base': stored['window'].base,
                'state': stored['state'],
                'style': stored['style'],
            }
            for stored in self.book.pending(name)
        ]

    def arrived(self, key):
        window = self.get(key)
        return tuple(self.book.arrived(window.key, window.width))


def partition(window, packets):
    """Split decoded frames into eligible packets and a coverage report.

    A frame is eligible only when its lease (worker, revision, scale) matches
    the current allocation and its ordinal falls inside the allocated range.
    Padding bytes are never inspected, so arrival order, batching and padding
    contents cannot change the result.
    """
    allocations = {record.ticket.worker: record for record in window.roster}
    seen = defaultdict(set)
    rejected = []
    accepted = []
    for packet in packets:
        worker, ordinal = packet.key
        record = allocations.get(worker)
        if record is None:
            reason = 'unknown-worker'
        elif packet.ticket.revision != record.ticket.revision:
            # A lease that was reissued (or an older ticket) never enters the
            # window even when its decoded bytes happen to match the current one.
            reason = 'stale-lease'
        elif packet.ticket.scale != record.ticket.scale:
            reason = 'scale-mismatch'
        elif ordinal >= record.fragments:
            reason = 'ordinal-outside-allocation'
        else:
            seen[worker].add(ordinal)
            accepted.append(packet)
            continue
        rejected.append({'worker': worker, 'ordinal': ordinal, 'reason': reason})
    missing = {
        worker: sorted(set(range(record.fragments)) - seen[worker])
        for worker, record in allocations.items()
        if len(seen[worker]) < record.fragments
    }
    coverage = {'missing': missing, 'rejected': rejected, 'complete': not missing}
    return tuple(accepted), coverage


def reconcile(window, packets):
    _, coverage = partition(window, packets)
    return coverage


def allocation_changes(previous, current):
    before = {record.ticket.worker: record for record in previous.roster}
    after = {record.ticket.worker: record for record in current.roster}
    changes = {
        'added': sorted(after.keys() - before.keys()),
        'removed': sorted(before.keys() - after.keys()),
        'reissued': [],
        'resized': [],
        'base_changed': previous.base != current.base,
    }
    for worker in sorted(before.keys() & after.keys()):
        old, new = before[worker], after[worker]
        if old.ticket != new.ticket:
            changes['reissued'].append(worker)
        if old.fragments != new.fragments:
            changes['resized'].append(worker)
    return changes
