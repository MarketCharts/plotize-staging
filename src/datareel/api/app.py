"""Application factory for the minimal versioned Plotize HTTP API."""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from logging import Logger
from time import perf_counter
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from .auth import SupabaseJwtVerifier, get_principal, require_principal
from .billing import (
    BillingConfig,
    database_mode,
    stripe_client,
)
from .billing import (
    account_router as billing_router,
)
from .billing import (
    webhook_router as billing_webhook_router,
)
from .body_limits import ImportBodyLimit
from .config import ApiSettings, load_api_settings
from .dependencies import (
    CoreServices,
    build_core_services,
    get_core_services,
    get_settings,
)
from .durable_imports import design_uploads_router
from .durable_imports import router as durable_imports_router
from .entitlements import public_router as public_entitlements_router
from .entitlements import router as entitlements_router
from .errors import DataReelApiError, register_exception_handlers
from .export_jobs import ExportJobRunner
from .exports import router as exports_router
from .logging import configure_structured_logging
from .persistence import ProjectRepository
from .project_editing import router as project_editing_router
from .projects import preview_router, review_router
from .projects import router as projects_router
from .rate_limit import RequestRateLimiter
from .schemas import HealthResponse, VersionResponse

REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
SettingsDependency = Annotated[ApiSettings, Depends(get_settings)]
CoreServicesDependency = Annotated[CoreServices, Depends(get_core_services)]


