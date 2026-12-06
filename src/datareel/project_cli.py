"""Project-oriented Typer commands for the complete local workflow."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError
from rich.console import Console

from datareel.models import SeriesUnit, UnitMetadata
from datareel.project import load_project, save_project
from datareel.project_exports import export_project
from datareel.project_highlights import (
    add_manual_highlight,
    delete_highlight,
    reorder_highlights,
    select_detected_highlight,
    set_primary_highlight,
    update_highlight,
)
from datareel.project_text import add_project_research, generate_project_text
from datareel.project_workflow import (
    ProjectWorkflowError,
    built_in_design_profile,
    create_csv_files_project,
    create_csv_project,
    create_polymarket_project,
    create_table_project,
    recommend_charts,
    set_project_ai_context,
    set_project_chart,
)
from datareel.text_generation import HttpJsonTextProvider

project_app = typer.Typer(help="Create, inspect, and edit reproducible projects.")
project_chart_app = typer.Typer(help="Select the chart stored in a project.")
project_highlights_app = typer.Typer(help="List and edit project highlights.")
project_text_app = typer.Typer(help="Generate text from verified project facts.")
project_research_app = typer.Typer(help="Add optional cited research context.")
project_design_app = typer.Typer(help="Select a constrained design profile.")
project_app.add_typer(project_chart_app, name="chart")
project_app.add_typer(project_highlights_app, name="highlights")
project_app.add_typer(project_text_app, name="text")
project_app.add_typer(project_research_app, name="research")
project_app.add_typer(project_design_app, name="design")
console = Console(stderr=True)


@project_app.command("create")
def create_project_command(
    source: Annotated[str, typer.Option("--source")],
    output: Annotated[Path, typer.Option("--output")] = Path("project.json"),
    title: Annotated[str | None, typer.Option("--title")] = None,
    url: Annotated[str | None, typer.Option("--url")] = None,
    file: Annotated[Path | None, typer.Option("--file")] = None,
    files: Annotated[str | None, typer.Option("--files")] = None,
    text: Annotated[str | None, typer.Option("--text")] = None,
    table_file: Annotated[Path | None, typer.Option("--table-file")] = None,
    input_format: Annotated[str, typer.Option("--format")] = "single",
    time_column: Annotated[str | None, typer.Option("--time-column")] = None,
    category_column: Annotated[str | None, typer.Option("--category-column")] = None,
    value_column: Annotated[str | None, typer.Option("--value-column")] = None,
    value_columns: Annotated[str | None, typer.Option("--value-columns")] = None,
    labels: Annotated[str | None, typer.Option("--labels")] = None,
    unit: Annotated[str, typer.Option("--unit")] = "number",
    currency_code: Annotated[str | None, typer.Option("--currency-code")] = None,
    custom_unit_label: Annotated[
        str | None, typer.Option("--custom-unit-label")
    ] = None,
    markets: Annotated[str, typer.Option("--markets")] = "all",
    outcome: Annotated[str, typer.Option("--outcome")] = "yes",
    start: Annotated[str | None, typer.Option("--start")] = None,
    end: Annotated[str | None, typer.Option("--end")] = None,
    max_candidates: Annotated[int, typer.Option("--max-candidates")] = 12,
) -> None:
    """Create a project snapshot from one explicitly interpreted local source."""
    try:
        resolved_source = source.strip().casefold()
        resolved_unit = _parse_unit(unit)
        metadata = UnitMetadata(
            currency_code=currency_code,
            custom_label=custom_unit_label,
        )
        selected_values = (
            []
            if resolved_source == "polymarket"
            else _selected_values(value_column, value_columns)
        )
        selected_labels = _optional_list(labels)
        resolved_title = title or _default_title(resolved_source, file, files)
        if resolved_source == "csv":
            if file is None:
                raise ProjectWorkflowError("--file is required for source csv")
            project = create_csv_project(
                path=file,
                title=resolved_title,
                input_format=input_format,
                time_column=time_column,
                category_column=category_column,
                value_columns=selected_values,
                series_labels=selected_labels,
                unit=resolved_unit,
                unit_metadata=metadata,
                max_candidates=max_candidates,
            )
        elif resolved_source == "csv-files":
            paths = [Path(item) for item in _required_list(files, "files")]
            if time_column is None or len(selected_values) != 1:
                raise ProjectWorkflowError(
                    "csv-files requires --time-column and one --value-column"
                )
            project = create_csv_files_project(
                paths=paths,
                title=resolved_title,
                time_column=time_column,
                value_column=selected_values[0],
                labels=selected_labels,
                unit=resolved_unit,
                unit_metadata=metadata,
                max_candidates=max_candidates,
            )
        elif resolved_source == "table":
            table_text, locator = _read_table_input(text, table_file)
            project = create_table_project(
                text=table_text,
                locator=locator,
                title=resolved_title,
                input_format=input_format,
                time_column=time_column,
                category_column=category_column,
                value_columns=selected_values,
                series_labels=selected_labels,
                unit=resolved_unit,
                unit_metadata=metadata,
                max_candidates=max_candidates,
            )
        elif resolved_source == "polymarket":
            if url is None or start is None or end is None:
                raise ProjectWorkflowError(
                    "polymarket requires --url, --start, and --end"
                )
            project = asyncio.run(
                create_polymarket_project(
                    url=url,
                    title=title,
                    markets=markets,
                    outcome=outcome,
                    start=_parse_datetime(start),
                    end=_parse_datetime(end),
                    max_candidates=max_candidates,
                )
            )
        else:
            raise ProjectWorkflowError(
                "source must be polymarket, csv, csv-files, or table"
            )
        save_project(project, output)
        console.print(f"[green]Project created.[/green] {output}")
    except (OSError, ValidationError, ValueError) as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc


@project_app.command("inspect")
def inspect_project_command(project_file: Annotated[Path, typer.Argument()]) -> None:
    """Print the saved selections and current project workflow state."""
    try:
        project = load_project(project_file)
    except ValueError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc
    console.print(f"[bold]{project.title}[/bold] ({project.project_id})")
    console.print(
        f"Sources: {len(project.sources)} | Datasets: {len(project.datasets)} | "
        f"Series: {len(project.selected_series)}"
    )
    chart = project.chart_spec.chart_type if project.chart_spec else "not selected"
    console.print(
        f"Chart: {chart} | Movements: {len(project.movement_candidates)} | "
        f"Highlights: {len(project.highlights)} | Design: {project.design_profile.name}"
    )
    for index, dataset in enumerate(project.datasets, start=1):
        columns = ", ".join(
            f"{column.name} ({column.primitive_type})" for column in dataset.columns
        )
        open_findings = [
            finding for finding in dataset.quality_findings if finding.status == "open"
        ]
        console.print(
            f"Dataset {index}: revision {dataset.revision} | "
            f"{len(dataset.rows)} rows | columns: {columns}"
        )
        console.print(f"Open quality findings: {len(open_findings)}")
        for finding in open_findings:
            console.print(f"- {finding.severity}: {finding.message}")


@project_app.command("recommend")
def recommend_project_command(
    project_file: Annotated[Path, typer.Argument()],
) -> None:
    """Calculate and save deterministic chart recommendations."""
    try:
        project = recommend_charts(load_project(project_file))
        save_project(project, project_file)
    except ValueError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc
    for recommendation in project.chart_recommendations:
        status = "compatible" if recommendation.compatible else "incompatible"
        console.print(
            f"{recommendation.chart_type}: {status} | "
            f"{recommendation.score:.2f} | {recommendation.reason}"
        )


@project_chart_app.command("set")
def set_chart_command(
    project_file: Annotated[Path, typer.Argument()],
    chart_type: Annotated[str, typer.Option("--chart-type")],
) -> None:
    """Store the user's final compatible chart choice."""
    try:
        project = set_project_chart(
            load_project(project_file), chart_type.strip().casefold()
        )
        save_project(project, project_file)
    except ValueError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc
    console.print(f"[green]Chart selected:[/green] {project.chart_spec.chart_type}")


