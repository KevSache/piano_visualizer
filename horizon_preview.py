"""Interactive preview: align a custom horizon on the chosen background."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import tkinter as tk
from tkinter import messagebox, ttk

from PIL import Image, ImageDraw, ImageTk

from perspective import resolve_horizon

VIDEO_EXTS = {".mp4", ".webm", ".mov", ".mkv", ".avi"}
GIF_EXTS = {".gif"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}

PREVIEW_MAX_W = 960
PREVIEW_MAX_H = 540


def load_background_still(
    motion_path: Optional[str],
    image_path: Optional[str],
) -> Image.Image | None:
    """Grab a still frame from video/GIF, else load static image."""
    if motion_path:
        path = Path(motion_path)
        if not path.is_file():
            return None
        ext = path.suffix.lower()
        if ext in GIF_EXTS:
            with Image.open(path) as im:
                return im.convert("RGB")
        if ext in VIDEO_EXTS:
            import cv2

            cap = cv2.VideoCapture(str(path))
            try:
                ok, frame = cap.read()
                if not ok:
                    return None
                frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                return Image.fromarray(frame)
            finally:
                cap.release()
        return None

    if image_path:
        path = Path(image_path)
        if path.is_file() and path.suffix.lower() in IMAGE_EXTS:
            with Image.open(path) as im:
                return im.convert("RGB")
    return None


def _cover_resize(src: Image.Image, width: int, height: int) -> Image.Image:
    sw, sh = src.size
    scale = max(width / sw, height / sh)
    tw, th = max(1, int(sw * scale)), max(1, int(sh * scale))
    scaled = src.resize((tw, th), Image.Resampling.LANCZOS)
    x = (tw - width) // 2
    y = (th - height) // 2
    return scaled.crop((x, y, x + width, y + height))


def _fit_preview_size(out_w: int, out_h: int) -> tuple[int, int, float]:
    """Return preview canvas size and scale from output pixels -> preview pixels."""
    scale = min(PREVIEW_MAX_W / out_w, PREVIEW_MAX_H / out_h, 1.0)
    return max(1, int(out_w * scale)), max(1, int(out_h * scale)), scale


def prompt_horizon_preview(
    parent: tk.Misc,
    *,
    output_width: int,
    output_height: int,
    x_pct: float,
    y_pct: float,
    width_pct: float,
    motion_path: Optional[str],
    image_path: Optional[str],
) -> tuple[float, float, float] | None:
    """
    Show background with an editable horizon overlay.

    Returns (x_pct, y_pct, width_pct) on Apply, or None if cancelled.
    """
    still = load_background_still(motion_path, image_path)
    if still is None:
        messagebox.showinfo(
            "No background",
            "Choose a background video/GIF or image first, then open this preview.",
            parent=parent,
        )
        return None

    keyboard_height = max(90, int(output_height * 0.14))
    hit_line_y = output_height - keyboard_height
    prev_w, prev_h, scale = _fit_preview_size(output_width, output_height)

    # Background only in the playfield area (above keyboard), matching the visualizer
    play_h = max(1, int(hit_line_y * scale))
    bg_play = _cover_resize(still, prev_w, play_h)

    base = Image.new("RGB", (prev_w, prev_h), (28, 28, 32))
    base.paste(bg_play, (0, 0))
    # Keyboard strip placeholder
    draw = ImageDraw.Draw(base)
    draw.rectangle((0, play_h, prev_w, prev_h), fill=(235, 230, 220))
    draw.line((0, play_h, prev_w, play_h), fill=(210, 180, 120), width=2)

    state = {
        "x_pct": float(x_pct),
        "y_pct": float(y_pct),
        "width_pct": float(width_pct),
        "drag": None,  # "move" | "left" | "right"
    }
    result: dict[str, tuple[float, float, float] | None] = {"value": None}
    photo_ref: dict[str, ImageTk.PhotoImage | None] = {"img": None}

    win = tk.Toplevel(parent)
    win.title("Horizon preview")
    win.resizable(False, False)
    win.transient(parent)
    win.grab_set()

    info = ttk.Frame(win, padding=(12, 10))
    info.pack(fill="x")
    ttk.Label(
        info,
        text="Drag the horizon segment to move it. Drag either end to resize width. "
        "Click empty playfield to jump the center.",
        wraplength=prev_w,
    ).pack(anchor="w")
    status = tk.StringVar()
    ttk.Label(info, textvariable=status, foreground="#444").pack(anchor="w", pady=(4, 0))

    canvas = tk.Canvas(win, width=prev_w, height=prev_h, highlightthickness=0, bg="#1c1c20")
    canvas.pack(padx=12, pady=(0, 8))

    def _horizon_pixels() -> tuple[float, float, float, float]:
        horizon = resolve_horizon(
            enabled=True,
            mode="custom",
            width=float(output_width),
            height=float(output_height),
            hit_line_y=float(hit_line_y),
            x_pct=state["x_pct"],
            y_pct=state["y_pct"],
            width_pct=state["width_pct"],
        )
        assert horizon is not None
        return (
            horizon.left * scale,
            horizon.y * scale,
            horizon.right * scale,
            horizon.hit_line_y * scale,
        )

    def _redraw() -> None:
        left, y, right, hit_y = _horizon_pixels()
        frame = base.copy()
        d = ImageDraw.Draw(frame)
        # Preview-only guides
        d.line((0, hit_y, left, y), fill=(120, 160, 150), width=2)
        d.line((prev_w, hit_y, right, y), fill=(120, 160, 150), width=2)
        d.line((left, y, right, y), fill=(255, 220, 120), width=3)
        # End handles
        for hx in (left, right):
            d.ellipse((hx - 6, y - 6, hx + 6, y + 6), fill=(255, 220, 120), outline=(40, 40, 40))
        d.ellipse(
            ( (left + right) / 2 - 5, y - 5, (left + right) / 2 + 5, y + 5),
            fill=(255, 180, 80),
            outline=(40, 40, 40),
        )

        photo = ImageTk.PhotoImage(frame)
        photo_ref["img"] = photo
        canvas.delete("all")
        canvas.create_image(0, 0, image=photo, anchor="nw")
        status.set(
            f"Center X {state['x_pct']:.1f}%   Y {state['y_pct']:.1f}%   "
            f"Width {state['width_pct']:.1f}%   ·  output {output_width}×{output_height}"
        )

    def _set_from_preview_xy(px: float, py: float, keep_width: bool = True) -> None:
        # Map preview coords back to output %
        ox = (px / scale) / output_width * 100.0
        oy = (py / scale) / output_height * 100.0
        state["x_pct"] = max(0.0, min(100.0, ox))
        # Keep horizon above hit line in %-space
        max_y_pct = (hit_line_y - 24.0) / output_height * 100.0
        state["y_pct"] = max(0.0, min(max_y_pct, oy))
        if not keep_width:
            pass
        _redraw()

    def _on_press(event: tk.Event) -> None:
        left, y, right, hit_y = _horizon_pixels()
        if event.y > hit_y:
            return
        # Hit-test handles first
        if abs(event.x - left) <= 10 and abs(event.y - y) <= 10:
            state["drag"] = "left"
            return
        if abs(event.x - right) <= 10 and abs(event.y - y) <= 10:
            state["drag"] = "right"
            return
        if left - 8 <= event.x <= right + 8 and abs(event.y - y) <= 10:
            state["drag"] = "move"
            return
        # Jump center to click
        _set_from_preview_xy(event.x, event.y)
        state["drag"] = "move"

    def _on_drag(event: tk.Event) -> None:
        drag = state["drag"]
        if drag is None:
            return
        left, y, right, hit_y = _horizon_pixels()
        if event.y > hit_y:
            event_y = hit_y - 1
        else:
            event_y = float(event.y)

        if drag == "move":
            _set_from_preview_xy(event.x, event_y)
            return

        # Resize from an end; keep opposite end fixed in output space
        center_x = (left + right) / 2
        if drag == "left":
            new_left = min(event.x, right - 8)
            new_right = right
        else:
            new_right = max(event.x, left + 8)
            new_left = left
        new_center = (new_left + new_right) / 2
        new_width_px = max(8.0, new_right - new_left)
        # Convert preview width to % of output width
        state["width_pct"] = max(5.0, min(100.0, (new_width_px / scale) / output_width * 100.0))
        state["x_pct"] = max(0.0, min(100.0, (new_center / scale) / output_width * 100.0))
        state["y_pct"] = max(
            0.0,
            min((hit_line_y - 24.0) / output_height * 100.0, (event_y / scale) / output_height * 100.0),
        )
        _redraw()

    def _on_release(_event: tk.Event) -> None:
        state["drag"] = None

    canvas.bind("<ButtonPress-1>", _on_press)
    canvas.bind("<B1-Motion>", _on_drag)
    canvas.bind("<ButtonRelease-1>", _on_release)

    btns = ttk.Frame(win, padding=(12, 0, 12, 12))
    btns.pack(fill="x")

    def on_apply() -> None:
        result["value"] = (state["x_pct"], state["y_pct"], state["width_pct"])
        win.destroy()

    def on_cancel() -> None:
        result["value"] = None
        win.destroy()

    ttk.Button(btns, text="Cancel", command=on_cancel).pack(side="right")
    ttk.Button(btns, text="Apply to custom horizon", command=on_apply).pack(
        side="right", padx=(0, 8)
    )

    win.protocol("WM_DELETE_WINDOW", on_cancel)
    _redraw()
    parent.wait_window(win)
    return result["value"]
