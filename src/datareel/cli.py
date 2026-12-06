"""Command-line interface for the Plotize prototype."""
# ruff: noqa: E501

import asyncio
import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated

import typer
from pydantic import BaseModel, ValidationError
from rich.console import Console

from datareel import __version__
from datareel.analysis import (
    align_category_time_series,
    detect_movements,
    find_largest_movement,
    normalize_price_series,
)
from datareel.charting import (
    render_bar_chart,
    render_line_chart,  # noqa: F401 - compatibility patch point for integrations
    render_line_exports,
    render_pie_chart,
)
from datareel.dataset import DataQualityFinding, Dataset
from datareel.dataset_quality import analyze_dataset_quality
from datareel.dataset_review import (
    ImportReview,
    apply_review_decisions,
    create_import_review,
)
from datareel.dataset_to_price_series import (
    dataset_to_long_time_series,
    dataset_to_time_series,
    dataset_to_wide_time_series,
)
from datareel.models import (
    CategoryTimelineFrame,
    ChartSpec,
    EventInfo,
    Highlight,
    MarketInfo,
    Movement,
    MovementDetectionConfiguration,
    OutcomeInfo,
    PriceSeries,
    SeriesUnit,
    UnitMetadata,
    VideoInput,
)
from datareel.polymarket_client import (
    MAX_POLYMARKET_MARKETS,
    InvalidPolymarketResponseError,
    PolymarketApiError,
    PolymarketClient,
    top_probability_markets,
)
from datareel.project_cli import export_project_command, project_app
from datareel.tabular import import_csv, parse_pasted_table
from datareel.url_parser import InvalidPolymarketUrl, extract_polymarket_slug

app = typer.Typer(help="Plotize command-line prototype.")
app.add_typer(project_app, name="project")
app.command("export")(export_project_command)
console = Console(stderr=True)
DEMO_FIXTURE_PATH = (
    Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "demo_series.json"
)
AUTOMATIC_MOVEMENT_NOISE_TOLERANCE = 0.02
AUTOMATIC_MOVEMENT_MINIMUM_SIZE = 0.005
DEFAULT_MAX_CANDIDATES = 12


@app.callback()
def main(
    version: bool = typer.Option(
        False,
        "--version",
        help="Show the installed Plotize version.",
    ),
) -> None:
    """Run the Plotize CLI."""
    if version:
        typer.echo(__version__)
        raise typer.Exit()


@app.command()
def analyze(
    url: Annotated[
        str,
        typer.Option("--url", help="Polymarket event or market URL."),
    ],
    start: Annotated[
        str,
        typer.Option("--start", help="ISO-8601 start datetime."),
    ],
    end: Annotated[
        str,
        typer.Option("--end", help="ISO-8601 end datetime."),
    ],
    market: Annotated[
        str,
        typer.Option(
            "--market",
            help="Market name filter: all, one name, or comma-separated names.",
        ),
    ] = "all",
    outcome: Annotated[
        str,
        typer.Option("--outcome", help="Outcome filter: yes, no, or both."),
    ] = "yes",
    window_minutes: Annotated[
        int | None,
        typer.Option("--window-minutes", help="Legacy movement window in minutes."),
    ] = None,
    movement_mode: Annotated[
        str,
        typer.Option(
            "--movement-mode",
            help="automatic (default) or legacy-window.",
        ),
    ] = "automatic",
    max_candidates: Annotated[
        int,
        typer.Option("--max-candidates", help="Maximum automatic movement candidates."),
    ] = DEFAULT_MAX_CANDIDATES,
    primary_movement_id: Annotated[
        str | None,
        typer.Option("--primary-movement-id", help="Use one automatic movement ID."),
    ] = None,
    primary_movement_rank: Annotated[
        int | None,
        typer.Option("--primary-movement-rank", help="Use a one-based candidate rank."),
    ] = None,
    output_dir: Annotated[
        Path,
        typer.Option("--output-dir", help="Directory for generated outputs."),
    ] = Path("output/latest"),
) -> None:
    """Run the first complete local Plotize analysis pipeline."""
    try:
        asyncio.run(
            _run_analysis(
                url=url,
                market_filter=market,
                outcome_filter=outcome,
                start=_parse_iso_datetime(start),
                end=_parse_iso_datetime(end),
                window_minutes=window_minutes,
                movement_mode=movement_mode,
                max_candidates=max_candidates,
                primary_movement_id=primary_movement_id,
                primary_movement_rank=primary_movement_rank,
                output_dir=output_dir,
            )
        )
    except (
        InvalidPolymarketUrl,
        PolymarketApiError,
        ValidationError,
        ValueError,
    ) as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc


@app.command("chart-polymarket")
def chart_polymarket(
    url: Annotated[str, typer.Option("--url", help="Polymarket event URL.")],
    start: Annotated[str, typer.Option("--start", help="ISO-8601 start datetime.")],
    end: Annotated[str, typer.Option("--end", help="ISO-8601 end datetime.")],
    markets: Annotated[
        str,
        typer.Option(
            "--markets", help="all, one exact market title, or comma-separated titles."
        ),
    ] = "all",
    outcome: Annotated[
        str, typer.Option("--outcome", help="Only yes is currently supported.")
    ] = "yes",
    chart_type: Annotated[
        str, typer.Option("--chart-type", help="line, bar, pie, or donut.")
    ] = "line",
    max_candidates: Annotated[
        int, typer.Option("--max-candidates")
    ] = DEFAULT_MAX_CANDIDATES,
    primary_movement_rank: Annotated[
        int | None, typer.Option("--primary-movement-rank")
    ] = None,
    output_dir: Annotated[
        Path, typer.Option("--output-dir", help="Directory for generated outputs.")
    ] = Path("output/polymarket-chart"),
) -> None:
    """Create one multi-market line, bar, pie, or donut chart from an event."""
    try:
        asyncio.run(
            _run_polymarket_chart(
                client=PolymarketClient(),
                url=url,
                market_filter=markets,
                outcome=outcome,
                chart_type=_parse_polymarket_chart_type(chart_type),
                start=_parse_iso_datetime(start),
                end=_parse_iso_datetime(end),
                max_candidates=max_candidates,
                primary_movement_rank=primary_movement_rank,
                output_dir=output_dir,
            )
        )
    except (
        InvalidPolymarketUrl,
        PolymarketApiError,
        ValidationError,
        ValueError,
    ) as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc


@app.command()
def demo(
    output_dir: Annotated[
        Path,
        typer.Option("--output-dir", help="Directory for generated demo outputs."),
    ] = Path("output/demo"),
) -> None:
    """Run a deterministic offline demo analysis."""
    try:
        _run_demo(output_dir)
    except (OSError, ValidationError, ValueError) as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc


