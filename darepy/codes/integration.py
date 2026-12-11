import numpy as np
import os
import sys
import csv
from pathlib import Path
from tabulate import tabulate
import matplotlib.pyplot as plt
from utils import load_hdf, create_analysis_folder, get_flexible_value, parse_pixel_ranges
from image_corrections import (load_standards, load_and_normalize,
                        correct_EC, correct_flat_field, correct_dark, process_empty_cell)
from setup_integrator import(generate_beamstop_mask, setup_integration)
from absolute_scaling import calculate_1D_absolute_scalar, apply_absolute_scaling, process_water_standard
import normalize_counts as norm
import plot_integration as plot_integ
from resolution import calculate_q_resolution


def set_integration(config, result, det_str):
    """Orchestrates the integration process for a specific detector distance."""
    path_dir_an = create_analysis_folder(config)
    det_folder_name = 'det_' + det_str
    path_det = os.path.join(path_dir_an, det_folder_name)

    if not os.path.exists(path_det):
        print(f"Error: Detector folder '{path_det}' not found.")
        sys.exit(1)

    path_rad_int = os.path.join(path_det, 'integration/')
    if not os.path.exists(path_rad_int):
        os.makedirs(path_rad_int)

    class_file_key = 'det_files_' + det_str
    if class_file_key not in result['overview']:
        return result

    class_file = result['overview'][class_file_key]
    if not class_file['scan']:
        return result

    print(f"Setting up pyFAI geometry for {det_str.replace('p', '.')}m detector.")

    generate_beamstop_mask(config, result, det_str)
    setup_integration(config, result, det_str)
    result = load_standards(config, result, det_str)


    # ==============================================================
    # 1D ABSOLUTE CALIBRATION
    # Calculates the scaling factor independently per detector distance
    # ==============================================================
    if config.get('physics_corrections', {}).get('perform_absolute_scaling', False):

        water_img, water_var = process_water_standard(config, result)
        permanent_mask = result['integration'].get('int_mask')

        if water_img is not None and permanent_mask is not None:
            water_img_sq = np.squeeze(water_img)
            water_var_sq = np.squeeze(water_var) if water_var is not None else None

            print(f"  [CALIBRATION] Deriving Absolute Scalar for {det_str}m...")
            scalar = calculate_1D_absolute_scalar(config, result, det_str, water_img_sq, water_var_sq)
            result['integration']['absolute_scalar'] = scalar
        else:
            print(f"  [WARNING] Missing water standard for {det_str}m. Scaling set to 1.0.")
            result['integration']['absolute_scalar'] = 1.0

    # Execute the core integration loop
    result = integrate(config, result, det_str, path_rad_int, path_det)

    # Ensure the dictionary is returned! ---
    return result

def make_file_name(path, prefix, sufix, sample_name, det_str, scanNr, frame):
    """Constructs a standardized file name."""
    return f"{path}{prefix}_{scanNr:07d}_{frame:05d}_{sample_name}_det{det_str}m.{sufix}"

