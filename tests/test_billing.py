"""Real Stripe signature verification and disposable PostgreSQL billing flows."""

import hashlib
import hmac
import json
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from threading import Event
from types import SimpleNamespace
from uuid import UUID, uuid4

import psycopg
import pytest
import stripe
from fastapi.testclient import TestClient
from test_api_postgres import hosted_settings
from test_api_postgres import store as postgres_store
from test_entitlements import admin, plan, usage
from test_private_imports import MemoryObjects
from test_project_highlights import _project

from datareel.api.app import create_app
from datareel.api.auth import Principal, get_principal
from datareel.api.billing import BillingConfig, BillingWorker, projection
from datareel.api.config import load_api_settings
from datareel.api.hosted_jobs import WorkerQueue
from datareel.api.hosted_worker import HostedWorker
from datareel.project_workflow import set_project_design

store = postgres_store
CONFIG = BillingConfig(
    enabled=True,
    api_key="sk_test_fixture",
    webhook_secret="whsec_fixture",
    price="price_fixture",
    portal_config="bpc_fixture",
    origin="http://localhost:3000",
)
PRICE = {
    "id": CONFIG.price,
    "currency": "eur",
    "unit_amount": 1900,
    "active": True,
    "livemode": False,
    "recurring": {"interval": "month", "interval_count": 1, "usage_type": "licensed"},
}


def obj(data):
    return stripe.StripeObject.construct_from(data, "")


class StripeFixture:
    def __init__(self):
        self.customer_calls = []
        self.checkout_calls = []
        self.portal_calls = []
        self.subs = {}
        self.sessions = {}
        self.offline = False
        self.started = Event()
        self.resume = Event()
        self.resume.set()
        self.api = SimpleNamespace(
            customers=SimpleNamespace(create=self.create_customer),
            checkout=SimpleNamespace(
                sessions=SimpleNamespace(
                    create=self.create_checkout,
                    retrieve=self.sessions.__getitem__,
                )
            ),
            billing_portal=SimpleNamespace(
                sessions=SimpleNamespace(create=self.portal)
            ),
            prices=SimpleNamespace(retrieve=lambda _: obj(PRICE)),
            subscriptions=SimpleNamespace(list=self.list_subscriptions),
        )

    def create_customer(self, params, options):
        self.customer_calls.append((params, options))
        self.started.set()
        assert self.resume.wait(8)
        return obj(
            {
                "id": f"cus_fixture{len(self.customer_calls)}{uuid4().hex}",
                "livemode": False,
            }
        )

    def create_checkout(self, params, options):
        if "payment_method_types" in params:
            raise stripe.InvalidRequestError(
                "Use the allowed payment method filter.",
                "payment_method_types",
                http_status=400,
            )
        self.checkout_calls.append((params, options))
        identifier = f"cs_test_{uuid4().hex}"
        session = obj(
            {
                "id": identifier,
                "url": f"https://checkout.stripe.com/c/pay/{identifier}",
                "customer": params["customer"],
                "livemode": False,
                "status": "open",
            }
        )
        self.sessions[identifier] = session
        return session

    def portal(self, params):
        self.portal_calls.append(params)
        return obj({"url": "https://billing.stripe.com/p/session/fixture"})

    def list_subscriptions(self, params):
        if self.offline:
            raise stripe.APIConnectionError("private provider diagnostic")
        return SimpleNamespace(
            data=self.subs.get(params["customer"], []), has_more=False
        )


@pytest.fixture
def hosted(store):
    with admin() as connection:
        connection.execute("UPDATE plotize.billing_authority SET mode='test'")
    fixture = StripeFixture()
    identity = [Principal(str(uuid4()))]
    app = create_app(
        settings=hosted_settings(),
        billing_config=CONFIG,
        stripe_api=fixture.api,
    )
    app.dependency_overrides[get_principal] = lambda: identity[0]
    try:
        with TestClient(app) as client:
            yield client, fixture, identity
    finally:
        with admin() as connection:
            connection.execute("UPDATE plotize.billing_authority SET mode='off'")


def worker(fixture):
    return BillingWorker(
        "postgresql://plotize_billing:phase8-billing-test-only"
        "@127.0.0.1:55432/plotize_phase4_test",
        CONFIG,
        fixture.api,
    )


