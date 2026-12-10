import math
import time
import tracemalloc


def percentile(values, percentile_value):
    if not values or not 0 < percentile_value <= 1:
        raise ValueError('expected observations and a percentile in (0, 1]')
    return sorted(values)[math.ceil(percentile_value * len(values)) - 1]


def measure(operation, units, repetitions):
    if not 1 <= repetitions <= 100 or units <= 0:
        raise ValueError('timed measurements need positive units and 1 to 100 passes')
    durations = []
    already_tracing = tracemalloc.is_tracing()
    if not already_tracing:
        tracemalloc.start()
    try:
        for _ in range(repetitions):
            started = time.perf_counter()
            result = operation()
            durations.append(time.perf_counter() - started)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        if not already_tracing:
            tracemalloc.stop()
    return {
        'passes': repetitions, 'units': units, 'peak_bytes': peak,
        'p95_ms': percentile(durations, 0.95) * 1000,
        'units_per_second': units * repetitions / max(1e-12, sum(durations)),
        'last': result,
    }


def compare_measurements(smaller, larger):
    first_size = smaller['units']
    second_size = larger['units']
    if second_size <= first_size:
        raise ValueError('the second measurement must cover more units')
    return {
        'size_ratio': second_size / first_size,
        'p95_ratio': larger['p95_ms'] / max(smaller['p95_ms'], 1e-9),
        'peak_ratio': larger['peak_bytes'] / max(smaller['peak_bytes'], 1),
        'p95_us_per_unit': [
            1000 * smaller['p95_ms'] / first_size,
            1000 * larger['p95_ms'] / second_size,
        ],
    }