def integrate(config, result, det_str, path_rad_int, path_det):
    """The Core Math Engine with Tabulated Logging and Modular Functions."""
    # Handle Plotting State
    plotting_enabled = config['analysis'].get('save_plot_radial', 0) == 1 or config['analysis'].get('add_plot_azimuthal', 0) == 1
    if not plotting_enabled:
        plt.ioff()
        plotting_was_off = True
    else:
        plotting_was_off = False

    path_hdf_raw = config['analysis']['path_hdf_raw']
    class_file = result['overview']['det_files_' + det_str]
    force_reintegrate = config['analysis'].get('force_reintegrate', False)
    physics = config.get('physics_corrections', {})
    calib_map = result['overview'].get(f'calibration_map_{det_str}', {})

    # Log Book Setup
    reduction_log = []
    log_headers = ["Scan", "Sample", "Frame", "Monitor", "Dark_Curr", "Trans", "EC_Used", "Thick_cm", "Abs_Scal"]

    print(f'\n[PROCESSING] Initiating Reduction for {det_str.replace("p", ".")}m detector...')

    for ii in range(len(class_file['sample_name'])):
        sample_name = class_file['sample_name'][ii]
        scanNr = class_file['scan'][ii]
        hdf_name = class_file['name_hdf'][ii]
        frame_nr_total = class_file['frame_nr'][ii]

        # Check for skip logic
        flux_monit = load_hdf(path_hdf_raw, hdf_name, 'flux_monit')
        time_s = load_hdf(path_hdf_raw, hdf_name, 'time')
        preset = load_hdf(path_hdf_raw, hdf_name, 'moni')

        if force_reintegrate == 0:
            # is the measurement finished?
            if flux_monit == preset * 1e4 or time_s == preset:
                #check the folder
                path_det_save = path_det + '/integration/'
                file_name_1 = make_file_name(path_det_save, 'radial_integ', 'dat', sample_name, det_str, scanNr, 0)
                file_path = Path(file_name_1)
                if file_path.is_file():
                    print(f"  -> Skip: Scan {scanNr} ('{sample_name}') already integrated or incomplete.")
                    continue

        print(f"\n--- Reducing Scan {scanNr} ({sample_name}) ---")
        for ff in range(frame_nr_total):
            current_log = [scanNr, sample_name, ff]

            # 1: Base Loading
            if physics.get('normalize_to_monitor', True):
                img_base, var_base = load_and_normalize(config, result, hdf_name, return_variance=True)
                img = img_base[ff] if frame_nr_total > 1 else img_base
                var = var_base[ff] if frame_nr_total > 1 else var_base
                current_log.append(f"{flux_monit:.2e}")
            else:
                img_raw = load_hdf(path_hdf_raw, hdf_name, 'counts')
                img = img_raw[ff] if frame_nr_total > 1 else img_raw
                var = img.copy()
                current_log.append("None")

            img = np.squeeze(img)
            var = np.squeeze(var)
            clean_name = str(sample_name).strip()

            # 2: Dark Current
            if physics.get('subtract_dark_current', False):
                dark_block = config['experiment']['calibration']['dark_current']
                dark_id = get_flexible_value(dark_block, clean_name, default_fallback='MISSING')

                # --- PULL DIRECTLY FROM MAP ---
                mapped_dark = calib_map.get('dark_current')
                dark_hdf = mapped_dark.get(dark_id) if isinstance(mapped_dark, dict) else mapped_dark

                if dark_hdf:
                    dark_img, dark_var = load_and_normalize(config, result, dark_hdf, return_variance=True)
                    dark_img = np.squeeze(dark_img)
                    dark_var = np.squeeze(dark_var)

                    img = correct_dark(img, dark_img)
                    var = var + dark_var

                    # Log the exact scan number using the index!
                    idx = class_file['name_hdf'].index(dark_hdf)
                    current_log.append(str(class_file['scan'][idx]))
                else:
                    print(f"  [WARNING] Dark Current '{dark_id}' NOT MAPPED for {det_str}m!")
                    current_log.append("MISSING")
            else:
                current_log.append("OFF")

            # 3: Transmission (Sample)
            if physics.get('apply_transmission', False):
                idx = list(class_file['name_hdf']).index(str(hdf_name))
                trans = class_file['transmission'][idx]

                if isinstance(trans, (float, int, np.float64)) and trans > 0 and trans < 1.05:
                    img = norm.normalize_transmission(config, hdf_name, result, img)
                    var = np.square(norm.normalize_transmission(config, hdf_name, result, np.sqrt(var)))
                    current_log.append(f"{trans:.3f}")
                else:
                    current_log.append("INVALID")
            else:
                current_log.append("OFF")

            # 4: Empty Cell
            if physics.get('subtract_empty_cell', False):

                # Let the Builder handle all the messy prep!
                img_ec, var_ec, ec_scan = process_empty_cell(config, result, calib_map, class_file, clean_name)

                if img_ec is not None:
                    # Pure mathematical subtraction
                    img = correct_EC(img, img_ec)
                    var = var + var_ec

                    current_log.append(str(ec_scan))
                else:
                    print(f"  [WARNING] Empty Cell NOT MAPPED for {det_str}m! Subtraction skipped.")
                    current_log.append("MISSING")
            else:
                current_log.append("OFF")

            # 5: Thickness
            thick_val_for_log = class_file['thickness_cm'][ii]

            if physics.get('normalize_to_thickness', False):
                img = norm.normalize_thickness(config, hdf_name, result, img)
                var = np.square(norm.normalize_thickness(config, hdf_name, result, np.sqrt(var)))
                current_log.append(f"{thick_val_for_log:.3f}")
            else:
                current_log.append("1.000")

            # 6: Flat Field
            if physics.get('apply_flat_field', False):
                img = correct_flat_field(config, img)
                var = np.square(correct_flat_field(config, np.sqrt(var)))

            # ==========================================================
            # 7: Absolute Scaling (Applies the 1D Scalar to the 2D Image)
            # ==========================================================
            if physics.get('perform_absolute_scaling', False):
                img, var = apply_absolute_scaling(config, result, scanNr, img, var)
                current_log.append(f"{result['integration'].get('absolute_scalar', 1.0):.3e}")
            else:
                current_log.append("OFF")

            # --- INTEGRATIONS & PLOTTING ---
            f_rad = make_file_name(path_rad_int, 'radial_integ', 'dat', sample_name, det_str, scanNr, ff)
            radial_integ(config, result, img, f_rad, det_str, ii, img1_variance=var)

            f_azim = make_file_name(path_rad_int, 'azim_integ', 'dat', sample_name, det_str, scanNr, ff)
            data_azimuth = azimuthal_integ(config, result, img, f_azim, det_str, ii, img1_variance=var)

            if config['analysis'].get('save_2d_patterns', 0) == 1:
                format_2d = config['analysis'].get('save_format_2d', 'array_2d')
                
                if format_2d == 'nist_ascii':
                    def x2q(x_pixels, wl_A, dist_m, pixelsize_m):
                        dist_A = dist_m * 1e10
                        theta = np.arctan((pixelsize_m / 1e-10) * x_pixels / dist_A)
                        return (4 * np.pi / wl_A) * np.sin(theta / 2)

                    ai = result['integration'].get('ai')
                    bc_x = result['integration']['beam_center_x']
                    bc_y = result['integration']['beam_center_y']
                    mask = result['integration']['int_mask']
                    qx = x2q(np.arange(img.shape[1]) - bc_x, ai.wavelength * 1e10, ai.dist, ai.pixel1)
                    qy = x2q(np.arange(img.shape[0]) - bc_y, ai.wavelength * 1e10, ai.dist, ai.pixel1)
                    Qx, Qy = np.meshgrid(qx, qy, indexing="xy")
                    
                    img_nist = img.copy()
                    var_nist = var.copy()
                    
                    mask_bool = mask.astype(bool)
                    img_nist[mask_bool] = np.nan
                    var_nist[mask_bool] = np.nan
            
                    combined = np.column_stack([Qx.ravel(), Qy.ravel(), img_nist.ravel(), np.sqrt(var_nist).ravel()])
            
                    f_nist2d = make_file_name(path_rad_int, 'nist2D', 'dat', sample_name, det_str, scanNr, ff)
                    header_ascii_2d = "Data columns Qx - Qy - I(Qx,Qy) - dI(Qx,Qy)\nASCII data"
                    np.savetxt(f_nist2d, combined, delimiter='  ', header=header_ascii_2d)
                else:
                    f_pat = make_file_name(path_rad_int, 'pattern2D', 'dat', sample_name, det_str, scanNr, ff)
                    f_var = make_file_name(path_rad_int, 'variance2D', 'dat', sample_name, det_str, scanNr, ff)
                    np.savetxt(f_pat, img, delimiter=',')
                    np.savetxt(f_var, var, delimiter=',')

            if config['analysis'].get('save_plot_radial', 0) == 1:
                plot_integ.plot_integ_radial(config, result, scanNr, ff, img, data_azimuth)

            if config['analysis'].get('add_plot_azimuthal', 0) == 1:
                plot_integ.plot_integ_azimuthal(config, result, scanNr, ff)

            reduction_log.append(current_log)
            print(f"  -> Success: Frame {ff} processed.")

    print("\n" + "="*80)
    print(f"REDUCTION LOG: {det_str.replace('p', '.')}m")
    print("="*80)
    print(tabulate(reduction_log, headers=log_headers, tablefmt="grid"))

    import os

    log_file = os.path.join(path_det, f"reduction_log_det{det_str}.csv")

    # 1. Standardize your current runtime data into string tuples for a clean comparison
    current_runtime_entries = [
        tuple(str(item).strip() for item in row) for row in reduction_log
    ]

    file_needs_update = True

    # 2. Check what's currently on disk
    if os.path.isfile(log_file):
        try:
            with open(log_file, 'r', newline='') as f:
                reader = csv.reader(f)
                header = next(reader, None)  # skip header
                existing_file_entries = [
                    tuple(str(item).strip() for item in row) for row in reader if row
                ]

            # If the file on disk is identical to our current reduction_log, skip writing
            if current_runtime_entries == existing_file_entries:
                file_needs_update = False

        except Exception as e:
            print(f"[WARNING] Error reading log file ({e}). Forcing a fresh overwrite.")
            file_needs_update = True

    # 3. Write the file if a parameter changed or if the file doesn't exist
    if file_needs_update:
        # Get absolute path to see exactly where Python is looking on your computer
        abs_log_file = os.path.abspath(log_file)
        print(f"[DEBUG] Attempting disk write to absolute path:\n        --> {abs_log_file}")

        try:
            with open(abs_log_file, 'w', newline='') as f:
                writer = csv.writer(f)
                writer.writerow(log_headers)  # Always write headers first
                writer.writerows(reduction_log)  # Write the fresh parameters

                f.flush()  # Force Python to push data to internal buffer
                os.fsync(f.fileno())  # Force the OS to write buffer to physical disk

            print(f"✅ [INFO] Log book successfully updated and saved to: {abs_log_file}")

            # Double-check byte size immediately after writing
            print(f"[DEBUG] Verified file size on disk: {os.path.getsize(abs_log_file)} bytes")

        except Exception as write_error:
            print(f"❌ [CRITICAL WRITE ERROR] Failed to write file to disk: {write_error}")
    else:
        print(f"\n[INFO] Log book untouched. Saved file parameters already match current execution exactly.")

    if plotting_was_off:
        plt.ion()

    return result

