"""Bounded bitmap normalization and render-only image preparation."""

import base64
import hashlib
from contextlib import contextmanager
from contextvars import ContextVar
from io import BytesIO

from PIL import (
    Image,
    ImageChops,
    ImageDraw,
    ImageFilter,
    ImageOps,
    UnidentifiedImageError,
)

from datareel.project import BackgroundImage, DesignImageRef, DesignProfile, SeriesIcon

MAX_DESIGN_IMAGE_BYTES = 5 * 1024 * 1024
MAX_DESIGN_DECODE_PIXELS = 24_000_000
_DESIGN_IMAGE_FORMATS = ("PNG", "JPEG", "WEBP", "GIF")
_active_image: ContextVar[bytes | dict[str, bytes] | None] = ContextVar(
    "design_image", default=None
)


class DesignImageTooLarge(ValueError):
    """Signal that the browser can resize the source before retrying."""


def normalize_design_image(data: bytes) -> bytes:
    if not data or len(data) > MAX_DESIGN_IMAGE_BYTES:
        raise ValueError("Choose a PNG, JPEG, WebP or GIF image up to 5 MB.")
    try:
        with Image.open(BytesIO(data), formats=_DESIGN_IMAGE_FORMATS) as source:
            if (
                source.width * source.height > MAX_DESIGN_DECODE_PIXELS
                or max(source.size) > 8192
            ):
                raise DesignImageTooLarge(
                    "This image is too large to process directly. Try a smaller copy."
                )
            source.draft("RGB", (1024, 1024))
            # Rasterize the first frame only. Convert indexed transparency
            # before resampling, and orient the smaller bitmap afterwards.
            image = source if source.mode in {"RGB", "RGBA"} and (
                "transparency" not in source.info
            ) else source.convert("RGBA")
            image.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
            image = ImageOps.exif_transpose(image).convert("RGBA")
            image.info.clear()
            output = BytesIO()
            image.save(output, format="PNG")
            return output.getvalue()
    except Image.DecompressionBombError:
        raise DesignImageTooLarge(
            "This image is too large to process directly. Try a smaller copy."
        ) from None
    except (UnidentifiedImageError, OSError, SyntaxError):
        raise ValueError("Choose a valid PNG, JPEG, WebP or GIF image.") from None


def verify_design_image(asset: DesignImageRef, data: bytes) -> bytes:
    if (
        not data
        or len(data) > MAX_DESIGN_IMAGE_BYTES
        or hashlib.sha256(data).hexdigest() != asset.sha256
    ):
        raise ValueError("The saved image could not be verified.")
    return data


@contextmanager
def design_image_scope(data: bytes | dict[str, bytes] | None):
    token = _active_image.set(data)
    try:
        yield
    finally:
        _active_image.reset(token)


def design_asset_refs(design: DesignProfile, chart_type: str | None):
    if design.background_image and not design.transparent_background:
        yield design.background_image.asset
    if chart_type == "line":
        for style in design.series_styles.values():
            if style.icon and style.icon.visible:
                yield style.icon.asset


def _read_design_image(ref: DesignImageRef) -> bytes:
    data = _active_image.get()
    if isinstance(data, dict):
        data = data.get(ref.asset_id)
    if data is None:
        raise ValueError("This project needs its saved background or series image.")
    return verify_design_image(ref, data)


def resolve_series_icon(style: SeriesIcon, size: int, color: str) -> str:
    # Render at 2x for consistent antialiasing after scaling in any adapter.
    pixels = size * 2
    border = max(2, min(4, round(pixels * 0.05)))
    inset = border + 2
    inner = pixels - 2 * inset
    data = BytesIO(_read_design_image(style.asset))
    with Image.open(data, formats=("PNG",)) as source:
        if style.shape == "original":
            fit = int(inner / 2**0.5)
            face = ImageOps.contain(source, (fit, fit), Image.Resampling.LANCZOS)
        else:
            face = ImageOps.fit(
                source, (inner, inner), Image.Resampling.LANCZOS,
                centering=(style.position_x, style.position_y),
            )
    canvas = Image.new("RGBA", (pixels, pixels))
    left, top = (pixels - face.width) // 2, (pixels - face.height) // 2
    canvas.paste(face, (left, top))
    mask = Image.new("L", canvas.size)
    ImageDraw.Draw(mask).ellipse(
        (inset, inset, pixels - inset - 1, pixels - inset - 1), fill=255,
    )
    canvas.putalpha(ImageChops.multiply(canvas.getchannel("A"), mask))
    ImageDraw.Draw(canvas).ellipse(
        (0, 0, pixels - 1, pixels - 1), outline=color, width=border,
    )
    output = BytesIO()
    canvas.save(output, format="PNG")
    return base64.b64encode(output.getvalue()).decode("ascii")


def resolve_design_background(style: BackgroundImage, width: int, height: int) -> str:
    with Image.open(
        BytesIO(_read_design_image(style.asset)), formats=("PNG",)
    ) as source:
        x_ratio, y_ratio = width / source.width, height / source.height
        if style.fit != "stretch":
            ratio = (min if style.fit == "contain" else max)(x_ratio, y_ratio)
            x_ratio = y_ratio = ratio
        sx, sy = x_ratio * style.scale, y_ratio * style.scale
        x = (width - source.width * sx) * style.position_x
        y = (height - source.height * sy) * style.position_y
        layer = source.transform(
            (width, height),
            Image.Transform.AFFINE,
            (1 / sx, 0, -x / sx, 0, 1 / sy, -y / sy),
            resample=Image.Resampling.BICUBIC,
        )
    if style.blur:
        layer = layer.filter(ImageFilter.GaussianBlur(style.blur))
    if style.overlay_opacity:
        tint = Image.new(
            "RGBA", layer.size, "black" if style.overlay == "dark" else "white"
        )
        tint.putalpha(layer.getchannel("A"))
        layer = Image.blend(layer, tint, style.overlay_opacity)
    if style.opacity != 1:
        layer.putalpha(layer.getchannel("A").point(lambda a: round(a * style.opacity)))
    output = BytesIO()
    layer.save(output, format="PNG", compress_level=3)
    return base64.b64encode(output.getvalue()).decode("ascii")
