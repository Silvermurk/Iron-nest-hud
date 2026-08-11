"""Global hotkeys via the Win32 ``RegisterHotKey`` API.

Using the OS API directly (instead of a keyboard hook library) keeps the
app free of admin rights and of the anti-cheat suspicion a low-level hook
tends to attract.
"""

from __future__ import annotations

import logging
import os
import threading
from typing import Callable

log = logging.getLogger(__name__)

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012

_MODIFIERS = {
    "alt": MOD_ALT,
    "ctrl": MOD_CONTROL,
    "control": MOD_CONTROL,
    "shift": MOD_SHIFT,
    "win": MOD_WIN,
    "super": MOD_WIN,
    "cmd": MOD_WIN,
}

_NAMED_KEYS = {
    "backspace": 0x08, "tab": 0x09, "clear": 0x0C, "enter": 0x0D, "return": 0x0D,
    "pause": 0x13, "capslock": 0x14, "esc": 0x1B, "escape": 0x1B, "space": 0x20,
    "pageup": 0x21, "pagedown": 0x22, "end": 0x23, "home": 0x24,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "printscreen": 0x2C, "insert": 0x2D, "delete": 0x2E, "del": 0x2E,
    "numlock": 0x90, "scrolllock": 0x91,
    "add": 0x6B, "subtract": 0x6D, "multiply": 0x6A, "divide": 0x6F, "decimal": 0x6E,
    "`": 0xC0, "-": 0xBD, "=": 0xBB, "[": 0xDB, "]": 0xDD, "\\": 0xDC,
    ";": 0xBA, "'": 0xDE, ",": 0xBC, ".": 0xBE, "/": 0xBF,
}


class HotkeyError(RuntimeError):
    """Raised when a hotkey string is invalid or already taken."""


def parse_hotkey(spec: str) -> tuple[int, int]:
    """Turn ``"ctrl+alt+d"`` into ``(modifiers, virtual_key_code)``."""
    if not spec or not spec.strip():
        raise HotkeyError("empty hotkey")

    parts = [p.strip().lower() for p in spec.split("+") if p.strip()]
    if not parts:
        raise HotkeyError(f"invalid hotkey {spec!r}")

    modifiers = 0
    key: str | None = None
    for part in parts:
        if part in _MODIFIERS:
            modifiers |= _MODIFIERS[part]
        elif key is None:
            key = part
        else:
            raise HotkeyError(f"hotkey {spec!r} has more than one non-modifier key")

    if key is None:
        raise HotkeyError(f"hotkey {spec!r} has no main key")

    return modifiers | MOD_NOREPEAT, _virtual_key(key, spec)


def _virtual_key(key: str, spec: str) -> int:
    if len(key) == 1 and key.isalnum():
        return ord(key.upper())
    if key.startswith("f") and key[1:].isdigit():
        index = int(key[1:])
        if 1 <= index <= 24:
            return 0x70 + index - 1
    if key.startswith("num") and key[3:].isdigit():
        index = int(key[3:])
        if 0 <= index <= 9:
            return 0x60 + index
    if key in _NAMED_KEYS:
        return _NAMED_KEYS[key]
    raise HotkeyError(f"unknown key {key!r} in hotkey {spec!r}")


class HotkeyListener:
    """Registers hotkeys on a private thread running a Win32 message loop.

    Callbacks fire on that thread, so they must not touch the GUI directly
    — the app funnels them through a queue instead.
    """

    def __init__(self) -> None:
        self._bindings: list[tuple[str, Callable[[], None]]] = []
        self._thread: threading.Thread | None = None
        self._thread_id: int | None = None
        self._ready = threading.Event()
        self._error: BaseException | None = None
        self._stopping = False

    @staticmethod
    def supported() -> bool:
        return os.name == "nt"

    def register(self, spec: str, callback: Callable[[], None]) -> None:
        """Bind ``spec`` before :meth:`start` is called."""
        if self._thread is not None:
            raise HotkeyError("hotkeys must be registered before start()")
        parse_hotkey(spec)  # fail fast on a typo in the config
        self._bindings.append((spec, callback))

    def start(self) -> None:
        """Start the listener thread and wait until registration finished."""
        if not self.supported():
            raise HotkeyError("global hotkeys are only implemented on Windows")
        if not self._bindings:
            return
        self._thread = threading.Thread(
            target=self._run, name="hotkey-listener", daemon=True
        )
        self._thread.start()
        self._ready.wait(timeout=5.0)
        if self._error is not None:
            raise HotkeyError(str(self._error))

    def stop(self) -> None:
        """Ask the listener thread to unregister everything and exit."""
        self._stopping = True
        if self._thread is None or self._thread_id is None:
            return
        import ctypes

        ctypes.windll.user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        self._thread.join(timeout=2.0)
        self._thread = None

    # ------------------------------------------------------------------
    def _run(self) -> None:  # pragma: no cover - Windows message loop
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        self._thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
        registered: list[int] = []

        try:
            for index, (spec, _callback) in enumerate(self._bindings, start=1):
                modifiers, vk = parse_hotkey(spec)
                if not user32.RegisterHotKey(None, index, modifiers, vk):
                    raise HotkeyError(
                        f"could not register {spec!r} "
                        f"(error {ctypes.get_last_error()}); "
                        "another application probably owns it"
                    )
                registered.append(index)
                log.info("hotkey %s registered", spec)
        except BaseException as exc:
            self._error = exc
            for hotkey_id in registered:
                user32.UnregisterHotKey(None, hotkey_id)
            self._ready.set()
            return

        self._ready.set()

        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY:
                    index = int(msg.wParam)
                    if 1 <= index <= len(self._bindings):
                        _spec, callback = self._bindings[index - 1]
                        try:
                            callback()
                        except Exception:
                            log.exception("hotkey callback failed")
        finally:
            for hotkey_id in registered:
                user32.UnregisterHotKey(None, hotkey_id)
            log.debug("hotkey listener stopped")
