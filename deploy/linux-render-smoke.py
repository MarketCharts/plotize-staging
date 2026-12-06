"""Verify Linux rendering with public fixtures and no network or credentials."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

from datareel.api.hosted_worker import isolated_child_environment
from datareel.project_workflow import set_project_design
from datareel.public_templates import build_template_project


def main():
    assert sys.platform == "linux" and os.getuid() != 0
    with tempfile.TemporaryDirectory(prefix="plotize-smoke-") as scratch:
        directory = Path(scratch)
        env = isolated_child_environment(directory)
        env["PLOTIZE_HOSTED_WATERMARK"] = "1"
        for sample in ("wind", "ev-race", "budget", "city"):
            project = set_project_design(
                build_template_project(sample, project_id=f"project_{sample}"),
                aspect_ratio="9:16",
                video_short_edge=480,
                fps=24,
                video_duration_seconds=4,
            )
            source = directory / "project.json"
            source.write_text(project.model_dump_json(by_alias=True), encoding="utf-8")
            for kind in ("png", "html", "mp4"):
                artifact = directory / f"{sample}.{kind}"
                subprocess.run(
                    [sys.executable, "-m", "datareel.api.render_child",
                     str(source), str(artifact), kind],
                    env=env, timeout=180, check=True,
                )
                if kind == "png":
                    with Image.open(artifact) as png:
                        assert png.size == (480, 854)
                        bounds = png.convert("RGB").getextrema()
                        assert any(lo != hi for lo, hi in bounds)
                elif kind == "html":
                    assert "<svg" in artifact.read_text(encoding="utf-8").lower()
                else:
                    inspection = subprocess.check_output(
                        ["ffprobe", "-v", "error", "-select_streams", "v:0",
                         "-show_entries",
                         "stream=codec_name,width,height,nb_frames,avg_frame_rate",
                         "-of", "json", str(artifact)],
                        text=True, timeout=15,
                    )
                    stream = json.loads(inspection)["streams"][0]
                    expected = {
                        "codec_name": "h264",
                        "width": 480,
                        "height": 854,
                        "nb_frames": "96",
                        "avg_frame_rate": "24/1",
                    }
                    observed = {key: stream.get(key) for key in expected}
                    assert observed == expected, f"{sample}: {observed} != {expected}"
                size = artifact.stat().st_size
                print(f"{sample}: {kind} verified ({size} bytes)", flush=True)


if __name__ == "__main__":
    main()
