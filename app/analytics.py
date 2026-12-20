from urllib.parse import urlparse


def classify_device(user_agent: str | None) -> str:
    ua = (user_agent or "").lower()
    if any(w in ua for w in ("bot", "crawler", "spider", "preview")):
        return "bot"
    if "ipad" in ua or "tablet" in ua:
        return "tablet"
    if any(w in ua for w in ("mobile", "iphone", "android")):
        return "mobile"
    return "desktop"


def referrer_host(referrer: str | None) -> str:
    if not referrer:
        return "direct"
    return urlparse(referrer).netloc or "direct"
