# -*- coding: utf-8 -*-
"""
DarePy-SANS: Sum Repeated 2D Runs
Groups repeated measurements that share the same sample name and instrument
configuration, sums their 2D detector counts, beam monitor counters and
counting timers, and writes the merged files to <experiment_dir>/analysis/added/.

The original HDF5 files are left untouched; the merged files replace the
originals in the processing list, so the data is never processed twice.
"""
import os
import shutil
import h5py
import numpy as np

from utils import load_hdf, get_hdf_path, create_analysis_folder, parse_scan_list

# Properties summed over the repeated runs of a group.
SUM_PROPERTIES = ('counts', 'flux_monit', 'time')

# Instrument configuration fields that must match exactly for two runs
# to be considered repeated measurements of the same setup.
CONFIG_FIELDS = ('detx', 'dety', 'coll', 'wl', 'att', 'beamstop_y', 'beam_stop', 'spos')


def _group_key(path_hdf_raw, file_name, merge_names):
    """Grouping key: sample name + instrument configuration (exact match)."""
    sample_name = load_hdf(path_hdf_raw, file_name, 'sample_name')
    # Apply the user's rename mapping (alias -> canonical name) so that runs
    # with slightly different but related names (e.g. 'Cd' vs 'Cd bis') are
    # merged into the same group.
    if isinstance(merge_names, dict):
        sample_name = merge_names.get(sample_name, sample_name)
    config = tuple(load_hdf(path_hdf_raw, file_name, field) for field in CONFIG_FIELDS)
    return (sample_name, config)


def _longest_run(path_hdf_raw, members):
    """Member with the longest counting time (base file for the merged output)."""
    def counting_time(scan_nr, file_name):
        time_s = load_hdf(path_hdf_raw, file_name, 'time')
        return float(time_s) if time_s is not None else 0.0
    return max(members, key=lambda member: counting_time(*member))


def _fits_in_dtype(values, dtype):
    """True if the sum fits into the original dtype without wrapping."""
    dtype = np.dtype(dtype)
    if dtype.kind in 'iu':
        info = np.iinfo(dtype)
        return bool(np.all((values >= info.min) & (values <= info.max)))
    if dtype.kind == 'f':
        info = np.finfo(dtype)
        return bool(np.all(np.isfinite(values)) and np.all(np.abs(values) <= info.max))
    return True


def _sum_group(path_hdf_raw, members, base_file, path_added, canonical_name):
    """
    Writes the merged HDF5 file for one group of repeated runs.
    The full file structure, metadata and attributes are copied from the
    longest run; the summed properties are then overwritten with the
    element-wise sum over all runs of the group. The sample name is set to
    the canonical name (the name the aliases are merged into), so the merged
    run keeps the same identity as the runs it is merged into.
    """
    base_path = os.path.join(path_hdf_raw, base_file)
    merged_name = base_file[:-4] + '_sum.hdf'
    merged_path = os.path.join(path_added, merged_name)

    # Copy the complete HDF5 file (structure, metadata, attributes) of the longest run.
    shutil.copy2(base_path, merged_path)

    with h5py.File(merged_path, 'r+') as file_merged:
        for prop in SUM_PROPERTIES:
            hdf_internal_path = get_hdf_path(prop)
            if hdf_internal_path is None or hdf_internal_path not in file_merged:
                continue

            base_shape = file_merged[hdf_internal_path].shape
            original_dtype = file_merged[hdf_internal_path].dtype
            total = np.zeros(base_shape, dtype=np.float64)
            for _, file_name in members:
                with h5py.File(os.path.join(path_hdf_raw, file_name), 'r') as file_src:
                    member = np.asarray(file_src[hdf_internal_path], dtype=np.float64)
                    if member.shape != base_shape:
                        raise ValueError(
                            f"Cannot sum '{prop}': shape mismatch between {base_file} "
                            f"{base_shape} and {file_name} {member.shape}. "
                            f"Repeated runs must have identical data shapes.")
                    total += member

            if not _fits_in_dtype(total, original_dtype):
                raise OverflowError(
                    f"Cannot sum '{prop}' over {len(members)} runs: the sum exceeds the "
                    f"original dtype {original_dtype} in {merged_name}. "
                    f"Aborting to avoid silent value wrapping.")

            del file_merged[hdf_internal_path]
            file_merged.create_dataset(hdf_internal_path, data=total.astype(original_dtype))

        # Set the merged run's sample name to the canonical name (the name the
        # aliases are merged into), so the merged file keeps that identity.
        sample_name_path = get_hdf_path('sample_name')
        if sample_name_path is not None and sample_name_path in file_merged:
            file_merged[sample_name_path][0] = str(canonical_name).encode('utf-8')

        # Record the provenance of the merged file.
        file_merged.attrs['sum_repeated_runs'] = True
        file_merged.attrs['merged_from'] = [f"{scan_nr}" for scan_nr, _ in members]

    return merged_name


def sum_repeated_runs(config, files_dict):
    """
    Sums repeated 2D runs into <analysis>/added/.

    A group is formed by runs that share the exact same sample name and
    instrument configuration (detector distance, detector x position,
    collimation, wavelength, attenuator, beamstop position and sample
    position). Only groups with more than one run are merged; the merged
    file is named after the longest run of the group, so the scan number
    stays unique in the processing list.

    The 'merge_names' option (alias -> canonical name) is applied to the
    sample name before grouping, so runs whose names differ only slightly
    (e.g. 'Cd' vs 'Cd bis') are merged into the same group.

    Args:
        config: pipeline configuration ('analysis' section, see caller_*.py).
        files_dict: {scan_nr: filename} as built by prepare_input.list_files.

    Returns:
        dict: {'files': [merged file names in the added/ folder],
               'source_scans': set of scan numbers whose original files were merged away}
    """
    path_hdf_raw = config['analysis']['path_hdf_raw']
    path_dir_an = create_analysis_folder(config)
    path_added = os.path.join(path_dir_an, 'added')
    os.makedirs(path_added, exist_ok=True)

    # The exclusion list applies to the grouping as well.
    exclude_files = set(parse_scan_list(config['analysis'].get('exclude_files', [])))
    active = {scan_nr: file_name for scan_nr, file_name in files_dict.items()
              if scan_nr not in exclude_files}

    # User-provided rename mapping (alias -> canonical name) so that runs with
    # slightly different names (e.g. 'Cd' vs 'Cd bis') merge into the same group.
    merge_names = config['analysis'].get('merge_names', {}) or {}

    groups = {}
    for scan_nr, file_name in sorted(active.items()):
        groups.setdefault(_group_key(path_hdf_raw, file_name, merge_names), []).append((scan_nr, file_name))

    merged_files = []
    merged_source_scans = set()
    for group_key, members in groups.items():
        if len(members) < 2:
            continue

        canonical_name = group_key[0]  # name the aliases are merged into
        _, base_file = _longest_run(path_hdf_raw, members)
        merged_name = _sum_group(path_hdf_raw, members, base_file, path_added, canonical_name)
        merged_files.append(merged_name)
        merged_source_scans.update(scan_nr for scan_nr, _ in members)
        print(f"📦 Merged {len(members)} repeated runs -> {merged_name}")

    return {'files': merged_files, 'source_scans': merged_source_scans}
