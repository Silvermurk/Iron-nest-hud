"""Interactive capture-region picker.

Restricting OCR to the corner of the screen where the game prints
``91.2° / 11.56km`` makes each scan several times faster and removes most
of the false matches.
"""

from __future__ import annotations

import logging
import tkinter as tk

from .config import Region

log = logging.getLogger(__name__)

OUTLINE = "#d8ff5c"


def pick_region(master: tk.Misc | None = None) -> Region | None:
    """Show a full-screen overlay and return the rectangle the user drags.

    Returns ``None`` when the user cancels with Escape or right-click, or
    when the dragged rectangle is too small to be meaningful.
    """
    owns_root = master is None
    root = tk.Tk() if owns_root else tk.Toplevel(master)

    window = root if owns_root else root
    window.attributes("-fullscreen", True)
    window.attributes("-topmost", True)
    window.attributes("-alpha", 0.28)
    window.configure(bg="black", cursor="crosshair")

    canvas = tk.Canvas(window, bg="black", highlightthickness=0)
    canvas.pack(fill="both", expand=True)
    canvas.create_text(
        window.winfo_screenwidth() // 2,
        40,
        text="drag over the azimuth / distance readout   ·   Esc to cancel",
        fill=OUTLINE,
        font=("Consolas", 16),
    )

    state: dict[str, object] = {"start": None, "rect": None, "region": None}

    def on_press(event: tk.Event) -> None:
        state["start"] = (event.x_root, event.y_root)
        state["start_canvas"] = (event.x, event.y)
        if state["rect"] is not None:
            canvas.delete(state["rect"])
        state["rect"] = canvas.create_rectangle(
            event.x, event.y, event.x, event.y, outline=OUTLINE, width=2
        )

    def on_drag(event: tk.Event) -> None:
        origin = state.get("start_canvas")
        if origin is None or state["rect"] is None:
            return
        canvas.coords(state["rect"], origin[0], origin[1], event.x, event.y)

    def on_release(event: tk.Event) -> None:
        start = state["start"]
        if start is None:
            return
        left = min(start[0], event.x_root)
        top = min(start[1], event.y_root)
        width = abs(event.x_root - start[0])
        height = abs(event.y_root - start[1])
        region = Region(left=int(left), top=int(top), width=int(width), height=int(height))
        state["region"] = region if region.is_valid() else None
        close()

    def close(_event: tk.Event | None = None) -> None:
        try:
            window.destroy()
        except tk.TclError:
            pass

    canvas.bind("<Button-1>", on_press)
    canvas.bind("<B1-Motion>", on_drag)
    canvas.bind("<ButtonRelease-1>", on_release)
    window.bind("<Escape>", close)
    window.bind("<Button-3>", close)
    window.focus_force()

    if owns_root:
        window.mainloop()
    else:
        window.grab_set()
        window.wait_window()

    region = state["region"]
    if isinstance(region, Region):
        log.info("capture region set to %s", region)
        return region
    return None
