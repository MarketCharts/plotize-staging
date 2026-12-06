"""Connect verified project highlights to selectable short text options."""
# ruff: noqa: E501

from __future__ import annotations

from datetime import date, timedelta
from uuid import uuid4

from datareel.models import (
    GenerationMode,
    PolymarketRelatedMarket,
    PolymarketStoryContext,
    ResearchTextFact,
    VerifiedStoryFacts,
    format_change,
    format_value,
)
from datareel.project import (
    CustomHighlightSpec,
    HighlightSpec,
    ProjectSpec,
    ResearchHighlightSpec,
    ResearchRelationship,
    ResearchResult,
    StoryMomentCopy,
    StoryMomentCopyOption,
    utc_now,
)
from datareel.project_highlights import refresh_highlight_schedule
from datareel.text_events import (
    HighlightTextContext,
    build_highlight_text_context,
    build_project_chart_text_context,
    build_semantic_naming_context,
    project_semantic_series_names,
    resolve_semantic_series_name,
)
from datareel.text_generation import (
    AiGenerationError,
    LegacyResearchSourceProvider,
    TextGenerationProvider,
    ai_failure_message,
    configured_research_text_provider,
    generate_presentation_text,
    manual_option_record,
    select_generated_option,
)


class ProjectTextError(ValueError):
    """Clear failure preparing verified project facts for text generation."""


class ProjectAiTitleError(ProjectTextError, AiGenerationError):
    """Preserve saved copy when a provider cannot produce verified alternatives."""


def select_story_moment_copy(
    project: ProjectSpec, *, story_moment_id: str, option_id: str
) -> ProjectSpec:
    """Select one persisted Default or AI option as canonical active copy."""
    movement = next(
        (item for item in project.highlights if item.id == story_moment_id), None
    )
    if movement is not None:
        option = next(
            (
                item
                for item in [
                    *movement.default_copy_options,
                    *movement.ai_copy_options,
                ]
                if item.id == option_id
            ),
            None,
        )
        if option is None:
            raise ProjectTextError("Copy option was not found for this highlight")
        return _replace_story_moment_copy(
            project,
            story_moment_id,
            StoryMomentCopy(
                text=option.text,
                source=option.source,
                updated_at=utc_now(),
            ),
        )
    research = next(
        (item for item in project.research_highlights if item.id == story_moment_id),
        None,
    )
    if research is None or not research.selected:
        raise ProjectTextError(
            f"Selected story moment was not found: {story_moment_id}"
        )
    option = next(
        (item for item in research.ai_copy_options if item.id == option_id), None
    )
    if option is None:
        raise ProjectTextError("Copy option was not found for this research event")
    return _replace_story_moment_copy(
        project,
        story_moment_id,
        StoryMomentCopy(text=option.text, source="ai", updated_at=utc_now()),
    )


def override_story_moment_copy(
    project: ProjectSpec, *, story_moment_id: str, text: str
) -> ProjectSpec:
    """Persist unrestricted user-owned wording without invoking a provider."""
    normalized = text.replace("\\n", "\n").strip()
    if not normalized:
        raise ProjectTextError("Active copy must not be blank")
    current = _story_moment(project, story_moment_id)
    previous = current.active_copy
    based_on = (
        previous.source
        if previous is not None and previous.source in {"default", "ai", "research"}
        else previous.based_on
        if previous is not None
        else None
    )
    return _replace_story_moment_copy(
        project,
        story_moment_id,
        StoryMomentCopy(
            text=normalized,
            source="manual",
            based_on=based_on,
            updated_at=utc_now(),
        ),
    )


