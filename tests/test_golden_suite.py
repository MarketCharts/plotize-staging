"""Semantic golden coverage for all stable local project/export boundaries."""

import asyncio
import json
import shutil
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from datareel.models import (
    EventInfo,
    MarketInfo,
    OutcomeInfo,
    PriceSeries,
    TimeSeriesPoint,
)
from datareel.project import ProjectSpec, load_project, save_project
from datareel.project_exports import export_project, project_video_input
from datareel.project_highlights import select_detected_highlight
from datareel.project_workflow import (
    create_csv_files_project,
    create_csv_project,
    create_polymarket_project,
    create_table_project,
    set_project_chart,
    set_project_design,
)

FIXTURES = Path(__file__).parent / "fixtures"
GOLDEN_SUITE = json.loads(
    (FIXTURES / "golden" / "project-cases.json").read_text(encoding="utf-8")
)
CASES: list[dict[str, Any]] = GOLDEN_SUITE["cases"]


class _GoldenPolymarketClient:
    """Offline connector fixture for a stable Polymarket event snapshot."""

    def __init__(self) -> None:
        self.start = datetime(2026, 1, 1, tzinfo=UTC)
        self.event = EventInfo(
            title="Golden Polymarket event",
            slug="golden-polymarket-event",
            markets=[
                MarketInfo(
                    title="Alpha",
                    slug="alpha",
                    outcomes=[OutcomeInfo(label="Yes", token_id="alpha-yes")],
                ),
                MarketInfo(
                    title="Beta",
                    slug="beta",
                    outcomes=[OutcomeInfo(label="Yes", token_id="beta-yes")],
                ),
            ],
        )

    async def resolve_event(self, slug: str) -> EventInfo:
        assert slug == self.event.slug
        return self.event

    async def fetch_price_history(
        self, *, token_id: str, start: datetime, end: datetime, label: str
    ) -> PriceSeries:
        values = (
            [0.2, 0.45, 0.65]
            if token_id == "alpha-yes"
            else [0.55, 0.4, 0.3]
        )
        return PriceSeries(
            source=f"golden:{token_id}",
            label=label,
            unit="probability",
            points=[
                TimeSeriesPoint(
                    timestamp=self.start + timedelta(days=index), value=value
                )
                for index, value in enumerate(values)
            ],
        )


def _project_for_case(case: dict[str, Any]) -> ProjectSpec:
    source = case["source"]
    if source == "csv":
        project = create_csv_project(
            path=FIXTURES / "csv_multi_wide.csv",
            title="Golden CSV bar",
            input_format="wide",
            time_column="timestamp",
            category_column=None,
            value_columns=["OpenAI", "Anthropic", "Google"],
            series_labels=None,
            unit="percent",
        )
    elif source == "csv-files":
        project = create_csv_files_project(
            paths=[
                FIXTURES / "csv_multi_openai.csv",
                FIXTURES / "csv_multi_anthropic.csv",
                FIXTURES / "csv_multi_google.csv",
            ],
            title="Golden CSV files pie",
            time_column="timestamp",
            value_column="value",
            labels=["OpenAI", "Anthropic", "Google"],
            unit="percent",
        )
    elif source == "table":
        project = create_table_project(
            text=(FIXTURES / "csv_multi_long.csv").read_text(encoding="utf-8"),
            locator="golden-table",
            title="Golden table donut",
            input_format="long",
            time_column="timestamp",
            category_column="category",
            value_columns=["value"],
            series_labels=None,
            unit="percent",
        )
    elif source == "polymarket":
        client = _GoldenPolymarketClient()
        project = asyncio.run(
            create_polymarket_project(
                url="https://polymarket.com/event/golden-polymarket-event",
                title="Golden Polymarket line",
                markets="all",
                outcome="yes",
                start=client.start,
                end=client.start + timedelta(days=3),
                client=client,  # type: ignore[arg-type]
            )
        )
    else:
        raise AssertionError(f"Unknown golden source: {source}")

    # Golden media duration is an explicit fixture contract, not a product default.
    project = set_project_design(
        set_project_chart(project, case["chart_type"]),
        video_duration_seconds=case["exports"]["mp4"]["duration_seconds"],
    )
    if case["temporal"]:
        project = select_detected_highlight(
            project,
            rank=1,
            highlight_id=f"{case['id']}-primary",
        )
    return project


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["id"])
def test_golden_project_reloads_and_reexports_semantically(
    case: dict[str, Any], tmp_path: Path
) -> None:
    project = _project_for_case(case)
    project_path = tmp_path / "project.json"
    save_project(project, project_path)
    reloaded = load_project(project_path)

    assert reloaded == project
    assert reloaded.chart_spec is not None
    assert reloaded.chart_spec.chart_type == case["expected_chart_type"]

    video_input = project_video_input(reloaded)
    assert video_input.schema_ == "datareel.video-input"
    assert video_input.schema_version == "1.0"
    assert video_input.chart_spec is not None
    assert video_input.chart_spec.chart_type == case["expected_chart_type"]

    png = tmp_path / "chart.png"
    first_html = tmp_path / "first.html"
    second_html = tmp_path / "second.html"
    export_project(reloaded, output_path=png, export_format="png")
    export_project(reloaded, output_path=first_html, export_format="html")
    export_project(reloaded, output_path=second_html, export_format="html")

    exports = case["exports"]
    assert png.read_bytes()[:8].hex() == exports["png_signature"]
    first_document = first_html.read_text(encoding="utf-8")
    assert first_html.read_bytes() == second_html.read_bytes()
    for token in exports["html_tokens"]:
        assert token in first_document
    assert reloaded.project_id in first_document


@pytest.mark.e2e
@pytest.mark.parametrize("case", CASES, ids=lambda case: case["id"])
def test_golden_project_mp4_export_matches_stable_media_properties(
    case: dict[str, Any], tmp_path: Path
) -> None:
    if shutil.which("ffprobe") is None:
        pytest.skip("ffprobe is required for MP4 semantic golden checks")

    project = _project_for_case(case)
    project_path = tmp_path / "project.json"
    save_project(project, project_path)
    output = tmp_path / "chart.mp4"
    export_project(
        load_project(project_path),
        output_path=output,
        export_format="mp4",
        renderer_path=Path("apps/renderer").resolve(),
    )

    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height,r_frame_rate,duration",
            "-of",
            "default=noprint_wrappers=1",
            str(output),
        ],
        capture_output=True,
        check=True,
        text=True,
    )
    metadata = dict(
        line.split("=", maxsplit=1)
        for line in probe.stdout.splitlines()
        if "=" in line
    )
    expected = case["exports"]["mp4"]
    assert int(metadata["width"]) == expected["width"]
    assert int(metadata["height"]) == expected["height"]
    assert metadata["r_frame_rate"] == expected["fps"]
    assert float(metadata["duration"]) == expected["duration_seconds"]
