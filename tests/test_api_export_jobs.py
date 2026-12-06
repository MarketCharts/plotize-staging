"""Tests for durable local PNG, HTML, and MP4 export-job orchestration."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from datareel.api.app import create_app
from datareel.api.config import ApiSettings
from datareel.api.export_jobs import LocalExportJobRunner
from datareel.api.persistence import SqliteFilesystemRepository
from datareel.project_exports import ProjectExportError, RenderProcessResult

FIXTURES = Path(__file__).parent / "fixtures"


class RecordingRunner:
    def __init__(self) -> None:
        self.submitted: list[str] = []

    def submit(self, job_id: str) -> None:
        self.submitted.append(job_id)


def _client(
    tmp_path: Path,
) -> tuple[TestClient, SqliteFilesystemRepository, RecordingRunner]:
    settings = ApiSettings(
        environment="test",
        title="Plotize API test",
        api_version="1.0.0",
        datareel_version="0.1.0",
        openapi_url="/v1/openapi.json",
        docs_url=None,
        storage_root=tmp_path / "storage",
    )
    repository = SqliteFilesystemRepository(settings.storage_root)
    runner = RecordingRunner()
    return (
        TestClient(
            create_app(
                settings=settings,
                project_repository=repository,
                export_job_runner=runner,
            )
        ),
        repository,
        runner,
    )


def _chart_project(client: TestClient) -> tuple[str, int]:
    created = client.post(
        "/v1/projects/csv",
        data={
            "options": json.dumps(
                {
                    "title": "Model shares",
                    "input_format": "wide",
                    "time_column": "timestamp",
                    "value_columns": ["OpenAI", "Anthropic", "Google"],
                    "unit": "percent",
                }
            )
        },
        files={
            "file": (
                "models.csv",
                (FIXTURES / "csv_multi_wide.csv").read_bytes(),
                "text/csv",
            )
        },
    )
    assert created.status_code == 201
    payload = created.json()
    chart = client.put(
        f"/v1/projects/{payload['project_id']}/chart",
        json={"expected_revision": payload["revision"], "chart_type": "bar"},
    )
    assert chart.status_code == 200
    return payload["project_id"], chart.json()["revision"]


def test_export_job_is_deduplicated_then_completed_with_artifact(
    tmp_path: Path, monkeypatch
) -> None:
    client, repository, recording_runner = _client(tmp_path)
    project_id, revision = _chart_project(client)

    first = client.post(
        f"/v1/projects/{project_id}/exports",
        json={"expected_revision": revision, "format": "png"},
    )
    duplicate = client.post(
        f"/v1/projects/{project_id}/exports",
        json={"expected_revision": revision, "format": "png"},
    )

    assert first.status_code == 202
    assert duplicate.status_code == 202
    assert first.json()["status"] == "queued"
    assert duplicate.json()["job_id"] == first.json()["job_id"]
    assert recording_runner.submitted == [first.json()["job_id"]]

    def render_png(project, *, output_path, export_format, renderer_path=None) -> Path:
        assert export_format == "png"
        output_path.write_bytes(b"png-output")
        return output_path

    monkeypatch.setattr("datareel.api.export_jobs.export_project", render_png)
    LocalExportJobRunner(repository).run(first.json()["job_id"])

    inspected = client.get(f"/v1/jobs/{first.json()['job_id']}")

    assert inspected.status_code == 200
    assert inspected.json()["status"] == "succeeded"
    assert inspected.json()["artifact_id"]
    assert inspected.json()["exit_code"] == 0
    stored = repository.get_export_job(first.json()["job_id"])
    assert stored.artifact_path is not None
    assert stored.artifact_path.read_bytes() == b"png-output"
    artifact_id = inspected.json()["artifact_id"]
    listed = client.get(f"/v1/projects/{project_id}/artifacts")
    metadata = client.get(f"/v1/artifacts/{artifact_id}")
    content = client.get(f"/v1/artifacts/{artifact_id}/content")

    assert listed.status_code == 200
    assert listed.json()[0]["artifact_id"] == artifact_id
    assert "path" not in metadata.json()
    assert content.status_code == 200
    assert content.headers["content-type"].startswith("image/png")
    assert content.content == b"png-output"


def test_mp4_failure_captures_remotion_process_diagnostics(
    tmp_path: Path, monkeypatch
) -> None:
    client, repository, _ = _client(tmp_path)
    project_id, revision = _chart_project(client)
    response = client.post(
        f"/v1/projects/{project_id}/exports",
        json={"expected_revision": revision, "format": "mp4"},
    )
    job_id = response.json()["job_id"]

    def fail_render(*_args, **_kwargs) -> RenderProcessResult:
        raise ProjectExportError(
            "Remotion rendering failed: missing codec",
            stdout="renderer standard output",
            stderr="missing codec",
            exit_code=9,
        )

    monkeypatch.setattr("datareel.api.export_jobs.render_project_mp4", fail_render)
    LocalExportJobRunner(repository).run(job_id)

    job = client.get(f"/v1/jobs/{job_id}").json()

    assert job["status"] == "failed"
    assert job["stdout"] == "renderer standard output"
    assert job["stderr"] == "missing codec"
    assert job["exit_code"] == 9
    assert job["error_code"] == "export_failed"


def test_queued_export_can_be_cancelled_without_execution(tmp_path: Path) -> None:
    client, repository, _ = _client(tmp_path)
    project_id, revision = _chart_project(client)
    created = client.post(
        f"/v1/projects/{project_id}/exports",
        json={"expected_revision": revision, "format": "html"},
    )
    job_id = created.json()["job_id"]

    cancelled = client.post(f"/v1/jobs/{job_id}:cancel")
    LocalExportJobRunner(repository).run(job_id)

    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert client.get(f"/v1/jobs/{job_id}").json()["status"] == "cancelled"


def test_external_worker_mode_leaves_jobs_queued_for_atomic_claim(
    tmp_path: Path,
) -> None:
    settings = ApiSettings(
        environment="test",
        title="Plotize API test",
        api_version="1.0.0",
        datareel_version="0.1.0",
        openapi_url="/v1/openapi.json",
        docs_url=None,
        storage_root=tmp_path / "storage",
        export_execution_mode="external",
    )
    repository = SqliteFilesystemRepository(settings.storage_root)
    client = TestClient(create_app(settings=settings, project_repository=repository))
    project_id, revision = _chart_project(client)

    response = client.post(
        f"/v1/projects/{project_id}/exports",
        json={"expected_revision": revision, "format": "png"},
    )
    claimed = repository.claim_next_export_job()

    assert response.status_code == 202
    assert response.json()["status"] == "queued"
    assert claimed is not None
    assert claimed.job_id == response.json()["job_id"]
    assert repository.claim_next_export_job() is None


def test_export_rejects_project_without_selected_chart(tmp_path: Path) -> None:
    client, _, runner = _client(tmp_path)
    created = client.post(
        "/v1/projects/csv",
        data={
            "options": json.dumps(
                {
                    "title": "Unconfigured chart",
                    "input_format": "wide",
                    "time_column": "timestamp",
                    "value_columns": ["OpenAI", "Anthropic", "Google"],
                    "unit": "percent",
                }
            )
        },
        files={
            "file": (
                "models.csv",
                (FIXTURES / "csv_multi_wide.csv").read_bytes(),
                "text/csv",
            )
        },
    )

    response = client.post(
        f"/v1/projects/{created.json()['project_id']}/exports",
        json={"expected_revision": created.json()["revision"], "format": "png"},
    )

    assert response.status_code == 422
    assert response.json()["code"] == "export_request_invalid"
    assert "Select a chart" in response.json()["detail"]
    assert runner.submitted == []


def test_mp4_with_transparent_background_is_rejected_before_queueing(tmp_path: Path):
    client, _, runner = _client(tmp_path)
    project_id, revision = _chart_project(client)
    design = client.put(
        f"/v1/projects/{project_id}/design",
        json={"expected_revision": revision, "transparent_background": True},
    )
    assert design.status_code == 200
    response = client.post(
        f"/v1/projects/{project_id}/exports",
        json={"expected_revision": design.json()["revision"], "format": "mp4"},
    )
    assert response.status_code == 422
    assert response.json()["code"] == "mp4_transparency_unsupported"
    assert runner.submitted == []


def test_stale_running_export_is_recovered_before_new_work(tmp_path: Path) -> None:
    client, repository, _ = _client(tmp_path)
    project_id, revision = _chart_project(client)
    created = client.post(
        f"/v1/projects/{project_id}/exports",
        json={"expected_revision": revision, "format": "png"},
    )
    job_id = created.json()["job_id"]
    assert repository.claim_export_job(job_id) is not None

    recovered = repository.recover_stale_export_jobs(
        datetime.now(UTC) + timedelta(seconds=1)
    )

    job = client.get(f"/v1/jobs/{job_id}").json()
    assert recovered == 1
    assert job["status"] == "failed"
    assert job["error_code"] == "export_job_stale"
    assert "Retry" in job["error_message"]
