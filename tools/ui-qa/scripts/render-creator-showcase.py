"""Render the Phase 9.1 public hero reels from fictional, in-code data."""

import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from datareel.models import UnitMetadata
from datareel.project_exports import export_project
from datareel.project_workflow import (
    create_table_project,
    set_project_chart,
    set_project_design,
)

ROOT = Path(__file__).resolve().parents[3]
SHOWCASE = ROOT / "apps/web/public/showcase"

REELS = (
    (
        "creator-price",
        "The chip rally, in 7 days",
        "line",
        "currency",
        ("Chip index",),
        ((102,), (110,), (108,), (116,), (104,), (126,), (137,)),
        "#171c2b",
        ("#a9bdfa",),
    ),
    (
        "creator-odds",
        "Which launch window leads?",
        "line",
        "percent",
        ("June", "July", "August"),
        (
            (52, 25, 15),
            (60, 27, 9),
            (43, 38, 12),
            (37, 44, 15),
            (30, 48, 18),
            (22, 61, 13),
            (29, 56, 12),
        ),
        "#102822",
        ("#89dbc8", "#ffc587", "#bcb7fa"),
    ),
    (
        "creator-race",
        "Who wins the EV race?",
        "bar",
        "count",
        ("Atlas", "Orbit", "Ridge"),
        (
            (46, 15, 29),
            (52, 22, 33),
            (59, 31, 38),
            (66, 47, 42),
            (70, 65, 50),
            (74, 81, 57),
            (82, 105, 66),
        ),
        "#2a2029",
        ("#ffae84", "#f0a2ce", "#c7a8f4"),
    ),
)


def main() -> None:
    SHOWCASE.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="plotize-public-reels-") as directory:
        for name, title, chart, unit, columns, rows, background, colors in REELS:
            data = ["Date," + ",".join(columns)] + [
                f"2026-01-{day:02d}," + ",".join(map(str, row))
                for day, row in enumerate(rows, 1)
            ]
            project = create_table_project(
                text="\n".join(data),
                locator=f"example:{name}",
                title=title,
                input_format="single" if len(columns) == 1 else "wide",
                time_column="Date",
                category_column=None,
                value_columns=list(columns),
                series_labels=None,
                unit=unit,
                unit_metadata=UnitMetadata(currency_code="USD")
                if unit == "currency"
                else None,
            )
            project = set_project_chart(project, chart)
            project = set_project_design(
                project,
                "dark",
                chart_title=title,
                background_color=background,
                font_family="Barlow",
                title_size=44,
                line_label_size=21,
                axis_label_size=14,
                line_thickness=3,
                show_grid=False,
                fps=60 if name == "creator-odds" else 30,
                video_duration_seconds=6,
                bar_orientation="horizontal" if chart == "bar" else None,
                bar_race_enabled=chart == "bar",
                bar_corner_radius=4,
                axis_minimum=85 if unit == "currency" else None,
                series_labels=dict(
                    zip(
                        project.chart_spec.data.series_ids,
                        ("Jun", "Jul", "Aug") if name == "creator-odds" else columns,
                        strict=True,
                    )
                ),
            )
            project = set_project_design(
                project,
                series_colors=dict(
                    zip(project.chart_spec.data.series_ids, colors, strict=True)
                ),
            )
            project.export_settings.width = 480
            project.export_settings.height = 854
            mp4 = export_project(
                project,
                export_format="mp4",
                output_path=Path(directory) / f"{name}.mp4",
                renderer_path=ROOT / "apps/renderer",
            )
            destination = SHOWCASE / f"{name}.mp4"
            subprocess.run(
                [
                    "ffmpeg",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-y",
                    "-i",
                    str(mp4),
                    "-vf",
                    "scale=in_range=full:out_range=limited:in_color_matrix=bt601:"
                    "out_color_matrix=bt709,format=yuv420p",
                    "-an",
                    "-c:v",
                    "libx264",
                    "-crf",
                    "18",
                    "-color_range",
                    "tv",
                    "-colorspace",
                    "bt709",
                    "-color_primaries",
                    "bt709",
                    "-color_trc",
                    "bt709",
                    "-movflags",
                    "+faststart",
                    str(destination),
                ],
                check=True,
            )
            subprocess.run(
                [
                    "ffmpeg",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-y",
                    "-ss",
                    "5.85",
                    "-i",
                    str(destination),
                    "-frames:v",
                    "1",
                    str(destination.with_suffix(".png")),
                ],
                check=True,
            )


if __name__ == "__main__":
    main()
