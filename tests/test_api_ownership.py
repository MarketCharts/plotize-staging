"""Trusted-principal contracts, not a claim of deployed HTTP authentication."""

import json
import sqlite3
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from test_api_export_jobs import RecordingRunner, _chart_project
from test_api_persistence import _project
from test_api_polymarket_preview import PreviewClient

from datareel.api.app import create_app
from datareel.api.auth import LOCAL_PRINCIPAL, Principal, get_principal
from datareel.api.config import load_api_settings
from datareel.api.export_jobs import LocalExportJobRunner
from datareel.api.ownership import OwnerScopedRepository
from datareel.api.persistence import (
    ProjectConflictError,
    ProjectNotFoundError,
    SqliteFilesystemRepository,
)

A = Principal("user-a")
B = Principal("user-b")


def _client(tmp_path, principal=A, *, mode="hosted"):
    settings = replace(
        load_api_settings({}), runtime_mode=mode, storage_root=tmp_path / "storage",
        expensive_requests_per_minute=100,
        auth_issuer="https://fixture.supabase.co/auth/v1",
        auth_jwks_url="https://fixture.supabase.co/auth/v1/.well-known/jwks.json",
    )
    store = SqliteFilesystemRepository(settings.storage_root)
    runner = RecordingRunner()
    app = create_app(
        settings=settings, project_repository=store, export_job_runner=runner,
        polymarket_client=PreviewClient(),
    )
    if principal is not ...:
        app.dependency_overrides[get_principal] = lambda: principal
    return TestClient(app), store, runner


def test_copy_design_cannot_read_another_owners_project(tmp_path):
    client, store, _ = _client(tmp_path)
    a, b = OwnerScopedRepository(store, A), OwnerScopedRepository(store, B)
    a.create_project(_project().model_copy(update={"project_id": "a-project"}))
    b.create_project(_project())
    response = client.put(
        "/v1/projects/a-project/design:copy",
        json={"expected_revision": 1, "source_project_id": "project-1"},
    )
    assert response.status_code == 404
    assert client.get("/v1/projects/a-project").json()["revision"] == 1


def test_real_repository_scopes_every_parent_and_child_operation(tmp_path):
    store = SqliteFilesystemRepository(tmp_path / "storage")
    a, b = OwnerScopedRepository(store, A), OwnerScopedRepository(store, B)
    a.create_project(_project().model_copy(update={"project_id": "a-project"}))
    b.create_project(_project())
    updated = _project("B revision two")
    b.update_project(updated, expected_revision=1)
    assert b.load_project_revision("project-1", 1).title == "Example project"
    assert [item.project_id for item in a.list_projects()] == ["a-project"]
    assert [item.project_id for item in b.list_projects()] == ["project-1"]
    with pytest.raises(ProjectConflictError):
        b.update_project(updated, expected_revision=1)
    output = tmp_path / "chart.png"
    output.write_bytes(b"private-artifact")
    artifact = b.register_artifact(
        project_id="project-1", project_revision=2, kind="png",
        content_type="image/png", source_path=output,
    )
    job, _ = b.create_or_get_export_job(
        project_id="project-1", project_revision=2, export_format="png",
    )
    forbidden = [
        lambda: a.load_project("project-1"),
        lambda: a.load_project_revision("project-1", 1),
        lambda: a.update_project(updated, expected_revision=2),
        lambda: a.delete_project("project-1"),
        lambda: a.list_artifacts("project-1"),
        lambda: a.get_artifact(artifact.artifact_id),
        lambda: a.get_export_job(job.job_id),
        lambda: a.cancel_export_job(job.job_id),
        lambda: a.create_or_get_export_job(
            project_id="project-1", project_revision=2, export_format="html",
        ),
        lambda: a.register_artifact(
            project_id="project-1", project_revision=2, kind="png",
            content_type="image/png", source_path=output,
        ),
    ]
    for operation in forbidden:
        with pytest.raises(ProjectNotFoundError, match="Resource not found"):
            operation()
    assert b.get_export_job(job.job_id).status == "queued"
    assert b.get_artifact(artifact.artifact_id).path.read_bytes() == b"private-artifact"
    reopened = SqliteFilesystemRepository(store.root)
    assert reopened.get_project_owner("project-1") == B.user_id
    assert "owner_id" not in reopened.load_project("project-1").model_dump_json()
    b.delete_project("project-1")
    assert store.get_project_owner("project-1") is None


