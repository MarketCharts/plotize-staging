"""Dedicated leased worker. Does not use the SQLite worker or user JWTs."""

import argparse
import hashlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
from psycopg.conninfo import conninfo_to_dict

from .errors import DataReelApiError
from .hosted_jobs import WorkerQueue, renderer_version
from .private_storage import SupabaseObjects
from .render_child import RenderChildExit, safe_input_diagnostic


class RenderAttemptFailure(ValueError):
    """An internal, fixed diagnostic code safe to write to worker logs."""


def child_environment(directory):
    names = (
        "PATH",
        "SYSTEMROOT",
        "WINDIR",
        "HOME",
        "USERPROFILE",
        "APPDATA",
        "LOCALAPPDATA",
        "LANG",
    )
    env = {key: os.environ[key] for key in names if key in os.environ}
    env.update(
        PYTHONUTF8="1",
        PYTHONPATH=str(Path(__file__).resolve().parents[2]),
        TEMP=str(directory),
        TMP=str(directory),
        TMPDIR=str(directory),
        MPLCONFIGDIR=str(directory / "mpl"),
        PLOTIZE_RENDER_CONCURRENCY="1",
    )
    return env


def isolated_child_environment(directory: Path) -> dict[str, str]:
    return {
        **child_environment(directory), "HOME": str(directory),
        "PLOTIZE_RENDER_ISOLATED": "1",
    }


def stop_process(process):
    if os.name == "nt":
        if process.poll() is not None:
            return
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.wait(timeout=15)


def sandbox_command(directory: Path, command: list[str]) -> list[str]:
    """Isolate rendering from the worker's network, processes and credentials."""
    if sys.platform != "linux" or not directory.is_relative_to(Path("/tmp")):
        raise ValueError("Hosted rendering requires Linux and private /tmp scratch")
    return [
        "/usr/bin/bwrap", "--unshare-all", "--die-with-parent", "--disable-userns",
        "--cap-drop", "ALL",
        "--ro-bind", "/usr", "/usr", "--ro-bind", "/etc", "/etc",
        "--ro-bind", "/opt/datareel", "/opt/datareel",
        "--symlink", "usr/bin", "/bin", "--symlink", "usr/lib", "/lib",
        "--symlink", "usr/lib64", "/lib64", "--proc", "/proc", "--dev", "/dev",
        "--bind", str(directory), "/tmp",
        "--chdir", "/opt/datareel", "--", *command,
    ]


def verify_sandbox() -> None:
    """Fail before claiming a job if namespaces or scratch mounts are unavailable."""
    failure = "Renderer isolation unavailable. Use a verified Linux worker host."
    if sys.platform != "linux":
        raise SystemExit(failure)
    parent_net = os.readlink("/proc/self/ns/net")
    parent_pid = os.readlink("/proc/self/ns/pid")
    with tempfile.TemporaryDirectory(prefix="plotize-isolation-", dir="/tmp") as path:
        directory = Path(path)
        code = (
            "import os,socket; "
            "assert {name for _,name in socket.if_nameindex()} == {'lo'}; "
            f"assert os.readlink('/proc/self/ns/net') != {parent_net!r}; "
            f"assert os.readlink('/proc/self/ns/pid') != {parent_pid!r}; "
            "assert os.statvfs('/opt/datareel').f_flag & os.ST_RDONLY; "
            "open('/tmp/probe','wb').close()"
        )
        try:
            subprocess.run(
                sandbox_command(directory, [sys.executable, "-c", code]),
                env=child_environment(Path("/tmp")), capture_output=True,
                timeout=10, check=True,
            )
        except (OSError, ValueError, subprocess.SubprocessError):
            raise SystemExit(failure) from None
        if not (directory / "probe").is_file():
            raise SystemExit("Renderer scratch isolation unavailable.")


def operational_event(event: str, **fields) -> None:
    print(json.dumps({"event": event, **fields}), flush=True)


def scratch_size(directory):
    total = 0
    for path in directory.rglob("*"):
        try:
            if path.is_file():
                total += path.stat().st_size
        except FileNotFoundError:
            # Remotion/FFmpeg remove intermediates concurrently with monitoring.
            continue
    return total


