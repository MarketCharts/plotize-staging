"""Polymarket connector boundary."""

import json
import logging
import math
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from datareel.models import EventInfo, MarketInfo, OutcomeInfo, PricePoint, PriceSeries

DEFAULT_BASE_URL = "https://gamma-api.polymarket.com"
DEFAULT_PRICE_HISTORY_BASE_URL = "https://clob.polymarket.com"
DEFAULT_TIMEOUT_SECONDS = 10.0
# CLOB rejects sufficiently long absolute requests. Keep every request below
# that observed limit while preserving the caller's exact full time range.
MAX_BOUNDED_HISTORY_SPAN = timedelta(days=14)
MAX_POLYMARKET_MARKETS = 10

logger = logging.getLogger("datareel")


class PolymarketApiError(Exception):
    """Raised when the Polymarket API request fails."""


class PolymarketNotFoundError(PolymarketApiError):
    """Raised when Polymarket cannot find a market for the requested slug."""


class InvalidPolymarketResponseError(PolymarketApiError):
    """Raised when Polymarket returns an unsupported response shape."""


class PolymarketClient:
    """Client for resolving Polymarket metadata into internal models."""

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        price_history_base_url: str = DEFAULT_PRICE_HISTORY_BASE_URL,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url
        self._price_history_base_url = price_history_base_url
        self._timeout = timeout
        self._transport = transport

    async def resolve_market(self, slug: str) -> MarketInfo:
        """Resolve a Polymarket slug into internal market metadata."""
        for path in (f"/events/slug/{slug}", f"/markets/slug/{slug}"):
            response = await self._get(path)
            if response.status_code == httpx.codes.NOT_FOUND:
                continue
            if response.is_error:
                raise PolymarketApiError(
                    f"Polymarket API returned HTTP {response.status_code}"
                )

            return _market_from_response(response.json(), fallback_slug=slug)

        raise PolymarketNotFoundError(f"Polymarket market not found: {slug}")

    async def resolve_event(self, slug: str) -> EventInfo:
        """Resolve a Polymarket event slug into internal event metadata."""
        response = await self._get(f"/events/slug/{slug}")
        if response.status_code == httpx.codes.NOT_FOUND:
            raise PolymarketNotFoundError(f"Polymarket event not found: {slug}")
        if response.is_error:
            raise PolymarketApiError(
                f"Polymarket API returned HTTP {response.status_code}"
            )

        return _event_from_response(response.json(), fallback_slug=slug)

    async def fetch_price_history(
        self,
        token_id: str,
        start: datetime,
        end: datetime,
        label: str,
    ) -> PriceSeries:
        """Fetch observed prices through bounded absolute CLOB requests.

        Both preview discovery and final import use this path. ``interval`` is
        deliberately absent: CLOB can truncate relative ``interval=max``
        results, while it rejects long absolute requests unless they are split.
        """
        _validate_date_range(start, end)

        # One bounded history fetch can span dozens of chunks. Reuse one HTTP
        # connection pool for those requests instead of reconnecting per chunk.
        async with httpx.AsyncClient(
            base_url=self._price_history_base_url,
            timeout=self._timeout,
            transport=self._transport,
        ) as history_client:
            responses = await self._fetch_bounded_price_history_responses(
                token_id=token_id,
                start=start,
                end=end,
                history_client=history_client,
            )

        points_by_timestamp = {
            point.timestamp: point
            for response in responses
            for point in _price_points_from_response(
                response.json(), allow_empty=True
            )
            if start <= point.timestamp <= end
        }
        points = [
            point
            for _, point in sorted(points_by_timestamp.items())
        ]
        if not points:
            raise InvalidPolymarketResponseError(
                "Polymarket price history has no observed points in the requested range"
            )
        return PriceSeries(
            source="polymarket",
            label=label,
            unit="probability",
            points=points,
        )

    async def _fetch_bounded_price_history_responses(
        self,
        *,
        token_id: str,
        start: datetime,
        end: datetime,
        history_client: httpx.AsyncClient,
    ) -> list[httpx.Response]:
        fidelity = _fidelity_for_span(start, end)
        responses: list[httpx.Response] = []
        chunk_start = start
        while chunk_start < end:
            chunk_end = min(chunk_start + MAX_BOUNDED_HISTORY_SPAN, end)
            responses.append(
                await self._fetch_price_history_response(
                    token_id=token_id,
                    history_client=history_client,
                    params={
                        "market": token_id,
                        "startTs": math.floor(chunk_start.timestamp()),
                        "endTs": math.ceil(chunk_end.timestamp()),
                        "fidelity": fidelity,
                    },
                )
            )
            chunk_start = chunk_end
        return responses

    async def _fetch_price_history_response(
        self,
        *,
        token_id: str,
        history_client: httpx.AsyncClient,
        params: dict[str, str | int],
    ) -> httpx.Response:
        try:
            response = await history_client.get("/prices-history", params=params)
        except httpx.HTTPError as exc:
            raise PolymarketApiError("Polymarket API request failed") from exc
        if response.is_error:
            message = _price_history_error_message(response, token_id)
            logger.warning("%s", message)
            raise PolymarketApiError(message)
        return response

    async def _get(
        self,
        path: str,
        params: dict[str, str | int] | None = None,
    ) -> httpx.Response:
        async with httpx.AsyncClient(
            base_url=self._base_url,
            timeout=self._timeout,
            transport=self._transport,
        ) as client:
            try:
                return await client.get(path, params=params)
            except httpx.HTTPError as exc:
                raise PolymarketApiError("Polymarket API request failed") from exc

