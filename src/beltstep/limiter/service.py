from .contracts import threshold, vector
from .norms import angle, clip, norm


def limit_mean(mass, maximum):
    threshold(maximum)
    mean = mass.mean()
    if mean is None:
        return None
    return clip(tuple(float(value) for value in mean), maximum)


def compare_vectors(current, reference, maximum):
    comparison = clip(current, maximum)
    baseline = clip(reference, maximum)
    if len(comparison.values) != len(baseline.values):
        raise ValueError('candidate and reference widths differ')
    delta = tuple(a - b for a, b in zip(comparison.values, baseline.values))
    size, shape = norm(delta)
    return {
        'current': comparison.document(), 'reference': baseline.document(),
        'cosine': angle(comparison.values, baseline.values), 'distance': size * shape,
    }


def coordinate_groups(values, partitions):
    values = vector(values)
    if not isinstance(partitions, list) or not partitions:
        raise ValueError('coordinate partitions must be a nonempty array')
    offset = 0
    groups = []
    for count in partitions:
        if type(count) is not int or count <= 0 or offset + count > len(values):
            raise ValueError('coordinate partition falls outside the gradient')
        size, shape = norm(values[offset:offset + count])
        groups.append({'start': offset, 'end': offset + count, 'norm': size * shape})
        offset += count
    if offset != len(values):
        raise ValueError('coordinate partitions do not cover the gradient')
    return groups


def projected_cost(values, reference, partitions, maximum):
    """Report how the global clip budget is shared by parameter blocks."""
    limited = clip(values, maximum)
    before = coordinate_groups(values, partitions)
    after = coordinate_groups(limited.values, partitions)
    baseline = coordinate_groups(reference, partitions)
    return {
        'overall': limited.document(),
        'blocks': [
            {
                'start': raw['start'],
                'end': raw['end'],
                'raw_norm': raw['norm'],
                'limited_norm': clipped['norm'],
                'reference_norm': prior['norm'],
                'retained_norm': clipped['norm'] / raw['norm'] if raw['norm'] else None,
            }
            for raw, clipped, prior in zip(before, after, baseline)
        ],
    }


def projection_residual(values, projected, maximum):
    expected = clip(values, maximum)
    observed = vector(projected)
    if len(expected.values) != len(observed):
        raise ValueError('projection width differs from expected gradient')
    residual = tuple(right - left for left, right in zip(expected.values, observed))
    reported_size, reported_shape = norm(observed)
    return {
        'within_budget': reported_size * reported_shape <= maximum,
        'residual': list(residual),
        'max_error': max(map(abs, residual)),
        'expected_factor': expected.factor,
    }


def block_comparison(left, right, partitions):
    if len(left) != len(right):
        raise ValueError('parameter blocks differ in width')
    current = coordinate_groups(left, partitions)
    reference = coordinate_groups(right, partitions)
    blocks = []
    for active, previous in zip(current, reference):
        a, b = active['start'], active['end']
        blocks.append({
            'start': a, 'end': b, 'current_norm': active['norm'], 'reference_norm': previous['norm'],
            'delta_norm': active['norm'] - previous['norm'], 'cosine': angle(left[a:b], right[a:b]),
        })
    return blocks
