"""Stripe transport, verified customer routing, and fenced billing reconciliation."""

import json
import logging
import os
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import psycopg
import stripe
from fastapi import APIRouter, Depends, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from .auth import PrincipalDependency
from .errors import DataReelApiError, ProblemResponse
from .persistence import ProjectRepositoryError
from .postgres import PostgresProjectRepository

API_VERSION = "2026-09-30.endive"
EVENTS = frozenset(
    {
        "checkout.session.completed",
        "checkout.session.async_payment_succeeded",
        "checkout.session.async_payment_failed",
        "customer.subscription.created",
        "customer.subscription.updated",
        "customer.subscription.deleted",
        "customer.subscription.paused",
        "customer.subscription.resumed",
        "invoice.paid",
        "invoice.payment_failed",
    }
)
STATUSES = frozenset(
    {
        "active",
        "past_due",
        "trialing",
        "unpaid",
        "incomplete",
        "incomplete_expired",
        "canceled",
        "paused",
    }
)
TERMINAL = frozenset({"canceled", "incomplete_expired"})
MAX_WEBHOOK = 256 * 1024
LOGGER = logging.getLogger("datareel.billing")
webhook_router = APIRouter(tags=["billing"])
account_router = APIRouter(prefix="/v1/billing", tags=["billing"])


def get_billing_repository(
    request: Request,
    principal: PrincipalDependency,
) -> PostgresProjectRepository | None:
    store = request.app.state.postgres_store
    if not request.app.state.billing_config.enabled or store is None:
        return None
    return store.for_principal(principal)


Repository = Annotated[
    PostgresProjectRepository | None, Depends(get_billing_repository)
]


@dataclass(frozen=True)
class BillingConfig:
    enabled: bool = False
    mode: str = "test"
    api_key: str = field(default="", repr=False)
    webhook_secret: str = field(default="", repr=False)
    price: str = ""
    portal_config: str = ""
    origin: str = ""
    monthly_cents: int = 1900

    @classmethod
    def from_env(cls):
        switch = os.environ.get("PLOTIZE_BILLING_ENABLED", "false").lower()
        if switch not in {"true", "false"}:
            raise ValueError("Invalid PLOTIZE_BILLING_ENABLED")
        if switch == "false":
            return cls()
        try:
            cents = int(os.environ.get("PLOTIZE_STRIPE_PRO_MONTHLY_CENTS", "1900"))
        except ValueError:
            raise ValueError("Invalid billing price configuration") from None
        return cls(
            enabled=True,
            mode=os.environ.get("PLOTIZE_BILLING_MODE", "test"),
            api_key=os.environ.get("PLOTIZE_STRIPE_SECRET_KEY", ""),
            webhook_secret=os.environ.get("PLOTIZE_STRIPE_WEBHOOK_SECRET", ""),
            price=os.environ.get("PLOTIZE_STRIPE_PRO_PRICE_ID", ""),
            portal_config=os.environ.get("PLOTIZE_STRIPE_PORTAL_CONFIG_ID", ""),
            origin=os.environ.get("PLOTIZE_BILLING_RETURN_ORIGIN", ""),
            monthly_cents=cents,
        )

    def validate(self, runtime: str, environment: str, *, worker: bool = False):
        if not self.enabled:
            return
        try:
            origin = urlsplit(self.origin)
            # Accessing port validates it even though we keep the original origin.
            valid_port = origin.port is None or origin.port > 0
            good_origin = (
                valid_port
                and origin.hostname
                and not origin.username
                and not origin.password
                and not origin.path
                and not origin.query
                and not origin.fragment
                and chr(92) not in self.origin
                and not any(ch.isspace() for ch in self.origin)
                and (
                    origin.scheme == "https"
                    or (
                        self.mode == "test"
                        and environment != "staging"
                        and origin.scheme == "http"
                        and origin.hostname in {"localhost", "127.0.0.1"}
                    )
                )
            )
        except ValueError:
            good_origin = False
        if not (
            runtime == "hosted"
            and self.mode in {"test", "live"}
            and (worker or good_origin)
            and (self.mode == "live") == (environment == "production")
            and re.fullmatch(rf"(sk|rk)_{self.mode}_[A-Za-z0-9]+", self.api_key)
            and (worker or re.fullmatch(r"whsec_[A-Za-z0-9]+", self.webhook_secret))
            and re.fullmatch(r"price_[A-Za-z0-9]+", self.price)
            and (worker or re.fullmatch(r"bpc_[A-Za-z0-9]+", self.portal_config))
            and 0 < self.monthly_cents <= 100000
        ):
            raise ValueError("Invalid server billing configuration")