def generate_story_moment_ai(
    project: ProjectSpec,
    *,
    story_moment_id: str,
    provider: TextGenerationProvider | None = None,
) -> ProjectSpec:
    """Append grounded AI alternatives without changing canonical active copy."""
    _require_ai_context(project)
    movement = next(
        (item for item in project.highlights if item.id == story_moment_id), None
    )
    if movement is not None:
        if not movement.enabled:
            raise ProjectTextError("Enable the selected highlight before creating copy")
        record = _movement_ai_record(project, movement, provider)
        options = _copy_options(record, source="ai")
        highlights = [
            item.model_copy(
                update={
                    "ai_copy_options": _merge_copy_options(
                        item.ai_copy_options, options
                    )
                }
            )
            if item.id == story_moment_id
            else item
            for item in project.highlights
        ]
        return refresh_highlight_schedule(
            project.model_copy(
                update={
                    "highlights": highlights,
                    "generated_text": [*project.generated_text, record],
                    "updated_at": utc_now(),
                }
            )
        )

    research = next(
        (item for item in project.research_highlights if item.id == story_moment_id),
        None,
    )
    if research is None or not research.selected or not research.enabled:
        raise ProjectTextError(
            f"Selected story moment was not found: {story_moment_id}"
        )
    record = _research_ai_record(project, research, provider)
    options = _copy_options(record, source="ai")
    events = [
        item.model_copy(
            update={
                "ai_copy_options": _merge_copy_options(item.ai_copy_options, options)
            }
        )
        if item.id == story_moment_id
        else item
        for item in project.research_highlights
    ]
    return refresh_highlight_schedule(
        project.model_copy(
            update={
                "research_highlights": events,
                "generated_text": [*project.generated_text, record],
                "updated_at": utc_now(),
            }
        )
    )


def generate_project_text(
    project: ProjectSpec,
    *,
    mode: GenerationMode,
    highlight_id: str | None = None,
    provider: TextGenerationProvider | None = None,
    research_provider: LegacyResearchSourceProvider | None = None,
    allow_environment_provider: bool = True,
) -> ProjectSpec:
    """Generate three to five grounded options for one enabled highlight."""
    if mode != "fact":
        _require_ai_context(project)
    highlight = _target_highlight(project, highlight_id)
    series = next(
        item for item in project.selected_series if item.source == highlight.series_id
    )
    style = project.design_profile.series_styles.get(series.source)
    user_facing_label = style.display_name if style and style.display_name else None
    display_label = project_semantic_series_names(project)[series.source]
    polymarket_context = _polymarket_context(project, series.source, display_label)
    research_results = _research_results(
        project, highlight, series.label, polymarket_context, mode, research_provider
    )
    facts = _verified_facts(
        project,
        highlight,
        display_label,
        series.unit,
        series.unit_metadata,
        research_results,
        polymarket_context,
    )
    context = _context(
        project,
        highlight,
        display_label,
        series.points,
        facts,
        research_results,
        polymarket_context,
        raw_series_name=series.label,
        user_facing_series_name=user_facing_label,
    )
    selected_provider = provider or (
        configured_research_text_provider()
        if allow_environment_provider and mode == "research"
        else None
    )
    record = generate_presentation_text(
        facts,
        mode=mode,
        provider=selected_provider,
        context=context,
        force_fallback=not allow_environment_provider and selected_provider is None,
    )
    return refresh_highlight_schedule(
        project.model_copy(
            update={
                "generated_text": [*project.generated_text, record],
                "highlights": _with_selected_highlight_text(
                    project,
                    highlight.id,
                    record.generated_text.highlight_text,
                    source=(
                        "default"
                        if mode == "fact"
                        else "research"
                        if mode == "research"
                        else "ai"
                    ),
                ),
                "research_results": research_results,
                "updated_at": utc_now(),
            }
        )
    )


def select_project_text_option(
    project: ProjectSpec, *, generation_index: int, option_id: str
) -> ProjectSpec:
    """Make one previously generated option the active renderer text."""
    current = _saved_record(project, generation_index)
    replacement = select_generated_option(current, option_id)
    records = list(project.generated_text)
    records[generation_index] = replacement
    return refresh_highlight_schedule(
        project.model_copy(
            update={
                "generated_text": records,
                "highlights": _with_selected_highlight_text(
                    project,
                    current.highlight_id,
                    replacement.generated_text.highlight_text,
                    source=(
                        "default"
                        if current.generation_mode == "fact"
                        else "research"
                        if current.generation_mode == "research"
                        else "ai"
                    ),
                ),
                "updated_at": utc_now(),
            }
        )
    )