@project_highlights_app.command("list")
def list_highlights_command(
    project_file: Annotated[Path, typer.Argument()],
) -> None:
    """List detected candidates and saved editable highlights."""
    try:
        project = load_project(project_file)
    except ValueError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc
    console.print("[bold]Detected movement candidates[/bold]")
    for rank, movement in enumerate(project.movement_candidates, start=1):
        console.print(
            f"{rank}. {movement.id} | {movement.direction} | "
            f"{movement.change:+g} | score {movement.score:.3f}"
        )
    console.print("[bold]Saved highlights[/bold]")
    for highlight in sorted(project.highlights, key=lambda item: item.display_order):
        primary = " primary" if highlight.id == project.primary_highlight_id else ""
        console.print(
            f"{highlight.display_order + 1}. {highlight.id}{primary} | "
            f"{highlight.direction} | {highlight.signed_change:+g} | "
            f"{'enabled' if highlight.enabled else 'disabled'}"
        )


@project_highlights_app.command("select")
def select_highlight_command(
    project_file: Annotated[Path, typer.Argument()],
    movement_id: Annotated[str | None, typer.Option("--movement-id")] = None,
    rank: Annotated[int | None, typer.Option("--rank")] = None,
    highlight_id: Annotated[str | None, typer.Option("--highlight-id")] = None,
    existing_highlight_id: Annotated[
        str | None, typer.Option("--existing-highlight-id")
    ] = None,
) -> None:
    """Select a detected candidate or an existing saved highlight as primary."""
    try:
        project = load_project(project_file)
        if existing_highlight_id is not None:
            if movement_id is not None or rank is not None or highlight_id is not None:
                raise ProjectWorkflowError(
                    "--existing-highlight-id cannot be combined with movement options"
                )
            project = set_primary_highlight(project, existing_highlight_id)
        else:
            project = select_detected_highlight(
                project,
                movement_id=movement_id,
                rank=rank,
                highlight_id=highlight_id,
            )
        save_project(project, project_file)
    except ValueError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc
    console.print(f"[green]Primary highlight:[/green] {project.primary_highlight_id}")


