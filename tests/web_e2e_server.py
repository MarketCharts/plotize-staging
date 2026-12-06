"""Fixture-only FastAPI process used by the Playwright workflow suite."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from datareel import environment_value
from datareel.api.app import create_app
from datareel.api.config import ApiSettings
from datareel.api.export_jobs import load_local_design_images
from datareel.api.persistence import SqliteFilesystemRepository
from datareel.design_images import design_image_scope
from datareel.models import (
    EventInfo,
    MarketInfo,
    OutcomeInfo,
    PriceSeries,
    TimeSeriesPoint,
)
from datareel.project_exports import ProjectExportError, export_project
from datareel.research_events import (
    AgentResearchEvent,
    AgentResearchEvidence,
    AgentResearchSource,
    AutonomousResearchResponse,
    ResearchAgentResponse,
    adapt_research_agent_response,
)
from datareel.text_generation import ProviderTextOptionSet
from tests.agent_response import research_choice_response

_visual_storage = (
    TemporaryDirectory(prefix="datareel-ui-qa-")
    if environment_value("PLOTIZE_WEB_E2E_EPHEMERAL") == "1"
    else None
)
if _visual_storage is not None:
    # Fail closed if any test path accidentally constructs a real HTTP provider.
    def _no_external_http(*args, **kwargs):
        raise AssertionError("External HTTP is disabled in visual QA")

    patch("httpx.Client.send", _no_external_http).start()
    patch("httpx.AsyncClient.send", _no_external_http).start()


class FixturePolymarketClient:
    """Offline event/history fixture with no outbound HTTP behavior."""

    start = datetime(2026, 1, 1, tzinfo=UTC)

    async def resolve_event(self, slug: str) -> EventInfo:
        if slug != "fixture-event":
            raise ValueError("Fixture event was not found")
        return EventInfo(
            title="Fixture Polymarket event",
            slug="fixture-event",
            markets=[
                MarketInfo(
                    title="Alpha",
                    slug="alpha",
                    outcomes=[
                        OutcomeInfo(label="Yes", token_id="alpha-yes"),
                        OutcomeInfo(label="No", token_id="alpha-no"),
                    ],
                ),
                MarketInfo(
                    title="Beta",
                    slug="beta",
                    outcomes=[
                        OutcomeInfo(label="Yes", token_id="beta-yes"),
                        OutcomeInfo(label="No", token_id="beta-no"),
                    ],
                ),
            ],
        )

    async def fetch_price_history(
        self, *, token_id: str, start: datetime, end: datetime, label: str
    ) -> PriceSeries:
        if token_id == "beta-no":
            raise ValueError("Polymarket price history is empty")
        values = [0.2, 0.5, 0.7] if token_id.startswith("alpha") else [0.6, 0.4, 0.3]
        return PriceSeries(
            source=f"fixture:{token_id}",
            label=label,
            unit="probability",
            points=[
                TimeSeriesPoint(
                    timestamp=self.start + timedelta(days=index), value=value
                )
                for index, value in enumerate(values)
            ],
        )


class FixtureExportRunner:
    """Run artifacts synchronously and simulate Remotion only when requested."""

    def __init__(self, repository: SqliteFilesystemRepository) -> None:
        self.repository = repository

    def submit(self, job_id: str) -> None:
        self.run(job_id)

    def run(self, job_id: str) -> None:
        job = self.repository.claim_export_job(job_id)
        if job is None:
            return
        try:
            with TemporaryDirectory(prefix="datareel-web-e2e-") as directory:
                output = Path(directory) / f"chart.{job.export_format}"
                project = self.repository.load_project_revision(
                    job.project_id, job.project_revision
                )
                if job.export_format == "mp4":
                    if project.title == "Remotion failure":
                        raise ProjectExportError(
                            "Remotion rendering failed: fixture codec error",
                            stdout="fixture renderer output",
                            stderr="fixture Remotion diagnostic",
                            exit_code=9,
                        )
                    output.write_bytes(b"fixture-mp4")
                else:
                    images = load_local_design_images(self.repository, project)
                    with design_image_scope(images):
                        export_project(
                            project,
                            output_path=output,
                            export_format=job.export_format,
                        )
                artifact = self.repository.register_artifact(
                    project_id=job.project_id,
                    project_revision=job.project_revision,
                    kind={
                        "png": "chart_png",
                        "html": "chart_html",
                        "mp4": "video_mp4",
                    }[job.export_format],
                    content_type={
                        "png": "image/png",
                        "html": "text/html",
                        "mp4": "video/mp4",
                    }[job.export_format],
                    source_path=output,
                )
            self.repository.complete_export_job(
                job.job_id,
                artifact_id=artifact.artifact_id,
                artifact_path=artifact.path,
                stdout="fixture export complete",
                stderr="",
                exit_code=0,
                duration_seconds=0.01,
            )
        except ProjectExportError as error:
            self.repository.fail_export_job(
                job.job_id,
                stdout=error.stdout,
                stderr=error.stderr,
                exit_code=error.exit_code,
                duration_seconds=0.01,
                error_code="export_failed",
                error_message=str(error),
            )


class FixtureTextProvider:
    """Grounded deterministic AI-title boundary for browser tests."""

    provider_id = "fixture-title"
    model_id = "fixture-title-model"

    def generate(self, context, _mode, _prompt_version):
        if context.ai_context == "Trigger provider failure":
            raise ValueError("fixture title provider failed")
        return ProviderTextOptionSet(
            recommended_option_id="fixture-ai-1",
            options=[
                {
                    "id": "fixture-ai-1",
                    "style": "factual",
                    "text": "{{series_label}} moves {{signed_change}}",
                },
                {
                    "id": "fixture-ai-2",
                    "style": "editorial",
                    "text": "{{series_label}} shifts {{signed_change}}",
                },
                {
                    "id": "fixture-ai-3",
                    "style": "engaging",
                    "text": "A {{signed_change}} move for {{series_label}}",
                },
            ],
        )


class FixtureResearchProvider:
    """Offline cited research boundary for browser workflow tests."""

    provider_id = "fixture-research"
    model_id = "fixture-agent"

    def research(self, request, *, recovery_feedback=None):
        if request.ai_context == "Trigger research failure":
            raise ValueError("fixture research provider failed")
        if request.ai_context == "AI industry research coverage fixture":
            result = adapt_research_agent_response(
                ResearchAgentResponse.model_validate(research_choice_response()),
                request,
            )
            result.events[0].summary = (
                "New transparency rules apply to participating research laboratories."
            )
            return result
        title = f"Context for {request.ai_context}"
        return AutonomousResearchResponse(
            events=[
                AgentResearchEvent(
                    event_date=date(2026, 1, 14),
                    title=title,
                    summary=(
                        "A verified fixture event occurred during the chart timeframe."
                    ),
                    event_type="external announcement",
                    event_category="external announcement",
                    sources=[AgentResearchSource(
                        source_id="source_fixture",
                        name="Fixture News",
                        title=title,
                        url="https://example.com/fixture-research",
                        publication_date=date(2026, 1, 15),
                        source_kind="news",
                    )],
                    primary_source_id="source_fixture",
                    event_evidence=AgentResearchEvidence(
                        source_id="source_fixture",
                        text="A verified fixture event occurred.",
                    ),
                    date_evidence=AgentResearchEvidence(
                        source_id="source_fixture",
                        text="The event occurred on January 14.",
                    ),
                    date_confidence="high",
                    topic_relevance=0.9,
                    event_specificity=0.9,
                    historical_significance=0.7,
                )
            ]
        )


def build_fixture_app():
    """Build an isolated API with deterministic storage and external boundaries."""
    root = Path(_visual_storage.name if _visual_storage else environment_value(
        "PLOTIZE_WEB_E2E_STORAGE", ".web-e2e-storage"
    ))
    repository = SqliteFilesystemRepository(root)
    settings = ApiSettings(
        environment="web-e2e",
        title="Plotize web e2e",
        api_version="1.0.0",
        datareel_version="0.1.0",
        openapi_url="/v1/openapi.json",
        docs_url=None,
        storage_root=root,
        premium_research_enabled=True,
        expensive_requests_per_minute=int(
            environment_value("PLOTIZE_API_EXPENSIVE_REQUESTS_PER_MINUTE", "200")
        ),
        export_requests_per_minute=int(
            environment_value("PLOTIZE_API_EXPORT_REQUESTS_PER_MINUTE", "100")
        ),
    )
    return create_app(
        settings=settings,
        project_repository=repository,
        polymarket_client=FixturePolymarketClient(),
        export_job_runner=FixtureExportRunner(repository),
        text_provider=FixtureTextProvider(),
        research_provider=FixtureResearchProvider(),
    )


app = build_fixture_app()

if _visual_storage is not None:
    @app.delete("/_test/projects/{project_id}", status_code=204)
    def discard_visual_project(project_id: str) -> None:
        """Dispose test projects; this route never exists in the production app."""
        app.state.project_repository.delete_project(project_id)
