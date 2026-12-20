import sqlite3
from collections import Counter
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse

from app.analytics import classify_device, referrer_host
from app.db import connect
from app.schemas import CreateLink, DayCount, LinkOut, ReferrerCount, StatsOut
from app.slugs import generate_slug

api = APIRouter(prefix="/api", tags=["links"])
redirects = APIRouter(tags=["redirect"])


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def get_db(request: Request) -> Iterator[sqlite3.Connection]:
    conn = connect(request.app.state.settings.db_path)
    try:
        yield conn
    finally:
        conn.close()


def enforce_rate_limit(request: Request) -> None:
    ip = request.client.host if request.client else "unknown"
    if not request.app.state.limiter.allow(ip):
        raise HTTPException(429, "Too many requests", headers={"Retry-After": "60"})


@api.post("/links", status_code=201, response_model=LinkOut)
def create_link(
    payload: CreateLink,
    request: Request,
    db: sqlite3.Connection = Depends(get_db),
    _: None = Depends(enforce_rate_limit),
) -> LinkOut:
    created = now_iso()
    expires = payload.expires_at.isoformat(timespec="seconds") if payload.expires_at else None

    for _attempt in range(5):
        slug = payload.slug or generate_slug()
        try:
            db.execute(
                "INSERT INTO links (slug, url, created_at, expires_at) VALUES (?, ?, ?, ?)",
                (slug, payload.url, created, expires),
            )
            db.commit()
            break
        except sqlite3.IntegrityError:
            db.rollback()
            if payload.slug:
                raise HTTPException(409, "slug already taken") from None
    else:
        raise HTTPException(503, "could not allocate a slug, try again")

    base = request.app.state.settings.base_url.rstrip("/")
    return LinkOut(
        slug=slug,
        short_url=f"{base}/{slug}",
        url=payload.url,
        created_at=created,
        expires_at=expires,
    )


@api.get("/links/{slug}/stats", response_model=StatsOut)
def link_stats(
    slug: str,
    days: int = Query(7, ge=1, le=90),
    db: sqlite3.Connection = Depends(get_db),
) -> StatsOut:
    link = db.execute("SELECT id, url FROM links WHERE slug = ?", (slug,)).fetchone()
    if link is None:
        raise HTTPException(404, "link not found")

    today = datetime.now(UTC).date()
    start = today - timedelta(days=days - 1)
    since = datetime.combine(start, datetime.min.time(), tzinfo=UTC).isoformat(timespec="seconds")

    total = db.execute("SELECT COUNT(*) FROM clicks WHERE link_id = ?", (link["id"],)).fetchone()[0]

    per_day = {
        r["day"]: r["n"]
        for r in db.execute(
            "SELECT substr(clicked_at, 1, 10) AS day, COUNT(*) AS n FROM clicks "
            "WHERE link_id = ? AND clicked_at >= ? GROUP BY day",
            (link["id"], since),
        )
    }
    series = [
        DayCount(date=(d := (start + timedelta(days=i)).isoformat()), clicks=per_day.get(d, 0))
        for i in range(days)
    ]

    referrers: Counter[str] = Counter()
    for r in db.execute(
        "SELECT referrer, COUNT(*) AS n FROM clicks WHERE link_id = ? AND clicked_at >= ? GROUP BY referrer",
        (link["id"], since),
    ):
        referrers[referrer_host(r["referrer"])] += r["n"]

    devices = {
        r["device"]: r["n"]
        for r in db.execute(
            "SELECT device, COUNT(*) AS n FROM clicks WHERE link_id = ? AND clicked_at >= ? GROUP BY device",
            (link["id"], since),
        )
    }

    return StatsOut(
        slug=slug,
        url=link["url"],
        total_clicks=total,
        period_days=days,
        clicks_by_day=series,
        top_referrers=[ReferrerCount(referrer=k, clicks=v) for k, v in referrers.most_common(5)],
        devices=devices,
    )


@redirects.get("/{slug}", include_in_schema=False)
def follow(slug: str, request: Request, db: sqlite3.Connection = Depends(get_db)) -> RedirectResponse:
    link = db.execute("SELECT id, url, expires_at FROM links WHERE slug = ?", (slug,)).fetchone()
    if link is None:
        raise HTTPException(404, "link not found")
    if link["expires_at"] and datetime.fromisoformat(link["expires_at"]) <= datetime.now(UTC):
        raise HTTPException(410, "link expired")

    db.execute(
        "INSERT INTO clicks (link_id, clicked_at, referrer, device) VALUES (?, ?, ?, ?)",
        (
            link["id"],
            now_iso(),
            request.headers.get("referer"),
            classify_device(request.headers.get("user-agent")),
        ),
    )
    db.commit()
    # 302 (not 301) so browsers don't cache the redirect and every click is counted.
    return RedirectResponse(link["url"], status_code=302)
