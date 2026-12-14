"""Per-sample, table-driven residual constant subtraction, without GUI imports."""
import csv
import hashlib
import json
from pathlib import Path
import numpy as np
from . import solvent_subtraction as solvent

COLUMNS=('sample','enabled','source','last_points','qmin','qmax','factor')
SOURCES={'Merged':'merged','Solvent-subtracted':'solvent'}


def table_path(analysis):
    return Path(analysis)/'merged/incoherent_subtraction_table.csv'


def normalize(row):
    name=solvent.normalize(dict(sample=row['sample'],factor=1))['sample']
    source=row.get('source','merged')
    if source not in SOURCES.values():
        raise ValueError('Input must be merged or solvent.')
    try:
        raw=float(row.get('last_points',10))
        if not np.isfinite(raw) or raw<2 or int(raw)!=raw:
            raise ValueError()
        factor=float(row.get('factor',1))
        if not np.isfinite(factor) or not 0<=factor<=1:
            raise ValueError()
    except (ValueError,TypeError,OverflowError):
        raise ValueError(f'{name}: last points must be an integer ≥2 and factor must be between 0 and 1.')
    result=dict(sample=name,enabled=solvent._boolean(row.get('enabled',False)),source=source,
                last_points=int(raw),factor=factor)
    for key in ('qmin','qmax'):
        value=row.get(key,'')
        if value is None or str(value).strip()=='':
            result[key]=''
        else:
            value=float(value)
            if not np.isfinite(value) or value<=0:
                raise ValueError(f'{name}: q limits must be positive or blank.')
            result[key]=value
    if result['qmin']!='' and result['qmax']!='' and result['qmin']>=result['qmax']:
        raise ValueError(f'{name}: fit q minimum must be smaller than maximum.')
    return result


def read_table(filename):
    with Path(filename).open(encoding='utf-8-sig',newline='') as stream:
        reader=csv.DictReader(stream)
        if not set(COLUMNS).issubset(reader.fieldnames or []):
            raise ValueError('Incoherent table columns: '+', '.join(COLUMNS))
        rows=[normalize(r) for r in reader]
    if len({r['sample'] for r in rows})!=len(rows):
        raise ValueError('Each sample must appear once in the incoherent table.')
    return rows


def discover(analysis, selection=None, defaults=None):
    defaults=defaults or {}
    if selection is None:
        selection=read_table(table_path(analysis)) if table_path(analysis).is_file() else []
    old={r['sample']:normalize(r) for r in selection}
    rows=[]
    for file in sorted((Path(analysis)/'merged/data_merged').glob('*_merged.dat')):
        name=file.name[:-len('_merged.dat')]
        rows.append(old.get(name,normalize(dict(sample=name,last_points=defaults.get('last_points_to_fit',10),
                                              factor=defaults.get('scale_subtraction',1)))))
    missing={name for name,row in old.items() if row['enabled']}-{r['sample'] for r in rows}
    if missing:
        raise ValueError('Selected merged samples are missing: '+', '.join(sorted(missing)))
    return rows


def save_table(analysis,rows):
    rows=[normalize(r) for r in rows]
    if len({r['sample'] for r in rows})!=len(rows):
        raise ValueError('Duplicate sample in incoherent table.')
    file=table_path(analysis);file.parent.mkdir(parents=True,exist_ok=True)
    temporary=file.with_suffix('.csv.tmp')
    with temporary.open('w',encoding='utf-8',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=COLUMNS);writer.writeheader();writer.writerows(rows)
    temporary.replace(file)
    return file


def preview(analysis,row):
    row=normalize(row)
    folder=Path(analysis)/'merged/data_merged'
    if row['source']=='solvent':
        source=solvent.current_outputs(analysis,samples=[row['sample']])[0]
    else:
        source=f"{row['sample']}_merged.dat"
    file=folder/source
    data=np.atleast_2d(np.loadtxt(file,delimiter=','))
    if data.shape[1]<3:
        raise ValueError('Input must contain q, intensity and uncertainty.')
    if not np.isfinite(data[:,0]).all() or np.any(data[:,0]<=0) or np.any(np.diff(data[:,0])<=0):
        raise ValueError('Input q must be finite, positive and increasing.')
    valid=np.isfinite(data[:,:3]).all(axis=1)&(data[:,2]>=0)
    use=valid&(data[:,2]>0)
    explicit=row['qmin']!='' or row['qmax']!=''
    if row['qmin']!='':use &= data[:,0]>=row['qmin']
    if row['qmax']!='':use &= data[:,0]<=row['qmax']
    ids=np.flatnonzero(use)
    if not explicit:ids=ids[-row['last_points']:]
    if len(ids)<2:
        raise ValueError(f"{row['sample']}: fit range needs at least two finite bins with positive uncertainties.")
    q,y,e=data[ids,:3].T
    w=1/e**2;total=w.sum()
    mean=float(np.sum(w*y)/total)
    chi=float(np.sum(w*(y-mean)**2)/(len(y)-1))
    error=float(np.sqrt(max(1,chi)/total))
    level=max(0.,mean)*row['factor']
    level_error=error*row['factor'] if mean>0 else 0.
    output=data.copy()
    output[:,1]=data[:,1]-level
    output[:,2]=np.hypot(data[:,2],level_error)
    output[~valid,1:3]=np.nan
    warning='Fit region is not consistent with a flat level; adjust the q range or number of points.' if chi>2 else ''
    if mean<=0:warning='Signed fit mean is non-positive; no positive incoherent level is removed.'
    report=dict(source=source,source_kind=row['source'],fit_bins=len(ids),qmin=float(q.min()),qmax=float(q.max()),
                signed_mean=mean,mean_error=error,factor=row['factor'],removed_level=level,removed_error=level_error,
                reduced_chi2=chi,warning=warning,source_sha256=hashlib.sha256(file.read_bytes()).hexdigest(),
                uncertainty='conservative per-bin errors include fitted-level uncertainty; the fitted level is shared across q')
    return data,output,report


def run(analysis,rows=None):
    if rows is None:
        if not table_path(analysis).is_file():
            raise ValueError('Create/review the incoherent table first (GUI or --incoherent-review-only).')
        rows=read_table(table_path(analysis))
    rows=[normalize(r) for r in rows]
    if len({r['sample'] for r in rows})!=len(rows):raise ValueError('Duplicate sample in incoherent table.')
    selected=[r for r in rows if r['enabled']]
    if not selected:raise ValueError('Select at least one sample for incoherent subtraction.')
    folder=Path(analysis)/'merged/data_merged'
    pending=[]
    for row in selected:
        data,result,report=preview(analysis,row)
        file=folder/report['source']
        header=[line[1:].strip() for line in file.read_text(encoding='utf-8').splitlines() if line.startswith('#')]
        header += ['Incoherent subtraction: '+json.dumps(report,sort_keys=True),
                   'Input may be merged or solvent-subtracted; signed intensities, original q grid and missing bins retained.']
        pending.append((folder/f"{row['sample']}_subtracted.dat",result,'\n'.join(header),report))
    for file,data,header,report in pending:
        temporary=file.with_suffix('.dat.tmp');np.savetxt(temporary,data,delimiter=',',header=header);temporary.replace(file)
        print(f"[INCOHERENT] {file.name}: removed {report['removed_level']:.6g} +/- {report['removed_error']:.3g}; "
              f"source={report['source']}; no figure saved.")
        if report['warning']:print('[NOTICE] '+report['warning'])
    return [file.name for file,_,_,_ in pending]
