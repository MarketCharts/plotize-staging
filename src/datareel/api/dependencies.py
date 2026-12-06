"""Dependency injection for API access to verified Plotize core services."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Request

from datareel.contracts import public_contract_catalog
from datareel.text_generation import (
    ResearchProvider,
    TextGenerationProvider,
    ai_failure_message,
    configured_research_provider,
    configured_text_provider,
)

from .auth import PrincipalDependency
from .config import ApiSettings
from .errors import DataReelApiError
from .export_jobs import DeferredExportJobRunner, ExportJobRunner, LocalExportJobRunner
from .ownership import OwnerScopedRepository, OwnershipStore
from .persistence import ProjectRepository, SqliteFilesystemRepository


@dataclass(frozen=True)
class CoreServices:
    """Small read-only surface through which the API accesses the local core."""

    datareel_version: str
    contract_catalog_version: str


def build_core_services(settings: ApiSettings) -> CoreServices:
    """Build the default core-service dependency from frozen core contracts."""
    catalog = public_contract_catalog()
    return CoreServices(
        datareel_version=settings.datareel_version,
        contract_catalog_version=str(catalog["schema_version"]),
    )


def get_settings(request: Request) -> ApiSettings:
    """Return the immutable settings configured on this application instance."""
    return request.app.state.settings


def get_core_services(request: Request) -> CoreServices:
    """Return the core-service facade configured on this application instance."""
    return request.app.state.core_services


def _get_raw_project_repository(request: Request) -> ProjectRepository:
    """Trusted store capability for local access and background workers only."""
    repository = request.app.state.project_repository
    if repository is None:
        if request.app.state.settings.runtime_mode != "local":
            raise DataReelApiError(
                status=503, code="hosted_storage_required", title="Storage unavailable",
                detail="Hosted mode cannot use local project storage.",
            )
        repository = SqliteFilesystemRepository(request.app.state.settings.storage_root)
        request.app.state.project_repository = repository
    return repository


def get_project_repository(
    request: Request, principal: PrincipalDependency,
) -> ProjectRepository:
    """Never expose an unscoped store to a hosted request."""
    postgres_store = request.app.state.postgres_store
    if postgres_store is not None:
        return postgres_store.for_principal(principal)
    repository = _get_raw_project_repository(request)
    if request.app.state.settings.runtime_mode == "local":
        return repository
    if not isinstance(repository, OwnershipStore):
        raise DataReelApiError(
            status=503, code="ownership_store_required", title="Storage unavailable",
            detail="Hosted operations require ownership-capable storage.",
        )
    return OwnerScopedRepository(repository, principal)


def get_research_provider(request: Request) -> ResearchProvider | None:
    """Return an injected provider or the explicitly configured local adapter."""
    provider = request.app.state.research_provider
    try:
        return provider if provider is not None else configured_research_provider()
    except ValueError:
        raise DataReelApiError(
            status=503,
            code="ai_configuration_failed",
            title="AI configuration",
            detail=ai_failure_message("Provider configuration", research=True),
        ) from None


def get_text_provider(request: Request) -> TextGenerationProvider | None:
    """Return an injected title provider or the configured local adapter."""
    provider = request.app.state.text_provider
    try:
        return provider if provider is not None else configured_text_provider()
    except ValueError:
        raise DataReelApiError(
            status=503,
            code="ai_configuration_failed",
            title="AI configuration",
            detail=ai_failure_message("Provider configuration"),
        ) from None


def get_export_job_runner(request: Request) -> ExportJobRunner:
    """Return the configured queue boundary, defaulting to one local worker."""
    runner = request.app.state.export_job_runner
    if runner is None:
        if request.app.state.postgres_store is not None:
            # Creation is rejected by the scoped repository before submission.
            return DeferredExportJobRunner()
        repository = _get_raw_project_repository(request)
        if request.app.state.settings.export_execution_mode == "external":
            runner = DeferredExportJobRunner()
        else:
            runner = LocalExportJobRunner(
                repository,  # type: ignore[arg-type]
                stale_after_seconds=request.app.state.settings.export_stale_after_seconds,
            )
        request.app.state.export_job_runner = runner
    return runner
