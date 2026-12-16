# -*- coding: utf-8 -*-
"""
Created on Wed Aug 16 09:23:28 2023

@author: lutzbueno_v
"""
"""
This module provides essential utility functions for the SANS data reduction
pipeline. It handles loading data from HDF5 files, managing the analysis
folder structure, saving results, and performing basic data manipulation
like smoothing.
"""

import numpy as np
import h5py
import os
import pickle
import sys # Added for sys.exit in case of critical errors


# ==========================================
# GLOBAL CACHE (Prevents severe pipeline slowdowns)
# ==========================================
_CACHED_CONFIG = None
_CACHED_REGISTRY = None

def get_hdf_path(which_property):
    """
    Returns the internal HDF5 path for a property of the active instrument,
    resolved from the YAML registries. Returns None if the property is unknown.
    """
    global _CACHED_CONFIG, _CACHED_REGISTRY

    if _CACHED_CONFIG is None or _CACHED_REGISTRY is None:
        # Calling without arguments lets the functions check sys.argv[1]
        _CACHED_CONFIG = load_config()
        _CACHED_REGISTRY = load_instrument_registry()

    # 2. DYNAMICALLY PULL FROM YAML
    instrument = _CACHED_CONFIG['instrument_setup']['which_instrument']

    try:
        registry_monitor_path = _CACHED_REGISTRY[instrument]['monitor_path']
    except KeyError:
        print(f"\n[ERROR] 'monitor_path' is missing for {instrument} in instrument_registry.yaml!")
        sys.exit(1)

    # 3. HDF5 PATH DICTIONARIES
    PATHS = {
        'SANS-I': {
            'beamstop_y':  'entry1/SANS/beam_stop/y_position',
            'att':         'entry1/SANS/attenuator/selection',
            'coll':        '/entry1/SANS/collimator/length',
            'detx':        '/entry1/SANS/detector/x_position',
            'dety':        '/entry1/SANS/detector/y_position',
            'wl':          '/entry1/SANS/Dornier-VS/lambda',
            'abs_time':    '/entry1/control/absolute_time',
            'spos':        '/entry1/sample/position',
            'beam_stop':   '/entry1/SANS/beam_stop/out_flag',
            'sample_name': '/entry1/sample/name',
            'time':        '/entry1/SANS/detector/counting_time',
            'moni':        '/entry1/SANS/detector/preset',
            'temp':        '/entry1/sample/temperature',
            'counts':      'entry1/SANS/detector/counts',
            'date':        'entry1/start_time',
            'start_time':   'entry1/start_time',
            'end_time':   'entry1/end_time',
            'flux_monit':  registry_monitor_path  # read from instrument_registry
        },
        'SANS-LLB': {
            'beamstop_y':  'entry0/SANS-LLB/beam_stop/y',
            'att':         'entry0/SANS-LLB/attenuator/selection',
            'coll':        '/entry0/SANS-LLB/collimator/geometry/size',
            'detx':        '/entry0/SANS-LLB/central_detector/distance',
            'dety':        '/entry0/SANS-LLB/central_detector/x',
            'wl':          '/entry0/SANS-LLB/velocity_selector/wavelength',
            'abs_time':    '/entry0/control/absolute_time',
            'spos':        '/entry0/sample/position',
            'beam_stop':   '/entry0/SANS-LLB/beam_stop/out_flag',
            'sample_name': '/entry0/sample/name',
            'time':        '/entry0/control/count_time',
            'moni':        '/entry0/control/preset',
            'temp_S':        '/entry0/sample/se_TS',
            'temp_WB':        '/entry0/sample/T',
            'counts':      'entry0/central_data/data',
            'counts_left': 'entry0/left_data/data',
            'counts_bottom':'entry0/bottom_data/data',
            'mag_field':'entry0/sample/magnetic_field_log/value',
            'thickness': '/entry0/sample/thickness',
            'sample_slit_shape': 'entry0/SANS-LLB/sample_mask/shape',
            'sample_slit_x': 'entry0/SANS-LLB/sample_mask/size',
            'sample_slit_y': 'entry0/SANS-LLB/sample_mask/size_y',
            'date':        'entry0/start_time',
            'start_time':   'entry0/start_time',
            'end_time':   'entry0/end_time',
            'flow_S1':      'entry0/sample/se_syr1_flow_rate',
            'flow_S2':      'entry0/sample/se_syr2_flow_rate',
            'flow_conti':   'entry0/sample/se_contiflow',

            'flux_monit':  registry_monitor_path  # read from instrument_registry
        }
    }

    if which_property not in PATHS[instrument]:
        return None
    return PATHS[instrument][which_property]


