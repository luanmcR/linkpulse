# LinkPulse

[![CI](https://github.com/luanmcR/linkpulse/actions/workflows/ci.yml/badge.svg)](https://github.com/YOUR_USER/linkpulse/actions)

A URL shortener with click analytics, built with **FastAPI** and **SQLite**.
Create short links (random or custom slugs, optional expiry), redirect, and see
clicks per day, top referrers and device breakdown.

**Live demo:** https://linkpulse-ygwj.onrender.com · **API docs:** https://linkpulse-ygwj.onrender.com/docs

## Quick start

```bash
docker compose up --build        # API on http://localhost:8000
```

Or without Docker:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:create_app --factory --reload
pytest --cov=app
```

## API

```bash
# create (slug and expires_at are optional)
curl -X POST localhost:8000/api/links -H 'content-type: application/json' \
  -d '{"url": "https://example.com/a/very/long/url", "slug": "demo", "expires_at": "2030-01-01T00:00:00Z"}'

# follow it (302) -- every hit is recorded
curl -i localhost:8000/demo

# analytics for the last 7 days (1-90)
curl "localhost:8000/api/links/demo/stats?days=7"
```

| Method | Path | Description |
|---|---|---|
| POST | `/api/links` | Create a link. `201`, `409` slug taken, `422` invalid input, `429` rate limited |
| GET | `/{slug}` | Redirect and record the click. `404` unknown, `410` expired |
| GET | `/api/links/{slug}/stats` | Totals, clicks per day (zero-filled), top referrers, devices |
| GET | `/health` | Liveness probe |

## Design decisions and trade-offs

- **302, not 301.** A 301 is cached by browsers, so repeat visits would never hit the server and
  clicks would be undercounted. Cost: slightly more load per click.
- **Random base62 slugs (7 chars, `secrets`).** Unguessable, no counter to coordinate across
  instances. Collisions are handled by the `UNIQUE` constraint plus a bounded retry, instead of a
  racy "check then insert".
- **Input validation at the edge.** Only absolute `http(s)` URLs (blocks `javascript:` and friends),
  slug allowlist, reserved words (`api`, `docs`...), expiry must be in the future.
- **Token-bucket rate limiting on link creation**, per client IP, with an injectable clock so it is
  unit-tested without `sleep`.
- **SQLite in WAL mode.** Zero-ops and plenty for a single node; readers don't block click writes.
  Composite index on `clicks(link_id, clicked_at)` serves the stats queries.
- **App factory (`create_app`)** so tests build isolated apps with their own temp database.

## Known limitations (and what I'd do next)

- **No authentication**: anyone can create links and read stats. Next: API keys or OAuth and
  per-user ownership.
- **Rate limiter is in-memory**: per process, and buckets are never evicted. With several instances
  it should move to Redis (e.g. `INCR` + `EXPIRE`), and sit behind a proxy that sets `X-Forwarded-For`.
- **Click writes are synchronous** in the redirect path. At high volume, push events to a queue and
  batch-insert, or move to Postgres/ClickHouse for analytics.
- **Device detection is a simple User-Agent heuristic**; a parsing library would be more accurate.
- No link deletion/edit endpoints yet.

## Project layout

```
app/
  main.py        app factory, wiring
  routes.py      endpoints
  schemas.py     request/response models and validation
  db.py          SQLite schema and connections
  ratelimit.py   token bucket
  analytics.py   device / referrer helpers
tests/           20 tests, ~97% coverage
```

## License

MIT
