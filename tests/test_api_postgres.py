"""Real PostgreSQL RLS, atomic snapshots and actual hosted API boundaries."""

import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from urllib.parse import urlsplit
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from test_api_persistence import _project
from test_project_highlights import _project as highlighted_project

from datareel.api.app import create_app
from datareel.api.auth import Principal, get_principal
from datareel.api.config import load_api_settings
from datareel.api.migrate import apply_migrations
from datareel.api.persistence import ProjectConflictError, ProjectNotFoundError
from datareel.api.postgres import PostgresStore
from datareel.project_highlights import select_detected_highlight
from datareel.project_workflow import set_project_chart


@pytest.fixture(scope="module")
def store():
    url = os.environ.get("PLOTIZE_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set PLOTIZE_TEST_DATABASE_URL to run real PostgreSQL tests")
    parsed = urlsplit(url)
    if parsed.hostname not in {"localhost", "127.0.0.1"} or (
        parsed.path != "/plotize_phase4_test"
    ):
        pytest.fail(
            "Refusing to run integration tests against a non-disposable database"
        )
    repository = PostgresStore(url, pool_size=1)
    yield repository
    repository.close()


def repositories(store):
    return (
        store.for_principal(Principal(str(uuid4()))),
        store.for_principal(Principal(str(uuid4()))),
    )


def test_real_rls_and_snapshot_permissions(store):
    a, b = repositories(store)
    project = _project().model_copy(update={"project_id": f"pg_{uuid4().hex}"})
    a.create_project(project)
    try:
        assert a.load_project(project.project_id) == project
        assert a.find_project_metadata(project.project_id).revision == 1
        assert b.find_project_metadata(project.project_id) is None
        assert b.list_projects() == []
        for operation in (
            lambda: b.load_project(project.project_id),
            lambda: b.load_project_revision(project.project_id, 1),
            lambda: b.update_project(project, expected_revision=1),
            lambda: b.delete_project(project.project_id),
        ):
            with pytest.raises(ProjectNotFoundError):
                operation()
        with store.pool.connection() as connection:
            # No identity => default deny even when the project ID is known.
            assert connection.execute("SELECT * FROM plotize.projects").fetchall() == []
            with connection.transaction():
                connection.execute(
                    "SELECT set_config('plotize.user_id',%s,true)", (b.owner_id,)
                )
                assert (
                    connection.execute(
                        "SELECT * FROM plotize.project_revisions WHERE project_id=%s",
                        (project.project_id,),
                    ).fetchall()
                    == []
                )
                assert (
                    connection.execute(
                        "DELETE FROM plotize.projects WHERE project_id=%s",
                        (project.project_id,),
                    ).rowcount
                    == 0
                )
            for statement in (
                "UPDATE plotize.projects SET owner_id=owner_id",
                "UPDATE plotize.project_revisions SET spec=spec",
                "DELETE FROM plotize.project_revisions",
                "SET ROLE postgres",
            ):
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    with connection.transaction():
                        connection.execute(statement)
    finally:
        a.delete_project(project.project_id)


def test_connection_identity_clears_after_success_and_rollback(store):
    a, b = repositories(store)
    for repository in (a, b, a):
        with repository._transaction() as connection:
            assert (
                connection.execute(
                    "SELECT current_setting('plotize.user_id') AS identity",
                ).fetchone()["identity"]
                == repository.owner_id
            )
        with pytest.raises(RuntimeError), repository._transaction():
            raise RuntimeError("test rollback")
        with store.pool.connection() as connection:
            assert (
                connection.execute(
                    "SELECT nullif(current_setting('plotize.user_id',true),'') "
                    "AS identity",
                ).fetchone()["identity"]
                is None
            )