def _added_dir():
    """Path to the <analysis>/added/ folder of the active (cached) experiment."""
    path_dir = _CACHED_CONFIG['analysis_paths']['project_base']
    add_id = _CACHED_CONFIG.get('analysis_flags', {}).get('add_id', '')
    if add_id:
        return os.path.join(path_dir, f'analysis_{add_id}/added')
    return os.path.join(path_dir, 'analysis/added')


def load_hdf(path_hdf_raw, hdf_name, which_property):
    """
    Loads a specific property from an HDF5 file.
    Automatically pulls the instrument name and monitor path from the YAML
    registries without requiring them as function arguments.
    """
    global _CACHED_CONFIG, _CACHED_REGISTRY

    # Inside load_hdf in utils.py
    if _CACHED_CONFIG is None or _CACHED_REGISTRY is None:
        # Calling without arguments lets the functions check sys.argv[1]
        _CACHED_CONFIG = load_config()
        _CACHED_REGISTRY = load_instrument_registry()

    # 2. DYNAMICALLY PULL FROM YAML
    hdf_internal_path = get_hdf_path(which_property)
    if hdf_internal_path is None:
        return None

    instrument = _CACHED_CONFIG['instrument_setup']['which_instrument']

    full_hdf_path = os.path.join(path_hdf_raw, hdf_name)

    # Repeated 2D runs may have been summed into <analysis>/added/ by
    # sum_repeated_runs; fall back to that folder when the file is not in raw_data.
    if not os.path.exists(full_hdf_path):
        candidate = os.path.join(_added_dir(), hdf_name)
        if os.path.exists(candidate):
            full_hdf_path = candidate

    try:
        with h5py.File(full_hdf_path, 'r') as file_hdf:

            if which_property == 'temp_S' and hdf_internal_path not in file_hdf:
                return 'unknown'
            if which_property == 'temp_WB' and hdf_internal_path not in file_hdf:
                return 'unknown'
            if which_property == 'mag_field' and hdf_internal_path not in file_hdf:
                return 'unknown'

            raw_data = file_hdf[hdf_internal_path]

            if which_property in ['time', 'moni', 'temp', 'counts', 'counts_left', 'counts_bottom', 'sample_slit_shape']:
                prop = np.asarray(raw_data)
            elif which_property == 'mag_field':
                prop = np.asarray(raw_data)[1:]
            elif which_property in ['sample_slit_x', 'sample_slit_x']:
                prop = np.asarray(raw_data)
                prop = prop/1000 # given in mm, transformed in m
            elif which_property == 'date':
                prop = np.asarray(raw_data)
                prop = prop.astype(str)
                prop = np.char.split(prop, ' ')
                prop = prop[0][0]
            elif which_property == 'start_time':
                prop = np.asarray(raw_data)
                prop = prop.astype(str)
                prop = np.char.split(prop, ' ')
                prop = prop[0][1][:-4]
            elif which_property == 'end_time':
                prop = np.asarray(raw_data)
                prop = prop.astype(str)
                prop = np.char.split(prop, ' ')
                prop = prop[0][1][:-4]
            else:
                prop = raw_data[0]

            # 4. MATH & CONVERSIONS
            if which_property == 'temp' and np.isnan(prop).any():
                return ''

            if which_property == 'sample_name':
                if isinstance(prop, bytes):
                    return prop.decode('utf-8')
                return str(prop)

            prop = check_dimension(prop)

            if which_property == 'coll' and instrument == 'SANS-LLB':
                prop = prop / 1000.0
            elif which_property in ['detx', 'dety']:
                prop = round(prop / 1000.0, 2)
            elif which_property == 'wl':
                prop = prop * 10.0
            elif which_property == 'moni':
                prop = prop / 1e4
            elif which_property == 'mag_field':
                prop = round(prop, 2)
            elif which_property == 'beamstop_y':
                prop = round(prop, 2)
            elif which_property == 'thickness':
                prop = round(prop/10, 2) # given in mm in Nicos, but used later in cm
            return prop

    except FileNotFoundError:
        print(f"\n[ERROR] HDF5 file not found: {full_hdf_path}")
        #sys.exit(1)
    except KeyError as e:
        print(f"\n Path missing in {hdf_name}: {e}. Replacing with a default value.")
        #sys.exit(1)
    except Exception as e:
        print(f"\n[ERROR] Unexpected error reading '{which_property}' in {hdf_name}: {e}")
        #sys.exit(1)


