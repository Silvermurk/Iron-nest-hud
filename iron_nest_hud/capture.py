"""Screen capture and OCR pre-processing.

Both Pillow and ``mss`` are imported lazily so that the pure-logic parts of
the package (ballistics, parsing) stay importable anywhere, including on a
machine with no display.
"""

from __future__ import annotations

import logging
from typing import Any

from .config import Region

log = logging.getLogger(__name__)


class CaptureError(RuntimeError):
    """Raised when the screen could not be grabbed."""


def grab(region: Region | None = None) -> Any:
    """Return a ``PIL.Image`` of the screen, or of ``region`` when given."""
    try:
        return _grab_mss(region)
    except Exception as exc:
        log.debug("mss capture failed (%s); falling back to Pillow", exc)
        mss_error = exc

    try:
        return _grab_pillow(region)
    except Exception as exc:
        raise CaptureError(f"{exc} (mss also failed: {mss_error})") from exc


def _grab_mss(region: Region | None) -> Any:
    try:
        import mss  # type: ignore[import-not-found]
        from PIL import Image
    except ImportError as exc:
        raise CaptureError(f"screen capture needs mss and Pillow: {exc}") from exc

    with mss.mss() as sct:
        if region is not None:
            box = {
                "left": region.left,
                "top": region.top,
                "width": region.width,
                "height": region.height,
            }
        else:
            # monitors[0] is the union of every display.
            box = sct.monitors[0]
        shot = sct.grab(box)

    return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")


def _grab_pillow(region: Region | None) -> Any:  # pragma: no cover - platform
    try:
        from PIL import ImageGrab
    except ImportError as exc:
        raise CaptureError(f"screen capture needs Pillow: {exc}") from exc

    try:
        image = ImageGrab.grab(all_screens=True)
    except TypeError:
        # all_screens is Windows-only in older Pillow releases.
        image = ImageGrab.grab()
    if region is not None:
        image = image.crop(
            (
                region.left,
                region.top,
                region.left + region.width,
                region.top + region.height,
            )
        )
    return image.convert("RGB")


def preprocess(image: Any, scale: float = 2.0, invert: bool = False) -> Any:
    """Return a grayscale, upscaled, contrast-stretched copy of ``image``.

    Game HUD text is small and thin; upscaling before OCR is what makes the
    difference between a clean read and noise.  ``invert`` helps when the
    text is light on a dark background, which most engines handle worse.
    """
    from PIL import Image, ImageOps

    result = image.convert("L")
    if scale and scale != 1.0:
        width = max(1, int(result.width * scale))
        height = max(1, int(result.height * scale))
        result = result.resize((width, height), Image.LANCZOS)
    result = ImageOps.autocontrast(result, cutoff=1)
    if invert:
        result = ImageOps.invert(result)
    return result
