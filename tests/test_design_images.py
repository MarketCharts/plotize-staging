import base64
import hashlib
import re
from io import BytesIO

import pytest
from PIL import Image
from test_project_highlights import _project

from datareel.design_images import (
    DesignImageTooLarge,
    design_image_scope,
    normalize_design_image,
)
from datareel.project import BackgroundImage, DesignImageRef, SeriesIcon
from datareel.project_exports import (
    project_video_input,
    render_project_html,
    render_project_png,
)
from datareel.project_workflow import (
    select_project_series,
    set_project_chart,
    set_project_design,
)


def image_bytes(kind="PNG"):
    buffer = BytesIO()
    Image.new("RGB", (32, 16), (40, 90, 130)).save(buffer, format=kind)
    return buffer.getvalue()


@pytest.mark.parametrize("kind", ["PNG", "JPEG", "WEBP", "GIF"])
def test_design_upload_type_detection(kind):
    with Image.open(BytesIO(normalize_design_image(image_bytes(kind)))) as image:
        assert image.format == "PNG"
        assert image.mode == "RGBA"


def test_reject_nonimage_and_oversized_decoded_image():
    with pytest.raises(ValueError):
        normalize_design_image(b"<svg></svg>")
    buffer = BytesIO()
    Image.new("L", (5000, 5000)).save(buffer, format="PNG")
    with pytest.raises(DesignImageTooLarge, match="too large"):
        normalize_design_image(buffer.getvalue())


def test_large_palette_png_is_resized_without_losing_transparency():
    source = Image.new("P", (3840, 3840), 0)
    source.putpalette([0, 0, 0, 211, 117, 86])
    source.paste(1, (640, 640, 3200, 3200))
    buffer = BytesIO()
    source.save(buffer, format="PNG", transparency=0)
    with Image.open(BytesIO(normalize_design_image(buffer.getvalue()))) as result:
        assert result.size == (1024, 1024)
        assert result.getpixel((0, 0))[3] == 0
        assert result.getpixel((512, 512)) == (211, 117, 86, 255)


def test_animated_upload_uses_only_its_first_frame():
    first = Image.new("RGB", (24, 32), "red")
    buffer = BytesIO()
    first.save(
        buffer, format="GIF", save_all=True,
        append_images=[Image.new("RGB", first.size, "blue")],
        duration=100,
    )
    with Image.open(BytesIO(normalize_design_image(buffer.getvalue()))) as result:
        assert result.getpixel((0, 0)) == (255, 0, 0, 255)
        assert result.n_frames == 1


def test_large_jpeg_keeps_camera_orientation_after_downscaling():
    source = Image.new("RGB", (2304, 1536), "red")
    exif = source.getexif()
    exif[274] = 6
    buffer = BytesIO()
    source.save(buffer, format="JPEG", exif=exif)
    with Image.open(BytesIO(normalize_design_image(buffer.getvalue()))) as result:
        assert result.size == (683, 1024)
        assert not result.getexif()


def test_shared_background_and_transparency(tmp_path):
    data = normalize_design_image(image_bytes())
    ref = DesignImageRef(asset_id="a" * 32, sha256=hashlib.sha256(data).hexdigest())
    project = set_project_design(
        _project(), video_short_edge=720,
        background_image=BackgroundImage(asset=ref, fit="contain", opacity=0.5),
    )
    with pytest.raises(ValueError, match="saved background"):
        project_video_input(project)
    with design_image_scope(data + b"corruption"):
        with pytest.raises(ValueError, match="verified"):
            project_video_input(project)
    with design_image_scope(data):
        video = project_video_input(project)
        background = video.visual_spec.background_image_png
        assert background
        render_project_html(project, tmp_path / "chart.html")
        render_project_png(project, tmp_path / "chart.png")
        document = (tmp_path / "chart.html").read_text(encoding="utf-8")
        assert "data:image/png;base64," + background in document
        with Image.open(BytesIO(base64.b64decode(background))) as layer:
            assert layer.getpixel((0, 0))[3] == 0
            assert layer.getpixel((0, 640)) == (40, 90, 130, 128)
        with Image.open(tmp_path / "chart.png") as composed:
            assert composed.getpixel((0, 640))[:3] == pytest.approx(
                (147, 172, 192), abs=1,
            )
    transparent = set_project_design(project, transparent_background=True)
    assert project_video_input(transparent).visual_spec.background_image_png is None