def unavailable():
    return DataReelApiError(
        status=503,
        code="billing_unavailable",
        title="Billing unavailable",
        detail="Billing is temporarily unavailable. Please try again later.",
    )


def pending():
    return DataReelApiError(
        status=409,
        code="billing_pending",
        title="Checkout pending",
        detail="A checkout is already being processed. Wait a moment and try again.",
    )


def stripe_client(config):
    # The pinned SDK also has a direct stderr logger, independent of logging.
    from stripe import _util

    _util.STRIPE_LOG = None
    stripe.log = None
    logging.getLogger("stripe").disabled = True
    return stripe.StripeClient(
        config.api_key,
        stripe_version=API_VERSION,
        max_network_retries=0,
        http_client=stripe.RequestsClient(timeout=(3, 10)),
    ).v1


def database_mode(store):
    try:
        with store.pool.connection() as connection:
            return connection.execute(
                "SELECT plotize.billing_mode() AS mode"
            ).fetchone()["mode"]
    except (psycopg.Error, ProjectRepositoryError):
        raise ValueError("Billing database is unavailable or not migrated") from None


def same_mode(item, config):
    return item.get("livemode") is (config.mode == "live")


def stripe_fields(item):
    return item.to_dict() if isinstance(item, stripe.StripeObject) else item


def price_matches(price, config):
    recurring = price.get("recurring") or {}
    return (
        price.get("id") == config.price
        and price.get("currency") == "eur"
        and price.get("unit_amount") == config.monthly_cents
        and recurring.get("interval") == "month"
        and recurring.get("interval_count") == 1
        and recurring.get("usage_type") == "licensed"
    )


def stripe_subscriptions(stripe_api, customer, config):
    """Bound pagination; never grant from a truncated or foreign list."""
    options = {"customer": customer, "status": "all", "limit": 100}
    subscriptions = []
    for _ in range(5):
        page = stripe_api.subscriptions.list(options)
        rows = [stripe_fields(row) for row in page.data]
        if any(
            row.get("customer") != customer or not same_mode(row, config)
            for row in rows
        ):
            raise ValueError("Unexpected Stripe subscription identity")
        subscriptions.extend(rows)
        if not page.has_more:
            return subscriptions
        if not rows or not rows[-1].get("id"):
            break
        options["starting_after"] = rows[-1]["id"]
    raise ValueError("Subscription list exceeds safe reconciliation bound")


def projection(subscriptions, config):
    """Select one verified subscription or fail closed for ambiguous ownership/state."""
    subscriptions = [stripe_fields(sub) for sub in subscriptions]
    current = [sub for sub in subscriptions if sub.get("status") not in TERMINAL]
    result = dict(
        subscription_id=None,
        status="none",
        eligible=False,
        period_start=None,
        period_end=None,
        cancel_at_end=False,
    )
    if len(current) > 1:
        return {**result, "status": "unexpected"}
    sub = (
        current[0]
        if current
        else max(subscriptions, key=lambda row: row.get("created") or 0, default=None)
    )
    if sub is None:
        return result
    status = sub.get("status")
    if status not in STATUSES:
        return {**result, "status": "unexpected"}
    result.update(subscription_id=sub["id"], status=status)
    items = sub.get("items") or {}
    rows = items.get("data") or []
    if len(rows) != 1 or items.get("has_more"):
        return {**result, "status": "unexpected"}
    row = rows[0]
    if (
        not price_matches(row.get("price") or {}, config)
        or row.get("quantity") != 1
        or sub.get("collection_method") != "charge_automatically"
    ):
        return {**result, "status": "unexpected"}
    try:
        start = datetime.fromtimestamp(row["current_period_start"], UTC)
        end = datetime.fromtimestamp(row["current_period_end"], UTC)
        cancel_at = sub.get("cancel_at")
        if cancel_at:
            end = min(end, datetime.fromtimestamp(cancel_at, UTC))
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        return {**result, "status": "unexpected"}
    paused = status == "active" and bool(sub.get("pause_collection"))
    result.update(
        period_start=start.isoformat(),
        period_end=end.isoformat(),
        status="paused" if paused else status,
        eligible=status == "active" and start < end and not paused,
        cancel_at_end=bool(sub.get("cancel_at_period_end") or cancel_at),
    )
    return result


