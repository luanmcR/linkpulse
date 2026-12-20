import re
from datetime import UTC, datetime

from pydantic import BaseModel, Field, field_validator

from app.slugs import RESERVED

SLUG_RE = re.compile(r"^[A-Za-z0-9_-]{3,32}$")


class CreateLink(BaseModel):
    url: str = Field(max_length=2048, examples=["https://example.com/some/long/path"])
    slug: str | None = Field(default=None, description="Optional custom slug")
    expires_at: datetime | None = Field(default=None, description="Optional expiry (UTC if no tz)")

    @field_validator("url")
    @classmethod
    def only_http(cls, v: str) -> str:
        from urllib.parse import urlparse

        parsed = urlparse(v)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("url must be an absolute http(s) URL")
        return v

    @field_validator("slug")
    @classmethod
    def valid_slug(cls, v: str | None) -> str | None:
        if v is None:
            return v
        if not SLUG_RE.match(v):
            raise ValueError("slug must be 3-32 chars: letters, digits, '-' or '_'")
        if v.lower() in RESERVED:
            raise ValueError("slug is reserved")
        return v

    @field_validator("expires_at")
    @classmethod
    def in_future(cls, v: datetime | None) -> datetime | None:
        if v is None:
            return v
        if v.tzinfo is None:
            v = v.replace(tzinfo=UTC)
        if v <= datetime.now(UTC):
            raise ValueError("expires_at must be in the future")
        return v.astimezone(UTC)


class LinkOut(BaseModel):
    slug: str
    short_url: str
    url: str
    created_at: str
    expires_at: str | None


class DayCount(BaseModel):
    date: str
    clicks: int


class ReferrerCount(BaseModel):
    referrer: str
    clicks: int


class StatsOut(BaseModel):
    slug: str
    url: str
    total_clicks: int
    period_days: int
    clicks_by_day: list[DayCount]
    top_referrers: list[ReferrerCount]
    devices: dict[str, int]
