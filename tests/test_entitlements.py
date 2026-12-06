"""Real PostgreSQL policy checks; no live AI or cloud storage."""

import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from threading import Barrier
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from test_api_postgres import hosted_settings
from test_api_postgres import store as _store
from test_project_highlights import _project

from datareel.api.app import create_app
from datareel.api.auth import Principal, get_principal
from datareel.api.billing import BillingConfig
from datareel.api.config import load_api_settings
from datareel.api.entitlements import (
    MeteredProvider,
    VideoAllowance,
    fit_new_project_video_defaults,
)
from datareel.api.errors import DataReelApiError
from datareel.api.hosted_jobs import WorkerQueue
from datareel.api.postgres import PostgresStore
from datareel.project_highlights import select_detected_highlight
from datareel.project_workflow import set_project_design
from datareel.text_generation import provider_cost_sink

store = _store


@contextmanager
def admin():
    with psycopg.connect(os.environ["PLOTIZE_TEST_POSTGRES_ADMIN_URL"]) as connection:
        yield connection


def usage(repository):
    with repository._transaction() as connection:
        return connection.execute("SELECT plotize.my_usage() AS u").fetchone()["u"]


def plan(repository, name="free", suspended=False):
    with admin() as connection:
        connection.execute(
            """INSERT INTO plotize.account_entitlements(owner_id,plan,suspended)
            VALUES(%s,%s,%s) ON CONFLICT(owner_id) DO UPDATE SET
            plan=excluded.plan,suspended=excluded.suspended""",
            (repository.owner_id, name, suspended),
        )


def submit(repo, project, revision=1):
    return repo.create_or_get_export_job(
        project_id=project.project_id,
        project_revision=revision,
        export_format="mp4",
    )


def test_public_plan_catalog_has_no_local_account_information(tmp_path):
    app = create_app(
        settings=replace(load_api_settings({}), storage_root=tmp_path),
        billing_config=BillingConfig(),
    )
    response = TestClient(app).get("/v1/public/plans")
    assert response.status_code == 200
    assert response.json() == {
        "plans": {}, "pro_monthly_cents": None, "checkout_enabled": False,
    }


def test_hosted_public_plan_catalog_exposes_only_customer_allowances(store):
    client = TestClient(create_app(settings=hosted_settings()))
    response = client.get("/v1/public/plans")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "public, max-age=0, s-maxage=60"
    plans = response.json()["plans"]
    assert set(plans) == {"free", "pro"}
    assert set(plans["free"]) == {
        "projects", "storage", "mp4", "png", "html", "short_edge", "long_edge",
        "duration", "fps", "watermark", "ai_title", "ai_research",
    }
    assert plans["free"]["watermark"] and not plans["pro"]["watermark"]
    assert plans["pro"]["mp4"] > plans["free"]["mp4"]
    assert plans["free"]["ai_research"] == 0 < plans["pro"]["ai_research"]
    assert client.get("/v1/me/usage").status_code == 401


def test_new_free_import_fits_limits_without_mutating_original():
    project = set_project_design(_project(), fps=60, video_duration_seconds=60)
    limited = fit_new_project_video_defaults(
        project,
        VideoAllowance(
            short_edge=720, long_edge=1280, duration=30, fps=30, watermark=True
        ),
    )
    assert limited.export_settings.width == 720
    assert limited.export_settings.height == 1280
    assert limited.export_settings.fps == limited.design_profile.fps == 30
    assert limited.export_settings.video_duration_seconds == 30
    assert project.export_settings.width == 1080
    assert project.export_settings.video_duration_seconds == 60


