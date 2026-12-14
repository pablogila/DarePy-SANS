"""Reviewed, fixed-factor solvent subtraction; independent of the GUI."""
import csv
import hashlib
import json
from pathlib import Path
import numpy as np
from .background_preparation import METHODS, prepare_background

COLUMNS = ('sample', 'is_background', 'subtract', 'reference', 'factor', 'preparation')
TABLE_NAME = 'background_subtraction_table.csv'


def table_path(analysis):
    return Path(analysis) / 'merged' / TABLE_NAME


def _boolean(value):
    if isinstance(value, bool):
        return value
    value = str(value).strip().lower()
    if value not in ('true', 'false', '1', '0', 'yes', 'no', ''):
        raise ValueError(f'Invalid checkbox value: {value}')
    return value in ('true', '1', 'yes')


def normalize(row):
    result = {key: row.get(key, '') for key in COLUMNS}
    result['preparation'] = row.get('preparation') or 'measured'
    if result['preparation'] not in METHODS:
        raise ValueError('Background preparation must be measured, fill_gaps or flat.')
    result['sample'] = str(result['sample']).strip()
    if not result['sample'] or Path(result['sample']).name != result['sample'] or any(c in result['sample'] for c in '/\\'):
        raise ValueError('Sample names must match merged filenames, without a path.')
    for key in ('is_background', 'subtract'):
        result[key] = _boolean(result[key])
    result['reference'] = str(result['reference']).strip()
    try:
        result['factor'] = float(result['factor'])
    except (ValueError, TypeError):
        raise ValueError(f"{result['sample']}: solvent factor must be a number between 0 and 1.")
    if not np.isfinite(result['factor']) or not 0 <= result['factor'] <= 1:
        raise ValueError(f"{result['sample']}: solvent factor must be between 0 and 1.")
    if result['is_background'] and result['subtract']:
        raise ValueError(f"{result['sample']}: a background reference cannot also be selected for subtraction.")
    return result


def read_table(filename):
    with Path(filename).open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        if not set(COLUMNS[:-1]).issubset(reader.fieldnames or []):
            raise ValueError('Background table must have columns: ' + ', '.join(COLUMNS))
        rows = [normalize(row) for row in reader]
    if len({row['sample'] for row in rows}) != len(rows):
        raise ValueError('Each sample must occur once in the background table.')
    return rows


def discover(analysis, selection=None, references=()):
    folder = Path(analysis) / 'merged/data_merged'
    if selection is None:
        selection = read_table(table_path(analysis)) if table_path(analysis).is_file() else []
    previous = {row['sample']: normalize(row) for row in selection}
    rows = []
    for file in sorted(folder.glob('*_merged.dat')):
        name = file.name[:-len('_merged.dat')]
        rows.append(previous.get(name, dict(sample=name, is_background=name in references,
                                            subtract=False, reference='', factor=1.,preparation='measured')))
    missing = {name for name,row in previous.items() if row['subtract']} - {row['sample'] for row in rows}
    if missing:
        raise ValueError('Selected merged samples are missing: ' + ', '.join(sorted(missing)))
    return rows


def validate(rows, require_selected=False):
    rows = [normalize(row) for row in rows]
    if len({row['sample'] for row in rows}) != len(rows):
        raise ValueError('Duplicate sample in the background table.')
    references = {row['sample'] for row in rows if row['is_background']}
    selected = [row for row in rows if row['subtract']]
    if require_selected and not selected:
        raise ValueError('Select at least one sample for solvent subtraction.')
    for row in selected:
        if row['reference'] not in references or row['reference'] == row['sample']:
            raise ValueError(f"{row['sample']}: choose a different sample marked as a background reference.")
    return rows


