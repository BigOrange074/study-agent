from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ResourceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    source: str = Field(min_length=1)
    source_id: str | None = Field(default=None, min_length=1)
    resource_type: str = Field(min_length=1)
    url: str = Field(min_length=1)
    title: str | None = None
    author: str | None = None
    description: str | None = None
    content: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    published_at: datetime | None = None
    fetched_at: datetime | None = None
    summary: str | None = None

    @field_validator("published_at", "fetched_at")
    @classmethod
    def utc_timestamp(cls, value):
        if value is not None:
            if value.tzinfo is None:
                raise ValueError("Timestamp must include timezone")
            return value.astimezone(timezone.utc)
        return value


class ResourceUpdate(ResourceCreate):
    source: str | None = Field(default=None, min_length=1)
    resource_type: str | None = Field(default=None, min_length=1)
    url: str | None = Field(default=None, min_length=1)

    @field_validator("source", "resource_type", "url", "metadata", "fetched_at", mode="before")
    @classmethod
    def disallow_explicit_null(cls, value):
        if value is None:
            raise ValueError("This field cannot be explicitly null")
        return value