def event(client, customer, *, kind="invoice.paid", identifier=None, **overrides):
    body = json.dumps(
        {
            "id": identifier or f"evt_{uuid4().hex}",
            "object": "event",
            "livemode": False,
            "type": kind,
            "created": 1,
            "data": {"object": {"customer": customer, "subscription": "sub_ignoreme"}},
            **overrides,
        }
    ).encode()
    timestamp = int(time.time())
    digest = hmac.new(
        CONFIG.webhook_secret.encode(),
        f"{timestamp}.".encode() + body,
        hashlib.sha256,
    ).hexdigest()
    return client.post(
        "/v1/webhooks/stripe",
        content=body,
        headers={"Stripe-Signature": f"t={timestamp},v1={digest}"},
    )


def subscription(
    customer, status="active", *, start=None, end=None, cancel=False, price=PRICE
):
    now = int(time.time())
    return obj(
        {
            "id": "sub_" + customer[4:],
            "customer": customer,
            "livemode": False,
            "status": status,
            "collection_method": "charge_automatically",
            "cancel_at_period_end": cancel,
            "items": {
                "data": [
                    {
                        "price": price,
                        "quantity": 1,
                        "current_period_start": start
                        if start is not None
                        else now - 60,
                        "current_period_end": end
                        if end is not None
                        else now + 86400 * 30,
                    }
                ]
            },
        }
    )


def open_checkout(client, fixture):
    assert client.post("/v1/billing/checkout").status_code == 200
    return fixture.checkout_calls[-1][0]["customer"]


def test_configuration_is_off_by_default_and_not_live_in_development(
    monkeypatch, tmp_path
):
    monkeypatch.setenv("PLOTIZE_BILLING_ENABLED", "false")
    assert not BillingConfig.from_env().enabled
    CONFIG.validate("hosted", "development")
    with pytest.raises(ValueError, match="Invalid server billing"):
        CONFIG.validate("hosted", "production")
    with pytest.raises(ValueError, match="Invalid server billing"):
        replace(CONFIG, origin="https://example.test/elsewhere").validate(
            "hosted", "development"
        )
    assert CONFIG.api_key not in repr(CONFIG)
    assert CONFIG.webhook_secret not in repr(CONFIG)
    settings = replace(load_api_settings({}), storage_root=tmp_path / "unopened")
    with TestClient(
        create_app(settings=settings, billing_config=BillingConfig())
    ) as client:
        assert client.get("/v1/billing?billing=success").json()["enabled"] is False
        assert client.post("/v1/billing/checkout").status_code == 503
    assert not settings.storage_root.exists()


def test_checkout_concurrency_reuse_allowlist_and_owner_portal(hosted, store):
    client, stripe_fixture, identity = hosted
    stripe_fixture.resume.clear()
    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(
            client.post,
            "/v1/billing/checkout",
            json={"price": "price_forged", "customer": "cus_foreign", "plan": "pro"},
        )
        try:
            assert stripe_fixture.started.wait(4)
            assert client.post("/v1/billing/checkout").status_code == 409
        finally:
            stripe_fixture.resume.set()
        result = first.result(timeout=8)
    assert result.json()["destination"] == "checkout"
    assert client.post("/v1/billing/checkout").json() == result.json()
    assert len(stripe_fixture.customer_calls) == len(stripe_fixture.checkout_calls) == 1
    params, options = stripe_fixture.checkout_calls[0]
    assert params["line_items"] == [{"price": CONFIG.price, "quantity": 1}]
    assert "payment_method_types" not in params
    assert params["mode"] == "subscription" and params[
        "allowed_payment_method_types"
    ] == ["card"]
    assert params["success_url"] == "http://localhost:3000/account?billing=success"
    assert options["idempotency_key"].startswith("plotize-checkout-")
    customer = params["customer"]
    assert client.get("/v1/me/usage?billing=success").json()["plan"] == "free"
    stripe_fixture.subs[customer] = [subscription(customer)]
    assert client.post("/v1/billing/checkout").json()["destination"] == "portal"
    assert stripe_fixture.portal_calls[-1]["customer"] == customer
    a = store.for_principal(identity[0])
    plan(a, suspended=True)
    assert client.post("/v1/billing/checkout").status_code == 403
    identity[0] = Principal(str(uuid4()))
    assert (
        client.post("/v1/billing/portal", json={"customer": customer}).status_code
        == 404
    )
    assert client.get("/v1/billing").json()["mapped"] is False


def test_hosted_production_rejects_sandbox_authority_even_when_disabled(hosted):
    with pytest.raises(ValueError, match="Billing environment"):
        create_app(
            settings=replace(hosted_settings(), environment="production"),
            billing_config=BillingConfig(),
        )