def check_dimension(prop):
    """
    Helper function to standardize data types and dimensions loaded from HDF5.
    Safely extracts 0D scalars, averages 1D arrays, and casts 2D+ arrays to float32
    WITHOUT forcing arbitrary rounding.
    """
    # 1. Handle Byte Strings
    if isinstance(prop, (bytes, np.bytes_)):
        prop_str = prop.decode('utf-8').strip()
        if prop_str == '':
            return ''
        # If it's a number hiding in a string, convert it, but don't round!
        try:
            return float(prop_str)
        except ValueError:
            return prop_str

    # 2. Extract standard Python floats from 0D numpy types (np.float64, np.int32, etc.)
    elif isinstance(prop, np.generic) and not isinstance(prop, np.ndarray):
        return float(prop)

    # 3. Handle NumPy Arrays
    elif isinstance(prop, np.ndarray):
        if prop.ndim == 0:
            # It's an array with a single item (e.g., array(6.0))
            return float(prop)

        elif prop.ndim == 1:
            # For 1D numeric arrays (like temperature logs), return the exact mean
            if prop.dtype.kind in 'biufc':
                return float(np.mean(prop))
            return prop

        elif prop.ndim >= 2:
            # Ensure 2D detector images are strictly float32 for memory efficiency
            return np.float32(prop)

    # 4. Fallback for standard Python ints/floats
    return prop

def create_analysis_folder(config):
    """
    Creates a unique analysis folder based on the configured path and an optional ID.

    This ensures that results from different analysis runs can be kept separate.

    Args:
        config (dict): The configuration dictionary containing 'analysis' settings,
                       specifically 'path_dir' and 'add_id'.

    Returns:
        str: The absolute path to the newly created or existing analysis folder.
    """
    add_id = config['analysis']['add_id']
    path_dir = config['analysis']['path_dir']

    if add_id: # If add_id is not an empty string
        path_dir_an = os.path.join(path_dir, f'analysis_{add_id}/')
    else:
        path_dir_an = os.path.join(path_dir, 'analysis/')

    # Create the directory if it does not exist. makedirs creates intermediate dirs too.
    if not os.path.exists(path_dir_an):
        try:
            os.makedirs(path_dir_an)
            print(f"Created analysis folder: {path_dir_an}")
        except OSError as e:
            print(f"Error creating analysis folder {path_dir_an}: {e}")
            sys.exit(1) # Critical error, exit
    else:
        # Comment out or remove this line to suppress the warning
        # print(f"Analysis folder already exists: {path_dir_an}")
        pass # Or add a pass statement

    return path_dir_an

def save_results(path_save, result):
    """
    Saves the 'result' dictionary, containing all analysis outputs, to a .npy file
    using Python's pickle module.

    This allows the entire state of the analysis results to be persistently stored
    and reloaded.

    Args:
        path_save (str): The directory path where the result file should be saved.
                         Typically the main analysis folder.
        result (dict): The dictionary containing all aggregated analysis results.

    Returns:
        dict: The updated result dictionary (same as input).

    Raises:
        IOError: If there's an issue writing the file to disk.
    """
    save_file_path = os.path.join(path_save, 'result.npy')
    try:
        # 'wb' mode for writing in binary
        with open(save_file_path, 'wb') as handle:
            pickle.dump(result, handle, protocol=pickle.HIGHEST_PROTOCOL)
        # print(f"Results saved to: {save_file_path}") # Optional: uncomment for verbose output
    except IOError as e:
        print(f"Error saving results to {save_file_path}: {e}")
        sys.exit(1) # Critical error, exit
    return result

