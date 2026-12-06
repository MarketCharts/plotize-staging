import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from datareel.cli import app

FIXTURE_PATH = Path(__file__).parent / "fixtures"
runner = CliRunner()


def test_analyze_csv_writes_current_renderer_outputs(
    tmp_path: Path, monkeypatch
) -> None:
    output_dir = tmp_path / "analysis"
    monkeypatch.setattr(
        "datareel.cli.render_line_chart",
        lambda _chart_spec, _series, _highlight, output_path: output_path.write_bytes(
            b"png"
        ),
    )

    result = runner.invoke(
        app,
        [
            "analyze-csv",
            "--file",
            str(FIXTURE_PATH / "csv_probability_series.csv"),
            "--time-column",
            "observed_at",
            "--value-column",
            "probability",
            "--label",
            "CSV probability",
            "--output-dir",
            str(output_dir),
        ],
    )

    assert result.exit_code == 0, result.output
    assert {path.name for path in output_dir.iterdir()} == {
        "chart.html",
        "chart.png",
        "dataset.json",
        "quality-report.json",
        "series.json",
        "highlight.json",
        "movements.json",
        "video-input.json",
    }
    series = json.loads((output_dir / "series.json").read_text(encoding="utf-8"))
    video_input = json.loads(
        (output_dir / "video-input.json").read_text(encoding="utf-8")
    )
    movements = json.loads((output_dir / "movements.json").read_text(encoding="utf-8"))
    dataset = json.loads((output_dir / "dataset.json").read_text(encoding="utf-8"))
    quality_report = json.loads(
        (output_dir / "quality-report.json").read_text(encoding="utf-8")
    )
    assert dataset["schema"] == "datareel.dataset"
    assert [column["name"] for column in dataset["columns"]] == [
        "observed_at",
        "probability",
        "comment",
    ]
    assert quality_report == {
        "schema": "datareel.quality-report",
        "schema_version": "1.0",
        "dataset_id": dataset["dataset_id"],
        "dataset_revision": 1,
        "findings": [],
    }
    assert [point["value"] for point in series["points"]] == [0.25, 0.6, 0.35]
    assert video_input["points"] == series["points"]
    assert video_input["highlight"]["start_value"] == 0.25
    assert video_input["highlight"]["end_value"] == 0.6
    assert video_input["movements"] == movements
    assert video_input["primary_movement_id"] == movements[0]["id"]
    assert "Movement candidates:" in result.output
    assert (output_dir / "chart.png").stat().st_size > 0


def test_analyze_csv_reports_missing_selected_column(tmp_path: Path) -> None:
    result = runner.invoke(
        app,
        [
            "analyze-csv",
            "--file",
            str(FIXTURE_PATH / "csv_probability_series.csv"),
            "--time-column",
            "missing",
            "--value-column",
            "probability",
            "--label",
            "CSV probability",
            "--output-dir",
            str(tmp_path / "analysis"),
        ],
    )

    assert result.exit_code == 1
    assert "Time column 'missing' was not found" in result.output


@pytest.mark.parametrize(
    ("fixture_name", "value_column", "unit", "extra_arguments"),
    [
        ("csv_count_series.csv", "registrations", "count", []),
        (
            "csv_currency_series.csv",
            "revenue",
            "currency",
            ["--currency-code", "USD"],
        ),
    ],
)
def test_analyze_csv_writes_generic_unit_chart_specs(
    tmp_path: Path,
    monkeypatch,
    fixture_name: str,
    value_column: str,
    unit: str,
    extra_arguments: list[str],
) -> None:
    monkeypatch.setattr(
        "datareel.cli.render_line_chart",
        lambda _chart_spec, _series, _highlight, output_path: output_path.write_bytes(
            b"png"
        ),
    )
    output_dir = tmp_path / unit

    result = runner.invoke(
        app,
        [
            "analyze-csv",
            "--file",
            str(FIXTURE_PATH / fixture_name),
            "--time-column",
            "observed_at",
            "--value-column",
            value_column,
            "--label",
            f"CSV {unit}",
            "--unit",
            unit,
            *extra_arguments,
            "--output-dir",
            str(output_dir),
        ],
    )

    assert result.exit_code == 0, result.output
    video_input = json.loads((output_dir / "video-input.json").read_text("utf-8"))
    assert video_input["chart_spec"]["data"]["series_ids"] == [
        video_input["series"][0]["source"]
    ]
    assert video_input["series"][0]["unit"] == unit
    assert video_input["chart_spec"]["unit"] == unit


