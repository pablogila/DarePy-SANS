"""Offline measurement list with exclusion selection shared with the GUI."""
import json
import re
from pathlib import Path


def parse_exclusion_selection(text):
    """Validate the complete clipboard value before changing configuration."""
    text = str(text).strip()
    if text.lower() in ('', 'none', '[]'):
        return []
    if not re.fullmatch(r"\d+(?:\s*:\s*\d+)?(?:\s*,\s*\d+(?:\s*:\s*\d+)?)*", text):
        raise ValueError("Use comma-separated scan numbers or ranges, for example 13578:13588, 13600.")
    scans = set()
    for token in text.split(','):
        ends = [int(value) for value in token.strip().split(':')]
        start, end = ends[0], ends[-1]
        if end < start or end - start > 100000:
            raise ValueError("Invalid scan range.")
        scans.update(range(start, end + 1))
    return sorted(scans)


def format_exclusion_selection(values):
    """Represent consecutive scans as inclusive ranges, preserving every scan."""
    if values is None or isinstance(values, (str, int)):
        text = str(values) if values is not None else ''
    else:
        text = ', '.join(map(str, values))
    scans = parse_exclusion_selection(text)
    parts = []
    index = 0
    while index < len(scans):
        start = end = scans[index]
        index += 1
        while index < len(scans) and scans[index] == end + 1:
            end = scans[index]
            index += 1
        parts.append(str(start) if start == end else f'{start}:{end}')
    return ', '.join(parts)


def read_measurement_html(filename):
    """Read the existing HTML's data without evaluating its JavaScript."""
    text = Path(filename).read_text(encoding='utf-8')
    marker = 'const data='
    start = text.index(marker) + len(marker)
    data, _ = json.JSONDecoder().raw_decode(text[start:])
    if not isinstance(data.get('rows'), list):
        raise ValueError('The HTML file does not contain a measurement list.')
    return data['rows']


def write_measurement_html(filename, table, excluded):
    rows = [dict(zip(table, values)) for values in zip(*table.values())]
    def native(value):
        if hasattr(value, 'tolist'):
            return value.tolist()
        return str(value)
    payload = json.dumps(dict(rows=rows, excluded=sorted(set(map(int, excluded)))),
                         default=native, ensure_ascii=True).replace('<', '\\u003c')
    Path(filename).write_text(PAGE.replace('__DATA__', payload), encoding='utf-8')


