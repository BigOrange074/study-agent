import json
import sqlite3
from datetime import datetime, timezone
from typing import Any

from app.db import get_connection
from app.schemas.resource import ResourceCreate, ResourceUpdate


class ResourceConflictError(ValueError):
    """A resource with the same URL or platform ID already exists."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _record(row) -> dict[str, Any] | None:
    if row is None:
        return None
    result = dict(row)
    result["metadata"] = json.loads(result["metadata"])
    return result


def _fields(data: ResourceCreate, *, partial: bool = False) -> dict:
    result = data.model_dump(mode="json", exclude_unset=partial)
    if "metadata" in result:
        result["metadata"] = json.dumps(result["metadata"], ensure_ascii=False, allow_nan=False)
    return result


def create_resource(data: ResourceCreate) -> dict:
    fields = _fields(data)
    now = _now()
    fields["fetched_at"] = fields["fetched_at"] or now
    fields["created_at"] = now
    fields["summarized_at"] = now if fields["summary"] is not None else None
    columns = ", ".join(fields)
    placeholders = ", ".join("?" for _ in fields)
    try:
        with get_connection() as connection:
            cursor = connection.execute(f"INSERT INTO resources ({columns}) VALUES ({placeholders})", list(fields.values()))
            return _record(connection.execute("SELECT * FROM resources WHERE id = ?", (cursor.lastrowid,)).fetchone())
    except sqlite3.IntegrityError as error:
        if "UNIQUE constraint failed" in str(error):
            raise ResourceConflictError("Resource URL or (source, source_id) already exists") from error
        raise


def get_resource(resource_id: int) -> dict | None:
    with get_connection() as connection:
        return _record(connection.execute("SELECT * FROM resources WHERE id = ?", (resource_id,)).fetchone())


def get_resource_by_url(url: str) -> dict | None:
    """按 url（resources 表的唯一约束字段）反查资源；study_plan.adopt_plan() 用它把
    ResourceOption（只有 option_id/url）解析回 resources 表的自增主键，mock 来源的
    资源没有入库，查不到就是 None，调用方按"无法判断资源来源"处理，不报错。"""
    with get_connection() as connection:
        return _record(connection.execute("SELECT * FROM resources WHERE url = ?", (url,)).fetchone())


def list_resources(*, source: str | None = None, resource_type: str | None = None, limit: int = 20, offset: int = 0) -> list[dict]:
    if not 1 <= limit <= 100 or offset < 0:
        raise ValueError("limit must be between 1 and 100; offset must be nonnegative")
    clauses, values = [], []
    for key, value in (("source", source), ("resource_type", resource_type)):
        if value is not None:
            clauses.append(f"{key} = ?")
            values.append(value)
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    with get_connection() as connection:
        rows = connection.execute("SELECT * FROM resources" + where + " ORDER BY id DESC LIMIT ? OFFSET ?", values + [limit, offset]).fetchall()
        return [_record(row) for row in rows]


def update_resource(resource_id: int, data: ResourceUpdate) -> dict | None:
    fields = _fields(data, partial=True)
    try:
        with get_connection() as connection:
            current = connection.execute("SELECT * FROM resources WHERE id = ?", (resource_id,)).fetchone()
            if current is None:
                return None
            content_changed = "content" in fields and fields["content"] != current["content"]
            if "summary" in fields:
                fields["summarized_at"] = _now() if fields["summary"] is not None else None
            elif content_changed:
                fields.update(summary=None, summarized_at=None)
            if fields:
                assignments = ", ".join(f"{key} = ?" for key in fields)
                connection.execute(f"UPDATE resources SET {assignments} WHERE id = ?", list(fields.values()) + [resource_id])
            return _record(connection.execute("SELECT * FROM resources WHERE id = ?", (resource_id,)).fetchone())
    except sqlite3.IntegrityError as error:
        if "UNIQUE constraint failed" in str(error):
            raise ResourceConflictError("Resource URL or (source, source_id) already exists") from error
        raise


def delete_resource(resource_id: int) -> bool:
    with get_connection() as connection:
        return connection.execute("DELETE FROM resources WHERE id = ?", (resource_id,)).rowcount > 0
