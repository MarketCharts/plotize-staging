"""Build offline line timing/width artifacts for real Remotion frame inspection."""

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from datareel.project_exports import project_video_input, render_project_png
from datareel.project_highlights import add_manual_highlight
from datareel.project_workflow import (
    create_csv_project,
    set_project_chart,
    set_project_design,
)

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "tools/ui-qa/ui-qa-results/line-timing"


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    project = create_csv_project(
        path=ROOT / "tests/fixtures/csv_multi_wide.csv",
        title="Line reveal and thickness verification", input_format="wide",
        time_column="timestamp", category_column=None,
        value_columns=["OpenAI", "Anthropic", "Google"],
        series_labels=None, unit="percent",
    )
    project = set_project_design(
        set_project_chart(project, "line"), video_duration_seconds=60,
        line_thickness=6,
    )
    series = project.selected_series[0]
    for index, candidate in enumerate(project.selected_series):
        project = add_manual_highlight(
            project, highlight_id=f"story-{index}", series_id=candidate.source,
            start_timestamp=candidate.points[0].timestamp,
            end_timestamp=candidate.points[-1].timestamp,
        )
    props = project_video_input(project)
    (OUTPUT / "props.json").write_text(props.model_dump_json(), encoding="utf-8")
    render_project_png(project, OUTPUT / "preview.png")
    diagnostics = []
    start = series.points[0].timestamp.timestamp()
    end = series.points[-1].timestamp.timestamp()
    reveal_frame = 59 * props.fps
    for fraction in [0, .8, .9, .95, .98, 1]:
        frame = min(round(fraction * 60 * props.fps), 60 * props.fps - 1)
        progress = min(frame / reveal_frame, 1)
        diagnostics.append({
            "frame": frame, "video_seconds": frame / props.fps,
            "progress": progress, "timestamp": start + progress * (end - start),
        })
    (OUTPUT / "diagnostics.json").write_text(json.dumps(diagnostics, indent=2))
    print(json.dumps(diagnostics, indent=2))


def inspect_widths():
    """Compare native-pixel stroke coverage away from text, axes and endpoints."""
    props = json.loads((OUTPUT / "props.json").read_text(encoding="utf-8"))
    visual = props["visual_spec"]
    plot = visual["layout"]["plot_box"]
    width, height = props["width"], props["height"]
    left = round((plot["x"] + plot["width"] * .2) * width)
    right = round((plot["x"] + plot["width"] * .55) * width)
    top = round(plot["y"] * height)
    bottom = round((plot["y"] + plot["height"]) * height)
    measurements = {}
    for name in ["preview.png", "final-06.png"]:
        pixels = np.asarray(Image.open(OUTPUT / name).convert("RGB"), dtype=float)
        strokes = []
        for series in visual["series"]:
            color = series["color"].lstrip("#")
            rgb = np.array([int(color[i:i + 2], 16) for i in (0, 2, 4)])
            mask = np.linalg.norm(pixels[top:bottom, left:right] - rgb, axis=2) < 45
            centers = []
            counts = []
            for column in range(mask.shape[1]):
                rows = np.flatnonzero(mask[:, column])
                if len(rows):
                    centers.append((column, float(np.mean(rows))))
                    counts.append(len(rows))
            slope = np.polyfit(*np.array(centers).T, 1)[0]
            strokes.append(float(np.median(counts) / np.sqrt(1 + slope ** 2)))
        measurements[name] = strokes
    for preview, export in zip(*measurements.values(), strict=True):
        assert abs(preview - export) < 1.25, measurements
        assert abs(export - 6) < 1.25, measurements
    (OUTPUT / "stroke-measurements.json").write_text(json.dumps(measurements, indent=2))
    print(json.dumps(measurements, indent=2))


if __name__ == "__main__":
    if "--inspect-widths" in sys.argv:
        inspect_widths()
    else:
        main()
