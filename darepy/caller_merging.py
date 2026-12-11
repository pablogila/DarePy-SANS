# -*- coding: utf-8 -*-
"""
DarePy-SANS: Post-Processing & Merging Caller
Orchestrates a 4-step modular pipeline:
1. Overlay/Noise Analysis, 2. Stitched Merging,
3. Scaled Sample-Background Subtraction, 4. Incoherent Subtraction
"""

import sys
import os
import argparse

# 1. Get the directory of the current script (darepy/codes/)
current_script_dir = os.path.dirname(os.path.abspath(__file__))
# 2. Go up one level to find utils.py (in darepy/)
parent_dir = os.path.dirname(current_script_dir)

if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)


# 2. Point directly to the 'codes' subdirectory where utils.py and backends live
codes_dir = os.path.join(parent_dir, "darepy/codes")

if codes_dir not in sys.path:
    sys.path.insert(0, codes_dir)

# 3. Now you can safely import utils
from utils import load_config, parse_scan_list
from merging_review import load_for_merging
from cli_config import add_options, normalize_paths, update_config
from metadata_html import parse_exclusion_selection

# ==========================================
# %% STANDARD IMPORTS
# ==========================================
import post_processing as pp


# ==========================================
# STEP 0: LOAD CONFIGURATION
# ==========================================
# This one line replaces the entire try/except block!
parser = argparse.ArgumentParser(description="Review radial files, edit merge selections and process curves without the GUI.")
add_options(parser)
modes = parser.add_mutually_exclusive_group()
modes.add_argument('--merging-only', action='store_true', help='Run step 2 using the saved review table.')
modes.add_argument('--background-only', action='store_true', help='Run enabled background steps 3 and 4 only.')
modes.add_argument('--review-only', action='store_true', help='Create/save CSV and HTML review tables, without merging or plotting.')
parser.add_argument('--refresh-table', action='store_true', help='Refresh the inventory, preserving choices; accept missing-file removal.')
parser.add_argument('--apply-table', metavar='CSV', help='Use selections from an edited merging CSV.')
args = parser.parse_args()
normalize_paths(args)
if args.background_only and (args.refresh_table or args.apply_table or args.include_scans or args.exclude_scans):
    parser.error('Merge-selection edits cannot be combined with --background-only.')
ext_cfg = update_config(args, load_config())
if args.check_config:
    print('Configuration check complete. No curves processed.')
    raise SystemExit(0)
# Saved figures are non-interactive; command-line callers must not require Tk or Qt.
import matplotlib
matplotlib.use('Agg')

project_base = ext_cfg['analysis_paths']['project_base']
scripts_dir = ext_cfg['analysis_paths']['scripts_dir']
add_id = ext_cfg.get('analysis_flags', {}).get('add_id', '')
path_dir_an = os.path.join(project_base, f'analysis_{add_id}' if add_id else 'analysis')

# Ensure the codes directory is in the system path so Python can find 'post_processing.py'
if scripts_dir not in sys.path:
    sys.path.append(scripts_dir)


m_set = dict(ext_cfg.get('merging_settings', {}))
# GUI tabs run independently; direct calls without a mode retain all enabled steps.
run_merging = not args.background_only
run_background = not args.merging_only
if not run_merging:
    m_set['run_step_1_plotting'] = False
    m_set['run_step_2_merging'] = False
if not run_background:
    m_set['run_step_3_sample_background'] = False
    m_set['run_step_4_incoherent'] = False
    # This button is explicitly step 2; step 1 is the interactive GUI review.
    m_set['run_step_2_merging'] = True

review_requested = (args.review_only or args.refresh_table or args.apply_table or args.include_scans or args.exclude_scans
                    or (not args.merging_only and run_merging and m_set.get('run_step_1_plotting', True)))
if review_requested:
    from merging_review import refresh_table
    refresh_table(path_dir_an,
                  excluded=parse_scan_list(ext_cfg.get('pipeline_control', {}).get('exclude_files', [])),
                  source=args.apply_table,
                  include_scans=parse_exclusion_selection(args.include_scans),
                  exclude_scans=parse_exclusion_selection(args.exclude_scans),
                  allow_missing=args.refresh_table)
if args.review_only:
    raise SystemExit(0)

