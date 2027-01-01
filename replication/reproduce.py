"""Single offline entry point. No cloud commands or network calls."""
import os,sys,subprocess
from pathlib import Path
import os
import argparse
parser = argparse.ArgumentParser()
parser.add_argument("dataset",type=Path,help="Extracted Zenodo dataset")
parser.add_argument("--analysis-only",action="store_true")
args = parser.parse_args()
code = Path(__file__).resolve().parent
root = args.dataset.resolve(strict=True)
if not (root/"data/main-936.csv").is_file():
    parser.error("Missing data/main-936.csv")
os.environ["SPE_DATA_ROOT"] = str(root)
if root.joinpath('derived').is_symlink():
    raise SystemExit('Use a regular derived directory in the extracted archive')
if not __debug__:raise SystemExit('Assertions must be enabled')
os.environ.update(PYTHONDONTWRITEBYTECODE='1',MPLBACKEND='Agg',MPLCONFIGDIR=str(root/'derived/font-cache'),SOURCE_DATE_EPOCH='1800000000',OPENBLAS_NUM_THREADS='1')
if args.analysis_only:
    scripts=['decisions.py','analysis/plots.py','analysis/extras.py','analysis/supplement.py']
else:
    scripts=['decisions.py','analysis/plots.py','analysis/extras.py','analysis/supplement.py','analysis/verify.py']

for s in scripts:
    print("Running",s,flush=True)
    subprocess.run([sys.executable,str(code/s)],cwd=root,check=True)