def test_line_icons_follow_their_endpoints_and_match_label_colors(tmp_path):
    project = _project()
    first, target = (item.source for item in project.selected_series[:2])
    data = normalize_design_image(image_bytes())
    ref = DesignImageRef(asset_id="b" * 32, sha256=hashlib.sha256(data).hexdigest())
    icon = SeriesIcon(asset=ref, size=38, gap=7, shape="circle")
    changed = set_project_design(
        project,
        series_icons={first: icon.model_copy(update={"size": 72}), target: icon},
        series_labels={target: "Renamed series with two lines"},
    )
    with design_image_scope({ref.asset_id: data}):
        props = project_video_input(changed)
        visual = props.visual_spec
        assert set(visual.series_icons_png) == {first, target}
        render_project_html(changed, tmp_path / "icon.html")
        document = (tmp_path / "icon.html").read_text(encoding="utf-8")
        render_project_png(changed, tmp_path / "icon.png")
        with Image.open(tmp_path / "icon.png") as image:
            for identifier, diameter in ((first, 72), (target, 38)):
                label = next(
                    item for item in visual.labels
                    if item.id == f"endpoint-{identifier}"
                )
                plan = next(p for p in visual.line_labels if p.id == identifier)
                assert plan.icon_size == diameter and plan.icon_gap == 7
                assert (label.x - label.anchor_x) * props.width == pytest.approx(
                    diameter / 2 + 7,
                )
                bitmap = visual.series_icons_png[identifier]
                outline = tuple(bytes.fromhex(label.color.removeprefix("#")))
                with Image.open(BytesIO(base64.b64decode(bitmap))) as layer:
                    assert layer.size == (2 * diameter, 2 * diameter)
                    assert layer.getpixel((0, 0))[3] == 0
                    assert layer.getpixel((diameter, 0))[:3] == outline
                match = re.search(
                    r'class="series-endpoint-icon" x="([^"]+)" y="([^"]+)" '
                    r'width="([^"]+)" height="([^"]+)" href="data:image/png;base64,'
                    + re.escape(bitmap) + '"',
                    document,
                )
                assert match is not None
                x, y, w, h = (float(value) for value in match.groups())
                assert x + w / 2 == pytest.approx(label.anchor_x * 960, abs=.01)
                assert y + h / 2 == pytest.approx(
                    label.anchor_y * props.height * 960 / props.width, abs=.01,
                )
                center = (
                    round(label.anchor_x * props.width),
                    round(label.anchor_y * props.height),
                )
                assert image.getpixel(center)[:3] == (40, 90, 130)

    hidden = set_project_design(changed, series_icons={target: icon.model_copy(
        update={"visible": False},
    )})
    with design_image_scope({ref.asset_id: data}):
        assert set(project_video_input(hidden).visual_spec.series_icons_png) == {first}


def test_line_icon_widens_narrow_canvas_label_lane_before_wrapping():
    project = _project()
    target = project.selected_series[0].source
    asset = DesignImageRef(asset_id="b" * 32, sha256="b" * 64)
    decorated = set_project_design(
        project, video_short_edge=720, series_icons={target: SeriesIcon(
            asset=asset, size=40,
        )},
    )
    from datareel.visual_spec import resolve_chart_visual

    visual = resolve_chart_visual(decorated, include_background_image=False)
    plan = next(item for item in visual.line_labels if item.id == target)
    assert plan.name_lines == ["OpenAI"]
    assert plan.icon_size == 40


def test_transparent_endpoint_circle_hides_line_without_painting_background(tmp_path):
    project = _project()
    target = project.selected_series[0].source
    project = set_project_design(
        set_project_chart(select_project_series(project, [target]), "line"),
        transparent_background=True,
    )
    source = Image.new("RGBA", (32, 32))
    source.putpixel((16, 3), (255, 100, 0, 255))
    buffer = BytesIO()
    source.save(buffer, format="PNG")
    data = normalize_design_image(buffer.getvalue())
    ref = DesignImageRef(asset_id="b" * 32, sha256=hashlib.sha256(data).hexdigest())
    project = set_project_design(project, series_icons={target: SeriesIcon(asset=ref)})
    with design_image_scope({ref.asset_id: data}):
        props = project_video_input(project)
        label = props.visual_spec.labels[0]
        render_project_png(project, tmp_path / "masked.png")
        render_project_html(project, tmp_path / "masked.html")

    x = round(label.anchor_x * props.width)
    y = round(label.anchor_y * props.height)
    with Image.open(tmp_path / "masked.png") as image:
        # The line around the tip remains visible up to the circle, but the
        # empty part of the icon shows the transparent canvas, not a stroke.
        inside = image.crop((x - 9, y - 3, x - 4, y + 4))
        assert inside.getchannel("A").getbbox() is None
        outside = image.crop((x - 28, y - 8, x - 17, y + 9))
        assert outside.getchannel("A").getbbox() is not None
    document = (tmp_path / "masked.html").read_text(encoding="utf-8")
    assert '<mask id="endpoint-mask-0"' in document
    assert 'mask="url(#endpoint-mask-0)"' in document