def smooth(y, box_pts):
    """
    Applies a simple moving average (boxcar) smoothing to a 1D array.

    Args:
        y (np.ndarray): The 1D NumPy array to be smoothed.
        box_pts (int): The number of points to use in the smoothing window.
                       Must be a positive integer.

    Returns:
        np.ndarray: The smoothed 1D NumPy array.
    """
    if not isinstance(y, np.ndarray) or y.ndim != 1:
        print("Warning: 'y' must be a 1D NumPy array for smoothing.")
        return y # Return original if input is not valid
    if not isinstance(box_pts, int) or box_pts <= 0:
        print("Warning: 'box_pts' must be a positive integer for smoothing. No smoothing applied.")
        return y # Return original if box_pts is not valid

    box = np.ones(box_pts) / box_pts
    # 'same' mode pads the array so that the output has the same length as y
    y_smooth = np.convolve(y, box, mode='same')
    return y_smooth

def get_flexible_value(config_block, sample_name, default_fallback=None):
    """
    Look up values in a case-insensitive way.
    Handles: {'CTAB': 0.1, 'default': 0.1}
    """
    if not isinstance(config_block, dict):
        return config_block if config_block is not None else default_fallback

    # Clean the input sample name
    target = str(sample_name).strip().lower()

    # Create a lower-case version of the dictionary keys for matching
    lower_dict = {str(k).lower(): v for k, v in config_block.items()}

    if target in lower_dict:
        return lower_dict[target]

    return config_block.get('default', default_fallback)

def find_hdf_by_identifier(identifier, class_all_files, prefer_longest=False):
    """
    Finds an HDF5 filename whether the identifier is a
    sample_name (str) or a scan_number (int).
    Includes automatic whitespace cleaning for robust string matching.

    If prefer_longest is True and the identifier is a sample name, the
    candidate with the longest counting time (best statistics) is returned
    instead of the first match. This makes standard selection robust to the
    order of files in the list and naturally selects summed ('_sum.hdf')
    files over their individual runs.
    """
    if identifier is None:
        return None

    # CASE 1: The identifier is a Scan Number (e.g., 83905)
    if isinstance(identifier, int):
        if identifier in class_all_files['scan']:
            idx = class_all_files['scan'].index(identifier)
            return class_all_files['name_hdf'][idx]

    # CASE 2: The identifier is a Sample Name (e.g., 'CTAB' or 'EC')
    else:
        clean_target = str(identifier).strip()

        # Clean the list from the metadata to ensure a perfect match
        clean_sample_list = [str(name).strip() for name in class_all_files['sample_name']]

        if clean_target in clean_sample_list:
            matching = [i for i, name in enumerate(clean_sample_list) if name == clean_target]
            if prefer_longest and 'time_s' in class_all_files:
                # Prefer the run with the longest counting time (best statistics);
                # this naturally selects summed ('_sum.hdf') files over their runs.
                idx = max(matching, key=lambda i: class_all_files['time_s'][i])
            else:
                idx = matching[0]
            return class_all_files['name_hdf'][idx]

    # If not found in either column
    return None



import re

def find_hdf_filename(path_raw_dir, scan_number):
    """
    Automatically finds the HDF filename for a given scan number,
    regardless of the instrument prefix, year, or zero-padding.

    Args:
        path_raw_dir (str): Path to the raw_data folder.
        scan_number (int): The integer scan number to look for.

    Returns:
        str: The exact filename (e.g., 'sans2022n083907.hdf') or None if not found.
    """
    if not os.path.exists(path_raw_dir):
        print(f"[ERROR] Directory not found: {path_raw_dir}")
        return None

    # Regex explanation:
    # (\d+) captures the consecutive digits.
    # \.hdf$ ensures those digits are immediately followed by .hdf at the end of the line.
    pattern = re.compile(r'(\d+)\.hdf$', re.IGNORECASE)

    for filename in os.listdir(path_raw_dir):
        match = pattern.search(filename)
        if match:
            # Convert the matched string (e.g., "083907") to an integer (83907)
            file_scan_nr = int(match.group(1))

            if file_scan_nr == scan_number:
                return filename

    return None


