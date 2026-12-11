"""Inventory and saved selection for interactive radial-curve merging."""
import csv
import math
from collections import defaultdict
from html import escape
from pathlib import Path
import re


PATTERN = re.compile(r'^radial_integ_(\d+)_(\d+)_(.+)_det(\d+(?:p\d+)?)m\.dat$')
FIELDS = ['included', 'sample', 'distance_m', 'scan', 'frame', 'file']
REVIEW_COLUMNS = [('#0', 'Sample / measurement', 210), ('include', 'Include', 65),
                  ('distance', 'Distance [m]', 90), ('scan', 'Scan', 75),
                  ('exposure', 'Exposure [s]', 110), ('coverage', 'Selected / available', 160)]


def measurement_exposures(analysis):
    """Read existing metadata without loading raw images or estimating exposures."""
    result = {}
    for filename in [analysis / 'all_files.csv', *sorted(analysis.glob('det_*/det_files_*.csv'))]:
        if not filename.is_file():
            continue
        with filename.open(newline='', encoding='utf-8-sig') as stream:
            for row in csv.DictReader(stream):
                try:
                    seconds = float(row['time_s'])
                    if not math.isfinite(seconds) or seconds < 0:
                        continue
                    frames = int(float(row.get('frame_nr') or 1))
                    result[(int(row['scan']), float(row['detx_m']))] = (
                        seconds, 'mean per frame' if frames > 1 else 'measurement')
                except (KeyError, TypeError, ValueError):
                    continue
    return result


def table_path(analysis):
    return Path(analysis) / 'merged' / 'merging_table.csv'


def read_table(filename):
    with open(filename, newline='', encoding='utf-8-sig') as stream:
        reader = csv.DictReader(stream)
        if not set(FIELDS).issubset(reader.fieldnames or []):
            raise ValueError('This is not a merging table: required columns are missing.')
        result = {}
        for row in reader:
            name = row['file'].replace('\\', '/')
            if Path(name).is_absolute() or '..' in Path(name).parts:
                raise ValueError('Merging table file paths must stay inside the analysis folder.')
            if name in result:
                raise ValueError(f'Duplicate measurement in merging table: {name}')
            included = row['included'].strip().lower()
            if included not in ('true', 'false', '1', '0'):
                raise ValueError(f'Invalid inclusion value for {name}')
            result[name] = included in ('true', '1')
        return result


def discover(analysis, excluded=(), selection=None):
    """Find every radial file and frame; saved selections form a closed list."""
    analysis = Path(analysis).resolve()
    excluded = set(map(int, excluded))
    exposures = measurement_exposures(analysis)
    rows = []
    for filename in sorted(analysis.glob('det_*/integration/radial_integ_*.dat')):
        match = PATTERN.match(filename.name)
        if not match:
            continue
        scan, frame, sample, distance = match.groups()
        relative = filename.relative_to(analysis).as_posix()
        blocked = int(scan) in excluded
        exposure, exposure_kind = exposures.get((int(scan), float(distance.replace('p', '.'))), (None, 'unavailable'))
        rows.append(dict(file=relative, sample=sample.strip(), distance_m=float(distance.replace('p', '.')),
                         scan=int(scan), frame=int(frame), blocked=blocked,
                         exposure_s=exposure, exposure_kind=exposure_kind,
                         included=not blocked and (selection is None or selection.get(relative, False))))
    return rows


def save_table(analysis, rows):
    filename = table_path(analysis)
    filename.parent.mkdir(parents=True, exist_ok=True)
    # Replace atomically so a partial write cannot become the next merge's selection.
    temporary = filename.with_suffix('.csv.tmp')
    with temporary.open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS + ['exposure_s', 'exposure_kind'], extrasaction='ignore')
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row, included=bool(row['included'] and not row['blocked'])))
    temporary.replace(filename)
    write_review_html(analysis, rows, saved=True)
    return filename


