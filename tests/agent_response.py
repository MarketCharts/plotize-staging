"""Wire-format helper for mocked Perplexity Agent responses."""

import json
from pathlib import Path


def research_choice_response():
    """Twelve synthetic developments shared by adapter and browser tests."""
    fixture = json.loads((Path(__file__).parent / "fixtures" /
                          "research-event-choices-v1.json").read_text(encoding="utf-8"))
    return {"events": [{
        "start_date": f"2026-01-{item['day']:02d}",
        "end_date": f"2026-01-{item['day']:02d}",
        "title": item["title"],
        "primary_source": {
            "name": f"Fixture Publisher {index}",
            "url": f"https://publisher{index}.example.org/event-{item['day']}",
            "source_kind": item["kind"],
        },
        "supporting_sources": [],
        "assessment": {
            "event_category": item["category"], "topic_relevance": 0.95,
            "event_significance": item["significance"], "event_specificity": 0.9,
            "news_prominence": 0.8 if item["kind"] == "news" else 0,
        },
        "event_evidence": f"{item['title']}. This development was confirmed.",
        "date_evidence": f"On January {item['day']}, 2026, {item['title']}.",
    } for index, item in enumerate(fixture["events"])]}


def agent_response(content, urls=()):
    return {
        "status": "completed",
        "output": [
            {"type": "search_results", "results": [{"url": url} for url in urls]},
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": json.dumps(content)}],
            },
        ],
    }
