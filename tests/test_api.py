import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.analytics import classify_device, referrer_host
from app.config import Settings
from app.main import create_app
from app.ratelimit import TokenBucketLimiter


@pytest.fixture
def settings(tmp_path):
    return Settings(
        db_path=str(tmp_path / "test.db"),
        base_url="http://short.test",
        rate_limit_per_minute=100,
    )


@pytest.fixture
def client(settings):
    return TestClient(create_app(settings), follow_redirects=False)


def create(client, **body):
    body.setdefault("url", "https://example.com/very/long/path")
    return client.post("/api/links", json=body)


def test_create_and_redirect(client):
    r = create(client)
    assert r.status_code == 201
    data = r.json()
    assert data["short_url"] == f"http://short.test/{data['slug']}"
    assert len(data["slug"]) == 7

    redirect = client.get(f"/{data['slug']}")
    assert redirect.status_code == 302
    assert redirect.headers["location"] == "https://example.com/very/long/path"


def test_custom_slug_and_conflict(client):
    assert create(client, slug="my-link").status_code == 201
    assert create(client, slug="my-link").status_code == 409


@pytest.mark.parametrize("slug", ["ab", "has space", "api", "DOCS", "x" * 33])
def test_invalid_or_reserved_slug(client, slug):
    assert create(client, slug=slug).status_code == 422


@pytest.mark.parametrize("url", ["javascript:alert(1)", "ftp://x.com/f", "not a url", "https://"])
def test_rejects_non_http_urls(client, url):
    assert create(client, url=url).status_code == 422


def test_rejects_past_expiry(client):
    assert create(client, expires_at="2000-01-01T00:00:00Z").status_code == 422


def test_unknown_slug_is_404(client):
    assert client.get("/nope123").status_code == 404
    assert client.get("/api/links/nope123/stats").status_code == 404


def test_expired_link_returns_410(client, settings):
    slug = create(client, expires_at="2999-01-01T00:00:00Z").json()["slug"]
    assert client.get(f"/{slug}").status_code == 302
    with sqlite3.connect(settings.db_path) as conn:
        conn.execute("UPDATE links SET expires_at = '2000-01-01T00:00:00+00:00' WHERE slug = ?", (slug,))
    assert client.get(f"/{slug}").status_code == 410


def test_stats_aggregate_clicks(client):
    slug = create(client).json()["slug"]
    mobile = {"user-agent": "Mozilla/5.0 (iPhone) Mobile", "referer": "https://news.ycombinator.com/item?id=1"}
    desktop = {"user-agent": "Mozilla/5.0 (X11; Linux x86_64)"}
    client.get(f"/{slug}", headers=mobile)
    client.get(f"/{slug}", headers=mobile)
    client.get(f"/{slug}", headers=desktop)

    stats = client.get(f"/api/links/{slug}/stats?days=3").json()
    assert stats["total_clicks"] == 3
    assert len(stats["clicks_by_day"]) == 3
    assert stats["clicks_by_day"][-1]["clicks"] == 3  # last entry is today
    assert stats["devices"] == {"mobile": 2, "desktop": 1}
    assert stats["top_referrers"][0] == {"referrer": "news.ycombinator.com", "clicks": 2}
    assert {"referrer": "direct", "clicks": 1} in stats["top_referrers"]


def test_stats_days_validation(client):
    slug = create(client).json()["slug"]
    assert client.get(f"/api/links/{slug}/stats?days=0").status_code == 422
    assert client.get(f"/api/links/{slug}/stats?days=91").status_code == 422


def test_rate_limit_applies_to_creation(tmp_path):
    s = Settings(db_path=str(tmp_path / "rl.db"), rate_limit_per_minute=2)
    c = TestClient(create_app(s), follow_redirects=False)
    assert create(c).status_code == 201
    assert create(c).status_code == 201
    blocked = create(c)
    assert blocked.status_code == 429
    assert blocked.headers["retry-after"] == "60"


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_token_bucket_refills_over_time():
    now = [0.0]
    limiter = TokenBucketLimiter(per_minute=60, clock=lambda: now[0])  # 1 token/second
    assert all(limiter.allow("ip") for _ in range(60))
    assert not limiter.allow("ip")
    now[0] += 2
    assert limiter.allow("ip") and limiter.allow("ip")
    assert not limiter.allow("ip")
    assert limiter.allow("other-ip")  # buckets are per key


def test_device_and_referrer_helpers():
    assert classify_device("Googlebot/2.1") == "bot"
    assert classify_device("Mozilla/5.0 (iPad)") == "tablet"
    assert classify_device(None) == "desktop"
    assert referrer_host("https://t.co/abc") == "t.co"
    assert referrer_host(None) == "direct"
