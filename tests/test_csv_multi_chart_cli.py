import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from datareel.cli import app
from datareel.dataset_to_price_series import (
    DatasetToTimeSeriesError,
    dataset_to_long_time_series,
    dataset_to_wide_time_series,
)
from datareel.tabular import import_csv

FIXTURE_PATH = Path(__file__).parent / "fixtures"
runner = CliRunner()


def test_wide_format_converts_selected_columns_to_series() -> None:
    series = dataset_to_wide_time_series(
        import_csv(FIXTURE_PATH / "csv_multi_wide.csv"),
        time_column_name="timestamp",
        value_column_names=["OpenAI", "Anthropic", "Google"],
        unit="percent",
    )

    assert [item.label for item in series] == ["OpenAI", "Anthropic", "Google"]
    assert [point.value for point in series[1].points] == [30.0, 38.0]


def test_long_format_converts_time_category_value_to_series() -> None:
    series = dataset_to_long_time_series(
        import_csv(FIXTURE_PATH / "csv_multi_long.csv"),
        time_column_name="timestamp",
        category_column_name="category",
        value_column_name="value",
        unit="percent",
    )

    assert [item.label for item in series] == ["OpenAI", "Anthropic", "Google"]
    assert [point.value for point in series[2].points] == [25.0, 29.0]


def test_multi_series_adapters_omit_missing_and_reject_ambiguous_observations() -> None:
    series = dataset_to_wide_time_series(
        import_csv(FIXTURE_PATH / "csv_multi_wide_missing.csv"),
        time_column_name="timestamp",
        value_column_names=["OpenAI", "Anthropic", "Google"],
        unit="percent",
    )
    assert [len(item.points) for item in series] == [3, 2, 3]
    with pytest.raises(DatasetToTimeSeriesError, match="duplicate timestamp/category"):
        dataset_to_long_time_series(
            import_csv(FIXTURE_PATH / "csv_multi_long_duplicate.csv"),
            time_column_name="timestamp",
            category_column_name="category",
            value_column_name="value",
            unit="percent",
        )


@pytest.mark.parametrize(
    ("chart_type", "expected_chart_type"),
    [("line", "line"), ("bar", "vertical_bar"), ("pie", "pie")],
)
def test_chart_csv_multi_writes_line_bar_and_pie_outputs(
    tmp_path: Path,
    monkeypatch,
    chart_type: str,
    expected_chart_type: str,
) -> None:
    monkeypatch.setattr(
        "datareel.cli.render_line_chart",
        lambda _spec, _series, _highlight, path: path.write_bytes(b"png"),
    )
    monkeypatch.setattr(
        "datareel.cli.render_bar_chart",
        lambda _spec, path: path.write_bytes(b"png"),
    )
    monkeypatch.setattr(
        "datareel.cli.render_pie_chart",
        lambda _spec, path: path.write_bytes(b"png"),
    )
    output_dir = tmp_path / chart_type

    result = runner.invoke(
        app,
        [
            "chart-csv-multi",
            "--file",
            str(FIXTURE_PATH / "csv_multi_wide.csv"),
            "--format",
            "wide",
            "--time-column",
            "timestamp",
            "--value-columns",
            "OpenAI,Anthropic,Google",
            "--chart-type",
            chart_type,
            "--unit",
            "percent",
            "--output-dir",
            str(output_dir),
        ],
    )

    assert result.exit_code == 0, result.output
    assert (output_dir / "chart.png").exists()
    if chart_type == "line":
        assert (output_dir / "chart.html").exists()
    assert (output_dir / "video-input.json").exists()
    video_input = json.loads((output_dir / "video-input.json").read_text("utf-8"))
    assert video_input["chart_spec"]["chart_type"] == expected_chart_type
    if chart_type == "line":
        assert len(video_input["series"]) == 3
    else:
        assert len(video_input["chart_spec"]["category_timeline"]) == 2
        assert (output_dir / "movement-candidates.json").exists()
        primary = video_input["primary_movement_id"]
        selected = next(
            movement
            for movement in video_input["movements"]
            if movement["id"] == primary
        )
        assert selected["series_id"] in video_input["chart_spec"]["data"][
            "series_ids"
        ]


def test_chart_csv_multi_long_and_csv_files_use_shared_output_shape(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(
        "datareel.cli.render_line_chart",
        lambda _spec, _series, _highlight, path: path.write_bytes(b"png"),
    )
    long_output = tmp_path / "long"
    file_output = tmp_path / "files"

    long_result = runner.invoke(
        app,
        [
            "chart-csv-multi",
            "--file",
            str(FIXTURE_PATH / "csv_multi_long.csv"),
            "--format",
            "long",
            "--time-column",
            "timestamp",
            "--category-column",
            "category",
            "--value-column",
            "value",
            "--unit",
            "percent",
            "--output-dir",
            str(long_output),
        ],
    )
    file_result = runner.invoke(
        app,
        [
            "chart-csv-files",
            "--files",
            ",".join(
                str(FIXTURE_PATH / name)
                for name in [
                    "csv_multi_openai.csv",
                    "csv_multi_anthropic.csv",
                    "csv_multi_google.csv",
                ]
            ),
            "--time-column",
            "timestamp",
            "--value-column",
            "value",
            "--labels",
            "OpenAI,Anthropic,Google",
            "--unit",
            "percent",
            "--output-dir",
            str(file_output),
        ],
    )

    assert long_result.exit_code == 0, long_result.output
    assert file_result.exit_code == 0, file_result.output
    assert (long_output / "dataset.json").exists()
    assert (file_output / "datasets.json").exists()
    file_series = json.loads((file_output / "series.json").read_text("utf-8"))
    assert [item["label"] for item in file_series] == [
        "OpenAI",
        "Anthropic",
        "Google",
    ]


def test_chart_csv_multi_requires_an_explicit_non_ambiguous_format(
    tmp_path: Path,
) -> None:
    result = runner.invoke(
        app,
        [
            "chart-csv-multi",
            "--file",
            str(FIXTURE_PATH / "csv_multi_wide.csv"),
            "--format",
            "auto",
            "--time-column",
            "timestamp",
            "--value-columns",
            "OpenAI,Anthropic,Google",
            "--output-dir",
            str(tmp_path),
        ],
    )

    assert result.exit_code == 1
    assert "format must be explicitly set to wide or long" in result.output