def radial_integ(config, result, img1, file_name, det_str, ii, img1_variance=None):
    """Performs 1D radial integration using a dynamic mask for non-positive pixels."""
    ai = result['integration'].get('ai')
    permanent_mask = result['integration'].get('int_mask')
    integration_points = result['integration'].get('integration_points')

    if ai is None or permanent_mask is None or integration_points is None:
        return

    dynamic_mask = (permanent_mask == 1) | (img1 <= 0)
    mask = dynamic_mask.astype(bool)
    error_model = "azimuthal" if img1_variance is None else None

    try:
        from pyFAI.units import eq_q, register_radial_unit

        # 1. Register the exact string you want to use
        # We scale eq_q (which is in nm^-1) by 10 to get Å^-1, then apply arcsinh
        # 1. Register the custom unit directly in Å^-1
        # Since eq_q is in nm^-1, we multiply by 0.1 to convert it to Å^-1
        register_radial_unit(
            "arcsinh(q.A)_Numpy",
            scale=1.0,
            label=r"arcsinh($q \cdot \text{\AA}^{-1}$)",
            equation=lambda x, y, z, wavelength: np.arcsinh(0.1 * eq_q(x, y, z, wavelength))
        )

        # 2. Get the physical bounds of the detector in Å^-1
        q_array_A = ai.qArray(shape = img1.shape) / 10.0  # Convert detector's nm^-1 to Å^-1

        # Keep the q-bin boundaries fixed for this detector geometry. The
        # intensity-dependent mask still selects contributing pixels, but must
        # not move the bin centres between samples or exposures.
        active_pixels = q_array_A[permanent_mask != 1]
        q_min_phys = active_pixels.min()
        q_max_phys = active_pixels.max()

        # 3. Convert physical limits to arcsinh space (direct 1:1 mapping)
        radial_range_arcsinh = (
            np.arcsinh(q_min_phys),
            np.arcsinh(q_max_phys)
        )

        # 4. Integrate using the corrected unit and range
        q_arcsinh, I, sigma = ai.integrate1d(
            img1,
            npt=integration_points,
            correctSolidAngle=True,
            variance=img1_variance,
            mask=mask,
            unit="arcsinh(q.A)_Numpy",
            safe=True,
            method="splitpixel",
            radial_range=radial_range_arcsinh,
            error_model=error_model,
            flat=None,
            dark=None
        )

        # 5. Revert the grid back to standard q (Å^-1)
        # Because our custom unit was purely arcsinh(q_A), we just take the sinh!
        q = np.sinh(q_arcsinh)

        # -------------------------------------------------------------
        # 2. RESOLUTION (dq) CALCULATION
        # Extract parameters inherently known to pyFAI (Stored in SI Units: meters)
        det_dist_m = ai.dist
        wl_A = ai.wavelength * 1e10   # Convert meters back to Angstroms

        # Extract upstream collimation (L1) which pyFAI does not know
        class_file = result['overview']['det_files_' + det_str]
        L1_m = class_file['coll_m'][ii]
        hdf_name = class_file['name_hdf'][ii]

        #Check the toggle flag from the YAML!
        if config.get('physics_corrections', {}).get('calculate_resolution_smearing', False):
            dq = calculate_q_resolution(q, config, det_dist_m, wl_A, L1_m, hdf_name)
        else:
            dq = np.zeros_like(q) # Fill with zeros if turned off

        # 3. Stack and Export as 4 columns
        data_save = np.column_stack((q, I, sigma, dq))
        header_text = 'q (A-1), absolute intensity  I (1/cm), standard deviation, dq (A-1)'

        np.savetxt(file_name, data_save, delimiter=',', header=header_text, comments='# ')

    except Exception as e:
        print(f"  [ERROR] Radial integration failed: {e}")


