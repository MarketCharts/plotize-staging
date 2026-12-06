"""Real SQL worker capabilities, claims, fencing, owner scope and render smoke."""

import os
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

import psycopg
import pytest
from test_api_postgres import store as _store
from test_private_imports import MemoryObjects
from test_project_highlights import _project

from datareel.api.auth import Principal
from datareel.api.hosted_jobs import WorkerQueue
from datareel.api.hosted_worker import (
    HostedWorker,
    child_environment,
    worker_database_url,
)
from datareel.api.persistence import ProjectNotFoundError
from datareel.api.render_child import RenderChildExit
from datareel.project_workflow import set_project_chart

store = _store


@pytest.mark.parametrize(
    "host,user",
    [
        ("db.fixture.supabase.co", "plotize_worker"),
        ("aws-0-example.pooler.supabase.com", "plotize_worker.fixture"),
    ],
)
def test_worker_accepts_direct_or_qualified_pooler_dsn(monkeypatch, host, user):
    url = f"postgresql://{user}:fixture-only@{host}:5432/postgres"
    monkeypatch.setenv("PLOTIZE_WORKER_DATABASE_URL", url)
    assert worker_database_url() == url


def test_worker_explains_unqualified_pooler_dsn_without_secrets(monkeypatch):
    monkeypatch.setenv(
        "PLOTIZE_WORKER_DATABASE_URL",
        "postgresql://plotize_worker:fixture-only@aws-0-example.pooler.supabase.com/postgres",
    )
    with pytest.raises(SystemExit, match=r"plotize_worker\.<project-ref>") as error:
        worker_database_url()
    assert "fixture-only" not in str(error.value)
    assert "aws-0-example" not in str(error.value)


def test_worker_logs_category_without_releasing_child_output(monkeypatch, capsys):
    calls = []
    cleaned = []

    class Queue:
        def call(self, *args):
            calls.append(args)

    class FailedChild:
        returncode = RenderChildExit.RENDER_INPUT_REJECTED.value

        def poll(self):
            return self.returncode

    def popen(*args, **kwargs):
        kwargs["stderr"].write(
            b"synthetic private source text and file path\n"
            b"PLOTIZE_INPUT_ISSUES=visual_spec.time_axis:custom\n"
        )
        kwargs["stderr"].flush()
        return FailedChild()

    monkeypatch.setattr("datareel.api.hosted_worker.subprocess.Popen", popen)
    monkeypatch.setattr("datareel.api.hosted_worker.stop_process", cleaned.append)
    spec = _project().model_dump(mode="json", by_alias=True)
    options = {**spec["export_settings"], "watermark": False}
    options.pop("renderer_path")
    HostedWorker(Queue(), None).run({
        "fence": str(uuid4()), "job_id": "job_fixture", "spec": spec,
        "export_format": "mp4", "options": options,
    })
    logs = capsys.readouterr().out
    assert "job_fixture; stage=run_renderer; code=render_input_rejected" in logs
    assert "child_exit=31" in logs
    assert "input_issues=visual_spec.time_axis:custom" in logs
    assert "private source text" not in logs
    assert len(cleaned) == 1 and isinstance(cleaned[0], FailedChild)
    assert calls[-1][0] == "finish_render"
    assert calls[-1][-2] is False


@pytest.fixture
def queue(store):
    # Credentials are disposable fixture credentials, never a cloud database.
    return WorkerQueue(
        "postgresql://plotize_worker:phase6-worker-test-only@127.0.0.1:55432/plotize_phase4_test"
    )


def test_worker_has_rpc_only_capability(queue):
    with queue.connect() as connection:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            connection.execute("SELECT * FROM plotize.project_revisions")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            connection.execute("SELECT * FROM plotize.render_jobs")