@app.command("chart")
def chart(
    source: Annotated[
        str, typer.Option("--source", help="polymarket, csv, csv-files, or table.")
    ],
    chart_type: Annotated[
        str, typer.Option("--chart-type", help="line, bar, pie, or donut.")
    ] = "line",
    url: Annotated[str | None, typer.Option("--url")] = None,
    file: Annotated[Path | None, typer.Option("--file")] = None,
    files: Annotated[str | None, typer.Option("--files")] = None,
    text: Annotated[str | None, typer.Option("--text")] = None,
    input_format: Annotated[str | None, typer.Option("--format")] = None,
    time_column: Annotated[str | None, typer.Option("--time-column")] = None,
    value_columns: Annotated[str | None, typer.Option("--value-columns")] = None,
    category_column: Annotated[str | None, typer.Option("--category-column")] = None,
    value_column: Annotated[str | None, typer.Option("--value-column")] = None,
    labels: Annotated[str | None, typer.Option("--labels")] = None,
    series_filter: Annotated[
        str, typer.Option("--series", help="all or comma-separated series labels.")
    ] = "all",
    markets: Annotated[str, typer.Option("--markets")] = "all",
    outcome: Annotated[str, typer.Option("--outcome")] = "yes",
    start: Annotated[str | None, typer.Option("--start")] = None,
    end: Annotated[str | None, typer.Option("--end")] = None,
    unit: Annotated[str, typer.Option("--unit")] = "number",
    max_candidates: Annotated[
        int, typer.Option("--max-candidates")
    ] = DEFAULT_MAX_CANDIDATES,
    primary_movement_rank: Annotated[
        int | None, typer.Option("--primary-movement-rank")
    ] = None,
    output_dir: Annotated[Path, typer.Option("--output-dir")] = Path("output/chart"),
) -> None:
    """Import/fetch temporal data, analyze movements, and generate a chart bundle."""
    try:
        resolved_type = _parse_polymarket_chart_type(chart_type)
        if source == "polymarket":
            if url is None or start is None or end is None:
                raise ValueError("polymarket charts require --url, --start, and --end")
            asyncio.run(
                _run_polymarket_chart(
                    client=PolymarketClient(),
                    url=url,
                    market_filter=markets if series_filter == "all" else series_filter,
                    outcome=outcome,
                    chart_type=resolved_type,
                    start=_parse_iso_datetime(start),
                    end=_parse_iso_datetime(end),
                    max_candidates=max_candidates,
                    primary_movement_rank=primary_movement_rank,
                    output_dir=output_dir,
                )
            )
            return
        if time_column is None:
            raise ValueError("temporal charts require --time-column")
        resolved_unit = _parse_series_unit(unit)
        if source == "csv":
            if file is None or input_format is None:
                raise ValueError("csv charts require --file and --format")
            dataset = import_csv(file)
            if _parse_csv_multi_format(input_format) == "wide":
                loaded = dataset_to_wide_time_series(
                    dataset,
                    time_column_name=time_column,
                    value_column_names=_parse_csv_column_names(
                        value_columns, "value-columns"
                    ),
                    unit=resolved_unit,
                )
            else:
                if category_column is None or value_column is None:
                    raise ValueError(
                        "long csv charts require --category-column and --value-column"
                    )
                loaded = dataset_to_long_time_series(
                    dataset,
                    time_column_name=time_column,
                    category_column_name=category_column,
                    value_column_name=value_column,
                    unit=resolved_unit,
                )
            _run_csv_multi_chart(
                datasets=[dataset],
                series=_select_chart_series(loaded, series_filter),
                title=dataset.title or file.stem,
                chart_type=resolved_type,
                max_candidates=max_candidates,
                primary_movement_rank=primary_movement_rank,
                output_dir=output_dir,
            )
            return
        if source == "csv-files":
            if files is None or value_column is None:
                raise ValueError("csv-files charts require --files and --value-column")
            paths = [Path(value) for value in _parse_csv_column_names(files, "files")]
            resolved_labels = _resolve_csv_file_labels(paths, labels)
            datasets = [import_csv(path) for path in paths]
            loaded = [
                dataset_to_time_series(
                    dataset,
                    time_column_name=time_column,
                    value_column_name=value_column,
                    label=label,
                    unit=resolved_unit,
                    source=f"csv-file:{path.resolve()}",
                    reject_duplicate_timestamps=True,
                )
                for path, dataset, label in zip(
                    paths, datasets, resolved_labels, strict=True
                )
            ]
            _run_csv_multi_chart(
                datasets=datasets,
                series=_select_chart_series(loaded, series_filter),
                title=" / ".join(resolved_labels),
                chart_type=resolved_type,
                max_candidates=max_candidates,
                primary_movement_rank=primary_movement_rank,
                output_dir=output_dir,
            )
            return
        if source == "table":
            if (file is None) == (text is None) or value_column is None:
                raise ValueError(
                    "table charts require exactly one of --file/--text and --value-column"
                )
            dataset = (
                parse_pasted_table(_read_pasted_table_file(file), title=file.stem)
                if file is not None
                else parse_pasted_table(text or "")
            )
            loaded = dataset_to_time_series(
                dataset,
                time_column_name=time_column,
                value_column_name=value_column,
                label=dataset.title or "Table",
                unit=resolved_unit,
            )
            _run_csv_multi_chart(
                datasets=[dataset],
                series=[loaded],
                title=dataset.title or "Table",
                chart_type=resolved_type,
                max_candidates=max_candidates,
                primary_movement_rank=primary_movement_rank,
                output_dir=output_dir,
            )
            return
        raise ValueError("--source must be one of: polymarket, csv, csv-files, table")
    except (
        OSError,
        InvalidPolymarketUrl,
        PolymarketApiError,
        ValidationError,
        ValueError,
    ) as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc


@app.command("review-csv")
def review_csv(
    file: Annotated[Path, typer.Option("--file", help="UTF-8 CSV file to review.")],
    output_dir: Annotated[
        Path, typer.Option("--output-dir", help="Directory for review JSON outputs.")
    ] = Path("output/review"),
) -> None:
    """Import a CSV and write its findings plus proposed transformations."""
    try:
        _write_import_review(import_csv(file), output_dir)
    except (OSError, ValidationError, ValueError) as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc


@app.command("review-table")
def review_table(
    file: Annotated[
        Path | None, typer.Option("--file", help="UTF-8 pasted-table text file.")
    ] = None,
    text: Annotated[
        str | None, typer.Option("--text", help="Pasted tab, comma, or semicolon text.")
    ] = None,
    output_dir: Annotated[
        Path, typer.Option("--output-dir", help="Directory for review JSON outputs.")
    ] = Path("output/review"),
) -> None:
    """Parse a pasted table and write its findings plus proposed transformations."""
    try:
        if (file is None) == (text is None):
            raise ValueError("Provide exactly one of --file or --text.")
        dataset = (
            parse_pasted_table(_read_pasted_table_file(file), title=file.stem)
            if file is not None
            else parse_pasted_table(text or "")
        )
        _write_import_review(dataset, output_dir)
    except (OSError, ValidationError, ValueError) as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc


@app.command("review-apply")
def review_apply(
    review_file: Annotated[
        Path,
        typer.Option(
            "--review", help="review.json produced by review-csv or review-table."
        ),
    ],
    output: Annotated[
        Path, typer.Option("--output", help="Path for the cleaned Dataset JSON.")
    ],
    accept: Annotated[
        str,
        typer.Option("--accept", help="Comma-separated transformation IDs to apply."),
    ] = "",
    reject: Annotated[
        str,
        typer.Option("--reject", help="Comma-separated transformation IDs to reject."),
    ] = "",
) -> None:
    """Apply only explicitly accepted review transformations and export a Dataset."""
    try:
        if not review_file.is_file():
            raise ValueError(f"Review file does not exist: {review_file}")
        review = ImportReview.model_validate_json(
            review_file.read_text(encoding="utf-8")
        )
        cleaned_dataset = apply_review_decisions(
            review,
            accepted_ids=_parse_transformation_ids(accept),
            rejected_ids=_parse_transformation_ids(reject),
        )
        _write_model(output, cleaned_dataset)
        console.print(
            f"[green]Review decisions applied.[/green] Dataset written to {output}"
        )
    except (OSError, ValidationError, ValueError) as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc


@app.command("analyze-csv")
def analyze_csv(
    file: Annotated[
        Path,
        typer.Option("--file", help="UTF-8 CSV file to analyze."),
    ],
    time_column: Annotated[
        str,
        typer.Option("--time-column", help="Selected timezone-aware datetime column."),
    ],
    value_column: Annotated[
        str,
        typer.Option("--value-column", help="Selected probability value column."),
    ],
    label: Annotated[
        str,
        typer.Option("--label", help="Label shown for the rendered series."),
    ],
    unit: Annotated[
        str,
        typer.Option(
            "--unit", help="probability, percent, currency, count, number, or custom."
        ),
    ] = "probability",
    currency_code: Annotated[
        str | None,
        typer.Option("--currency-code", help="ISO 4217 code required for currency."),
    ] = None,
    custom_unit_label: Annotated[
        str | None,
        typer.Option("--custom-unit-label", help="Label required for custom units."),
    ] = None,
    output_dir: Annotated[
        Path,
        typer.Option("--output-dir", help="Directory for generated outputs."),
    ] = Path("output/csv"),
    window_minutes: Annotated[
        int | None,
        typer.Option("--window-minutes", help="Legacy movement window in minutes."),
    ] = None,
    movement_mode: Annotated[
        str,
        typer.Option("--movement-mode", help="automatic (default) or legacy-window."),
    ] = "automatic",
    max_candidates: Annotated[
        int,
        typer.Option("--max-candidates", help="Maximum automatic movement candidates."),
    ] = DEFAULT_MAX_CANDIDATES,
    primary_movement_id: Annotated[
        str | None,
        typer.Option("--primary-movement-id", help="Use one automatic movement ID."),
    ] = None,
    primary_movement_rank: Annotated[
        int | None,
        typer.Option("--primary-movement-rank", help="Use a one-based candidate rank."),
    ] = None,
) -> None:
    """Analyze one CSV time series for the current probability renderer."""
    try:
        _run_csv_analysis(
            file=file,
            time_column_name=time_column,
            value_column_name=value_column,
            label=label,
            unit=_parse_series_unit(unit),
            unit_metadata=UnitMetadata(
                currency_code=currency_code,
                custom_label=custom_unit_label,
            ),
            window_minutes=window_minutes,
            movement_mode=movement_mode,
            max_candidates=max_candidates,
            primary_movement_id=primary_movement_id,
            primary_movement_rank=primary_movement_rank,
            output_dir=output_dir,
        )
    except (OSError, ValidationError, ValueError) as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc


