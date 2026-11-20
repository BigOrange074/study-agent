import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_DIR = BACKEND_DIR.parent
FRONTEND_DIR = PROJECT_DIR / "frontend"


def get_database_path() -> Path:
    # Relative overrides are resolved against backend/, independent of the working directory.
    path = Path(os.environ.get("DATABASE_PATH", "data/app.db"))
    return path if path.is_absolute() else BACKEND_DIR / path