def test_atomic_claim_recovery_fencing_cancel_and_owner_isolation(store, queue):
    a = store.for_principal(Principal(str(uuid4())))
    b = store.for_principal(Principal(str(uuid4())))
    project = _project()
    a.create_project(project)
    try:
        job, created = a.create_or_get_export_job(
            project_id=project.project_id, project_revision=1, export_format="png"
        )
        again, created_again = a.create_or_get_export_job(
            project_id=project.project_id, project_revision=1, export_format="png"
        )
        assert created and not created_again and job.job_id == again.job_id
        with pytest.raises(ProjectNotFoundError):
            b.get_export_job(job.job_id)
        with pytest.raises(ProjectNotFoundError):
            b.cancel_export_job(job.job_id)
        worker = uuid4()
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda _: queue.claim(worker), range(2)))
        claims = [r for r in results if r and r["job_id"] == job.job_id]
        assert len(claims) == 1
        old = claims[0]
        assert queue.call("renew_render", job.job_id, worker, UUID(old["fence"]))
        admin = os.environ["PLOTIZE_TEST_POSTGRES_ADMIN_URL"]
        with psycopg.connect(admin) as connection:
            connection.execute(
                "UPDATE plotize.render_jobs SET lease_until=now()-interval '1 second' "
                "WHERE job_id=%s",
                (job.job_id,),
            )
        newer = queue.claim(worker)
        assert newer["job_id"] == job.job_id and newer["attempts"] == 2
        assert not queue.call(
            "finish_render", job.job_id, worker, UUID(old["fence"]), None, False, 1.0
        )
        a.cancel_export_job(job.job_id)
        assert not queue.call("renew_render", job.job_id, worker, UUID(newer["fence"]))
        assert a.get_export_job(job.job_id).status == "cancelled"
    finally:
        a.delete_project(project.project_id)


@pytest.mark.parametrize("kind", ["line", "bar", "pie", "donut"])
def test_saved_revision_real_png_worker_and_private_artifact(
    store, queue, kind, monkeypatch,
):
    a = store.for_principal(Principal(str(uuid4())))
    b = store.for_principal(Principal(str(uuid4())))
    project = set_project_chart(_project(), kind)
    a.create_project(project)
    try:
        job, _ = a.create_or_get_export_job(
            project_id=project.project_id, project_revision=1, export_format="png"
        )
        objects = MemoryObjects()
        worker = HostedWorker(queue, objects, timeout=60)
        assert worker.run_next("preview")
        result = a.get_export_job(job.job_id)
        assert result.status == "succeeded", result
        artifact = a.get_artifact(result.artifact_id)
        assert artifact.current_renderer
        assert objects.data[artifact.object_key].startswith(b"\x89PNG")
        with pytest.raises(ProjectNotFoundError):
            b.get_artifact(artifact.artifact_id)
        cached, created = a.create_or_get_export_job(
            project_id=project.project_id, project_revision=1, export_format="png"
        )
        assert not created and cached.artifact_id == artifact.artifact_id
        if kind == "line":
            with monkeypatch.context() as release:
                release.setenv("PLOTIZE_RENDERER_VERSION", "next-release")
                assert not a.get_artifact(artifact.artifact_id).current_renderer
                replacement, created = a.create_or_get_export_job(
                    project_id=project.project_id,
                    project_revision=1,
                    export_format="png",
                )
                assert created and replacement.job_id != job.job_id
                a.cancel_export_job(replacement.job_id)
    finally:
        a.delete_project(project.project_id)


def test_hosted_background_uses_project_scoped_bytes_and_quota(store, queue):
    from dataclasses import replace
    from io import BytesIO

    from fastapi.testclient import TestClient
    from PIL import Image
    from test_api_postgres import hosted_settings
    from test_design_images import image_bytes

    from datareel.api.app import create_app
    from datareel.api.auth import get_principal

    a = store.for_principal(Principal(str(uuid4())))
    b = store.for_principal(Principal(str(uuid4())))
    project, foreign = _project(), _project()
    a.create_project(project)
    b.create_project(foreign)
    objects = MemoryObjects()
    app = create_app(settings=replace(hosted_settings(), hosted_render_enabled=True))
    app.state.private_objects = objects
    identity = [Principal(a.owner_id)]
    app.dependency_overrides[get_principal] = lambda: identity[0]
    path = f"/v1/projects/{project.project_id}"
    try:
        with TestClient(app) as client:
            def upload(url):
                return client.post(
                    url + "/design-images",
                    files={"file": ("photo.png", image_bytes(), "image/png")},
                )

            response = upload(path)
            assert response.status_code == 200, response.text
            ref = response.json()
            stored_bytes = sum(len(data) for data in objects.data.values())
            usage = client.get("/v1/me/usage").json()["usage"]["storage"]
            assert usage["consumed"] == stored_bytes
            design = {"background_image": {"asset": ref}, "expected_revision": 1}
            assert client.put(path + "/design", json=design).status_code == 200
            identity[0] = Principal(b.owner_id)
            assert upload(path).status_code == 404
            foreign_path = f"/v1/projects/{foreign.project_id}/design"
            assert client.put(foreign_path, json=design).status_code == 422
            snapshot = foreign.model_dump(mode="json", by_alias=True)
            snapshot["design_profile"]["background_image"] = {"asset": ref}
            saved = client.put(
                f"/v1/projects/{foreign.project_id}",
                json={"expected_revision": 1, "project": snapshot},
            )
            assert saved.json()["code"] == "design_image_unavailable"
            identity[0] = Principal(a.owner_id)
            job, _ = a.create_or_get_export_job(
                project_id=project.project_id, project_revision=2, export_format="png"
            )
            denied = queue.call("render_background_image", job.job_id, uuid4(), uuid4())
            assert denied is None
            assert HostedWorker(queue, objects, timeout=60).run_next("preview")
            result = a.get_export_job(job.job_id)
            assert result.status == "succeeded", result
            rendered = a.get_artifact(result.artifact_id)
            with Image.open(BytesIO(objects.data[rendered.object_key])) as image:
                assert image.getpixel((0, 0))[:3] == (40, 90, 130)
            target = project.selected_series[0].source
            icon = {"asset": ref, "shape": "rounded"}
            revised = client.put(path + "/design", json={
                "expected_revision": 2, "background_image": None,
                "series_icons": {target: icon},
            })
            assert revised.status_code == 200, revised.text
            job, _ = a.create_or_get_export_job(
                project_id=project.project_id, project_revision=3, export_format="png"
            )
            assert queue.call(
                "render_design_image", job.job_id, uuid4(), uuid4(), ref["asset_id"],
            ) is None
            assert HostedWorker(queue, objects, timeout=60).run_next("preview")
            assert a.get_export_job(job.job_id).status == "succeeded"
    finally:
        a.delete_project(project.project_id)
        b.delete_project(foreign.project_id)