def test_concurrent_compare_and_swap_and_restart(store):
    a, _ = repositories(store)
    project = _project().model_copy(update={"project_id": f"pg_{uuid4().hex}"})
    a.create_project(project)

    def save(title):
        try:
            return a.update_project(
                project.model_copy(update={"title": title}), expected_revision=1
            ).revision
        except ProjectConflictError:
            return "conflict"

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(save, ["First", "Second"]))
        assert sorted(map(str, results)) == ["2", "conflict"]
        assert a.load_project_revision(project.project_id, 1) == project
        restarted = PostgresStore(os.environ["PLOTIZE_TEST_DATABASE_URL"])
        try:
            loaded = restarted.for_principal(Principal(a.owner_id)).load_project(
                project.project_id,
            )
            assert loaded.design_profile == project.design_profile
            assert loaded.highlights == project.highlights
        finally:
            restarted.close()
    finally:
        a.delete_project(project.project_id)


def hosted_settings():
    issuer = "https://fixture.supabase.co/auth/v1"
    return replace(
        load_api_settings({}),
        runtime_mode="hosted",
        auth_issuer=issuer,
        auth_jwks_url=f"{issuer}/.well-known/jwks.json",
        database_url=os.environ["PLOTIZE_TEST_DATABASE_URL"],
    )


def test_template_creation_preserves_hosted_project_quota_and_retry(store):
    owner, other = repositories(store)
    app = create_app(settings=hosted_settings())
    app.dependency_overrides[get_principal] = lambda: Principal(owner.owner_id)
    try:
        with TestClient(app) as client:
            path = "/v1/projects/from-template"
            allowance = client.get("/v1/me/usage").json()["usage"]["projects"]["limit"]
            for _ in range(allowance):
                payload = {"template": "wind", "intent": str(uuid4())}
                created = client.post(path, json=payload)
                assert created.status_code == 200, created.text
            blocked = client.post(path, json={**payload, "intent": str(uuid4())})
            assert blocked.status_code == 429
            assert blocked.json()["code"] == "project_quota"
            replay = client.post(path, json=payload)
            assert replay.json() == {**created.json(), "reused": True}
            assert len(owner.list_projects()) == allowance
            assert other.find_project_metadata(created.json()["project_id"]) is None
    finally:
        for project in owner.list_projects():
            owner.delete_project(project.project_id)


