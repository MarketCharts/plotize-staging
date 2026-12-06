"""Reproduce the Phase 9.2 public media offline; never read customer projects."""

import json
import subprocess
from datetime import UTC, date, datetime, time
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw

from datareel.design_images import design_image_scope, normalize_design_image
from datareel.project import (
    BackgroundGradient,
    BackgroundImage,
    DesignImageRef,
    GradientStop,
    HighlightText,
    ResearchCitation,
    ResearchHighlightSpec,
    SeriesIcon,
)
from datareel.project_exports import export_project
from datareel.project_highlights import save_custom_highlight
from datareel.project_workflow import (
    create_table_project,
    set_project_chart,
    set_project_design,
)

ROOT = Path(__file__).resolve().parents[3]
ASSETS = ROOT / "apps/web/public/showcase"
INPUTS = json.loads(
    (ROOT / "apps/web/src/lib/marketing-samples.json").read_text(encoding="utf-8")
)


def temporal_project(rows, source, title, *, unit, chart="line"):
    columns = rows[0][1:]
    project = create_table_project(
        text="\n".join(",".join(row) for row in rows),
        locator=source,
        title=title,
        input_format="wide" if len(columns) > 1 else "single",
        time_column=rows[0][0],
        category_column=None,
        value_columns=columns,
        series_labels=None,
        unit=unit,
    )
    return set_project_chart(project, chart)


def sized(project, *, aspect="9:16"):
    width, height = (480, 854) if aspect == "9:16" else (640, 360)
    project.export_settings.width = project.export_settings.png_width = width
    project.export_settings.height = height
    return project


def still(project, name):
    export_project(project, export_format="png", output_path=ASSETS / f"{name}.png")


def clip(project, name, directory):
    raw = export_project(
        project,
        export_format="mp4",
        output_path=directory / f"{name}.mp4",
        renderer_path=ROOT / "apps/renderer",
    )
    subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(raw),
            "-vf",
            "scale=in_range=full:out_range=limited:in_color_matrix=bt601:"
            "out_color_matrix=bt709,format=yuv420p",
            "-an",
            "-c:v",
            "libx264",
            "-crf",
            "19",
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
            str(ASSETS / f"{name}.mp4"),
        ],
        check=True,
    )


def asset(data, images):
    normalized = normalize_design_image(data)
    digest = sha256(normalized).hexdigest()
    images[digest[:32]] = normalized
    return DesignImageRef(asset_id=digest[:32], sha256=digest)


def wind_projects():
    rows = INPUTS["wind"]
    title = "A week of wind power"
    plain = temporal_project(rows, "example:wind", title, unit="count")
    plain = sized(
        set_project_design(
            plain,
            "clean",
            title_size=39,
            line_label_size=17,
            axis_label_size=13,
            fps=30,
            video_duration_seconds=6,
        )
    )
    studio = sized(
        set_project_design(
            plain,
            "dark",
            title_color="#D7F9E9",
            title_stroke_size=1,
            title_stroke_color="#19283C",
            font_family="Barlow Condensed",
            background_gradient=BackgroundGradient(
                kind="linear",
                angle=145,
                stops=[
                    GradientStop(color="#092923", position=0),
                    GradientStop(color="#182943", position=1),
                ],
            ),
            show_grid=False,
            line_thickness=3,
        )
    )
    annotated = save_custom_highlight(
        studio,
        title="North takes the lead",
        start_timestamp=datetime(2026, 1, 2, tzinfo=UTC),
        end_timestamp=datetime(2026, 1, 3, tzinfo=UTC),
    )
    return plain, studio, annotated


def wind_assets(directory):
    title = "A week of wind power"
    rows = INPUTS["wind"]
    plain, studio, annotated = wind_projects()
    still(plain, "demo-wind-chart")
    still(studio, "demo-wind-studio")
    still(annotated, "demo-wind-story")
    clip(annotated, "demo-wind-story", directory)

    editorial = temporal_project(rows, "example:wind", title, unit="count", chart="bar")
    editorial = sized(
        set_project_design(
            editorial,
            "editorial",
            aspect_ratio="16:9",
            font_family="Spectral",
            title_size=35,
            title_color="#202B2E",
            line_label_size=17,
            axis_label_size=14,
            bar_orientation="horizontal",
            show_bar_axes=False,
        ),
        aspect="16:9",
    )
    still(editorial, "demo-wind-editorial")

    images = {}
    photo = asset(
        (ROOT / "tools/ui-qa/fixtures/marketing-wind-photo.jpg").read_bytes(),
        images,
    )
    icon_styles = {}
    for index, series in enumerate(plain.selected_series):
        tile = Image.new("RGB", (72, 72), "#E5FAEF")
        pen = ImageDraw.Draw(tile)
        for offset in range(index + 1):
            x = 20 + offset * 14
            pen.line((x, 47, x, 26), "#215843", width=5)
        buffer = BytesIO()
        tile.save(buffer, format="PNG")
        icon_styles[series.source] = SeriesIcon(
            asset=asset(buffer.getvalue(), images), size=20
        )
    photo_design = sized(
        set_project_design(
            plain,
            "dark",
            title_size=39,
            font_family="Barlow",
            show_grid=False,
            background_image=BackgroundImage(asset=photo, overlay_opacity=0.56),
            series_colors=dict(
                zip(icon_styles, ("#91EBD5", "#FFD395", "#D7C8FF"), strict=True)
            ),
            series_icons=icon_styles,
        )
    )
    with design_image_scope(images):
        still(photo_design, "demo-wind-photo")


def market_projects():
    market = INPUTS["market"]
    rows = [["Timestamp", "Yes"], *market["observations"]]
    project = temporal_project(
        rows,
        market["url"],
        "GPT-5 odds: August 7",
        unit="probability",
    )
    series = project.selected_series[0]
    project = sized(
        set_project_design(
            project,
            "dark",
            title_size=40,
            font_family="Barlow",
            line_label_size=18,
            axis_label_size=13,
            show_grid=False,
            line_thickness=3,
            fps=30,
            video_duration_seconds=6,
            background_color="#142D29",
            decimal_places=2,
            series_labels={series.source: "Yes"},
        )
    )
    events = []
    for index, source in enumerate(market["events"]):
        day = date.fromisoformat(source["date"])
        events.append(
            ResearchHighlightSpec(
                id=f"public-event-{index}",
                event_date=day,
                start_timestamp=max(
                    series.points[0].timestamp, datetime.combine(day, time.min, UTC)
                ),
                end_timestamp=min(
                    series.points[-1].timestamp, datetime.combine(day, time.max, UTC)
                ),
                headline=source["title"],
                summary=source["title"],
                relevance=1,
                citations=[
                    ResearchCitation(
                        title=source["title"],
                        publisher=source["publisher"],
                        url=source["url"],
                        publication_date=day,
                    )
                ],
                selected=True,
                display_order=index,
                selected_text=HighlightText(highlight_text=source["title"]),
            )
        )
    with_story = sized(
        set_project_design(
            project.model_copy(update={"research_highlights": events}),
            video_duration_seconds=9,
        )
    )
    return project, with_story


def market_assets(directory):
    plain, with_story = market_projects()
    for project, asset_name in (
        (plain, "demo-market"),
        (with_story, "demo-market-story"),
    ):
        still(project, asset_name)
        clip(project, asset_name, directory)


if __name__ == "__main__":
    with TemporaryDirectory(prefix="plotize-product-demos-") as directory:
        wind_assets(Path(directory))
        market_assets(Path(directory))