@app.command("chart-csv-bar")
def chart_csv_bar(
    file: Annotated[Path, typer.Option("--file", help="UTF-8 CSV file to chart.")],
    category_column: Annotated[
        str, typer.Option("--category-column", help="Selected category column.")
    ],
    value_column: Annotated[
        str, typer.Option("--value-column", help="Selected numeric measure column.")
    ],
    title: Annotated[str, typer.Option("--title", help="Chart title.")],
    unit: Annotated[
        str,
        typer.Option(
            "--unit", help="probability, percent, currency, count, number, or custom."
        ),
    ] = "number",
    currency_code: Annotated[
        str | None,
        typer.Option("--currency-code", help="ISO 4217 code required for currency."),
    ] = None,
    custom_unit_label: Annotated[
        str | None,
        typer.Option("--custom-unit-label", help="Label required for custom units."),
    ] = None,
    sort: Annotated[
        str, typer.Option("--sort", help="none, ascending, or descending.")
    ] = "none",
    top_n: Annotated[
        int | None, typer.Option("--top-n", help="Keep this many prepared bars.")
    ] = None,
    orientation: Annotated[
        str,
        typer.Option("--orientation", help="vertical, horizontal, or auto."),
    ] = "auto",
    output_dir: Annotated[
        Path, typer.Option("--output-dir", help="Directory for generated outputs.")
    ] = Path("output/bar-chart"),
) -> None:
    """Create one verified vertical or horizontal bar chart from a CSV Dataset."""
    try:
        resolved_sort = _parse_bar_sort(sort)
        resolved_orientation = _parse_bar_orientation(orientation)
        dataset = import_csv(file)
        quality_findings = analyze_dataset_quality(dataset)
        resolved_unit = _parse_series_unit(unit)
        unit_metadata = UnitMetadata(
            currency_code=currency_code,
            custom_label=custom_unit_label,
        )
        chart_spec = ChartSpec.for_bar_chart(
            dataset,
            category_field=category_column,
            measure_field=value_column,
            title=title,
            unit=resolved_unit,
            unit_metadata=unit_metadata,
            sort=resolved_sort,
            top_n=top_n,
            orientation=resolved_orientation,
        )
        chart_spec.validate_for_dataset(dataset)
        video_input = VideoInput(
            title=title,
            label=chart_spec.labels.y,
            unit=resolved_unit,
            unit_metadata=unit_metadata,
            formatting=chart_spec.formatting,
            chart_spec=chart_spec,
        )
        output_dir.mkdir(parents=True, exist_ok=True)
        render_bar_chart(chart_spec, output_dir / "chart.png")
        _write_model(output_dir / "dataset.json", dataset)
        _write_quality_report(
            output_dir / "quality-report.json", dataset, quality_findings
        )
        _write_model(output_dir / "chart-spec.json", chart_spec)
        _write_model(output_dir / "video-input.json", video_input)
        console.print(
            f"[green]Bar chart complete.[/green] Outputs saved to {output_dir}"
        )
    except (OSError, ValidationError, ValueError) as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc


@app.command("chart-csv-pie")
def chart_csv_pie(
    file: Annotated[Path, typer.Option("--file", help="UTF-8 CSV file to chart.")],
    category_column: Annotated[
        str, typer.Option("--category-column", help="Selected category column.")
    ],
    value_column: Annotated[
        str,
        typer.Option("--value-column", help="Selected non-negative measure column."),
    ],
    title: Annotated[str, typer.Option("--title", help="Chart title.")],
    unit: Annotated[
        str,
        typer.Option(
            "--unit", help="probability, percent, currency, count, number, or custom."
        ),
    ] = "number",
    currency_code: Annotated[
        str | None,
        typer.Option("--currency-code", help="ISO 4217 code required for currency."),
    ] = None,
    custom_unit_label: Annotated[
        str | None,
        typer.Option("--custom-unit-label", help="Label required for custom units."),
    ] = None,
    donut: Annotated[
        bool, typer.Option("--donut", help="Render a donut instead of a pie.")
    ] = False,
    output_dir: Annotated[
        Path, typer.Option("--output-dir", help="Directory for generated outputs.")
    ] = Path("output/pie-chart"),
) -> None:
    """Create one verified part-to-whole pie or donut chart from a CSV Dataset."""
    try:
        dataset = import_csv(file)
        quality_findings = analyze_dataset_quality(dataset)
        resolved_unit = _parse_series_unit(unit)
        unit_metadata = UnitMetadata(
            currency_code=currency_code,
            custom_label=custom_unit_label,
        )
        chart_spec = ChartSpec.for_pie_chart(
            dataset,
            category_field=category_column,
            measure_field=value_column,
            title=title,
            unit=resolved_unit,
            unit_metadata=unit_metadata,
            donut=donut,
        )
        chart_spec.validate_for_dataset(dataset)
        video_input = VideoInput(
            title=title,
            label=chart_spec.labels.y,
            unit=resolved_unit,
            unit_metadata=unit_metadata,
            formatting=chart_spec.formatting,
            chart_spec=chart_spec,
        )
        output_dir.mkdir(parents=True, exist_ok=True)
        render_pie_chart(chart_spec, output_dir / "chart.png")
        _write_model(output_dir / "dataset.json", dataset)
        _write_quality_report(
            output_dir / "quality-report.json", dataset, quality_findings
        )
        _write_model(output_dir / "chart-spec.json", chart_spec)
        _write_model(output_dir / "video-input.json", video_input)
        console.print(
            f"[green]Pie chart complete.[/green] Outputs saved to {output_dir}"
        )
    except (OSError, ValidationError, ValueError) as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc


