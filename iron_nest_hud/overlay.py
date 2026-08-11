"""The always-on-top Tkinter HUD."""

from __future__ import annotations

import logging
import os
import tkinter as tk
from typing import Callable

from .ballistics import Solution
from .config import Config
from .pipeline import ShotResult

log = logging.getLogger(__name__)

BG = "#0a0e0a"
BORDER = "#2f4326"
FG = "#b9c7a5"
LABEL = "#6f8459"
ACCENT = "#d8ff5c"
WARN = "#ffb454"
ERROR = "#ff6b6b"

WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
GWL_EXSTYLE = -20


class Hud:
    """A small, draggable, always-on-top readout pinned bottom-right."""

    def __init__(
        self,
        root: tk.Tk,
        config: Config,
        on_capture: Callable[[], None],
        on_pick_region: Callable[[], None],
        on_quit: Callable[[], None],
    ) -> None:
        self.root = root
        self.config = config
        self.on_capture = on_capture
        self.on_pick_region = on_pick_region
        self.on_quit = on_quit

        self._drag_origin: tuple[int, int] | None = None
        self._drag_window: tuple[int, int] = (0, 0)
        self._option_labels: list[tk.Label] = []
        self._idle_status = f"{config.hotkey.upper()} to scan"

        self._build()
        self._place()
        self._apply_window_style()

    # ------------------------------------------------------------------
    # construction
    # ------------------------------------------------------------------
    def _build(self) -> None:
        root = self.root
        root.title("Iron Nest HUD")
        root.overrideredirect(True)
        root.configure(bg=BORDER)
        root.attributes("-topmost", True)
        root.attributes("-alpha", self.config.opacity)
        try:
            root.attributes("-toolwindow", True)  # keep it out of Alt+Tab
        except tk.TclError:
            pass

        mono = (self.config.font_family, self.config.font_size)
        mono_small = (self.config.font_family, max(7, self.config.font_size - 2))
        mono_big = (self.config.font_family, self.config.font_size * 2 + 6, "bold")

        outer = tk.Frame(root, bg=BG)
        outer.pack(padx=1, pady=1, fill="both", expand=True)

        # --- title bar ------------------------------------------------
        title = tk.Frame(outer, bg=BG)
        title.pack(fill="x", padx=8, pady=(6, 2))

        self.title_label = tk.Label(
            title,
            text="IRON NEST",
            bg=BG,
            fg=LABEL,
            font=(self.config.font_family, mono_small[1], "bold"),
        )
        self.title_label.pack(side="left")

        for text, command, tip in (
            ("x", self.on_quit, "quit"),
            ("[]", self.on_pick_region, "pick capture region"),
            ("*", self.on_capture, "scan now"),
        ):
            button = tk.Label(
                title, text=text, bg=BG, fg=LABEL, font=mono_small, cursor="hand2"
            )
            button.pack(side="right", padx=(6, 0))
            button.bind("<Button-1>", lambda _event, cmd=command: cmd())
            button.bind("<Enter>", lambda event: event.widget.configure(fg=ACCENT))
            button.bind("<Leave>", lambda event: event.widget.configure(fg=LABEL))
            self._tooltip(button, tip)

        for widget in (title, self.title_label):
            widget.bind("<Button-1>", self._drag_start)
            widget.bind("<B1-Motion>", self._drag_move)
            widget.bind("<ButtonRelease-1>", self._drag_end)

        tk.Frame(outer, bg=BORDER, height=1).pack(fill="x", padx=8, pady=(2, 6))

        # --- reading --------------------------------------------------
        reading = tk.Frame(outer, bg=BG)
        reading.pack(fill="x", padx=8)

        self.azimuth_value = self._pair(reading, "AZ", 0)
        self.distance_value = self._pair(reading, "DIST", 1)

        # --- the number that matters ----------------------------------
        solution = tk.Frame(outer, bg=BG)
        solution.pack(fill="x", padx=8, pady=(8, 0))

        tk.Label(solution, text="ELEV", bg=BG, fg=LABEL, font=mono_small).pack(
            anchor="w"
        )
        self.elevation_value = tk.Label(
            solution, text="--.--", bg=BG, fg=ACCENT, font=mono_big
        )
        self.elevation_value.pack(anchor="w")

        charges = tk.Frame(outer, bg=BG)
        charges.pack(fill="x", padx=8)
        tk.Label(charges, text="POWDER", bg=BG, fg=LABEL, font=mono_small).pack(
            side="left"
        )
        self.charges_value = tk.Label(
            charges, text="-", bg=BG, fg=FG, font=(self.config.font_family, mono[1], "bold")
        )
        self.charges_value.pack(side="left", padx=(8, 0))

        # --- per-charge table -----------------------------------------
        if self.config.show_options:
            options = tk.Frame(outer, bg=BG)
            options.pack(fill="x", padx=8, pady=(6, 0))
            for index in range(self.config.min_charges, self.config.max_charges + 1):
                column = tk.Frame(options, bg=BG)
                column.pack(side="left", expand=True, fill="x")
                tk.Label(
                    column, text=f"p{index}", bg=BG, fg=LABEL, font=mono_small
                ).pack()
                value = tk.Label(column, text="--", bg=BG, fg=FG, font=mono_small)
                value.pack()
                self._option_labels.append(value)

        # --- status ---------------------------------------------------
        tk.Frame(outer, bg=BORDER, height=1).pack(fill="x", padx=8, pady=(8, 4))
        self.status_label = tk.Label(
            outer,
            text=f"{self.config.hotkey.upper()} to scan",
            bg=BG,
            fg=LABEL,
            font=mono_small,
            anchor="w",
            justify="left",
        )
        self.status_label.pack(fill="x", padx=8, pady=(0, 6))

    def _pair(self, parent: tk.Frame, label: str, column: int) -> tk.Label:
        """Build one ``LABEL / value`` column and return the value widget."""
        mono = (self.config.font_family, self.config.font_size)
        mono_small = (self.config.font_family, max(7, self.config.font_size - 2))

        frame = tk.Frame(parent, bg=BG)
        frame.grid(row=0, column=column, sticky="w", padx=(0, 18))
        tk.Label(frame, text=label, bg=BG, fg=LABEL, font=mono_small).pack(anchor="w")
        value = tk.Label(frame, text="--", bg=BG, fg=FG, font=mono)
        value.pack(anchor="w")
        return value

    def _tooltip(self, widget: tk.Widget, text: str) -> None:
        widget.bind(
            "<Enter>", lambda _event, t=text: self.set_status(t), add="+"
        )
        widget.bind("<Leave>", lambda _event: self.restore_status(), add="+")

    # ------------------------------------------------------------------
    # placement and window styling
    # ------------------------------------------------------------------
    def _place(self) -> None:
        self.root.update_idletasks()
        width = self.root.winfo_reqwidth()
        height = self.root.winfo_reqheight()

        if self.config.position:
            x, y = self.config.position
        else:
            x = self.root.winfo_screenwidth() - width - self.config.margin_x
            y = self.root.winfo_screenheight() - height - self.config.margin_y

        x = max(0, min(x, self.root.winfo_screenwidth() - 40))
        y = max(0, min(y, self.root.winfo_screenheight() - 40))
        self.root.geometry(f"{width}x{height}+{int(x)}+{int(y)}")

    def _hwnd(self) -> int | None:
        if os.name != "nt":
            return None
        import ctypes

        handle = self.root.winfo_id()
        parent = ctypes.windll.user32.GetParent(handle)
        return parent or handle

    def _apply_window_style(self) -> None:
        """Apply the click-through flag when the user asked for it."""
        if os.name != "nt":
            return
        import ctypes

        handle = self._hwnd()
        if not handle:
            return
        user32 = ctypes.windll.user32
        style = user32.GetWindowLongW(handle, GWL_EXSTYLE)
        if self.config.click_through:
            style |= WS_EX_LAYERED | WS_EX_TRANSPARENT
        else:
            style = (style | WS_EX_LAYERED) & ~WS_EX_TRANSPARENT
        user32.SetWindowLongW(handle, GWL_EXSTYLE, style)

    def toggle_click_through(self) -> bool:
        """Flip mouse transparency and return the new state."""
        self.config.click_through = not self.config.click_through
        self._apply_window_style()
        self.set_status(
            "click-through on (hotkey only)"
            if self.config.click_through
            else "click-through off"
        )
        return self.config.click_through

    # ------------------------------------------------------------------
    # dragging
    # ------------------------------------------------------------------
    def _drag_start(self, event: tk.Event) -> None:
        self._drag_origin = (event.x_root, event.y_root)
        self._drag_window = (self.root.winfo_x(), self.root.winfo_y())

    def _drag_move(self, event: tk.Event) -> None:
        if self._drag_origin is None:
            return
        dx = event.x_root - self._drag_origin[0]
        dy = event.y_root - self._drag_origin[1]
        x = self._drag_window[0] + dx
        y = self._drag_window[1] + dy
        self.root.geometry(f"+{x}+{y}")

    def _drag_end(self, _event: tk.Event) -> None:
        if self._drag_origin is None:
            return
        self._drag_origin = None
        self.config.position = [self.root.winfo_x(), self.root.winfo_y()]
        try:
            self.config.save()
        except OSError as exc:
            log.warning("could not persist HUD position: %s", exc)

    # ------------------------------------------------------------------
    # state
    # ------------------------------------------------------------------
    def hide_for_capture(self) -> None:
        """Get the HUD out of the screenshot before it is taken."""
        self.root.withdraw()
        self.root.update_idletasks()

    def restore(self) -> None:
        self.root.deiconify()
        self.root.attributes("-topmost", True)

    def set_busy(self) -> None:
        self.status_label.configure(text="scanning...", fg=LABEL)
        self.root.update_idletasks()

    def set_status(self, text: str, colour: str = LABEL) -> None:
        self.status_label.configure(text=text, fg=colour)

    def restore_status(self) -> None:
        self.set_status(self._idle_status)

    def show_result(self, result: ShotResult) -> None:
        """Render a finished pipeline run."""
        if not result.ok or result.reading is None or result.best is None:
            self._show_failure(result)
            return

        reading = result.reading
        best = result.best

        self.azimuth_value.configure(text=f"{reading.azimuth:.1f}°", fg=FG)
        self.distance_value.configure(text=f"{reading.distance_km:.2f} km", fg=FG)
        self.elevation_value.configure(
            text=f"{best.elevation:.2f}°",
            fg=ACCENT if best.comfortable else WARN,
        )
        self.charges_value.configure(text=str(best.charges), fg=FG)
        self._show_options(result.options, best)

        note = "" if best.comfortable else "  out of comfort band"
        self._idle_status = (
            f"{result.backend} {result.elapsed:.1f}s{note}"
        )
        self.set_status(self._idle_status, LABEL if best.comfortable else WARN)

    def _show_options(self, options: list[Solution], best: Solution) -> None:
        for label, option in zip(self._option_labels, options):
            label.configure(
                text=f"{option.elevation:.1f}",
                fg=ACCENT if option.charges == best.charges else LABEL,
            )

    def _show_failure(self, result: ShotResult) -> None:
        self.elevation_value.configure(text="--.--", fg=ERROR)
        self.charges_value.configure(text="-", fg=LABEL)
        for label in self._option_labels:
            label.configure(text="--", fg=LABEL)
        message = result.error or "no reading"
        self._idle_status = message[:60]
        self.set_status(self._idle_status, ERROR)