def test_renderer_environment_contains_no_backend_credentials(monkeypatch, tmp_path):
    for key in (
        "PLOTIZE_STORAGE_SERVICE_KEY",
        "PLOTIZE_DATABASE_URL",
        "STRIPE_SECRET_KEY",
        "GEMINI_API_KEY",
    ):
        monkeypatch.setenv(key, "secret")
    env = child_environment(tmp_path)
    assert not any("KEY" in key or "DATABASE" in key or "SECRET" in key for key in env)


def test_reserved_preview_slot_and_renewed_deadline(store, queue):
    a = store.for_principal(Principal(str(uuid4())))
    project = _project()
    project = project.model_copy(
        update={
            "export_settings": project.export_settings.model_copy(
                update={"width": 720, "height": 1280}
            )
        }
    )
    a.create_project(project)
    admin = os.environ["PLOTIZE_TEST_POSTGRES_ADMIN_URL"]
    try:
        with psycopg.connect(admin) as connection:
            connection.execute("UPDATE plotize.render_limits SET concurrency=2")
        for kind in ("html", "mp4", "png"):
            a.create_or_get_export_job(
                project_id=project.project_id, project_revision=1, export_format=kind
            )
        worker = uuid4()
        video = queue.claim(worker, "export")
        assert video and video["export_format"] != "png"
        assert queue.claim(worker, "export") is None
        preview = queue.claim(worker, "preview")
        assert preview and preview["export_format"] == "png"
        for _ in range(3):
            assert queue.call(
                "renew_render", video["job_id"], worker, UUID(video["fence"])
            )
        with psycopg.connect(admin) as connection:
            state = connection.execute(
                "SELECT deadline,lease_until,attempts FROM plotize.render_jobs "
                "WHERE job_id=%s",
                (video["job_id"],),
            ).fetchone()
        assert state[0] >= state[1] and state[2] == 1
    finally:
        a.delete_project(project.project_id)
        with psycopg.connect(admin) as connection:
            connection.execute("UPDATE plotize.render_limits SET concurrency=4")


