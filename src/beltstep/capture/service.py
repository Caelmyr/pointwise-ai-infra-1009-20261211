from collections import Counter
from typing import Iterable

from .contracts import Packet, Ticket
from .wire import pack, unpack


def read_packets(frames, width):
    if not isinstance(frames, list) or len(frames) > 4096:
        raise ValueError('packets must be an array of at most 4096 frames')
    return merge_packets(unpack(frame, width) for frame in frames)


def merge_packets(packets):
    """Fold repeatedly delivered frames together.

    A byte-identical resend under the same lease and ordinal is accepted once;
    two different tensors claiming the same current lease and ordinal are a
    conflict and are refused.
    """
    unique = {}
    for packet in packets:
        original = unique.get(packet.identity)
        if original is not None:
            if original.tokens != packet.tokens:
                raise ValueError(f'conflicting packet {packet.key}')
            continue
        unique[packet.identity] = packet
    return tuple(unique[identity] for identity in sorted(unique))


def frame_batches(ticket: Ticket, rows: Iterable, width: int, size: int, align: int = 1):
    if type(size) is not int or not 1 <= size <= 8192:
        raise ValueError('invalid batch size')
    if type(align) is not int or not 1 <= align <= 8192:
        raise ValueError('invalid alignment')
    batch = []
    ordinal = 0
    for row in rows:
        batch.append(row)
        if len(batch) == size:
            yield _aligned(ticket, ordinal, batch, width, align)
            ordinal += 1
            batch.clear()
    if batch:
        yield _aligned(ticket, ordinal, batch, width, align)


def _aligned(ticket, ordinal, rows, width, align):
    padding = (-len(rows)) % align
    return pack(ticket, ordinal, rows + [None] * padding, width)


def packet_counts(packets: Iterable[Packet]):
    counts = Counter()
    for packet in packets:
        counts[packet.ticket.worker] += len(packet.tokens)
    return dict(sorted(counts.items()))


def inspect_frames(frames, width):
    packets = read_packets(frames, width)
    workers = {}
    for packet in packets:
        usage = workers.setdefault(packet.ticket.worker, {'slots': 0, 'active': 0, 'fragments': []})
        usage['slots'] += packet.slots
        usage['active'] += len(packet.tokens)
        usage['fragments'].append(packet.ordinal)
    for usage in workers.values():
        usage['padding'] = usage['slots'] - usage['active']
    return {
        'received': len(frames),
        'unique': len(packets),
        'duplicates': len(frames) - len(packets),
        'workers': workers,
    }
