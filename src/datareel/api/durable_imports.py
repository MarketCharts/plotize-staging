"""Owner-scoped durable review lifecycle; source parsing stays in projects.py."""

import hashlib
import json
import tempfile
from pathlib import Path
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request, UploadFile
from fastapi.responses import StreamingResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from datareel.design_images import (
    MAX_DESIGN_IMAGE_BYTES,
    DesignImageTooLarge,
    normalize_design_image,
    verify_design_image,
)
from datareel.project import DesignImageRef

from .dependencies import get_project_repository
from .errors import DataReelApiError
from .persistence import (
    ProjectConflictError,
    ProjectNotFoundError,
    SqliteFilesystemRepository,
)
from .postgres import PostgresProjectRepository
from .private_storage import SupabaseObjects, unavailable
from .schemas import ImportReviewResponse, ProjectCreationResponse

router = APIRouter(prefix="/v1/import-reviews", tags=["imports"])
design_uploads_router = APIRouter(prefix="/v1/projects", tags=["design"])
Repository = Annotated[object, Depends(get_project_repository)]


def missing():
    return DataReelApiError(
        status=404,
        code="import_not_found",
        title="Import not found",
        detail="This import or file is unavailable.",
    )


def objects(request: Request):
    adapter = getattr(request.app.state, "private_objects", None)
    if adapter is None:
        settings = request.app.state.settings
        try:
            adapter = SupabaseObjects(
                settings.storage_url, settings.storage_service_key
            )
        except ValueError:
            raise unavailable() from None
        request.app.state.private_objects = adapter
    return adapter


def require_hosted(repository):
    if not isinstance(repository, PostgresProjectRepository):
        raise missing()
    return repository


def load_session(repository, session_id):
    require_hosted(repository)
    with repository._transaction() as connection:
        row = connection.execute(
            """SELECT * FROM plotize.import_sessions
            WHERE session_id=%s AND kind<>'design-image'
            AND (expires_at>now() OR status='completed')
            AND status IN ('ready','completed')""",
            (session_id,),
        ).fetchone()
    if not row:
        raise missing()
    return row


@design_uploads_router.post(
    "/{project_id}/design-images", response_model=DesignImageRef
)
def upload_design_image(
    project_id: str, file: UploadFile, request: Request,
    repository: Repository,
) -> DesignImageRef:
    try:
        repository.load_project(project_id)
    except ProjectNotFoundError:
        raise missing() from None
    try:
        data = normalize_design_image(file.file.read(MAX_DESIGN_IMAGE_BYTES + 1))
    except ValueError as error:
        raise DataReelApiError(
            status=422,
            code="design_image_dimensions" if isinstance(error, DesignImageTooLarge)
            else "invalid_design_image",
            title="Image not accepted",
            detail=str(error),
        ) from None
    identifier, session = uuid4(), uuid4()
    ref = DesignImageRef(
        asset_id=identifier.hex, sha256=hashlib.sha256(data).hexdigest()
    )
    if isinstance(repository, SqliteFilesystemRepository):
        repository.save_design_image(project_id, identifier.hex, data)
        return ref
    require_hosted(repository)
    adapter = objects(request)
    key = adapter.key(repository.owner_id, str(session), str(identifier))
    with repository._transaction() as connection:
        connection.execute(
            """INSERT INTO plotize.import_sessions(session_id,owner_id,kind)
            VALUES (%s,%s,'design-image')""",
            (session, repository.owner_id),
        )
        connection.execute(
            """INSERT INTO plotize.uploaded_files
            (file_id,session_id,owner_id,object_key,filename,ordinal,
            content_type,size_bytes,sha256)
            VALUES (%s,%s,%s,%s,'image.png',0,'image/png',%s,%s)""",
            (identifier, session, repository.owner_id, key, len(data), ref.sha256),
        )
    with tempfile.TemporaryDirectory(prefix="plotize-image-") as scratch:
        path = Path(scratch) / "image.png"
        path.write_bytes(data)
        adapter.put(key, path)
    with repository._transaction() as connection:
        connection.execute(
            "UPDATE plotize.import_sessions SET status='completed',project_id=%s "
            "WHERE session_id=%s", (project_id, session),
        )
        connection.execute(
            "UPDATE plotize.uploaded_files SET status='ready' WHERE file_id=%s",
            (identifier,),
        )
    return ref


