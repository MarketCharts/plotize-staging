"""Keep private runtime storage out of new commits and Docker build contexts."""

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]


@pytest.mark.parametrize("path", [
    "datareel-api-storage/projects/private/revisions/1.json",
    "plotize-api-storage/artifacts/private/chart.png",
    "datareel-api-storage/datareel.sqlite3",
    "private.sqlite3-wal", "private.db", "backups/project.json",
    "apps/renderer/output/private.mp4",
    "tools/ui-qa/ui-qa-results/private.png",
    "apps/web/test-results/private.png",
])
def test_new_runtime_files_are_git_ignored(path):
    result = subprocess.run(
        ["git", "check-ignore", "--no-index", "--quiet", path],
        cwd=ROOT, check=False, capture_output=True,
    )
    assert result.returncode == 0, path


def test_docker_context_excludes_storage_and_worker_outputs():
    rules = set((ROOT / ".dockerignore").read_text().splitlines())
    for rule in [
        "datareel-api-storage", "plotize-api-storage", "apps/renderer/output",
        "tools/ui-qa/ui-qa-results", "backups", "**/*.sqlite3", ".env",
        "**/.env", "**/.env.*",
    ]:
        assert rule in rules