class BillingStatus(BaseModel):
    enabled: bool
    mapped: bool = False
    status: str = "none"
    period_end: datetime | None = None
    cancel_at_end: bool = False
    stale: bool = False
    monthly_cents: int | None = None


class BillingRedirect(BaseModel):
    url: str
    destination: Literal["checkout", "portal"]


def log_billing_failure(stage, category, error=None):
    fields = {"billing_stage": stage, "billing_category": category}
    if isinstance(error, stripe.StripeError):
        code = error.code
        if (
            isinstance(code, str)
            and re.fullmatch(r"[a-z][a-z0-9_]{0,63}", code)
            and not code.startswith(
                (
                    "sk_",
                    "rk_",
                    "whsec_",
                    "cus_",
                    "cs_",
                    "req_",
                    "acct_",
                    "sub_",
                    "price_",
                    "pk_",
                )
            )
        ):
            fields["stripe_error_code"] = code
        if type(error.http_status) is int:
            fields["stripe_http_status"] = error.http_status
        if getattr(error, "param", None) in (
            "payment_method_types",
            "allowed_payment_method_types",
            "expires_at",
            "customer",
            "price",
            "success_url",
            "cancel_url",
            "configuration",
        ):
            fields["stripe_parameter"] = error.param
    LOGGER.warning("billing_operation_failed", extra=fields)


def log_provider_failure(stage, error):
    categories = (
        (stripe.AuthenticationError, "authentication"),
        (stripe.PermissionError, "permission"),
        (stripe.IdempotencyError, "idempotency"),
        (stripe.RateLimitError, "rate_limit"),
        (stripe.APIConnectionError, "connection"),
        (stripe.InvalidRequestError, "invalid_request"),
        (stripe.StripeError, "stripe_api"),
    )
    category = next(
        (name for kind, name in categories if isinstance(error, kind)),
        "unexpected_response",
    )
    log_billing_failure(stage, category, error)


def checkout_state(repository, statement, params=(), *, stage):
    try:
        with repository._transaction() as connection:
            return connection.execute(statement, params).fetchone()["value"]
    except ProjectRepositoryError:
        log_billing_failure(stage, "database")
        raise unavailable() from None


def billing_access(request, repository):
    config = request.app.state.billing_config
    if not config.enabled or not isinstance(repository, PostgresProjectRepository):
        log_billing_failure("billing_access", "disabled_or_storage_unavailable")
        raise unavailable()
    mode = checkout_state(
        repository,
        "SELECT plotize.billing_mode() AS value",
        stage="billing_authority",
    )
    if mode != config.mode:
        log_billing_failure("billing_authority", "environment_mismatch")
        raise unavailable()
    return config, request.app.state.stripe_api


def redirect(url, destination):
    try:
        target = urlsplit(url)
        host = (
            "checkout.stripe.com" if destination == "checkout" else "billing.stripe.com"
        )
        if (
            target.scheme == "https"
            and target.netloc == host
            and target.path.startswith("/")
            and chr(92) not in url
        ):
            return BillingRedirect(url=url, destination=destination)
    except (TypeError, ValueError):
        pass
    log_billing_failure(f"{destination}_redirect", "unexpected_response")
    raise unavailable()


def portal(stripe_api, customer, config):
    session = stripe_api.billing_portal.sessions.create(
        {
            "customer": customer,
            "return_url": f"{config.origin}/account?billing=portal",
            "configuration": config.portal_config,
        }
    )
    return redirect(session.url, "portal")


@account_router.get("", response_model=BillingStatus)
def billing_status(request: Request, repository: Repository):
    if not request.app.state.billing_config.enabled:
        return BillingStatus(enabled=False)
    config, _ = billing_access(request, repository)
    data = checkout_state(
        repository,
        "SELECT plotize.billing_account() AS value",
        stage="billing_account",
    )
    return BillingStatus(enabled=True, monthly_cents=config.monthly_cents, **data)