@app.command("chart-csv-multi")
def chart_csv_multi(
    file: Annotated[Path, typer.Option("--file", help="UTF-8 CSV file to chart.")],
    input_format: Annotated[
        str, typer.Option("--format", help="Required input shape: wide or long.")
    ],
    time_column: Annotated[
        str,
        typer.Option("--time-column", help="Selected timezone-aware datetime column."),
    ],
    value_columns: Annotated[
        str | None,
        typer.Option(
            "--value-columns", help="Comma-separated value columns for wide format."
        ),
    ] = None,
    category_column: Annotated[
        str | None,
        typer.Option("--category-column", help="Category column for long format."),
    ] = None,
    value_column: Annotated[
        str | None,
        typer.Option("--value-column", help="Value column for long format."),
    ] = None,
    chart_type: Annotated[
        str, typer.Option("--chart-type", help="line, bar, pie, or donut.")
    ] = "line",
    unit: Annotated[
        str,
        typer.Option(
            "--unit", help="probability, percent, currency, count, number, or custom."
        ),
    ] = "number",
    max_candidates: Annotated[
        int, typer.Option("--max-candidates")
    ] = DEFAULT_MAX_CANDIDATES,
    primary_movement_rank: Annotated[
        int | None, typer.Option("--primary-movement-rank")
    ] = None,
    currency_code: Annotated[
        str | None,
        typer.Option("--currency-code", help="ISO 4217 code required for currency."),
    ] = None,
    custom_unit_label: Annotated[
        str | None,
        typer.Option("--custom-unit-label", help="Label required for custom units."),
    ] = None,
    output_dir: Annotated[
        Path, typer.Option("--output-dir", help="Directory for generated outputs.")
    ] = Path("output/csv-multi"),
) -> None:
    """Create a multi-series chart from explicit wide or long CSV columns."""
    try:
        dataset = import_csv(file)
        resolved_format = _parse_csv_multi_format(input_format)
        resolved_unit = _parse_series_unit(unit)
        unit_metadata = UnitMetadata(
            currency_code=currency_code,
            custom_label=custom_unit_label,
        )
        if resolved_format == "wide":
            if category_column is not None or value_column is not None:
                raise ValueError(
                    "wide format accepts --value-columns, not --category-column "
                    "or --value-column"
                )
            series = dataset_to_wide_time_series(
                dataset,
                time_column_name=time_column,
                value_column_names=_parse_csv_column_names(
                    value_columns, "value-columns"
                ),
                unit=resolved_unit,
                unit_metadata=unit_metadata,
            )
        else:
            if value_columns is not None:
                raise ValueError(
                    "long format accepts --category-column and --value-column, "
                    "not --value-columns"
                )
            if category_column is None or value_column is None:
                raise ValueError(
                    "long format requires --category-column and --value-column"
                )
            series = dataset_to_long_time_series(
                dataset,
                time_column_name=time_column,
                category_column_name=category_column,
                value_column_name=value_column,
                unit=resolved_unit,
                unit_metadata=unit_metadata,
            )
        _run_csv_multi_chart(
            datasets=[dataset],
            series=series,
            title=dataset.title or file.stem,
            chart_type=_parse_polymarket_chart_type(chart_type),
            max_candidates=max_candidates,
            primary_movement_rank=primary_movement_rank,
            output_dir=output_dir,
        )
    except (OSError, ValidationError, ValueError) as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc


@app.command("chart-csv-files")
def chart_csv_files(
    files: Annotated[
        str,
        typer.Option("--files", help="Comma-separated CSV paths, one series per file."),
    ],
    time_column: Annotated[
        str,
        typer.Option("--time-column", help="Selected timezone-aware datetime column."),
    ],
    value_column: Annotated[
        str, typer.Option("--value-column", help="Selected numeric value column.")
    ],
    labels: Annotated[
        str | None,
        typer.Option("--labels", help="Optional comma-separated labels in file order."),
    ] = None,
    chart_type: Annotated[
        str, typer.Option("--chart-type", help="line, bar, pie, or donut.")
    ] = "line",
    unit: Annotated[
        str,
        typer.Option(
            "--unit", help="probability, percent, currency, count, number, or custom."
        ),
    ] = "number",
    max_candidates: Annotated[
        int, typer.Option("--max-candidates")
    ] = DEFAULT_MAX_CANDIDATES,
    primary_movement_rank: Annotated[
        int | None, typer.Option("--primary-movement-rank")
    ] = None,
    currency_code: Annotated[
        str | None,
        typer.Option("--currency-code", help="ISO 4217 code required for currency."),
    ] = None,
    custom_unit_label: Annotated[
        str | None,
        typer.Option("--custom-unit-label", help="Label required for custom units."),
    ] = None,
    output_dir: Annotated[
        Path, typer.Option("--output-dir", help="Directory for generated outputs.")
    ] = Path("output/csv-files"),
) -> None:
    """Create a multi-series chart from separate timestamp/value CSV files."""
    try:
        paths = [Path(value) for value in _parse_csv_column_names(files, "files")]
        resolved_labels = _resolve_csv_file_labels(paths, labels)
        resolved_unit = _parse_series_unit(unit)
        unit_metadata = UnitMetadata(
            currency_code=currency_code,
            custom_label=custom_unit_label,
        )
        datasets = [import_csv(path) for path in paths]
        series = [
            dataset_to_time_series(
                dataset,
                time_column_name=time_column,
                value_column_name=value_column,
                label=label,
                unit=resolved_unit,
                unit_metadata=unit_metadata,
                source=f"csv-file:{path.resolve()}",
                reject_duplicate_timestamps=True,
            )
            for path, dataset, label in zip(
                paths, datasets, resolved_labels, strict=True
            )
        ]
        _run_csv_multi_chart(
            datasets=datasets,
            series=series,
            title=" / ".join(resolved_labels),
            chart_type=_parse_polymarket_chart_type(chart_type),
            max_candidates=max_candidates,
            primary_movement_rank=primary_movement_rank,
            output_dir=output_dir,
        )
    except (OSError, ValidationError, ValueError) as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc


@app.command("analyze-table")
def analyze_table(
    time_column: Annotated[
        str,
        typer.Option("--time-column", help="Selected timezone-aware datetime column."),
    ],
    value_column: Annotated[
        str,
        typer.Option("--value-column", help="Selected probability value column."),
    ],
    label: Annotated[
        str,
        typer.Option("--label", help="Label shown for the rendered series."),
    ],
    unit: Annotated[
        str,
        typer.Option(
            "--unit", help="probability, percent, currency, count, number, or custom."
        ),
    ] = "probability",
    currency_code: Annotated[
        str | None,
        typer.Option("--currency-code", help="ISO 4217 code required for currency."),
    ] = None,
    custom_unit_label: Annotated[
        str | None,
        typer.Option("--custom-unit-label", help="Label required for custom units."),
    ] = None,
    file: Annotated[
        Path | None,
        typer.Option("--file", help="UTF-8 pasted-table text file to analyze."),
    ] = None,
    text: Annotated[
        str | None,
        typer.Option("--text", help="Pasted tab, comma, or semicolon-delimited text."),
    ] = None,
    output_dir: Annotated[
        Path,
        typer.Option("--output-dir", help="Directory for generated outputs."),
    ] = Path("output/table"),
    window_minutes: Annotated[
        int | None,
        typer.Option("--window-minutes", help="Legacy movement window in minutes."),
    ] = None,
    movement_mode: Annotated[
        str,
        typer.Option("--movement-mode", help="automatic (default) or legacy-window."),
    ] = "automatic",
    max_candidates: Annotated[
        int,
        typer.Option("--max-candidates", help="Maximum automatic movement candidates."),
    ] = DEFAULT_MAX_CANDIDATES,
    primary_movement_id: Annotated[
        str | None,
        typer.Option("--primary-movement-id", help="Use one automatic movement ID."),
    ] = None,
    primary_movement_rank: Annotated[
        int | None,
        typer.Option("--primary-movement-rank", help="Use a one-based candidate rank."),
    ] = None,
) -> None:
    """Analyze one pasted-table time series for the probability renderer."""
    try:
        if (file is None) == (text is None):
            raise ValueError("Provide exactly one of --file or --text.")
        if file is not None:
            dataset = parse_pasted_table(_read_pasted_table_file(file), title=file.stem)
        else:
            dataset = parse_pasted_table(text or "")

        _run_dataset_analysis(
            dataset=dataset,
            time_column_name=time_column,
            value_column_name=value_column,
            label=label,
            unit=_parse_series_unit(unit),
            unit_metadata=UnitMetadata(
                currency_code=currency_code,
                custom_label=custom_unit_label,
            ),
            window_minutes=window_minutes,
            movement_mode=movement_mode,
            max_candidates=max_candidates,
            primary_movement_id=primary_movement_id,
            primary_movement_rank=primary_movement_rank,
            output_dir=output_dir,
            completion_label="Pasted-table analysis",
        )
    except (OSError, ValidationError, ValueError) as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc


def _run_demo(output_dir: Path) -> None:
    series = normalize_price_series(_load_demo_series())
    highlight = find_largest_movement(series, window_minutes=30)
    chart_spec = ChartSpec.for_time_series(series, title="Plotize Offline Demo")
    video_input = VideoInput(
        title="Plotize Offline Demo",
        label=series.label,
        unit=series.unit,
        unit_metadata=series.unit_metadata,
        formatting=series.formatting,
        chart_spec=chart_spec,
        series=[series],
        points=series.points,
        highlight=highlight,
    )

    output_dir.mkdir(parents=True, exist_ok=True)
    render_line_exports(chart_spec, [series], output_dir)
    _write_demo_json_outputs(
        output_dir=output_dir,
        series=series,
        highlight=highlight,
        video_input=video_input,
    )
    console.print(f"[green]Demo complete.[/green] Outputs saved to {output_dir}")