def save_table(analysis, rows):
    # Incomplete assignments may be saved during review; running requires a
    # complete assignment for every selected sample.
    rows = [normalize(row) for row in rows]
    if len({row['sample'] for row in rows}) != len(rows):
        raise ValueError('Duplicate sample in the background table.')
    filename = table_path(analysis)
    filename.parent.mkdir(parents=True, exist_ok=True)
    temporary = filename.with_suffix('.csv.tmp')
    with temporary.open('w', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(filename)
    return filename


def load_curve(analysis, sample):
    if Path(sample).name != sample or any(c in sample for c in '/\\'):
        raise ValueError('Invalid sample name.')
    file = Path(analysis) / 'merged/data_merged' / f'{sample}_merged.dat'
    data = np.atleast_2d(np.loadtxt(file, delimiter=','))
    if data.shape[1] < 3:
        raise ValueError(f'{sample}: at least q, intensity and error are required.')
    if data.shape[1] == 3:
        data = np.column_stack((data, np.full(len(data), np.nan)))
    data = data[:, :4]
    if not np.isfinite(data[:,0]).all() or np.any(data[:,0] <= 0) or len(np.unique(data[:,0])) != len(data):
        raise ValueError(f'{sample}: q values must be finite, positive and distinct.')
    return data[np.argsort(data[:,0])]


def subtract(sample, background, factor):
    """Preserve sample q grid; subtract only exactly matching measured bins."""
    factor = float(factor)
    if not np.isfinite(factor) or not 0 <= factor <= 1:
        raise ValueError('Solvent factor must be between 0 and 1.')
    result = sample.copy()
    valid_sample = np.isfinite(sample[:,1:3]).all(axis=1) & (sample[:,2] >= 0)
    if factor == 0:
        result[~valid_sample,1:3] = np.nan
        return result, int(valid_sample.sum())
    _, i, j = np.intersect1d(sample[:,0], background[:,0], return_indices=True)
    usable = (valid_sample[i] & np.isfinite(background[j,1:3]).all(axis=1)
              & (background[j,2] >= 0))
    i, j = i[usable], j[usable]
    result[:,1:3] = np.nan
    result[i,1] = sample[i,1] - factor*background[j,1]
    result[i,2] = np.hypot(sample[i,2], factor*background[j,2])
    return result, len(i)


def preview(analysis, row, rows=None, with_report=False):
    row = normalize(row)
    sample = load_curve(analysis, row['sample'])
    background = load_curve(analysis, row['reference'])
    if rows is None:
        rows = read_table(table_path(analysis)) if table_path(analysis).is_file() else []
    reference = next((r for r in rows if r['sample']==row['reference']),{})
    background,report = prepare_background(background,reference.get('preparation','measured'),sample[:,0])
    result, count = subtract(sample, background, row['factor'])
    result_tuple = (sample, background, result, count)
    return result_tuple+(report,) if with_report else result_tuple


def run(analysis, rows=None):
    """Validate and calculate the complete reviewed batch before writing it."""
    if rows is None:
        if not table_path(analysis).is_file():
            raise ValueError('Create and save the solvent subtraction table first (GUI or --background-review-only).')
        rows = read_table(table_path(analysis))
    rows = validate(rows, require_selected=True)
    folder = Path(analysis) / 'merged/data_merged'
    pending = []
    for row in rows:
        if not row['subtract']:
            continue
        sample, background, result, count, preparation = preview(analysis, row, rows, with_report=True)
        if not count:
            raise ValueError(f"{row['sample']}: no matching measured q bins with {row['reference']}; no files saved.")
        source = folder / f"{row['sample']}_merged.dat"
        reference = folder / f"{row['reference']}_merged.dat"
        source_header = [line[1:].strip() for line in source.read_text(encoding='utf-8').splitlines() if line.startswith('#')]
        header = '\n'.join(source_header + [
            'Solvent background subtraction: I_out = I_sample - factor * I_background; no fitted normalization or offset',
            f"Solvent reference: {row['reference']}; factor={row['factor']:.12g}; matched bins={count}/{len(sample)}",
            'Errors: sqrt(sample_error^2 + factor^2 * background_error^2); factor treated as fixed',
            ('Exact measured q matches only; unmatched/NaN bins remain NaN; signed intensities retained'
             if preparation['method']=='measured' else
             'Prepared solvent estimates used within measured reference q coverage; sample missing bins remain NaN; signed results retained'),
            'Background preparation: '+json.dumps(preparation,sort_keys=True),
            f'Sample SHA256: {hashlib.sha256(source.read_bytes()).hexdigest()}',
            f'Reference SHA256: {hashlib.sha256(reference.read_bytes()).hexdigest()}',
            'Solvent assignment: ' + json.dumps(dict(sample=row['sample'],reference=row['reference'],factor=row['factor'],
                background_preparation=preparation,
                sample_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                reference_sha256=hashlib.sha256(reference.read_bytes()).hexdigest()),sort_keys=True),
        ])
        pending.append((folder / f"{row['sample']}_sample_bg_subtracted.dat", result, header))
    for filename, data, header in pending:
        temporary = filename.with_suffix('.dat.tmp')
        np.savetxt(temporary, data, delimiter=',', header=header)
        temporary.replace(filename)
        print(f'[SOLVENT] Saved {filename.name}: {np.isfinite(data[:,1]).sum()} subtracted bins; no figure saved.')
    return [filename.name for filename, _, _ in pending]


def current_outputs(analysis, samples=None):
    """Return only selected, completed outputs matching the current review."""
    rows = read_table(table_path(analysis))
    if samples is not None:
        requested=set(samples)
        missing=requested-{r['sample'] for r in rows}
        if missing:
            raise ValueError('No solvent assignment for: '+', '.join(sorted(missing)))
        rows=[dict(r,subtract=r['sample'] in requested) for r in rows]
    rows = validate(rows,require_selected=True)
    folder = Path(analysis)/'merged/data_merged'
    files=[]
    for row in rows:
        if not row['subtract']:
            continue
        file=folder/f"{row['sample']}_sample_bg_subtracted.dat"
        if not file.is_file():
            raise ValueError(f"{row['sample']}: run solvent subtraction before the incoherent step.")
        lines=file.read_text(encoding='utf-8').splitlines()
        line=next((line for line in lines if line.startswith('# Solvent assignment: ')),None)
        record=json.loads(line.split(': ',1)[1]) if line else None
        expected=dict(sample=row['sample'],reference=row['reference'],factor=row['factor'],
            sample_sha256=hashlib.sha256((folder/f"{row['sample']}_merged.dat").read_bytes()).hexdigest(),
            reference_sha256=hashlib.sha256((folder/f"{row['reference']}_merged.dat").read_bytes()).hexdigest())
        reference_row=next(r for r in rows if r['sample']==row['reference'])
        _,preparation=prepare_background(load_curve(analysis,row['reference']),reference_row['preparation'],
                                         load_curve(analysis,row['sample'])[:,0])
        if record is not None and ('background_preparation' in record or preparation['method']!='measured'):
            expected['background_preparation']=preparation
        if record != expected:
            raise ValueError(f"{row['sample']}: solvent assignment or merged input changed; rerun solvent subtraction first.")
        files.append(file.name)
    return files