def refresh_table(analysis, excluded=(), source=None, include_scans=(), exclude_scans=(), allow_missing=False):
    """Create/edit the review from the console without importing any GUI code."""
    filename = Path(source) if source else table_path(analysis)
    selection = read_table(filename) if filename.is_file() else None
    if source and selection is None:
        raise ValueError(f'Merging table not found: {source}')
    rows = discover(analysis, excluded, selection)
    missing = {name for name, included in (selection or {}).items() if included} - {row['file'] for row in rows}
    if missing and not allow_missing:
        raise ValueError('Selected files are missing. Use --refresh-table to accept their removal: ' + ', '.join(sorted(missing)))
    available = {row['scan'] for row in rows}
    requested = set(include_scans) | set(exclude_scans)
    if requested - available:
        raise ValueError('No integrated measurements for requested scans: ' + str(sorted(requested - available)))
    if set(include_scans) & set(excluded):
        raise ValueError('These scans are globally excluded. Include them with caller_listing first: '
                         + str(sorted(set(include_scans) & set(excluded))))
    for row in rows:
        if row['scan'] in include_scans:
            row['included'] = True
        if row['scan'] in exclude_scans:
            row['included'] = False
    save_table(analysis, rows)
    for group in review_groups(rows):
        scans = ', '.join(f"{row['scan']}/{row['frame']} {'included' if row['included'] else 'excluded'}"
                          for row in group['rows'])
        print(f"{group['sample']} | {group['values'][-1]} | {scans}")
    print(f'Saved merging table and HTML: {table_path(analysis)}')
    return rows


def coverage(rows, expected):
    available = {row['distance_m'] for row in rows if not row['blocked']}
    selected = {row['distance_m'] for row in rows if row['included'] and not row['blocked']}
    if not selected:
        status = 'None selected'
    elif len(selected) == 1:
        status = 'Single distance'
    elif selected == set(expected):
        status = 'Complete'
    else:
        status = 'Partial'
    return f'{status} ({len(selected)}/{len(expected)})', available, selected


def review_groups(rows, search=''):
    """One presentation model for both the Tk table and its HTML snapshot."""
    grouped = defaultdict(list)
    for row in rows:
        grouped[row['sample']].append(row)
    expected = sorted({row['distance_m'] for row in rows})
    term = search.strip().casefold()
    result = []
    for index, (name, measurements) in enumerate(sorted(grouped.items())):
        if term and term not in name.casefold() and not any(term in str(row['scan']) for row in measurements):
            continue
        status, available, _ = coverage(measurements, expected)
        count = sum(row['included'] and not row['blocked'] for row in measurements)
        checked = '☑' if count == len(measurements) else '☐' if not count else '◩'
        group = dict(id=f'g{index}', sample=name, rows=measurements,
                     values=(checked, ', '.join(f'{d:g}' for d in sorted(available)),
                             f'{count}/{len(measurements)}', '', status),
                     tag='complete' if status.startswith('Complete') else 'partial',
                     repeats=len({row['distance_m'] for row in measurements}) < len(measurements), children=[])
        for row in sorted(measurements, key=lambda r: (r['distance_m'], r['scan'], r['frame'])):
            seconds = row.get('exposure_s')
            exposure = '—' if seconds is None else (
                ('≈ ' if row.get('exposure_kind') == 'mean per frame' else '') + f'{seconds:g}')
            group['children'].append(dict(id='r:' + row['file'], row=row,
                text=f"Scan {row['scan']} · frame {row['frame']}",
                values=('☑' if row['included'] and not row['blocked'] else '☐',
                        f"{row['distance_m']:g}", row['scan'], exposure,
                        'Excluded by config' if row['blocked'] else ('Included' if row['included'] else 'Excluded')),
                tag='blocked' if row['blocked'] else ''))
        result.append(group)
    return result