def _detect_temporal_chart_movements(
    series: list[PriceSeries],
    *,
    timeline: list[CategoryTimelineFrame] | None,
    chart_type: str,
    max_candidates: int,
) -> list[Movement]:
    """Detect ranked candidates for every source series used by a temporal chart."""
    candidates: list[Movement] = []
    configuration = MovementDetectionConfiguration(
        noise_tolerance=AUTOMATIC_MOVEMENT_NOISE_TOLERANCE,
        minimum_movement_size=AUTOMATIC_MOVEMENT_MINIMUM_SIZE,
        max_results=max_candidates,
    )
    for item in series:
        for movement in detect_movements(item, configuration):
            candidates.append(
                movement.model_copy(
                    update={
                        "id": f"{item.source}:{movement.id}",
                        "series_id": item.source,
                    }
                )
            )
    candidates.sort(
        key=lambda movement: (
            -movement.score,
            -movement.absolute_change,
            movement.start_timestamp,
            movement.end_timestamp,
            movement.id,
        )
    )
    candidates = candidates[:max_candidates]
    if chart_type in {"pie", "donut"} and timeline is not None:
        timeline_timestamps = {frame.timestamp for frame in timeline}
        candidates = [
            _movement_as_category_share(movement, series, timeline)
            for movement in candidates
            if movement.start_timestamp in timeline_timestamps
            and movement.end_timestamp in timeline_timestamps
        ]
    if not candidates:
        raise ValueError(
            "No automatic movement candidates were found for the configured thresholds"
        )
    return candidates


def _movement_as_category_share(
    movement: Movement,
    series: list[PriceSeries],
    timeline: list[CategoryTimelineFrame],
) -> Movement:
    """Express a category movement as its verified share of each timeline total."""
    series_index = [item.source for item in series].index(movement.series_id)

    def share_at(timestamp: datetime) -> float:
        frame = next((item for item in timeline if item.timestamp == timestamp), None)
        if frame is None:
            raise ValueError(
                "pie movements must align with category timeline timestamps"
            )
        total = sum(value.value for value in frame.values)
        if total <= 0:
            raise ValueError("pie movement share requires a positive category total")
        return frame.values[series_index].value / total

    start_value = share_at(movement.start_timestamp)
    end_value = share_at(movement.end_timestamp)
    change = end_value - start_value
    return movement.model_copy(
        update={
            "start_value": start_value,
            "end_value": end_value,
            "change": change,
            "absolute_change": abs(change),
            "relative_change": change / abs(start_value) if start_value else None,
            "direction": "increase"
            if change > 0
            else "decrease"
            if change < 0
            else "unchanged",
        }
    )


async def _run_polymarket_chart(
    *,
    client: PolymarketClient,
    url: str,
    market_filter: str,
    outcome: str,
    chart_type: str,
    start: datetime,
    end: datetime,
    max_candidates: int = DEFAULT_MAX_CANDIDATES,
    primary_movement_id: str | None = None,
    primary_movement_rank: int | None = None,
    output_dir: Path,
) -> None:
    """Fetch selected Yes outcomes and create one combined event chart bundle."""
    if outcome.strip().casefold() != "yes":
        raise ValueError("chart-polymarket currently supports --outcome yes only")
    slug = extract_polymarket_slug(url)
    console.print(f"Resolving event metadata for [bold]{slug}[/bold]...")
    event = await client.resolve_event(slug)
    selected_markets = _select_markets(event, market_filter)
    if len({market.title for market in selected_markets}) != len(selected_markets):
        raise ValueError("selected Polymarket market titles must be unique")
    output_dir.mkdir(parents=True, exist_ok=True)

    series: list[PriceSeries] = []
    skipped_count = 0
    for market in selected_markets:
        try:
            selected_outcome = _select_outcome(market, "yes")
            console.print(
                f"Fetching price history for [bold]{market.title} - Yes[/bold]..."
            )
            raw_series = await client.fetch_price_history(
                token_id=selected_outcome.token_id,
                start=start,
                end=end,
                label=market.title,
            )
            normalized = normalize_price_series(raw_series)
        except (InvalidPolymarketResponseError, ValueError) as exc:
            skipped_count += 1
            console.print(f"[yellow]Skipping[/yellow] {market.title} - Yes: {exc}")
            continue
        series.append(
            normalized.model_copy(
                update={
                    "source": f"polymarket:{market.slug}:{selected_outcome.token_id}",
                    "label": market.title,
                }
            )
        )

    if not series:
        raise ValueError(
            "No selected Polymarket markets had usable Yes price history. "
            f"Skipped {skipped_count} market(s)."
        )
    if chart_type != "line" and len(series) < 2:
        raise ValueError(
            f"Polymarket {chart_type} charts require at least two usable markets; "
            f"found {len(series)} after skipping {skipped_count}."
        )

    timeline = align_category_time_series(series) if chart_type != "line" else None
    movements = _detect_temporal_chart_movements(
        series, timeline=timeline, chart_type=chart_type, max_candidates=max_candidates
    )
    primary_movement = _select_primary_movement(
        movements,
        primary_movement_id=primary_movement_id,
        primary_movement_rank=primary_movement_rank,
    )
    highlight = _highlight_from_movement(primary_movement)
    if chart_type == "line":
        chart_spec = ChartSpec.for_time_series(
            series, title=event.title, movements=movements
        )
        video_input = VideoInput(
            title=event.title,
            label="Yes probability",
            unit="probability",
            chart_spec=chart_spec,
            series=series,
            points=series[0].points,
            highlight=highlight,
            movements=movements,
            primary_movement_id=primary_movement.id,
            visible_movement_ids=[movement.id for movement in movements],
        )
        render_line_exports(chart_spec, series, output_dir)
    else:
        resolved_type = _resolve_category_chart_type(chart_type, series)
        chart_spec = ChartSpec.for_category_time_series(
            series,
            timeline,
            chart_type=resolved_type,
            title=event.title,
            movements=movements,
        )
        chart_spec.validate_for_category_time_series(series)
        video_input = VideoInput(
            title=event.title,
            label="Yes probability",
            unit="probability",
            chart_spec=chart_spec,
            movements=movements,
            primary_movement_id=primary_movement.id,
            visible_movement_ids=[movement.id for movement in movements],
        )
        if resolved_type in {"vertical_bar", "horizontal_bar"}:
            render_bar_chart(chart_spec, output_dir / "chart.png")
        else:
            render_pie_chart(chart_spec, output_dir / "chart.png")

    _write_model(output_dir / "event.json", event)
    _write_model_collection(output_dir / "series.json", series)
    _write_model(output_dir / "chart-spec.json", chart_spec)
    _write_model(output_dir / "video-input.json", video_input)
    _write_model(output_dir / "highlight.json", highlight)
    _write_movements(output_dir / "movement-candidates.json", movements)
    console.print(
        f"[green]Polymarket {chart_type} chart complete.[/green] "
        f"Used {len(series)} market(s), skipped {skipped_count}; "
        f"outputs saved to {output_dir}"
    )


