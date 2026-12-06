"""Instantiate reviewed public examples without reading uploads or calling providers."""

import json
from datetime import UTC, datetime
from functools import cache
from importlib.resources import files
from typing import Literal

from datareel.project import ProjectSpec
from datareel.project_workflow import set_project_design

TemplateId = Literal[
    "wind", "gpt5-market", "chip-rally", "ev-race", "budget", "city", "reading-race"
]
TemplateStyle = Literal["original", "paper", "ink"]
TemplateAccent = Literal["original", "mint", "gold", "blue"]

PALETTES = {
    "mint": (("#007369", "#934517", "#4C5099"), ("#66E0CE", "#FFC078", "#AEA7FF")),
    "gold": (("#97520B", "#982958", "#24678B"), ("#FFBE67", "#FF91BE", "#73D4FF")),
    "blue": (("#355AC0", "#427320", "#AA3F38"), ("#A3BAFF", "#B6E780", "#FFA38D")),
}


@cache
def _catalog() -> dict:
    return json.loads(
        files("datareel").joinpath("public-template-projects.json").read_bytes()
    )


def build_template_project(
    template: TemplateId,
    *,
    project_id: str,
    title: str | None = None,
    style: TemplateStyle = "original",
    accent: TemplateAccent = "original",
    highlights: bool = True,
) -> ProjectSpec:
    """Use curated data and apply only the narrow, allowlisted presentation choices."""
    created = datetime.now(UTC)
    project = ProjectSpec.model_validate(
        {
            **_catalog()[template],
            "project_id": project_id,
            "created_at": created,
            "updated_at": created,
        }
    )
    if title:
        project = project.model_copy(update={"title": title})
    if not highlights:
        project = project.model_copy(
            update={
                "research_highlights": [
                    event.model_copy(update={"selected": False})
                    for event in project.research_highlights
                ],
                "custom_highlights": [
                    event.model_copy(update={"enabled": False})
                    for event in project.custom_highlights
                ],
            }
        )
    if style != "original":
        paper = style == "paper"
        project = set_project_design(
            project,
            "clean" if paper else "dark",
            background_color="#F4EFE7" if paper else "#131A34",
            background_gradient=None,
            title_color="#172D38" if paper else "#E7ECFF",
            title_stroke_size=0,
            font_family="Spectral" if paper else "Barlow",
            series_colors=dict(
                zip(
                    project.chart_spec.data.series_ids,
                    ("#00665D", "#A74923", "#5A4E8B")
                    if paper
                    else ("#A7A9FD", "#FF986E", "#66D5C2"),
                    strict=False,
                )
            ),
        )
    palette = () if accent == "original" else PALETTES[accent][style != "paper"]
    return set_project_design(
        project,
        chart_title=title,
        series_colors={
            series_id: palette[index % len(palette)]
            for index, series_id in enumerate(project.chart_spec.data.series_ids)
        } if palette else None,
        highlight_enabled=highlights,
    )