@account_router.post(
    "/portal",
    response_model=BillingRedirect,
    responses={404: {"model": ProblemResponse}, 503: {"model": ProblemResponse}},
)
def billing_portal(request: Request, repository: Repository):
    config, stripe_api = billing_access(request, repository)
    customer = checkout_state(
        repository,
        "SELECT plotize.billing_customer() AS value",
        stage="customer_lookup",
    )
    if not customer:
        raise DataReelApiError(
            status=404,
            code="billing_customer_missing",
            title="No billing account",
            detail="Start Checkout before opening your billing account.",
        )
    try:
        return portal(stripe_api, customer, config)
    except (
        stripe.StripeError,
        ValueError,
        KeyError,
        AttributeError,
        TypeError,
    ) as error:
        log_provider_failure("portal_create", error)
        raise unavailable() from None


@account_router.post(
    "/checkout",
    response_model=BillingRedirect,
    responses={
        403: {"model": ProblemResponse},
        409: {"model": ProblemResponse},
        503: {"model": ProblemResponse},
    },
)
def checkout(request: Request, repository: Repository):
    config, stripe_api = billing_access(request, repository)
    lease = uuid4()
    state = checkout_state(
        repository,
        "SELECT plotize.billing_begin_checkout(%s,%s) AS value",
        (config.mode, lease),
        stage="checkout_reserve",
    )
    if not state:
        raise pending()

    def save(customer, session=None):
        if not checkout_state(
            repository,
            "SELECT plotize.billing_save_checkout(%s,%s,%s,%s) AS value",
            (config.mode, lease, customer, session),
            stage="checkout_persist" if session else "customer_persist",
        ):
            raise pending()

    stage = "customer_create"
    try:
        customer = state["customer_id"]
        if not customer:
            if (
                datetime.now(UTC).timestamp()
                - datetime.fromisoformat(state["created_at"]).timestamp()
                >= 23 * 3600
            ):
                log_billing_failure(stage, "customer_retry_window_expired")
                raise unavailable()
            created = stripe_fields(
                stripe_api.customers.create(
                    {"metadata": {"plotize_owner": repository.owner_id}},
                    {"idempotency_key": f"plotize-customer-{state['customer_key']}"},
                )
            )
            if not same_mode(created, config):
                log_billing_failure(stage, "environment_mismatch")
                raise unavailable()
            customer = created["id"]
            save(customer)
        stage = "subscription_lookup"
        subs = stripe_subscriptions(stripe_api, customer, config)
        if any(sub.get("status") not in TERMINAL for sub in subs):
            stage = "portal_create"
            return portal(stripe_api, customer, config)
        if state["checkout_session"]:
            stage = "checkout_retrieve"
            existing = stripe_fields(
                stripe_api.checkout.sessions.retrieve(state["checkout_session"])
            )
            if existing.get("customer") != customer or not same_mode(existing, config):
                log_billing_failure(stage, "session_identity_mismatch")
                raise unavailable()
            if existing.get("status") == "open":
                return redirect(existing.get("url"), "checkout")
            # Even if a subscription hasn't become visible, never open a second session.
            raise pending()
        expires = int(datetime.fromisoformat(state["checkout_end"]).timestamp())
        if expires - time.time() < 1801:
            raise pending()
        stage = "price_lookup"
        price = stripe_fields(stripe_api.prices.retrieve(config.price))
        if not (
            same_mode(price, config)
            and price.get("active")
            and price_matches(price, config)
        ):
            log_billing_failure(stage, "price_not_eligible")
            raise unavailable()
        stage = "checkout_create"
        session = stripe_fields(
            stripe_api.checkout.sessions.create(
                {
                    "mode": "subscription",
                    "customer": customer,
                    "line_items": [{"price": config.price, "quantity": 1}],
                    "allowed_payment_method_types": ["card"],
                    "adaptive_pricing": {"enabled": False},
                    "success_url": f"{config.origin}/account?billing=success",
                    "cancel_url": f"{config.origin}/account?billing=cancelled",
                    "client_reference_id": repository.owner_id,
                    "expires_at": expires,
                },
                {"idempotency_key": f"plotize-checkout-{state['checkout_key']}"},
            )
        )
        if (
            not same_mode(session, config)
            or session.get("customer") != customer
            or session.get("status") != "open"
        ):
            raise pending()
        save(customer, session["id"])
        return redirect(session.get("url"), "checkout")
    except (
        stripe.StripeError,
        ValueError,
        KeyError,
        AttributeError,
        TypeError,
    ) as error:
        log_provider_failure(stage, error)
        raise unavailable() from None
    finally:
        try:
            checkout_state(
                repository,
                "SELECT plotize.billing_end_checkout(%s,%s) AS value",
                (config.mode, lease),
                stage="checkout_release",
            )
        except DataReelApiError:
            # Preserve the original outcome; the fenced lease has its own deadline.
            pass


