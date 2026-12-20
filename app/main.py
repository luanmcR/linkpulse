from fastapi import FastAPI
from fastapi.responses import RedirectResponse

from app.config import Settings
from app.db import init_db
from app.ratelimit import TokenBucketLimiter
from app.routes import api, redirects


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    init_db(settings.db_path)

    app = FastAPI(
        title="LinkPulse",
        version="1.0.0",
        description="URL shortener with click analytics.",
    )
    app.state.settings = settings
    app.state.limiter = TokenBucketLimiter(settings.rate_limit_per_minute)

    @app.get("/", include_in_schema=False)
    def root() -> RedirectResponse:
        return RedirectResponse("/docs")

    @app.get("/health", tags=["meta"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(api)
    app.include_router(redirects)  # catch-all /{slug}: must be registered last
    return app