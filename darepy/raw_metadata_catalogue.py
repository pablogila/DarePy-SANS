"""Create a self-contained, filterable catalogue directly from raw NeXus files."""
import argparse
import json
import re
from pathlib import Path

import h5py
import numpy as np


def read_catalogue(raw):
    measurements, frames, issues = [], [], []
    fields = {
        'sample': ('sample/name', 'text'),
        'collimation': ('SANS-LLB/collimator/geometry/size', 'metres'),
        'distance': ('SANS-LLB/central_detector/distance', 'metres'),
        'monitor0': ('monitor0/integral', 'sum'),
        'monitor1': ('monitor1/integral', 'sum'),
        'monitor2': ('monitor2/integral', 'sum'),
        'protons': ('protoncount/integral', 'sum'),
        'time': ('control/count_time', 'sum'),
        'start': ('start_time', 'text'),
    }
    for slit in range(7):
        for key, suffix in [('x_open', 'x_gap'), ('y_open', 'y_gap'),
                            ('x_center', 'motors/x_center'), ('y_center', 'motors/y_center')]:
            fields[f's{slit}_{key}'] = (f'SANS-LLB/collimator/slit{slit}/{suffix}', 'value')
    for path in sorted(raw.rglob('*.hdf')):
        match = re.search(r'n(\d+)', path.stem)
        base = {'scan': int(match[1]) if match else path.stem,
                'file': str(path.relative_to(raw))}
        try:
            with h5py.File(path, 'r') as handle:
                arrays = {}
                for key, (source, mode) in fields.items():
                    full = 'entry0/' + source
                    if full not in handle:
                        arrays[key] = []
                        issues.append(f'{path.name}: missing {source}')
                        continue
                    values = np.asarray(handle[full]).reshape(-1)
                    arrays[key] = [v.decode('utf-8', errors='replace') if isinstance(v, bytes)
                                   else v.item() if hasattr(v, 'item') else v for v in values]
                    if mode == 'metres':
                        arrays[key] = [v / 1000 for v in arrays[key]]
                shape = handle['entry0/central_data/data'].shape
                count = int(np.prod(shape[:-2])) if len(shape) > 2 else 1
                row = dict(base, frames=count, frame='all')
                for key, (_, mode) in fields.items():
                    values = arrays[key]
                    if not values:
                        row[key] = None
                    elif mode == 'sum':
                        row[key] = sum(values)
                    else:
                        unique = list(dict.fromkeys(values))
                        row[key] = unique[0] if len(unique) == 1 else unique
                measurements.append(row)
                for index in range(count):
                    frame = dict(base, frames=count, frame=index + 1)
                    for key, values in arrays.items():
                        # Do not assign a measurement total to individual frames.
                        frame[key] = values[index] if len(values) == count else (
                            values[0] if len(values) == 1 and fields[key][1] != 'sum' else None)
                    frames.append(frame)
        except (OSError, KeyError, ValueError) as error:
            measurements.append(dict(base, sample='Unreadable file', error=str(error)))
            issues.append(f'{path.name}: {error}')
    return measurements, frames, issues


