from collections import defaultdict

from ..capture.contracts import integer, label
from .book import Book
from .contracts import read_window


class Leases:
    def __init__(self, connection):
        self.book = Book(connection)

    def open(self, document):
        return self.book.insert(read_window(document))

    def get(self, key):
        return self.book.lookup(label(key, 'window'))

    def list(self, model, since=0, limit=20):
        name = label(model, 'model')
        first = integer(since, 'since', 0, 2**53)
        count = integer(limit, 'limit', 1, 1000)
        return [window.document() for window in self.book.recent(name, first, count)]

    def close_unapplied(self, key, model):
        return self.book.discard(label(key, 'window'), label(model, 'model'))


def reconcile(window, packets):
    allocations = {record.ticket.worker: record for record in window.roster}
    seen = defaultdict(set)
    rejected = []
    for packet in packets:
        worker, ordinal = packet.key
        record = allocations.get(worker)
        if record is None:
            reason = 'unknown-worker'
        elif packet.ticket != record.ticket:
            reason = 'ticket-mismatch'
        elif ordinal >= record.fragments:
            reason = 'ordinal-outside-allocation'
        else:
            seen[worker].add(ordinal)
            continue
        rejected.append({'worker': worker, 'ordinal': ordinal, 'reason': reason})
    missing = {
        worker: sorted(set(range(record.fragments)) - seen[worker])
        for worker, record in allocations.items()
        if len(seen[worker]) < record.fragments
    }
    return {'missing': missing, 'rejected': rejected, 'complete': not missing and not rejected}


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
