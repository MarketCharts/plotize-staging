"""Polymarket URL parsing helpers."""

from urllib.parse import ParseResult, urlparse

ALLOWED_HOSTS = {"polymarket.com", "www.polymarket.com"}
SUPPORTED_PATH_TYPES = {"event", "market"}


class InvalidPolymarketUrl(ValueError):
    """Raised when a URL is not a supported Polymarket event or market URL."""


def extract_polymarket_slug(url: str) -> str:
    """Extract the slug from a supported Polymarket event or market URL."""
    parsed_url = urlparse(url)

    _validate_url(parsed_url)
    _validate_host(parsed_url.hostname)
    path_parts = _path_parts(parsed_url.path)
    _validate_path_parts(path_parts)

    return path_parts[1]


def _validate_url(parsed_url: ParseResult) -> None:
    if parsed_url.scheme != "https":
        raise InvalidPolymarketUrl("URL must use HTTPS")
    if parsed_url.username is not None or parsed_url.password is not None:
        raise InvalidPolymarketUrl("URL must not contain credentials")
    try:
        port = parsed_url.port
    except ValueError as error:
        raise InvalidPolymarketUrl("URL has an invalid port") from error
    if port is not None:
        raise InvalidPolymarketUrl("URL must not specify a port")


def _validate_host(hostname: str | None) -> None:
    if hostname not in ALLOWED_HOSTS:
        raise InvalidPolymarketUrl("URL must be on polymarket.com")


def _path_parts(path: str) -> list[str]:
    return [part for part in path.split("/") if part]


def _validate_path_parts(path_parts: list[str]) -> None:
    if len(path_parts) != 2:
        raise InvalidPolymarketUrl("URL must include an event or market slug")

    path_type, slug = path_parts
    if path_type not in SUPPORTED_PATH_TYPES:
        raise InvalidPolymarketUrl("URL must be an event or market URL")

    if not slug:
        raise InvalidPolymarketUrl("URL must include a slug")
