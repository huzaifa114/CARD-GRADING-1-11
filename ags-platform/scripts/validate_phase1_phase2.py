"""
Phase 1 + 2 Validation Script
Runs all checks in sequence. Exit code 0 = all pass.

Usage (from monorepo root):
    python scripts/validate_phase1_phase2.py
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
FAIL = False


def run(label: str, cmd: list[str], cwd: Path = ROOT) -> bool:
    result = subprocess.run(cmd, cwd=str(cwd))
    return result.returncode == 0


checks = [
    ("Ruff lint check",
     ["ruff", "check", "packages/", "services/"],
     ROOT),

    ("Mypy type check — db-core",
     ["mypy", "packages/db-core/db_core", "--ignore-missing-imports"],
     ROOT),

    ("Mypy type check — auth-service",
     ["mypy", "services/auth-service/app", "--ignore-missing-imports"],
     ROOT),

    ("Pytest — db-core",
     ["pytest", "packages/db-core/tests", "-v"],
     ROOT),

    ("Pytest — auth-service",
     ["pytest", "services/auth-service/tests", "-v"],
     ROOT),
]

results = []
for label, cmd, cwd in checks:
    ok = run(label, cmd, cwd)
    results.append((label, ok))

all_pass = True
for label, ok in results:
    status = "✓" if ok else "✗"
    if not ok:
        all_pass = False

if all_pass:
    sys.exit(0)
else:
    sys.exit(1)