def require_design_image(repository, project_id: str, ref: DesignImageRef) -> None:
    if isinstance(repository, SqliteFilesystemRepository):
        try:
            data = repository.load_design_image(project_id, ref.asset_id)
            verify_design_image(ref, data)
            return
        except (ProjectNotFoundError, ValueError):
            pass
    elif isinstance(repository, PostgresProjectRepository):
        with repository._transaction() as connection:
            row = connection.execute(
                """SELECT 1 FROM plotize.uploaded_files f
                JOIN plotize.import_sessions s USING(session_id,owner_id)
                WHERE s.kind='design-image' AND s.status='completed'
                AND f.status='ready'
                AND s.project_id=%s AND f.file_id=%s AND f.sha256=%s""",
                (project_id, UUID(ref.asset_id), ref.sha256),
            ).fetchone()
        if row:
            return
    raise DataReelApiError(
        status=422, code="design_image_unavailable", title="Image unavailable",
        detail="Choose an image uploaded to this project.",
    )


def persist_review(request, repository, paths, names, response, kind):
    if not isinstance(repository, PostgresProjectRepository):
        return response
    adapter = objects(request)
    session_id = uuid4()
    records = []
    for path, name in zip(paths, names, strict=True):
        file_id = uuid4()
        records.append(
            (
                file_id,
                adapter.key(repository.owner_id, str(session_id), str(file_id)),
                path,
                name,
                path.stat().st_size,
                hashlib.sha256(path.read_bytes()).hexdigest(),
            )
        )
    with repository._transaction() as connection:
        connection.execute(
            "INSERT INTO plotize.profiles(user_id) VALUES (%s) ON CONFLICT DO NOTHING",
            (repository.owner_id,),
        )
        connection.execute(
            """INSERT INTO plotize.import_sessions(session_id,owner_id,kind)
            VALUES (%s,%s,%s)""",
            (session_id, repository.owner_id, kind),
        )
        for ordinal, (file_id, key, _path, name, size, sha) in enumerate(records):
            connection.execute(
                """INSERT INTO plotize.uploaded_files
                (file_id,session_id,owner_id,object_key,filename,ordinal,content_type,size_bytes,sha256)
                VALUES (%s,%s,%s,%s,%s,%s,'application/octet-stream',%s,%s)""",
                (
                    file_id,
                    session_id,
                    repository.owner_id,
                    key,
                    name,
                    ordinal,
                    size,
                    sha,
                ),
            )
    # Staging records survive exceptions/process death, so bounded cleanup can
    # find even an object whose upload succeeded but response was interrupted.
    for _, key, path, _, _, _ in records:
        adapter.put(key, path)
    result = response.model_copy(update={"review_id": str(session_id)})
    with repository._transaction() as connection:
        connection.execute(
            "UPDATE plotize.uploaded_files SET status='ready' WHERE session_id=%s",
            (session_id,),
        )
        connection.execute(
            "UPDATE plotize.import_sessions SET status='ready',review=%s "
            "WHERE session_id=%s",
            (Jsonb(result.model_dump(mode="json")), session_id),
        )
    return result


@router.get("/{session_id}", response_model=ImportReviewResponse)
def inspect_review(session_id: UUID, repository: Repository):
    row = load_session(repository, session_id)
    return {**row["review"], "draft_selection": row["draft_selection"]}


@router.delete("/{session_id}", status_code=204)
def reject_review(session_id: UUID, repository: Repository):
    row = load_session(repository, session_id)
    if row["selection"] is not None and row["project_id"] is None:
        raise DataReelApiError(
            status=409,
            code="import_in_progress",
            title="Import in progress",
            detail="Wait for this import to finish before rejecting it.",
        )
    with repository._transaction() as connection:
        connection.execute(
            "UPDATE plotize.import_sessions SET status='rejected' "
            "WHERE session_id=%s AND project_id IS NULL",
            (session_id,),
        )