def add_project_research(
    project: ProjectSpec,
    *,
    highlight_id: str,
    title: str,
    source: str,
    source_url: str,
    publication_date: date,
    event_date: date | None,
    summary: str,
    confidence: float,
    relationship: ResearchRelationship,
    evidence_classification: str = "timing_coincidence",
    result_id: str | None = None,
) -> ProjectSpec:
    """Attach a reviewed source without letting it alter numerical facts."""
    highlight = next(
        (item for item in project.highlights if item.id == highlight_id), None
    )
    if highlight is None:
        raise ProjectTextError(f"Highlight was not found: {highlight_id}")
    result = ResearchResult(
        id=result_id or f"research-{uuid4()}",
        highlight_id=highlight.id,
        title=title,
        source=source,
        source_url=source_url,
        publication_date=publication_date,
        event_date=event_date,
        movement_start=highlight.start_timestamp,
        movement_end=highlight.end_timestamp,
        summary=summary,
        confidence=confidence,
        relationship=relationship,
        evidence_classification=evidence_classification,
    )
    return refresh_highlight_schedule(
        project.model_copy(
            update={
                "research_results": [*project.research_results, result],
                "updated_at": utc_now(),
            }
        )
    )


def override_project_text(
    project: ProjectSpec, *, generation_index: int, highlight_text: str
) -> ProjectSpec:
    """Persist a manual short option and make it active for every exporter."""
    current = _saved_record(project, generation_index)
    replacement = manual_option_record(current, highlight_text)
    records = list(project.generated_text)
    records[generation_index] = replacement
    return refresh_highlight_schedule(
        project.model_copy(
            update={
                "generated_text": records,
                "highlights": _with_selected_highlight_text(
                    project,
                    current.highlight_id,
                    replacement.generated_text.highlight_text,
                    source="manual",
                ),
                "updated_at": utc_now(),
            }
        )
    )


def reject_project_text(project: ProjectSpec, *, generation_index: int) -> ProjectSpec:
    """Remove one generation record without changing source data."""
    _saved_record(project, generation_index)
    records = list(project.generated_text)
    del records[generation_index]
    return project.model_copy(
        update={"generated_text": records, "updated_at": utc_now()}
    )


def restore_project_text_fallback(
    project: ProjectSpec, *, generation_index: int
) -> ProjectSpec:
    """Replace a generation with deterministic options from its saved context."""
    current = _saved_record(project, generation_index)
    context = (
        HighlightTextContext.model_validate(current.generation_context)
        if current.generation_context
        else None
    )
    replacement = generate_presentation_text(
        current.verified_facts,
        mode=current.generation_mode,
        context=context,
        force_fallback=True,
    ).model_copy(
        update={
            "id": current.id,
            "status": "fallback",
            "fallback_reason": "Restored by user request.",
        }
    )
    records = list(project.generated_text)
    records[generation_index] = replacement
    return refresh_highlight_schedule(
        project.model_copy(
            update={
                "generated_text": records,
                "highlights": _with_selected_highlight_text(
                    project,
                    current.highlight_id,
                    replacement.generated_text.highlight_text,
                    source="default",
                ),
                "updated_at": utc_now(),
            }
        )
    )