def test_hosted_live_sources_require_verified_pro(store, monkeypatch):
    from datareel.api import project_editing, projects

    principal = Principal(str(uuid4()))
    repo = store.for_principal(principal)
    project = _project().model_copy(update={"project_id": str(uuid4())})
    repo.create_project(project)
    calls = []

    async def preview(*args, **kwargs):
        calls.append("preview")
        raise DataReelApiError(
            status=422, code="fixture", title="Fixture", detail="Mock",
        )

    def research(*args, **kwargs):
        calls.append("research")
        raise DataReelApiError(
            status=422, code="fixture", title="Fixture", detail="Mock",
        )

    monkeypatch.setattr(projects, "_run_polymarket_preview", preview)
    monkeypatch.setattr(project_editing, "_require_research_capability", research)
    app = create_app(settings=hosted_settings())
    app.dependency_overrides[get_principal] = lambda: principal
    client = TestClient(app)
    url = "https://polymarket.com/event/test-market"
    selection = {
        "url": url, "start": "2025-08-05T00:00:00Z", "end": "2025-08-07T00:00:00Z",
    }
    preview_request = ("/v1/imports/polymarket/preview", {"url": url})
    research_request = (
        f"/v1/projects/{project.project_id}/research-highlights:discover",
        {"expected_revision": 1},
    )
    for path, body in (
        preview_request,
        ("/v1/imports/polymarket/range", {
            "preview_id": "test", "selected_market_ids": ["one"], "outcome": "yes",
        }),
        ("/v1/import-reviews/polymarket", selection),
        ("/v1/projects/polymarket", selection),
        research_request,
    ):
        response = client.post(path, json=body)
        assert response.status_code == 403
        assert "pro_required" in response.text
    assert calls == []

    plan(repo, "pro")
    for path, body in (preview_request, research_request):
        assert client.post(path, json=body).status_code == 422
    assert calls == ["preview", "research"]


def test_hosted_import_defaults_use_the_owners_current_plan(store):
    repo = store.for_principal(Principal(str(uuid4())))
    project = _project()
    saved = repo.create_import_project(project)
    assert repo.load_project(saved.project_id).export_settings.width == 720
    other = store.for_principal(Principal(str(uuid4())))
    plan(other, "pro")
    saved = other.create_import_project(_project())
    assert other.load_project(saved.project_id).export_settings.width == 1080
    plan(other, "free")
    assert other.load_project(saved.project_id).export_settings.width == 1080


def test_parallel_last_export_and_release(store):
    second = PostgresStore(os.environ["PLOTIZE_TEST_DATABASE_URL"], pool_size=2)
    principal = Principal(str(uuid4()))
    a, b = store.for_principal(principal), second.for_principal(principal)
    project = set_project_design(_project(), "clean", video_short_edge=720)
    a.create_project(project)
    for index in range(2, 5):
        a.update_project(project, expected_revision=index - 1)
    barrier = Barrier(2)
    try:
        with admin() as connection:
            connection.execute(
                "UPDATE plotize.plan_policy SET "
                "limits=jsonb_set(limits,'{active_jobs}','4') "
                "WHERE plan='free'"
            )
        submit(a, project, 1)
        submit(a, project, 2)

        def compete(pair):
            repo, revision = pair
            barrier.wait(timeout=5)
            try:
                return submit(repo, project, revision)[0]
            except DataReelApiError as error:
                return error.code

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(compete, [(a, 3), (b, 4)]))
        assert results.count("mp4_quota") == 1
        won = next(item for item in results if not isinstance(item, str))
        duplicate, created = submit(b, project, won.project_revision)
        assert not created and duplicate.job_id == won.job_id
        assert usage(a)["usage"]["mp4"] == dict(
            limit=3, reserved=3, consumed=0, remaining=0
        )
        a.cancel_export_job(won.job_id)
        assert usage(a)["usage"]["mp4"]["remaining"] == 1
        assert (
            usage(store.for_principal(Principal(str(uuid4()))))["usage"]["mp4"][
                "remaining"
            ]
            == 3
        )
    finally:
        a.delete_project(project.project_id)
        with admin() as connection:
            connection.execute(
                "UPDATE plotize.plan_policy SET "
                "limits=jsonb_set(limits,'{active_jobs}','3') "
                "WHERE plan='free'"
            )
        second.close()


def test_watermark_cache_plan_and_suspension(store):
    a = store.for_principal(Principal(str(uuid4())))
    project = set_project_design(_project(), "clean", video_short_edge=720)
    a.create_project(project)
    try:
        free, _ = submit(a, project)
        plan(a, "pro")
        pro, created = submit(a, project)
        assert created and free.job_id != pro.job_id
        with admin() as connection:
            rows = connection.execute(
                "SELECT job_id,options->'watermark' FROM plotize.render_jobs "
                "WHERE project_id=%s",
                (project.project_id,),
            ).fetchall()
        assert dict(rows) == {free.job_id: True, pro.job_id: False}
        assert usage(a)["usage"]["mp4"]["reserved"] == 2
        plan(a, suspended=True)
        with pytest.raises(DataReelApiError) as blocked:
            submit(a, project)
        assert blocked.value.code == "account_suspended"
        queue = WorkerQueue(
            "postgresql://plotize_worker:phase6-worker-test-only"
            "@127.0.0.1:55432/plotize_phase4_test"
        )
        queue.claim(uuid4())
        assert a.get_export_job(free.job_id).status == "cancelled"
        assert a.get_export_job(pro.job_id).status == "cancelled"
        assert a.load_project(project.project_id) == project
        assert usage(a)["usage"]["mp4"]["remaining"] == 3
    finally:
        a.delete_project(project.project_id)