@project_highlights_app.command("add")
def add_highlight_command(
    project_file: Annotated[Path, typer.Argument()],
    series_id: Annotated[str, typer.Option("--series")],
    start: Annotated[str, typer.Option("--start")],
    end: Annotated[str, typer.Option("--end")],
    highlight_id: Annotated[str | None, typer.Option("--id")] = None,
    title: Annotated[str | None, typer.Option("--title")] = None,
    annotation: Annotated[str | None, typer.Option("--annotation")] = None,
) -> None:
    """Create a manual highlight from exact observed timestamps."""
    try:
        project = add_manual_highlight(
            load_project(project_file),
            series_id=series_id,
            start_timestamp=_parse_datetime(start),
            end_timestamp=_parse_datetime(end),
            highlight_id=highlight_id,
            title=title,
            annotation=annotation,
        )
        save_project(project, project_file)
    except ValueError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc
    console.print("[green]Manual highlight added.[/green]")


@project_highlights_app.command("update")
def update_highlight_command(
    project_file: Annotated[Path, typer.Argument()],
    highlight_id: Annotated[str, typer.Argument()],
    series_id: Annotated[str | None, typer.Option("--series")] = None,
    start: Annotated[str | None, typer.Option("--start")] = None,
    end: Annotated[str | None, typer.Option("--end")] = None,
    enabled: Annotated[bool | None, typer.Option("--enabled/--disabled")] = None,
    title: Annotated[str | None, typer.Option("--title")] = None,
    annotation: Annotated[str | None, typer.Option("--annotation")] = None,
) -> None:
    """Edit a highlight and recalculate facts from verified observed points."""
    try:
        project = update_highlight(
            load_project(project_file),
            highlight_id,
            series_id=series_id,
            start_timestamp=_parse_datetime(start) if start else None,
            end_timestamp=_parse_datetime(end) if end else None,
            enabled=enabled,
            title=title,
            annotation=annotation,
        )
        save_project(project, project_file)
    except ValueError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc
    console.print("[green]Highlight updated.[/green]")


@project_highlights_app.command("delete")
def delete_highlight_command(
    project_file: Annotated[Path, typer.Argument()],
    highlight_id: Annotated[str, typer.Argument()],
) -> None:
    """Delete a saved highlight without changing movement candidates."""
    try:
        project = delete_highlight(load_project(project_file), highlight_id)
        save_project(project, project_file)
    except ValueError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc
    console.print("[green]Highlight deleted.[/green]")


@project_highlights_app.command("reorder")
def reorder_highlights_command(
    project_file: Annotated[Path, typer.Argument()],
    ids: Annotated[str, typer.Option("--ids")],
) -> None:
    """Set the complete highlight display order."""
    try:
        project = reorder_highlights(
            load_project(project_file), _required_list(ids, "ids")
        )
        save_project(project, project_file)
    except ValueError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc
    console.print("[green]Highlights reordered.[/green]")


@project_text_app.command("generate")
def generate_text_command(
    project_file: Annotated[Path, typer.Argument()],
    mode: Annotated[str, typer.Option("--mode")] = "fact",
    provider: Annotated[str, typer.Option("--provider")] = "deterministic",
    ai_context: Annotated[str | None, typer.Option("--ai-context")] = None,
) -> None:
    """Generate validated presentation text from the primary highlight facts."""
    try:
        normalized_mode = mode.strip().casefold()
        if normalized_mode not in {"fact", "story"}:
            raise ProjectWorkflowError("mode must be fact or story")
        normalized_provider = provider.strip().casefold()
        if normalized_provider == "deterministic":
            text_provider = None
        elif normalized_provider == "http":
            text_provider = HttpJsonTextProvider.from_environment()
        else:
            raise ProjectWorkflowError("provider must be deterministic or http")
        project = load_project(project_file)
        if ai_context is not None:
            project = set_project_ai_context(project, ai_context)
        project = generate_project_text(
            project,
            mode=normalized_mode,
            provider=text_provider,
        )
        save_project(project, project_file)
    except ValueError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc
    record = project.generated_text[-1]
    console.print(f"[green]{record.generated_text.highlight_text}[/green]")
    if record.fallback_used:
        console.print(f"Fallback used: {record.fallback_reason}")


