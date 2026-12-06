"""Owner-scoped queue API and narrowly privileged worker RPC client."""

import os
import re
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
from psycopg.rows import dict_row

from .persistence import (
    ProjectConflictError,
    ProjectNotFoundError,
    StoredArtifact,
    StoredExportJob,
)


def renderer_version() -> str:
    """Read after the CLI's explicit environment file has been loaded."""
    value = os.environ.get("PLOTIZE_RENDERER_VERSION", "plotize-render-v2")
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", value):
        raise ValueError("Invalid renderer release identifier")
    return f"{value}.layout9"


def job_record(row):
    if not row:
        raise ProjectNotFoundError("Export job was not found")
    fields = {name: row.get(name) for name in StoredExportJob.__dataclass_fields__}
    fields["artifact_path"] = None
    return StoredExportJob(**fields)


def artifact_record(row):
    if not row:
        raise ProjectNotFoundError("Artifact was not found")
    return StoredArtifact(
        artifact_id=row["artifact_id"],
        project_id=row["project_id"],
        project_revision=row["project_revision"],
        kind={"png": "chart_png", "html": "chart_html", "mp4": "video_mp4"}[
            row["export_format"]
        ],
        format=row["export_format"],
        content_type={"png": "image/png", "html": "text/html", "mp4": "video/mp4"}[
            row["export_format"]
        ],
        path=Path(),
        size_bytes=row["size_bytes"],
        sha256=row["sha256"],
        created_at=row["created_at"],
        object_key=row["object_key"],
        current_renderer=row["renderer_version"] == renderer_version(),
    )


class HostedJobMethods:
    def create_or_get_export_job(self, *, project_id, project_revision, export_format):
        requested = f"job_{uuid4().hex}"
        with self._transaction() as connection:
            identifier = connection.execute(
                "SELECT plotize.enqueue_render(%s,%s,%s,%s,%s) AS id",
                (
                    requested,
                    project_id,
                    project_revision,
                    export_format,
                    renderer_version(),
                ),
            ).fetchone()["id"]
            row = connection.execute(
                "SELECT * FROM plotize.render_jobs WHERE job_id=%s", (identifier,)
            ).fetchone()
        return job_record(row), identifier == requested

    def get_export_job(self, job_id):
        with self._transaction() as connection:
            row = connection.execute(
                "SELECT * FROM plotize.render_jobs WHERE job_id=%s", (job_id,)
            ).fetchone()
        return job_record(row)

    def cancel_export_job(self, job_id):
        self.get_export_job(job_id)
        with self._transaction() as connection:
            success = connection.execute(
                "SELECT plotize.cancel_render(%s) AS ok", (job_id,)
            ).fetchone()["ok"]
        if not success:
            raise ProjectConflictError("The job already finished")
        return self.get_export_job(job_id)

    def list_artifacts(self, project_id):
        self.load_project(project_id)
        with self._transaction() as connection:
            rows = connection.execute(
                """SELECT a.*,j.project_id,j.project_revision,j.export_format,
                j.renderer_version
                FROM plotize.render_artifacts a
                JOIN plotize.render_jobs j USING(job_id,owner_id)
                WHERE j.project_id=%s AND a.status='ready' AND j.status='succeeded'
                AND j.artifact_id=a.artifact_id ORDER BY a.created_at DESC""",
                (project_id,),
            ).fetchall()
        return [artifact_record(row) for row in rows]

    def get_artifact(self, artifact_id):
        with self._transaction() as connection:
            row = connection.execute(
                """SELECT a.*,j.project_id,j.project_revision,j.export_format,
                j.renderer_version
                FROM plotize.render_artifacts a
                JOIN plotize.render_jobs j USING(job_id,owner_id)
                WHERE a.artifact_id=%s AND a.status='ready' AND j.status='succeeded'
                AND j.artifact_id=a.artifact_id""",
                (artifact_id,),
            ).fetchone()
        return artifact_record(row)


class WorkerQueue:
    """No project/user CRUD capability, and no browser token impersonation."""

    def __init__(self, url):
        self.url = url
        with self.connect() as connection:
            role = connection.execute("""SELECT rolname,rolsuper,rolbypassrls,
                rolcreatedb,rolcreaterole,rolreplication,oid
                FROM pg_roles WHERE rolname=current_user""").fetchone()
            if role["rolname"] != "plotize_worker" or any(
                role[k]
                for k in (
                    "rolsuper",
                    "rolbypassrls",
                    "rolcreatedb",
                    "rolcreaterole",
                    "rolreplication",
                )
            ):
                raise ValueError("Use the dedicated unprivileged worker role")
            if connection.execute(
                "SELECT 1 FROM pg_auth_members WHERE member=%s", (role["oid"],)
            ).fetchone():
                raise ValueError("Worker must have no role memberships")

    def connect(self):
        return psycopg.connect(
            self.url,
            connect_timeout=10,
            autocommit=True,
            row_factory=dict_row,
            prepare_threshold=None,
        )

    def call(self, name, *values):
        allowed = {
            "claim_render": 5,
            "renew_render": 3,
            "stage_render": 6,
            "finish_render": 6,
            "render_background_image": 3,
            "render_design_image": 4,
            "render_cleanup_ack": 1,
            "reconcile_usage": 1,
        }
        if name not in allowed or len(values) != allowed[name]:
            raise ValueError("Invalid queue RPC")
        with self.connect() as connection:
            placeholders = ",".join(["%s"] * len(values))
            return connection.execute(
                f"SELECT plotize.{name}({placeholders}) AS result", values
            ).fetchone()["result"]

    def cleanup_keys(self):
        with self.connect() as connection:
            return [
                row["key"]
                for row in connection.execute(
                    "SELECT plotize.render_cleanup_candidates(25) AS key"
                ).fetchall()
            ]

    def claim(self, worker, lane="all", timeout=900):
        fence = uuid4()
        return self.call(
            "claim_render", UUID(str(worker)), fence, lane, renderer_version(), timeout
        )
