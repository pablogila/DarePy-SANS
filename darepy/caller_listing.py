# -*- coding: utf-8 -*-
from pathlib import Path
import sys
import os
import argparse

# ==========================================
# %% DYNAMIC PATH INJECTION
# ==========================================
# 1. Get the current directory (darepy/)
current_dir = os.path.dirname(os.path.abspath(__file__))
# 2. Point to the codes/ subfolder where utils.py lives
codes_dir = os.path.join(current_dir, 'codes')

# 3. Add it to the system path
if codes_dir not in sys.path:
    sys.path.insert(0, codes_dir)

# Now we can safely import your tools from the codes/ folder
from utils import load_config, load_instrument_registry
import prepare_input as org

from cli_config import add_options, normalize_paths, update_config

def run_path_validation(configuration, ext_cfg):
    """
    Performs the Dry Run validation logic to ensure all paths
    and critical files defined in Global Setup exist.
    """
    print("\n" + "="*40)
    print("      DAREPY-SANS: DRY-RUN VALIDATION")
    print("="*40)

    errors = 0
    # 1. Validate Scripts/Codes Directory
    c_dir = Path(configuration['analysis']['scripts_dir'])
    if not c_dir.exists():
        print(f"❌ [ERROR] Scripts directory NOT FOUND: {c_dir}")
        errors += 1
    else:
        print(f"✅ [OK] Scripts directory found.")

    # 2. Validate Raw Data Path
    p_raw = Path(configuration['analysis']['path_hdf_raw'])
    if not p_raw.exists():
        print(f"❌ [ERROR] Raw data path NOT FOUND: {p_raw}")
        errors += 1
    else:
        print(f"✅ [OK] Raw data path found.")

    # 3. Validate Efficiency Map from Registry
    inst = ext_cfg['instrument_setup']['which_instrument']
    registry = load_instrument_registry()

    # Get the filename from the registry and check the codes folder
    map_name = registry.get(inst, {}).get('efficiency_map', 'none')
    eff_path = c_dir / 'darepy/codes' / map_name

    if not eff_path.exists():
        print(f"❌ [ERROR] Efficiency map '{map_name}' NOT FOUND in codes folder.")
        errors += 1
    else:
        print(f"✅ [OK] Efficiency map verified: {map_name}")

    print("="*40)
    return errors == 0

def run_listing(configuration, result):
    print("\n" + "="*40)
    print("--- Listing and Parsing HDF5 Files ---")
    print("="*40)

    class_files = org.list_files(configuration, result)

    if not class_files or not class_files.get('name_hdf'):
        print("\n[FATAL ERROR] No valid HDF5 files found.")
        return None

    print(f"✅ SUCCESS: Indexed {len(class_files.get('name_hdf', []))} files.")
    return class_files

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="List raw measurements and edit global exclusions without the GUI.")
    add_options(parser)
    parser.add_argument('--apply-exclusions', metavar='CSV', help='Apply the editable all_files.csv excluded flags to config.')
    args = parser.parse_args()
    normalize_paths(args)
    ext_cfg = update_config(args, load_config(), inventory=True)
    if args.check_config:
        print('Configuration check complete. No measurements processed.')
        raise SystemExit(0)
    if args.config:
        os.chdir(Path(args.config).parent)

    # Define the project path
    p_base = ext_cfg['analysis_paths']['project_base']
    path_dir = Path(p_base)
    sample_environment = dict.fromkeys(('electromagnet', 'water_bath', 'syringe_pumps'), False)
    sample_environment.update(ext_cfg.get('sample_environment', {}))
    # --- THE ROBUST CONFIGURATION ---
    configuration = {
        'experiment': {
            'sample_environment': sample_environment
        },
        'analysis': {
            'path_dir': str(path_dir),
            'path_hdf_raw': ext_cfg['analysis_paths']['raw_data'],
            'scripts_dir': ext_cfg['analysis_paths']['scripts_dir'],
            'add_id': ext_cfg.get('analysis_flags', {}).get('add_id', ''),
            'exclude_files': ext_cfg['pipeline_control'].get('exclude_files', []),
            'sum_repeated_2d_runs': ext_cfg['pipeline_control'].get('sum_repeated_2d_runs', False),
            'merge_names': ext_cfg['pipeline_control'].get('merge_names', {}),
            'force_reintegrate': ext_cfg.get('pipeline_control', {}).get('force_reintegrate', False),
        }
    }

    # --- DRY RUN LOGIC ---
    # Lookup dry_run from analysis_paths
    is_dry_run = ext_cfg.get('analysis_paths', {}).get('dry_run', False)

    if is_dry_run:
        success = run_path_validation(configuration, ext_cfg)
        if not success:
            # STOP if paths are wrong
            print("\n🛑 Dry Run Failed. Please fix your paths in Tab 1 and try again.")
            sys.exit(1)
        else:
            # KEEP GOING if paths are correct
            print("\n✨ Dry Run Successful! Path validation passed. Proceeding to scan...")
    if not is_dry_run or success:
        result = {'overview': {}}
        run_listing(configuration, result)
