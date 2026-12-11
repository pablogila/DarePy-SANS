"""Non-blocking clipping-overlap notices, independent of the GUI."""
from collections import defaultdict
import numpy as np



def trim_measured_curve(data, start=0, end=0):
    """Apply clipping to original bin positions, then discard invalid points."""
    data = np.asarray(data, dtype=float)
    if start < 0 or end < 0:
        raise ValueError('Skip counts must be non-negative.')
    stop = max(0, len(data) - end) if end else len(data)
    data = data[start:stop].copy()
    valid = np.isfinite(data[:, :3]).all(axis=1) & (data[:, 0] > 0) & (data[:, 1] > 0)
    data = data[valid]
    data[:, 2] = np.abs(data[:, 2])
    return data[np.argsort(data[:, 0])]


def review_diagnostics(analysis, rows, starts, ends):
    """Only report neighbouring distances with no common region after clipping."""
    from .merging_review import load_curve
    groups = defaultdict(lambda: defaultdict(list))
    for row in rows:
        if row['included'] and not row['blocked']:
            raw = load_curve(analysis, row)
            distance = row['distance_m']
            clipped = trim_measured_curve(raw, starts.get(distance, 0), ends.get(distance, 0))
            groups[row['sample']][distance].append(clipped[:, 0])
    notices = []
    for name, distances in groups.items():
        order = sorted(distances)
        for first, second in zip(order, order[1:]):
            left = np.concatenate(distances[first])
            right = np.concatenate(distances[second])
            overlap = (len(left) and len(right) and
                       min(np.max(left), np.max(right)) > max(np.min(left), np.min(right)))
            if not overlap:
                notices.append(dict(sample=name, severity='warning',
                    text=f'{name}: no common q region after clipping between {first:g} m and {second:g} m. '
                         'You can reduce clipping if needed; merging is not blocked.'))
    return notices