import yaml

# ==========================================
# MASTER CONFIGURATION PATHS
# ==========================================

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
CURRENT_DIR = os.path.dirname(CURRENT_DIR) # Go up to darepy/

DEFAULT_CONFIG_PATH = os.path.join(CURRENT_DIR, "config_experiment.yaml")
DEFAULT_REGISTRY_PATH = os.path.join(CURRENT_DIR, "instrument_registry.yaml")

# --- THE MEMORY CACHE ---
ACTIVE_CONFIG_CACHE = os.path.join(CURRENT_DIR, ".active_config.txt")

# In utils.py
def load_config(filepath=None):
    """Loads the YAML, reading the folder path from the active pointer."""

    # 1. Did the GUI pass a path directly?
    if filepath is None and len(sys.argv) > 1 and sys.argv[1].lower().endswith(('.yaml', '.yml')):
        filepath = sys.argv[1]

    # 2. If not, check the pointer file we made with set_experiment.py!
    if filepath is None:
        pointer_file = os.path.join(CURRENT_DIR, ".active_experiment.txt")
        if os.path.exists(pointer_file):
            with open(pointer_file, 'r') as f:
                exp_folder = f.read().strip()
                filepath = os.path.join(exp_folder, "config_experiment.yaml")

    # 3. Adapt structure once, using the same GUI-independent loader as the GUI.
    if filepath is None:
        candidate = os.path.join(os.getcwd(), 'config_experiment.yaml')
        if os.path.isfile(candidate):
            filepath = candidate
        else:
            raise FileNotFoundError('Provide a config YAML path or select an active experiment first.')
    try:
        from .config_compatibility import ensure_config_compatible
    except ImportError:
        from config_compatibility import ensure_config_compatible
    return ensure_config_compatible(filepath)


def load_instrument_registry(filepath=None):
    """Loads the YAML, reading the folder path from the active pointer or GUI."""

    # 1. Handle GUI Handoff: Get the DIR of the passed config file
    if filepath is None and len(sys.argv) > 1 and sys.argv[1].lower().endswith(('.yaml', '.yml')):
        # Extract the folder from C:\...\config_experiment.yaml
        config_dir = os.path.dirname(os.path.abspath(sys.argv[1]))
        filepath = os.path.join(config_dir, "instrument_registry.yaml")

    # 2. Fallback: Check the pointer file from set_experiment.py
    if filepath is None:
        # Assuming CURRENT_DIR is defined globally in your utils.py
        pointer_file = os.path.join(CURRENT_DIR, ".active_experiment.txt")
        if os.path.exists(pointer_file):
            with open(pointer_file, 'r') as f:
                exp_folder = f.read().strip()
                filepath = os.path.join(exp_folder, "instrument_registry.yaml")

    # 3. Last Resort Fallback: Check Current Working Directory
    if filepath is None:
        filepath = os.path.join(os.getcwd(), "instrument_registry.yaml")

    # Load and process
    try:
        #print(f"Loading registry from: {filepath}")
        with open(filepath, 'r', encoding='utf-8') as f:
            return yaml.safe_load(f)
    except FileNotFoundError:
        print(f"\n[ERROR] Instrument Registry NOT FOUND at: {filepath}")
        sys.exit(1)

def parse_scan_list(input_data):
    """
    Converts shorthand '55157:55160, 55181' into [55157, 55158, 55159, 55160, 55181].
    Handles strings, lists of integers, or lists containing shorthand strings.
    """
    if not input_data or str(input_data).strip().lower() in ['none', '[none]', '[]']:
        return []

    # If it's a list, we convert it to a comma-separated string first
    # This allows it to be processed by the main range-parsing logic below
    if isinstance(input_data, list):
        input_data = ",".join([str(x) for x in input_data])

    scans = []
    # Clean string and split by comma
    parts = str(input_data).replace(" ", "").split(",")
    for part in parts:
        if not part or part.lower() == 'none':
            continue
        if ":" in part:
            try:
                start, end = map(int, part.split(":"))
                scans.extend(range(start, end + 1))
            except ValueError:
                continue
        else:
            try:
                scans.append(int(part))
            except ValueError:
                continue
    return scans