class HostedWorker:
    def __init__(
        self,
        queue,
        objects,
        *,
        timeout=900,
        max_output=20 * 1024 * 1024,
        max_scratch=512 * 1024 * 1024,
        isolate=False,
        shutdown=None,
    ):
        if not 10 <= timeout <= 1800 or not 1 <= max_output <= 256 * 1024 * 1024:
            raise ValueError("Worker limits outside supported bounds")
        self.queue, self.objects = queue, objects
        self.timeout, self.max_output = timeout, max_output
        if not 64 * 1024 * 1024 <= max_scratch <= 4 * 1024**3:
            raise ValueError("Worker scratch limit outside supported bounds")
        self.max_scratch = max_scratch
        self.isolate = isolate
        self.shutdown = shutdown if shutdown is not None else threading.Event()
        self.worker_id = uuid4()

    def run_next(self, lane="all"):
        if self.shutdown.is_set():
            return False
        job = self.queue.claim(self.worker_id, lane, self.timeout)
        if job is None:
            return False
        self.run(job)
        return True

    def run(self, job):
        lost, done = threading.Event(), threading.Event()
        fence = UUID(job["fence"])
        job_id = job["job_id"]
        started = time.monotonic()

        def heartbeat():
            while not done.wait(5):
                try:
                    if not self.queue.call(
                        "renew_render", job_id, self.worker_id, fence
                    ):
                        lost.set()
                        return
                except psycopg.Error:
                    lost.set()
                    return

        thread = threading.Thread(target=heartbeat, daemon=True)
        thread.start()
        success = False
        artifact = None
        stage = "approved_options"
        child_exit = None
        input_issues = None
        try:
            options = job["options"]
            approved = dict(job["spec"]["export_settings"])
            approved.pop("renderer_path", None)
            watermark = options.get("watermark")
            if (
                type(watermark) is not bool
                or options
                != {
                    **approved,
                    "watermark": watermark,
                }
                or (watermark and job["export_format"] != "mp4")
            ):
                raise RenderAttemptFailure("inconsistent_options")
            stage = "prepare_snapshot"
            with tempfile.TemporaryDirectory(
                prefix="plotize-render-", dir="/tmp" if self.isolate else None,
            ) as scratch:
                directory = Path(scratch)
                source = directory / "project.json"
                source.write_text(json.dumps(job["spec"]), encoding="utf-8")
                stage = "load_design_images"
                self.prepare_design_images(job, directory, fence)
                output = directory / f"chart.{job['export_format']}"
                stage = "start_renderer"
                log_path = directory / "render.log"
                command = [
                    sys.executable, "-m", "datareel.api.render_child",
                    str(source), str(output), job["export_format"],
                ]
                env = child_environment(directory)
                if self.isolate:
                    command[-3:-1] = [f"/tmp/{source.name}", f"/tmp/{output.name}"]
                    command = sandbox_command(directory, command)
                    env = isolated_child_environment(Path("/tmp"))
                    env["PLOTIZE_RENDER_FILE_LIMIT_BYTES"] = str(self.max_scratch)
                with log_path.open("wb") as log:
                    process = subprocess.Popen(
                        command,
                        env={
                            **env,
                            "PLOTIZE_HOSTED_WATERMARK": "1" if watermark else "0",
                        },
                        stdout=log,
                        stderr=log,
                        start_new_session=os.name != "nt",
                        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP
                        if os.name == "nt"
                        else 0,
                    )
                    stage = "run_renderer"
                    try:
                        while process.poll() is None:
                            used = scratch_size(directory)
                            if self.shutdown.is_set():
                                raise RenderAttemptFailure("worker_shutdown")
                            if lost.is_set():
                                raise RenderAttemptFailure("lease_lost")
                            if time.monotonic() - started > self.timeout:
                                raise RenderAttemptFailure("render_timeout")
                            if used > self.max_scratch:
                                raise RenderAttemptFailure("scratch_limit")
                            if log_path.stat().st_size > 1024 * 1024:
                                raise RenderAttemptFailure("render_log_limit")
                            time.sleep(0.1)
                        if process.returncode != 0:
                            child_exit = process.returncode
                            if child_exit == RenderChildExit.RENDER_INPUT_REJECTED:
                                with log_path.open("rb") as diagnostics:
                                    diagnostics.seek(
                                        max(0, log_path.stat().st_size - 8192)
                                    )
                                    tail = diagnostics.read(8192).decode(
                                        "utf-8", "replace",
                                    )
                                    input_issues = safe_input_diagnostic(tail)
                            code = (
                                RenderChildExit(child_exit).name.lower()
                                if child_exit in RenderChildExit
                                else "unexpected_child_exit"
                            )
                            raise RenderAttemptFailure(code)
                        if scratch_size(directory) > self.max_scratch:
                            raise RenderAttemptFailure("scratch_limit")
                    finally:
                        stop_process(process)
                stage = "publish_artifact"
                self.publish(job, output, fence, lost)
                artifact = self._artifact
                success = True
        except (OSError, ValueError, DataReelApiError, psycopg.Error) as error:
            # Never return provider errors, commands, project text or paths to users.
            success = False
            code = str(error) if isinstance(error, RenderAttemptFailure) else (
                type(error).__name__
            )
            print(
                f"Render attempt failed: {job_id}; stage={stage}; code={code}"
                + (f"; child_exit={child_exit}" if child_exit is not None else "")
                + (f"; input_issues={input_issues}" if input_issues else ""),
                flush=True,
            )
        finally:
            try:
                self.queue.call(
                    "finish_render",
                    job_id,
                    self.worker_id,
                    fence,
                    artifact,
                    success,
                    time.monotonic() - started,
                )
            finally:
                done.set()
                thread.join(timeout=15)
            operational_event(
                "render_attempt_finished", job_id=job_id, success=success,
                stage=stage, duration_seconds=round(time.monotonic() - started, 3),
            )

    def prepare_design_images(self, job, directory, fence):
        from datareel.design_images import (
            MAX_DESIGN_IMAGE_BYTES,
            design_asset_refs,
            verify_design_image,
        )
        from datareel.project import DesignProfile

        design = DesignProfile.model_validate(job["spec"]["design_profile"])
        chart_type = (job["spec"].get("chart_spec") or {}).get("chart_type")
        fetched = set()
        for ref in design_asset_refs(design, chart_type):
            if ref.asset_id in fetched:
                continue
            image = self.queue.call(
                "render_design_image", job["job_id"], self.worker_id, fence,
                ref.asset_id,
            )
            if (not image or not 0 < image["size"] <= MAX_DESIGN_IMAGE_BYTES
                or image["sha256"] != ref.sha256):
                raise RenderAttemptFailure("saved_image_unavailable")
            data = b"".join(self.objects.read(image["key"], image["size"]))
            if len(data) != image["size"]:
                raise RenderAttemptFailure("saved_image_incomplete")
            path = directory / f"image-{ref.asset_id}.png"
            try:
                verified = verify_design_image(ref, data)
            except ValueError:
                raise RenderAttemptFailure("saved_image_invalid") from None
            path.write_bytes(verified)
            fetched.add(ref.asset_id)

    def publish(self, job, path, fence, lost):
        size = path.stat().st_size
        if lost.is_set():
            raise RenderAttemptFailure("lease_lost")
        if size == 0:
            raise RenderAttemptFailure("empty_artifact")
        if size > self.max_output:
            raise RenderAttemptFailure("output_size_limit")
        with path.open("rb") as file:
            header = file.read(32)
        kind = job["export_format"]
        if not (
            (kind == "png" and header.startswith(b"\x89PNG\r\n\x1a\n"))
            or (kind == "html" and b"<!doctype html" in header.lower())
            or (kind == "mp4" and header[4:8] == b"ftyp")
        ):
            raise RenderAttemptFailure("invalid_artifact_format")
        with path.open("rb") as file:
            digest = hashlib.file_digest(file, "sha256").hexdigest()
        artifact = f"art_{uuid4().hex}"
        key = self.queue.call(
            "stage_render", job["job_id"], self.worker_id, fence, artifact, size, digest
        )
        if key is None:
            raise RenderAttemptFailure("lease_lost")
        self.objects.put(key, path)
        sha = hashlib.sha256()
        count = 0
        for chunk in self.objects.read(key, size):
            sha.update(chunk)
            count += len(chunk)
        if lost.is_set():
            raise RenderAttemptFailure("lease_lost")
        if count != size or sha.hexdigest() != digest:
            raise RenderAttemptFailure("stored_artifact_verification")
        self._artifact = artifact


