"""Focused tests for the deployable local worker process helpers."""

import pytest

from datareel.api.worker import _poll_seconds


def test_worker_poll_interval_defaults_and_rejects_invalid_values() -> None:
    assert _poll_seconds(None) == 1.0
    assert _poll_seconds("0.25") == 0.25
    with pytest.raises(ValueError, match="positive"):
        _poll_seconds("0")
    with pytest.raises(ValueError, match="positive"):
        _poll_seconds("not-a-number")
