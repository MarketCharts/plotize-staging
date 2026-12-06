"""Credential-free, fixed renderer subprocess used only by hosted workers."""

import os
import re
import sys
from enum import IntEnum
from pathlib import Path


class RenderChildExit(IntEnum):
    INVALID_SNAPSHOT = 20
    UNSUPPORTED_RENDER_SETTINGS = 21
    DESIGN_IMAGE_READ_FAILED = 22
    RENDERER_UNAVAILABLE = 23
    REMOTION_FAILED = 24
    RENDER_INPUT_INVALID = 25
    RENDER_IO_FAILED = 26
    RENDER_INPUT_REJECTED = 31
    RENDER_OUTPUT_SETUP_FAILED = 32
    RENDERER_DEPENDENCIES_MISSING = 33
    REMOTION_RENDER_FAILED = 34
    FRAME_CHECK_FAILED = 35
    BLANK_FRAMES_DETECTED = 36
    BROWSER_LAUNCH_FAILED = 37
    ENCODER_START_FAILED = 38
    RENDERER_PROCESS_TIMEOUT = 39


def safe_input_diagnostic(stderr: str) -> str | None:
    """Extract only the renderer's bounded schema-field diagnostic marker."""
    field = r"[a-z_]{1,40}(?:\.[a-z_]{1,40}){0,7}:[a-z_]{1,32}"
    match = re.search(
        rf"^PLOTIZE_INPUT_ISSUES=({field}(?:,{field}){{0,3}})\r?$",
        stderr[-8192:],
        re.MULTILINE | re.ASCII,
    )
    return match.group(1) if match else None


def main():
    limit = os.getenv("PLOTIZE_RENDER_FILE_LIMIT_BYTES")
    if sys.platform == "linux" and limit:
        import resource

        resource.setrlimit(resource.RLIMIT_FSIZE, (int(limit), int(limit)))
    from datareel.design_images import (
        MAX_DESIGN_IMAGE_BYTES,
        design_asset_refs,
        design_image_scope,
    )
    from datareel.project import load_project
    from datareel.project_exports import ProjectExportError, export_project

    source, output, kind = sys.argv[1:]
    if kind not in ("png", "html", "mp4"):
        raise SystemExit(2)
    try:
        project = load_project(Path(source))
    except (ValueError, OSError):
        raise SystemExit(RenderChildExit.INVALID_SNAPSHOT) from None
    settings = project.export_settings
    if (
        settings.width * settings.height > 8294400
        or max(settings.width, settings.height) > 4096
        or settings.fps > 60
        or project.design_profile.background_image_artifact_id
        or (kind == "mp4" and project.design_profile.transparent_background)
    ):
        raise SystemExit(RenderChildExit.UNSUPPORTED_RENDER_SETTINGS)
    data = {}
    design = project.design_profile
    chart_type = project.chart_spec.chart_type if project.chart_spec else None
    for ref in design_asset_refs(design, chart_type):
        if ref.asset_id not in data:
            path = Path(source).with_name(f"image-{ref.asset_id}.png")
            try:
                with path.open("rb") as file:
                    data[ref.asset_id] = file.read(MAX_DESIGN_IMAGE_BYTES + 1)
            except OSError:
                raise SystemExit(RenderChildExit.DESIGN_IMAGE_READ_FAILED) from None
    with design_image_scope(data):
        try:
            export_project(
                project,
                output_path=Path(output),
                export_format=kind,
                renderer_path=(
                    Path("/opt/datareel/apps/renderer")
                    if Path("/opt/datareel/apps/renderer").is_dir()
                    else Path(__file__).resolve().parents[3] / "apps" / "renderer"
                ),
            )
        except ProjectExportError as error:
            code = RenderChildExit.__members__.get(
                error.code.upper(), RenderChildExit.RENDER_INPUT_INVALID,
            )
            if code is RenderChildExit.RENDER_INPUT_REJECTED:
                if issues := safe_input_diagnostic(error.stderr):
                    print(f"PLOTIZE_INPUT_ISSUES={issues}", file=sys.stderr)
            raise SystemExit(code) from None
        except ValueError:
            raise SystemExit(RenderChildExit.RENDER_INPUT_INVALID) from None
        except OSError:
            raise SystemExit(RenderChildExit.RENDER_IO_FAILED) from None


if __name__ == "__main__":
    main()
