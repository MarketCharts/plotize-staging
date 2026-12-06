"""Private video seeking remains bounded and never trusts arbitrary object URLs."""

import httpx
import pytest

from datareel.api.errors import DataReelApiError
from datareel.api.exports import requested_range
from datareel.api.private_storage import SupabaseObjects


def test_renderer_release_is_read_after_environment_loading(monkeypatch):
    from datareel.api.hosted_jobs import renderer_version

    monkeypatch.setenv("PLOTIZE_RENDERER_VERSION", "fixture-release-2")
    assert renderer_version() == "fixture-release-2.layout9"
    monkeypatch.setenv("PLOTIZE_RENDERER_VERSION", "invalid release")
    with pytest.raises(ValueError):
        renderer_version()


@pytest.mark.parametrize(
    "value,expected",
    [
        (None, None),
        ("bytes=0-2", (0, 2)),
        ("bytes=4-", (4, 9)),
        ("bytes=-3", (7, 9)),
        ("bytes=0-100", (0, 9)),
    ],
)
def test_single_ranges(value, expected):
    assert requested_range(value, 10) == expected


@pytest.mark.parametrize(
    "value",
    [
        "bytes=-0",
        "bytes=-",
        "bytes=10-",
        "bytes=3-1",
        "bytes=0-1,3-4",
        "bytes=" + "9" * 100 + "-",
        "garbage",
    ],
)
def test_invalid_ranges_rejected(value):
    with pytest.raises(DataReelApiError) as error:
        requested_range(value, 10)
    assert error.value.status == 416


@pytest.mark.parametrize("correct", [True, False])
def test_private_storage_exact_range_and_no_full_object_download(correct):
    def serve(request):
        if "/bucket/" in request.url.path:
            return httpx.Response(200, json={"public": False})
        assert request.headers["range"] == "bytes=2-4"
        return httpx.Response(
            206 if correct else 200,
            content=b"234",
            headers={"Content-Range": "bytes 2-4/10"},
        )

    adapter = SupabaseObjects(
        "https://fixture.supabase.co",
        "fixture-only",
        transport=httpx.MockTransport(serve),
    )
    try:
        if correct:
            assert b"".join(adapter.read_range("generated-key", 2, 4, 10)) == b"234"
        else:
            with pytest.raises(DataReelApiError):
                list(adapter.read_range("generated-key", 2, 4, 10))
    finally:
        adapter.close()
