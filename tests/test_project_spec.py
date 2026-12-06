from datetime import UTC, datetime
from pathlib import Path

import pytest

from datareel.dataset import Cell, Column, DataRow, Dataset, SourceMetadata
from datareel.models import (
    TimeSeries,
    TimeSeriesPoint,
    UnitMetadata,
    ValueFormatSettings,
    format_change,
    format_value,
)
from datareel.project import (
    DesignProfile,
    HighlightSpec,
    ProjectPersistenceError,
    ProjectProvenance,
    ProjectSelection,
    ProjectSourceReference,
    ProjectSpec,
    load_project,
    save_project,
)


def _project() -> ProjectSpec:
    timestamp = datetime(2026, 1, 1, tzinfo=UTC)
    dataset = Dataset(
        dataset_id="dataset-1",
        title="Example",
        source=SourceMetadata(type="csv", locator="input.csv"),
        columns=[Column(id="value", name="value", primitive_type="number")],
        rows=[
            DataRow(
                id="row-1",
                values={"value": Cell(raw="1", value=1.0, state="valid")},
            )
        ],
    )
    series = TimeSeries(
        source="series-1",
        label="Example",
        unit="number",
        points=[TimeSeriesPoint(timestamp=timestamp, value=1.0)],
    )
    return ProjectSpec(
        project_id="project-1",
        title="Example project",
        sources=[
            ProjectSourceReference(
                type="csv", locator="input.csv", imported_at=timestamp
            )
        ],
        datasets=[dataset],
        selection=ProjectSelection(
            input_format="single",
            time_column="timestamp",
            value_columns=["value"],
            unit="number",
        ),
        selected_series=[series],
        design_profile=DesignProfile(
            name="clean",
            background="#ffffff",
            foreground="#162126",
            accent="#075b63",
            muted="#657271",
            font_family="Arial",
        ),
        provenance=ProjectProvenance(datareel_version="0.1.0"),
        created_at=timestamp,
        updated_at=timestamp,
    )


def test_project_round_trip_preserves_reproduction_snapshot(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "project.json"

    save_project(_project(), path)
    loaded = load_project(path)

    assert loaded == _project()
    assert '"schema": "datareel.project"' in path.read_text(encoding="utf-8")
    assert not (path.parent / ".project.json.tmp").exists()


def test_project_round_trip_preserves_optional_ai_context(tmp_path: Path) -> None:
    path = tmp_path / "project.json"
    project = _project().model_copy(
        update={"ai_context": "US consumer price index"}
    )

    save_project(project, path)

    assert load_project(path).ai_context == "US consumer price index"
    assert _project().ai_context is None


def test_project_loader_rejects_missing_and_unknown_versions(tmp_path: Path) -> None:
    with pytest.raises(ProjectPersistenceError, match="does not exist"):
        load_project(tmp_path / "missing.json")

    path = tmp_path / "project.json"
    path.write_text(
        _project().model_dump_json(by_alias=True).replace(
            '"schema_version":"1.0"', '"schema_version":"2.0"'
        ),
        encoding="utf-8",
    )
    with pytest.raises(ProjectPersistenceError, match="Project file is invalid"):
        load_project(path)


def test_legacy_movement_highlight_loads_with_source_type_and_stable_id() -> None:
    payload = {
        "id": "legacy-highlight",
        "series_id": "series-1",
        "start_timestamp": "2026-01-01T00:00:00Z",
        "end_timestamp": "2026-01-02T00:00:00Z",
        "start_value": 10,
        "end_value": 14,
        "signed_change": 4,
        "absolute_change": 4,
        "direction": "increase",
        "movement_type": "trend",
        "source": "detected",
    }

    highlight = HighlightSpec.model_validate(payload)

    assert highlight.id == "legacy-highlight"
    assert highlight.source_type == "movement"
    assert highlight.movement_id is None


def test_legacy_selected_text_migrates_to_canonical_active_copy() -> None:
    payload = _project().model_dump(mode="json", by_alias=True)
    payload["highlights"] = [
        {
            "id": "legacy-copy",
            "series_id": "series-1",
            "start_timestamp": "2026-01-01T00:00:00Z",
            "end_timestamp": "2026-01-01T00:00:00Z",
            "start_value": 1,
            "end_value": 1,
            "signed_change": 0,
            "absolute_change": 0,
            "direction": "unchanged",
            "movement_type": "custom",
            "source": "manual",
            "selected_text": {"highlight_text": "Legacy visible copy"},
        }
    ]
    payload["primary_highlight_id"] = "legacy-copy"

    migrated = ProjectSpec.model_validate(payload)

    assert migrated.highlights[0].active_copy is not None
    assert migrated.highlights[0].active_copy.text == "Legacy visible copy"
    assert migrated.highlights[0].active_copy.source == "manual"


def test_design_profile_validates_follow_threshold() -> None:
    profile = _project().design_profile.model_copy(update={"follow_threshold": 0.78})

    assert profile.follow_threshold == 0.78
    with pytest.raises(ValueError, match="follow_threshold"):
        DesignProfile(
            name="clean",
            background="#ffffff",
            foreground="#162126",
            accent="#075b63",
            muted="#657271",
            font_family="Arial",
            follow_threshold=0.91,
        )


def test_legacy_count_project_normalizes_to_number_with_zero_decimals() -> None:
    legacy = _project().model_dump(mode="json", by_alias=True)
    legacy["selection"]["unit"] = "count"
    legacy["selected_series"][0]["unit"] = "count"

    migrated = ProjectSpec.model_validate(legacy)

    assert migrated.selection.unit == "number"
    assert migrated.selected_series[0].unit == "number"
    assert migrated.design_profile.value_format.decimal_places == 0


def test_value_formatting_preserves_unit_interpretation() -> None:
    assert (
        format_value(
            0.5264, "probability", UnitMetadata(), ValueFormatSettings(decimal_places=2)
        )
        == "52.64%"
    )
    assert (
        format_value(
            52.64, "percent", UnitMetadata(), ValueFormatSettings(decimal_places=1)
        )
        == "52.6%"
    )
    assert (
        format_value(
            1250.5,
            "currency",
            UnitMetadata(currency_code="USD"),
            ValueFormatSettings(decimal_places=2),
        )
        == "$1,250.50"
    )
    assert (
        format_value(
            12.456,
            "custom",
            UnitMetadata(custom_label="kg"),
            ValueFormatSettings(decimal_places=1),
        )
        == "12.5 kg"
    )
    assert (
        format_change(
            0.4,
            0.56,
            "probability",
            UnitMetadata(),
            ValueFormatSettings(decimal_places=0),
        )
        == "+16% percentage points"
    )
