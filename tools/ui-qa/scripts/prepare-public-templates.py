"""Build public template snapshots and browser inputs from reviewed bundled examples."""

import argparse
import json
import runpy
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from datareel.models import UnitMetadata
from datareel.project_exports import project_video_input
from datareel.project_workflow import set_project_design
from datareel.public_templates import build_template_project

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DEMO = ROOT / "apps/web/public/demo"
PRODUCT = runpy.run_path(str(HERE / "render-product-demos.py"))
REELS = runpy.run_path(str(HERE / "render-creator-showcase.py"))["REELS"]


def table(asset, title, labels, values, *, chart, unit, background, colors):
    rows = [
        ["Date", *labels],
        *[
            [f"2026-01-{index:02d}", *map(str, row)]
            for index, row in enumerate(values, 1)
        ],
    ]
    project = PRODUCT["temporal_project"](
        rows, f"example:{asset}", title, unit=unit, chart=chart
    )
    if unit == "currency":
        # Use the same explicit USD interpretation as the creator reel.
        project = PRODUCT["create_table_project"](
            text="\n".join(",".join(row) for row in rows),
            locator=f"example:{asset}",
            title=title,
            input_format="single",
            time_column="Date",
            category_column=None,
            value_columns=list(labels),
            series_labels=None,
            unit="currency",
            unit_metadata=UnitMetadata(currency_code="USD"),
        )
        project = PRODUCT["set_project_chart"](project, chart)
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
        fps=30,
        video_duration_seconds=6,
        bar_orientation="horizontal" if chart == "bar" else None,
        bar_race_enabled=chart == "bar",
        bar_corner_radius=4,
        axis_minimum=85 if unit == "currency" else None,
        series_colors=dict(
            zip(project.chart_spec.data.series_ids, colors, strict=True)
        ),
    )
    return PRODUCT["sized"](project)


def gallery_projects():
    data = {}
    for starter, reel in (("chip-rally", REELS[0]), ("ev-race", REELS[2])):
        asset, title, chart, unit, labels, values, background, colors = reel
        data[starter] = table(
            asset,
            title,
            labels,
            values,
            chart=chart,
            unit=unit,
            background=background,
            colors=colors,
        )
    for starter, title, chart, labels, values in (
        (
            "budget",
            "Where the budget goes",
            "pie",
            ("Housing", "Food", "Other"),
            (
                (34, 30, 36),
                (36, 27, 37),
                (38, 29, 33),
                (40, 25, 35),
                (41, 24, 35),
                (41, 23, 36),
                (42, 23, 35),
            ),
        ),
        (
            "city",
            "How a city moves",
            "donut",
            ("Train", "Bike", "Walk"),
            (
                (44, 26, 30),
                (41, 28, 31),
                (42, 30, 28),
                (39, 34, 27),
                (38, 36, 26),
                (39, 37, 24),
                (37, 40, 23),
            ),
        ),
        (
            "reading-race",
            "The reading race",
            "bar",
            ("West", "North", "East"),
            (
                (15, 33, 24),
                (25, 36, 32),
                (35, 44, 39),
                (46, 49, 42),
                (55, 55, 43),
                (63, 59, 43),
                (70, 64, 44),
            ),
        ),
    ):
        data[starter] = table(
            chart,
            title,
            labels,
            values,
            chart=chart,
            unit="count",
            background="#111F1E",
            colors=("#54B9B1", "#E65C3A", "#19798F"),
        )
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--gallery-media",
        action="store_true",
        help="Also rebuild the three category gallery clips",
    )
    options = parser.parse_args()
    projects = {
        "wind": PRODUCT["wind_projects"]()[2],
        "gpt5-market": PRODUCT["market_projects"]()[1],
        **gallery_projects(),
    }
    DEMO.mkdir(parents=True, exist_ok=True)
    package_catalog = ROOT / "src/datareel/public-template-projects.json"
    stable_time = datetime(2026, 1, 1, tzinfo=UTC)
    package_catalog.write_text(
        json.dumps(
            {
                name: project.model_copy(
                    update={
                        "project_id": name,
                        "created_at": stable_time,
                        "updated_at": stable_time,
                    }
                ).model_dump(mode="json", by_alias=True, exclude_none=True)
                for name, project in projects.items()
            },
            separators=(",", ":"),
            ensure_ascii=True,
        )
        + "\n",
        encoding="utf-8",
    )
    for name in ("wind", "gpt5-market"):
        for style in ("original", "paper", "ink"):
            for highlights in (True, False):
                project = build_template_project(
                    name, project_id=name, style=style, highlights=highlights
                )
                video = project_video_input(project).model_dump(
                    mode="json", by_alias=True, exclude_none=True
                )
                font_css = video["visual_spec"]["typography"].pop("font_css", None)
                font = None
                if font_css:
                    font = sha256(font_css.encode()).hexdigest()[:16]
                    (DEMO / f"font-{font}.css").write_text(font_css, encoding="utf-8")
                path = DEMO / f"{name}-{style}-{int(highlights)}.json"
                path.write_text(
                    json.dumps(
                        {"font": font, "video": video},
                        separators=(",", ":"),
                        ensure_ascii=True,
                    )
                    + "\n",
                    encoding="utf-8",
                )
    if options.gallery_media:
        with TemporaryDirectory(prefix="plotize-gallery-") as temporary:
            for name, asset in (
                ("budget", "pie"),
                ("city", "donut"),
                ("reading-race", "bar"),
            ):
                PRODUCT["still"](projects[name], asset)
                PRODUCT["clip"](projects[name], asset, Path(temporary))


if __name__ == "__main__":
    main()
