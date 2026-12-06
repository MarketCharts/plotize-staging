"""Hosted policy transport and provider metering; PostgreSQL owns admission."""

import os
from copy import copy
from datetime import datetime
from logging import getLogger
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, Request, Response
from psycopg import Error as PostgresError
from psycopg_pool import PoolTimeout
from pydantic import BaseModel

from datareel.project import ProjectSpec
from datareel.text_generation import ProviderRequestError, provider_cost_sink

from .dependencies import get_project_repository
from .errors import DataReelApiError
from .persistence import ProjectRepository

router = APIRouter(tags=["account"])
public_router = APIRouter(tags=["public"])

QUOTA_MESSAGES = {
    "project_quota": "Delete a saved project or switch plans before creating another.",
    "revision_quota": "Your saved revision limit is reached. Delete an unused project.",
    "storage_quota": "Free up private storage before uploading or exporting again.",
    "upload_quota": "Use smaller files for this import.",
    "mp4_options": "Choose a lower resolution, shorter duration or lower frame rate.",
    "png_options": "Choose a PNG width of 4096 pixels or less.",
    "ai_busy": "Too many AI requests are active or recent. Wait and try again.",
    "import_busy": "Too many imports are active or recent. Wait and try again.",
    "ai_duplicate": "This AI request has already run or is in progress. Reload.",
    "project_revision_conflict": "Reload the project before generating AI suggestions.",
    "ai_budget": "The AI spending limit is reached. Try again after the budget resets.",
    "render_attempts": "Too many recent export attempts. Try again later.",
    "account_suspended": "Account suspended. You can still access or delete your data.",
    "ai_disabled": "AI generation is temporarily unavailable.",
    "render_disabled": "Rendering is temporarily unavailable.",
}


def policy_error(sqlstate, category):
    """Use fixed public messages, never untrusted database exception text."""
    status = {"PZ403": 403, "PZ409": 409, "PZ429": 429, "PZ503": 503}[sqlstate]
    detail = QUOTA_MESSAGES.get(category)
    if detail is None and category in {
        "mp4_quota",
        "png_quota",
        "html_quota",
        "ai_title_quota",
        "ai_research_quota",
    }:
        detail = "No allowance remains for this action until your usage period resets."
    return DataReelApiError(
        status=status,
        code=category if detail else "entitlement_rejected",
        title="Action unavailable",
        detail=detail or "This action is not available.",
    )


class UsageAllowance(BaseModel):
    limit: int
    consumed: int
    reserved: int
    remaining: int


class VideoAllowance(BaseModel):
    short_edge: int
    long_edge: int
    duration: int
    fps: int
    watermark: bool


class PublicPlan(VideoAllowance):
    projects: int
    storage: int
    mp4: int
    png: int
    html: int
    ai_title: int
    ai_research: int


class PublicPlanCatalog(BaseModel):
    plans: dict[Literal["free", "pro"], PublicPlan]
    pro_monthly_cents: int | None
    checkout_enabled: bool


@public_router.get("/v1/public/plans", response_model=PublicPlanCatalog)
def public_plans(request: Request) -> PublicPlanCatalog:
    """Expose published limits without resolving a principal or customer account."""
    store = request.app.state.postgres_store
    billing = request.app.state.billing_config
    plans = {}
    if store is not None:
        try:
            with store.pool.connection() as connection:
                plans = connection.execute(
                    "SELECT plotize.public_plan_catalog() AS plans"
                ).fetchone()["plans"]
        except (PostgresError, PoolTimeout) as error:
            sqlstate = getattr(error, "sqlstate", None)
            reason = (
                "migration_required" if sqlstate == "42883" else "catalog_query_failed"
            )
            getLogger("datareel").warning(
                "public_plan_catalog_unavailable",
                extra={"reason": reason, "request_id": request.state.request_id},
            )
            raise DataReelApiError(
                status=503, code="plan_catalog_unavailable",
                title="Plans temporarily unavailable", detail="Try again shortly.",
            ) from None
    return PublicPlanCatalog(
        plans=plans,
        pro_monthly_cents=(
            billing.monthly_cents if billing.enabled and "pro" in plans else None
        ),
        checkout_enabled=billing.enabled and {"free", "pro"} <= plans.keys(),
    )


class AccountUsage(BaseModel):
    plan: Literal["free", "pro"]
    policy_version: int
    suspended: bool
    period_start: datetime
    reset_at: datetime
    usage: dict[str, UsageAllowance]
    video: VideoAllowance
    ai_enabled: bool
    render_enabled: bool


