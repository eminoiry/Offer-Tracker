"""URL resolution: follow redirects, clean affiliate params, detect links."""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

import httpx

from core.monitor import LogLevel, event_bus

# Domains that use short URLs requiring redirect following
SHORT_URL_DOMAINS = {
    "br.shp.ee",
    "s.shopee.com.br",
    "shope.ee",
    "meli.la",
    "share.google",
    "goo.gl",
    "bit.ly",
}

# Known affiliate parameters to strip
AFFILIATE_PARAMS = {
    "matt_tool",
    "matt_word",
    "matt_source",
    "matt_campaign",
    "matt_medium",
    "ua",
    "af_id",
    "click_id",
    "sub_id",
    "aff-id",
    "pid",
    "c",
}

# Domains that are already affiliate links
AFFILIATE_DOMAINS = {"meli.la", "s.shopee.com.br"}

# Regex for various Shopee URL patterns
SHOPEE_ITEM_ID_PATTERNS = [
    re.compile(r"[-/]i\.(\d+)\.(\d+)"),          # -i.12345.67890 or /i.12345.67890
    re.compile(r"itemid=(\d+)", re.I),           # ?itemid=12345
    re.compile(r"/(\d{5,})/(\d{5,})(?:[?#]|$)"), # /1314243679/22998678999 (shop/item)
]

# Regex for ML product IDs
ML_ITEM_ID_PATTERNS = [
    re.compile(r"(MLB-?\d+)", re.I),     # MLB-123456 or MLB123456
    re.compile(r"/p/(MLB\d+)", re.I),    # /p/MLB123456
]


async def resolve_redirect(url: str, *, max_redirects: int = 10) -> str:
    """Follow HTTP redirects to get the final URL.

    Used for short URLs like br.shp.ee, s.shopee.com.br, meli.la, share.google.
    Returns the original URL if redirect following fails.
    """
    parsed = urlparse(url)
    if parsed.netloc.lower().removeprefix("www.") not in SHORT_URL_DOMAINS:
        return url

    event_bus.log(f"Following redirects for: {url}", source="url_resolver")

    try:
        async with httpx.AsyncClient(
            timeout=20,
            follow_redirects=True,
            max_redirects=max_redirects,
            headers={"User-Agent": "Mozilla/5.0"},
        ) as client:
            # Use GET instead of HEAD — some services don't respond to HEAD
            response = await client.get(url, follow_redirects=True)
            final_url = str(response.url)
            if final_url != url:
                event_bus.log(
                    f"Redirect resolved: {url} → {final_url}",
                    source="url_resolver",
                )
            else:
                event_bus.log(
                    f"No redirect for: {url}",
                    source="url_resolver",
                )
            return final_url
    except Exception as exc:
        event_bus.log(
            f"Redirect failed for {url}: {exc}",
            level=LogLevel.WARNING,
            source="url_resolver",
        )
        return url


def clean_affiliate_params(url: str) -> str:
    """Remove known affiliate tracking parameters from URL."""
    parsed = urlparse(url)
    params = parse_qs(parsed.query, keep_blank_values=True)
    # ML às vezes redireciona para /gz/account-verification?go=<produto>: o alvo real é o `go`.
    if parsed.path.startswith("/gz/account-verification") and params.get("go"):
        return clean_affiliate_params(params["go"][0])
    cleaned = {k: v for k, v in params.items() if k.lower() not in AFFILIATE_PARAMS}
    if cleaned == params:
        return url
    new_query = urlencode(cleaned, doseq=True)
    return urlunparse(parsed._replace(query=new_query))


def is_affiliate_link(url: str) -> bool:
    """Check if a URL is already an affiliate link."""
    parsed = urlparse(url)
    host = parsed.netloc.lower().removeprefix("www.")

    # meli.la is always an affiliate link
    if host == "meli.la":
        return True

    # s.shopee.com.br short URLs are affiliate links
    if host == "s.shopee.com.br":
        return True

    # Check for affiliate params
    params = parse_qs(parsed.query, keep_blank_values=True)
    if any(k.lower() in AFFILIATE_PARAMS for k in params):
        return True

    return False


def is_google_share(url: str) -> bool:
    """Check if a URL is a Google share link."""
    return "share.google" in urlparse(url).netloc.lower()


def extract_shopee_item_id(url: str) -> str | None:
    """Extract item ID from various Shopee URL formats.

    Supported formats:
    - https://shopee.com.br/Product-Name-i.377241105.22599038006
    - https://shopee.com.br/product?itemid=99999
    - https://shopee.com.br/opaanlp/1314243679/22998678999
    """
    for pattern in SHOPEE_ITEM_ID_PATTERNS:
        match = pattern.search(url)
        if match:
            if match.lastindex == 2:
                return match.group(2)
            return match.group(1)
    return None


def extract_ml_item_id(url: str) -> str | None:
    """Extract item ID from various ML URL formats."""
    for pattern in ML_ITEM_ID_PATTERNS:
        match = pattern.search(url)
        if match:
            return match.group(1)
    return None