def test_http_import_edit_ai_jobs_and_downloads_share_owner_boundary(tmp_path):
    client, store, runner = _client(tmp_path, B)
    project_id, revision = _chart_project(client)
    artifact_file = tmp_path / "private.png"
    artifact_file.write_bytes(b"private")
    artifact = store.register_artifact(
        project_id=project_id, project_revision=revision, kind="png",
        content_type="image/png", source_path=artifact_file,
    )
    job, _ = store.create_or_get_export_job(
        project_id=project_id, project_revision=revision, export_format="png",
    )
    assert store.get_project_owner(project_id) == B.user_id
    content_url = f"/v1/artifacts/{artifact.artifact_id}/content"
    assert client.get(content_url).content == b"private"
    client.app.dependency_overrides[get_principal] = lambda: A
    for path in [
        f"/v1/projects/{project_id}",
        f"/v1/projects/{project_id}/movements",
        f"/v1/projects/{project_id}/artifacts",
        f"/v1/jobs/{job.job_id}",
        f"/v1/artifacts/{artifact.artifact_id}", content_url,
    ]:
        assert client.get(path).status_code == 404, path
    assert client.post(f"/v1/jobs/{job.job_id}:cancel").status_code == 404
    assert client.put(
        f"/v1/projects/{project_id}/chart",
        json={"expected_revision": revision, "chart_type": "line"},
    ).status_code == 404
    assert client.post(
        f"/v1/projects/{project_id}/exports",
        json={"expected_revision": revision, "format": "png"},
    ).status_code == 404
    assert not runner.submitted
    assert store.list_projects()[0].revision == revision


def test_foreign_highlights_and_ai_are_rejected_before_business_operations(
    tmp_path, monkeypatch,
):
    client, store, _ = _client(tmp_path, B)
    project_id, revision = _chart_project(client)
    before = store.load_project(project_id)
    client.app.dependency_overrides[get_principal] = lambda: A
    client.app.state.settings = replace(
        client.app.state.settings, premium_research_enabled=True,
    )
    client.app.state.research_provider = object()
    client.app.state.text_provider = object()

    def unexpected(*args, **kwargs):
        pytest.fail("Unauthorized business/provider operation was invoked")

    for name in ["generate_project_text", "generate_story_moment_ai",
                 "discover_research_highlights", "update_highlight"]:
        monkeypatch.setattr(f"datareel.api.project_editing.{name}", unexpected)
    for path, payload in [
        ("text-generations", {"mode": "story"}),
        ("story-moments/anything/copy:generate-ai", {}),
        ("research-highlights:discover", {}),
    ]:
        response = client.post(
            f"/v1/projects/{project_id}/{path}",
            json={"expected_revision": revision, **payload},
        )
        assert response.status_code == 404, response.text
    assert client.patch(
        f"/v1/projects/{project_id}/highlights/anything",
        json={"expected_revision": revision, "enabled": False},
    ).status_code == 404
    assert store.load_project(project_id) == before


def test_hosted_never_falls_back_to_an_unscoped_store(tmp_path):
    client, _, _ = _client(tmp_path)
    client.app.state.project_repository = object()
    response = client.get("/v1/projects/project-1")
    assert response.status_code == 503
    assert response.json()["code"] == "ownership_store_required"


def test_authorized_export_uses_trusted_worker_and_owner_scoped_download(
    tmp_path, monkeypatch,
):
    client, store, runner = _client(tmp_path)
    project_id, revision = _chart_project(client)

    def render(project, *, output_path, **kwargs):
        assert project.project_id == project_id
        output_path.write_bytes(b"owned-png-output")
        return output_path

    monkeypatch.setattr("datareel.api.export_jobs.export_project", render)
    response = client.post(
        f"/v1/projects/{project_id}/exports",
        json={"expected_revision": revision, "format": "png"},
    )
    assert response.status_code == 202, response.text
    job_id = response.json()["job_id"]
    assert runner.submitted == [job_id]
    LocalExportJobRunner(store).run(job_id)
    job = client.get(f"/v1/jobs/{job_id}").json()
    assert job["status"] == "succeeded"
    content = f"/v1/artifacts/{job['artifact_id']}/content"
    assert client.get(content).content == b"owned-png-output"
    client.app.dependency_overrides[get_principal] = lambda: B
    assert client.get(content).status_code == 404


@pytest.mark.parametrize("principal", [..., None, "user-a", LOCAL_PRINCIPAL])
def test_hosted_rejects_missing_invalid_and_spoofed_identity(tmp_path, principal):
    client, store, _ = _client(tmp_path, principal)
    store.create_project(_project())
    headers = {"X-User-ID": A.user_id, "Authorization": "Bearer user-a"}
    assert client.get("/v1/health").status_code == 200
    assert client.get(
        "/v1/projects/project-1?user_id=user-a", headers=headers,
    ).status_code == 401
    assert client.post(
        "/v1/imports/polymarket/preview", headers=headers,
        json={"url": "https://polymarket.com/event/fixture-event"},
    ).status_code == 401


def test_legacy_unowned_projects_remain_local_and_are_not_silently_claimed(tmp_path):
    client, store, _ = _client(tmp_path, ..., mode="local")
    store.create_project(_project())
    assert client.get("/v1/projects/project-1").status_code == 200
    assert store.get_project_owner("project-1") is None
    scope = OwnerScopedRepository(store, A)
    assert scope.list_projects() == []
    with pytest.raises(ProjectNotFoundError):
        scope.load_project("project-1")
    with pytest.raises(ValueError):
        OwnerScopedRepository(store, LOCAL_PRINCIPAL)


