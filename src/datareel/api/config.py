"""Configuration loading for the Plotize API application."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from os import environ
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from datareel import __version__, compatible_environment

API_VERSION = "1.0.0"


@dataclass(frozen=True)
class ApiSettings:
    """Runtime settings owned by the HTTP transport layer."""

    environment: str
    title: str
    api_version: str
    datareel_version: str
    openapi_url: str
    docs_url: str | None
    storage_root: Path = Path("datareel-api-storage")
    max_upload_bytes: int = 5 * 1024 * 1024
    max_total_upload_bytes: int = 20 * 1024 * 1024
    max_upload_files: int = 10
    max_table_characters: int = 1_000_000
    expensive_requests_per_minute: int = 20
    export_requests_per_minute: int = 10
    export_stale_after_seconds: int = 20 * 60
    export_execution_mode: Literal["in_process", "external"] = "in_process"
    premium_research_enabled: bool = False
    log_level: str = "INFO"
    runtime_mode: Literal["local", "hosted"] = "local"
    auth_issuer: str = ""
    auth_audience: str = "authenticated"
    auth_jwks_url: str = ""
    auth_jwks_cache_seconds: int = 300
    database_url: str = field(default="", repr=False)
    database_pool_size: int = 5
    hosted_render_enabled: bool = False
    storage_url: str = ""
    storage_service_key: str = field(default="", repr=False)
    staging_users: frozenset[str] = field(default_factory=frozenset, repr=False)

    def __post_init__(self) -> None:
        if self.runtime_mode not in {"local", "hosted"}:
            raise ValueError("PLOTIZE_RUNTIME_MODE must be 'local' or 'hosted'")
        if self.environment == "staging" and (
            self.runtime_mode != "hosted" or not self.staging_users or self.docs_url
        ):
            raise ValueError(
                "Staging requires hosted mode, approved UUIDs and docs off"
            )

    def validate_hosted_auth(self) -> None:
        """Hosted startup is never allowed to become an anonymous workspace."""
        if self.runtime_mode != "hosted":
            return
        issuer, jwks = urlsplit(self.auth_issuer), urlsplit(self.auth_jwks_url)
        valid_transport = issuer.scheme == "https" or (
            self.environment not in {"staging", "production"}
            and issuer.scheme == "http"
            and issuer.hostname in {"localhost", "127.0.0.1"}
        )
        if (
            not valid_transport or not issuer.netloc or issuer.username
            or issuer.password or issuer.query or issuer.fragment
            or issuer.path != "/auth/v1" or not self.auth_audience.strip()
            or jwks.scheme != issuer.scheme or jwks.netloc != issuer.netloc
            or jwks.path != "/auth/v1/.well-known/jwks.json"
            or jwks.query or jwks.fragment
            or not 30 <= self.auth_jwks_cache_seconds <= 600
        ):
            raise ValueError("Hosted mode requires a trusted issuer, audience and JWKS")


def load_api_settings(
    values: Mapping[str, str] | None = None,
) -> ApiSettings:
    """Load API settings from environment variables with local-safe defaults."""
    source = compatible_environment(environ if values is None else values)
    docs_enabled = source.get("PLOTIZE_API_DOCS_ENABLED", "true").lower()

    if docs_enabled not in {"true", "false"}:
        raise ValueError("PLOTIZE_API_DOCS_ENABLED must be 'true' or 'false'.")
    execution_mode = source.get("PLOTIZE_API_EXPORT_EXECUTION", "in_process")
    if execution_mode not in {"in_process", "external"}:
        raise ValueError(
            "PLOTIZE_API_EXPORT_EXECUTION must be 'in_process' or 'external'."
        )

    environment = source.get("PLOTIZE_API_ENVIRONMENT", "development")
    try:
        approved = frozenset(
            str(UUID(value.strip()))
            for value in source.get("PLOTIZE_STAGING_USER_IDS", "").split(",")
            if value.strip()
        ) if environment == "staging" else frozenset()
    except ValueError:
        raise ValueError("Staging user IDs must be Supabase user UUIDs") from None
    return ApiSettings(
        environment=environment,
        title=source.get("PLOTIZE_API_TITLE", "Plotize API"),
        api_version=API_VERSION,
        datareel_version=__version__,
        openapi_url="/v1/openapi.json",
        docs_url="/docs" if docs_enabled == "true" else None,
        storage_root=Path(
            source.get("PLOTIZE_API_STORAGE_ROOT", "datareel-api-storage")
        ),
        max_upload_bytes=_positive_integer(
            source, "PLOTIZE_API_MAX_UPLOAD_BYTES", 5 * 1024 * 1024
        ),
        max_total_upload_bytes=_positive_integer(
            source, "PLOTIZE_API_MAX_TOTAL_UPLOAD_BYTES", 20 * 1024 * 1024
        ),
        max_upload_files=_positive_integer(source, "PLOTIZE_API_MAX_UPLOAD_FILES", 10),
        max_table_characters=_positive_integer(
            source, "PLOTIZE_API_MAX_TABLE_CHARACTERS", 1_000_000
        ),
        expensive_requests_per_minute=_positive_integer(
            source, "PLOTIZE_API_EXPENSIVE_REQUESTS_PER_MINUTE", 20
        ),
        export_requests_per_minute=_positive_integer(
            source, "PLOTIZE_API_EXPORT_REQUESTS_PER_MINUTE", 10
        ),
        export_stale_after_seconds=_positive_integer(
            source, "PLOTIZE_API_EXPORT_STALE_AFTER_SECONDS", 20 * 60
        ),
        export_execution_mode=execution_mode,  # type: ignore[arg-type]
        premium_research_enabled=_boolean(
            source,
            "PLOTIZE_PREMIUM_RESEARCH_ENABLED",
            bool(
                source.get("PLOTIZE_PERPLEXITY_API_KEY")
                or source.get("PLOTIZE_RESEARCH_API_KEY")
            ),
        ),
        log_level=source.get("PLOTIZE_API_LOG_LEVEL", "INFO").upper(),
        runtime_mode=source.get("PLOTIZE_RUNTIME_MODE", "local"),
        auth_issuer=source.get("PLOTIZE_AUTH_ISSUER", ""),
        auth_audience=source.get("PLOTIZE_AUTH_AUDIENCE", "authenticated"),
        auth_jwks_url=source.get("PLOTIZE_AUTH_JWKS_URL", ""),
        auth_jwks_cache_seconds=_positive_integer(
            source, "PLOTIZE_AUTH_JWKS_CACHE_SECONDS", 300,
        ),
        database_url=source.get("PLOTIZE_DATABASE_URL", ""),
        hosted_render_enabled=_boolean(source, "PLOTIZE_HOSTED_RENDER_ENABLED", False),
        storage_url=source.get("PLOTIZE_STORAGE_URL", ""),
        storage_service_key=source.get("PLOTIZE_STORAGE_SERVICE_KEY", ""),
        database_pool_size=_positive_integer(source, "PLOTIZE_DATABASE_POOL_SIZE", 5),
        staging_users=approved,
    )


def _positive_integer(values: Mapping[str, str], name: str, default: int) -> int:
    value = values.get(name)
    if value is None:
        return default
    try:
        parsed = int(value)
    except ValueError as error:
        raise ValueError(f"{name} must be a positive integer.") from error
    if parsed <= 0:
        raise ValueError(f"{name} must be a positive integer.")
    return parsed


def _boolean(values: Mapping[str, str], name: str, default: bool) -> bool:
    value = values.get(name)
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized not in {"true", "false"}:
        raise ValueError(f"{name} must be 'true' or 'false'.")
    return normalized == "true"
