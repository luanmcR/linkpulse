import secrets
import string

ALPHABET = string.ascii_letters + string.digits  # base62
RESERVED = {"api", "docs", "redoc", "openapi.json", "health"}


def generate_slug(length: int = 7) -> str:
    """Random base62 slug. 62^7 ~ 3.5 trillion combinations; collisions are retried."""
    return "".join(secrets.choice(ALPHABET) for _ in range(length))
