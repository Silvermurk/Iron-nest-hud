"""Command line entry point."""

from __future__ import annotations

import argparse
import logging
import os
import re
import sys
from pathlib import Path

from . import __version__, ballistics, ocr, parsing, pipeline
from .config import Config, Region, config_path

log = logging.getLogger("iron_nest_hud")


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=getattr(logging, str(args.log_level).upper(), logging.INFO),
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    config = _load_config(args)

    command = args.command or "hud"
    handler = {
        "hud": _cmd_hud,
        "calc": _cmd_calc,
        "parse": _cmd_parse,
        "image": _cmd_image,
        "region": _cmd_region,
        "config": _cmd_config,
        "doctor": _cmd_doctor,
    }[command]
    return handler(args, config)


# ----------------------------------------------------------------------
def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="iron-nest-hud",
        description="Ballistic HUD overlay for Iron Nest.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--config", type=Path, help="path to config.json")
    parser.add_argument("--log-level", default="INFO", help="DEBUG, INFO, WARNING...")
    parser.add_argument(
        "--backend",
        choices=("auto", *ocr.AUTO_ORDER),
        help="override the OCR backend for this run",
    )
    parser.add_argument(
        "--region",
        help="capture region as left,top,width,height (overrides the config)",
    )

    sub = parser.add_subparsers(dest="command")

    sub.add_parser("hud", help="run the overlay (default)")

    calc = sub.add_parser("calc", help="solve for a distance without OCR")
    calc.add_argument("distance", help="e.g. 11.56km, 11560m or 11560")

    parse_cmd = sub.add_parser("parse", help="parse a reading out of raw text")
    parse_cmd.add_argument("text", nargs="+", help='e.g. "91.2 / 11.56km"')

    image = sub.add_parser("image", help="run the OCR pipeline on a saved screenshot")
    image.add_argument("path", type=Path)

    sub.add_parser("region", help="pick the capture region and save it")
    sub.add_parser("config", help="show the effective configuration")
    sub.add_parser("doctor", help="check that capture and OCR dependencies work")

    return parser


def _load_config(args: argparse.Namespace) -> Config:
    config = Config.load(args.config)
    if args.backend:
        config.ocr_backend = args.backend
    if args.region:
        config.region = _parse_region(args.region)
    return config


def _parse_region(text: str) -> Region:
    parts = [p for p in re.split(r"[,\sx]+", text.strip()) if p]
    if len(parts) != 4:
        raise SystemExit("--region expects left,top,width,height")
    try:
        left, top, width, height = (int(p) for p in parts)
    except ValueError:
        raise SystemExit("--region values must be integers") from None
    region = Region(left=left, top=top, width=width, height=height)
    if not region.is_valid():
        raise SystemExit("--region is too small")
    return region


def _parse_distance(text: str) -> float:
    """Accept ``11.56km``, ``11560m`` or a bare number (metres)."""
    cleaned = text.strip().lower().replace(" ", "").replace(",", ".")
    match = re.fullmatch(r"(\d+(?:\.\d+)?)(km|m)?", cleaned)
    if not match:
        raise SystemExit(f"could not read a distance from {text!r}")
    value = float(match.group(1))
    return value * 1000.0 if match.group(2) == "km" else value


# ----------------------------------------------------------------------
def _cmd_hud(_args: argparse.Namespace, config: Config) -> int:
    from . import app

    if os.name != "nt":
        log.warning(
            "this HUD targets Windows 10; hotkeys and click-through are no-ops here"
        )
    return app.run(config)


def _cmd_calc(args: argparse.Namespace, config: Config) -> int:
    distance_m = _parse_distance(args.distance)
    best, options = pipeline.solve(distance_m, config)
    print(f"distance : {distance_m:.0f} m ({distance_m / 1000:.2f} km)")
    print(f"formula  : d * {config.magic} / p, target {config.target_elevation:g} deg")
    print()
    for option in options:
        marker = "<<" if option.charges == best.charges else "  "
        print(f"  p{option.charges}  {option.elevation:8.2f} deg   d{option.delta:6.2f} {marker}")
    print()
    print(f"ELEVATION {best.elevation:.2f} deg  with  {best.charges} charge(s)")
    if not best.comfortable:
        print("warning: no charge lands near the target elevation")
    return 0