def test_hosted_import_edit_list_revisions_delete_and_indirect_resources(store):
    a, b = repositories(store)
    app = create_app(settings=hosted_settings())
    from test_private_imports import MemoryObjects
    app.state.private_objects = MemoryObjects()
    identity = [Principal(a.owner_id)]
    app.dependency_overrides[get_principal] = lambda: identity[0]
    with TestClient(app) as client:
        response = client.post(
            "/v1/projects/table",
            json={
                "text": "timestamp,value\n2026-01-01T00:00:00Z,1\n"
                "2026-01-02T00:00:00Z,2",
                "title": "Hosted table",
                "input_format": "single",
                "time_column": "timestamp",
                "value_columns": ["value"],
                "unit": "number",
            },
        )
        assert response.status_code == 201, response.text
        payload = response.json()
        project_id = payload["project_id"]
        base = f"/v1/projects/{project_id}"
        assert any(
            item["project_id"] == project_id
            for item in client.get(
                "/v1/projects",
            ).json()
        )
        identity[0] = Principal(b.owner_id)
        assert client.get("/v1/projects").json() == []
        for path in (base, f"{base}/revisions/1", f"{base}/artifacts"):
            assert client.get(path).status_code == 404
        assert (
            client.put(
                base, json={"expected_revision": 1, "project": payload["project"]}
            ).status_code
            == 404
        )
        assert client.delete(base, params={"expected_revision": 1}).status_code == 404
        for path in ("/v1/jobs/guessed", "/v1/artifacts/guessed/content"):
            assert client.get(path).status_code == 404
        identity[0] = Principal(a.owner_id)
        updated = client.put(
            f"{base}/ai-context",
            json={
                "expected_revision": 1,
                "ai_context": "Test observations",
            },
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["revision"] == 2
        assert (
            client.put(
                f"{base}/ai-context",
                json={
                    "expected_revision": 1,
                    "ai_context": "Stale",
                },
            ).status_code
            == 409
        )
        assert client.get(f"{base}/revisions/1").json()["project"]["ai_context"] is None
        assert client.get(base).json()["project"]["ai_context"] == "Test observations"
        assert client.get(f"{base}/revisions/3").status_code == 404
        assert client.get(f"{base}/revisions/0").status_code == 422
        assert client.delete(base, params={"expected_revision": 1}).status_code == 409
        assert client.delete(base, params={"expected_revision": 2}).status_code == 204
        assert client.get(base).status_code == 404
        del app.dependency_overrides[get_principal]
        assert client.get("/v1/projects").status_code == 401


def test_admin_role_rejected_and_migrations_idempotent(store):
    url = os.environ.get("PLOTIZE_TEST_POSTGRES_ADMIN_URL")
    if not url:
        pytest.skip("Admin DSN required for explicit migration test")
    with pytest.raises(ValueError, match="least-privileged"):
        PostgresStore(url)
    assert apply_migrations(url) == []


def test_real_multiseries_settings_and_selected_highlights_survive_reload(store):
    a, _ = repositories(store)
    project = select_detected_highlight(
        highlighted_project(), rank=1, highlight_id="preserved-highlight"
    )
    project = project.model_copy(update={"project_id": f"pg_{uuid4().hex}"})
    a.create_project(project)
    try:
        loaded = a.load_project(project.project_id)
        assert loaded.model_dump(mode="json", by_alias=True) == project.model_dump(
            mode="json",
            by_alias=True,
        )
        assert len(loaded.selected_series) == 3
        assert loaded.highlights[0].id == "preserved-highlight"
        assert loaded.highlight_timeline == project.highlight_timeline
        assert "owner_id" not in loaded.model_dump()
    finally:
        a.delete_project(project.project_id)


def test_invalid_or_local_identity_cannot_bind_hosted_repository(store):
    from datareel.api.auth import LOCAL_PRINCIPAL

    for identity in (LOCAL_PRINCIPAL, Principal("not-a-uuid"), None):
        with pytest.raises(ValueError, match="identity|principal"):
            store.for_principal(identity)


def test_jsonb_numeric_normalization_does_not_break_snapshot_integrity(store):
    a, _ = repositories(store)
    project = _project().model_copy(update={"project_id": f"pg_{uuid4().hex}"})
    project.datasets[0].rows[0].values["value"].value = 1e20
    project.selected_series[0].points[0].value = -0.0
    a.create_project(project)
    try:
        loaded = a.load_project(project.project_id)
        assert loaded.datasets[0].rows[0].values["value"].value == 1e20
        assert loaded.selected_series[0].points[0].value == 0.0
        assert loaded.datasets[0].rows[0].values["value"].raw == "1"
    finally:
        a.delete_project(project.project_id)


def test_snapshot_failure_rolls_back_metadata_and_profile(store, monkeypatch):
    a, _ = repositories(store)
    project = _project().model_copy(update={"project_id": f"pg_{uuid4().hex}"})
    a.create_project(project)
    original_insert = a._insert_snapshot

    def fail(connection, snapshot, revision):
        original_insert(connection, snapshot, revision)
        raise RuntimeError("Fail after snapshot insertion")

    monkeypatch.setattr(a, "_insert_snapshot", fail)
    with pytest.raises(RuntimeError):
        a.update_project(project, expected_revision=1)
    assert a.load_project(project.project_id) == project
    assert a.list_projects()[0].revision == 1
    with pytest.raises(ProjectNotFoundError):
        a.load_project_revision(project.project_id, 2)
    a.delete_project(project.project_id)
    with pytest.raises(RuntimeError):
        a.create_project(project)
    assert a.list_projects() == []


def test_rls_rejects_cross_user_references_and_missing_identity_writes(store):
    a, b = repositories(store)
    project = _project().model_copy(update={"project_id": f"pg_{uuid4().hex}"})
    a.create_project(project)
    try:
        with store.pool.connection() as connection:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with connection.transaction():
                    connection.execute(
                        "INSERT INTO plotize.profiles(user_id) VALUES (%s)",
                        (str(uuid4()),),
                    )
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with connection.transaction():
                    connection.execute(
                        "SELECT set_config('plotize.user_id',%s,true)", (b.owner_id,)
                    )
                    connection.execute(
                        """INSERT INTO plotize.project_revisions
                        SELECT project_id,owner_id,2,spec,sha256,now()
                        FROM plotize.project_revisions WHERE project_id=%s""",
                        (project.project_id,),
                    )
                    # The SELECT above sees zero rows; a forged INSERT must fail.
                    connection.execute(
                        """INSERT INTO plotize.project_revisions
                        (project_id,owner_id,revision,spec,sha256)
                        VALUES (%s,%s,2,%s::jsonb,%s)""",
                        (
                            project.project_id,
                            a.owner_id,
                            '{"project_id":"' + project.project_id + '"}',
                            "0" * 64,
                        ),
                    )
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                with connection.transaction():
                    connection.execute(
                        "SELECT set_config('plotize.user_id',%s,true)", (b.owner_id,)
                    )
                    connection.execute(
                        """INSERT INTO plotize.project_revisions
                        (project_id,owner_id,revision,spec,sha256)
                        VALUES (%s,%s,2,%s::jsonb,%s)""",
                        (
                            project.project_id,
                            b.owner_id,
                            '{"project_id":"' + project.project_id + '"}',
                            "0" * 64,
                        ),
                    )
    finally:
        a.delete_project(project.project_id)


def test_hosted_exports_are_explicitly_unavailable_and_not_local(store, tmp_path):
    a, _ = repositories(store)
    project = _project().model_copy(update={"project_id": f"pg_{uuid4().hex}"})
    project = set_project_chart(project, "line")
    a.create_project(project)
    app = create_app(
        settings=replace(hosted_settings(), storage_root=tmp_path / "unused")
    )
    app.dependency_overrides[get_principal] = lambda: Principal(a.owner_id)
    try:
        with TestClient(app) as client:
            response = client.post(
                f"/v1/projects/{project.project_id}/exports",
                json={"expected_revision": 1, "format": "png"},
            )
            assert response.status_code == 503, response.text
            assert response.json()["code"] == "hosted_exports_unavailable"
            assert app.state.export_job_runner is None
            assert not (tmp_path / "unused").exists()
    finally:
        a.delete_project(project.project_id)


def test_migration_failure_rolls_back_new_ddl(store, tmp_path, monkeypatch):
    from datareel.api import migrate

    url = os.environ.get("PLOTIZE_TEST_POSTGRES_ADMIN_URL")
    if not url:
        pytest.skip("Admin DSN required for explicit migration rollback test")
    # Temporary test migration only; no checked-in migration is modified.
    migration = tmp_path / "999999_test.sql"
    migration.write_text(
        "CREATE TABLE plotize.rollback_probe(id integer); SELECT 1/0;",
        encoding="utf-8",
    )
    monkeypatch.setattr(migrate, "MIGRATION_DIRECTORY", tmp_path)
    with pytest.raises(psycopg.errors.DivisionByZero):
        apply_migrations(url)
    with psycopg.connect(url) as connection:
        assert (
            connection.execute(
                "SELECT to_regclass('plotize.rollback_probe')",
            ).fetchone()[0]
            is None
        )
        assert (
            connection.execute(
                "SELECT version FROM plotize.schema_migrations WHERE version=999999",
            ).fetchone()
            is None
        )


def test_hosted_fails_closed_without_database_config():
    issuer = "https://fixture.supabase.co/auth/v1"
    settings = replace(
        load_api_settings({}),
        runtime_mode="hosted",
        auth_issuer=issuer,
        auth_jwks_url=f"{issuer}/.well-known/jwks.json",
    )
    with pytest.raises(ValueError, match="PLOTIZE_DATABASE_URL"):
        create_app(settings=settings)
    assert "password" not in repr(replace(settings, database_url="secret-password"))