def test_preview_sessions_are_scoped_without_cross_user_cache_access(
    tmp_path, monkeypatch,
):
    client, _, _ = _client(tmp_path)
    request = {"url": "https://polymarket.com/event/fixture-event"}
    # This ownership fixture has no entitlement backend and must fail closed.
    blocked = client.post("/v1/imports/polymarket/preview", json=request)
    assert blocked.status_code == 503
    assert blocked.json()["code"] == "usage_unavailable"
    # Stand in for verified Pro for both principals; exercise real cache isolation.
    monkeypatch.setattr("datareel.api.projects.require_pro", lambda *args, **kw: None)
    response = client.post(
        "/v1/imports/polymarket/preview",
        json=request,
    )
    assert response.status_code == 200, response.text
    preview_id = response.json()["preview_id"]
    payload = {
        "preview_id": preview_id, "selected_market_ids": ["alpha"], "outcome": "yes",
    }
    owner_response = client.post("/v1/imports/polymarket/range", json=payload)
    assert owner_response.status_code == 200, owner_response.text
    client.app.dependency_overrides[get_principal] = lambda: B
    assert client.post(
        "/v1/imports/polymarket/range", json=payload,
    ).status_code == 409
    client.app.dependency_overrides[get_principal] = lambda: A
    assert client.post(
        "/v1/imports/polymarket/range", json=payload,
    ).json() == owner_response.json()


@pytest.mark.parametrize("user_id", ["", " ", "../a", "a" * 129, None])
def test_principal_rejects_invalid_identifiers(user_id):
    with pytest.raises(ValueError):
        Principal(user_id)


def test_mode_must_be_explicitly_valid():
    assert load_api_settings({}).runtime_mode == "local"
    hosted = load_api_settings({"PLOTIZE_RUNTIME_MODE": "hosted"})
    assert hosted.runtime_mode == "hosted"
    with pytest.raises(ValueError):
        load_api_settings({"PLOTIZE_RUNTIME_MODE": "production"})


def test_client_owner_hints_cannot_override_trusted_import_identity(tmp_path):
    client, store, _ = _client(tmp_path, A)
    response = client.post(
        "/v1/projects/csv", headers={"X-User-ID": B.user_id},
        data={"options": json.dumps({
            "title": "Owned import", "input_format": "single",
            "time_column": "timestamp", "value_columns": ["value"],
            "unit": "number",
        }), "user_id": B.user_id, "owner_id": B.user_id},
        files={"file": ("input.csv", b"timestamp,value\n2026-01-01T00:00:00Z,1\n"
                        b"2026-01-02T00:00:00Z,2\n", "text/csv")},
    )
    assert response.status_code == 201, response.text
    assert store.get_project_owner(response.json()["project_id"]) == A.user_id


def test_migration_four_preserves_legacy_documents_and_revisions(tmp_path):
    # Simulate a pre-Phase-2 database only in disposable test storage.
    store = SqliteFilesystemRepository(tmp_path / "legacy")
    store.create_project(_project())
    store.update_project(_project("Edited offline"), expected_revision=1)
    snapshot = store.projects_path / "project-1" / "revisions" / "2.json"
    original = snapshot.read_bytes()
    with sqlite3.connect(store.database_path) as connection:
        connection.execute("DROP TABLE project_owners")
        connection.execute("DELETE FROM schema_migrations WHERE version = 4")
    reopened = SqliteFilesystemRepository(store.root)
    assert reopened.applied_migrations() == [1, 2, 3, 4]
    assert reopened.load_project("project-1").title == "Edited offline"
    assert reopened.load_project_revision("project-1", 1).title == "Example project"
    assert snapshot.read_bytes() == original
    assert reopened.get_project_owner("project-1") is None
    with pytest.raises(ProjectConflictError):
        OwnerScopedRepository(reopened, A).create_project(_project())
    assert reopened.get_project_owner("project-1") is None


def test_ownership_failure_cannot_publish_a_partially_owned_project(tmp_path):
    store = SqliteFilesystemRepository(tmp_path / "atomic")
    with sqlite3.connect(store.database_path) as connection:
        connection.execute(
            "CREATE TRIGGER fail_owner BEFORE INSERT ON project_owners "
            "BEGIN SELECT RAISE(ABORT, 'test ownership write failure'); END"
        )
    with pytest.raises(sqlite3.IntegrityError, match="ownership write failure"):
        OwnerScopedRepository(store, A).create_project(_project())
    assert store.list_projects() == []
    assert store.get_project_owner("project-1") is None
    assert not (store.projects_path / "project-1" / "revisions" / "1.json").exists()