def test_project_downgrade_keeps_data_and_blocks_growth(store):
    a = store.for_principal(Principal(str(uuid4())))
    projects = [_project() for _ in range(6)]
    plan(a, "pro")
    try:
        for project in projects:
            a.create_project(project)
        plan(a)
        assert len(a.list_projects()) == 6
        assert usage(a)["usage"]["projects"]["remaining"] == 0
        with pytest.raises(DataReelApiError) as blocked:
            a.create_project(_project())
        assert blocked.value.code == "project_quota"
        assert a.load_project(projects[-1].project_id) == projects[-1]
        for project in projects[:2]:
            a.delete_project(project.project_id)
        assert usage(a)["usage"]["projects"]["remaining"] == 1
    finally:
        for metadata in a.list_projects():
            a.delete_project(metadata.project_id)


def test_forged_plan_does_not_change_api_entitlements(store):
    a = store.for_principal(Principal(str(uuid4())))
    project = _project()
    a.create_project(project)
    app = create_app(settings=replace(hosted_settings(), hosted_render_enabled=True))
    app.dependency_overrides[get_principal] = lambda: Principal(a.owner_id)
    try:
        with TestClient(app) as client:
            profile = client.get("/v1/me/usage", headers={"X-Plan": "pro"})
            assert profile.json()["plan"] == "free"
            assert profile.headers["cache-control"] == "private, no-store"
            path = f"/v1/projects/{project.project_id}/exports"
            payload = {"format": "mp4", "expected_revision": 1}
            rejected = client.post(
                path, json={**payload, "plan": "pro", "watermark": False}
            )
            assert rejected.status_code in (403, 422)
            rejected = client.post(path, json=payload)
            assert rejected.json()["code"] == "mp4_options"
            plan(a, "pro")
            assert client.post(path, json=payload).status_code == 202
    finally:
        a.delete_project(project.project_id)


def test_staged_storage_is_atomic_across_connections(store):
    second = PostgresStore(os.environ["PLOTIZE_TEST_DATABASE_URL"], pool_size=2)
    principal = Principal(str(uuid4()))
    barrier = Barrier(2)
    a = store.for_principal(principal)
    with a._transaction() as connection:
        connection.execute(
            "INSERT INTO plotize.profiles(user_id) VALUES (%s)", (principal.user_id,)
        )

    def stage(repository):
        barrier.wait(timeout=5)
        session, file = uuid4(), uuid4()
        try:
            with repository._transaction() as connection:
                connection.execute(
                    """INSERT INTO plotize.import_sessions(session_id,owner_id,kind)
                    VALUES(%s,%s,'csv')""",
                    (session, principal.user_id),
                )
                connection.execute(
                    """INSERT INTO plotize.uploaded_files(file_id,session_id,owner_id,
                    object_key,filename,ordinal,content_type,size_bytes,sha256)
                    VALUES(%s,%s,%s,%s,'fixture.csv',0,'text/csv',6,%s)""",
                    (
                        file,
                        session,
                        principal.user_id,
                        f"{principal.user_id}/imports/{session}/{file}",
                        "0" * 64,
                    ),
                )
            return "staged"
        except DataReelApiError as error:
            return error.code

    try:
        with admin() as connection:
            connection.execute(
                """UPDATE plotize.plan_policy SET
                limits=jsonb_set(limits,'{storage}','10')
                WHERE plan='free'""",
            )
        with ThreadPoolExecutor(2) as pool:
            result = list(pool.map(stage, [a, second.for_principal(principal)]))
        assert sorted(result) == ["staged", "storage_quota"]
        assert usage(a)["usage"]["storage"]["reserved"] == 6
    finally:
        with admin() as connection:
            connection.execute(
                """UPDATE plotize.plan_policy SET
                limits=jsonb_set(limits,'{storage}','100000000') WHERE plan='free'""",
            )
        second.close()