def _run_csv_multi_chart(
    *,
    datasets: list[Dataset],
    series: list[PriceSeries],
    title: str,
    chart_type: str,
    max_candidates: int = DEFAULT_MAX_CANDIDATES,
    primary_movement_id: str | None = None,
    primary_movement_rank: int | None = None,
    output_dir: Path,
) -> None:
    """Render one explicit CSV-derived multi-series line or category chart."""
    if chart_type != "line" and len(series) < 2:
        raise ValueError("Multi-series CSV charts require at least two series")
    output_dir.mkdir(parents=True, exist_ok=True)
    primary_series = series[0]
    timeline = align_category_time_series(series) if chart_type != "line" else None
    movements = _detect_temporal_chart_movements(
        series, timeline=timeline, chart_type=chart_type, max_candidates=max_candidates
    )
    primary_movement = _select_primary_movement(
        movements,
        primary_movement_id=primary_movement_id,
        primary_movement_rank=primary_movement_rank,
    )
    highlight = _highlight_from_movement(primary_movement)
    if chart_type == "line":
        chart_spec = ChartSpec.for_time_series(series, title=title, movements=movements)
        video_input = VideoInput(
            title=title,
            label=chart_spec.labels.y,
            unit=primary_series.unit,
            unit_metadata=primary_series.unit_metadata,
            formatting=primary_series.formatting,
            chart_spec=chart_spec,
            series=series,
            points=primary_series.points,
            highlight=highlight,
            movements=movements,
            primary_movement_id=primary_movement.id,
            visible_movement_ids=[movement.id for movement in movements],
        )
        render_line_exports(chart_spec, series, output_dir)
    else:
        resolved_type = _resolve_category_chart_type(chart_type, series)
        chart_spec = ChartSpec.for_category_time_series(
            series,
            timeline,
            chart_type=resolved_type,
            title=title,
            movements=movements,
        )
        chart_spec.validate_for_category_time_series(series)
        video_input = VideoInput(
            title=title,
            label=chart_spec.labels.y,
            unit=primary_series.unit,
            unit_metadata=primary_series.unit_metadata,
            formatting=primary_series.formatting,
            chart_spec=chart_spec,
            movements=movements,
            primary_movement_id=primary_movement.id,
            visible_movement_ids=[movement.id for movement in movements],
        )
        if resolved_type in {"vertical_bar", "horizontal_bar"}:
            render_bar_chart(chart_spec, output_dir / "chart.png")
        else:
            render_pie_chart(chart_spec, output_dir / "chart.png")

    if len(datasets) == 1:
        _write_model(output_dir / "dataset.json", datasets[0])
        _write_quality_report(
            output_dir / "quality-report.json",
            datasets[0],
            analyze_dataset_quality(datasets[0]),
        )
    else:
        _write_model_collection(output_dir / "datasets.json", datasets)
        _write_quality_report_collection(output_dir / "quality-report.json", datasets)
    _write_model_collection(output_dir / "series.json", series)
    _write_model(output_dir / "chart-spec.json", chart_spec)
    _write_model(output_dir / "video-input.json", video_input)
    _write_model(output_dir / "highlight.json", highlight)
    _write_movements(output_dir / "movement-candidates.json", movements)
    console.print(
        f"[green]CSV {chart_type} chart complete.[/green] "
        f"Used {len(series)} series; outputs saved to {output_dir}"
    )


def _run_csv_analysis(
    *,
    file: Path,
    time_column_name: str,
    value_column_name: str,
    label: str,
    unit: SeriesUnit,
    unit_metadata: UnitMetadata,
    window_minutes: int | None,
    movement_mode: str,
    max_candidates: int,
    primary_movement_id: str | None,
    primary_movement_rank: int | None,
    output_dir: Path,
) -> None:
    dataset = import_csv(file)
    _run_dataset_analysis(
        dataset=dataset,
        time_column_name=time_column_name,
        value_column_name=value_column_name,
        label=label,
        unit=unit,
        unit_metadata=unit_metadata,
        window_minutes=window_minutes,
        movement_mode=movement_mode,
        max_candidates=max_candidates,
        primary_movement_id=primary_movement_id,
        primary_movement_rank=primary_movement_rank,
        output_dir=output_dir,
        completion_label="CSV analysis",
    )


def _run_dataset_analysis(
    *,
    dataset: Dataset,
    time_column_name: str,
    value_column_name: str,
    label: str,
    unit: SeriesUnit,
    unit_metadata: UnitMetadata,
    window_minutes: int | None,
    movement_mode: str,
    max_candidates: int,
    primary_movement_id: str | None,
    primary_movement_rank: int | None,
    output_dir: Path,
    completion_label: str,
) -> None:
    quality_findings = analyze_dataset_quality(dataset)
    series = dataset_to_time_series(
        dataset,
        time_column_name=time_column_name,
        value_column_name=value_column_name,
        label=label,
        unit=unit,
        unit_metadata=unit_metadata,
    )
    highlight, movements, selected_movement_id = _select_movement_analysis(
        series,
        movement_mode=movement_mode,
        window_minutes=window_minutes,
        max_candidates=max_candidates,
        primary_movement_id=primary_movement_id,
        primary_movement_rank=primary_movement_rank,
    )
    chart_spec = ChartSpec.for_time_series(
        series,
        title=dataset.title or "Plotize dataset",
        dataset_id=dataset.dataset_id,
        dataset_revision=dataset.revision,
        movements=movements,
    )
    video_input = VideoInput(
        title=dataset.title or "Plotize dataset",
        label=series.label,
        unit=series.unit,
        unit_metadata=series.unit_metadata,
        formatting=series.formatting,
        chart_spec=chart_spec,
        series=[series],
        points=series.points,
        highlight=highlight,
        movements=movements,
        primary_movement_id=selected_movement_id,
        visible_movement_ids=[movement.id for movement in movements] or None,
    )

    output_dir.mkdir(parents=True, exist_ok=True)
    render_line_exports(chart_spec, [series], output_dir)
    _write_model(output_dir / "dataset.json", dataset)
    _write_quality_report(output_dir / "quality-report.json", dataset, quality_findings)
    _write_series_json_outputs(
        output_dir,
        series,
        highlight,
        video_input,
        movements=movements if movement_mode == "automatic" else None,
    )
    if movements:
        _print_movement_candidates(movements, series)
    console.print(
        f"[green]{completion_label} complete.[/green] Outputs saved to {output_dir}"
    )


def _read_pasted_table_file(path: Path) -> str:
    if not path.is_file():
        raise ValueError(f"Pasted table file does not exist: {path}")
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(f"Pasted table file is not valid UTF-8: {path}") from exc
    except OSError as exc:
        raise ValueError(f"Could not read pasted table file {path}: {exc}") from exc


def _load_demo_series() -> PriceSeries:
    return PriceSeries.model_validate_json(
        DEMO_FIXTURE_PATH.read_text(encoding="utf-8")
    )


async def _run_analysis(
    url: str,
    market_filter: str,
    outcome_filter: str,
    start: datetime,
    end: datetime,
    window_minutes: int | None,
    movement_mode: str,
    max_candidates: int,
    primary_movement_id: str | None,
    primary_movement_rank: int | None,
    output_dir: Path,
) -> None:
    slug = extract_polymarket_slug(url)
    client = PolymarketClient()

    console.print(f"Resolving event metadata for [bold]{slug}[/bold]...")
    event = await client.resolve_event(slug)
    selected_markets = _select_markets(event, market_filter)
    requested_outcomes = _parse_outcome_filter(outcome_filter)
    output_dir.mkdir(parents=True, exist_ok=True)

    generated_count = 0
    skipped_count = 0
    multiple_results = (
        len(selected_markets) > 1
        or any(
            len(_select_outcomes(selected_market, requested_outcomes)) > 1
            for selected_market in selected_markets
        )
        or market_filter.casefold() == "all"
    )
    for selected_market in selected_markets:
        selected_outcomes = _select_outcomes(selected_market, requested_outcomes)
        for selected_outcome in selected_outcomes:
            result_dir = _result_output_dir(
                output_dir,
                selected_market,
                selected_outcome,
                multiple_results=multiple_results,
            )
            try:
                await _analyze_market_outcome(
                    client=client,
                    event=event,
                    market=selected_market,
                    outcome=selected_outcome,
                    start=start,
                    end=end,
                    window_minutes=window_minutes,
                    movement_mode=movement_mode,
                    max_candidates=max_candidates,
                    primary_movement_id=primary_movement_id,
                    primary_movement_rank=primary_movement_rank,
                    output_dir=result_dir,
                )
            except (InvalidPolymarketResponseError, ValueError) as exc:
                if not multiple_results:
                    raise
                skipped_count += 1
                console.print(
                    "[yellow]Skipping[/yellow] "
                    f"{selected_market.title} - {selected_outcome.label}: {exc}"
                )
            else:
                generated_count += 1

    if generated_count == 0:
        raise ValueError(
            f"No results generated. Skipped {skipped_count} market/outcome pair(s)."
        )

    console.print(
        "[green]Analysis complete.[/green] "
        f"Generated {generated_count} result(s), "
        f"skipped {skipped_count} in {output_dir}"
    )


