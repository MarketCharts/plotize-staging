from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from datareel.charting import render_line_exports
from datareel.models import ChartAnnotation, ChartSpec, TimeSeries, TimeSeriesPoint


def _timestamp_after(days: int) -> datetime:
    return datetime(2026, 1, 1, tzinfo=UTC) + timedelta(days=days)


def _series() -> TimeSeries:
    return TimeSeries(
        source="csv:ai-model-shares",
        label="Anthropic",
        unit="percent",
        points=[
            TimeSeriesPoint(timestamp=_timestamp_after(0), value=24),
            TimeSeriesPoint(timestamp=_timestamp_after(151), value=40),
        ],
    )


def test_line_exports_share_verified_chart_spec_and_write_standalone_html(
    tmp_path: Path,
) -> None:
    series = _series()
    chart_spec = ChartSpec.for_time_series(series, title="AI model share")
    chart_spec = chart_spec.model_copy(
        update={
            "annotations": [
                ChartAnnotation(id="verified-move", kind="note", label="+16 percent")
            ]
        }
    )

    png_path, html_path = render_line_exports(chart_spec, [series], tmp_path)

    assert png_path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    html = html_path.read_text(encoding="utf-8")
    assert "<!doctype html>" in html
    assert "https://" not in html
    assert "const chartSpec =" in html
    assert '"chart_type":"line"' in html
    assert '"source":"csv:ai-model-shares"' in html
    assert "AI model share" in html
    assert "Time" in html
    assert "Percent (percent)" in html
    assert "+16 percent" in html
    assert "Source: csv:ai-model-shares" in html
    assert "addEventListener('mousemove'" in html


def test_line_exports_reject_non_line_specs(tmp_path: Path) -> None:
    series = _series()
    chart_spec = ChartSpec.for_time_series(series, title="AI model share").model_copy(
        update={"chart_type": "pie"}
    )

    with pytest.raises(ValueError, match="line exports require"):
        render_line_exports(chart_spec, [series], tmp_path)
