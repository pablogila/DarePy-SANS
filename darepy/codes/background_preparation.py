"""Explicit estimates for solvent references; measured files are never edited."""
import numpy as np

METHODS = ('measured', 'fill_gaps', 'flat')
VERSION = 1


def _flat_interval(data):
    valid = np.isfinite(data[:,:3]).all(axis=1) & (data[:,0]>0) & (data[:,2]>0)
    points = data[valid]
    if len(points)<12:
        raise ValueError('Flat average needs at least 12 measured bins with positive uncertainties.')
    # Search broad high-q intervals, allowing detector-edge bins to be omitted.
    high_q = points[:,0] >= np.sqrt(points[0,0]*points[-1,0])
    points = points[high_q]
    best = None
    for first in range(len(points)-11):
        for stop in range(first+12,len(points)+1):
            p=points[first:stop]
            span=np.log10(p[-1,0]/p[0,0])
            if span<.25:
                continue
            w=1/p[:,2]**2
            total=w.sum()
            level=float(np.sum(w*p[:,1])/total)
            residual=p[:,1]-level
            chi=float(np.sum(w*residual**2)/(len(p)-1))
            x=np.log(p[:,0]); x-=np.sum(w*x)/total
            information=np.sum(w*x*x)
            slope=np.sum(w*x*residual)/information
            slope_error=np.sqrt(max(1.,chi)/information)
            if chi>2. or abs(slope)>3*slope_error:
                continue
            # Prefer a wide plateau, then more measured support. Do not fill
            # gaps first: interpolated/modelled bins never count as evidence.
            score=(span,len(p))
            if best is None or score>best[0]:
                excess=max(0.,float(np.sum(w*residual**2)/total-len(p)/total))
                mean_error=np.sqrt(max(1.,chi)/total)
                error=float(np.sqrt(mean_error**2+excess))
                best=(score,dict(level=level,error=error,mean_error=float(mean_error),
                    model_scatter=float(np.sqrt(excess)),qmin=float(p[0,0]),qmax=float(p[-1,0]),
                    measured_fit_bins=len(p),reduced_chi2=chi))
    if best is None:
        raise ValueError('No statistically flat high-q interval found. Use Measured or Fill gaps for a structured background.')
    return best[1]


def prepare_background(data, method='measured', target_q=None):
    """Return a prepared estimate, its provenance, and original measured bins.

    Fill gaps uses linear, distance-weighted neighbouring values and propagates
    their errors. Flat uses a constant inferred only from measured high-q bins.
    Both are restricted to measured q coverage, including low q for Flat.
    """
    if method not in METHODS:
        raise ValueError('Unknown background preparation: '+str(method))
    original=np.asarray(data,dtype=float)
    original=original[np.argsort(original[:,0])]
    valid=np.isfinite(original[:,:3]).all(axis=1)&(original[:,0]>0)&(original[:,2]>=0)
    points=original[valid]
    report=dict(method=method,version=VERSION,measured_bins=int(valid.sum()))
    if method=='measured':
        return original.copy(),report
    if len(points)<2:
        raise ValueError('Background preparation needs at least two finite measured bins.')
    q=np.union1d(original[:,0],np.asarray(target_q,dtype=float)) if target_q is not None else original[:,0].copy()
    result=np.full((len(q),4),np.nan); result[:,0]=q
    inside=(q>=points[0,0])&(q<=points[-1,0])
    report.update(coverage_qmin=float(points[0,0]),coverage_qmax=float(points[-1,0]),
                  extrapolated_bins=0,estimated_bins=int(inside.sum()-np.isin(q[inside],points[:,0]).sum()))
    if method=='flat':
        report.update(_flat_interval(original))
        result[inside,1]=report['level']; result[inside,2]=report['error']
        report['estimated_bins']=int(inside.sum())
        report['assumption']='solvent intensity is constant over its measured q coverage, including low q'
        report['correlation']='constant level uncertainty is shared across q and samples; estimated bins are not independent counts'
    else:
        x=q[inside]
        right=np.clip(np.searchsorted(points[:,0],x),1,len(points)-1); left=right-1
        t=(x-points[left,0])/(points[right,0]-points[left,0])
        result[inside,1]=(1-t)*points[left,1]+t*points[right,1]
        result[inside,2]=np.hypot((1-t)*points[left,2],t*points[right,2])
        report['correlation']='neighbour estimates share source bins; they are not independent counts'
    # Resolution is retained only where it was measured, never inferred.
    _,i,j=np.intersect1d(q,original[:,0],return_indices=True)
    result[i,3]=original[j,3]
    return result,report
