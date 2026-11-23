import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from app.config import get_database_path


@contextmanager
def get_connection(database_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    path = database_path if database_path is not None else get_database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_database(database_path: Path | None = None) -> None:
    from app.models.resource import RESOURCE_SCHEMA
    from app.models.concept import CONCEPT_SCHEMA
    from app.models.learning import LEARNING_SCHEMA
    from app.models.study_plan import STUDY_PLAN_SCHEMA
    from app.models.step_check import STEP_CHECK_SCHEMA
    from app.models.onboarding import ONBOARDING_SCHEMA
    with get_connection(database_path) as connection:
        connection.executescript(RESOURCE_SCHEMA)
        connection.executescript(CONCEPT_SCHEMA)  # knowledge_points 外键引用 concepts，必须先建
        connection.executescript(LEARNING_SCHEMA)
        connection.executescript(STUDY_PLAN_SCHEMA)
        connection.executescript(STEP_CHECK_SCHEMA)  # 外键引用 study_plan_steps，必须在其后建
        connection.executescript(ONBOARDING_SCHEMA)
        # Upgrade existing local databases without dropping plans or history.
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(study_plans)")}
        if "pinned_at" not in columns:
            connection.execute("ALTER TABLE study_plans ADD COLUMN pinned_at TEXT")