def create_app(
    settings: ApiSettings | None = None,
    core_services: CoreServices | None = None,
    project_repository: ProjectRepository | None = None,
    polymarket_client: object | None = None,
    export_job_runner: ExportJobRunner | None = None,
    request_rate_limiter: RequestRateLimiter | None = None,
    research_provider: object | None = None,
    text_provider: object | None = None,
    billing_config: BillingConfig | None = None,
    stripe_api: object | None = None,
) -> FastAPI:
    """Create the API transport layer around the existing local core."""
    resolved_settings = settings or load_api_settings()
    resolved_settings.validate_hosted_auth()
    billing = billing_config or BillingConfig.from_env()
    billing.validate(resolved_settings.runtime_mode, resolved_settings.environment)
    resolved_services = core_services or build_core_services(resolved_settings)
    logger = configure_structured_logging(resolved_settings.log_level)
    postgres_store = None
    if resolved_settings.runtime_mode == "hosted" and project_repository is None:
        from .postgres import PostgresStore

        postgres_store = PostgresStore(
            resolved_settings.database_url,
            pool_size=resolved_settings.database_pool_size,
        )
    production = (
        resolved_settings.runtime_mode == "hosted"
        and resolved_settings.environment == "production"
    )
    staging = resolved_settings.environment == "staging"
    if billing.enabled or staging or (production and postgres_store is not None):
        if postgres_store is None:
            raise ValueError("Billing requires hosted PostgreSQL")
        try:
            mode = database_mode(postgres_store)
            if (
                (billing.enabled and mode != billing.mode)
                or (production and mode != "live")
                or (staging and mode not in {"off", "test"})
            ):
                raise ValueError(
                    "Billing environment does not match database authority"
                )
        except ValueError:
            postgres_store.close()
            raise

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        try:
            yield
        finally:
            if postgres_store is not None:
                postgres_store.close()
            adapter = getattr(_.state, "private_objects", None)
            if adapter is not None and hasattr(adapter, "close"):
                adapter.close()

    app = FastAPI(
        lifespan=lifespan,
        title=resolved_settings.title,
        version=resolved_settings.api_version,
        description=(
            "Versioned HTTP boundary around the verified local Plotize core. "
            "Project creation imports use the verified local Plotize core."
        ),
        openapi_url=resolved_settings.openapi_url,
        docs_url=resolved_settings.docs_url,
        redoc_url=None,
        openapi_tags=[
            {
                "name": "system",
                "description": "Service health and version compatibility metadata.",
            }
        ],
    )
    app.state.settings = resolved_settings
    app.add_middleware(
        ImportBodyLimit, maximum=resolved_settings.max_total_upload_bytes + 1024 * 1024
    )
    if resolved_settings.runtime_mode == "hosted":
        app.state.jwt_verifier = SupabaseJwtVerifier(resolved_settings)
    app.state.core_services = resolved_services
    app.state.project_repository = project_repository
    app.state.postgres_store = postgres_store
    app.state.polymarket_client = polymarket_client
    app.state.export_job_runner = export_job_runner
    app.state.request_rate_limiter = request_rate_limiter or RequestRateLimiter()
    app.state.research_provider = research_provider
    app.state.text_provider = text_provider
    app.state.billing_config = billing
    app.state.stripe_api = (
        stripe_api
        if stripe_api is not None
        else (stripe_client(billing) if billing.enabled else None)
    )
    register_exception_handlers(app)
    app.include_router(billing_webhook_router)
    app.include_router(public_entitlements_router)
    for router in (
        projects_router,
        review_router,
        preview_router,
        project_editing_router,
        exports_router,
        durable_imports_router,
        design_uploads_router,
        entitlements_router,
        billing_router,
    ):
        app.include_router(router, dependencies=[Depends(require_principal)])

    @app.middleware("http")
    async def assign_request_id(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        supplied_request_id = request.headers.get("X-Request-ID")
        request_id = (
            supplied_request_id
            if supplied_request_id and REQUEST_ID_PATTERN.fullmatch(supplied_request_id)
            else f"req_{uuid4().hex}"
        )
        request.state.request_id = request_id
        started = perf_counter()
        private_route = request.url.path.startswith(
            (
                "/v1/projects",
                "/v1/imports",
                "/v1/import-reviews",
                "/v1/jobs",
                "/v1/artifacts",
                "/v1/me",
                "/v1/billing",
            )
        )
        if (
            resolved_settings.runtime_mode == "hosted"
            and private_route
            and get_principal not in app.dependency_overrides
        ):
            # Authenticate before multipart/JSON parsing. Trusted test overrides
            # still exercise the same repository boundary through dependencies.
            try:
                request.state.verified_principal = await run_in_threadpool(
                    get_principal,
                    request,
                )
            except DataReelApiError as error:
                handler = app.exception_handlers[DataReelApiError]
                response = await handler(request, error)
                response.headers["X-Request-ID"] = request_id
                response.headers["Cache-Control"] = "private, no-store"
                _log_request(logger, request, response, request_id, started)
                return response
        limit = _request_limit(request, resolved_settings)
        if limit is not None:
            operation, maximum = limit
            client_key = (
                request.client.host if request.client is not None else "unknown"
            )
            limiter: RequestRateLimiter = request.app.state.request_rate_limiter
            if not limiter.allow(
                client_key=client_key,
                operation=operation,
                limit=maximum,
            ):
                response = JSONResponse(
                    status_code=429,
                    media_type="application/problem+json",
                    headers={"Retry-After": "60", "X-Request-ID": request_id},
                    content={
                        "type": "https://api.datareel.local/problems/rate_limited",
                        "title": "Too many expensive requests",
                        "status": 429,
                        "code": "rate_limited",
                        "detail": "Try this operation again in about one minute.",
                        "request_id": request_id,
                        "errors": [],
                    },
                )
                _log_request(logger, request, response, request_id, started)
                return response
        admission = None
        principal = getattr(request.state, "verified_principal", None)
        if (
            postgres_store is not None
            and principal is not None
            and _meter_import(request)
        ):
            repository = postgres_store.for_principal(principal)
            admission = uuid4()

            def import_slot(acquire: bool) -> None:
                with repository._transaction() as connection:
                    if acquire:
                        connection.execute(
                            "SELECT plotize.admit_import(%s)", (admission,)
                        )
                    else:
                        connection.execute(
                            "SELECT plotize.finish_import(%s)", (admission,)
                        )

            try:
                await run_in_threadpool(import_slot, True)
            except DataReelApiError as error:
                response = await app.exception_handlers[DataReelApiError](
                    request, error
                )
                response.headers["X-Request-ID"] = request_id
                response.headers["Cache-Control"] = "private, no-store"
                _log_request(logger, request, response, request_id, started)
                return response
        try:
            response = await call_next(request)
        finally:
            if admission is not None:
                from .persistence import ProjectRepositoryError

                try:
                    await run_in_threadpool(import_slot, False)
                except ProjectRepositoryError:
                    logger.warning("import_admission_release_deferred")
        response.headers["X-Request-ID"] = request_id
        if (
            request.method == "GET"
            and request.url.path == "/v1/public/plans"
            and response.status_code == 200
        ):
            # This route never resolves identity or varies the catalog by customer.
            response.headers["Cache-Control"] = "public, max-age=0, s-maxage=60"
        elif resolved_settings.runtime_mode == "hosted":
            response.headers["Cache-Control"] = "private, no-store"
            response.headers["Vary"] = "Authorization"
        _log_request(logger, request, response, request_id, started)
        return response

    @app.get("/v1/health", response_model=HealthResponse, tags=["system"])
    def health(
        app_settings: SettingsDependency,
        services: CoreServicesDependency,
    ) -> HealthResponse:
        """Return the bounded liveness state of the API process and core boundary."""
        return HealthResponse(
            status="ok",
            service="datareel-api",
            environment=app_settings.environment,
            datareel_version=services.datareel_version,
            contract_catalog_version=services.contract_catalog_version,
        )

    @app.get("/v1/ready", include_in_schema=False)
    def readiness(request: Request) -> Response:
        """Check startup dependencies without disclosing operational details."""
        from psycopg import Error
        from psycopg_pool import PoolTimeout

        ready = resolved_settings.runtime_mode == "local"
        store = request.app.state.postgres_store
        if store is not None:
            try:
                with store.pool.connection(timeout=2) as connection:
                    with connection.transaction():
                        connection.execute("SET LOCAL statement_timeout = '2s'")
                        connection.execute("SELECT plotize.public_plan_catalog()")
                ready = True
            except (Error, PoolTimeout):
                logger.warning("database_readiness_failed")
        return Response(status_code=204 if ready else 503, headers={
            "Cache-Control": "no-store",
        })

    @app.get("/v1/version", response_model=VersionResponse, tags=["system"])
    def version(
        app_settings: SettingsDependency,
        services: CoreServicesDependency,
    ) -> VersionResponse:
        """Return API and core contract versions for client compatibility checks."""
        return VersionResponse(
            api_version=app_settings.api_version,
            datareel_version=services.datareel_version,
            contract_catalog_version=services.contract_catalog_version,
        )

    return app


def _log_request(
    logger: Logger,
    request: Request,
    response: Response,
    request_id: str,
    started: float,
) -> None:
    logger.info(
        "request_completed",
        extra={
            "request_id": request_id,
            "method": request.method,
            "path": request.url.path,
            "status_code": response.status_code,
            "duration_ms": round((perf_counter() - started) * 1000, 2),
        },
    )


def _request_limit(request: Request, settings: ApiSettings) -> tuple[str, int] | None:
    """Limit only operations that can fetch, parse, render, or call a provider."""
    if request.method != "POST":
        return None
    path = request.url.path
    if (
        path
        in {
            "/v1/projects/csv",
            "/v1/projects/csv-files",
            "/v1/projects/table",
            "/v1/projects/polymarket",
            "/v1/projects/from-template",
            "/v1/import-reviews/csv",
            "/v1/import-reviews/csv-files",
            "/v1/import-reviews/table",
            "/v1/import-reviews/polymarket",
            "/v1/imports/polymarket/preview",
        }
        or path.endswith("/text-generations")
        or path.endswith("/research-highlights:discover")
        or path.endswith("/design-images")
    ):
        return "import-or-text", settings.expensive_requests_per_minute
    if path.endswith("/exports"):
        return "export", settings.export_requests_per_minute
    if path in {"/v1/billing/checkout", "/v1/billing/portal"}:
        return "billing", 30
    return None


def _meter_import(request: Request) -> bool:
    if request.method != "POST":
        return False
    path = request.url.path.rstrip("/")
    return (
        path == "/v1/imports/polymarket/preview"
        or (path.startswith("/v1/projects/") and path.endswith("/design-images"))
        or (
            path.startswith("/v1/import-reviews/")
            and path.rsplit("/", 1)[-1]
            in {"csv", "csv-files", "table", "polymarket", "project"}
        )
        or path
        in {
            "/v1/projects/csv",
            "/v1/projects/csv-files",
            "/v1/projects/table",
            "/v1/projects/polymarket",
        }
    )
