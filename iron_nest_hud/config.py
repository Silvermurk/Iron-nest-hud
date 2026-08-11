"""Persisted user configuration for the HUD."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from . import ballistics

log = logging.getLogger(__name__)

APP_NAME = "IronNestHUD"
CONFIG_FILENAME = "config.json"


def config_dir() -> Path:
    """Return the per-user directory holding config and debug captures."""
    if os.name == "nt":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / APP_NAME
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "iron-nest-hud"


def config_path() -> Path:
    return config_dir() / CONFIG_FILENAME


@dataclass
class Region:
    """A screen rectangle in virtual-desktop coordinates."""

    left: int
    top: int
    width: int
    height: int

    def to_dict(self) -> dict[str, int]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Region":
        return cls(
            left=int(data["left"]),
            top=int(data["top"]),
            width=int(data["width"]),
            height=int(data["height"]),
        )

    def is_valid(self) -> bool:
        return self.width > 4 and self.height > 4


@dataclass
class Config:
    """Everything the user can tweak, stored as JSON next to the app."""

    # --- hotkeys -----------------------------------------------------
    hotkey: str = "f8"
    region_hotkey: str = "ctrl+alt+r"
    quit_hotkey: str = "ctrl+alt+q"

    # --- capture -----------------------------------------------------
    region: Region | None = None
    hide_before_capture: bool = True
    hide_delay_ms: int = 90
    save_debug_captures: bool = False

    # --- OCR ---------------------------------------------------------
    ocr_backend: str = "auto"  # auto | tesseract | winrt | rapidocr
    tesseract_cmd: str | None = None
    ocr_scale: float = 2.0
    ocr_try_invert: bool = True

    # --- ballistics --------------------------------------------------
    magic: float = ballistics.MAGIC
    target_elevation: float = ballistics.TARGET_ELEVATION
    min_charges: int = ballistics.MIN_CHARGES
    max_charges: int = ballistics.MAX_CHARGES

    # --- appearance --------------------------------------------------
    opacity: float = 0.88
    click_through: bool = False
    margin_x: int = 24
    margin_y: int = 24
    position: list[int] | None = None
    font_family: str = "Consolas"
    font_size: int = 11
    show_options: bool = True

    # --- misc --------------------------------------------------------
    log_level: str = "INFO"

    _path: Path | None = field(default=None, repr=False, compare=False)

    # ------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        data = {k: v for k, v in asdict(self).items() if not k.startswith("_")}
        data["region"] = self.region.to_dict() if self.region else None
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Config":
        known = {f for f in cls.__dataclass_fields__ if not f.startswith("_")}
        kwargs: dict[str, Any] = {}
        for key, value in data.items():
            if key not in known:
                log.warning("ignoring unknown config key %r", key)
                continue
            kwargs[key] = value

        region = kwargs.get("region")
        if isinstance(region, dict):
            try:
                kwargs["region"] = Region.from_dict(region)
            except (KeyError, TypeError, ValueError):
                log.warning("ignoring malformed region %r", region)
                kwargs["region"] = None
        elif region is not None:
            kwargs["region"] = None

        config = cls(**kwargs)
        config.validate()
        return config

    @classmethod
    def load(cls, path: Path | None = None) -> "Config":
        """Load the config, falling back to defaults when it is missing."""
        path = path or config_path()
        if not path.exists():
            config = cls()
            config._path = path
            return config
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            log.warning("could not read %s (%s); using defaults", path, exc)
            config = cls()
            config._path = path
            return config
        config = cls.from_dict(data)
        config._path = path
        return config

    def save(self, path: Path | None = None) -> Path:
        """Write the config back to disk and return the path used."""
        path = path or self._path or config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(
            json.dumps(self.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        tmp.replace(path)
        self._path = path
        log.info("config saved to %s", path)
        return path

    # ------------------------------------------------------------------
    def validate(self) -> None:
        """Clamp obviously broken values instead of refusing to start."""
        self.opacity = min(1.0, max(0.15, float(self.opacity)))
        self.ocr_scale = min(6.0, max(1.0, float(self.ocr_scale)))
        self.hide_delay_ms = min(2000, max(0, int(self.hide_delay_ms)))
        self.font_size = min(48, max(6, int(self.font_size)))
        self.min_charges = max(1, int(self.min_charges))
        self.max_charges = max(self.min_charges, int(self.max_charges))
        if float(self.magic) <= 0:
            log.warning("magic must be positive; falling back to default")
            self.magic = ballistics.MAGIC
        if self.region is not None and not self.region.is_valid():
            log.warning("capture region is degenerate; using the full screen")
            self.region = None
        if self.position is not None:
            try:
                self.position = [int(self.position[0]), int(self.position[1])]
            except (TypeError, ValueError, IndexError):
                self.position = None
