"""Add missing configuration fields and retain an in-file compatibility report.

This module has no GUI or scientific-library dependencies. Both front ends use
the same loader; unchanged configurations are neither rewritten nor re-reported.
"""
from collections.abc import Mapping
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import io
from pathlib import Path

from ruamel.yaml import YAML
import yaml as standard_yaml

REPORT_KEY = '_darepy_config_report'
SCHEMA_VERSION = 1
DEFAULTS_FILE = Path(__file__).with_name('config_defaults.yaml')
# Contents are experiment-specific, rather than fixed field names.
DYNAMIC_MAPS = {
    'beam_center_mask.scans', 'calibration_samples.empty_cell', 'calibration_samples.thickness',
    'detector_geometry.beam_center_guess', 'detector_geometry.beamstopper_coordinates',
    'detector_geometry.transmission_coordinates', 'merging_settings.skip_start', 'merging_settings.skip_end',
}
MEASURED_FIELDS = {
    'instrument_setup.which_instrument', 'beam_center_mask.scans', 'beam_center_mask.scan_nr',
    'detector_geometry.beam_center_guess', 'detector_geometry.beamstopper_coordinates',
    'detector_geometry.transmission_coordinates', 'calibration_samples.thickness',
    'resolution_settings.source_slit_x', 'resolution_settings.source_slit_y',
    'resolution_settings.sample_slit_x', 'resolution_settings.sample_slit_y',
    'transmission_setup.dist_trans_measurements',
}
UNION_TYPES = {'resolution_settings.' + name for name in ('source_slit_x', 'source_slit_y', 'sample_slit_x', 'sample_slit_y')}


def ensure_config_compatible(filename, notify=print, roundtrip=False):
    filename = Path(filename).resolve()
    original = filename.read_text(encoding='utf-8-sig')
    yaml = YAML()
    yaml.preserve_quotes = True
    document = yaml.load(original)
    if document is None:
        document = {}
    if not isinstance(document, Mapping):
        raise ValueError('The experiment configuration must be a YAML mapping.')
    schema_text = DEFAULTS_FILE.read_text(encoding='utf-8')
    defaults = yaml.load(schema_text)
    fingerprint = hashlib.sha256((str(SCHEMA_VERSION) + schema_text).encode()).hexdigest()
    paths = document.get('analysis_paths', {})
    project = paths.get('project_base') if isinstance(paths, Mapping) else None
    project = Path(project) if project else filename.parent
    if not project.is_absolute():
        project = filename.parent / project
    defaults['analysis_paths'].update(project_base=str(filename.parent),
                                     raw_data=str(project / 'raw_data'),
                                     scripts_dir=str(Path(__file__).resolve().parents[2]))
    added, extra, conflicts = [], [], []

    def fill(target, template, path=''):
        for key, default in template.items():
            field = f'{path}.{key}' if path else str(key)
            if field in ('analysis_paths.project_base', 'analysis_paths.raw_data', 'analysis_paths.scripts_dir') and key in target and target[key] is None:
                target[key] = deepcopy(default)
                added.append(field)
            if key not in target:
                if isinstance(default, Mapping):
                    target[key] = {}
                    if not default:
                        added.append(field)
                    fill(target[key], default, field)
                else:
                    target[key] = deepcopy(default)
                    added.append(field)
            elif isinstance(default, Mapping):
                if target[key] is None:
                    target[key] = {}
                    added.append(field)
                if not isinstance(target[key], Mapping):
                    conflicts.append(field + ': expected a mapping; existing value preserved')
                elif field not in DYNAMIC_MAPS:
                    fill(target[key], default, field)
            elif default is not None and target[key] is not None and field not in UNION_TYPES:
                value = target[key]
                valid = (isinstance(value, bool) if isinstance(default, bool) else
                         isinstance(value, (int, float)) and not isinstance(value, bool) if isinstance(default, (int, float)) else
                         isinstance(value, list) if isinstance(default, list) else
                         isinstance(value, str))
                # Exclusions support the historical integer/list representations.
                if field == 'pipeline_control.exclude_files' and isinstance(value, (int, list)):
                    valid = True
                if not valid:
                    conflicts.append(field + ': unexpected value type; existing value preserved')
        for key in target:
            if key not in template and not str(key).startswith('_'):
                extra.append(f'{path}.{key}' if path else str(key))

    fill(document, defaults)
    report = document.get(REPORT_KEY, {})
    if not isinstance(report, Mapping):
        raise ValueError(f'{REPORT_KEY} is reserved for the compatibility report; rename the existing field.')
    extras = sorted(extra)
    conflicts = sorted(conflicts)
    def unresolved(field):
        value = document
        for key in field.split('.'):
            if not isinstance(value, Mapping):
                return True
            value = value.get(key)
        return value is None or value == {} or value == [] or value == ''
    review = sorted(set(report.get('review_required', [])) | (set(added) & MEASURED_FIELDS))
    review = [field for field in review if unresolved(field)]
    changed = (not report or added or report.get('schema_fingerprint') != fingerprint
               or list(report.get('possibly_unused_fields', [])) != extras
               or list(report.get('type_warnings', [])) != conflicts
               or list(report.get('review_required', [])) != review)
    if changed:
        now = datetime.now(timezone.utc).isoformat(timespec='seconds')
        event = {'checked_utc': now, 'added_fields': sorted(added),
                 'possibly_unused_fields': extras, 'type_warnings': conflicts}
        history = list(report.get('history', []))
        history.append(event)
        document[REPORT_KEY] = {
            'schema_version': SCHEMA_VERSION, 'schema_fingerprint': fingerprint,
            'first_checked_utc': report.get('first_checked_utc', now), 'last_updated_utc': now,
            'possibly_unused_fields': extras, 'type_warnings': conflicts,
            'review_required': review, 'history': history,
        }
        buffer = io.StringIO()
        yaml.dump(document, buffer)
        content = buffer.getvalue()
        # All callers must be able to read the result before the original is replaced.
        standard_yaml.safe_load(content)
        temporary = filename.with_suffix(filename.suffix + '.tmp')
        temporary.write_text(content, encoding='utf-8')
        temporary.replace(filename)
        if notify is not None:
            messages = [f'[CONFIG CHECK] {filename.name}: {len(added)} missing fields added. Existing values and extra fields preserved.']
            if added:
                messages.append('Added: ' + ', '.join(sorted(added)))
            if extras:
                messages.append('Possibly unused fields (kept): ' + ', '.join(extras))
            if conflicts:
                messages.append('Review value types: ' + '; '.join(conflicts))
            if review:
                messages.append('Measured settings still need review: ' + ', '.join(review))
            messages.append(f'Compatibility history saved inside {REPORT_KEY}; unchanged checks will be silent.')
            notify('\n'.join(messages))
        original = content
    return document if roundtrip else standard_yaml.safe_load(original)
