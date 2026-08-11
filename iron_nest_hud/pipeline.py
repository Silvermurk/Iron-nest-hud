"""The capture -> OCR -> parse -> solve pipeline."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import ballistics, capture, ocr, parsing
from .ballistics import Solution
from .config import Config
from .parsing import Reading

log = logging.getLogger(__name__)


@dataclass
class ShotResult:
    """Outcome of a single HUD update."""

    reading: Reading | None = None
    best: Solution | None = None
    options: list[Solution] = field(default_factory=list)
    backend: str = ""
    text: str = ""
    error: str = ""
    elapsed: float = 0.0

    @property
    def ok(self) -> bool:
        return self.reading is not None and self.best is not None


def solve(distance_m: float, config: Config) -> tuple[Solution, list[Solution]]:
    """Return ``(best, all_options)`` for ``distance_m`` under ``config``."""
    options = ballistics.all_solutions(
        distance_m,
        magic=config.magic,
        target=config.target_elevation,
        min_charges=config.min_charges,
        max_charges=config.max_charges,
    )
    best = ballistics.best_solution(
        distance_m,
        magic=config.magic,
        target=config.target_elevation,
        min_charges=config.min_charges,
        max_charges=config.max_charges,
    )
    return best, options


def run_on_image(image: Any, config: Config) -> ShotResult:
    """OCR ``image``, parse a reading out of it and solve for the charge.

    The image is tried upright first and inverted second: HUD text is light
    on dark, which most engines read worse than dark on light.
    """
    started = time.perf_counter()
    result = ShotResult()

    attempts: list[bool] = [False]
    if config.ocr_try_invert:
        attempts.append(True)

    last_error = ""
    for invert in attempts:
        prepared = capture.preprocess(image, scale=config.ocr_scale, invert=invert)
        try:
            text, backend = ocr.recognise(
                prepared,
                backend=config.ocr_backend,
                tesseract_cmd=config.tesseract_cmd,
            )
        except ocr.OcrError as exc:
            last_error = str(exc)
            continue

        reading = parsing.parse(text)
        log.debug("OCR (%s, invert=%s) text: %r", backend, invert, text)
        if reading is None:
            last_error = "pattern not found in OCR text"
            result.text = text
            result.backend = backend
            continue

        best, options = solve(reading.distance_m, config)
        result.reading = reading
        result.best = best
        result.options = options
        result.text = text
        result.backend = backend
        result.elapsed = time.perf_counter() - started
        return result

    result.error = last_error or "OCR produced nothing"
    result.elapsed = time.perf_counter() - started
    return result


def run_once(config: Config) -> ShotResult:
    """Grab the configured screen region and run the whole pipeline on it."""
    try:
        image = capture.grab(config.region)
    except capture.CaptureError as exc:
        return ShotResult(error=str(exc))

    if config.save_debug_captures:
        _save_debug(image)

    return run_on_image(image, config)


def _save_debug(image: Any) -> None:
    from .config import config_dir

    directory = config_dir() / "debug"
    try:
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"capture-{int(time.time())}.png"
        image.save(path)
        _prune_debug(directory)
        log.info("debug capture saved to %s", path)
    except OSError as exc:
        log.warning("could not save debug capture: %s", exc)


def _prune_debug(directory: Path, keep: int = 20) -> None:
    captures = sorted(directory.glob("capture-*.png"))
    for stale in captures[:-keep]:
        try:
            stale.unlink()
        except OSError:
            pass
