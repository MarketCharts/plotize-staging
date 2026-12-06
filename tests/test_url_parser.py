import pytest

from datareel.url_parser import InvalidPolymarketUrl, extract_polymarket_slug


def test_extract_slug_from_event_url() -> None:
    url = "https://polymarket.com/event/will-example-happen"

    assert extract_polymarket_slug(url) == "will-example-happen"


def test_extract_slug_from_market_url() -> None:
    url = "https://polymarket.com/market/will-example-happen"

    assert extract_polymarket_slug(url) == "will-example-happen"


def test_extract_slug_with_trailing_slash() -> None:
    url = "https://polymarket.com/event/will-example-happen/"

    assert extract_polymarket_slug(url) == "will-example-happen"


def test_extract_slug_ignores_query_parameters() -> None:
    url = "https://polymarket.com/event/will-example-happen?utm_source=test"

    assert extract_polymarket_slug(url) == "will-example-happen"


def test_extract_slug_ignores_fragments() -> None:
    url = "https://polymarket.com/event/will-example-happen#chart"

    assert extract_polymarket_slug(url) == "will-example-happen"


def test_extract_slug_from_www_subdomain() -> None:
    url = "https://www.polymarket.com/event/will-example-happen"

    assert extract_polymarket_slug(url) == "will-example-happen"


def test_rejects_invalid_domain() -> None:
    url = "https://example.com/event/will-example-happen"

    with pytest.raises(InvalidPolymarketUrl):
        extract_polymarket_slug(url)


@pytest.mark.parametrize(
    "url",
    [
        "http://polymarket.com/event/will-example-happen",
        "https://user:password@polymarket.com/event/will-example-happen",
        "https://polymarket.com:444/event/will-example-happen",
    ],
)
def test_rejects_urls_that_cannot_be_used_as_safe_polymarket_references(
    url: str,
) -> None:
    with pytest.raises(InvalidPolymarketUrl):
        extract_polymarket_slug(url)


def test_rejects_empty_url() -> None:
    with pytest.raises(InvalidPolymarketUrl):
        extract_polymarket_slug("")


def test_rejects_empty_path() -> None:
    url = "https://polymarket.com"

    with pytest.raises(InvalidPolymarketUrl):
        extract_polymarket_slug(url)


def test_rejects_missing_slug() -> None:
    url = "https://polymarket.com/event/"

    with pytest.raises(InvalidPolymarketUrl):
        extract_polymarket_slug(url)


def test_rejects_unsupported_polymarket_path_structure() -> None:
    url = "https://polymarket.com/profile/will-example-happen"

    with pytest.raises(InvalidPolymarketUrl):
        extract_polymarket_slug(url)