PAGE = r'''<!doctype html><html lang="en"><meta charset="utf-8"><title>All measurements — exclusions</title>
<style>body{font:14px system-ui;margin:20px;color:#203040}button,input,textarea{font:inherit;padding:7px}button{cursor:pointer}table{border-collapse:collapse;white-space:nowrap}td,th{padding:7px;border:1px solid #d7dfe6;text-align:left}th{background:#e9eff6;cursor:pointer}thead{position:sticky;top:0}tr.excluded{background:#ffe1dd}.table{overflow:auto;max-height:60vh}textarea{width:95%;height:60px}.tools{display:flex;gap:12px;align-items:center;margin:12px 0;flex-wrap:wrap}[aria-invalid=true]{border:2px solid #b42318}#error{color:#b42318;min-height:20px}</style>
<h1>All measurements</h1><p>Tick rows to exclude, or edit the exclusion field below. Both controls stay synchronized. Use commas and inclusive ranges, for example <b>13578:13588, 13600</b>.</p>
<div class="tools"><input id="search" placeholder="Search sample, scan or metadata" size="40"><label><input type="checkbox" id="hideExcluded"> Hide excluded</label><button id="excludeShown">Exclude shown</button><button id="includeShown">Include shown</button><button id="refresh">Refresh list</button><span id="status"></span></div>
<div class="table"><table><thead id="head"></thead><tbody id="body"></tbody></table></div>
<h2>Exclusions</h2><label for="selection">Editable scan numbers and ranges</label><br><textarea id="selection" spellcheck="false" placeholder="Example: 13578:13588, 13600"></textarea>
<div id="error" role="alert"></div><div class="tools"><input id="range" placeholder="Range, e.g. 13578:13588" aria-label="Scan range"><button id="excludeRange">Exclude range</button><button id="includeRange">Include range</button><button id="copy">Copy exclusions</button><span id="message"></span></div>
<p>After copying, paste into <b>exclude_files</b> in panel <b>2. Pipeline control</b>. Click <b>LIST ALL MEASUREMENTS</b> to save settings and rebuild the metadata, then <b>Refresh list</b> here to reload the generated HTML. Refresh alone does not read new raw files or save exclusions.</p>
<script>
const data=__DATA__,excluded=new Set(data.excluded),columns=Object.keys(data.rows[0]||{});let shown=[],key='scan',direction=1;const el=id=>document.getElementById(id);
function parseScans(text){const out=new Set();if(!text.trim())return out;for(const token of text.split(',')){const match=token.trim().match(/^(\d+)(?:\s*:\s*(\d+))?$/);if(!match)throw Error('Use scan numbers and ranges separated by commas, e.g. 13578:13588, 13600.');let start=Number(match[1]),end=Number(match[2]??match[1]);if(!Number.isSafeInteger(start)||!Number.isSafeInteger(end)||end<start||end-start>100000)throw Error('Invalid range: use increasing whole scan numbers (maximum 100001 scans per range).');for(let scan=start;scan<=end;scan++)out.add(scan)}return out}
function formatScans(values){const scans=[...values].sort((a,b)=>a-b),parts=[];for(let i=0;i<scans.length;i++){const first=scans[i];while(i+1<scans.length&&scans[i+1]===scans[i]+1)i++;parts.push(first===scans[i]?String(first):`${first}:${scans[i]}`)}return parts.join(', ')}
function error(message){el('error').textContent=message;el('selection').setAttribute('aria-invalid',message?'true':'false')}
function syncEditor(){try{const values=parseScans(el('selection').value);excluded.clear();values.forEach(n=>excluded.add(n));error('');return true}catch(e){error(e.message);return false}}
function render(preserveEditor=false){const term=el('search').value.toLowerCase();shown=data.rows.filter(r=>(!el('hideExcluded').checked||!excluded.has(Number(r.scan)))&&Object.values(r).some(v=>String(v).toLowerCase().includes(term)));shown.sort((a,b)=>direction*String(a[key]).localeCompare(String(b[key]),undefined,{numeric:true}));el('body').replaceChildren();for(const row of shown){const tr=document.createElement('tr');tr.className=excluded.has(Number(row.scan))?'excluded':'';const td=document.createElement('td'),box=document.createElement('input');box.type='checkbox';box.checked=excluded.has(Number(row.scan));box.onchange=()=>{if(!syncEditor()){box.checked=excluded.has(Number(row.scan));return}box.checked?excluded.add(Number(row.scan)):excluded.delete(Number(row.scan));el('message').textContent='';render()};td.append(box);tr.append(td);for(const name of columns){const cell=document.createElement('td');cell.textContent=row[name]??'';tr.append(cell)}el('body').append(tr)}if(!preserveEditor)el('selection').value=formatScans(excluded);el('status').textContent=`${shown.length} / ${data.rows.length} measurements; ${excluded.size} excluded`}
const header=document.createElement('tr'),first=document.createElement('th');first.textContent='Exclude';header.append(first);for(const name of columns){const th=document.createElement('th');th.textContent=name;th.onclick=()=>{direction=key===name?-direction:1;key=name;render(true)};header.append(th)}el('head').append(header);
el('selection').oninput=()=>{el('message').textContent='';if(syncEditor())render(true)};
el('selection').onblur=()=>{if(syncEditor())render()};
el('search').oninput=()=>render(true);el('hideExcluded').onchange=()=>render(true);
for(const [id,remove] of [['excludeShown',false],['includeShown',true]])el(id).onclick=()=>{if(!syncEditor())return;shown.forEach(r=>remove?excluded.delete(Number(r.scan)):excluded.add(Number(r.scan)));render()};
for(const [id,remove] of [['excludeRange',false],['includeRange',true]])el(id).onclick=()=>{if(!syncEditor())return;try{if(!el('range').value.trim())throw Error('Enter a scan number or range first.');const values=parseScans(el('range').value);values.forEach(n=>remove?excluded.delete(n):excluded.add(n));el('message').textContent='';render()}catch(e){error(e.message)}};
el('copy').onclick=async()=>{if(!syncEditor())return;render();try{await navigator.clipboard.writeText(el('selection').value);el('message').textContent='Copied. Paste into exclude_files in panel 2.'}catch(e){el('selection').focus();el('selection').select();el('message').textContent='Press Ctrl+C, then paste into exclude_files in panel 2.'}};
el('refresh').onclick=()=>{const original=formatScans(new Set(data.excluded));if(el('selection').value!==original&&!window.confirm('Reload this HTML list? Changes not saved in the configuration will be lost.'))return;window.location.reload()};render();
</script></html>'''