def test_ai_stale_revision_budget_refund_and_idempotency(store):
    a = store.for_principal(Principal(str(uuid4())))
    project = select_detected_highlight(_project(), rank=1, highlight_id="fixture")
    project = project.model_copy(update={"ai_context": "Fixture data"})
    a.create_project(project)
    called = []

    class Provider:
        provider_id = "fixture"
        model_id = "fixture"

        def generate(self, *_args):
            called.append(True)
            provider_cost_sink.get()(10)
            raise ValueError("fixture failed")

    app = create_app(settings=hosted_settings(), text_provider=Provider())
    app.dependency_overrides[get_principal] = lambda: Principal(a.owner_id)
    try:
        with admin() as connection:
            connection.execute("UPDATE plotize.usage_policy SET ai_day=1")
        with TestClient(app) as client:
            endpoint = (
                f"/v1/projects/{project.project_id}/story-moments/"
                "fixture/copy:generate-ai"
            )
            assert (
                client.post(endpoint, json={"expected_revision": 2}).status_code == 409
            )
            assert (
                client.post(endpoint, json={"expected_revision": 1}).json()["code"]
                == "ai_budget"
            )
            assert not called
        with admin() as connection:
            connection.execute("UPDATE plotize.usage_policy SET ai_day=10000000")
        with pytest.raises(ValueError):
            MeteredProvider(a, Provider(), project.project_id, 1, "failing").generate(
                None
            )
        assert len(called) == 1
        assert usage(a)["usage"]["ai_title"]["remaining"] == 10
        with admin() as connection:
            row = connection.execute(
                """SELECT operation_id,state,actual_usd_micros
                FROM plotize.usage_reservations WHERE owner_id=%s""",
                (a.owner_id,),
            ).fetchone()
        assert row[1:] == ("released", 10)
        with a._transaction() as connection:
            connection.execute("SELECT plotize.finish_ai(%s,true,50)", (row[0],))
        assert usage(a)["usage"]["ai_title"]["consumed"] == 0
        provider = Provider()
        provider.generate = lambda *_: {"options": []}
        successful = MeteredProvider(a, provider, project.project_id, 1, "completed")
        successful.generate(None)
        with pytest.raises(DataReelApiError) as repeat:
            successful.generate(None)
        assert repeat.value.code == "ai_duplicate"
        assert usage(a)["usage"]["ai_title"]["consumed"] == 1
    finally:
        with admin() as connection:
            connection.execute("UPDATE plotize.usage_policy SET ai_day=10000000")
        a.delete_project(project.project_id)


def test_utc_period_boundary_and_trusted_future_billing_window(store):
    a = store.for_principal(Principal(str(uuid4())))
    previous = datetime(2026, 11, 30, 23, 59, 59, tzinfo=UTC)
    boundary = datetime(2026, 12, 1, tzinfo=UTC)
    with admin() as connection:

        def period(instant):
            return connection.execute(
                "SELECT * FROM plotize.usage_window(%s,%s)",
                (a.owner_id, instant),
            ).fetchone()

        assert period(previous)[1] == boundary
        assert period(boundary)[0] == boundary
        begin = datetime(2026, 11, 12, tzinfo=UTC)
        end = datetime(2026, 12, 12, tzinfo=UTC)
        connection.execute(
            """INSERT INTO plotize.account_entitlements
            (owner_id,billing_start,billing_end)
            VALUES(%s,%s,%s)""",
            (a.owner_id, begin, end),
        )
        assert period(boundary) == (begin, end)


def test_abandoned_ai_reconciliation_retains_estimate(store):
    a = store.for_principal(Principal(str(uuid4())))
    plan(a, "pro")
    project = _project()
    a.create_project(project)
    operation = f"ai_{uuid4().hex}"
    try:
        with a._transaction() as connection:
            connection.execute(
                "SELECT plotize.reserve_ai(%s,'ai_research',false,%s,1,'fixture')",
                (operation, project.project_id),
            )
        assert usage(a)["usage"]["ai_research"]["reserved"] == 1
        with admin() as connection:
            connection.execute(
                "UPDATE plotize.usage_reservations SET expires_at=now()-interval '1s' "
                "WHERE operation_id=%s",
                (operation,),
            )
            assert connection.execute(
                "SELECT plotize.reconcile_usage(25)"
            ).fetchone() == (1,)
            assert connection.execute(
                "SELECT plotize.reconcile_usage(25)"
            ).fetchone() == (0,)
            row = connection.execute(
                "SELECT state,estimated_usd_micros,actual_usd_micros "
                "FROM plotize.usage_reservations WHERE operation_id=%s",
                (operation,),
            ).fetchone()
        assert row == ("released", 100000, None)
        assert usage(a)["usage"]["ai_research"]["remaining"] == 30
    finally:
        a.delete_project(project.project_id)
