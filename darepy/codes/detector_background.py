"""Conservative additive-background fits for neighbouring detector curves."""
import numpy as np
from scipy.linalg import solve_triangular
from scipy.optimize import least_squares


def fit_detector_background(reference, current, min_points=6,
                            min_logq_span=.05, max_offset_fraction=.98,
                            required_improvement=.30, require_shape_improvement=True):
    """Fit current(q) = A*reference(q) + B using retained measured overlap.

    Reference interpolation is only used inside the fit, with its correlated
    errors propagated. Exported q points are never interpolated. A positive,
    significant B and improved shape/residual agreement are required.
    """
    reference = np.asarray(reference, dtype=float)
    current = np.asarray(current, dtype=float)
    reference = reference[np.isfinite(reference[:, :3]).all(axis=1) & (reference[:, 0] > 0) & (reference[:, 1] > 0)]
    current = current[np.isfinite(current[:, :3]).all(axis=1) & (current[:, 0] > 0)
                      & ((current[:, 1] > 0) if max_offset_fraction is not None else True)]
    reference = reference[np.argsort(reference[:, 0])]
    current = current[np.argsort(current[:, 0])]
    if len(reference) < 3 or len(current) < min_points:
        return None, None
    if np.any(np.diff(reference[:, 0]) <= 0):
        return None, 'the reference has duplicate q values; using ordinary scaling'
    low = max(reference[0, 0], current[0, 0])
    high = min(reference[-1, 0], current[-1, 0])
    use = (current[:, 0] >= low) & (current[:, 0] <= high)
    target = current[use]
    if len(target) < min_points or high <= low:
        return None, None
    q, y, ey = target[:, :3].T
    if np.ptp(np.log10(q)) < min_logq_span:
        return None, None
    # The interpolation operator makes shared reference-point uncertainties
    # explicit rather than treating interpolated points as independent data.
    right = np.clip(np.searchsorted(reference[:, 0], q), 1, len(reference) - 1)
    left = right - 1
    fraction = (q - reference[left, 0]) / (reference[right, 0] - reference[left, 0])
    operator = np.zeros((len(q), len(reference)))
    operator[np.arange(len(q)), left] = 1 - fraction
    operator[np.arange(len(q)), right] = fraction
    support = np.any(operator != 0, axis=0)
    if np.count_nonzero(support) < 3:
        return None, None
    x = operator @ reference[:, 1]
    slope_ref = float(np.polyfit(np.log10(q), np.log10(x), 1)[0])
    positive = y > 0
    slope_before = float(np.polyfit(np.log10(q[positive]), np.log10(y[positive]), 1)[0]) if positive.sum() >= 3 else None
    if not np.all(ey > 0) or not np.all(reference[support, 2] > 0):
        return None, 'positive measurement uncertainties are required for the background fit'
    if np.ptp(x) < .05 * np.median(x):
        return None, 'the reference overlap is too flat to separate scale from background'
    maximum = max_offset_fraction * np.min(y) if max_offset_fraction is not None else np.inf
    if maximum <= 0:
        return None, None
    ref_covariance = (operator * reference[:, 2]**2) @ operator.T

    def solve(offset):
        scale_guess = max(float(np.median(y / x)), 1e-8)
        initial = np.linalg.lstsq(np.column_stack((x, np.ones(len(x)))) / ey[:, None], y / ey, rcond=None)[0]
        params = np.array([max(initial[0], 1e-8), np.clip(initial[1], 0, maximum * .95)]) if offset else np.array([scale_guess])
        for _ in range(6):
            covariance = np.diag(ey**2) + scale_guess**2 * ref_covariance
            chol = np.linalg.cholesky(covariance)
            def residual(values):
                model = values[0] * x + (values[1] if offset else 0)
                return solve_triangular(chol, y - model, lower=True)
            fit = least_squares(residual, params, bounds=([1e-10, 0], [np.inf, maximum]) if offset else (1e-10, np.inf),
                                loss='soft_l1', f_scale=1, x_scale='jac', max_nfev=1000)
            if not fit.success:
                return None
            params = fit.x
            if abs(params[0] - scale_guess) <= 1e-5 * max(scale_guess, 1):
                break
            scale_guess = params[0]
        return fit, float(np.sum(residual(params)**2))

    try:
        baseline, corrected = solve(False), solve(True)
        if baseline is None or corrected is None:
            return None, 'the background fit did not converge'
        fit, chi2 = corrected
        a, b = fit.x
        if b >= .99 * maximum or a <= 1e-8:
            return None, 'the fitted background or scale is at its constraint'
        covariance = np.linalg.inv(fit.jac.T @ fit.jac) * max(1, chi2 / (len(q) - 2))
        sigma_a, sigma_b = np.sqrt(np.diag(covariance))
        if not np.isfinite(covariance).all() or b < 3 * sigma_b or sigma_a >= a:
            return None, 'the background/scale is not sufficiently constrained by the overlap'
        improvement = 1 - chi2 / max(baseline[1], np.finfo(float).tiny)
        positive = y > b
        slope_after = float(np.polyfit(np.log10(q[positive]), np.log10(y[positive] - b), 1)[0]) if positive.sum() >= 3 else None
        mismatch = abs(slope_before - slope_ref) if slope_before is not None else 0
        shape_gain = (1 - abs(slope_after - slope_ref) / max(mismatch, np.finfo(float).eps)
                      if slope_after is not None else -np.inf)
        if improvement < required_improvement or (require_shape_improvement and shape_gain < required_improvement):
            return None, 'subtracting a constant does not sufficiently improve overlap agreement'
        return dict(a=float(a), offset=float(b), offset_error=float(sigma_b),
                    scale=float(1 / a), scale_error=float(sigma_a / a**2), covariance=covariance,
                    qmin=float(q.min()), qmax=float(q.max()), points=len(q),
                    reference_points=int(np.count_nonzero(support)), improvement=float(improvement),
                    reduced_chi2=float(chi2 / (len(q) - 2)),
                    slope_before=slope_before, slope_after=slope_after, reference_slope=slope_ref), None
    except (ValueError, np.linalg.LinAlgError):
        return None, 'the overlap does not support a stable scale/background fit'


def apply_detector_background(data, fit):
    """Apply the fitted offset/scale with per-point uncertainty propagation."""
    result = data.copy()
    a, b = fit['a'], fit['offset']
    intensity = (data[:, 1] - b) / a
    covariance = fit['covariance']
    gradient_a, gradient_b = -intensity / a, -np.ones(len(data)) / a
    parameter_variance = (gradient_a**2 * covariance[0, 0] + gradient_b**2 * covariance[1, 1]
                          + 2 * gradient_a * gradient_b * covariance[0, 1])
    result[:, 1] = intensity
    result[:, 2] = np.sqrt((data[:, 2] / a)**2 + np.maximum(parameter_variance, 0))
    return result