def test_analyze_table_file_writes_same_outputs(tmp_path: Path, monkeypatch) -> None:
    output_dir = tmp_path / "analysis"
    monkeypatch.setattr(
        "datareel.cli.render_line_chart",
        lambda _chart_spec, _series, _highlight, output_path: output_path.write_bytes(
            b"png"
        ),
    )

    result = runner.invoke(
        app,
        [
            "analyze-table",
            "--file",
            str(FIXTURE_PATH / "pasted_probability_series.txt"),
            "--time-column",
            "observed_at",
            "--value-column",
            "probability",
            "--label",
            "Pasted probability",
            "--output-dir",
            str(output_dir),
        ],
    )

    assert result.exit_code == 0, result.output
    assert {path.name for path in output_dir.iterdir()} == {
        "chart.html",
        "chart.png",
        "dataset.json",
        "quality-report.json",
        "series.json",
        "highlight.json",
        "movements.json",
        "video-input.json",
    }
    dataset = json.loads((output_dir / "dataset.json").read_text(encoding="utf-8"))
    assert dataset["source"]["type"] == "pasted_table"
    assert dataset["source"]["attributes"]["delimiter"] == ";"


def test_analyze_csv_selects_a_primary_movement_by_rank(
    tmp_path: Path, monkeypatch
) -> None:
    output_dir = tmp_path / "analysis"
    monkeypatch.setattr(
        "datareel.cli.render_line_chart",
        lambda _chart_spec, _series, _highlight, output_path: output_path.write_bytes(
            b"png"
        ),
    )

    result = runner.invoke(
        app,
        [
            "analyze-csv",
            "--file",
            str(FIXTURE_PATH / "csv_probability_series.csv"),
            "--time-column",
            "observed_at",
            "--value-column",
            "probability",
            "--label",
            "CSV probability",
            "--max-candidates",
            "2",
            "--primary-movement-rank",
            "2",
            "--output-dir",
            str(output_dir),
        ],
    )

    assert result.exit_code == 0, result.output
    movements = json.loads((output_dir / "movements.json").read_text(encoding="utf-8"))
    video_input = json.loads(
        (output_dir / "video-input.json").read_text(encoding="utf-8")
    )
    assert len(movements) == 2
    assert video_input["primary_movement_id"] == movements[1]["id"]
    assert video_input["highlight"]["start_value"] == movements[1]["start_value"]


def test_analyze_csv_requires_an_explicit_window_for_legacy_mode(
    tmp_path: Path,
) -> None:
    result = runner.invoke(
        app,
        [
            "analyze-csv",
            "--file",
            str(FIXTURE_PATH / "csv_probability_series.csv"),
            "--time-column",
            "observed_at",
            "--value-column",
            "probability",
            "--label",
            "CSV probability",
            "--movement-mode",
            "legacy-window",
            "--output-dir",
            str(tmp_path / "analysis"),
        ],
    )

    assert result.exit_code == 1
    assert "--window-minutes is required" in result.output


def test_analyze_table_accepts_tab_delimited_text(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        "datareel.cli.render_line_chart",
        lambda _chart_spec, _series, _highlight, output_path: output_path.write_bytes(
            b"png"
        ),
    )

    result = runner.invoke(
        app,
        [
            "analyze-table",
            "--text",
            "observed_at\tprobability\n2026-07-12T12:00:00Z\t0.2\n"
            "2026-07-12T12:10:00Z\t0.5\n",
            "--time-column",
            "observed_at",
            "--value-column",
            "probability",
            "--label",
            "Pasted probability",
            "--output-dir",
            str(tmp_path / "analysis"),
        ],
    )

    assert result.exit_code == 0, result.output
