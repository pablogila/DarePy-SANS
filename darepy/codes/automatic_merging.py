"""Select measured overlap and splice detector curves without manual skips.

Only relative scale and a positive constant offset may change the longer
distance. The export is a subset of original measured q points, never a
smoothed or interpolated curve. Interpolation is confined to fitting/checks.
"""
import numpy as np
from .detector_background import fit_detector_background, apply_detector_background
from .merging_q_grid import combine_repeated_q


def _clean(data):
    data = np.asarray(data, dtype=float)
    valid = np.isfinite(data[:, :3]).all(axis=1) & (data[:, 0] > 0) & (data[:, 2] > 0)
    return combine_repeated_q(data[valid])


def _scale_only(reference, current):
    """Median ratio on independent measured reference bins, no flat offset."""
    use = ((reference[:, 0] >= current[0, 0]) & (reference[:, 0] <= current[-1, 0])
           & (reference[:, 1] > 0))
    ref = reference[use]
    if len(ref) < 2:
        return current.copy(), 1., 'insufficient independent overlap points for scaling'
    values = np.interp(ref[:, 0], current[:, 0], current[:, 1])
    valid = values > 0
    if valid.sum() < 2:
        return current.copy(), 1., 'no positive overlap signal for scaling'
    scale = float(np.median(ref[valid, 1] / values[valid]))
    result = current.copy()
    result[:, 1:3] *= scale
    return result, scale, None