HTML = r'''<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Raw measurement catalogue</title>
<style>
body{font:14px system-ui,sans-serif;margin:20px;color:#192a38;background:#f5f7fa}h1{font-size:24px;margin-bottom:8px}
button,input,select{font:inherit;padding:6px;border:1px solid #b8c4ce;border-radius:4px}button{cursor:pointer;background:white}
.tools{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin:12px 0}details{background:white;padding:10px;margin:10px 0;border:1px solid #d2dce5}
#columns{display:flex;flex-wrap:wrap;gap:12px}#columns label{white-space:nowrap}.table{max-height:70vh;overflow:auto;border:1px solid #bdcbd7;background:white}
table{border-collapse:separate;border-spacing:0;white-space:nowrap;font-variant-numeric:tabular-nums}th,td{padding:7px 10px;border-bottom:1px solid #e0e5eb;border-right:1px solid #e9edf0;text-align:right}
th{background:#e8eef5;cursor:pointer}thead{position:sticky;top:0;z-index:2}td:nth-child(3){text-align:left}tr.selected td{background:#def0fc}tbody tr:hover td{background:#eff6fb}
thead input{width:110px;font-size:12px;padding:4px}.muted{color:#536678}#status{font-weight:600}textarea{width:98%;height:60px}#issues{white-space:pre-wrap;max-height:180px;overflow:auto}
</style>
<h1>Raw measurement catalogue</h1>
<div class="muted" id="source"></div>
<p>One row per measurement. Monitors, integrated proton counts and acquisition time are summed over frames.
Switch to individual frames to inspect their original values. Slit openings and centres are in mm; distances are in m.
Missing values are shown as —. All raw files are included, regardless of pipeline exclusions.</p>
<div class="tools"><input id="search" placeholder="Search any value or sample name" size="36">
<label><input type="checkbox" id="frameMode"> Show individual frames</label>
<button id="reset">Reset filters</button><span id="status"></span></div>
<details><summary>Choose columns</summary><div class="tools"><button id="allCols">Show all</button><button id="basicCols">Basic columns</button></div><div id="columns"></div></details>
<p class="muted">Click a heading to sort. Filters accept text, a number, a range such as 1.8..2.0, or comparisons such as &gt;1000. Filters also apply to hidden columns.</p>
<div class="tools"><button id="selectVisible">Select shown measurements</button><button id="clearSelection">Clear selection</button><button id="copy">Copy selected scan numbers</button><button id="export">Download displayed columns for selected rows (CSV)</button><span id="selection"></span></div>
<div class="table"><table><thead id="head"></thead><tbody id="body"></tbody></table></div>
<details><summary>Selected scan numbers</summary><textarea id="scanList" readonly></textarea></details>
<details><summary id="issueTitle">Read notes</summary><div id="issues"></div></details>
<script>
const DATA=__DATA__;
const columns=[['scan','Measurement'],['sample','Sample name'],['collimation','Collimation [m]'],['distance','Detector [m]'],['monitor0','Monitor 0'],['monitor1','Monitor 1'],['monitor2','Monitor 2'],['protons','Integrated proton counts'],['time','Time [s]'],['frames','Frames'],['frame','Frame'],['start','Start time'],['file','Raw file']];
for(let s=0;s<7;s++)for(const [key,label] of [['x_open','X opening'],['y_open','Y opening'],['x_center','X centre'],['y_center','Y centre']])columns.push([`s${s}_${key}`,`Slit ${s}: ${label} [mm]`]);
let visible=new Set(columns.map(c=>c[0])),filters={},sortKey='scan',direction=1,shown=[];
let selected=new Set();try{selected=new Set(JSON.parse(localStorage.getItem('rawCatalogueSelection:'+DATA.source)||'[]'))}catch(e){}
const el=id=>document.getElementById(id);
const format=v=>v==null?'—':Array.isArray(v)?v.map(format).join(' | '):typeof v==='number'?Number.isInteger(v)?String(v):String(Number(v.toFixed(6))):String(v);
function matches(value,term){if(!term)return true;const vals=Array.isArray(value)?value:[value];return vals.some(v=>{if(v==null)return false;let m=term.match(/^\s*(-?[\d.]+)\s*\.\.\s*(-?[\d.]+)\s*$/);if(m)return Number(v)>=Number(m[1])&&Number(v)<=Number(m[2]);m=term.match(/^\s*(>=|<=|>|<|=)\s*(-?[\d.]+)\s*$/);if(m){const a=Number(v),b=Number(m[2]);return m[1]==='>'?a>b:m[1]==='<'?a<b:m[1]==='>='?a>=b:m[1]==='<='?a<=b:a===b}if(typeof v==='number'&&term.trim()!==''&&Number.isFinite(Number(term)))return Math.abs(v-Number(term))<1e-6;return String(v).toLowerCase().includes(term.toLowerCase())})}
function selection(){el('selection').textContent=`${selected.size} measurements selected`;el('scanList').value=[...selected].sort((a,b)=>a-b).join(', ');try{localStorage.setItem('rawCatalogueSelection:'+DATA.source,JSON.stringify([...selected]))}catch(e){}}
function render(){const query=el('search').value.toLowerCase();const source=el('frameMode').checked?DATA.frames:DATA.measurements;
shown=source.filter(r=>(!query||Object.values(r).some(v=>format(v).toLowerCase().includes(query)))&&Object.entries(filters).every(([k,v])=>matches(r[k],v)));
shown.sort((a,b)=>{let x=a[sortKey],y=b[sortKey];return direction*(typeof x==='number'&&typeof y==='number'?x-y:format(x).localeCompare(format(y),undefined,{numeric:true}))});
el('body').replaceChildren();for(const r of shown){const tr=document.createElement('tr');tr.className=selected.has(r.scan)?'selected':'';const td=document.createElement('td'),box=document.createElement('input');box.type='checkbox';box.checked=selected.has(r.scan);box.onchange=()=>{box.checked?selected.add(r.scan):selected.delete(r.scan);render()};td.append(box);tr.append(td);for(const [key] of columns){if(!visible.has(key))continue;const cell=document.createElement('td');cell.textContent=format(r[key]);tr.append(cell)}el('body').append(tr)}
el('status').textContent=`${shown.length} / ${source.length} ${el('frameMode').checked?'frames':'measurements'}`;selection()}
function headers(){el('head').replaceChildren();const a=document.createElement('tr'),b=document.createElement('tr');a.append(document.createElement('th'));b.append(document.createElement('th'));for(const [key,label] of columns){if(!visible.has(key))continue;const th=document.createElement('th');th.textContent=label+(sortKey===key?(direction===1?' ▲':' ▼'):'');th.onclick=()=>{direction=sortKey===key?-direction:1;sortKey=key;headers()};a.append(th);const filter=document.createElement('input');filter.placeholder='Filter…';filter.value=filters[key]||'';filter.oninput=()=>{filters[key]=filter.value;render()};const cell=document.createElement('th');cell.append(filter);b.append(cell)}el('head').append(a,b);render()}
for(const [key,label] of columns){const labelEl=document.createElement('label'),box=document.createElement('input');box.type='checkbox';box.checked=visible.has(key);box.dataset.key=key;box.onchange=()=>{box.checked?visible.add(key):visible.delete(key);headers()};labelEl.append(box,document.createTextNode(label));el('columns').append(labelEl)}
function setColumns(keys){visible=new Set(keys);for(const box of el('columns').querySelectorAll('input'))box.checked=visible.has(box.dataset.key);headers()}
el('allCols').onclick=()=>setColumns(columns.map(c=>c[0]));el('basicCols').onclick=()=>setColumns(columns.slice(0,10).map(c=>c[0]));el('search').oninput=render;el('frameMode').onchange=render;el('reset').onclick=()=>{filters={};el('search').value='';headers()};
el('selectVisible').onclick=()=>{shown.forEach(r=>selected.add(r.scan));render()};el('clearSelection').onclick=()=>{selected.clear();render()};
el('copy').onclick=async()=>{try{await navigator.clipboard.writeText(el('scanList').value);el('copy').textContent='Copied'}catch(e){el('scanList').select();document.execCommand('copy')}};
el('export').onclick=()=>{const cols=columns.filter(c=>visible.has(c[0])),escape=v=>'"'+format(v).replaceAll('"','""')+'"';const rows=[cols.map(c=>escape(c[1])).join(','),...shown.filter(r=>selected.has(r.scan)).map(r=>cols.map(c=>escape(r[c[0]])).join(','))];const url=URL.createObjectURL(new Blob(['\ufeff'+rows.join('\r\n')],{type:'text/csv;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download='selected_raw_metadata.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)};
el('source').textContent=DATA.source;el('issues').textContent=DATA.issues.join('\n')||'All requested metadata were read successfully.';el('issueTitle').textContent=`Read notes (${DATA.issues.length})`;headers();
</script></html>'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('raw_folder', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    measurements, frames, issues = read_catalogue(args.raw_folder)
    data = dict(source=str(args.raw_folder.resolve()), measurements=measurements, frames=frames, issues=issues)
    payload = json.dumps(data, ensure_ascii=True, allow_nan=False).replace('<', '\\u003c')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(HTML.replace('__DATA__', payload), encoding='utf-8')
    print(f'{len(measurements)} measurements; {len(frames)} frames; {len(issues)} read notes')
    print(args.output.resolve())


if __name__ == '__main__':
    main()