def azimuthal_integ(config, result, img1, file_name, det_str, ii, img1_variance=None):
    """Performs 2D azimuthal integration, applies dynamic masking, and saves 1D profiles & sector cuts."""
    import os

    ai = result['integration'].get('ai')
    permanent_mask = result['integration'].get('int_mask')
    integration_points = result['integration'].get('integration_points')
    sectors_nr = config['analysis']['sectors_nr']

    if ai is None or permanent_mask is None or integration_points is None or sectors_nr is None:
        return None

    dynamic_mask = (permanent_mask == 1) | (img1 <= 0)
    mask = dynamic_mask.astype(bool)
    error_model = "azimuthal" if img1_variance is None else None

    try:
        I_all, q_all_sectors, angles_all, sigma_all = ai.integrate2d_ng(
            img1, integration_points, npt_azim=sectors_nr, correctSolidAngle=True,
            variance=img1_variance, mask=mask, method=('full', 'csr', 'cython'),
            unit='q_A^-1', safe=True, error_model=error_model, flat=None, dark=None
        )

        if q_all_sectors is not None:
            # EXTRACT PHYSICS PARAMETERS FOR RESOLUTION
            det_dist_m = ai.dist
            wl_A = ai.wavelength * 1e10
            class_file = result['overview']['det_files_' + det_str]
            L1_m = class_file['coll_m'][ii]
            hdf_name = class_file['name_hdf'][ii]

            data_save = np.column_stack((q_all_sectors, I_all.transpose(), sigma_all.transpose()))

            save_flag = config['analysis'].get('save_data_azimuthal', 0)
            if save_flag in [1, True, 'true', 'True']:

                print(f"    -> Azimuthal Export triggered. Slicing into {sectors_nr} sectors...")

                # 1. SAVE THE MASTER 2D CAKE PLOT
                header_text = f'q (A-1), {sectors_nr} columns for absolute intensity\nAngles {angles_all}'
                np.savetxt(file_name, data_save, delimiter=',', header=header_text, comments='# ')

                # Prepare Angle Midpoints
                npt_azim_plot = np.linspace(0, 360, sectors_nr + 1)
                range_angle_midpoints = [(npt_azim_plot[rr] + npt_azim_plot[rr+1]) / 2 for rr in range(sectors_nr)]

                q = q_all_sectors
                I = I_all.transpose()     # shape: (len(q), sectors_nr)
                sigma = sigma_all.transpose()

                # ==============================================================
                # 2. EXTRACT SECTOR AVERAGES I(q) WITH DYNAMIC dq SMEARING
                # ==============================================================
                base_dir = os.path.dirname(file_name)
                base_name = os.path.basename(file_name)

                for az_idx, chi_center in enumerate(range_angle_midpoints):
                    I_sector = I[:, az_idx]
                    sigma_sector = sigma[:, az_idx]

                    if config.get('physics_corrections', {}).get('calculate_resolution_smearing', False):
                        # Calculate highly specific dq for this exact sector angle
                        dq_sector = calculate_q_resolution(q, config, det_dist_m, wl_A, L1_m, hdf_name, chi_deg=chi_center)
                    else:
                        dq_sector = np.zeros_like(q)

                    # Package 4-column data (q, I, err, dq)
                    export_data_iq = np.column_stack((q, I_sector, sigma_sector, dq_sector))
                    hdr_iq = f"q(A-1), I(cm-1), err, dq(A-1) | Sector Angle: {chi_center:.1f} deg"

                    # Safely construct the filename so it never overwrites itself
                    new_filename = base_name.replace('azim_integ', f'sector_Iq_chi{chi_center:.0f}')
                    file_name_iq = os.path.join(base_dir, new_filename)

                    np.savetxt(file_name_iq, export_data_iq, delimiter=',', header=hdr_iq, comments='# ')

                print(f"    -> Saved {sectors_nr} individual sector cuts (Iq) successfully.")

                # ==============================================================
                # 3. EXTRACT AZIMUTHAL PROFILES I(chi) vs chi
                # ==============================================================
                raw_ranges = result['integration'].get('pixel_range_azim')
                ranges_to_save = parse_pixel_ranges(raw_ranges)

                if not ranges_to_save:
                    ranges_to_save = [[0, len(q)]]

                for i, q_bnds in enumerate(ranges_to_save):
                    start_idx = max(0, min(q_bnds[0], len(q) - 1))
                    end_idx = max(1, min(q_bnds[1], len(q)))

                    if start_idx >= end_idx:
                        continue

                    q_range = range(start_idx, end_idx)
                    I_select = I[q_range, :]
                    I_sum = np.nansum(I_select, axis=0)

                    export_data_ichi = np.column_stack((range_angle_midpoints, I_sum))
                    hdr_ichi = f"Chi_deg, I_Sum_q{q_bnds[0]}-{q_bnds[1]}"

                    new_ichi_filename = base_name.replace('azim_integ', f'azim_profile_q{q_bnds[0]}-{q_bnds[1]}')
                    file_name_ichi = os.path.join(base_dir, new_ichi_filename)

                    np.savetxt(file_name_ichi, export_data_ichi, delimiter=',', header=hdr_ichi, comments='# ')

            return data_save

    except Exception as e:
        print(f"  [ERROR] Azimuthal integration failed: {e}")

    return None
