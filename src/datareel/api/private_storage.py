"""Server-only private Supabase objects; no public or signed URLs."""

from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

import httpx

from .errors import DataReelApiError

BUCKET = "plotize-private"


def unavailable() -> DataReelApiError:
    return DataReelApiError(
        status=503,
        code="private_storage_unavailable",
        title="File storage unavailable",
        detail="Private file storage is unavailable. Please try again.",
    )


class SupabaseObjects:
    """Trusted service credential, fixed bucket, generated UUID-only object keys."""

    def __init__(self, endpoint: str, secret: str, *, transport=None):
        parsed = urlsplit(endpoint)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or parsed.path not in ("", "/")
        ):
            raise ValueError("Storage requires an HTTPS project origin")
        if not secret:
            raise ValueError("Storage requires a server-only service credential")
        self.client = httpx.Client(
            base_url=endpoint.rstrip("/") + "/storage/v1/",
            headers={"apikey": secret, "Authorization": f"Bearer {secret}"},
            timeout=httpx.Timeout(30, connect=10),
            transport=transport,
            follow_redirects=False,
        )

    @staticmethod
    def key(owner: str, session: str, file: str) -> str:
        return f"{UUID(owner)}/imports/{UUID(session)}/{UUID(file)}"

    def close(self) -> None:
        self.client.close()

    def verify_private(self) -> None:
        try:
            response = self.client.get(f"bucket/{BUCKET}")
            if (
                response.status_code != 200
                or response.json().get("public") is not False
            ):
                raise unavailable()
        except (httpx.HTTPError, ValueError):
            raise unavailable() from None

    def put(self, key: str, path: Path) -> None:
        try:
            self.verify_private()
            with path.open("rb") as content:
                response = self.client.post(
                    f"object/{BUCKET}/{key}",
                    content=content,
                    headers={
                        "Content-Type": "application/octet-stream",
                        "x-upsert": "false",
                    },
                )
            if response.status_code not in (200, 201):
                raise unavailable()
        except httpx.HTTPError:
            raise unavailable() from None

    def read(self, key: str, maximum: int) -> Iterator[bytes]:
        try:
            self.verify_private()
            with self.client.stream(
                "GET", f"object/authenticated/{BUCKET}/{key}"
            ) as response:
                if response.status_code != 200:
                    raise unavailable()
                count = 0
                for chunk in response.iter_bytes(65536):
                    count += len(chunk)
                    if count > maximum:
                        raise unavailable()
                    yield chunk
        except httpx.HTTPError:
            raise unavailable() from None

    def delete(self, key: str) -> None:
        try:
            self.verify_private()
            response = self.client.request(
                "DELETE", f"object/{BUCKET}", json={"prefixes": [key]}
            )
            if response.status_code not in (200, 404):
                raise unavailable()
        except httpx.HTTPError:
            raise unavailable() from None

    def read_range(self, key: str, start: int, end: int, total: int) -> Iterator[bytes]:
        """Stream one verified byte range without downloading the entire video."""
        if not 0 <= start <= end < total:
            raise ValueError("Invalid object range")
        try:
            self.verify_private()
            with self.client.stream(
                "GET",
                f"object/authenticated/{BUCKET}/{key}",
                headers={"Range": f"bytes={start}-{end}"},
            ) as response:
                if (
                    response.status_code != 206
                    or response.headers.get("content-range")
                    != f"bytes {start}-{end}/{total}"
                ):
                    raise unavailable()
                count = 0
                for chunk in response.iter_bytes(65536):
                    count += len(chunk)
                    if count > end - start + 1:
                        raise unavailable()
                    yield chunk
                if count != end - start + 1:
                    raise unavailable()
        except httpx.HTTPError:
            raise unavailable() from None
