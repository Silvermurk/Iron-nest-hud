"""Application wiring: hotkeys -> capture worker -> HUD."""

from __future__ import annotations

import logging
import queue
import threading
import tkinter as tk

from . import pipeline
from .config import Config
from .hotkeys import HotkeyError, HotkeyListener
from .overlay import ERROR, Hud
from .region_picker import pick_region

log = logging.getLogger(__name__)

POLL_INTERVAL_MS = 60


class Application:
    """Owns the Tk main loop and marshals work between threads.

    Hotkeys fire on a Win32 message-loop thread and OCR runs on a worker
    thread; both talk to the HUD exclusively through :attr:`_events`, since
    Tk widgets may only be touched from the thread that created them.
    """

    def __init__(self, config: Config) -> None:
        self.config = config
        self._events: queue.Queue[tuple[str, object]] = queue.Queue()
        self._busy = False
        self._root = tk.Tk()
        self._hud = Hud(
            self._root,
            config,
            on_capture=self.request_scan,
            on_pick_region=self.request_region,
            on_quit=self.request_quit,
        )
        self._listener = HotkeyListener()

    # ------------------------------------------------------------------
    # thread-safe entry points
    # ------------------------------------------------------------------
    def request_scan(self) -> None:
        self._events.put(("scan", None))

    def request_region(self) -> None:
        self._events.put(("region", None))

    def request_quit(self) -> None:
        self._events.put(("quit", None))

    # ------------------------------------------------------------------
    def run(self) -> int:
        self._start_hotkeys()
        self._root.after(POLL_INTERVAL_MS, self._poll)
        try:
            self._root.mainloop()
        finally:
            self._listener.stop()
        return 0

    def _start_hotkeys(self) -> None:
        if not HotkeyListener.supported():
            self._hud.set_status("hotkeys need Windows; use the * button", ERROR)
            log.warning("global hotkeys are unavailable on this platform")
            return

        bindings = (
            (self.config.hotkey, self.request_scan),
            (self.config.region_hotkey, self.request_region),
            (self.config.quit_hotkey, self.request_quit),
        )
        for spec, callback in bindings:
            if not spec:
                continue
            try:
                self._listener.register(spec, callback)
            except HotkeyError as exc:
                log.error("%s", exc)
                self._hud.set_status(str(exc)[:60], ERROR)

        try:
            self._listener.start()
        except HotkeyError as exc:
            log.error("%s", exc)
            self._hud.set_status(str(exc)[:60], ERROR)

    # ------------------------------------------------------------------
    def _poll(self) -> None:
        try:
            while True:
                kind, payload = self._events.get_nowait()
                self._handle(kind, payload)
        except queue.Empty:
            pass
        self._root.after(POLL_INTERVAL_MS, self._poll)

    def _handle(self, kind: str, payload: object) -> None:
        if kind == "scan":
            self._start_scan()
        elif kind == "result":
            self._finish_scan(payload)
        elif kind == "region":
            self._pick_region()
        elif kind == "quit":
            self._shutdown()
        else:  # pragma: no cover - defensive
            log.warning("unknown event %r", kind)

    # ------------------------------------------------------------------
    def _start_scan(self) -> None:
        if self._busy:
            log.debug("scan already in progress; ignoring request")
            return
        self._busy = True
        self._hud.set_busy()

        if self.config.hide_before_capture:
            self._hud.hide_for_capture()
            self._root.after(self.config.hide_delay_ms, self._spawn_worker)
        else:
            self._spawn_worker()

    def _spawn_worker(self) -> None:
        threading.Thread(target=self._work, name="ocr-worker", daemon=True).start()

    def _work(self) -> None:
        try:
            result = pipeline.run_once(self.config)
        except Exception as exc:  # pragma: no cover - defensive
            log.exception("scan failed")
            result = pipeline.ShotResult(error=f"{type(exc).__name__}: {exc}")
        self._events.put(("result", result))

    def _finish_scan(self, payload: object) -> None:
        self._busy = False
        if self.config.hide_before_capture:
            self._hud.restore()
        if isinstance(payload, pipeline.ShotResult):
            self._hud.show_result(payload)

    # ------------------------------------------------------------------
    def _pick_region(self) -> None:
        self._hud.hide_for_capture()
        try:
            region = pick_region(self._root)
        except tk.TclError as exc:  # pragma: no cover - depends on display
            log.warning("region picker failed: %s", exc)
            region = None
        finally:
            self._hud.restore()

        if region is None:
            self._hud.set_status("region unchanged")
            return

        self.config.region = region
        try:
            self.config.save()
        except OSError as exc:
            log.warning("could not save region: %s", exc)
        self._hud.set_status(f"region {region.width}x{region.height} saved")

    def _shutdown(self) -> None:
        log.info("shutting down")
        self._listener.stop()
        try:
            self._root.destroy()
        except tk.TclError:
            pass


def run(config: Config) -> int:
    """Create and run the application."""
    return Application(config).run()
