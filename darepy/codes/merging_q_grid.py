"""Match measured q points for compatible merge exports without interpolation."""
from collections import defaultdict
import hashlib
import numpy as np


def grid_signature(sample):
    grids = set()
    for distance, q in zip(sample['det'], sample['q']):
        values = np.sort(np.asarray(q, dtype='<f8'))
        grids.add((float(distance), hashlib.sha256(values.tobytes()).hexdigest()))
    return tuple(sorted(grids))


def combine_repeated_q(data):
    """Average measurements at exactly the same q; never create new q points."""
    q, inverse = np.unique(data[:, 0], return_inverse=True)
    if len(q) == len(data):
        return data[np.argsort(data[:, 0])].copy()
    result = np.empty((len(q), 4))
    result[:, 0] = q
    for index in range(len(q)):
        values = data[inverse == index]
        errors = np.abs(values[:, 2])
        weights = 1 / errors**2 if np.all(errors > 0) else np.ones(len(values))
        weights /= weights.sum()
        result[index, 1] = np.sum(weights * values[:, 1])
        result[index, 2] = np.sqrt(np.sum((weights * errors)**2))
        result[index, 3] = np.sqrt(np.sum(weights * values[:, 3]**2))
    return result


def common_measured_exports(exports):
    groups = defaultdict(list)
    setups = defaultdict(set)
    for export in exports:
        groups[export['grid']].append(export)
        setups[tuple(sorted(set(distance for distance, _ in export['grid'])))].add(export['grid'])
    for setup, grids in setups.items():
        if len(grids) > 1:
            print(f'[WARNING] Distances {setup} have {len(grids)} different original q-bin grids. '
                  'These are separate export groups; rerun radial integration with geometry-based bins '
                  'to compare them directly. No interpolation or rounding was applied.')
    for group in groups.values():
        if len(group) == 1:
            group[0]['grid_note'] = 'Common-q export: no other sample has this exact input grid; original points retained.'
            continue
        arrays = [combine_repeated_q(export['data']) for export in group]
        common = arrays[0][:, 0]
        for array in arrays[1:]:
            common = np.union1d(common, array[:, 0])
        names = ', '.join(export['sample'] for export in group)
        print(f'Full measured q grid: {len(common)} positions for {names}; missing measurements remain NaN.')
        for export, array in zip(group, arrays):
            # Extend the shorter export with explicit missing values. Never
            # truncate another sample, interpolate intensities, or extrapolate.
            retained = np.full((len(common), 4), np.nan)
            retained[:, 0] = common
            retained[np.searchsorted(common, array[:, 0]), 1:] = array[:, 1:]
            export['grid_note'] = (
                f'Full measured q grid: {len(common)} positions; samples: {names}; '
                f'input rows: {len(export["data"])}; {len(common) - len(array)} unmeasured positions marked NaN; '
                'no range truncation/interpolation/extrapolation; '
                'exact repeated q points combined by measured uncertainties.')
            print(f"  {export['sample']}: {len(array)} measured points retained; {len(common) - len(array)} NaN gaps")
            export['data'] = retained
    return exports
