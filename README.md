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

Tab 8 now uses a solvent subtraction table rather than fitting an automatic
background scale. Refresh the merged samples, mark solvent references (for
example D2O or H2O), then check the samples to subtract. Choose a reference and
a fixed factor between 0 and 1 for each sample; the default is 1. Multiple
selected samples can receive the same assignment using the apply button.
Selecting a sample or editing its factor previews the sample, scaled solvent
and difference inside the GUI, including negative intensities. Previewing does
not save figures or subtraction data.

The saved `analysis/merged/background_subtraction_table.csv` is the source of
the assignments: `sample,is_background,subtract,reference,factor`. Run background
subtraction to save only checked samples as `*_sample_bg_subtracted.dat`.
The calculation is `I_sample - factor * I_reference`, with propagated measurement
errors and no fitted normalization or constant. Exact measured q matches are
used; missing bins remain NaN on the sample grid. Headers retain input provenance
and record the reference, factor, coverage and input hashes. No batch figures
are saved. Background references themselves are not subtraction targets.

The incoherent step follows solvent subtraction and uses only the selected,
completed results whose assignments and inputs still match the table. Its
separate button can run this later without repeating solvent subtraction. Signed
measurements are retained and used in the residual constant fit, preserving the
q grid. Old unrelated output files are not consumed.

Both stages work without the GUI:

```powershell
# Create the CSV, optionally marking initial reference names in the config.
python darepy/caller_merging.py $cfg --background-review-only --set "merging_settings.background_references=[D2O,H2O]"
# Edit the CSV's flags, reference names and factors, then run the selected rows.
python darepy/caller_merging.py $cfg --solvent-only
# Optionally import a separately edited CSV without running processing.
python darepy/caller_merging.py $cfg --background-review-only --apply-background-table "edited_background_table.csv"
# Fit/subtract the residual incoherent signal afterwards.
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