def invalid_webhook():
    return DataReelApiError(
        status=400,
        code="invalid_webhook",
        title="Invalid billing event",
        detail="The billing event could not be verified.",
    )


def verify_webhook(payload, signature, config):
    try:
        timestamps = [
            part[2:] for part in signature.split(",") if part.startswith("t=")
        ]
        if (
            len(signature) > 4096
            or len(timestamps) != 1
            or abs(time.time() - int(timestamps[0])) > 300
        ):
            raise ValueError("Outside timestamp tolerance")
        stripe.Webhook.construct_event(
            payload, signature, config.webhook_secret, tolerance=300
        )
        event = json.loads(payload)
        if (
            event.get("object") != "event"
            or event.get("account")
            or not same_mode(event, config)
        ):
            raise ValueError("Invalid event environment")
        if event["type"] not in EVENTS:
            return None
        return event["id"], event["type"], event["data"]["object"]["customer"]
    except (
        stripe.SignatureVerificationError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
    ):
        raise invalid_webhook() from None


@webhook_router.post(
    "/v1/webhooks/stripe",
    status_code=204,
    responses={
        400: {"model": ProblemResponse},
        413: {"model": ProblemResponse},
        503: {"model": ProblemResponse},
    },
)
async def stripe_webhook(request: Request):
    config = request.app.state.billing_config
    if not config.enabled:
        raise unavailable()
    headers = request.headers.getlist("stripe-signature")
    if len(headers) != 1 or len(headers[0]) > 4096:
        raise invalid_webhook()
    data = bytearray()
    async for chunk in request.stream():
        if len(chunk) + len(data) > MAX_WEBHOOK:
            raise DataReelApiError(
                status=413,
                code="webhook_too_large",
                title="Event too large",
                detail="The billing event exceeds the size limit.",
            )
        data.extend(chunk)
    event = verify_webhook(bytes(data), headers[0], config)
    if event is None:
        return
    if not (
        isinstance(event[0], str)
        and re.fullmatch(r"evt_[A-Za-z0-9]{1,120}", event[0])
        and isinstance(event[2], str)
        and re.fullmatch(r"cus_[A-Za-z0-9]{1,100}", event[2])
    ):
        raise invalid_webhook()

    def persist():
        with request.app.state.postgres_store.pool.connection() as connection:
            connection.execute(
                "SELECT plotize.billing_receive(%s,%s,%s,%s)", (config.mode, *event)
            )

    try:
        await run_in_threadpool(persist)
    except psycopg.Error:
        raise unavailable() from None


class BillingWorker:
    """Processes only fenced billing claims; no project or artifact capabilities."""

    def __init__(self, dsn, config, stripe_api):
        self.dsn, self.config, self.api = dsn, config, stripe_api
        with self.connect() as connection:
            role, mode, elevated = connection.execute(
                """SELECT current_user,plotize.billing_mode(),
                rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole
                OR rolreplication
                OR EXISTS(SELECT FROM pg_auth_members WHERE member=r.oid)
                FROM pg_roles r WHERE rolname=current_user"""
            ).fetchone()
            if role != "plotize_billing" or mode != config.mode or elevated:
                raise ValueError("Billing worker credential or mode mismatch")

    def connect(self):
        return psycopg.connect(self.dsn, connect_timeout=10, prepare_threshold=None)

    def run_one(self, owner=None):
        fence = uuid4()
        with self.connect() as connection:
            claim = connection.execute(
                "SELECT plotize.billing_claim(%s,%s,%s)",
                (self.config.mode, fence, owner),
            ).fetchone()[0]
        if claim is None:
            return None
        result = None
        try:
            subscriptions = stripe_subscriptions(
                self.api, claim["customer_id"], self.config
            )
            result = projection(subscriptions, self.config)
        except (stripe.StripeError, ValueError, KeyError, AttributeError, TypeError):
            # Persist a fixed diagnostic. No provider exceptions or payloads are logged.
            pass
        with self.connect() as connection:
            finished = connection.execute(
                "SELECT plotize.billing_finish(%s,%s,%s,%s)",
                (
                    self.config.mode,
                    UUID(claim["owner_id"]),
                    fence,
                    Jsonb(result) if result is not None else None,
                ),
            ).fetchone()[0]
        return bool(finished and result is not None)