def fit_new_project_video_defaults(
    project: ProjectSpec, limits: VideoAllowance,
) -> ProjectSpec:
    """Fit a newly imported project without changing portable or saved snapshots."""
    export = project.export_settings
    scale = min(
        1.0,
        limits.short_edge / min(export.width, export.height),
        limits.long_edge / max(export.width, export.height),
    )
    settings = {
        "width": max(2, int(export.width * scale / 2) * 2),
        "height": max(2, int(export.height * scale / 2) * 2),
        "fps": min(export.fps, limits.fps),
        "video_duration_seconds": min(export.video_duration_seconds, limits.duration),
    }
    return project.model_copy(update={
        "export_settings": export.model_copy(update=settings),
        "design_profile": project.design_profile.model_copy(update=settings),
    })


class MeteredProvider:
    """Reserve per actual provider call, including separately budgeted recovery."""

    def __init__(self, repository, provider, project_id, revision, action_key):
        from datareel.text_generation import (
            HttpJsonResearchProvider,
            HttpJsonTextProvider,
            PerplexityAgentProvider,
        )

        self.repository = repository
        self.project_id, self.revision, self.action_key = (
            project_id,
            revision,
            action_key,
        )
        self.provider = provider
        if isinstance(
            provider,
            (
                HttpJsonTextProvider,
                HttpJsonResearchProvider,
                PerplexityAgentProvider,
            ),
        ):
            try:
                timeout = int(
                    os.environ.get("PLOTIZE_AI_PROVIDER_TIMEOUT_SECONDS", "180")
                )
            except ValueError:
                timeout = 0
            if not 1 <= timeout <= 180:
                raise policy_error("PZ503", "ai_disabled")
            self.provider = copy(provider)
            self.provider.timeout_seconds = min(provider.timeout_seconds, timeout)

    def __getattr__(self, name):
        return getattr(self.provider, name)

    def _invoke(self, kind, operation, *, recovery=False):
        identifier = f"ai_{uuid4().hex}"
        try:
            with self.repository._transaction() as connection:
                connection.execute(
                    "SELECT plotize.reserve_ai(%s,%s,%s,%s,%s,%s)",
                    (
                        identifier,
                        kind,
                        recovery,
                        self.project_id,
                        self.revision,
                        self.action_key,
                    ),
                )
        except DataReelApiError as error:
            if recovery:
                # Keep any valid primary events when optional recovery is denied.
                raise ProviderRequestError(error.detail) from None
            raise
        actual = None
        succeeded = False

        def receipt(micros):
            nonlocal actual
            actual = micros

        token = provider_cost_sink.set(receipt)
        try:
            result = operation()
            succeeded = True
            return result
        finally:
            provider_cost_sink.reset(token)
            with self.repository._transaction() as connection:
                connection.execute(
                    "SELECT plotize.finish_ai(%s,%s,%s)",
                    (identifier, succeeded, actual),
                )

    def generate(self, *args, **kwargs):
        return self._invoke("ai_title", lambda: self.provider.generate(*args, **kwargs))

    def research(self, *args, recovery_feedback=None, **kwargs):
        return self._invoke(
            "ai_research",
            lambda: self.provider.research(
                *args,
                **kwargs,
                **(
                    {"recovery_feedback": recovery_feedback}
                    if recovery_feedback
                    else {}
                ),
            ),
            recovery=recovery_feedback is not None,
        )


def require_pro(
    repository: ProjectRepository,
    *,
    hosted: bool,
    feature: Literal["research", "polymarket"],
) -> None:
    """Gate live services by verified hosted entitlements, never client input."""
    from .postgres import PostgresProjectRepository

    if not hosted:
        return
    if not isinstance(repository, PostgresProjectRepository):
        raise DataReelApiError(
            status=503, code="usage_unavailable", title="Plan unavailable",
            detail="Your plan could not be verified. Try again shortly.",
        )
    with repository._transaction() as connection:
        row = connection.execute("SELECT plotize.my_usage() AS usage").fetchone()
    data = row["usage"]
    if data["suspended"]:
        raise policy_error("PZ403", "account_suspended")
    if data["plan"] != "pro":
        label = "AI Research" if feature == "research" else "Live Polymarket imports"
        raise DataReelApiError(
            status=403, code="pro_required", title="Pro feature",
            detail=f"{label} is available on Pro.",
        )


def meter_provider(repository, provider, project_id, revision, action_key):
    from .postgres import PostgresProjectRepository

    if provider is not None and isinstance(repository, PostgresProjectRepository):
        return MeteredProvider(repository, provider, project_id, revision, action_key)
    return provider


@router.get("/v1/me/usage", response_model=AccountUsage)
def my_usage(
    repository: Annotated[ProjectRepository, Depends(get_project_repository)],
    response: Response,
) -> AccountUsage:
    from .postgres import PostgresProjectRepository

    if not isinstance(repository, PostgresProjectRepository):
        raise DataReelApiError(
            status=404,
            code="usage_unavailable",
            title="Usage unavailable",
            detail="Plan usage is only available in hosted mode.",
        )
    with repository._transaction() as connection:
        data = connection.execute("SELECT plotize.my_usage() AS usage").fetchone()
    response.headers["Cache-Control"] = "private, no-store"
    return AccountUsage.model_validate(data["usage"])