def find_strict_calibration_file(target_id, sample_index, class_file):
    """
    Finds a calibration standard that matches the name AND exact physical geometry
    of the sample being processed.
    """
    target_names = [target_id] if isinstance(target_id, str) else list(target_id)

    # Extract the physical state of the sample we are trying to correct
    sample_detx = class_file['detx_m'][sample_index]
    sample_wl = class_file['wl_A'][sample_index]
    sample_coll = class_file['coll_m'][sample_index]

    for ii, name in enumerate(class_file['sample_name']):
        if name in target_names:
            # Check if the physical metadata perfectly matches the sample
            match_detx = (class_file['detx_m'][ii] == sample_detx)
            match_wl = (class_file['wl_A'][ii] == sample_wl)
            match_coll = (class_file['coll_m'][ii] == sample_coll)

            if match_detx and match_wl and match_coll:
                return class_file['name_hdf'][ii]

    return None # Return None if no strictly matching standard exists



def parse_pixel_ranges(input_data):
    """
    Converts shorthand '10:30, 40:60' or GUI lists ['10:30', '40:50']
    into standard pairs [[10, 30], [40, 50]].
    """
    # 1. Handle None / Empty values cleanly
    if not input_data or str(input_data).strip().lower() in ['none', '[none]', '[]']:
        return []

    # 2. Flatten a list of strings directly into a comma-separated string
    # to bypass the literal array bracket string bug
    if isinstance(input_data, list):
        if len(input_data) > 0 and isinstance(input_data[0], str):
            input_data = ",".join(input_data)
        elif len(input_data) == 2 and isinstance(input_data[0], int):
            # Safe catch for single flat integer pair list like [10, 30]
            return [input_data]
        else:
            # Fallback for nested lists or list of range objects
            input_data = ",".join([
                f"{x.start}:{x.stop}" if isinstance(x, range) else
                (f"{x[0]}:{x[1]}" if isinstance(x, list) else str(x))
                for x in input_data
            ])

    ranges = []

    # 3. Strip spaces and split by commas to handle distinct blocks
    parts = str(input_data).replace(" ", "").split(",")

    for part in parts:
        if not part or part.lower() == 'none':
            continue

        # IMPORTANT: Clean away GUI remnants if they sneaked past as a string
        part = part.replace("[", "").replace("]", "").replace("'", "").replace('"', "")

        if ":" in part:
            try:
                start, end = map(int, part.split(":"))
                ranges.append([start, end]) # Appends the boundaries, NO range extensions or sums
            except ValueError:
                continue
        elif "-" in part:
            try:
                start, end = map(int, part.split("-"))
                ranges.append([start, end])
            except ValueError:
                continue
        else:
            try:
                # Standalone numbers become a mirror pair [val, val]
                val = int(part)
                ranges.append([val, val])
            except ValueError:
                continue

    return ranges

def load_thickness(hdf_name, sample_name, config):
    """
    Independent function to load thickness based on sample name and detector distance.
    Can be easily imported and reused across other reduction stages.
    """
    path_hdf_raw = config.get('analysis', {}).get('path_hdf_raw', '')
    thickness_map = config.get('experiment', {}).get('sample_thickness', {})
    default_t = thickness_map.get('default', 0.1)

    # Priority 1: Read from file metadata if available
    if hdf_name:
        try:
            t_meta = load_hdf(path_hdf_raw, hdf_name, 'thickness')
            if t_meta is not None:
                val = float(t_meta)
                if not np.isnan(val) and val > 0:
                    return val
        except (ValueError, TypeError):
            # Triggers if float() conversion fails on string/invalid values
            pass

    # Priority 3: Fallback to standard sample name match
    if sample_name in thickness_map:
        return float(thickness_map[sample_name])

    # Priority 4: Default fallback baseline
    return float(default_t)