@router.get("/{session_id}/files/{file_id}/content")
def download_file(
    session_id: UUID, file_id: UUID, request: Request, repository: Repository
):
    load_session(repository, session_id)
    with repository._transaction() as connection:
        row = connection.execute(
            """SELECT * FROM plotize.uploaded_files
            WHERE session_id=%s AND file_id=%s AND status='ready' """,
            (session_id, file_id),
        ).fetchone()
    if not row:
        raise missing()
    adapter = objects(request)

    def stream():
        digest = hashlib.sha256()
        count = 0
        for chunk in adapter.read(row["object_key"], row["size_bytes"]):
            digest.update(chunk)
            count += len(chunk)
            yield chunk
        if count != row["size_bytes"] or digest.hexdigest() != row["sha256"]:
            raise unavailable()

    # Never execute uploaded HTML/text on the authenticated application origin.
    return StreamingResponse(
        stream(),
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": 'attachment; filename="original-table.txt"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox",
            "X-Content-SHA256": row["sha256"],
        },
    )


@router.get("/{session_id}/files")
def list_files(session_id: UUID, repository: Repository):
    load_session(repository, session_id)
    with repository._transaction() as connection:
        return connection.execute(
            """SELECT file_id,filename,size_bytes,sha256,content_type
            FROM plotize.uploaded_files WHERE session_id=%s AND status='ready'
            ORDER BY ordinal""",
            (session_id,),
        ).fetchall()


class CommitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    selection: dict = Field(default_factory=dict)


@router.put("/{session_id}/selection", response_model=ImportReviewResponse)
def save_selection(session_id: UUID, payload: CommitRequest, repository: Repository):
    from .schemas import CsvFilesSelectionRequest, ImportSelectionRequest

    row = load_session(repository, session_id)
    model = (
        CsvFilesSelectionRequest
        if row["kind"] == "csv-files"
        else ImportSelectionRequest
    )
    try:
        selection = model.model_validate(payload.selection).model_dump(mode="json")
    except ValueError:
        raise DataReelApiError(
            status=422,
            code="invalid_import_selection",
            title="Choose columns",
            detail="Review the required columns, data shape and unit.",
        ) from None
    with repository._transaction() as connection:
        connection.execute(
            """UPDATE plotize.import_sessions SET draft_selection=%s
            WHERE session_id=%s AND status='ready' AND selection IS NULL""",
            (Jsonb(selection), session_id),
        )
    return inspect_review(session_id, repository)


class CommitRepository:
    """Stable project identity makes a retry safe after a lost completion reply."""

    def __init__(self, repository, project_id):
        self.repository = repository
        self.import_project_id = project_id

    def create_import_project(self, project):
        try:
            return self.repository.create_import_project(project)
        except ProjectConflictError:
            self.repository.load_project(project.project_id)
            return next(
                p
                for p in self.repository.list_projects()
                if p.project_id == project.project_id
            )

    def load_project(self, project_id):
        return self.repository.load_project(project_id)


def restore_original(adapter, file, path):
    digest = hashlib.sha256()
    size = 0
    with path.open("wb") as target:
        for chunk in adapter.read(file["object_key"], file["size_bytes"]):
            target.write(chunk)
            digest.update(chunk)
            size += len(chunk)
    if size != file["size_bytes"] or digest.hexdigest() != file["sha256"]:
        raise unavailable()