def worker_database_url() -> str:
    """Validate shared-pooler routing without exposing connection details."""
    url = os.environ.get("PLOTIZE_WORKER_DATABASE_URL", "")
    if not url.strip():
        raise SystemExit("Set PLOTIZE_WORKER_DATABASE_URL to the worker database URL.")
    fields = conninfo_to_dict(url)
    hosts = fields.get("host", "").lower().split(",")
    if any(host.endswith(".pooler.supabase.com") for host in hosts) and (
        "." not in fields.get("user", "")
    ):
        raise SystemExit(
            "Worker database configuration: the Supabase shared pooler requires "
            "the username plotize_worker.<project-ref>. Update "
            "PLOTIZE_WORKER_DATABASE_URL using the Dashboard's pooler host."
        )
    return url


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lane", choices=("preview", "export", "all"), default="all")
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--check-sandbox", action="store_true")
    parser.add_argument(
        "--cleanup",
        action="store_true",
        help="Delete at most 25 known orphan render objects",
    )
    args = parser.parse_args()
    if args.env_file:
        from dotenv import load_dotenv

        load_dotenv(args.env_file, override=False)
    if args.check_sandbox:
        verify_sandbox()
        operational_event("renderer_isolation_ready")
        return
    isolate = os.environ.get("PLOTIZE_API_ENVIRONMENT") in {"staging", "production"}
    if isolate:
        verify_sandbox()
        if args.lane == "all" and not args.cleanup:
            parser.error("Use a dedicated preview or export lane")
    shutdown = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: shutdown.set())
    signal.signal(signal.SIGINT, lambda *_: shutdown.set())
    queue = WorkerQueue(worker_database_url())
    objects = SupabaseObjects(
        os.environ["PLOTIZE_STORAGE_URL"], os.environ["PLOTIZE_STORAGE_SERVICE_KEY"]
    )
    worker = HostedWorker(
        queue,
        objects,
        timeout=int(os.environ.get("PLOTIZE_RENDER_TIMEOUT_SECONDS", "900")),
        max_output=int(
            os.environ.get("PLOTIZE_RENDER_MAX_OUTPUT_BYTES", str(20 * 1024 * 1024))
        ),
        max_scratch=int(
            os.environ.get("PLOTIZE_RENDER_MAX_SCRATCH_BYTES", "536870912")
        ),
        isolate=isolate,
        shutdown=shutdown,
    )
    try:
        if args.cleanup:
            queue.call("reconcile_usage", 25)
            for key in queue.cleanup_keys():
                objects.delete(key)
                queue.call("render_cleanup_ack", key)
            return
        print(
            f"Render worker ready: lane={args.lane}, version={renderer_version()}",
            flush=True,
        )
        heartbeat = 0.0
        while not shutdown.is_set():
            try:
                busy = worker.run_next(args.lane)
                if time.monotonic() >= heartbeat:
                    operational_event("worker_heartbeat", lane=args.lane)
                    heartbeat = time.monotonic() + 60
                if not busy:
                    shutdown.wait(1)
            except psycopg.Error:
                print("Worker queue unavailable; retrying.", flush=True)
                shutdown.wait(5)
    finally:
        objects.close()


if __name__ == "__main__":
    try:
        main()
    except (KeyError, ValueError, OSError, psycopg.Error, DataReelApiError):
        print(
            "Worker startup or storage operation failed. Check server-only "
            "worker configuration, database role and private storage access.",
            file=sys.stderr,
        )
        sys.exit(1)