async def _analyze_market_outcome(
    client: PolymarketClient,
    event: EventInfo,
    market: MarketInfo,
    outcome: OutcomeInfo,
    start: datetime,
    end: datetime,
    window_minutes: int | None,
    movement_mode: str,
    max_candidates: int,
    primary_movement_id: str | None,
    primary_movement_rank: int | None,
    output_dir: Path,
) -> None:
    label = f"{market.title} - {outcome.label}"
    console.print(f"Fetching price history for [bold]{label}[/bold]...")
    raw_series = await client.fetch_price_history(
        token_id=outcome.token_id,
        start=start,
        end=end,
        label=label,
    )
    series = normalize_price_series(raw_series)
    highlight, movements, selected_movement_id = _select_movement_analysis(
        series,
        movement_mode=movement_mode,
        window_minutes=window_minutes,
        max_candidates=max_candidates,
        primary_movement_id=primary_movement_id,
        primary_movement_rank=primary_movement_rank,
    )
    chart_spec = ChartSpec.for_time_series(
        series,
        title=event.title,
        movements=movements,
    )
    video_input = VideoInput(
        title=event.title,
        label=series.label,
        unit=series.unit,
        unit_metadata=series.unit_metadata,
        formatting=series.formatting,
        chart_spec=chart_spec,
        series=[series],
        points=series.points,
        highlight=highlight,
        movements=movements,
        primary_movement_id=selected_movement_id,
        visible_movement_ids=[movement.id for movement in movements] or None,
    )

    output_dir.mkdir(parents=True, exist_ok=True)
    render_line_exports(chart_spec, [series], output_dir)
    _write_json_outputs(
        output_dir=output_dir,
        market=market,
        series=series,
        highlight=highlight,
        video_input=video_input,
        movements=movements if movement_mode == "automatic" else None,
    )
    if movements:
        _print_movement_candidates(movements, series)


def _select_movement_analysis(
    series: PriceSeries,
    *,
    movement_mode: str,
    window_minutes: int | None,
    max_candidates: int,
    primary_movement_id: str | None,
    primary_movement_rank: int | None,
) -> tuple[Highlight, list[Movement], str | None]:
    if movement_mode == "legacy-window":
        if window_minutes is None:
            raise ValueError(
                "--window-minutes is required with --movement-mode legacy-window"
            )
        if primary_movement_id is not None or primary_movement_rank is not None:
            raise ValueError(
                "Primary movement selection is only available in automatic mode"
            )
        return find_largest_movement(series, window_minutes), [], None

    if movement_mode != "automatic":
        raise ValueError("--movement-mode must be one of: automatic, legacy-window")
    if window_minutes is not None:
        raise ValueError("--window-minutes requires --movement-mode legacy-window")
    if primary_movement_id is not None and primary_movement_rank is not None:
        raise ValueError(
            "Provide only one of --primary-movement-id or --primary-movement-rank"
        )

    movements = detect_movements(
        series,
        MovementDetectionConfiguration(
            noise_tolerance=AUTOMATIC_MOVEMENT_NOISE_TOLERANCE,
            minimum_movement_size=AUTOMATIC_MOVEMENT_MINIMUM_SIZE,
            max_results=max_candidates,
        ),
    )
    if not movements:
        raise ValueError(
            "No automatic movement candidates were found for the configured thresholds"
        )

    primary_movement = _select_primary_movement(
        movements,
        primary_movement_id=primary_movement_id,
        primary_movement_rank=primary_movement_rank,
    )
    return (
        _highlight_from_movement(primary_movement),
        movements,
        primary_movement.id,
    )


def _select_primary_movement(
    movements: list[Movement],
    *,
    primary_movement_id: str | None,
    primary_movement_rank: int | None,
) -> Movement:
    if primary_movement_id is not None:
        for movement in movements:
            if movement.id == primary_movement_id:
                return movement
        raise ValueError(f"Movement ID was not found: {primary_movement_id}")

    if primary_movement_rank is not None:
        if primary_movement_rank < 1 or primary_movement_rank > len(movements):
            raise ValueError(f"Movement rank must be between 1 and {len(movements)}")
        return movements[primary_movement_rank - 1]

    return movements[0]


def _highlight_from_movement(movement: Movement) -> Highlight:
    return Highlight(
        start_timestamp=movement.start_timestamp,
        end_timestamp=movement.end_timestamp,
        start_value=movement.start_value,
        end_value=movement.end_value,
        change=movement.change,
        absolute_change=movement.absolute_change,
    )


def _print_movement_candidates(movements: list[Movement], series: PriceSeries) -> None:
    console.print("[bold]Movement candidates:[/bold]")
    for rank, movement in enumerate(movements, start=1):
        console.print(
            f"{rank}. {movement.direction} | "
            f"{_format_candidate_timestamp(movement.start_timestamp)} to "
            f"{_format_candidate_timestamp(movement.end_timestamp)} | "
            f"{_format_duration(movement.duration)} | "
            f"{_format_candidate_change(movement.change, series)} | "
            f"score {movement.score:.3f}"
        )


def _format_candidate_change(change: float, series: PriceSeries) -> str:
    if series.unit == "probability":
        return f"{change:+.1%}"
    if series.unit == "percent":
        return f"{change:+,.2f}%"
    if series.unit == "currency":
        return f"{series.unit_metadata.currency_code or 'Currency'} {change:+,.2f}"
    if series.unit == "count":
        return f"{change:+,.0f}"
    return f"{change:+,.2f}"


def _format_candidate_timestamp(timestamp: datetime) -> str:
    return timestamp.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")


def _format_duration(duration: timedelta) -> str:
    total_seconds = int(duration.total_seconds())
    minutes, seconds = divmod(total_seconds, 60)
    hours, minutes = divmod(minutes, 60)
    days, hours = divmod(hours, 24)
    if days:
        return f"{days}d {hours}h" if hours else f"{days}d"
    if hours:
        return f"{hours}h {minutes}m" if minutes else f"{hours}h"
    if minutes:
        return f"{minutes}m"
    return f"{seconds}s"


def _parse_iso_datetime(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"Invalid ISO-8601 datetime: {value}") from exc

    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("Datetime values must include a timezone")

    return parsed.astimezone(UTC)


def _parse_series_unit(value: str) -> SeriesUnit:
    """Validate a CLI unit without inferring or changing user values."""
    allowed_units = {"probability", "percent", "currency", "count", "number", "custom"}
    normalized = value.strip().casefold()
    if normalized not in allowed_units:
        raise ValueError(f"Unit must be one of: {', '.join(sorted(allowed_units))}")
    return normalized  # type: ignore[return-value]


def _parse_bar_sort(value: str) -> str:
    """Validate the explicit order applied before bar rendering."""
    if value not in {"none", "ascending", "descending"}:
        raise ValueError("sort must be one of: none, ascending, descending")
    return value


def _parse_bar_orientation(value: str) -> str:
    """Validate the requested bar orientation or deterministic auto choice."""
    if value not in {"vertical", "horizontal", "auto"}:
        raise ValueError("orientation must be one of: vertical, horizontal, auto")
    return value


def _parse_polymarket_chart_type(value: str) -> str:
    """Validate the explicit chart type for a combined Polymarket event chart."""
    normalized = value.strip().casefold()
    if normalized not in {"line", "bar", "pie", "donut"}:
        raise ValueError("chart-type must be one of: line, bar, pie, donut")
    return normalized


def _parse_csv_multi_format(value: str) -> str:
    """Require an explicit, non-ambiguous multi-series CSV shape."""
    normalized = value.strip().casefold()
    if normalized not in {"wide", "long"}:
        raise ValueError("format must be explicitly set to wide or long")
    return normalized


def _parse_csv_column_names(value: str | None, option_name: str) -> list[str]:
    """Parse a non-empty comma-separated CLI list without guessing intent."""
    if value is None:
        raise ValueError(f"--{option_name} is required")
    values = [item.strip() for item in value.split(",") if item.strip()]
    if not values:
        raise ValueError(f"--{option_name} must include at least one value")
    if len(values) != len(set(values)):
        raise ValueError(f"--{option_name} must not contain duplicates")
    return values


def _resolve_csv_file_labels(paths: list[Path], labels: str | None) -> list[str]:
    """Use explicit labels or deterministic filename stems for file series."""
    if len(paths) < 2:
        raise ValueError("--files must include at least two CSV paths")
    resolved = (
        _parse_csv_column_names(labels, "labels")
        if labels is not None
        else [path.stem for path in paths]
    )
    if len(resolved) != len(paths):
        raise ValueError("--labels must contain exactly one label for each file")
    if len(resolved) != len(set(resolved)):
        raise ValueError("CSV file series labels must be unique")
    return resolved


