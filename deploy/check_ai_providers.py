"""Opt-in paid provider smoke check. Never prints keys, headers or raw responses.

Run inside the API container so the check uses its actual environment:
docker compose exec -T api python deploy/check_ai_providers.py --provider all
"""

import argparse
import json
import sys

from datareel.project_highlights import add_manual_highlight
from datareel.project_research import discover_research_highlights
from datareel.project_text import generate_story_moment_ai
from datareel.project_workflow import create_table_project, set_project_chart
from datareel.text_generation import (
    AiGenerationError,
    HttpJsonTextProvider,
    PerplexityAgentProvider,
    ProviderRequestError,
    ai_failure_message,
    provider_failure_diagnostic,
)


def smoke_project(multi):
    """Use synthetic public facts, never a user's saved project or private upload."""
    project = create_table_project(
        text=(
            "timestamp,France,Germany\n2024-01-01T00:00:00Z,24,32\n"
            "2025-01-01T00:00:00Z,40,44\n"
        ),
        locator="provider connectivity check",
        title="Renewable electricity generation",
        input_format="wide" if multi else "single",
        time_column="timestamp",
        category_column=None,
        value_columns=["France", "Germany"] if multi else ["France"],
        series_labels=None,
        unit="percent",
    )
    project = set_project_chart(project, "line").model_copy(
        update={"ai_context": "Share of electricity generated from renewable energy"}
    )
    series = project.selected_series[0]
    return add_manual_highlight(
        project,
        series_id=series.source,
        start_timestamp=series.points[0].timestamp,
        end_timestamp=series.points[-1].timestamp,
        highlight_id="smoke",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--provider", choices=["titles", "research", "all"], default="all"
    )
    parser.add_argument(
        "--shape", choices=["single", "multi", "both"], default="single"
    )
    parser.add_argument(
        "--auth-only",
        action="store_true",
        help="Check Perplexity authentication without web search or event discovery.",
    )
    args = parser.parse_args()
    failed = False
    for feature in (
        ["titles", "research"] if args.provider == "all" else [args.provider]
    ):
        for multi in [False, True] if args.shape == "both" else [args.shape == "multi"]:
            try:
                if feature == "research" and args.auth_only:
                    provider = PerplexityAgentProvider.from_environment()
                    if provider is None:
                        raise ProviderRequestError("No configured credentials")
                    print(
                        json.dumps(
                            {"feature": feature, **provider.check_authentication()}
                        )
                    )
                    break
                project = smoke_project(multi)
                if feature == "titles":
                    provider = HttpJsonTextProvider.from_environment()
                    result = generate_story_moment_ai(
                        project, story_moment_id="smoke", provider=provider
                    )
                    count = len(result.highlights[0].ai_copy_options)
                else:
                    provider = PerplexityAgentProvider.from_environment()
                    if provider is None:
                        raise ProviderRequestError("No configured credentials")
                    result = discover_research_highlights(
                        project, provider=provider, scope="timeframe", max_results=1
                    )
                    count = len(result.research_highlights)
                print(
                    json.dumps(
                        {
                            "feature": feature,
                            "shape": "multi" if multi else "single",
                            "success": True,
                            "valid_results": count,
                            "provider": provider.provider_id,
                            "model_or_preset": provider.model_id,
                        }
                    )
                )
            except (ValueError, TimeoutError) as error:
                message = (
                    str(error)
                    if isinstance(error, AiGenerationError)
                    else ai_failure_message(
                        provider_failure_diagnostic(error),
                        research=feature == "research",
                    )
                )
                print(
                    json.dumps(
                        {"feature": feature, "success": False, "message": message}
                    )
                )
                failed = True
                break  # Never repeat a failed request with unchanged credentials.
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