def write_review_html(analysis, rows, saved=False, opened=None, search=''):
    """Save the same grouped rows, labels and marks shown in the GUI."""
    filename = table_path(analysis).with_suffix('.html')
    parts = ['''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Merging table</title><style>
body{font:12px 'Segoe UI',Arial,sans-serif;color:#000;background:#f0f0f0;margin:18px}h1{font-size:20px}
.tools{display:flex;gap:12px;align-items:center;margin:12px 0}button,input{font:inherit;padding:5px}
.table{overflow:auto;border:1px solid #9e9a91;max-height:82vh;background:white}
table{border-collapse:collapse;white-space:nowrap;width:100%}th{font-weight:normal;background:#dcdad5;border:1px solid #b6b2a9;text-align:left;padding:6px;position:sticky;top:0}
td{padding:3px 8px;border-bottom:1px solid #eee;overflow:hidden;text-overflow:ellipsis}tr:hover{background:#eef3fa}.complete{color:#23713b}.partial{color:#a05800}.blocked{color:#888}
.child td:first-child{padding-left:32px}.toggle{border:0;padding:0 6px 0 0;background:transparent;cursor:pointer;color:inherit}
</style><h1>Merging table</h1>''']
    parts.append('<p>' + ('Saved merging selection.' if saved else 'Current review snapshot. Save the merging table in the GUI to use this selection for step 2.') + '</p>')
    parts.append('<div class="tools"><label>Find sample / scan: <input id="search"></label><button id="expand">Expand all</button><button id="collapse">Collapse all</button><span id="count"></span></div><div class="table"><table><thead><tr>')
    parts.extend(f'<th>{escape(title)}</th>' for _, title, _ in REVIEW_COLUMNS)
    parts.append('</tr></thead>')
    groups = review_groups(rows)
    for group in groups:
        expanded = group['repeats'] if opened is None else group['id'] in opened
        term = escape((group['sample'] + ' ' + ' '.join(str(row['scan']) for row in group['rows'])).casefold(), quote=True)
        parts.append(f'<tbody class="group" data-search="{term}"><tr class="{group["tag"]}"><td><button class="toggle" aria-expanded="{str(expanded).lower()}">{"▾" if expanded else "▸"}</button>{escape(group["sample"])}</td>')
        parts.extend(f'<td>{escape(str(value))}</td>' for value in group['values'])
        parts.append('</tr>')
        for child in group['children']:
            parts.append(f'<tr class="child {child["tag"]}"{"" if expanded else " hidden"}><td>{escape(child["text"])}</td>')
            parts.extend(f'<td>{escape(str(value))}</td>' for value in child['values'])
            parts.append('</tr>')
        parts.append('</tbody>')
    parts.append('''</table></div><p>Exposure comes from existing metadata. Multi-frame runs show the mean per frame (≈); — means unavailable.
This is a table snapshot; make selection changes in the GUI.</p><script>
const groups=[...document.querySelectorAll('.group')];
function expand(group,open){group.querySelectorAll('.child').forEach(row=>row.hidden=!open);const button=group.querySelector('.toggle');button.textContent=open?'▾':'▸';button.setAttribute('aria-expanded',String(open))}
groups.forEach(group=>group.querySelector('.toggle').onclick=()=>expand(group,group.querySelector('.toggle').getAttribute('aria-expanded')!=='true'));
document.getElementById('expand').onclick=()=>groups.forEach(group=>expand(group,true));
document.getElementById('collapse').onclick=()=>groups.forEach(group=>expand(group,false));
document.getElementById('search').oninput=event=>{const term=event.target.value.toLocaleLowerCase().trim();groups.forEach(group=>group.hidden=!group.dataset.search.includes(term))};
document.getElementById('search').oninput({target:document.getElementById('search')});
document.getElementById('count').textContent=groups.length+' samples';
</script></html>''')
    filename.parent.mkdir(parents=True, exist_ok=True)
    temporary = filename.with_suffix('.html.tmp')
    page = ''.join(parts).replace('<input id="search">', '<input id="search" value="' + escape(search, quote=True) + '">')
    widths = ''.join(f'<col style="width:{width}px">' for _, _, width in REVIEW_COLUMNS)
    page = page.replace('<table>', f'<table style="table-layout:fixed;width:{sum(width for _, _, width in REVIEW_COLUMNS)}px"><colgroup>{widths}</colgroup>')
    temporary.write_text(page, encoding='utf-8')
    temporary.replace(filename)
    return filename


def load_curve(analysis, row):
    import numpy as np
    filename = Path(analysis) / row['file']
    data = np.loadtxt(filename, delimiter=',', comments='#', ndmin=2)
    if data.shape[1] < 4 or not len(data):
        raise ValueError(f'Expected q, intensity, error and dq in {filename.name}')
    return data[:, :4]


def load_for_merging(analysis, excluded=(), require_table=False):
    """Use precisely the saved review selection, including all selected frames."""
    filename = table_path(analysis)
    if require_table and not filename.is_file():
        raise ValueError('Review and save the merging table in step 1 before running step 2.')
    selection = read_table(filename) if filename.is_file() else None
    rows = discover(analysis, excluded, selection)
    if selection is not None:
        missing = {name for name, included in selection.items() if included} - {row['file'] for row in rows}
        if missing:
            raise ValueError('Selected radial files are missing; refresh and review the merging table: '
                             + ', '.join(sorted(missing)))
    result = {}
    for row in rows:
        if not row['included']:
            continue
        data = load_curve(analysis, row)
        sample = result.setdefault(row['sample'], {key: [] for key in ('q', 'I', 'error', 'dq', 'det', 'scan', 'frame', 'file')})
        for key, value in zip(('q', 'I', 'error', 'dq'), data.T):
            sample[key].append(value)
        for key, value in [('det', row['distance_m']), ('scan', row['scan']), ('frame', row['frame']), ('file', row['file'])]:
            sample[key].append(value)
    print(f"Merge review: {sum(len(sample['q']) for sample in result.values())} selected measurements, "
          f"{len(result)} sample groups; table: {filename if selection is not None else 'not saved (all eligible files)'}")
    return result