def _movement_ai_record(
    project: ProjectSpec,
    highlight: HighlightSpec,
    provider: TextGenerationProvider | None,
):
    series = next(
        item for item in project.selected_series if item.source == highlight.series_id
    )
    style = project.design_profile.series_styles.get(series.source)
    user_facing_label = style.display_name if style and style.display_name else None
    display_label = resolve_semantic_series_name(
        ai_context=project.ai_context,
        raw_source_name=series.label,
        user_facing_series_name=user_facing_label,
    )
    polymarket_context = _polymarket_context(project, series.source, display_label)
    facts = _verified_facts(
        project,
        highlight,
        display_label,
        series.unit,
        series.unit_metadata,
        project.research_results,
        polymarket_context,
    )
    context = _context(
        project,
        highlight,
        display_label,
        series.points,
        facts,
        project.research_results,
        polymarket_context,
        raw_series_name=series.label,
        user_facing_series_name=user_facing_label,
    )
    record = generate_presentation_text(
        facts, mode="story", provider=provider, context=context
    )
    if record.status == "fallback":
        raise ProjectAiTitleError(ai_failure_message(record.fallback_reason))
    return record


def _research_ai_record(
    project: ProjectSpec,
    highlight: ResearchHighlightSpec,
    provider: TextGenerationProvider | None,
):
    series = next(
        (
            item
            for item in project.selected_series
            if item.source in highlight.related_series_ids
        ),
        project.selected_series[0] if project.selected_series else None,
    )
    if series is None:
        label = project.ai_context or project.title
    else:
        style = project.design_profile.series_styles.get(series.source)
        label = resolve_semantic_series_name(
            ai_context=project.ai_context,
            raw_source_name=series.label,
            user_facing_series_name=(
                style.display_name if style and style.display_name else None
            ),
        )
    facts = VerifiedStoryFacts(
        series=label,
        start_value=0,
        end_value=0,
        signed_change=0,
        change_unit="number",
        duration_days=(
            highlight.end_timestamp - highlight.start_timestamp
        ).total_seconds()
        / 86_400,
        start_timestamp=highlight.start_timestamp,
        end_timestamp=highlight.end_timestamp,
        formatted_claims={"source_title": highlight.headline},
    )
    context = HighlightTextContext(
        highlight_id=highlight.id,
        ai_context=_require_ai_context(project),
        chart_context=build_project_chart_text_context(project),
        current_event={
            "event_type": "external_event",
            "series_label": label,
            "timestamp": highlight.start_timestamp,
        },
        approved_formatted_facts={
            "series_label": _compact_label(label),
            "source_title": highlight.headline,
            "start_date": highlight.start_timestamp.date().isoformat(),
            "end_date": highlight.end_timestamp.date().isoformat(),
        },
        source_facts=[
            {
                "id": f"citation-{index}",
                "title": citation.title,
                "publisher": citation.publisher,
                "excerpt": highlight.summary,
                "publication_date": (
                    citation.publication_date.isoformat()
                    if citation.publication_date is not None
                    else ""
                ),
                "evidence_classification": "timing_coincidence",
            }
            for index, citation in enumerate(highlight.citations, start=1)
        ],
    )
    selected_provider = provider or configured_research_text_provider()
    record = generate_presentation_text(
        facts,
        mode="research",
        provider=selected_provider,
        context=context,
    )
    if record.status == "fallback":
        raise ProjectAiTitleError(ai_failure_message(record.fallback_reason))
    return record


def _copy_options(record, *, source: str) -> list[StoryMomentCopyOption]:
    return [
        StoryMomentCopyOption(
            id=f"{record.id}:{option.id}",
            text=option.text,
            source=source,
            style=option.style,
        )
        for option in record.options
    ]


def _merge_copy_options(
    existing: list[StoryMomentCopyOption], incoming: list[StoryMomentCopyOption]
) -> list[StoryMomentCopyOption]:
    merged = list(existing)
    seen = {item.text.casefold() for item in merged}
    for item in incoming:
        if item.text.casefold() not in seen:
            seen.add(item.text.casefold())
            merged.append(item)
    return merged


def _story_moment(
    project: ProjectSpec, story_moment_id: str
) -> HighlightSpec | ResearchHighlightSpec | CustomHighlightSpec:
    movement = next(
        (item for item in project.highlights if item.id == story_moment_id), None
    )
    if movement is not None:
        return movement
    custom = next(
        (item for item in project.custom_highlights if item.id == story_moment_id), None
    )
    if custom is not None:
        return custom
    research = next(
        (
            item
            for item in project.research_highlights
            if item.id == story_moment_id and item.selected
        ),
        None,
    )
    if research is None:
        raise ProjectTextError(
            f"Selected story moment was not found: {story_moment_id}"
        )
    return research