def _select_chart_series(
    series: list[PriceSeries], selection: str
) -> list[PriceSeries]:
    """Select explicit temporal series by their displayed labels."""
    if selection.strip().casefold() == "all":
        return series
    requested = {
        item.casefold() for item in _parse_csv_column_names(selection, "series")
    }
    selected = [item for item in series if item.label.casefold() in requested]
    if len(selected) != len(requested):
        raise ValueError("--series must name existing series labels")
    return selected


def _resolve_category_chart_type(chart_type: str, series: list[PriceSeries]) -> str:
    """Choose a readable bar orientation without changing selected categories."""
    if chart_type in {"pie", "donut"}:
        return chart_type
    if len(series) < 2:
        raise ValueError("Polymarket bar charts require at least two selected markets")
    if len(series) > 6 or max(len(item.label) for item in series) > 12:
        return "horizontal_bar"
    return "vertical_bar"


def _select_markets(event: EventInfo, market_filter: str) -> list[MarketInfo]:
    requested_markets = _parse_market_filter(market_filter)
    available_markets = top_probability_markets(event)
    if requested_markets is None:
        return available_markets
    if len(requested_markets) > MAX_POLYMARKET_MARKETS:
        raise ValueError(
            f"Select at most {MAX_POLYMARKET_MARKETS} Polymarket markets"
        )

    markets_by_title = {
        market.title.casefold(): market for market in available_markets
    }
    selected_markets: list[MarketInfo] = []
    missing_markets: list[str] = []
    for market_name in requested_markets:
        market = markets_by_title.get(market_name.casefold())
        if market is None:
            missing_markets.append(market_name)
        else:
            selected_markets.append(market)

    if missing_markets:
        all_titles = {market.title.casefold() for market in event.markets}
        outside_top = [
            name for name in missing_markets if name.casefold() in all_titles
        ]
        if outside_top:
            raise ValueError(
                "Market(s) outside the current top 10 by Yes probability: "
                f"{', '.join(outside_top)}"
            )
        available_titles = ", ".join(market.title for market in available_markets)
        raise ValueError(
            "Market(s) not found: "
            f"{', '.join(missing_markets)}. Available markets: {available_titles}"
        )

    return selected_markets


def _parse_market_filter(market_filter: str) -> list[str] | None:
    if market_filter.casefold().strip() == "all":
        return None

    market_names = [name.strip() for name in market_filter.split(",") if name.strip()]
    if not market_names:
        raise ValueError("Market filter must be 'all' or at least one market name")

    return market_names


def _parse_outcome_filter(outcome_filter: str) -> list[str]:
    normalized_outcome = outcome_filter.casefold().strip()
    if normalized_outcome == "both":
        return ["yes", "no"]
    if normalized_outcome in {"yes", "no"}:
        return [normalized_outcome]

    raise ValueError("Outcome must be one of: yes, no, both")


def _select_outcomes(
    market: MarketInfo,
    requested_outcomes: list[str],
) -> list[OutcomeInfo]:
    outcomes_by_label = {
        outcome.label.casefold(): outcome for outcome in market.outcomes
    }
    selected_outcomes: list[OutcomeInfo] = []
    missing_outcomes: list[str] = []
    for outcome_name in requested_outcomes:
        outcome = outcomes_by_label.get(outcome_name.casefold())
        if outcome is None:
            missing_outcomes.append(outcome_name)
        else:
            selected_outcomes.append(outcome)

    if missing_outcomes:
        available_outcomes = ", ".join(outcome.label for outcome in market.outcomes)
        raise ValueError(
            f"Outcome(s) not found for {market.title}: "
            f"{', '.join(missing_outcomes)}. Available outcomes: {available_outcomes}"
        )

    return selected_outcomes


def _select_outcome(market: MarketInfo, outcome_label: str) -> OutcomeInfo:
    outcomes = _select_outcomes(market, [outcome_label])
    return outcomes[0]


def _result_output_dir(
    output_dir: Path,
    market: MarketInfo,
    outcome: OutcomeInfo,
    multiple_results: bool,
) -> Path:
    if not multiple_results:
        return output_dir
    return output_dir / _safe_path_part(market.title) / _safe_path_part(outcome.label)


def _safe_path_part(value: str) -> str:
    safe_value = re.sub(r"[^a-zA-Z0-9._-]+", "-", value.strip()).strip("-")
    return safe_value or "unnamed"


def _parse_transformation_ids(value: str) -> set[str]:
    return {identifier.strip() for identifier in value.split(",") if identifier.strip()}


def _write_import_review(dataset: Dataset, output_dir: Path) -> None:
    review = create_import_review(dataset)
    output_dir.mkdir(parents=True, exist_ok=True)
    _write_model(output_dir / "dataset.json", dataset)
    _write_model(output_dir / "review.json", review)
    console.print(
        "[green]Import review complete.[/green] "
        f"{len(review.findings)} finding(s), "
        f"{len(review.transformations)} proposed transformation(s) in {output_dir}"
    )


def _write_json_outputs(
    output_dir: Path,
    market: MarketInfo,
    series: PriceSeries,
    highlight: Highlight,
    video_input: VideoInput,
    movements: list[Movement] | None = None,
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    _write_model(output_dir / "market.json", market)
    _write_model(output_dir / "series.json", series)
    _write_model(output_dir / "highlight.json", highlight)
    _write_model(output_dir / "video-input.json", video_input)
    if movements is not None:
        _write_movements(output_dir / "movements.json", movements)


def _write_model(output_path: Path, model: BaseModel) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        f"{model.model_dump_json(indent=2, by_alias=True)}\n", encoding="utf-8"
    )


def _write_model_collection(output_path: Path, models: list[BaseModel]) -> None:
    """Write an ordered collection of validated models as one JSON document."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    serialized_models = [
        model.model_dump(mode="json", by_alias=True) for model in models
    ]
    output_path.write_text(
        f"{json.dumps(serialized_models, indent=2)}\n", encoding="utf-8"
    )


def _write_movements(output_path: Path, movements: list[Movement]) -> None:
    serialized_movements = [movement.model_dump(mode="json") for movement in movements]
    output_path.write_text(
        f"{json.dumps(serialized_movements, indent=2)}\n",
        encoding="utf-8",
    )


def _write_quality_report(
    output_path: Path,
    dataset: Dataset,
    findings: list[DataQualityFinding],
) -> None:
    report = {
        "schema": "datareel.quality-report",
        "schema_version": "1.0",
        "dataset_id": dataset.dataset_id,
        "dataset_revision": dataset.revision,
        "findings": [finding.model_dump(exclude_none=True) for finding in findings],
    }
    output_path.write_text(
        f"{json.dumps(report, indent=2)}\n",
        encoding="utf-8",
    )


def _write_quality_report_collection(
    output_path: Path, datasets: list[Dataset]
) -> None:
    """Write one explicit quality report per independently imported CSV file."""
    reports = [
        {
            "schema": "datareel.quality-report",
            "schema_version": "1.0",
            "dataset_id": dataset.dataset_id,
            "dataset_revision": dataset.revision,
            "findings": [
                finding.model_dump(exclude_none=True)
                for finding in analyze_dataset_quality(dataset)
            ],
        }
        for dataset in datasets
    ]
    output_path.write_text(f"{json.dumps(reports, indent=2)}\n", encoding="utf-8")


def _write_demo_json_outputs(
    output_dir: Path,
    series: PriceSeries,
    highlight: Highlight,
    video_input: VideoInput,
) -> None:
    _write_series_json_outputs(output_dir, series, highlight, video_input)


def _write_series_json_outputs(
    output_dir: Path,
    series: PriceSeries,
    highlight: Highlight,
    video_input: VideoInput,
    movements: list[Movement] | None = None,
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    _write_model(output_dir / "series.json", series)
    _write_model(output_dir / "highlight.json", highlight)
    _write_model(output_dir / "video-input.json", video_input)
    if movements is not None:
        _write_movements(output_dir / "movements.json", movements)