def _fidelity_for_span(start: datetime, end: datetime) -> int:
    """Return a bounded sampling resolution in minutes without changing range."""
    span_days = (end - start).total_seconds() / 86_400
    if span_days <= 2:
        return 1
    if span_days <= 14:
        return 5
    if span_days <= 60:
        return 15
    if span_days <= 180:
        return 60
    if span_days <= 730:
        return 4 * 60
    return 24 * 60


def _price_history_error_message(response: httpx.Response, token_id: str) -> str:
    """Return bounded upstream diagnostics suitable for logs and import errors."""
    try:
        payload = response.json()
    except (json.JSONDecodeError, UnicodeDecodeError):
        payload = None

    if isinstance(payload, dict):
        detail = next(
            (
                str(payload[key])
                for key in ("error", "message", "code")
                if payload.get(key) not in (None, "")
            ),
            None,
        )
    else:
        detail = response.text.strip() or None
    if detail is not None:
        detail = detail[:500]

    try:
        url = str(response.request.url)
    except RuntimeError:
        url = "prices-history"
    suffix = f": {detail}" if detail else ""
    return (
        f"Polymarket price-history request failed for token {token_id} "
        f"(HTTP {response.status_code}; {url}){suffix}"
    )


def _validate_date_range(start: datetime, end: datetime) -> None:
    if not _is_timezone_aware(start) or not _is_timezone_aware(end):
        raise ValueError("start and end must be timezone-aware")
    if start >= end:
        raise ValueError("start must be before end")


def _is_timezone_aware(timestamp: datetime) -> bool:
    return timestamp.tzinfo is not None and timestamp.utcoffset() is not None


def _market_from_response(
    data: Any,
    fallback_slug: str,
    fallback_history_start: datetime | None = None,
) -> MarketInfo:
    if not isinstance(data, dict):
        raise InvalidPolymarketResponseError("Polymarket response must be an object")

    market_data = _select_market_data(data)
    title = _read_text(market_data, "title", "question")
    slug = _read_text(market_data, "slug") or fallback_slug
    outcomes = _read_outcomes(market_data)

    if title is None:
        raise InvalidPolymarketResponseError("Polymarket response is missing a title")
    if not outcomes:
        raise InvalidPolymarketResponseError("Polymarket response is missing outcomes")

    return MarketInfo(
        title=title,
        slug=slug,
        outcomes=outcomes,
        history_start=(
            _read_datetime(data, "startDate", "createdAt")
            or fallback_history_start
        ),
    )


def _event_from_response(data: Any, fallback_slug: str) -> EventInfo:
    if not isinstance(data, dict):
        raise InvalidPolymarketResponseError("Polymarket response must be an object")

    title = _read_text(data, "title", "question")
    slug = _read_text(data, "slug") or fallback_slug
    history_start = _read_datetime(data, "startDate", "createdAt")
    markets = _read_markets(data, fallback_history_start=history_start)

    if title is None:
        raise InvalidPolymarketResponseError("Polymarket response is missing a title")
    if not markets:
        raise InvalidPolymarketResponseError("Polymarket response is missing markets")

    return EventInfo(
        title=title,
        slug=slug,
        description=_read_text(data, "description"),
        history_start=history_start,
        markets=markets,
    )


