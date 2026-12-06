"""Minimal JSON logging shared by the HTTP process and local export worker."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from typing import Any


class JsonFormatter(logging.Formatter):
    """Render one stable JSON object per log line without request payloads."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for name in (
            "request_id",
            "method",
            "path",
            "status_code",
            "duration_ms",
            "billing_stage",
            "billing_category",
            "stripe_error_code",
            "stripe_http_status",
            "stripe_parameter",
            "job_id",
            "project_id",
            "research_call_count",
            "recovery_call_count",
            "events_returned",
            "deterministic_rejects",
            "duplicate_removals",
            "validated_before_ranking",
            "selection_limit_omissions",
            "rejection_reasons",
            "cache_hits",
            "final_event_count",
            "validated_event_count",
            "distinct_source_organizations",
            "dominant_source_share",
            "dominant_primary_source_share",
            "retrieved_source_count",
            "primary_candidate_count",
            "candidate_yield_warning",
            "recovery_skipped_for_budget",
            "recovery_reason",
            "independently_reported_events",
            "distinct_event_categories",
            "temporal_span_fraction",
            "coverage_warning",
            "search_result_batches",
            "fetched_page_batches",
            "discovered_source_count",
            "reused_source_count",
            "source_material_count",
            "source_url_normalizations",
            "unknown_source_rejections",
            "source_hosts",
            "event_id",
            "event_date",
            "candidate_title",
            "source_ids",
            "source_refs",
            "source_publication_date",
            "date_evidence_excerpt",
            "merged_into_event_id",
            "score_components",
            "source_host",
            "response_status",
            "response_limit_reason",
            "output_token_budget",
            "search_step_limit",
            "search_query_count",
            "search_query_fingerprints",
            "extracted_event_count",
            "parsed_event_count",
            "parse_reject_count",
            "provider_id",
            "model_id",
            "highlight_id",
            "option_id",
            "reason",
            "diagnostic",
            "provider_error",
            "research_call",
            "research_usage",
            "unsupported_numeric_tokens",
            "rejected_title",
        ):
            value = getattr(record, name, None)
            if value is not None:
                payload[name] = value
        return json.dumps(payload, separators=(",", ":"), sort_keys=True)


def configure_structured_logging(level: str) -> logging.Logger:
    """Configure the Plotize logger once for container-friendly stdout logs."""
    logger = logging.getLogger("datareel")
    logger.setLevel(level)
    logger.propagate = False
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
    return logger
