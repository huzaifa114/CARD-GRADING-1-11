import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
venv_python = ROOT / ".venv" / "Scripts" / "python.exe"

dirs_to_test = [
    "services/auth-service",
    "services/core-api",
    "services/scan-worker",
    "services/inference-worker",
    "services/ingestion-service",
    "packages/db-core",
    "packages/dataset-manager",
    "packages/mlops-client"
]

all_passed = True

# Gather all package directories to add to PYTHONPATH
packages_dir = ROOT / "packages"
pkg_paths = []
if packages_dir.exists():
    for child in packages_dir.iterdir():
        if child.is_dir():
            pkg_paths.append(str(child))

for d in dirs_to_test:
    p = ROOT / d
    if not p.exists():
        continue

    env = os.environ.copy()
    
    # PYTHONPATH = current_service + all_packages
    paths = [str(p)] + pkg_paths
    env["PYTHONPATH"] = os.pathsep.join(paths)

    # Use the python executable from the venv
    cmd = [str(venv_python), "-m", "pytest", "tests", "-v"]
    
    result = subprocess.run(cmd, cwd=str(p), env=env)
    if result.returncode != 0:
        all_passed = False
    else:
        pass

if not all_passed:
    sys.exit(1)