def _replace_story_moment_copy(
    project: ProjectSpec, story_moment_id: str, copy: StoryMomentCopy
) -> ProjectSpec:
    found = False
    custom_highlights = []
    for item in project.custom_highlights:
        if item.id == story_moment_id:
            found = True
            item = item.model_copy(
                update={
                    "active_copy": copy,
                    "selected_text": item.selected_text.model_copy(
                        update={"highlight_text": copy.text}
                    ),
                }
            )
        custom_highlights.append(item)
    highlights: list[HighlightSpec] = []
    for item in project.highlights:
        if item.id != story_moment_id:
            highlights.append(item)
            continue
        found = True
        highlights.append(
            item.model_copy(
                update={
                    "active_copy": copy,
                    "selected_text": item.selected_text.model_copy(
                        update={"highlight_text": copy.text}
                    ),
                }
            )
        )
    research_events: list[ResearchHighlightSpec] = []
    for item in project.research_highlights:
        if item.id != story_moment_id:
            research_events.append(item)
            continue
        if not item.selected:
            raise ProjectTextError("Select the research event before editing its copy")
        found = True
        research_events.append(
            item.model_copy(
                update={
                    "active_copy": copy,
                    "selected_text": item.selected_text.model_copy(
                        update={"highlight_text": copy.text}
                    ),
                }
            )
        )
    if not found:
        raise ProjectTextError(
            f"Selected story moment was not found: {story_moment_id}"
        )
    return refresh_highlight_schedule(
        project.model_copy(
            update={
                "highlights": highlights,
                "research_highlights": research_events,
                "custom_highlights": custom_highlights,
                "updated_at": utc_now(),
            }
        )
    )


def _research_results(
    project, highlight, series_label, polymarket_context, mode, research_provider
):
    results = list(project.research_results)
    if mode != "research" or any(item.highlight_id == highlight.id for item in results):
        return results
    provider = research_provider
    if provider is None or not callable(getattr(provider, "search", None)):
        return results
    try:
        results.extend(
            _automatic_research_results(
                provider, project, highlight, series_label, polymarket_context
            )
        )
    except ValueError:
        pass
    return results


def _verified_facts(
    project, highlight, label, unit, metadata, research_results, polymarket_context
):
    start, end, change, change_unit = _display_facts(
        project.selection.unit,
        highlight.start_value,
        highlight.end_value,
        highlight.signed_change,
    )
    return VerifiedStoryFacts(
        series=label,
        start_value=start,
        end_value=end,
        signed_change=change,
        change_unit=change_unit,
        duration_days=highlight.duration.total_seconds() / 86400,
        start_timestamp=highlight.start_timestamp,
        end_timestamp=highlight.end_timestamp,
        start_rank=highlight.rank,
        polymarket_context=polymarket_context,
        research_context=[
            ResearchTextFact(
                title=item.title,
                source=item.source,
                summary=item.summary,
                relationship=item.relationship,
                source_url=item.source_url,
            )
            for item in research_results
            if item.highlight_id == highlight.id
        ],
        formatted_claims={
            "start_value": format_value(
                highlight.start_value,
                unit,
                metadata,
                project.design_profile.value_format,
            ),
            "end_value": format_value(
                highlight.end_value, unit, metadata, project.design_profile.value_format
            ),
            "signed_change": format_change(
                highlight.start_value,
                highlight.end_value,
                unit,
                metadata,
                project.design_profile.value_format,
            ),
            "duration": _format_duration(highlight.duration.total_seconds()),
        },
    )


