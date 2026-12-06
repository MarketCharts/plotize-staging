"""Private object transport and real PostgreSQL owner/restart/lifecycle checks."""

import hashlib
from uuid import uuid4

import httpx
import pytest
from test_api_postgres import store as _postgres_fixture

from datareel.api.auth import Principal
from datareel.api.durable_imports import cleanup, load_session, persist_review
from datareel.api.errors import DataReelApiError
from datareel.api.private_storage import SupabaseObjects
from datareel.api.projects import _review_imported_datasets
from datareel.tabular import import_csv

store = _postgres_fixture


class MemoryObjects:
    key = staticmethod(SupabaseObjects.key)

    def __init__(self):
        self.data = {}

    def put(self, key, path):
        self.data[key] = path.read_bytes()

    def read(self, key, maximum):
        data = self.data[key]
        assert len(data) <= maximum
        yield data

    def delete(self, key):
        self.data.pop(key, None)


def test_transport_private_bucket_and_no_upsert(tmp_path):
    calls = []

    def serve(request):
        calls.append(request)
        if "/bucket/" in request.url.path:
            return httpx.Response(200, json={"public": False})
        return httpx.Response(200)

    adapter = SupabaseObjects(
        "https://fixture.supabase.co",
        "fake-service-only",
        transport=httpx.MockTransport(serve),
    )
    path = tmp_path / "raw.csv"
    path.write_bytes(b"a,b\r\n1,2\r\n")
    adapter.put(adapter.key(str(uuid4()), str(uuid4()), str(uuid4())), path)
    assert calls[-1].content == path.read_bytes()
    assert calls[-1].headers["x-upsert"] == "false"
    assert calls[-1].headers["Authorization"] == "Bearer fake-service-only"


def test_public_bucket_is_rejected_before_upload(tmp_path):
    adapter = SupabaseObjects(
        "https://fixture.supabase.co",
        "fake",
        transport=httpx.MockTransport(
            lambda _: httpx.Response(200, json={"public": True})
        ),
    )
    with pytest.raises(DataReelApiError):
        adapter.put("unused", tmp_path / "not-read")


def test_durable_review_two_owners_restart_and_cleanup(store, tmp_path):
    from types import SimpleNamespace

    a = store.for_principal(Principal(str(uuid4())))
    b = store.for_principal(Principal(str(uuid4())))
    objects = MemoryObjects()
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(private_objects=objects))
    )
    path = tmp_path / "input.csv"
    path.write_bytes(
        b"timestamp,value\n2026-01-01T00:00:00Z,1\n2026-01-02T00:00:00Z,2\n"
    )
    review = _review_imported_datasets([import_csv(path)], locators=["input.csv"])
    saved = persist_review(request, a, [path], ["input.csv"], review, "csv")
    restarted = store.for_principal(Principal(a.owner_id))
    assert load_session(restarted, saved.review_id)["review"]["datasets"]
    with pytest.raises(DataReelApiError) as error:
        load_session(b, saved.review_id)
    assert error.value.status == 404
    with a._transaction() as connection:
        row = connection.execute(
            "SELECT * FROM plotize.uploaded_files WHERE session_id=%s",
            (saved.review_id,),
        ).fetchone()
        assert row["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
        assert objects.data[row["object_key"]] == path.read_bytes()
        connection.execute(
            "UPDATE plotize.import_sessions SET status='rejected' WHERE session_id=%s",
            (saved.review_id,),
        )
    assert cleanup(b, objects) == 0
    assert cleanup(a, objects) == 1
    assert objects.data == {}
    assert cleanup(a, objects) == 0


def test_resume_commit_download_and_foreign_denial_across_apps(store):
    from fastapi.testclient import TestClient
    from test_api_postgres import hosted_settings

    from datareel.api.app import create_app
    from datareel.api.auth import get_principal

    owner = Principal(str(uuid4()))
    stranger = Principal(str(uuid4()))
    adapter = MemoryObjects()
    apps = [create_app(hosted_settings()), create_app(hosted_settings())]
    identity = [owner]
    for app in apps:
        app.state.private_objects = adapter
        app.dependency_overrides[get_principal] = lambda: identity[0]
    raw = b"timestamp,value\n2026-01-01T00:00:00Z,1\n2026-01-02T00:00:00Z,2\n"
    with TestClient(apps[0]) as a, TestClient(apps[1]) as b:
        reviewed = a.post(
            "/v1/import-reviews/csv", files={"file": ("prices.csv", raw, "text/csv")}
        )
        assert reviewed.status_code == 200, reviewed.text
        sid = reviewed.json()["review_id"]
        base = f"/v1/import-reviews/{sid}"
        assert b.get(base).status_code == 200
        file = b.get(base + "/files").json()[0]
        path = base + f"/files/{file['file_id']}/content"
        download = b.get(path)
        assert download.content == raw
        assert download.headers["content-disposition"].startswith("attachment")
        identity[0] = stranger
        assert b.get(base).status_code == 404
        assert b.get(path).status_code == 404
        identity[0] = owner
        selection = {
            "title": "Durable prices",
            "input_format": "single",
            "time_column": "timestamp",
            "value_columns": ["value"],
            "unit": "number",
        }
        created = b.post(base + "/project", json={"selection": selection})
        assert created.status_code == 200, created.text
        export = created.json()["project"]["export_settings"]
        assert (export["width"], export["height"]) == (720, 1280)
        again = a.post(base + "/project", json={"selection": selection})
        assert again.status_code == 200, again.text
        assert again.json()["project_id"] == created.json()["project_id"] == sid
        assert again.json()["project"] == created.json()["project"]
        assert (
            b.post(
                base + "/project", json={"selection": {**selection, "title": "Other"}}
            ).status_code
            == 409
        )


def test_unknown_content_length_is_bounded_before_json_parsing():
    from dataclasses import replace

    from fastapi.testclient import TestClient

    from datareel.api.app import create_app
    from datareel.api.config import load_api_settings

    app = create_app(replace(load_api_settings({}), max_total_upload_bytes=1))
    with TestClient(app) as client:
        response = client.post(
            "/v1/import-reviews/table",
            headers={"content-type": "application/json"},
            content=iter([b'{"text":"', b"x" * (1024 * 1024 + 2), b'"}']),
        )
        assert response.status_code == 413


def test_interrupted_object_upload_leaves_only_staging_metadata(store, tmp_path):
    from types import SimpleNamespace

    a = store.for_principal(Principal(str(uuid4())))

    class Interrupted(MemoryObjects):
        def put(self, key, path):
            super().put(key, path)
            raise DataReelApiError(
                status=503, code="fixture", title="Interrupted", detail="Retry"
            )

    adapter = Interrupted()
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(private_objects=adapter))
    )
    path = tmp_path / "data.csv"
    path.write_text("timestamp,value\n2026-01-01T00:00:00Z,1\n", encoding="utf-8")
    response = _review_imported_datasets([import_csv(path)], locators=["data.csv"])
    with pytest.raises(DataReelApiError):
        persist_review(request, a, [path], ["data.csv"], response, "csv")
    with a._transaction() as connection:
        row = connection.execute("SELECT * FROM plotize.import_sessions").fetchone()
        assert row["status"] == "staging"
        assert (
            connection.execute("SELECT status FROM plotize.uploaded_files").fetchone()[
                "status"
            ]
            == "staging"
        )
    with pytest.raises(DataReelApiError):
        load_session(a, row["session_id"])
