"""Owner-bound PostgreSQL snapshots; no filesystem or worker capability."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool, PoolTimeout
from pydantic import ValidationError

from datareel.project import ProjectSpec

from .auth import LOCAL_PRINCIPAL, Principal
from .errors import DataReelApiError
from .hosted_jobs import HostedJobMethods
from .persistence import (
    ProjectConflictError,
    ProjectNotFoundError,
    ProjectRepositoryError,
    SqliteFilesystemRepository,
    StoredProject,
)


def snapshot_checksum(project: ProjectSpec) -> str:
    payload = json.dumps(
        project.model_dump(mode="json", by_alias=True),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    )
    return hashlib.sha256(payload.encode()).hexdigest()


class PostgresStore:
    """Server capability: owns connections, never exposes an unscoped repository."""

    def __init__(self, url: str, *, pool_size: int = 5) -> None:
        if not url:
            raise ValueError("Hosted mode requires PLOTIZE_DATABASE_URL")
        self.pool = ConnectionPool(
            url,
            min_size=1,
            max_size=pool_size,
            timeout=10,
            open=False,
            kwargs={
                "autocommit": True,
                "row_factory": dict_row,
                "connect_timeout": 10,
                "prepare_threshold": None,
            },
            # set_config(..., true) also resets automatically at transaction end.
            reset=self._reset,
        )
        try:
            self.pool.open(wait=True, timeout=10)
            self._validate_role()
        except (psycopg.Error, PoolTimeout, ValueError):
            self.pool.close()
            raise ValueError(
                "Hosted database unavailable or unsafe: use the migrated "
                "least-privileged plotize_app role."
            ) from None

    @staticmethod
    def _reset(connection) -> None:
        connection.execute("RESET ALL")

    def _validate_role(self) -> None:
        with self.pool.connection() as connection:
            role = connection.execute("""SELECT oid, rolname, rolsuper, rolbypassrls,
                rolcreatedb, rolcreaterole, rolreplication FROM pg_roles
                WHERE rolname = current_user""").fetchone()
            if (
                not role
                or role["rolname"] != "plotize_app"
                or any(
                    role[key]
                    for key in (
                        "rolsuper",
                        "rolbypassrls",
                        "rolcreatedb",
                        "rolcreaterole",
                        "rolreplication",
                    )
                )
            ):
                raise ValueError("Unsafe application role")
            if connection.execute(
                "SELECT 1 FROM pg_auth_members WHERE member = %s",
                (role["oid"],),
            ).fetchone():
                raise ValueError("Application role must have no role memberships")
            tables = connection.execute("""SELECT c.relname, c.relrowsecurity,
                c.relforcerowsecurity, c.relowner FROM pg_class c
                JOIN pg_namespace n ON n.oid=c.relnamespace
                WHERE n.nspname='plotize' AND c.relname IN
                    ('profiles','projects','project_revisions',
                     'import_sessions','uploaded_files')""").fetchall()
            if len(tables) != 5 or any(
                not row["relrowsecurity"]
                or not row["relforcerowsecurity"]
                or row["relowner"] == role["oid"]
                for row in tables
            ):
                raise ValueError("Migrations/RLS required")

    def for_principal(self, principal: Principal) -> PostgresProjectRepository:
        return PostgresProjectRepository(self, principal)

    def close(self) -> None:
        self.pool.close()


class PostgresProjectRepository(HostedJobMethods):
    """Every operation uses verified identity inside the same SQL transaction."""

    def __init__(self, store: PostgresStore, principal: Principal) -> None:
        if not isinstance(principal, Principal) or principal == LOCAL_PRINCIPAL:
            raise ValueError("Hosted storage requires a verified principal")
        try:
            self.owner_id = str(UUID(principal.user_id))
        except (ValueError, AttributeError):
            raise ValueError("Hosted storage requires a UUID user identity") from None
        self.store = store

    @contextmanager
    def _transaction(self) -> Iterator:
        try:
            with self.store.pool.connection() as connection:
                with connection.transaction():
                    connection.execute(
                        "SELECT set_config('plotize.user_id', %s, true)",
                        (self.owner_id,),
                    )
                    connection.execute("SET LOCAL statement_timeout = '15s'")
                    yield connection
        except psycopg.errors.UniqueViolation:
            raise ProjectConflictError("Project or revision already exists") from None
        except psycopg.errors.TooManyConnections:
            raise DataReelApiError(
                status=429,
                code="render_queue_full",
                title="Render queue full",
                detail="Wait for an existing export to finish before trying again.",
            ) from None
        except (psycopg.Error, PoolTimeout) as error:
            if getattr(error, "sqlstate", None) in {"PZ403", "PZ409", "PZ429", "PZ503"}:
                from .entitlements import policy_error

                raise policy_error(error.sqlstate, error.diag.message_primary) from None
            raise ProjectRepositoryError(
                "Project storage operation failed safely"
            ) from None

    def create_import_project(self, project: ProjectSpec) -> StoredProject:
        from .entitlements import VideoAllowance, fit_new_project_video_defaults

        with self._transaction() as connection:
            data = connection.execute(
                "SELECT plotize.my_usage()->'video' AS video"
            ).fetchone()
        limits = VideoAllowance.model_validate(data["video"])
        return self.create_project(fit_new_project_video_defaults(project, limits))

    @staticmethod
    def _identifier(project_id: str) -> None:
        SqliteFilesystemRepository._validate_identifier(project_id, "project ID")

    @staticmethod
    def _metadata(row) -> StoredProject:
        return StoredProject(
            project_id=row["project_id"],
            title=row["title"],
            revision=row["current_revision"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _snapshot(row) -> ProjectSpec:
        if row is None:
            raise ProjectNotFoundError("Project or revision was not found")
        try:
            if row["actual_sha256"] != row["sha256"]:
                raise ValueError("Snapshot checksum mismatch")
            return ProjectSpec.model_validate(row["spec"])
        except (ValueError, ValidationError):
            raise ProjectRepositoryError(
                "Stored snapshot failed integrity checks"
            ) from None

    def _insert_snapshot(self, connection, project: ProjectSpec, revision: int) -> None:
        connection.execute(
            """INSERT INTO plotize.project_revisions
            (project_id,owner_id,revision,spec,sha256)
            SELECT %s,%s,%s,document,
                encode(sha256(convert_to(document::text,'UTF8')),'hex')
            FROM (SELECT %s::jsonb AS document) snapshot""",
            (
                project.project_id,
                self.owner_id,
                revision,
                Jsonb(project.model_dump(mode="json", by_alias=True)),
            ),
        )

    def create_project(self, project: ProjectSpec) -> StoredProject:
        self._identifier(project.project_id)
        with self._transaction() as connection:
            connection.execute(
                "INSERT INTO plotize.profiles(user_id) VALUES (%s) "
                "ON CONFLICT DO NOTHING",
                (self.owner_id,),
            )
            row = connection.execute(
                """INSERT INTO plotize.projects
                (project_id,owner_id,title,current_revision,created_at,updated_at)
                VALUES (%s,%s,%s,1,%s,%s) RETURNING *""",
                (
                    project.project_id,
                    self.owner_id,
                    project.title,
                    project.created_at,
                    project.updated_at,
                ),
            ).fetchone()
            self._insert_snapshot(connection, project, 1)
        return self._metadata(row)

    def list_projects(self) -> list[StoredProject]:
        with self._transaction() as connection:
            rows = connection.execute(
                """SELECT * FROM plotize.projects
                WHERE owner_id=%s ORDER BY updated_at DESC, project_id""",
                (self.owner_id,),
            ).fetchall()
        return [self._metadata(row) for row in rows]

    def find_project_metadata(self, project_id: str) -> StoredProject | None:
        with self._transaction() as connection:
            row = connection.execute(
                """SELECT project_id,title,current_revision,created_at,updated_at
                FROM plotize.projects WHERE owner_id=%s AND project_id=%s""",
                (self.owner_id, project_id),
            ).fetchone()
        return self._metadata(row) if row is not None else None

    def load_project(self, project_id: str) -> ProjectSpec:
        self._identifier(project_id)
        with self._transaction() as connection:
            row = connection.execute(
                """SELECT r.spec,r.sha256,
                encode(sha256(convert_to(r.spec::text,'UTF8')),'hex') AS actual_sha256
                FROM plotize.projects p JOIN plotize.project_revisions r
                ON r.project_id=p.project_id AND r.revision=p.current_revision
                WHERE p.project_id=%s AND p.owner_id=%s""",
                (project_id, self.owner_id),
            ).fetchone()
        return self._snapshot(row)

    def load_project_revision(self, project_id: str, revision: int) -> ProjectSpec:
        self._identifier(project_id)
        with self._transaction() as connection:
            row = connection.execute(
                """SELECT spec,sha256,
                encode(sha256(convert_to(spec::text,'UTF8')),'hex') AS actual_sha256
                FROM plotize.project_revisions
                WHERE project_id=%s AND revision=%s AND owner_id=%s""",
                (project_id, revision, self.owner_id),
            ).fetchone()
        return self._snapshot(row)

    def update_project(
        self, project: ProjectSpec, *, expected_revision: int
    ) -> StoredProject:
        self._identifier(project.project_id)
        with self._transaction() as connection:
            connection.execute("SELECT plotize.lock_my_entitlement()")
            row = connection.execute(
                """SELECT * FROM plotize.projects
                WHERE project_id=%s AND owner_id=%s FOR UPDATE""",
                (project.project_id, self.owner_id),
            ).fetchone()
            if row is None:
                raise ProjectNotFoundError("Project was not found")
            if row["current_revision"] != expected_revision:
                raise ProjectConflictError("Project revision changed")
            if row["created_at"] != project.created_at:
                raise ProjectRepositoryError("Project creation timestamp is immutable")
            revision = expected_revision + 1
            self._insert_snapshot(connection, project, revision)
            row = connection.execute(
                """UPDATE plotize.projects SET
                current_revision=%s,title=%s,updated_at=%s
                WHERE project_id=%s AND owner_id=%s RETURNING *""",
                (
                    revision,
                    project.title,
                    project.updated_at,
                    project.project_id,
                    self.owner_id,
                ),
            ).fetchone()
        return self._metadata(row)

    def delete_project(
        self, project_id: str, *, expected_revision: int | None = None
    ) -> None:
        self._identifier(project_id)
        with self._transaction() as connection:
            connection.execute("SELECT plotize.lock_my_entitlement()")
            row = connection.execute(
                """SELECT current_revision FROM plotize.projects
                WHERE project_id=%s AND owner_id=%s FOR UPDATE""",
                (project_id, self.owner_id),
            ).fetchone()
            if row is None:
                raise ProjectNotFoundError("Project was not found")
            if (
                expected_revision is not None
                and row["current_revision"] != expected_revision
            ):
                raise ProjectConflictError("Project revision changed")
            connection.execute(
                "DELETE FROM plotize.projects WHERE project_id=%s AND owner_id=%s",
                (project_id, self.owner_id),
            )

    def list_artifacts(self, project_id: str) -> list:
        return super().list_artifacts(project_id)

    def get_artifact(self, artifact_id: str):
        return super().get_artifact(artifact_id)

    def get_export_job(self, job_id: str):
        return super().get_export_job(job_id)

    def cancel_export_job(self, job_id: str):
        return super().cancel_export_job(job_id)

    def create_or_get_export_job(self, **kwargs):
        return super().create_or_get_export_job(**kwargs)