def _context(
    project,
    highlight,
    label,
    points,
    facts,
    research_results,
    polymarket_context,
    *,
    raw_series_name,
    user_facing_series_name,
):
    change = facts.formatted_claims["signed_change"]
    formatted = {
        "series_label": _compact_label(label),
        "other_series_label": "rival",
        "signed_change": change,
        "absolute_change": change.lstrip("+-"),
        "relative_change": _relative_change(facts.start_value, facts.signed_change),
        "start_value": facts.formatted_claims["start_value"],
        "end_value": facts.formatted_claims["end_value"],
        "duration": facts.formatted_claims["duration"],
        "rank": str(facts.end_rank or facts.start_rank or ""),
        "start_date": facts.start_timestamp.date().isoformat(),
        "end_date": facts.end_timestamp.date().isoformat(),
    }
    context = build_highlight_text_context(
        highlight_id=highlight.id,
        series_id=highlight.series_id,
        series=project.selected_series,
        start_timestamp=highlight.start_timestamp,
        end_timestamp=highlight.end_timestamp,
        start_value=highlight.start_value,
        end_value=highlight.end_value,
        approved_formatted_facts=formatted,
        pattern_tags=_pattern_tags(points, highlight),
        source_facts=[
            {
                "id": item.id,
                "title": item.title,
                "publisher": item.source,
                "excerpt": item.summary,
                "evidence_classification": item.evidence_classification,
            }
            for item in research_results
            if item.highlight_id == highlight.id
        ],
        ai_context=project.ai_context,
        chart_context=build_project_chart_text_context(project),
        polymarket_context=polymarket_context,
        series_labels=project_semantic_series_names(project),
        naming_context=build_semantic_naming_context(
            ai_context=project.ai_context,
            raw_source_name=raw_series_name,
            user_facing_series_name=user_facing_series_name,
        ),
    )
    if context.current_event.other_series_label:
        context.approved_formatted_facts["other_series_label"] = _compact_label(
            context.current_event.other_series_label
        )
    if context.source_facts:
        context.approved_formatted_facts["source_title"] = _compact_label(
            str(context.source_facts[0]["title"])
        )
    return context


def _pattern_tags(points, highlight):
    values = [point.value for point in points]
    tags = ["rise" if highlight.signed_change > 0 else "fall"]
    if highlight.end_value >= max(values):
        tags.append("new_high")
    if highlight.end_value <= min(values):
        tags.append("new_low")
    before = [
        point.value for point in points if point.timestamp <= highlight.start_timestamp
    ]
    if highlight.signed_change > 0 and before and max(before) > highlight.start_value:
        decline = max(before) - highlight.start_value
        if highlight.signed_change >= decline * 0.5:
            tags.extend(["recovery", "comeback"])
    return tags


def _automatic_research_results(
    provider, project, highlight, series_label, polymarket_context
):
    context = HighlightTextContext(
        highlight_id=highlight.id,
        ai_context=_require_ai_context(project),
        chart_context=build_project_chart_text_context(project),
        current_event={
            "event_type": "increase" if highlight.signed_change >= 0 else "decrease",
            "series_label": series_label,
            "timestamp": highlight.end_timestamp,
        },
        approved_formatted_facts={
            "start_date": highlight.start_timestamp.date().isoformat(),
            "end_date": highlight.end_timestamp.date().isoformat(),
        },
        polymarket_context=polymarket_context,
    )
    return [
        ResearchResult(
            id=f"research-{uuid4()}",
            highlight_id=highlight.id,
            title=item.title,
            source=item.publisher,
            source_url=item.url,
            publication_date=item.publication_date,
            event_date=item.event_date,
            movement_start=highlight.start_timestamp,
            movement_end=highlight.end_timestamp,
            summary=item.excerpt,
            confidence=0.7,
            relationship="occurred_during",
            evidence_classification=item.evidence_classification,
        )
        for item in provider.search(context)
    ]


def _require_ai_context(project: ProjectSpec) -> str:
    if not project.ai_context:
        raise ProjectTextError(
            "Add AI context by answering 'What is this data about?' before using AI."
        )
    return project.ai_context


