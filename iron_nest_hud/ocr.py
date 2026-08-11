"""OCR backends.

Three engines are supported, in the order ``auto`` tries them:

``tesseract``
    Fastest and most accurate for HUD-style text, but needs the Tesseract
    binary installed separately (``winget install UB-Mangal.TesseractOCR``
    or the UB Mannheim installer) plus ``pytesseract``.
``winrt``
    The OCR engine built into Windows 10.  Nothing to install beyond
    ``pip install winsdk``; noticeably better than nothing.
``rapidocr``
    Pure ``pip`` ONNX models (``rapidocr-onnxruntime``).  Heaviest download
    and the slowest of the three, but works without any system component.

Every backend takes a ``PIL.Image`` and returns raw text; interpreting that
text is :mod:`iron_nest_hud.parsing`'s job.
"""

from __future__ import annotations

import logging
from typing import Any, Protocol

log = logging.getLogger(__name__)

#: Order in which ``auto`` tries the backends.
AUTO_ORDER = ("tesseract", "winrt", "rapidocr")


class OcrError(RuntimeError):
    """Raised when no OCR backend could produce text."""


class OcrBackend(Protocol):
    """Minimal interface every engine implements."""

    name: str

    def available(self) -> bool:
        """Whether the backend's dependencies are importable."""

    def run(self, image: Any) -> str:
        """Return the text recognised in ``image``."""


class TesseractBackend:
    name = "tesseract"

    def __init__(self, cmd: str | None = None, psm: int = 6) -> None:
        self.cmd = cmd
        self.psm = psm

    def available(self) -> bool:
        try:
            import pytesseract  # type: ignore[import-not-found]
        except ImportError:
            return False
        if self.cmd:
            pytesseract.pytesseract.tesseract_cmd = self.cmd
        try:
            pytesseract.get_tesseract_version()
        except Exception as exc:  # pragma: no cover - depends on the host
            log.debug("tesseract binary not usable: %s", exc)
            return False
        return True

    def run(self, image: Any) -> str:
        import pytesseract  # type: ignore[import-not-found]

        if self.cmd:
            pytesseract.pytesseract.tesseract_cmd = self.cmd
        return pytesseract.image_to_string(image, config=f"--psm {self.psm}")


class WinRtBackend:
    """Windows 10's built-in OCR, reached through the ``winsdk`` bindings."""

    name = "winrt"

    def available(self) -> bool:
        try:
            import winsdk.windows.media.ocr  # type: ignore[import-not-found]  # noqa: F401
        except ImportError:
            return False
        return True

    def run(self, image: Any) -> str:
        import asyncio

        return asyncio.run(self._run_async(image))

    async def _run_async(self, image: Any) -> str:  # pragma: no cover - Windows
        import io

        from winsdk.windows.graphics.imaging import BitmapDecoder  # type: ignore[import-not-found]
        from winsdk.windows.media.ocr import OcrEngine  # type: ignore[import-not-found]
        from winsdk.windows.storage.streams import (  # type: ignore[import-not-found]
            DataWriter,
            InMemoryRandomAccessStream,
        )

        engine = OcrEngine.try_create_from_user_profile_languages()
        if engine is None:
            raise OcrError("no Windows OCR language pack is installed")

        buffer = io.BytesIO()
        image.convert("RGB").save(buffer, format="PNG")

        stream = InMemoryRandomAccessStream()
        writer = DataWriter(stream.get_output_stream_at(0))
        writer.write_bytes(buffer.getvalue())
        await writer.store_async()
        await writer.flush_async()
        writer.detach_stream()
        stream.seek(0)

        decoder = await BitmapDecoder.create_async(stream)
        bitmap = await decoder.get_software_bitmap_async()
        result = await engine.recognize_async(bitmap)
        return result.text or ""


class RapidOcrBackend:
    name = "rapidocr"

    def __init__(self) -> None:
        self._engine: Any = None

    def available(self) -> bool:
        try:
            import numpy  # type: ignore[import-not-found]  # noqa: F401
            import rapidocr_onnxruntime  # type: ignore[import-not-found]  # noqa: F401
        except ImportError:
            return False
        return True

    def run(self, image: Any) -> str:
        import numpy as np  # type: ignore[import-not-found]
        from rapidocr_onnxruntime import RapidOCR  # type: ignore[import-not-found]

        if self._engine is None:
            self._engine = RapidOCR()
        result, _elapsed = self._engine(np.array(image.convert("RGB")))
        if not result:
            return ""
        # Each entry is (box, text, confidence).
        return "\n".join(str(line[1]) for line in result)


_BACKENDS: dict[str, Any] = {}


def get_backend(name: str, tesseract_cmd: str | None = None) -> OcrBackend:
    """Return (and cache) the backend called ``name``."""
    key = f"{name}:{tesseract_cmd or ''}"
    backend = _BACKENDS.get(key)
    if backend is None:
        if name == "tesseract":
            backend = TesseractBackend(cmd=tesseract_cmd)
        elif name == "winrt":
            backend = WinRtBackend()
        elif name == "rapidocr":
            backend = RapidOcrBackend()
        else:
            raise OcrError(f"unknown OCR backend {name!r}")
        _BACKENDS[key] = backend
    return backend


def available_backends(tesseract_cmd: str | None = None) -> list[str]:
    """Return the names of the backends that are usable right now."""
    return [
        name
        for name in AUTO_ORDER
        if get_backend(name, tesseract_cmd).available()
    ]


def recognise(
    image: Any,
    backend: str = "auto",
    tesseract_cmd: str | None = None,
) -> tuple[str, str]:
    """Run OCR on ``image`` and return ``(text, backend_name)``.

    In ``auto`` mode the engines are tried in :data:`AUTO_ORDER` and the
    first one that returns non-empty text wins; a backend that blows up is
    logged and skipped rather than taking the whole capture down with it.
    """
    names = list(AUTO_ORDER) if backend == "auto" else [backend]
    errors: list[str] = []

    for name in names:
        engine = get_backend(name, tesseract_cmd)
        if not engine.available():
            errors.append(f"{name}: not installed")
            continue
        try:
            text = engine.run(image)
        except Exception as exc:
            log.warning("OCR backend %s failed: %s", name, exc)
            errors.append(f"{name}: {exc}")
            continue
        if text and text.strip():
            return text, name
        errors.append(f"{name}: no text")

    raise OcrError("; ".join(errors) if errors else "no OCR backend available")
