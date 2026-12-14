"""Configuration and selection editing shared by GUI-independent callers."""
import csv
import io
from pathlib import Path
import re
import sys

from metadata_html import format_exclusion_selection, parse_exclusion_selection


def add_options(parser):
    parser.add_argument('config', nargs='?', help='Config YAML; omitted uses the active experiment.')
    parser.add_argument('--check-config', action='store_true', help='Adapt/check the config and report changes without processing data.')
    parser.add_argument('--set', action='append', default=[], metavar='KEY=VALUE',
                        help='Save a YAML value, e.g. merging_settings.skip_start[1.9]=5. Repeatable.')
    parser.add_argument('--include-scans', default='', metavar='SCANS', help='Comma-separated scans or inclusive ranges.')
    parser.add_argument('--exclude-scans', default='', metavar='SCANS', help='Comma-separated scans or inclusive ranges.')


def normalize_paths(args):
    for name in ('config', 'apply_exclusions', 'apply_table', 'apply_background_table', 'apply_incoherent_table'):
        value = getattr(args, name, None)
        if value:
            setattr(args, name, str(Path(value).resolve()))
    if args.config:
        # Legacy metadata helpers resolve the registry using argv[1].
        sys.argv = [sys.argv[0], args.config]


def config_path(explicit=None):
    if explicit:
        return Path(explicit)
    from utils import CURRENT_DIR
    pointer = Path(CURRENT_DIR) / '.active_experiment.txt'
    if pointer.is_file():
        return Path(pointer.read_text().strip()) / 'config_experiment.yaml'
    candidate = Path.cwd() / 'config_experiment.yaml'
    if candidate.is_file():
        return candidate
    raise ValueError('Provide a configuration YAML path or select an active experiment first.')


def update_config(args, current, inventory=False):
    """Only explicit edits write the YAML. Preserve its comments and formatting."""
    inventory_edit = inventory and (args.include_scans or args.exclude_scans or args.apply_exclusions)
    if not args.set and not inventory_edit:
        return current
    from ruamel.yaml import YAML
    from ruamel.yaml.scalarstring import DoubleQuotedScalarString
    from utils import parse_scan_list
    yaml = YAML()
    yaml.preserve_quotes = True
    filename = config_path(args.config)
    with filename.open(encoding='utf-8') as stream:
        document = yaml.load(stream)

    def quoted(value):
        if isinstance(value, str):
            return DoubleQuotedScalarString(value)
        if isinstance(value, list):
            return [quoted(item) for item in value]
        if isinstance(value, dict):
            return {key: quoted(item) for key, item in value.items()}
        return value

    for assignment in args.set:
        key, separator, raw = assignment.partition('=')
        if not separator or not re.fullmatch(r'[A-Za-z_]\w*(?:\.[A-Za-z_]\w*|\[[^\[\]]+\])*', key):
            raise ValueError('Use --set section.key=VALUE or section.mapping[1.9]=VALUE.')
        tokens = [name if name else yaml.load(bracket)
                  for name, bracket in re.findall(r'([A-Za-z_]\w*)|\[([^\[\]]+)\]', key)]
        if any(not isinstance(token, (str, int, float)) or isinstance(token, bool) for token in tokens):
            raise ValueError('Configuration keys must be text or numbers.')
        if tokens[0] not in document:
            raise ValueError(f'Unknown configuration section: {tokens[0]}')
        target = document
        for token in tokens[:-1]:
            if token not in target:
                target[token] = {}
            target = target[token]
            if not isinstance(target, dict):
                raise ValueError(f'{key}: parent is not a configuration mapping.')
        target[tokens[-1]] = quoted(yaml.load(raw))
    if inventory_edit:
        control = document.setdefault('pipeline_control', {})
        excluded = set(parse_scan_list(control.get('exclude_files', [])))
        if args.apply_exclusions:
            seen = set()
            with open(args.apply_exclusions, newline='', encoding='utf-8-sig') as stream:
                reader = csv.DictReader(stream)
                if not {'scan', 'excluded'}.issubset(reader.fieldnames or []):
                    raise ValueError('The inventory CSV must contain scan and excluded columns.')
                for row in reader:
                    scan = int(row['scan'])
                    flag = row['excluded'].strip().lower()
                    if scan in seen or flag not in ('true', 'false', '1', '0'):
                        raise ValueError('Duplicate scan or invalid excluded flag in inventory CSV.')
                    seen.add(scan)
                    excluded.add(scan) if flag in ('true', '1') else excluded.discard(scan)
        excluded.difference_update(parse_exclusion_selection(args.include_scans))
        excluded.update(parse_exclusion_selection(args.exclude_scans))
        # A scalar also avoids round-trip comment-placement problems when a
        # previously nonempty block sequence becomes empty.
        control['exclude_files'] = DoubleQuotedScalarString(format_exclusion_selection(excluded))
    if 'exclude_files' in document.get('pipeline_control', {}):
        document['pipeline_control']['exclude_files'] = DoubleQuotedScalarString(
            format_exclusion_selection(document['pipeline_control']['exclude_files']))
    serialized = io.StringIO()
    yaml.dump(document, serialized)
    content = serialized.getvalue()
    # Validate with the same reader used by the processing modules before
    # replacing the user's configuration.
    import yaml as standard_yaml
    standard_yaml.safe_load(content)
    temporary = filename.with_suffix(filename.suffix + '.tmp')
    temporary.write_text(content, encoding='utf-8')
    temporary.replace(filename)
    print(f'Saved configuration: {filename.resolve()}')
    return document
