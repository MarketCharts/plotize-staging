from __future__ import annotations

import json
from datetime import date
from pathlib import Path

FIXTURE = Path(__file__).parent / "fixtures" / "research-quality-benchmark-v1.json"
STRONG_SOURCE_TIERS = {"primary", "official", "institution", "reputable_news"}


def _evaluate(
    case: dict[str, object], results: list[dict[str, object]]
) -> dict[str, float]:
    expected = case["representative_events"]
    assert isinstance(expected, list)
    matched: set[str] = set()
    date_matches = 0
    for event in expected:
        assert isinstance(event, dict)
        terms = [str(term).casefold() for term in event["terms"]]
        expected_date = date.fromisoformat(str(event["date"]))
        for result in results:
            title = str(result["title"]).casefold()
            actual_date = date.fromisoformat(str(result["date"]))
            if (
                all(term in title for term in terms)
                and abs((actual_date - expected_date).days) <= 31
            ):
                matched.add(str(event["id"]))
                if abs((actual_date - expected_date).days) <= 2:
                    date_matches += 1
                break
    valid = [item for item in results if item.get("is_external_event") is True]
    unique = {
        (str(item["title"]).casefold(), str(item["date"])) for item in results
    }
    observations = sum(item.get("is_data_observation") is True for item in results)
    strong_sources = sum(
        str(item.get("source_tier")) in STRONG_SOURCE_TIERS for item in valid
    )
    expected_significance = sum(
        float(item["historical_significance"]) for item in expected
    )
    matched_significance = sum(
        float(item["historical_significance"])
        for item in expected
        if str(item["id"]) in matched
    )
    expected_categories = {str(item["category"]) for item in expected}
    result_categories = {
        str(item["event_category"])
        for item in valid
        if item.get("event_category")
    }
    return {
        "recall": len(matched) / max(1, len(expected)),
        "precision": len(valid) / max(1, len(results)),
        "historical_significance_coverage": (
            matched_significance / max(1, expected_significance)
        ),
        "event_category_diversity": min(
            1.0, len(result_categories) / max(1, len(expected_categories))
        ),
        "date_correctness": date_matches / max(1, len(matched)),
        "source_quality": strong_sources / max(1, len(valid)),
        "duplicate_rate": 1 - len(unique) / max(1, len(results)),
        "data_observation_false_positive_rate": observations / max(1, len(results)),
    }


def test_research_benchmark_covers_required_domains_and_metrics() -> None:
    benchmark = json.loads(FIXTURE.read_text(encoding="utf-8"))
    contexts = {case["ai_context"] for case in benchmark["cases"]}

    assert benchmark["schema_version"] == "1.1"
    assert "Bitcoin price in USD" in contexts
    assert any("inflation" in context.casefold() for context in contexts)
    assert any("AI model" in context for context in contexts)
    assert any("polling" in context.casefold() for context in contexts)
    assert any("League" in context for context in contexts)

    case = benchmark["cases"][0]
    first = case["representative_events"][0]
    metrics = _evaluate(
        case,
        [
            {
                "title": "Bitcoin halving",
                "date": first["date"],
                "source_tier": "primary",
                "event_category": first["category"],
                "is_external_event": True,
                "is_data_observation": False,
            }
        ],
    )

    assert set(metrics) == {
        "recall",
        "precision",
        "historical_significance_coverage",
        "event_category_diversity",
        "date_correctness",
        "source_quality",
        "duplicate_rate",
        "data_observation_false_positive_rate",
    }
    assert metrics["recall"] < 0.25
    assert metrics["historical_significance_coverage"] < 0.25
    assert metrics["event_category_diversity"] < 0.25
    assert metrics["precision"] == 1
    assert metrics["date_correctness"] == 1
    assert metrics["source_quality"] == 1
    assert metrics["duplicate_rate"] == 0
    assert metrics["data_observation_false_positive_rate"] == 0