def _polymarket_context(
    project: ProjectSpec, series_id: str, series_label: str
) -> PolymarketStoryContext | None:
    """Read preserved Polymarket metadata without parsing market wording."""
    source = next((item for item in project.sources if item.type == "polymarket"), None)
    if source is None:
        return None
    raw = source.options.get("polymarket_context")
    if not isinstance(raw, dict):
        return None
    event_title = raw.get("event_title")
    markets = raw.get("markets")
    if not isinstance(event_title, str) or not isinstance(markets, list):
        return None
    grouped: dict[str, dict[str, object]] = {}
    selected: dict[str, object] | None = None
    for item in markets:
        if not isinstance(item, dict):
            continue
        market_id = item.get("market_id")
        question = item.get("question")
        outcome = item.get("outcome")
        if not all(
            isinstance(value, str) and value for value in (market_id, question, outcome)
        ):
            continue
        entry = grouped.setdefault(
            market_id, {"market_id": market_id, "question": question, "outcomes": []}
        )
        entry["outcomes"].append(outcome)
        if item.get("series_id") == series_id:
            selected = item
    if selected is None:
        return None
    description = raw.get("event_description")
    return PolymarketStoryContext(
        event_title=event_title,
        event_description=description if isinstance(description, str) else None,
        selected_market_id=selected["market_id"],
        selected_market_question=selected["question"],
        outcome=selected["outcome"],
        related_markets=[
            PolymarketRelatedMarket.model_validate(item) for item in grouped.values()
        ],
        readable_series_label=series_label,
    )


def _saved_record(project, generation_index):
    if generation_index < 0 or generation_index >= len(project.generated_text):
        raise ProjectTextError("Generated text index is outside the saved records")
    return project.generated_text[generation_index]


def _with_selected_highlight_text(project, highlight_id, text, *, source):
    return [
        item.model_copy(
            update={
                "active_copy": StoryMomentCopy(
                    text=text,
                    source=source,
                    updated_at=utc_now(),
                ),
                "selected_text": item.selected_text.model_copy(
                    update={"highlight_text": text}
                ),
            }
        )
        if item.id == highlight_id
        else item
        for item in project.highlights
    ]


def _target_highlight(project, highlight_id: str | None):
    if highlight_id is not None:
        highlight = next(
            (item for item in project.highlights if item.id == highlight_id), None
        )
        if highlight is None:
            raise ProjectTextError(f"Highlight was not found: {highlight_id}")
        if not highlight.enabled:
            raise ProjectTextError(
                "Enable the selected highlight before generating text"
            )
        return highlight
    if project.primary_highlight_id is None:
        raise ProjectTextError("Select a primary highlight before generating text")
    return next(
        item for item in project.highlights if item.id == project.primary_highlight_id
    )


def _display_facts(unit, start_value, end_value, change):
    if unit == "probability":
        return start_value * 100, end_value * 100, change * 100, "percentage_points"
    if unit == "percent":
        return start_value, end_value, change, "percentage_points"
    return start_value, end_value, change, unit


def _format_duration(seconds: float | timedelta) -> str:
    whole_seconds = max(
        0,
        int(seconds.total_seconds() if isinstance(seconds, timedelta) else seconds),
    )
    days, remainder = divmod(whole_seconds, 86_400)
    hours, remainder = divmod(remainder, 3_600)
    minutes, remaining_seconds = divmod(remainder, 60)
    parts = []
    if days:
        parts.append(f"{days} {'day' if days == 1 else 'days'}")
    if hours:
        parts.append(f"{hours} {'hour' if hours == 1 else 'hours'}")
    if minutes:
        parts.append(f"{minutes} {'minute' if minutes == 1 else 'minutes'}")
    if parts:
        return " ".join(parts)
    return f"{remaining_seconds} {'second' if remaining_seconds == 1 else 'seconds'}"


def _relative_change(start, change):
    return f"{change / abs(start) * 100:+g}%" if start else ""


def _compact_label(label):
    return " ".join(label.replace("_", " ").split()[:3])
