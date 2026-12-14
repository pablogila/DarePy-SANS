# DarePy-SANS

![Python Version](https://img.shields.io/badge/python-3.9%2B-blue)
![Version](https://img.shields.io/badge/version-v2026.1.0-brightgreen)

**DarePy-SANS** is a Python-based data reduction pipeline and graphical editor interface tailored for Small-Angle Neutron Scattering (SANS) analysis, optimized for SANS-LLB and SANS-I at the Paul Scherrer Institute (PSI). This repository provides the core processing libraries alongside an interactive visual environment to streamline experiment configuration and data reduction.

---

## Table of Contents
- [Prerequisites](#prerequisites)
- [A – Installing for the First Time](#a--installing-for-the-first-time)
- [B – Using the Code After the First Installation](#b--using-the-code-after-the-first-installation)
- [Contributing](#contributing)
- [License](#license)

---

## Prerequisites

Before you begin, ensure you have the following installed on your system:
* **Git**: [Download and install Git](https://git-scm.com/) if you haven't already.
* **Python**: Version 3.11 or higher is highly recommended.

## Listing and merging without the GUI

Run the callers directly in a terminal or with Spyder `%run`. No GUI, Tk or Qt
imports are required for listing, review-table editing, merging or saved plots.
The GUI uses the same processing code and files. Console feedback remains in
the terminal or Spyder when callers are run directly.

The examples below run from the repository root. Set `$cfg` to your experiment's
configuration. Supplying its path avoids relying on the active-experiment pointer;
omitting it continues to use that pointer.

```powershell
$cfg = "experiments/20261253_Roger/config_experiment.yaml"
python darepy/caller_listing.py $cfg
python darepy/caller_merging.py $cfg --review-only
```

Listing writes a complete `analysis/all_files.csv` and `all_files.html`, including
excluded scans. Processing metadata still excludes them. Edit **only the
`excluded` column** (`True` / `False`) to change global exclusions, then apply it:

```powershell
python darepy/caller_listing.py $cfg --apply-exclusions "experiments/20261253_Roger/analysis/all_files.csv"
```

Alternatively, `caller_listing --exclude-scans "13578:13588"` adds global
exclusions; `--include-scans "13578"` removes them. Both save the configuration
and refresh the inventories. Existing exclusions not represented in an imported
inventory are preserved. Replace example scan numbers with your measurements.

The merge review writes `analysis/merged/merging_table.csv` and its matching HTML.
Edit the CSV's **`included` column** (`True` / `False`), independently for each
file/frame. Running review again preserves those choices. Other columns describe
the integrated data and are refreshed from the source measurements.

```powershell
# Review only: do not merge or save preview figures.
python darepy/caller_merging.py $cfg --review-only

# Exclude a particular scan from merging only, and save both review files.
python darepy/caller_merging.py $cfg --review-only --exclude-scans "13608"

# Restore a scan or import a separately edited merging table.
python darepy/caller_merging.py $cfg --review-only --include-scans "13608"
python darepy/caller_merging.py $cfg --review-only --apply-table "edited_merging_table.csv"

# Accept missing-file removal and discover new files. New files stay unselected
# when a saved table already exists, until explicitly included.
python darepy/caller_merging.py $cfg --review-only --refresh-table

# Step 2: use the saved table. Steps 3 and 4 remain separate.
python darepy/caller_merging.py $cfg --merging-only
python darepy/caller_merging.py $cfg --background-only
```

Globally excluded scans cannot be re-enabled by the merging table. Use
`caller_listing --include-scans` to remove the global exclusion first.

With `merging_settings.common_q_export` enabled, matching input grids use the
union of their measured q positions. Longer curves retain their full range;
shorter exports contain explicit `NaN` intensity/error/resolution gaps. These
are missing measurements, not interpolated or extrapolated intensities. Use
finite values present in both curves when subtracting them. Exact repeated q
measurements are combined with propagated uncertainties.

Tab 7 gives a nonblocking notice when neighbouring detector distances have no
common measured q region. With automatic overlap selection off, the notice
uses manual clipping. Merged headers record the selected scans and frames.

`merging_settings.automatic_overlap` is enabled by default in GUI and CLI.
It ignores manual skip counts and starts from the complete selected radial
measurements. The broadest supported overlap is preferred; smaller edge-trimmed
intervals are tried only if the complete interval cannot support a fit. A
transition needs three consecutive agreeing reference bins. Only the longer
distance is used below that transition; the shorter distance is used above
it, avoiding export of background-dominated long-distance tails. If no verified
transition exists, merging continues with a warning and retains the overlap.
No artificial bridge or resampling is used. Headers record the fit interval,
transition q, retained range and excluded edge counts for each distance.
In automatic mode the review preview displays the full input curves; the
resulting automatic cuts are recorded when step 2 runs. Disabling this option
restores manual clipping, whose counts refer to original integration-bin indices.

During step 2, `merging_settings.correct_detector_background` enables a
positive constant detector-background correction on longer-distance curves.
Fits are attempted automatically without a slope-difference threshold.
A robust joint fit uses `I_long = A * I_reference + B`, then applies
`(I_long - B) / A` to the longer-distance curve. The shortest-distance scale
stays fixed. Fits need measured overlap, a significant positive offset,
constrained parameters, and improved residual agreement; otherwise ordinary
scaling continues. Automatic fitting allows signed residuals in weak bins:
the offset is not capped by the smallest noisy observation. This empirical correction
cannot identify the physical source of a discrepancy or repair arbitrary
q-dependent backgrounds.
The former `background_slope_threshold` setting is no longer read; an existing
value in an older experiment config is retained as an unused report field.

Applied corrections are recorded in merged headers with scans, reference
distance, offset and scale uncertainties, overlap bounds, and fit covariance.
Exported errors include the fitted parameter uncertainty, which is correlated
across q bins. Narrow overlap can therefore give large scaling uncertainties
even when a visible edge bump is reduced. The broad overlap improves
identifiability but does not establish the physical source of the offset.
No additional q points are invented.

Edit YAML directly, or use repeatable `--set KEY=VALUE` options on either caller.
Values use YAML syntax. Use brackets for numeric detector-distance keys:

```powershell
python darepy/caller_merging.py $cfg --review-only --set "merging_settings.skip_start[1.9]=5" --set "merging_settings.common_q_export=true"
python darepy/caller_listing.py $cfg --set "pipeline_control.force_reintegrate=true"
```

Explicit edits are validated before replacing the configuration, preserving its
comments. Without a processing-mode option,
`caller_merging` follows the enabled steps in `merging_settings`: step 1 now
refreshes the review table without generating batch preview figures. Both callers
provide `--help`. If `analysis_flags.add_id` is set, outputs use
`analysis_<add_id>` instead of `analysis`.

### Reviewed solvent subtraction

In Tab 8, adjust the Step 3 table and then use the blue Run selected solvent
subtractions button directly below it. Review the Step 4 table and use
its blue Run selected incoherent subtractions button below the table. These GUI
actions do not require step-enable checkboxes.

Tab 8 now uses a solvent subtraction table rather than fitting an automatic
background scale. Refresh the merged samples, mark solvent references (for
example D2O or H2O), then check the samples to subtract. Choose a reference and
a fixed factor between 0 and 1 for each sample; the default is 1. The Reference
and Subtract table cells have Yes/No dropdowns. Ctrl/Shift selects multiple rows;
dropdown choices apply to that selection. The separate Use background selector
and Apply background to selected rows button assign a reference to the whole
selection without changing individual factors or Subtract choices. Reference
rows are skipped when applying a background or enabling subtraction.
Selecting a sample or editing its factor previews the sample, scaled solvent
and difference inside the GUI, including negative intensities. Previewing does
not save figures or subtraction data.
Factor is edited directly in the table: Enter or clicking away applies a value
between 0 and 1; Esc cancels. As with the dropdowns, a factor edit applies to
selected sample rows. There is no duplicate editor below the table.
The preview provides Auto-fit, Zoom in/out, mouse-wheel zoom centred at the
pointer, and the Matplotlib pan/rectangle-zoom toolbar. Manual zoom turns off
Auto-fit on changes so factor edits preserve the view; Auto-fit restores the
full measured range and automatic scaling.
Auto-fit uses finite intensity values with a small margin, rather than expanding
the range to every error-bar tip or an artificial zero line. Positive-only
previews use a log y axis; signed results use a signed-log axis. Background
markers show every measured reference point even where common-q NaN padding
breaks the connecting line. Padding remains missing data and is not interpolated.

The saved `analysis/merged/background_subtraction_table.csv` is the source of
the assignments: `sample,is_background,subtract,reference,factor,preparation`. Run background
subtraction to save only checked samples as `*_sample_bg_subtracted.dat`.
The calculation is `I_sample - factor * I_reference`, with propagated measurement
errors and no fitted sample normalization or extra offset. With Measured
preparation, exact measured q matches are used. Sample missing bins remain NaN.
Headers retain input provenance
and record the reference, factor, coverage and input hashes. No batch figures
are saved. Background references themselves are not subtraction targets.

The Preparation dropdown appears once at the top, beside Use background and
Apply background to selected rows. Choosing a background shows its saved
preparation; selecting a new method changes that reference for every sample
assigned to it. Measured (`measured` in the CSV) keeps
the original values. Fill gaps (`fill_gaps`) uses distance-weighted neighbouring
measurements and propagates their errors. Flat background (`flat`) estimates a
constant from a statistically consistent high-q interval, then uses that level
across the reference's measured q coverage, including noisy low-q bins. A broad
interval with at least 12 measured bins is required; strongly structured
references cannot be forced into a flat model. The uncertainty includes the
weighted-mean error and excess plateau scatter. Neither method extrapolates
beyond measured coverage or changes the measured merged file.

Prepared bins are estimates, not new measurements or improved counting
statistics. Neighbour estimates share their source bins; the flat-level
uncertainty is common across q and across samples using that reference.
Flat preparation assumes the solvent is physically flat at low q and can
remove a real upturn, so compare the measured and prepared reference in the
preview. Unknown calibration errors are not inferred by averaging. Headers
record the method, fit range, level, uncertainty and shared-error interpretation.
Older five-column tables remain readable and default to Measured.

Step 4 has an independent review table with an on-demand plot of the input,
fitted constant, highlighted fit region and calculated subtracted curve.
Each sample can use Merged input directly, or Solvent-subtracted input; solvent
subtraction is optional. The input choice can be applied to multiple selected
rows. Mark Subtract=Yes only for results to save. Edit the number of high-q
tail points, optional fit q limits and factor (0–1) per sample, or for a group of
selected rows. With q limits blank, the last N finite measured bins are fitted;
entering a q range overrides N. The constant is calculated from signed values
with uncertainty weighting, then multiplied by the sample's factor. A
non-positive mean removes no positive incoherent level. A visibly nonflat fit
region produces a notice so its range can be adjusted, rather than silently
assuming that all high-q scattering is incoherent.

The saved `analysis/merged/incoherent_subtraction_table.csv` contains
`sample,enabled,source,last_points,qmin,qmax,factor`; source is `merged` or
`solvent`. Calculations and saved `*_subtracted.dat` results use the same code.
Original q grids, missing bins and signed intensities are retained. Headers
record the input, fit bounds, constant, uncertainties, factor and source hash.
Per-point errors conservatively include fitted-level uncertainty, which is
shared across q. No batch images are saved. For solvent input only, the
completed solvent result must still match that sample's assignment and merged
inputs; unrelated stale results do not block valid selected samples. The
global YAML `last_points_to_fit` and `scale_subtraction` seed new review rows;
saved per-sample choices take precedence thereafter.

Both stages work without the GUI:

```powershell
# Create the CSV, optionally marking initial reference names in the config.
python darepy/caller_merging.py $cfg --background-review-only --set "merging_settings.background_references=[D2O,H2O]"
# Edit the CSV's flags, reference names and factors, then run the selected rows.
python darepy/caller_merging.py $cfg --solvent-only
# Optionally import a separately edited CSV without running processing.
python darepy/caller_merging.py $cfg --background-review-only --apply-background-table "edited_background_table.csv"
# Create the independent incoherent table (no solvent step required).
python darepy/caller_merging.py $cfg --incoherent-review-only
# Edit enabled, source, last_points, qmin/qmax and factor in the CSV, then run.
python darepy/caller_merging.py $cfg --incoherent-only
```

The older `background_sample`, `background_scale_region` and
`background_scale_points` settings no longer control step 3. Existing experiment
fields remain in the YAML report; the GUI saves marked reference names in
`merging_settings.background_references`, with detailed assignments in the CSV.

### Configuration compatibility and experiment report

The GUI and all callers share a compatibility check whenever they load a config.
Missing fields are added using the structural defaults in
`darepy/codes/config_defaults.yaml`; existing values, comments, sample/distance
mappings and extra fields are retained. Extra fields are reported as possibly
unused rather than deleted. Measured beam centres, masks, scan numbers and sample
thicknesses are never copied from the example experiment. Missing measured values
remain empty and are listed for review; missing processing switches use conservative
defaults.

The first adaptation prints a summary in the GUI console or terminal. The config
itself stores the schema version, added-field history, possibly unused fields and
review reminders under `_darepy_config_report`, so it can remain the experiment's
report without additional report files. Unchanged checks are silent and do not
rewrite the YAML. A later missing field, new extra field or updated schema triggers
another reported check. Incompatible value types are flagged and preserved for
manual review.

To check/adapt a config without processing measurements:

```powershell
python darepy/caller_listing.py $cfg --check-config
# The same option is available in caller_merging.py.
```

---

## A – Installing for the First Time

### Step 0: Creating the Right Structure
1. Choose or determine a directory on your computer.
2. Create a folder named `SANS_analysis` (or a similar preferred name).
3. Open your terminal or command line interface and navigate into this folder. You will create the Python environment here (**Step 1**) and clone the Git repository (**Step 2**).

### Step 1: Create and Activate a Python Environment
Using standard Python (`venv`), initialize and enable an isolated environment to prevent dependency conflicts.

1. **Create a virtual environment** named `darepy-env`:
```bash
   python -m venv darepy-env
```

2. **Activate the virtual environment**:
* **Linux/macOS:**
```bash
source darepy-env/bin/activate

```


* **Windows (Command Prompt):**
```cmd
darepy-env\Scripts\activate.bat

```


* **Windows (PowerShell):**
```powershell
.\darepy-env\Scripts\Activate.ps1

```





### Step 2: Clone the Repository (main branch is often updated)

Open your terminal (Linux/macOS) or Command Prompt/PowerShell (Windows) and run the following commands:

1. **Clone the repository** using Git:
```bash
git clone https://github.com/vivianel/DarePy-SANS.git

```


2. **Navigate into the cloned directory**:
```bash
cd DarePy-SANS

```



### Step 3: Install Package Dependencies

Once your environment is active, ensure your core package installer (`pip`) is up to date, and then install the pipeline's dependencies using the provided `requirements.txt` file.

1. **Upgrade pip**:
```bash
python -m pip install --upgrade pip

```


2. **Install the required packages**:
```bash
pip install -r requirements.txt

```



### Step 4: Verify the Installation

To verify that the dependencies (such as `ruamel.yaml` or any SANS processing libraries) were installed successfully into your environment, you can test-import python or look at the package list:

1. **List installed packages**:
```bash
pip list

```



You are now ready to run the data reduction pipeline.

### Step 5: Run the codes


In the `experiments` folder, you can create multiple experiment folders. To add a new experiment, make a new folder, call it the proposal number and a short ID. From `default_exp`, make sure to copy the `config_experiment.yaml` and `instrument_registry.yaml` files in the new folder. The hdf data files from the beamtime should be copied within your experiment folder as `raw_data`. The `default_exp` cloned from the git repository is an example of the expected structure for the experiment.

1. **Start the darePy gui**
  
Navigate to the right experiment folder and the execute the code `launch_gui.py`, directly in the command line.

```bash
cd <go to youe experiment folder>
python launch_gui.py

```

Then follow the steps for running the data reduction.

2. **Install spyder (if preferred)**:

If you prefer, you can have a "matlab" feeling by running the codes in spyder. Make sure you are in the correct and activated python environment

```bash
pip install spyder

```

Navigate the the correct experiment folder, and run the `launch_gui.py` script.

```bash
launch_gui.py

```



> **Note:** If the gui is used, the codes within the `darepy` folder should not be changed. They should only be needed in case we run in the command line for debugging reasons.

### Step 6: Deactivate the environment

You should deactivate your environment when you're finished working. Simply run in the command line:

1. **Deactivate the virtual environment**:
```bash
deactivate

```



---

## B – Using the code after the first installation

Go to the directory where the environment and the git repository are saved.

> **Tip:** Because the main branch is constantly updated, you can pull the latest changes at any time from inside this directory.

1. **Pull the latest changes**:
```bash
git pull origin main

```


2. **Activate the virtual environment**:
*(Use the appropriate activation command for your OS from Step 1)*

4. **Run the code in the command line or spyder**:
```bash
python launch_gui.py

```

Find your codes and have fun!

##   Contributing
Contributions to DarePy-SANS are welcome! If you find a bug or have a feature request, please open an issue in the repository. If you would like to contribute code, please open a Pull Request.

## Acknowledgments
I acknowledgment my colleagues, users, and contributors, for reporting bugs and help me test.
