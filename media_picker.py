"""Tkinter browser for Wallpaper Engine video/GIF backgrounds."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Optional

from PIL import Image, ImageTk

from workshop_scan import (
    WorkshopMedia,
    find_workshop_roots,
    scan_workshop_media,
    workshop_media_from_path,
)

THUMB_W = 220
THUMB_H = 124
COLS = 3


def _load_thumbnail(item: WorkshopMedia) -> Image.Image:
    """Load a preview image; fall back to a solid placeholder."""
    source: Path | None = item.preview_path
    if source is None or not source.is_file():
        # For gifs without separate preview, use the gif itself
        if item.media_kind == "gif" and item.media_path.is_file():
            source = item.media_path
    if source is not None and source.is_file():
        try:
            with Image.open(source) as im:
                im = im.convert("RGB")
                im.thumbnail((THUMB_W, THUMB_H), Image.Resampling.LANCZOS)
                # Letterbox onto fixed canvas
                canvas = Image.new("RGB", (THUMB_W, THUMB_H), (32, 36, 40))
                x = (THUMB_W - im.width) // 2
                y = (THUMB_H - im.height) // 2
                canvas.paste(im, (x, y))
                return canvas
        except OSError:
            pass

    canvas = Image.new("RGB", (THUMB_W, THUMB_H), (42, 48, 54))
    return canvas


def prompt_background_motion(parent: tk.Tk | tk.Toplevel | None = None) -> Optional[str]:
    """Open workshop browser; return selected media path or None."""
    win = tk.Toplevel(parent) if parent is not None else tk.Tk()
    win.title("Choose Background Video / GIF")
    win.geometry("780x620")
    win.minsize(640, 480)

    result: dict[str, Optional[str]] = {"value": None}
    photo_refs: list[ImageTk.PhotoImage] = []  # keep references alive

    header = ttk.Frame(win, padding=(12, 10))
    header.pack(fill="x")
    ttk.Label(
        header,
        text="Wallpaper Engine backgrounds",
        font=("Segoe UI", 14, "bold"),
    ).pack(anchor="w")
    status_var = tk.StringVar(value="Scanning workshop folders…")
    ttk.Label(header, textvariable=status_var, foreground="#555").pack(anchor="w")

    btn_bar = ttk.Frame(win, padding=(12, 0))
    btn_bar.pack(fill="x")

    # Scrollable grid
    body = ttk.Frame(win, padding=8)
    body.pack(fill="both", expand=True)
    canvas = tk.Canvas(body, highlightthickness=0)
    scrollbar = ttk.Scrollbar(body, orient="vertical", command=canvas.yview)
    grid = ttk.Frame(canvas)
    grid.bind(
        "<Configure>",
        lambda e: canvas.configure(scrollregion=canvas.bbox("all")),
    )
    canvas_window = canvas.create_window((0, 0), window=grid, anchor="nw")
    canvas.configure(yscrollcommand=scrollbar.set)

    def _on_canvas_configure(event: tk.Event) -> None:
        canvas.itemconfigure(canvas_window, width=event.width)

    canvas.bind("<Configure>", _on_canvas_configure)
    canvas.pack(side="left", fill="both", expand=True)
    scrollbar.pack(side="right", fill="y")

    def _on_mousewheel(event: tk.Event) -> None:
        canvas.yview_scroll(int(-event.delta / 120), "units")

    def _bind_wheel(_event: tk.Event | None = None) -> None:
        try:
            canvas.bind_all("<MouseWheel>", _on_mousewheel)
        except tk.TclError:
            pass

    def _unbind_wheel(_event: tk.Event | None = None) -> None:
        try:
            canvas.unbind_all("<MouseWheel>")
        except tk.TclError:
            pass

    canvas.bind("<Enter>", _bind_wheel)
    canvas.bind("<Leave>", _unbind_wheel)

    selected_path: dict[str, Optional[str]] = {"value": None}
    selected_frame: dict[str, Optional[ttk.Frame]] = {"value": None}

    def _clear_grid() -> None:
        for child in grid.winfo_children():
            child.destroy()
        photo_refs.clear()
        selected_path["value"] = None
        selected_frame["value"] = None

    def _select(item: WorkshopMedia, frame: ttk.Frame) -> None:
        selected_path["value"] = str(item.media_path)
        if selected_frame["value"] is not None:
            selected_frame["value"].configure(style="Card.TFrame")
        selected_frame["value"] = frame
        # Visual selected border via relief on inner label container
        for child in grid.winfo_children():
            child.configure(padding=4)
        frame.configure(padding=2)

    def _populate(items: list[WorkshopMedia]) -> None:
        _clear_grid()
        if not items:
            ttk.Label(
                grid,
                text="No playable video/GIF wallpapers found.\n"
                "Use “Browse file…” to pick one manually.",
                justify="center",
            ).grid(row=0, column=0, padx=20, pady=40)
            return

        for i, item in enumerate(items):
            r, c = divmod(i, COLS)
            card = ttk.Frame(grid, padding=4, relief="solid")
            card.grid(row=r, column=c, padx=8, pady=8, sticky="nsew")

            thumb = _load_thumbnail(item)
            photo = ImageTk.PhotoImage(thumb)
            photo_refs.append(photo)

            img_lbl = ttk.Label(card, image=photo)
            img_lbl.pack()
            title = item.title if len(item.title) <= 40 else item.title[:37] + "…"
            ttk.Label(card, text=title, wraplength=THUMB_W).pack(pady=(4, 0))
            ttk.Label(
                card,
                text=f"{item.media_kind.upper()} · {item.media_path.suffix}",
                foreground="#666",
            ).pack()

            def _click(_event: tk.Event | None = None, it=item, fr=card) -> None:
                _select(it, fr)

            def _double(_event: tk.Event, it=item) -> None:
                result["value"] = str(it.media_path)
                _unbind_wheel()
                win.destroy()

            for widget in (card, img_lbl):
                widget.bind("<Button-1>", _click)
                widget.bind("<Double-Button-1>", _double)

        roots = find_workshop_roots()
        root_txt = ", ".join(str(p) for p in roots) if roots else "(none found)"
        status_var.set(f"Found {len(items)} playable item(s). Roots: {root_txt}")

    def refresh() -> None:
        status_var.set("Scanning workshop folders…")
        win.update_idletasks()
        items = scan_workshop_media()
        _populate(items)

    def browse_manual() -> None:
        path = filedialog.askopenfilename(
            parent=win,
            title="Select background video or GIF",
            filetypes=[
                ("Video / GIF", "*.mp4 *.webm *.mov *.mkv *.avi *.gif"),
                ("Video", "*.mp4 *.webm *.mov *.mkv *.avi"),
                ("GIF", "*.gif"),
                ("All files", "*.*"),
            ],
        )
        if not path:
            return
        item = workshop_media_from_path(path)
        if item is None:
            messagebox.showerror(
                "Unsupported file",
                "Please choose a video (.mp4, .webm, …) or .gif file.",
                parent=win,
            )
            return
        result["value"] = str(item.media_path)
        _unbind_wheel()
        win.destroy()

    def use_selected() -> None:
        if not selected_path["value"]:
            messagebox.showinfo(
                "Nothing selected",
                "Click a preview to select it, or browse for a file.",
                parent=win,
            )
            return
        result["value"] = selected_path["value"]
        _unbind_wheel()
        win.destroy()

    def clear_and_close() -> None:
        result["value"] = ""
        _unbind_wheel()
        win.destroy()

    def on_close() -> None:
        result["value"] = None
        _unbind_wheel()
        win.destroy()

    ttk.Button(btn_bar, text="Refresh scan", command=refresh).pack(side="left")
    ttk.Button(btn_bar, text="Browse file…", command=browse_manual).pack(
        side="left", padx=(8, 0)
    )
    ttk.Button(btn_bar, text="Clear background", command=clear_and_close).pack(
        side="left", padx=(8, 0)
    )
    ttk.Button(btn_bar, text="Cancel", command=on_close).pack(side="right")
    ttk.Button(btn_bar, text="Use selected", command=use_selected).pack(
        side="right", padx=(0, 8)
    )

    win.protocol("WM_DELETE_WINDOW", on_close)
    if parent is not None:
        win.transient(parent)
        win.grab_set()
    refresh()
    if parent is not None:
        parent.wait_window(win)
    else:
        win.mainloop()
    return result["value"]


def prompt_background_image(parent: tk.Tk | tk.Toplevel | None = None) -> Optional[str]:
    """Manual image picker. Returns path, '' to clear, or None if cancelled."""
    # Use a small chooser dialog with Browse / Clear / Cancel
    win = tk.Toplevel(parent) if parent is not None else tk.Tk()
    win.title("Background Image")
    win.resizable(False, False)
    win.geometry("420x160")

    result: dict[str, Optional[str]] = {"value": None}
    path_var = tk.StringVar(value="")

    frm = ttk.Frame(win, padding=16)
    frm.pack(fill="both", expand=True)
    ttk.Label(frm, text="Choose a static background image.").pack(anchor="w")
    row = ttk.Frame(frm)
    row.pack(fill="x", pady=10)
    entry = ttk.Entry(row, textvariable=path_var, width=40)
    entry.pack(side="left", fill="x", expand=True)

    def browse() -> None:
        path = filedialog.askopenfilename(
            parent=win,
            title="Select background image",
            filetypes=[
                ("Images", "*.png *.jpg *.jpeg *.bmp *.webp"),
                ("All files", "*.*"),
            ],
        )
        if path:
            path_var.set(path)

    ttk.Button(row, text="Browse…", command=browse).pack(side="left", padx=(6, 0))

    def on_ok() -> None:
        path = path_var.get().strip()
        if not path:
            messagebox.showinfo("No image", "Pick an image or press Clear.", parent=win)
            return
        if not Path(path).is_file():
            messagebox.showerror("Missing file", "That image path does not exist.", parent=win)
            return
        result["value"] = path
        win.destroy()

    def on_clear() -> None:
        result["value"] = ""
        win.destroy()

    def on_cancel() -> None:
        result["value"] = None
        win.destroy()

    btns = ttk.Frame(frm)
    btns.pack(fill="x", pady=(8, 0))
    ttk.Button(btns, text="Cancel", command=on_cancel).pack(side="right")
    ttk.Button(btns, text="Clear", command=on_clear).pack(side="right", padx=(0, 8))
    ttk.Button(btns, text="Use image", command=on_ok).pack(side="right", padx=(0, 8))

    win.protocol("WM_DELETE_WINDOW", on_cancel)
    if parent is not None:
        win.transient(parent)
        win.grab_set()
        parent.wait_window(win)
    else:
        win.mainloop()
    return result["value"]
