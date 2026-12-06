import json
from pathlib import Path

import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from datareel.charting import render_bar_chart, render_pie_chart
from datareel.cli import app
from datareel.models import ChartSpec
from datareel.tabular import import_csv

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "csv_category_measure.csv"
PIE_FIXTURE_PATH = Path(__file__).parent / "fixtures" / "csv_part_to_whole.csv"
runner = CliRunner()


def test_bar_chart_spec_prepares_sorted_top_n_data_and_auto_orientation() -> None:
    dataset = import_csv(FIXTURE_PATH)

    chart_spec = ChartSpec.for_bar_chart(
        dataset,
        category_field="category",
        measure_field="registrations",
        title="Registrations by region",
        unit="count",
        sort="descending",
        top_n=3,
    )

    chart_spec.validate_for_dataset(dataset)
    assert chart_spec.chart_type == "horizontal_bar"
    assert [datum.category for datum in chart_spec.bar_data] == [
        "Online",
        "International partners",
        "East",
    ]
    assert [datum.value for datum in chart_spec.bar_data] == [210.0, 175.0, 160.0]


def test_bar_chart_spec_supports_explicit_vertical_orientation() -> None:
    dataset = import_csv(FIXTURE_PATH)

    chart_spec = ChartSpec.for_bar_chart(
        dataset,
        category_field="category",
        measure_field="registrations",
        title="Registrations",
        unit="count",
        orientation="vertical",
    )

    assert chart_spec.chart_type == "vertical_bar"


def test_bar_chart_spec_rejects_unsorted_prepared_data() -> None:
    dataset = import_csv(FIXTURE_PATH)
    chart_spec = ChartSpec.for_bar_chart(
        dataset,
        category_field="category",
        measure_field="registrations",
        title="Registrations",
        unit="count",
        sort="descending",
    )
    invalid = chart_spec.model_dump(by_alias=True)
    invalid["bar_data"] = list(reversed(invalid["bar_data"]))

    with pytest.raises(ValidationError, match="descending bar_data must be sorted"):
        ChartSpec.model_validate(invalid)


def test_render_bar_chart_writes_png(tmp_path: Path) -> None:
    dataset = import_csv(FIXTURE_PATH)
    chart_spec = ChartSpec.for_bar_chart(
        dataset,
        category_field="category",
        measure_field="registrations",
        title="Registrations",
        unit="count",
    )
    output_path = tmp_path / "chart.png"

    render_bar_chart(chart_spec, output_path)

    assert output_path.stat().st_size > 0


def test_pie_chart_spec_validates_part_to_whole_data_and_renders_png(
    tmp_path: Path,
) -> None:
    dataset = import_csv(PIE_FIXTURE_PATH)
    chart_spec = ChartSpec.for_pie_chart(
        dataset,
        category_field="segment",
        measure_field="share",
        title="Revenue by segment",
        unit="percent",
        donut=True,
    )
    output_path = tmp_path / "pie.png"

    chart_spec.validate_for_dataset(dataset)
    render_pie_chart(chart_spec, output_path)

    assert chart_spec.chart_type == "donut"
    assert chart_spec.show_slice_labels is True
    assert chart_spec.show_slice_percentages is True
    assert output_path.stat().st_size > 0


def test_pie_chart_rejects_negative_values_and_excessive_categories(
    tmp_path: Path,
) -> None:
    negative_path = tmp_path / "negative.csv"
    negative_path.write_text("segment,share\nA,10\nB,-1\n", encoding="utf-8")
    too_many_path = tmp_path / "many.csv"
    too_many_path.write_text(
        "segment,share\n" + "\n".join(f"S{index},1" for index in range(9)),
        encoding="utf-8",
    )

    with pytest.raises(ValidationError, match="slice values must be non-negative"):
        ChartSpec.for_pie_chart(
            import_csv(negative_path),
            category_field="segment",
            measure_field="share",
            title="Invalid",
        )
    with pytest.raises(ValueError, match="at most 8 categories"):
        ChartSpec.for_pie_chart(
            import_csv(too_many_path),
            category_field="segment",
            measure_field="share",
            title="Too many",
        )


def test_chart_csv_bar_writes_png_and_remotion_input(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(
        "datareel.cli.render_bar_chart",
        lambda _chart_spec, output_path: output_path.write_bytes(b"png"),
    )
    output_dir = tmp_path / "bar-chart"

    result = runner.invoke(
        app,
        [
            "chart-csv-bar",
            "--file",
            str(FIXTURE_PATH),
            "--category-column",
            "category",
            "--value-column",
            "registrations",
            "--title",
            "Registrations by region",
            "--unit",
            "count",
            "--sort",
            "descending",
            "--top-n",
            "3",
            "--output-dir",
            str(output_dir),
        ],
    )

    assert result.exit_code == 0, result.output
    assert {path.name for path in output_dir.iterdir()} == {
        "chart.png",
        "chart-spec.json",
        "dataset.json",
        "quality-report.json",
        "video-input.json",
    }
    video_input = json.loads((output_dir / "video-input.json").read_text("utf-8"))
    assert video_input["chart_spec"]["chart_type"] == "horizontal_bar"
    assert video_input["points"] == []
    assert video_input["highlight"] is None


def test_chart_csv_pie_writes_png_and_remotion_input(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(
        "datareel.cli.render_pie_chart",
        lambda _chart_spec, output_path: output_path.write_bytes(b"png"),
    )
    output_dir = tmp_path / "pie-chart"

    result = runner.invoke(
        app,
        [
            "chart-csv-pie",
            "--file",
            str(PIE_FIXTURE_PATH),
            "--category-column",
            "segment",
            "--value-column",
            "share",
            "--title",
            "Revenue by segment",
            "--unit",
            "percent",
            "--donut",
            "--output-dir",
            str(output_dir),
        ],
    )

    assert result.exit_code == 0, result.output
    video_input = json.loads((output_dir / "video-input.json").read_text("utf-8"))
    assert video_input["chart_spec"]["chart_type"] == "donut"
    assert video_input["chart_spec"]["slice_data"][0]["category"] == "Product"
