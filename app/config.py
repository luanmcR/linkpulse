import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    db_path: str = "shortener.db"
    base_url: str = "http://localhost:8000"
    rate_limit_per_minute: int = 30

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            db_path=os.getenv("DATABASE_PATH", cls.db_path),
            base_url=os.getenv("BASE_URL", cls.base_url),
            rate_limit_per_minute=int(os.getenv("RATE_LIMIT_PER_MINUTE", cls.rate_limit_per_minute)),
        )