@router.post("/{session_id}/project", response_model=ProjectCreationResponse)
async def commit_review(
    session_id: UUID, payload: CommitRequest, request: Request, repository: Repository
):
    from .projects import (
        create_csv_files_project_endpoint,
        create_csv_project_endpoint,
        create_table_project_endpoint,
    )
    from .schemas import TableProjectRequest

    row = load_session(repository, session_id)
    from .schemas import CsvFilesSelectionRequest, ImportSelectionRequest

    model = (
        CsvFilesSelectionRequest
        if row["kind"] == "csv-files"
        else ImportSelectionRequest
    )
    try:
        payload.selection = model.model_validate(payload.selection).model_dump(
            mode="json"
        )
    except ValueError:
        raise DataReelApiError(
            status=422,
            code="invalid_import_selection",
            title="Choose columns",
            detail="Review the selected columns, shape and unit.",
        ) from None
    with repository._transaction() as connection:
        locked = connection.execute(
            """SELECT selection FROM plotize.import_sessions
            WHERE session_id=%s FOR UPDATE""",
            (session_id,),
        ).fetchone()
        if locked["selection"] is not None and locked["selection"] != payload.selection:
            raise DataReelApiError(
                status=409,
                code="import_selection_conflict",
                title="Import changed",
                detail="This import was already confirmed with other choices.",
            )
        connection.execute(
            "UPDATE plotize.import_sessions SET selection=%s WHERE session_id=%s",
            (Jsonb(payload.selection), session_id),
        )
        files = connection.execute(
            """SELECT * FROM plotize.uploaded_files
            WHERE session_id=%s AND status='ready' ORDER BY ordinal""",
            (session_id,),
        ).fetchall()
    adapter = objects(request)
    wrapper = CommitRepository(repository, str(session_id))
    settings = request.app.state.settings
    with tempfile.TemporaryDirectory(prefix="plotize-private-import-") as directory:
        uploads = []
        handles = []
        try:
            for index, file in enumerate(files):
                path = Path(directory) / str(index)
                await run_in_threadpool(restore_original, adapter, file, path)
                handle = path.open("rb")
                handles.append(handle)
                uploads.append(UploadFile(handle, filename=file["filename"]))
            if row["kind"] == "csv":
                result = await create_csv_project_endpoint(
                    json.dumps(payload.selection), uploads[0], settings, wrapper
                )
            elif row["kind"] == "csv-files":
                result = await create_csv_files_project_endpoint(
                    json.dumps(payload.selection), uploads, settings, wrapper
                )
            else:
                text = Path(directory, "0").read_text(encoding="utf-8")
                result = create_table_project_endpoint(
                    TableProjectRequest(**payload.selection, text=text),
                    settings,
                    wrapper,
                )
        except DataReelApiError:
            with repository._transaction() as connection:
                connection.execute(
                    """UPDATE plotize.import_sessions SET selection=NULL
                    WHERE session_id=%s AND project_id IS NULL AND NOT EXISTS
                    (SELECT 1 FROM plotize.projects WHERE project_id=%s)""",
                    (session_id, str(session_id)),
                )
            raise
        finally:
            for handle in handles:
                handle.close()
    with repository._transaction() as connection:
        connection.execute(
            "UPDATE plotize.import_sessions SET status='completed',project_id=%s "
            "WHERE session_id=%s",
            (result.project_id, session_id),
        )
    return result


def cleanup(repository, adapter, *, limit=25):
    """Explicit owner-scoped, bounded retryable cleanup, never a bucket-wide list."""
    require_hosted(repository)
    if not 1 <= limit <= 100:
        raise ValueError("Cleanup limit must be 1..100")
    removed = 0
    with repository._transaction() as connection:
        rows = connection.execute(
            """SELECT f.* FROM plotize.uploaded_files f
            JOIN plotize.import_sessions s USING(session_id,owner_id)
            WHERE f.status<>'deleted' AND s.project_id IS NULL
            AND (s.selection IS NULL OR s.expires_at<now()-interval '1 hour')
            AND (s.expires_at<now() OR s.status='rejected')
            ORDER BY f.created_at LIMIT %s FOR UPDATE OF f SKIP LOCKED""",
            (limit,),
        ).fetchall()
        for row in rows:
            adapter.delete(row["object_key"])
            connection.execute(
                "UPDATE plotize.uploaded_files SET status='deleted' WHERE file_id=%s",
                (row["file_id"],),
            )
            removed += 1
    return removed


@router.post("/cleanup")
def cleanup_owned_imports(request: Request, repository: Repository):
    return {"removed": cleanup(repository, objects(request))}
