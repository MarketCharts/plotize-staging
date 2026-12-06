"""Read-only legacy adoption preflight. This tool intentionally has no apply mode."""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from pathlib import Path
from uuid import UUID

from datareel.project import load_project

from .persistence import SqliteFilesystemRepository
from .postgres import snapshot_checksum


def audit_legacy(root: Path, owner_mapping: dict[str, str]) -> dict:
    """Validate every revision and explicit owner without opening writable SQLite."""
    root = root.resolve(strict=True)
    database = root / "datareel.sqlite3"
    before = hashlib.sha256(database.read_bytes()).hexdigest()
    projects = []
    with sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            "SELECT * FROM projects ORDER BY project_id"
        ).fetchall()
        has_owners = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='project_owners'",
        ).fetchone()
        known = {row["project_id"] for row in rows}
        if set(owner_mapping) != known:
            raise ValueError(
                "Provide an explicit owner mapping for every project, and no others"
            )
        for row in rows:
            project_id = row["project_id"]
            SqliteFilesystemRepository._validate_identifier(project_id, "project ID")
            owner_id = str(UUID(owner_mapping[project_id]))
            if has_owners:
                existing = connection.execute(
                    "SELECT owner_id FROM project_owners WHERE project_id=?",
                    (project_id,),
                ).fetchone()
                if existing and existing[0] != owner_id:
                    raise ValueError(
                        f"Explicit owner conflicts for project {project_id}"
                    )
            revision_dir = root / "projects" / project_id / "revisions"
            revisions = []
            for revision in range(1, row["current_revision"] + 1):
                path = revision_dir / f"{revision}.json"
                if not path.resolve(strict=True).is_relative_to(root):
                    raise ValueError("Revision path escapes storage root")
                project = load_project(path)
                if project.project_id != project_id:
                    raise ValueError(
                        f"Revision identity mismatch: {project_id}/{revision}"
                    )
                revisions.append(
                    {
                        "revision": revision,
                        "file_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                        "snapshot_sha256": snapshot_checksum(project),
                    }
                )
            if not revisions:
                raise ValueError("Project must have at least one revision")
            projects.append(
                {"project_id": project_id, "owner_id": owner_id, "revisions": revisions}
            )
    after = hashlib.sha256(database.read_bytes()).hexdigest()
    if before != after:
        raise ValueError(
            "Legacy database changed during audit; retry from a consistent backup"
        )
    return {
        "dry_run": True,
        "database_sha256": before,
        "projects": projects,
        "writes_performed": 0,
        "notice": "No adoption performed. Preserve this manifest with your backup.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--owner-map", type=Path, required=True)
    args = parser.parse_args()
    try:
        owners = json.loads(args.owner_map.read_text(encoding="utf-8"))
        if not isinstance(owners, dict):
            raise ValueError("Owner mapping must be a JSON object")
        print(json.dumps(audit_legacy(args.root, owners), indent=2))
    except (ValueError, OSError, sqlite3.Error):
        raise SystemExit(
            "Legacy preflight failed. Check owner mappings and intact revisions."
        ) from None


if __name__ == "__main__":
    main()