def _cmd_parse(args: argparse.Namespace, config: Config) -> int:
    text = " ".join(args.text)
    reading = parsing.parse(text)
    if reading is None:
        print("no azimuth/distance pair found", file=sys.stderr)
        return 1
    _print_reading(reading, config)
    return 0


def _cmd_image(args: argparse.Namespace, config: Config) -> int:
    try:
        from PIL import Image
    except ImportError:
        print("Pillow is required: pip install pillow", file=sys.stderr)
        return 2

    if not args.path.exists():
        print(f"no such file: {args.path}", file=sys.stderr)
        return 2

    result = pipeline.run_on_image(Image.open(args.path), config)
    if result.text:
        print("--- OCR text ---")
        print(result.text.strip())
        print("----------------")
    if not result.ok or result.reading is None:
        print(f"failed: {result.error}", file=sys.stderr)
        return 1
    print(f"backend  : {result.backend} ({result.elapsed:.2f}s)")
    _print_reading(result.reading, config)
    return 0


def _cmd_region(_args: argparse.Namespace, config: Config) -> int:
    from .region_picker import pick_region

    region = pick_region()
    if region is None:
        print("cancelled; region unchanged")
        return 1
    config.region = region
    path = config.save()
    print(f"region {region.width}x{region.height} at ({region.left},{region.top})")
    print(f"saved to {path}")
    return 0


def _cmd_config(_args: argparse.Namespace, config: Config) -> int:
    import json

    print(f"# {config_path()}")
    print(json.dumps(config.to_dict(), indent=2, ensure_ascii=False))
    return 0


def _cmd_doctor(_args: argparse.Namespace, config: Config) -> int:
    from . import capture
    from .hotkeys import HotkeyListener

    ok = True
    print(f"iron-nest-hud {__version__} on {sys.platform}, python {sys.version.split()[0]}")

    print("\n[capture]")
    try:
        image = capture.grab(config.region)
        print(f"  ok: grabbed {image.width}x{image.height}")
    except Exception as exc:
        ok = False
        print(f"  FAIL: {exc}")

    print("\n[ocr]")
    backends = ocr.available_backends(config.tesseract_cmd)
    for name in ocr.AUTO_ORDER:
        mark = "ok  " if name in backends else "--  "
        print(f"  {mark}{name}")
    if not backends:
        ok = False
        print("  FAIL: install one of them, e.g. pip install iron-nest-hud[winrt]")

    print("\n[hotkeys]")
    if HotkeyListener.supported():
        print(f"  ok: scan={config.hotkey} region={config.region_hotkey} quit={config.quit_hotkey}")
    else:
        print("  --  Windows only")

    print("\n[ballistics]")
    best = ballistics.best_solution(
        11560.0,
        magic=config.magic,
        target=config.target_elevation,
        min_charges=config.min_charges,
        max_charges=config.max_charges,
    )
    print(f"  11.56 km -> {best.elevation:.2f} deg with {best.charges} charges")

    return 0 if ok else 1


def _print_reading(reading: parsing.Reading, config: Config) -> None:
    best, options = pipeline.solve(reading.distance_m, config)
    print(f"azimuth  : {reading.azimuth:.1f} deg")
    print(f"distance : {reading.distance_km:.2f} km ({reading.distance_m:.0f} m)")
    print(f"elevation: {best.elevation:.2f} deg")
    print(f"charges  : {best.charges}")
    print("options  : " + "  ".join(f"p{o.charges}={o.elevation:.1f}" for o in options))


if __name__ == "__main__":
    raise SystemExit(main())
