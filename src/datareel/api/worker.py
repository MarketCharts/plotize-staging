"""Polling entrypoint for the deployable local SQLite-backed export worker."""

from __future__ import annotations

import time

from datareel import environment_value

from .config import load_api_settings
from .export_jobs import LocalExportJobRunner
from .logging import configure_structured_logging
from .persistence import SqliteFilesystemRepository


def main() -> None:
    """Claim export jobs until the container stops; SQLite keeps claims atomic."""
    settings = load_api_settings()
    if settings.runtime_mode != "local":
        raise SystemExit(
            "The SQLite worker supports local mode only. "
            "Hosted workers require private storage and Phase 6 integration."
        )
    logger = configure_structured_logging(settings.log_level)
    poll_seconds = _poll_seconds(environment_value("PLOTIZE_WORKER_POLL_SECONDS"))
    repository = SqliteFilesystemRepository(settings.storage_root)
    runner = LocalExportJobRunner(
        repository,
        stale_after_seconds=settings.export_stale_after_seconds,
    )
    heartbeat = settings.storage_root / ".worker-heartbeat"
    logger.info("worker_started", extra={"path": str(settings.storage_root)})
    while True:
        heartbeat.touch()
        processed = runner.run_next()
        if not processed:
            time.sleep(poll_seconds)


def _poll_seconds(value: str | None) -> float:
    if value is None:
        return 1.0
    try:
        seconds = float(value)
    except ValueError as error:
        raise ValueError("PLOTIZE_WORKER_POLL_SECONDS must be positive") from error
    if seconds <= 0:
        raise ValueError("PLOTIZE_WORKER_POLL_SECONDS must be positive")
    return seconds


if __name__ == "__main__":
    main()