@project_research_app.command("add")
def add_research_command(
    project_file: Annotated[Path, typer.Argument()],
    highlight_id: Annotated[str, typer.Option("--highlight-id")],
    title: Annotated[str, typer.Option("--title")],
    source: Annotated[str, typer.Option("--source")],
    source_url: Annotated[str, typer.Option("--url")],
    publication_date: Annotated[str, typer.Option("--publication-date")],
    summary: Annotated[str, typer.Option("--summary")],
    confidence: Annotated[float, typer.Option("--confidence")],
    relationship: Annotated[str, typer.Option("--relationship")],
    event_date: Annotated[str | None, typer.Option("--event-date")] = None,
) -> None:
    """Attach a user-reviewed citation as optional non-causal context."""
    try:
        normalized_relationship = relationship.strip().casefold().replace("-", "_")
        allowed = {
            "occurred_during",
            "occurred_shortly_before",
            "possibly_related",
        }
        if normalized_relationship not in allowed:
            raise ProjectWorkflowError(
                f"relationship must be one of: {', '.join(sorted(allowed))}"
            )
        project = add_project_research(
            load_project(project_file),
            highlight_id=highlight_id,
            title=title,
            source=source,
            source_url=source_url,
            publication_date=date.fromisoformat(publication_date),
            event_date=date.fromisoformat(event_date) if event_date else None,
            summary=summary,
            confidence=confidence,
            relationship=normalized_relationship,
        )
        save_project(project, project_file)
    except ValueError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc
    console.print("[green]Cited research added.[/green]")


@project_design_app.command("set")
def set_design_command(
    project_file: Annotated[Path, typer.Argument()],
    profile: Annotated[str, typer.Option("--profile")],
) -> None:
    """Select one built-in renderer-independent design profile."""
    try:
        project = load_project(project_file)
        project = project.model_copy(
            update={"design_profile": built_in_design_profile(profile)}
        )
        save_project(project, project_file)
    except ValueError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc
    console.print(f"[green]Design selected:[/green] {profile}")


def export_project_command(
    project_file: Annotated[Path, typer.Argument()],
    export_format: Annotated[str, typer.Option("--format")],
    output: Annotated[Path, typer.Option("--output")],
    renderer_path: Annotated[Path | None, typer.Option("--renderer-path")] = None,
) -> None:
    """Export a saved project as PNG, self-contained HTML, or MP4."""
    try:
        normalized = export_format.strip().casefold()
        if normalized not in {"png", "html", "mp4"}:
            raise ProjectWorkflowError("format must be png, html, or mp4")
        export_project(
            load_project(project_file),
            output_path=output,
            export_format=normalized,
            renderer_path=renderer_path,
        )
    except ValueError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc
    console.print(f"[green]Export complete.[/green] {output}")


def _parse_unit(value: str) -> SeriesUnit:
    normalized = value.strip().casefold()
    allowed = {"probability", "percent", "currency", "count", "number", "custom"}
    if normalized not in allowed:
        raise ProjectWorkflowError(f"unit must be one of: {', '.join(sorted(allowed))}")
    return normalized  # type: ignore[return-value]


def _selected_values(single: str | None, multiple: str | None) -> list[str]:
    if single and multiple:
        raise ProjectWorkflowError("Use one of --value-column and --value-columns")
    return _required_list(multiple or single, "value-column(s)")


def _required_list(value: str | None, name: str) -> list[str]:
    if value is None:
        raise ProjectWorkflowError(f"--{name} is required")
    values = [item.strip() for item in value.split(",") if item.strip()]
    if not values:
        raise ProjectWorkflowError(f"--{name} must not be empty")
    if len(set(values)) != len(values):
        raise ProjectWorkflowError(f"--{name} must not contain duplicates")
    return values


def _optional_list(value: str | None) -> list[str] | None:
    return _required_list(value, "labels") if value is not None else None


def _parse_datetime(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ProjectWorkflowError("datetime options must include a timezone")
    return parsed.astimezone(UTC)


def _read_table_input(text: str | None, path: Path | None) -> tuple[str, str]:
    if (text is None) == (path is None):
        raise ProjectWorkflowError("Use exactly one of --text and --table-file")
    if path is None:
        return text or "", "inline"
    if not path.is_file():
        raise ProjectWorkflowError(f"Table file does not exist: {path}")
    return path.read_text(encoding="utf-8-sig"), str(path.resolve())


def _default_title(source: str, file: Path | None, files: str | None) -> str:
    if file is not None:
        return file.stem
    if files:
        return " / ".join(Path(item.strip()).stem for item in files.split(","))
    return f"Plotize {source} project"