def _read_markets(
    data: dict[str, Any], fallback_history_start: datetime | None = None
) -> list[MarketInfo]:
    raw_markets = data.get("markets")
    if not isinstance(raw_markets, list) or not raw_markets:
        raise InvalidPolymarketResponseError("Polymarket response is missing markets")

    markets: list[MarketInfo] = []
    for raw_market in raw_markets:
        if not isinstance(raw_market, dict):
            raise InvalidPolymarketResponseError("Polymarket market data is malformed")
        markets.append(
            _market_from_response(
                raw_market,
                fallback_slug="",
                fallback_history_start=fallback_history_start,
            )
        )

    return markets


def _select_market_data(data: dict[str, Any]) -> dict[str, Any]:
    markets = data.get("markets")
    if isinstance(markets, list) and markets:
        first_market = markets[0]
        if isinstance(first_market, dict):
            return first_market
        raise InvalidPolymarketResponseError("Polymarket market data is malformed")

    return data


def _read_text(data: dict[str, Any], *keys: str) -> str | None:
    for key in keys:
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return None


def _read_datetime(data: dict[str, Any], *keys: str) -> datetime | None:
    """Read optional Gamma metadata without making malformed metadata fatal."""
    for key in keys:
        value = data.get(key)
        if not isinstance(value, str) or not value.strip():
            continue
        try:
            return _parse_string_timestamp(value)
        except InvalidPolymarketResponseError:
            continue
    return None


def _read_outcomes(data: dict[str, Any]) -> list[OutcomeInfo]:
    raw_outcomes = _parse_json_field(data.get("outcomes"))
    raw_token_ids = _parse_json_field(data.get("clobTokenIds"))
    raw_prices = _parse_json_field(data.get("outcomePrices"))

    if isinstance(raw_outcomes, list) and raw_outcomes:
        if all(isinstance(outcome, dict) for outcome in raw_outcomes):
            return [_outcome_from_mapping(outcome) for outcome in raw_outcomes]
        if isinstance(raw_token_ids, list):
            return _outcomes_from_parallel_lists(
                raw_outcomes, raw_token_ids, raw_prices=raw_prices
            )

    return []


