from .accumulator import Accumulator
from .contracts import Mass, from_ratio, ratio


def reduce_packets(packets, width):
    accumulator = Accumulator(width)
    for packet in packets:
        accumulator.add(packet)
    return accumulator.finish()


def rank_masses(packets, width):
    workers = {}
    for packet in packets:
        worker = packet.ticket.worker
        if worker not in workers:
            workers[worker] = Accumulator(width)
        workers[worker].add(packet)
    return {worker: accum.finish() for worker, accum in sorted(workers.items())}


def read_mass(data):
    if not isinstance(data, dict) or type(data.get('tokens')) is not int or data['tokens'] < 0:
        raise ValueError('mass must declare a nonnegative token count')
    if not isinstance(data.get('sums'), list) or not 1 <= len(data['sums']) <= 128:
        raise ValueError('mass must declare its gradient coordinates')
    sums = tuple(from_ratio(item) for item in data['sums'])
    if not data['tokens'] and any(sums):
        raise ValueError('empty mass must have zero coordinates')
    return Mass(data['tokens'], sums)


def comparison(left, right):
    if len(left.sums) != len(right.sums):
        raise ValueError('gradient widths differ')
    differences = tuple(a - b for a, b in zip(left.sums, right.sums))
    return {
        'equal': left == right,
        'token_delta': left.tokens - right.tokens,
        'numerator_difference': [ratio(value) for value in differences],
    }


def contribution_report(packets, width):
    """Identify ranks whose unsigned contribution is obscured by cancellation."""
    ranks = rank_masses(packets, width)
    magnitude = [0] * width
    totals = Mass.empty(width)
    for contribution in ranks.values():
        totals = totals.combine(contribution)
        for index, value in enumerate(contribution.sums):
            magnitude[index] += abs(value)
    shared = totals.mean()
    detail = {}
    for name, contribution in ranks.items():
        local = contribution.mean()
        share = None if totals.tokens == 0 else ratio(from_ratio([contribution.tokens, totals.tokens]))
        residual = None
        if local is not None and shared is not None:
            residual = [ratio(a - b) for a, b in zip(local, shared)]
        detail[name] = {'mass': contribution.document(), 'token_share': share, 'mean_residual': residual}
    return {
        'total': totals.document(),
        'rank_contributions': detail,
        'cancelled': [ratio(value - abs(total)) for value, total in zip(magnitude, totals.sums)],
    }


def combine_documents(records, width):
    if not isinstance(records, list):
        raise ValueError('expected an array of rank masses')
    combined = Mass.empty(width)
    for value in records:
        combined = combined.combine(read_mass(value))
    return combined.document()


def normalization_report(mass):
    mean = mass.mean()
    if mean is None:
        return {'tokens': 0, 'exact_mean': None, 'nonzero_coordinates': []}
    return {
        'tokens': mass.tokens,
        'exact_mean': [ratio(value) for value in mean],
        'nonzero_coordinates': [index for index, value in enumerate(mean) if value],
    }


def reconcile_masses(expected, observed):
    left, right = read_mass(expected), read_mass(observed)
    report = comparison(right, left)
    left_mean, right_mean = left.mean(), right.mean()
    if left_mean is None or right_mean is None:
        report['mean_residual'] = None
    else:
        report['mean_residual'] = [ratio(actual - wanted) for actual, wanted in zip(right_mean, left_mean)]
    return report
