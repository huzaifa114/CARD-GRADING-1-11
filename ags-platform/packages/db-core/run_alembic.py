import os
import subprocess
import sys

# Ensure we are in the correct directory
os.chdir(os.path.dirname(os.path.abspath(__file__)))

os.environ["DATABASE_URL"] = "postgresql+asyncpg://ags:ags_dev_pass@localhost:5432/ags_db"
try:
    subprocess.run(
        [
            r"..\..\.venv\Scripts\python.exe",
            "-m",
            "alembic",
            "revision",
            "--autogenerate",
            "-m",
            "milestone_a_hierarchy",
        ],
        check=True,
    )
except subprocess.CalledProcessError as e:
    print(f"Alembic failed with exit code {e.returncode}")
    sys.exit(e.returncode)