def _parse_json_field(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except json.JSONDecodeError as exc:
        raise InvalidPolymarketResponseError(
            "Polymarket response contains invalid JSON fields"
        ) from exc


def _outcome_from_mapping(data: dict[str, Any]) -> OutcomeInfo:
    label = _read_text(data, "label", "name", "title")
    token_id = _read_text(data, "token_id", "tokenId", "clobTokenId")

    if label is None or token_id is None:
        raise InvalidPolymarketResponseError(
            "Polymarket outcome is missing a label or token ID"
        )

    return OutcomeInfo(
        label=label,
        token_id=token_id,
        current_probability=_optional_probability(
            data.get("price", data.get("probability", data.get("outcomePrice")))
        ),
    )


def _outcomes_from_parallel_lists(
    raw_outcomes: list[Any],
    raw_token_ids: list[Any],
    *,
    raw_prices: Any = None,
) -> list[OutcomeInfo]:
    if len(raw_outcomes) != len(raw_token_ids):
        raise InvalidPolymarketResponseError(
            "Polymarket outcomes and token IDs do not match"
        )

    prices = (
        raw_prices
        if isinstance(raw_prices, list) and len(raw_prices) == len(raw_outcomes)
        else [None] * len(raw_outcomes)
    )
    outcomes: list[OutcomeInfo] = []
    for label, token_id, price in zip(
        raw_outcomes, raw_token_ids, prices, strict=True
    ):
        if not isinstance(label, str) or not label.strip():
            raise InvalidPolymarketResponseError(
                "Polymarket outcome is missing a label"
            )
        if not isinstance(token_id, str) or not token_id.strip():
            raise InvalidPolymarketResponseError(
                "Polymarket outcome is missing a token ID"
            )
        outcomes.append(
            OutcomeInfo(
                label=label,
                token_id=token_id,
                current_probability=_optional_probability(price),
            )
        )

    return outcomes


def top_probability_markets(
    event: EventInfo, *, limit: int = MAX_POLYMARKET_MARKETS
) -> list[MarketInfo]:
    """Return the highest-current-probability markets with stable tie ordering."""
    if limit <= 0:
        raise ValueError("Polymarket market limit must be positive")

    scored = [
        (index, market, _market_ranking_probability(market))
        for index, market in enumerate(event.markets)
    ]
    ranked = sorted(
        scored,
        key=lambda item: (
            item[2] is None,
            -(item[2] or 0.0),
            item[0],
        ),
    )
    return [market for _, market, _ in ranked[:limit]]


def _market_ranking_probability(market: MarketInfo) -> float | None:
    yes = next(
        (outcome for outcome in market.outcomes if outcome.label.casefold() == "yes"),
        None,
    )
    if yes is not None and yes.current_probability is not None:
        return yes.current_probability
    known = [
        outcome.current_probability
        for outcome in market.outcomes
        if outcome.current_probability is not None
    ]
    return max(known) if known else None


def _optional_probability(value: Any) -> float | None:
    """Read optional Gamma ranking metadata without invalidating event metadata."""
    if value is None or isinstance(value, bool):
        return None
    try:
        probability = float(value)
    except (TypeError, ValueError):
        return None
    return (
        probability
        if math.isfinite(probability) and 0.0 <= probability <= 1.0
        else None
    )


def _price_points_from_response(
    data: Any, *, allow_empty: bool = False
) -> list[PricePoint]:
    raw_points = _select_price_history(data)
    if not raw_points and not allow_empty:
        raise InvalidPolymarketResponseError("Polymarket price history is empty")

    return [_price_point_from_mapping(point) for point in raw_points]


def _select_price_history(data: Any) -> list[Any]:
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        raw_history = data.get("history")
        if isinstance(raw_history, list):
            return raw_history
        raise InvalidPolymarketResponseError(
            "Polymarket price history is missing required fields"
        )
    raise InvalidPolymarketResponseError("Polymarket price history is malformed")


def _price_point_from_mapping(data: Any) -> PricePoint:
    if not isinstance(data, dict):
        raise InvalidPolymarketResponseError("Polymarket price point is malformed")

    raw_timestamp = _required_field(data, "t", "timestamp")
    raw_value = _required_field(data, "p", "price", "value")

    return PricePoint(
        timestamp=_parse_timestamp(raw_timestamp),
        value=_parse_probability(raw_value),
    )


def _required_field(data: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in data:
            return data[key]
    raise InvalidPolymarketResponseError(
        "Polymarket price point is missing required fields"
    )


def _parse_timestamp(value: Any) -> datetime:
    if isinstance(value, int | float):
        try:
            return datetime.fromtimestamp(value, tz=UTC)
        except (OverflowError, OSError) as exc:
            raise InvalidPolymarketResponseError(
                "Polymarket price point has a malformed timestamp"
            ) from exc

    if isinstance(value, str):
        return _parse_string_timestamp(value)

    raise InvalidPolymarketResponseError(
        "Polymarket price point has a malformed timestamp"
    )


def _parse_string_timestamp(value: str) -> datetime:
    try:
        numeric_value = float(value)
    except ValueError:
        numeric_value = None

    if numeric_value is not None:
        return _parse_timestamp(numeric_value)

    try:
        timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise InvalidPolymarketResponseError(
            "Polymarket price point has a malformed timestamp"
        ) from exc

    if not _is_timezone_aware(timestamp):
        raise InvalidPolymarketResponseError(
            "Polymarket price point timestamp must include a timezone"
        )

    return timestamp.astimezone(UTC)


def _parse_probability(value: Any) -> float:
    if isinstance(value, bool):
        raise InvalidPolymarketResponseError(
            "Polymarket price point has a malformed price value"
        )

    try:
        probability = float(value)
    except (TypeError, ValueError) as exc:
        raise InvalidPolymarketResponseError(
            "Polymarket price point has a malformed price value"
        ) from exc

    if probability < 0.0 or probability > 1.0:
        raise InvalidPolymarketResponseError(
            "Polymarket price point price must be between 0.0 and 1.0"
        )

    return probability
