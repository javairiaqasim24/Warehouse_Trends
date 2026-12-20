import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "etl"), str(ROOT / "backend")]
os.environ.setdefault("DATABASE_URL", "postgresql://dwbi:dwbi_password@localhost:5433/github_dw")
