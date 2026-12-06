"""Exercise the actual Remotion composition at reveal and stroke boundaries."""

import shutil
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from datareel.project_exports import project_video_input, render_project_mp4
from datareel.project_highlights import save_custom_highlight
from datareel.project_workflow import (
    create_table_project,
    set_project_chart,
    set_project_design,
)
from datareel.visual_spec import resolve_chart_visual


@pytest.mark.e2e
def test_line_highlight_consecutive_rendered_frames(tmp_path: Path) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg or not Path("apps/renderer/node_modules/@remotion/cli").is_dir():
        pytest.skip("Install FFmpeg and run npm ci in apps/renderer")

    origin = datetime(2026, 1, 1, tzinfo=UTC)
    text = "timestamp,value\n" + "\n".join(
        f"{(origin + timedelta(days=day)).isoformat()},{20 + day}"
        for day in range(21)
    )
    project = create_table_project(
        text=text,
        locator="inline://frame-regression",
        title="Highlight frame regression",
        input_format="single",
        time_column="timestamp",
        category_column=None,
        value_columns=["value"],
        series_labels=None,
        unit="number",
    )
    project = set_project_design(
        set_project_chart(project, "line"), "dark",
        video_short_edge=360, fps=20, video_duration_seconds=8,
        highlight_zone_color="#ff00ff",
    )
    target_width = resolve_chart_visual(project).layout["plot_box"].width * 360
    envelope_width = min(14, target_width * 0.75 * 0.02)
    end = 9.6  # Days from the first observation.
    start = end - envelope_width * (12 / 0.75) / target_width
    project = save_custom_highlight(
        project, title="A short interval",
        start_timestamp=origin + timedelta(days=start),
        end_timestamp=origin + timedelta(days=end),
    )
    props = project_video_input(project)
    plot = props.visual_spec.layout["plot_box"]
    last_reveal_frame = 144
    release = int(np.ceil(end / 20 * last_reveal_frame))
    assert props.highlight_timeline[0]["start_seconds"] == release / props.fps
    path = tmp_path / "highlight.mp4"
    render_project_mp4(project, path)
    raw = subprocess.check_output(
        [ffmpeg, "-v", "error", "-i", str(path), "-f", "rawvideo",
         "-pix_fmt", "rgb24", "-"], timeout=30,
    )
    frames = np.frombuffer(raw, dtype=np.uint8).reshape(
        -1, props.height, props.width, 3
    ).astype(np.int16)
    # Magenta signal inside the zone, inside the plot but above its data lines.
    y = slice(round((plot.y + plot.height * 0.04) * props.height),
              round((plot.y + plot.height * 0.08) * props.height))
    plot_px = plot.width * props.width
    cross_at = (end - start) * plot_px * 0.75 / envelope_width
    crossing = int(np.ceil(cross_at / 20 * last_reveal_frame))
    assert release + 7 < crossing < release + 50

    def zone_signal(frame: int) -> float:
        domain = max(10, frame / last_reveal_frame * 20 / 0.75)
        midpoint = (plot.x + plot.width * (start + end) / 2 / domain) * props.width
        sample = frames[frame, y, round(midpoint) - 2:round(midpoint) + 3]
        # At 360 px the outline is only a few pixels across. Track its
        # strongest column so subpixel motion and 4:2:0 do not miss the stroke.
        return float(np.max(np.median(sample[:, :, 0] - sample[:, :, 1], axis=0)))

    assert max(zone_signal(frame) for frame in range(release - 3, release)) < 8
    assert zone_signal(release + 8) > 20
    assert abs(zone_signal(crossing - 1) - zone_signal(crossing)) < 10
    assert zone_signal(159) < 8
