from dataclasses import replace
from random import Random

from ..capture.contracts import Ticket, integer
from ..capture.service import frame_batches


FIXED_WORKERS = (Ticket('east-conveyor', 2, 2), Ticket('cold-conveyor', 4, -1))


def parameters(size, seed):
    return integer(size, 'size', 1, 100_000), integer(seed, 'seed', 0, 2**32 - 1)


def window_for(key, workers, frame_groups, *, base=0, width=2):
    return {
        'window': key, 'model': 'defect-head', 'base': base, 'width': width,
        'rate': 0.25, 'max_norm': 10.0,
        'roster': [
            {'worker': worker.worker, 'scale': worker.scale, 'revision': worker.revision, 'fragments': len(frames)}
            for worker, frames in zip(workers, frame_groups)
        ],
    }


def conveyor_window(key='belt-42', revision=4, base=0):
    east, cold = FIXED_WORKERS
    rows_east = [(8, 0), None, (8, 0)]
    rows_cold = [(4, 0)]
    east_frames = list(frame_batches(east, rows_east, 2, 3, 4))
    cold_frames = list(frame_batches(replace(cold, revision=revision), rows_cold, 2, 1, 4))
    groups = (east_frames, cold_frames)
    return window_for(key, FIXED_WORKERS, groups, base=base), east_frames + cold_frames


def workload(size, seed, width=2):
    random = Random(seed)
    return [tuple(random.randrange(-100, 101) for _ in range(width)) for _ in range(size)]
