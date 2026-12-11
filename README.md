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

Edit YAML directly, or use repeatable `--set KEY=VALUE` options on either caller.
Values use YAML syntax. Use brackets for numeric detector-distance keys:

```powershell
python darepy/caller_merging.py $cfg --review-only --set "merging_settings.skip_start[1.9]=5" --set "merging_settings.common_q_export=true"
python darepy/caller_listing.py $cfg --set "pipeline_control.force_reintegrate=true"
```

Explicit edits are validated before replacing the configuration, preserving its
comments. Ordinary runs do not rewrite it. Without a processing-mode option,
`caller_merging` follows the enabled steps in `merging_settings`: step 1 now
refreshes the review table without generating batch preview figures. Both callers
provide `--help`. If `analysis_flags.add_id` is set, outputs use
`analysis_<add_id>` instead of `analysis`.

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