print("\n" + "="*60)
print("DAREPY-SANS: POST-PROCESSING & MERGING")
print("="*60)

# ==========================================
# CLEAN UP YAML DICTIONARIES (Force numeric keys)
# ==========================================
raw_skip_start = m_set.get('skip_start', {})
raw_skip_end = m_set.get('skip_end', {})

# This gracefully handles if the YAML provided '1.6' (str), 1.6 (float), or 6 (int)
automatic_overlap = bool(m_set.get('automatic_overlap', True))
skip_start = {} if automatic_overlap else {float(k): int(v) for k, v in raw_skip_start.items()}
skip_end = {} if automatic_overlap else {float(k): int(v) for k, v in raw_skip_end.items()}

# ==========================================
# FUNCTION 1: INITIAL OVERLAY & NOISE CHECK
# ==========================================
if run_merging and m_set.get('run_step_2_merging', True):
    print("\n[STEP 1] Loading the reviewed measurement selection (no preview figures saved).")
    merged_files = load_for_merging(
        path_dir_an,
        excluded=parse_scan_list(ext_cfg.get('pipeline_control', {}).get('exclude_files', [])),
        require_table=args.merging_only)
    if not merged_files:
        raise SystemExit('No measurements are selected for merging. Review the merging table first.')
elif run_merging:
    print("\n[SKIP] Loading curves: step 2 is disabled; the review table is available for editing.")
else:
    print("\n[SKIP] Steps 1 and 2: using existing merged curves for background subtraction.")

# ==========================================
# FUNCTION 2: SCALING & STITCHED MERGING (RAW)
# ==========================================
if m_set.get('run_step_2_merging', True):
    print(f"\n[STEP 2] Stitching raw segments (Applying Skips)...")
    pp.merging_data(path_dir_an, merged_files, skip_start, skip_end,
                    common_q_export=bool(m_set.get('common_q_export', True)),
                    correct_detector_background=bool(m_set.get('correct_detector_background', True)),
                    automatic_overlap=automatic_overlap)
else:
    print(f"\n[SKIP] Step 2: Raw merging disabled.")
# ==========================================
# FUNCTION 3: AUTOMATIC MERGED-SAMPLE BACKGROUND SUBTRACTION
# ==========================================
sample_background_applied = False
step_3_requested = m_set.get('run_step_3_sample_background', False)

if step_3_requested:
    background_sample = m_set.get('background_sample', None)
    background_scale_region = str(m_set.get('background_scale_region', 'low_q')).strip().lower()
    background_scale_points = int(m_set.get('background_scale_points', 10))

    if not background_sample:
        print("\n[ERROR] Step 3 enabled but 'background_sample' is not defined in merging_settings.")
    else:
        print(
            f"\n[STEP 3] Subtracting merged background '{background_sample}' "
            f"with automatic per-sample scaling from the {background_scale_region} "
            f"region ({background_scale_points} points)..."
        )
        sample_background_applied = pp.subtract_merged_background(
            path_dir_an,
            background_sample=background_sample,
            background_scale_region=background_scale_region,
            background_scale_points=background_scale_points,
        )
else:
    print("\n[SKIP] Step 3: Sample-background subtraction disabled.")

# ==========================================
# FUNCTION 4: RESIDUAL INCOHERENT SUBTRACTION
# ==========================================
if m_set.get('run_step_4_incoherent', False):
    if step_3_requested and not sample_background_applied:
        print(
            "\n[SKIP] Step 4: Step 3 was requested but did not complete successfully. "
            "Residual incoherent subtraction was not run on uncorrected data."
        )
    else:
        last_points = int(m_set.get('last_points_to_fit', 10))
        scale_subtraction = float(m_set.get('scale_subtraction', 1.0))
        print(f"\n[STEP 4] Subtracting residual incoherent background (Last {last_points} pts)...")
        pp.subtract_incoherent(
            path_dir_an,
            scale_subtraction,
            initial_last_points_fit=last_points,
            use_sample_background=sample_background_applied,
        )
else:
    print("\n[SKIP] Step 4: Incoherent subtraction disabled.")

print("\n" + "="*60)
print("PROCESSING COMPLETE. Check the 'merged' folder.")
print("="*60)
