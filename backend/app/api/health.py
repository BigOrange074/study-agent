import sqlite3

from fastapi import APIRouter, HTTPException

from app.db import get_connection

router = APIRouter()


@router.get("/health")
def health() -> dict[str, str]:
    try:
        with get_connection() as connection:
            connection.execute("SELECT 1").fetchone()
    except (sqlite3.Error, OSError) as error:
        raise HTTPException(status_code=503, detail="Database unavailable") from error
    return {"status": "ok", "database": "ok"}