def _overlap_fit(reference, current):
    """Prefer the broadest overlap; trim edges only if its fit is inadequate."""
    inside = np.flatnonzero((reference[:, 0] >= current[0, 0]) & (reference[:, 0] <= current[-1, 0]))
    if len(inside) < 4:
        return None, 'too few independent reference bins in the measured overlap'
    last_reason = None
    # Candidate boundaries are measured reference bins. Never search internal
    # holes or reward a tiny interval simply for fitting two parameters well.
    trims = sorted({0, max(1, len(inside) // 10), max(2, len(inside) // 5)})
    candidates = sorted([(a, b) for a in trims for b in trims], key=lambda pair: (sum(pair), pair))
    for left, right in candidates:
        first = inside[min(left, len(inside)-1)]
        last = inside[-right-1] if right else min(inside[-1]+1, len(reference)-1)
        if last - first < 3:
            continue
        ref = reference[first:last+1]
        fit, reason = fit_detector_background(ref, current, min_points=8,
            max_offset_fraction=None, require_shape_improvement=False)
        last_reason = reason or last_reason
        if fit is not None and fit['reduced_chi2'] <= 2.5:
            fit['reference_edge_bins_omitted'] = [int(first), int(len(reference)-last-1)]
            return fit, None
    return None, last_reason or 'no broad overlap supports a constant-background fit'


def _switch(reference, current, fit=None):
    """Switch once, where adjacent measurements agree and reference is precise."""
    low, high = max(reference[0, 0], current[0, 0]), min(reference[-1, 0], current[-1, 0])
    if fit is not None:
        low, high = max(low, fit['qmin']), min(high, fit['qmax'])
    ids = np.flatnonzero((reference[:, 0] >= low) & (reference[:, 0] <= high))
    if len(ids) < 3:
        return None
    q = reference[ids, 0]
    y = np.interp(q, current[:, 0], current[:, 1])
    error = np.interp(q, current[:, 0], current[:, 2])
    z = np.abs(y-reference[ids, 1]) / np.hypot(error, reference[ids, 2])
    good = (z <= 3) & (reference[ids, 1] > 2*reference[ids, 2])
    for index in range(len(ids)-2):
        if good[index:index+3].all():
            # First verified three-bin region retains the most precise shorter
            # measurement and removes the background-dominated longer tail.
            return float(q[index])
    return None


def automatic_merge(sample, correct_background=True):
    groups = {}
    for index, distance in enumerate(sample['det']):
        data = _clean(np.column_stack([sample[key][index] for key in ('q','I','error','dq')]))
        if not len(data):
            continue
        group = groups.setdefault(float(distance), dict(data=[], scans=[], frames=[]))
        group['data'].append(data)
        group['scans'].append(sample.get('scan', [None]*len(sample['det']))[index])
        group['frames'].append(sample.get('frame', [None]*len(sample['det']))[index])
    if not groups:
        print('  [WARNING] No finite measurements with positive uncertainties; sample skipped.')
        return None
    order = sorted(groups)
    curves = {d: _clean(np.concatenate(groups[d]['data'])) for d in order}
    # Export ranges are distinct from fit ranges: all available measurements
    # remain available for the next pair's calibration.
    bounds = {d: [float(curves[d][0, 0]), float(curves[d][-1, 0])] for d in order}
    corrections, choices = [], []
    print('  Automatic overlap selection: manual skip counts are ignored.')
    print(f'  Reference: shortest detector distance = {order[0]:g} m')
    for short, long in zip(order, order[1:]):
        ref, raw = curves[short], curves[long]
        if min(ref[-1,0], raw[-1,0]) <= max(ref[0,0], raw[0,0]):
            print(f'  [WARNING] No measured overlap: {short:g} -> {long:g} m; retained without rescaling.')
            choices.append(dict(reference_m=short, detector_m=long, status='no overlap; unscaled'))
            continue
        fit, reason = _overlap_fit(ref, raw) if correct_background else (None, 'background correction disabled')
        if fit is not None:
            corrected = apply_detector_background(raw, fit)
            record = {key:value for key,value in fit.items() if key != 'covariance'}
            record.update(detector_m=long, reference_m=short, scans=groups[long]['scans'],
                          reference_scans=groups[short]['scans'],
                          model='I_out = scale * (I_in - offset)',
                          offset_units='cm^-1 on input curve scale',
                          fit_method='robust affine fit; automatically selected measured overlap',
                          parameter_covariance_A_B=fit['covariance'].tolist(),
                          uncertainty='fit parameter covariance propagated; correlated across q bins')
            print(f"  {long:g} m: background={fit['offset']:.6g} +/- {fit['offset_error']:.3g}; "
                  f"scale={fit['scale']:.6g} +/- {fit['scale_error']:.3g}; "
                  f"overlap={fit['qmin']:.5g}-{fit['qmax']:.5g}")
        else:
            corrected, scale, scaling_reason = _scale_only(ref, raw)
            print(f'  {long:g} m: scale={scale:.6g}, no background subtraction ({reason}).')
        switch = _switch(ref, corrected, fit)
        if fit is not None and switch is None:
            # Do not export a correction that cannot produce a verified join.
            corrected, scale, scaling_reason = _scale_only(ref, raw)
            fit = None
            reason = 'background fit could not verify a transition'
            switch = _switch(ref, corrected)
            print(f'  [WARNING] {long:g} m: background fit rejected: no verified transition.')
        if fit is not None:
            corrections.append(record)
        curves[long] = corrected
        choice = dict(reference_m=short, detector_m=long, switch_q=switch,
                      background_status='applied' if fit is not None else 'not applied',
                      background_fit_reason=None if fit is not None else reason,
                      status='verified three-bin transition' if switch is not None else 'no verified transition; overlap retained')
        if switch is not None:
            bounds[short][0] = max(bounds[short][0], switch)
            bounds[long][1] = min(bounds[long][1], np.nextafter(switch, -np.inf))
            print(f'  Automatic transition: {long:g} m below q={switch:.6g}; {short:g} m above.')
        else:
            print(f'  [WARNING] {short:g}/{long:g} m: no verified transition; merging continues with overlap retained.')
        choices.append(choice)
    arrays, ranges = [], []
    for distance in order:
        data = curves[distance]
        lo, hi = bounds[distance]
        kept = (data[:,0] >= lo) & (data[:,0] <= hi)
        arrays.append(data[kept])
        ranges.append(dict(detector_m=distance, scans=groups[distance]['scans'],
                           input_points=len(data), retained_points=int(kept.sum()),
                           qmin=float(data[kept,0].min()) if kept.any() else None,
                           qmax=float(data[kept,0].max()) if kept.any() else None,
                           excluded_low=int((data[:,0]<lo).sum()), excluded_high=int((data[:,0]>hi).sum())))
    return dict(data=combine_repeated_q(np.concatenate(arrays)), background_records=corrections,
                automatic_selection=dict(manual_skips_used=False, transitions=choices, ranges=ranges),
                reference=order[0],
                sources=[f'{distance:g}m scans {groups[distance]["scans"]} frames {groups[distance]["frames"]}' for distance in order])