def test_html_artifact_download_and_foreign_api_denial(store, queue):
    from dataclasses import replace

    from fastapi.testclient import TestClient
    from test_api_postgres import hosted_settings

    from datareel.api.app import create_app
    from datareel.api.auth import get_principal

    a = store.for_principal(Principal(str(uuid4())))
    project = _project()
    a.create_project(project)
    app = create_app(settings=replace(hosted_settings(), hosted_render_enabled=True))
    storage = MemoryObjects()
    app.state.private_objects = storage
    identity = [Principal(a.owner_id)]
    app.dependency_overrides[get_principal] = lambda: identity[0]
    try:
        with TestClient(app) as client:
            response = client.post(
                f"/v1/projects/{project.project_id}/exports",
                json={"expected_revision": 1, "format": "html"},
            )
            assert response.status_code == 202, response.text
            job_id = response.json()["job_id"]
            assert HostedWorker(queue, storage, timeout=60).run_next("export")
            result = client.get(f"/v1/jobs/{job_id}").json()
            assert result["status"] == "succeeded"
            url = f"/v1/artifacts/{result['artifact_id']}"
            content = client.get(url + "/content")
            assert content.status_code == 200
            assert content.headers["content-disposition"].startswith("attachment;")
            assert content.headers["cache-control"] == "private, no-store"
            assert content.headers["content-security-policy"] == "sandbox"
            identity[0] = Principal(str(uuid4()))
            for path in (url, url + "/content", f"/v1/jobs/{job_id}"):
                assert client.get(path).status_code == 404
            assert client.post(f"/v1/jobs/{job_id}:cancel").status_code == 404
    finally:
        a.delete_project(project.project_id)


def test_failed_upload_is_not_published_and_retry_is_bounded(store, queue):
    from datareel.api.errors import DataReelApiError

    a = store.for_principal(Principal(str(uuid4())))
    project = _project()
    a.create_project(project)

    class FailedStorage(MemoryObjects):
        def put(self, key, path):
            raise DataReelApiError(
                status=503, code="fixture", title="Offline", detail="Offline"
            )

    try:
        job, _ = a.create_or_get_export_job(
            project_id=project.project_id, project_revision=1, export_format="html"
        )
        worker = HostedWorker(queue, FailedStorage(), timeout=60)
        for _ in range(3):
            assert worker.run_next("export")
        assert a.get_export_job(job.job_id).status == "failed"
        assert a.list_artifacts(project.project_id) == []
    finally:
        a.delete_project(project.project_id)


@pytest.mark.e2e
def test_real_mp4_from_saved_postgres_revision(store, queue, tmp_path):
    import shutil
    import subprocess
    from dataclasses import replace

    from fastapi.testclient import TestClient
    from PIL import Image
    from test_api_postgres import hosted_settings

    from datareel.api.app import create_app
    from datareel.api.auth import get_principal

    a = store.for_principal(Principal(str(uuid4())))
    project = _project()
    project = project.model_copy(
        update={
            "export_settings": project.export_settings.model_copy(
                update={
                    "width": 360,
                    "height": 640,
                    "fps": 10,
                    "video_duration_seconds": 2,
                }
            ),
            "design_profile": project.design_profile.model_copy(
                update={"video_duration_seconds": 2}
            ),
        }
    )
    a.create_project(project)
    try:
        job, _ = a.create_or_get_export_job(
            project_id=project.project_id, project_revision=1, export_format="mp4"
        )

        class RangedObjects(MemoryObjects):
            def read_range(self, key, start, end, total):
                assert len(self.data[key]) == total
                yield self.data[key][start : end + 1]

        storage = RangedObjects()
        assert HostedWorker(queue, storage, timeout=180).run_next("export")
        result = a.get_export_job(job.job_id)
        assert result.status == "succeeded", result
        assert (
            storage.data[a.get_artifact(result.artifact_id).object_key][4:8] == b"ftyp"
        )
        if ffmpeg := shutil.which("ffmpeg"):
            video = tmp_path / "free.mp4"
            video.write_bytes(
                storage.data[a.get_artifact(result.artifact_id).object_key]
            )
            frame = tmp_path / "watermarked-frame.png"
            subprocess.run(
                [ffmpeg, "-v", "error", "-i", str(video), "-frames:v", "1", str(frame)],
                check=True,
                timeout=30,
            )
            with Image.open(frame) as image:
                pixels = image.convert("RGB").crop((294, 608, 347, 627))
                assert sum(max(rgb) < 80 for rgb in pixels.get_flattened_data()) > 100
        app = create_app(
            settings=replace(hosted_settings(), hosted_render_enabled=True)
        )
        app.state.private_objects = storage
        identity = [Principal(a.owner_id)]
        app.dependency_overrides[get_principal] = lambda: identity[0]
        with TestClient(app) as client:
            url = f"/v1/artifacts/{result.artifact_id}/content"
            response = client.get(url, headers={"Range": "bytes=4-7"})
            assert response.status_code == 206
            assert response.content == b"ftyp"
            assert response.headers["accept-ranges"] == "bytes"
            assert response.headers["cache-control"] == "private, no-store"
            identity[0] = Principal(str(uuid4()))
            assert client.get(url, headers={"Range": "bytes=4-7"}).status_code == 404
    finally:
        a.delete_project(project.project_id)