def test_checkout_failure_logs_only_stage_and_safe_stripe_fields(hosted, caplog):
    from datareel.api.billing import LOGGER
    from datareel.api.logging import JsonFormatter

    client, fixture, _ = hosted

    def fails(*_args):
        raise stripe.InvalidRequestError(
            "Private response for customer-sensitive@example.test",
            "allowed_payment_method_types",
            code="parameter_unknown",
            http_status=400,
        )

    fixture.api.checkout.sessions.create = fails
    LOGGER.addHandler(caplog.handler)
    try:
        response = client.post("/v1/billing/checkout")
    finally:
        LOGGER.removeHandler(caplog.handler)
    assert response.status_code == 503
    record = next(r for r in caplog.records if r.message == "billing_operation_failed")
    line = JsonFormatter().format(record)
    data = json.loads(line)
    assert data["billing_stage"] == "checkout_create"
    assert data["billing_category"] == "invalid_request"
    assert data["stripe_error_code"] == "parameter_unknown"
    assert data["stripe_parameter"] == "allowed_payment_method_types"
    assert data["stripe_http_status"] == 400
    assert "customer-sensitive" not in line + response.text


def test_signed_delivery_is_durable_idempotent_and_reconciles_in_current_order(hosted):
    client, fixture, identity = hosted
    customer = open_checkout(client, fixture)
    owner = UUID(identity[0].user_id)
    job = worker(fixture)
    identifier = f"evt_{uuid4().hex}"
    assert client.post("/v1/webhooks/stripe", content=b"{}").status_code == 400
    assert (
        client.post(
            "/v1/webhooks/stripe",
            content=b"{}",
            headers={"Stripe-Signature": f"t={int(time.time())},v1=forged"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/v1/webhooks/stripe",
            content=b"x" * (256 * 1024 + 1),
            headers={"Stripe-Signature": "t=1,v1=invalid"},
        ).status_code
        == 413
    )
    assert event(client, customer, livemode=True).status_code == 400
    assert event(client, customer, account="acct_foreign").status_code == 400
    assert (
        event(
            client, customer, identifier=identifier, kind="checkout.session.completed"
        ).status_code
        == 204
    )
    assert event(client, customer, identifier=identifier).status_code == 204
    assert client.get("/v1/me/usage").json()["plan"] == "free"
    fixture.subs[customer] = [subscription(customer)]
    assert job.run_one(owner)
    with admin() as connection:
        row = connection.execute(
            "SELECT attempts,processed_at IS NOT NULL FROM plotize.billing_inbox "
            "WHERE event_id=%s",
            (identifier,),
        ).fetchone()
    assert row == (1, True)
    assert client.get("/v1/me/usage").json()["plan"] == "pro"
    fixture.subs[customer] = [subscription(customer, "past_due")]
    assert event(client, customer, kind="invoice.payment_failed").status_code == 204
    assert job.run_one(owner)
    assert client.get("/v1/me/usage").json()["plan"] == "free"
    # A delayed failure event cannot overwrite a renewed, active subscription.
    fixture.subs[customer] = [subscription(customer, start=int(time.time()) - 10)]
    assert (
        event(client, customer, kind="invoice.payment_failed", created=0).status_code
        == 204
    )
    assert job.run_one(owner)
    assert client.get("/v1/me/usage").json()["plan"] == "pro"
    assert client.get("/v1/billing").json()["status"] == "active"


def test_usage_carryover_downgrade_renewal_and_suspension(hosted, store):
    client, fixture, identity = hosted
    repo = store.for_principal(identity[0])
    project = set_project_design(_project(), "clean", video_short_edge=720)
    repo.create_project(project)
    try:
        png, _ = repo.create_or_get_export_job(
            project_id=project.project_id,
            project_revision=1,
            export_format="png",
        )
        queue = WorkerQueue(
            "postgresql://plotize_worker:phase6-worker-test-only"
            "@127.0.0.1:55432/plotize_phase4_test"
        )
        objects = MemoryObjects()
        assert HostedWorker(queue, objects, timeout=45).run_next("preview")
        artifact = repo.get_artifact(repo.get_export_job(png.job_id).artifact_id)
        assert objects.data[artifact.object_key].startswith(b"\x89PNG")
        job, _ = repo.create_or_get_export_job(
            project_id=project.project_id,
            project_revision=1,
            export_format="mp4",
        )
        plan(repo, "pro")
        assert usage(repo)["plan"] == "free"  # Manual development override is ignored.
        customer = open_checkout(client, fixture)
        reconcile = worker(fixture)
        owner = UUID(repo.owner_id)
        fixture.subs[customer] = [subscription(customer, cancel=True)]
        assert reconcile.run_one(
            owner
        )  # Missed webhook: authoritative repair still works.
        after = usage(repo)
        assert after["plan"] == "pro"
        assert after["usage"]["mp4"]["reserved"] == 1
        assert client.get("/v1/billing").json()["cancel_at_end"] is True
        fixture.subs[customer] = [subscription(customer, "canceled")]
        assert reconcile.run_one(owner)
        assert usage(repo)["plan"] == "free"
        assert usage(repo)["usage"]["mp4"]["reserved"] == 1
        assert repo.load_project(project.project_id) == project
        assert repo.get_export_job(job.job_id).status == "queued"
        assert repo.get_artifact(artifact.artifact_id) == artifact
        fixture.subs[customer] = [subscription(customer, start=int(time.time()) - 1)]
        plan(repo, "free", suspended=True)
        assert reconcile.run_one(owner)
        assert usage(repo)["plan"] == "pro" and usage(repo)["suspended"]
        assert usage(repo)["usage"]["mp4"]["reserved"] == 1
        assert client.post("/v1/billing/checkout").status_code == 403
        with admin() as connection:
            connection.execute(
                "UPDATE plotize.billing_subscriptions "
                "SET verified_at=now()-interval '25 hours' WHERE owner_id=%s",
                (owner,),
            )
        assert usage(repo)["plan"] == "free"
        assert client.get("/v1/billing").json()["stale"] is True
    finally:
        repo.delete_project(project.project_id)


def test_worker_failure_retry_and_foreign_subscription(hosted):
    client, fixture, identity = hosted
    owner = UUID(identity[0].user_id)
    customer = open_checkout(client, fixture)
    job = worker(fixture)
    fixture.offline = True
    identifier = f"evt_{uuid4().hex}"
    assert event(client, customer, identifier=identifier).status_code == 204
    assert job.run_one(owner) is False
    with job.connect() as connection:
        result = connection.execute(
            "SELECT event_id,reason FROM plotize.billing_failures('test',100)"
        ).fetchall()
    assert (identifier, "stripe_reconcile_failed") in result
    fixture.offline = False
    fixture.subs[customer] = [subscription("cus_foreign")]
    assert job.run_one(owner) is False
    assert client.get("/v1/me/usage").json()["plan"] == "free"
    fixture.subs[customer] = [subscription(customer)]
    assert job.run_one(owner) is True
    assert client.get("/v1/me/usage").json()["plan"] == "pro"
    with (
        job.connect() as connection,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):
        connection.execute("SELECT * FROM plotize.projects")


@pytest.mark.parametrize(
    "status",
    [
        "trialing",
        "unpaid",
        "paused",
        "incomplete",
        "incomplete_expired",
        "past_due",
        "canceled",
    ],
)
def test_noneligible_stripe_states_and_foreign_prices(status):
    assert (
        projection([subscription("cus_fixture", status)], CONFIG)["eligible"] is False
    )
    assert (
        projection([subscription("cus_fixture", price={"id": "price_other"})], CONFIG)[
            "eligible"
        ]
        is False
    )
    sub = subscription("cus_fixture")
    assert projection([sub, sub], CONFIG)["status"] == "unexpected"


def test_nonoverlapping_renewal_excludes_previous_paid_window(hosted, store):
    client, fixture, identity = hosted
    repo = store.for_principal(identity[0])
    customer = open_checkout(client, fixture)
    now = datetime.now(UTC)
    boundary = now - timedelta(minutes=10)
    old = boundary - timedelta(days=30)
    with admin() as connection:
        connection.execute(
            "INSERT INTO plotize.usage_periods VALUES(%s,%s,%s)",
            (repo.owner_id, old, boundary),
        )
        connection.execute(
            """INSERT INTO plotize.usage_reservations
            (operation_id,owner_id,period_start,resource,units,state,created_at,original_period_end)
            VALUES(%s,%s,%s,'mp4',1,'settled',%s,%s)""",
            (f"job_{uuid4().hex}", repo.owner_id, old, old, boundary),
        )
    fixture.subs[customer] = [
        subscription(customer, start=int(boundary.timestamp()) + 1)
    ]
    assert worker(fixture).run_one(UUID(repo.owner_id))
    assert usage(repo)["usage"]["mp4"]["consumed"] == 0
