"""Tkinter dialog to pick resolution and MIDI source before the pygame window opens."""

from __future__ import annotations

import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Optional

from horizon_preview import prompt_horizon_preview
from media_picker import prompt_background_image, prompt_background_motion
from midi_input import list_input_ports, list_output_ports
from perspective import DEFAULT_HORIZON_WIDTH_PCT
from piano_layout import estimate_real_size_fit


@dataclass
class LaunchConfig:
    width: int
    height: int
    fullscreen: bool
    source: str  # "live" | "file" | "keyboard"
    midi_port: Optional[str]
    midi_file: Optional[str]
    scroll_speed: float
    perspective: bool
    horizon_mode: str  # "default" | "custom"
    horizon_x_pct: float  # center of horizon line, % of width
    horizon_y_pct: float  # horizon Y, % of height from top
    horizon_width_pct: float  # horizon segment width, % of screen width
    background_motion: Optional[str]  # video / gif path
    background_image: Optional[str]  # static image path
    show_fps: bool
    show_keyboard: bool
    midi_out_enabled: bool
    midi_out_port: Optional[str]
    real_key_size: bool
    display_dpi: float


COMMON_RESOLUTIONS = [
    ("Native monitor", None),
    ("1920 × 1080 (16:9)", (1920, 1080)),
    ("2560 × 1440 (16:9)", (2560, 1440)),
    ("1280 × 720 (16:9)", (1280, 720)),
    ("3840 × 2160 (16:9)", (3840, 2160)),
    ("1680 × 1050 (16:10)", (1680, 1050)),
    ("1440 × 900 (16:10)", (1440, 900)),
    ("Custom…", "custom"),
]


def _native_size(root: tk.Tk) -> tuple[int, int]:
    return root.winfo_screenwidth(), root.winfo_screenheight()


def _resolution_label_for(
    width: int, height: int, native_w: int, native_h: int
) -> str:
    if width == native_w and height == native_h:
        return COMMON_RESOLUTIONS[0][0]
    for label, dims in COMMON_RESOLUTIONS:
        if isinstance(dims, tuple) and dims == (width, height):
            return label
    return "Custom…"


def prompt_launch_config(initial: Optional[LaunchConfig] = None) -> Optional[LaunchConfig]:
    """Show setup dialog. Pass ``initial`` to edit a live session (Apply / Cancel)."""
    editing = initial is not None
    root = tk.Tk()
    root.title("Piano Visualizer — Settings" if editing else "Piano Visualizer — Setup")
    root.resizable(False, False)

    # Center on screen — scrollable body for smaller displays
    root.update_idletasks()
    w, h = 540, 720
    sx = (root.winfo_screenwidth() - w) // 2
    sy = max(0, (root.winfo_screenheight() - h) // 2)
    root.geometry(f"{w}x{h}+{sx}+{sy}")

    result: dict[str, Optional[LaunchConfig]] = {"value": None}
    native_w, native_h = _native_size(root)

    pad = {"padx": 14, "pady": 6}
    outer = ttk.Frame(root)
    outer.pack(fill="both", expand=True)
    canvas = tk.Canvas(outer, highlightthickness=0)
    scroll = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
    frm = ttk.Frame(canvas, padding=16)
    frm.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
    canvas_window = canvas.create_window((0, 0), window=frm, anchor="nw")
    canvas.configure(yscrollcommand=scroll.set)

    def _stretch_form(event: tk.Event) -> None:
        canvas.itemconfigure(canvas_window, width=event.width)

    canvas.bind("<Configure>", _stretch_form)
    canvas.pack(side="left", fill="both", expand=True)
    scroll.pack(side="right", fill="y")

    def _wheel(event: tk.Event) -> None:
        canvas.yview_scroll(int(-event.delta / 120), "units")

    def _bind_wheel(_event: tk.Event | None = None) -> None:
        try:
            canvas.bind_all("<MouseWheel>", _wheel)
        except tk.TclError:
            pass

    def _unbind_wheel(_event: tk.Event | None = None) -> None:
        try:
            canvas.unbind_all("<MouseWheel>")
        except tk.TclError:
            # Root may already be destroyed when leaving mainloop
            pass

    canvas.bind("<Enter>", _bind_wheel)
    canvas.bind("<Leave>", _unbind_wheel)

    ttk.Label(frm, text="Piano Visualizer", font=("Segoe UI", 16, "bold")).pack(anchor="w")
    ttk.Label(
        frm,
        text=(
            "Update settings, then Apply. The visualizer stays open."
            if editing
            else "Choose output size and MIDI source, then start."
        ),
        foreground="#444",
    ).pack(anchor="w", pady=(0, 10))

    # Resolution
    ttk.Label(frm, text="Resolution").pack(anchor="w")
    res_var = tk.StringVar(value=COMMON_RESOLUTIONS[0][0])
    res_box = ttk.Combobox(
        frm,
        textvariable=res_var,
        values=[label for label, _ in COMMON_RESOLUTIONS],
        state="readonly",
        width=40,
    )
    res_box.pack(anchor="w", **pad)

    custom_row = ttk.Frame(frm)
    custom_row.pack(anchor="w", fill="x")
    ttk.Label(custom_row, text="Custom W×H").pack(side="left")
    custom_w = ttk.Entry(custom_row, width=8)
    custom_w.insert(0, str(native_w))
    custom_w.pack(side="left", padx=(8, 4))
    ttk.Label(custom_row, text="×").pack(side="left")
    custom_h = ttk.Entry(custom_row, width=8)
    custom_h.insert(0, str(native_h))
    custom_h.pack(side="left", padx=4)

    fullscreen_var = tk.BooleanVar(value=True)
    ttk.Checkbutton(frm, text="Fullscreen / borderless", variable=fullscreen_var).pack(
        anchor="w", pady=(4, 2)
    )
    show_fps_var = tk.BooleanVar(value=False)
    ttk.Checkbutton(frm, text="Show FPS (top left)", variable=show_fps_var).pack(
        anchor="w", pady=(0, 2)
    )
    show_keyboard_var = tk.BooleanVar(value=True)
    ttk.Checkbutton(
        frm,
        text="Show piano keyboard (uncheck = notes rise from bottom of screen)",
        variable=show_keyboard_var,
    ).pack(anchor="w", pady=(0, 2))

    # Physical key sizing uses this monitor's DPI
    display_dpi = float(root.winfo_fpixels("1i"))
    real_key_var = tk.BooleanVar(value=False)
    real_key_info = tk.StringVar(value="")

    def _update_real_key_info(*_args: object) -> None:
        # Estimate against the currently selected output width
        label = res_var.get()
        choice = next((c for c in COMMON_RESOLUTIONS if c[0] == label), COMMON_RESOLUTIONS[0])
        if choice[1] is None:
            est_w = native_w
        elif choice[1] == "custom":
            try:
                est_w = int(custom_w.get())
            except ValueError:
                est_w = native_w
        else:
            est_w = choice[1][0]  # type: ignore[index]
        visible, total, fits = estimate_real_size_fit(float(est_w), display_dpi)
        if not real_key_var.get():
            real_key_info.set(
                f"Real size uses ~23.5 mm white keys at {display_dpi:.0f} DPI. "
                f"This resolution fits ~{visible}/{total} white keys"
                + (" (full piano)." if fits else " (centered on middle C).")
            )
        elif fits:
            real_key_info.set(
                f"Real piano key size on — full 88-key keyboard fits "
                f"({total} white keys @ {display_dpi:.0f} DPI)."
            )
        else:
            real_key_info.set(
                f"Real piano key size on — showing {visible}/{total} white keys "
                f"centered on middle C ({display_dpi:.0f} DPI). "
                f"A ~56\" 16:9 TV is typically needed for the full keyboard."
            )

    ttk.Checkbutton(
        frm,
        text="Real piano key size (physical width)",
        variable=real_key_var,
        command=_update_real_key_info,
    ).pack(anchor="w", pady=(0, 2))
    ttk.Label(frm, textvariable=real_key_info, foreground="#555", wraplength=480).pack(
        anchor="w", pady=(0, 10)
    )
    res_box.bind("<<ComboboxSelected>>", lambda _e: _update_real_key_info())
    custom_w.bind("<KeyRelease>", lambda _e: _update_real_key_info())
    _update_real_key_info()

    ports = list_input_ports()
    out_ports = list_output_ports()

    # MIDI source
    ttk.Label(frm, text="MIDI source").pack(anchor="w")
    source_var = tk.StringVar(value="live" if ports else "keyboard")
    src_row = ttk.Frame(frm)
    src_row.pack(anchor="w", fill="x", pady=4)
    ttk.Radiobutton(src_row, text="Live MIDI", variable=source_var, value="live").pack(
        side="left"
    )
    ttk.Radiobutton(src_row, text="MIDI file", variable=source_var, value="file").pack(
        side="left", padx=(12, 0)
    )
    ttk.Radiobutton(src_row, text="Keyboard demo", variable=source_var, value="keyboard").pack(
        side="left", padx=(12, 0)
    )

    port_names = [p.name for p in ports] or ["(no MIDI ports found)"]
    ttk.Label(frm, text="MIDI input port").pack(anchor="w")
    port_var = tk.StringVar(value=port_names[0])
    port_box = ttk.Combobox(frm, textvariable=port_var, values=port_names, state="readonly", width=40)
    port_box.pack(anchor="w", **pad)

    file_row = ttk.Frame(frm)
    file_row.pack(anchor="w", fill="x", pady=4)
    file_var = tk.StringVar(value="")
    file_entry = ttk.Entry(file_row, textvariable=file_var, width=36)
    file_entry.pack(side="left", fill="x", expand=True)

    def browse() -> None:
        path = filedialog.askopenfilename(
            title="Select MIDI file",
            filetypes=[("MIDI files", "*.mid *.midi"), ("All files", "*.*")],
        )
        if path:
            file_var.set(path)

    ttk.Button(file_row, text="Browse…", command=browse).pack(side="left", padx=(6, 0))

    # MIDI output → VST / DAW
    ttk.Separator(frm, orient="horizontal").pack(fill="x", pady=(12, 8))
    midi_out_var = tk.BooleanVar(value=bool(out_ports))
    ttk.Checkbutton(
        frm,
        text="Send notes to MIDI out (for VST / DAW)",
        variable=midi_out_var,
    ).pack(anchor="w")
    ttk.Label(
        frm,
        text="Create a virtual cable (e.g. loopMIDI), select it here, then set your "
        "DAW/VST host to receive from that port. Notes and pedals (sustain CC64, etc.) "
        "are forwarded.",
        foreground="#555",
        wraplength=480,
    ).pack(anchor="w", pady=(2, 4))

    out_names = [p.name for p in out_ports] or ["(no MIDI output ports found)"]
    ttk.Label(frm, text="MIDI output port").pack(anchor="w")
    out_port_var = tk.StringVar(value=out_names[0])
    out_port_box = ttk.Combobox(
        frm,
        textvariable=out_port_var,
        values=out_names,
        state="readonly",
        width=40,
    )
    out_port_box.pack(anchor="w", **pad)

    def _sync_midi_out(*_args: object) -> None:
        state = "readonly" if midi_out_var.get() and out_ports else "disabled"
        out_port_box.configure(state=state)

    midi_out_var.trace_add("write", _sync_midi_out)
    _sync_midi_out()

    # Speed
    speed_row = ttk.Frame(frm)
    speed_row.pack(anchor="w", fill="x", pady=(8, 4))
    ttk.Label(speed_row, text="Scroll speed (px/s)").pack(side="left")
    speed_var = tk.StringVar(value="280")
    ttk.Entry(speed_row, textvariable=speed_var, width=8).pack(side="left", padx=8)

    # Background media (before horizon so preview can use it)
    ttk.Separator(frm, orient="horizontal").pack(fill="x", pady=(12, 8))
    ttk.Label(frm, text="Background").pack(anchor="w")
    ttk.Label(
        frm,
        text="Video/GIF can be picked from Wallpaper Engine workshop previews, "
        "or uploaded manually. Image is manual only.",
        foreground="#555",
        wraplength=480,
    ).pack(anchor="w", pady=(0, 6))

    motion_path: dict[str, Optional[str]] = {"value": None}
    image_path: dict[str, Optional[str]] = {"value": None}
    motion_label = tk.StringVar(value="Video / GIF: (none)")
    image_label = tk.StringVar(value="Image: (none)")

    def _short(path: Optional[str]) -> str:
        if not path:
            return "(none)"
        name = Path(path).name
        return name if len(name) <= 48 else name[:45] + "…"

    def choose_motion() -> None:
        chosen = prompt_background_motion(root)
        if chosen is None:
            return
        if chosen == "":
            motion_path["value"] = None
        else:
            motion_path["value"] = chosen
        motion_label.set(f"Video / GIF: {_short(motion_path['value'])}")

    def choose_image() -> None:
        chosen = prompt_background_image(root)
        if chosen is None:
            return
        if chosen == "":
            image_path["value"] = None
        else:
            image_path["value"] = chosen
        image_label.set(f"Image: {_short(image_path['value'])}")

    bg_btn_row = ttk.Frame(frm)
    bg_btn_row.pack(anchor="w", fill="x", pady=(2, 4))
    ttk.Button(
        bg_btn_row,
        text="Background video / GIF…",
        command=choose_motion,
    ).pack(side="left")
    ttk.Button(
        bg_btn_row,
        text="Background image…",
        command=choose_image,
    ).pack(side="left", padx=(8, 0))

    ttk.Label(frm, textvariable=motion_label).pack(anchor="w")
    ttk.Label(frm, textvariable=image_label).pack(anchor="w")
    ttk.Label(
        frm,
        text="If both are set, the video/GIF is used (image is ignored).",
        foreground="#777",
    ).pack(anchor="w", pady=(2, 0))

    # Horizon-line perspective
    ttk.Separator(frm, orient="horizontal").pack(fill="x", pady=(12, 8))
    perspective_var = tk.BooleanVar(value=True)
    ttk.Checkbutton(
        frm,
        text="Horizon perspective",
        variable=perspective_var,
    ).pack(anchor="w")

    horizon_mode_var = tk.StringVar(value="default")
    horizon_mode_row = ttk.Frame(frm)
    horizon_mode_row.pack(anchor="w", fill="x", pady=(4, 2))
    ttk.Radiobutton(
        horizon_mode_row,
        text="Default ground horizon",
        variable=horizon_mode_var,
        value="default",
    ).pack(side="left")
    ttk.Radiobutton(
        horizon_mode_row,
        text="Custom horizon",
        variable=horizon_mode_var,
        value="custom",
    ).pack(side="left", padx=(12, 0))

    ttk.Label(
        frm,
        text="Notes taper toward a horizon line (not a point) to avoid a speed-up look.",
        foreground="#555",
    ).pack(anchor="w")

    width_row = ttk.Frame(frm)
    width_row.pack(anchor="w", fill="x", pady=(6, 2))
    ttk.Label(width_row, text="Horizon width %").pack(side="left")
    horizon_width_var = tk.StringVar(value=str(int(DEFAULT_HORIZON_WIDTH_PCT)))
    ttk.Entry(width_row, textvariable=horizon_width_var, width=6).pack(side="left", padx=6)
    ttk.Label(width_row, text=f"(default {int(DEFAULT_HORIZON_WIDTH_PCT)}% of screen)").pack(
        side="left"
    )

    horizon_custom_row = ttk.Frame(frm)
    horizon_custom_row.pack(anchor="w", fill="x", pady=(4, 2))
    ttk.Label(horizon_custom_row, text="Center X%").pack(side="left")
    horizon_x_var = tk.StringVar(value="50")
    ttk.Entry(horizon_custom_row, textvariable=horizon_x_var, width=6).pack(
        side="left", padx=(6, 12)
    )
    ttk.Label(horizon_custom_row, text="Y% from top").pack(side="left")
    horizon_y_var = tk.StringVar(value="12")
    ttk.Entry(horizon_custom_row, textvariable=horizon_y_var, width=6).pack(
        side="left", padx=6
    )

    preview_row = ttk.Frame(frm)
    preview_row.pack(anchor="w", fill="x", pady=(6, 2))

    def _current_output_size() -> tuple[int, int]:
        label = res_var.get()
        choice = next((c for c in COMMON_RESOLUTIONS if c[0] == label), COMMON_RESOLUTIONS[0])
        if choice[1] is None:
            return native_w, native_h
        if choice[1] == "custom":
            try:
                return int(custom_w.get()), int(custom_h.get())
            except ValueError:
                return native_w, native_h
        return choice[1]  # type: ignore[return-value]

    def open_horizon_preview() -> None:
        try:
            x_pct = float(horizon_x_var.get())
            y_pct = float(horizon_y_var.get())
            width_pct = float(horizon_width_var.get())
        except ValueError:
            messagebox.showerror(
                "Invalid horizon",
                "Horizon width %, X%, and Y% must be numbers before previewing.",
                parent=root,
            )
            return
        out_w, out_h = _current_output_size()
        if out_w < 320 or out_h < 240:
            messagebox.showerror(
                "Invalid size",
                "Set a valid output resolution before previewing.",
                parent=root,
            )
            return
        applied = prompt_horizon_preview(
            root,
            output_width=out_w,
            output_height=out_h,
            x_pct=x_pct,
            y_pct=y_pct,
            width_pct=width_pct,
            motion_path=motion_path["value"],
            image_path=image_path["value"],
        )
        if applied is None:
            return
        nx, ny, nw = applied
        horizon_x_var.set(f"{nx:.1f}")
        horizon_y_var.set(f"{ny:.1f}")
        horizon_width_var.set(f"{nw:.1f}")
        horizon_mode_var.set("custom")
        perspective_var.set(True)

    preview_btn = ttk.Button(
        preview_row,
        text="Preview horizon on background…",
        command=open_horizon_preview,
    )
    preview_btn.pack(side="left")
    ttk.Label(
        preview_row,
        text="Pick a background first, then drag the horizon into place.",
        foreground="#666",
    ).pack(side="left", padx=(8, 0))

    def _sync_horizon_controls(*_args: object) -> None:
        enabled = bool(perspective_var.get())
        custom = horizon_mode_var.get() == "custom"
        mode_state = "normal" if enabled else "disabled"
        for child in horizon_mode_row.winfo_children():
            child.configure(state=mode_state)
        width_state = "normal" if enabled else "disabled"
        for child in width_row.winfo_children():
            if isinstance(child, ttk.Entry):
                child.configure(state=width_state)
        pos_state = "normal" if enabled and custom else "disabled"
        for child in horizon_custom_row.winfo_children():
            if isinstance(child, ttk.Entry):
                child.configure(state=pos_state)
        preview_btn.configure(state="normal" if enabled and custom else "disabled")

    perspective_var.trace_add("write", _sync_horizon_controls)
    horizon_mode_var.trace_add("write", _sync_horizon_controls)
    _sync_horizon_controls()

    # Prefill when editing a running session
    if initial is not None:
        res_var.set(
            _resolution_label_for(initial.width, initial.height, native_w, native_h)
        )
        custom_w.delete(0, tk.END)
        custom_w.insert(0, str(initial.width))
        custom_h.delete(0, tk.END)
        custom_h.insert(0, str(initial.height))
        fullscreen_var.set(initial.fullscreen)
        show_fps_var.set(initial.show_fps)
        show_keyboard_var.set(initial.show_keyboard)
        real_key_var.set(initial.real_key_size)
        source_var.set(initial.source)
        if initial.midi_port and initial.midi_port in port_names:
            port_var.set(initial.midi_port)
        if initial.midi_file:
            file_var.set(initial.midi_file)
        midi_out_var.set(initial.midi_out_enabled)
        if initial.midi_out_port and initial.midi_out_port in out_names:
            out_port_var.set(initial.midi_out_port)
        speed_var.set(str(initial.scroll_speed))
        motion_path["value"] = initial.background_motion
        image_path["value"] = initial.background_image
        motion_label.set(f"Video / GIF: {_short(motion_path['value'])}")
        image_label.set(f"Image: {_short(image_path['value'])}")
        perspective_var.set(initial.perspective)
        horizon_mode_var.set(initial.horizon_mode)
        horizon_width_var.set(str(initial.horizon_width_pct))
        horizon_x_var.set(str(initial.horizon_x_pct))
        horizon_y_var.set(str(initial.horizon_y_pct))
        display_dpi = float(initial.display_dpi) if initial.display_dpi else display_dpi
        _update_real_key_info()
        _sync_midi_out()
        _sync_horizon_controls()

    def on_start() -> None:
        label = res_var.get()
        choice = next((c for c in COMMON_RESOLUTIONS if c[0] == label), COMMON_RESOLUTIONS[0])
        if choice[1] is None:
            width, height = native_w, native_h
        elif choice[1] == "custom":
            try:
                width, height = int(custom_w.get()), int(custom_h.get())
            except ValueError:
                messagebox.showerror("Invalid size", "Custom width/height must be integers.")
                return
        else:
            width, height = choice[1]  # type: ignore[misc]

        if width < 320 or height < 240:
            messagebox.showerror("Invalid size", "Resolution must be at least 320×240.")
            return

        try:
            speed = float(speed_var.get())
            if speed <= 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("Invalid speed", "Scroll speed must be a positive number.")
            return

        source = source_var.get()
        midi_port: Optional[str] = None
        midi_file: Optional[str] = None

        if source == "live":
            if not ports:
                messagebox.showerror(
                    "No MIDI ports",
                    "No MIDI input ports were found.\n"
                    "Connect a device, use a virtual MIDI port, or choose Keyboard demo.",
                )
                return
            midi_port = port_var.get()
        elif source == "file":
            midi_file = file_var.get().strip()
            if not midi_file or not Path(midi_file).is_file():
                messagebox.showerror("MIDI file", "Select a valid .mid / .midi file.")
                return
        # source == "keyboard": no extra validation

        midi_out_enabled = bool(midi_out_var.get())
        midi_out_port: Optional[str] = None
        if midi_out_enabled:
            if not out_ports:
                messagebox.showerror(
                    "No MIDI outputs",
                    "No MIDI output ports were found.\n"
                    "Install a virtual MIDI cable (e.g. loopMIDI on Windows), "
                    "create a port, then restart this app.",
                )
                return
            midi_out_port = out_port_var.get()

        perspective = bool(perspective_var.get())
        horizon_mode = horizon_mode_var.get()
        try:
            horizon_x_pct = float(horizon_x_var.get())
            horizon_y_pct = float(horizon_y_var.get())
            horizon_width_pct = float(horizon_width_var.get())
        except ValueError:
            messagebox.showerror(
                "Invalid horizon",
                "Horizon width %, X%, and Y% must be numbers.",
            )
            return
        if perspective and not (5.0 <= horizon_width_pct <= 100.0):
            messagebox.showerror(
                "Invalid horizon",
                "Horizon width % must be between 5 and 100.",
            )
            return
        if perspective and horizon_mode == "custom":
            if not (0.0 <= horizon_x_pct <= 100.0 and 0.0 <= horizon_y_pct <= 90.0):
                messagebox.showerror(
                    "Invalid horizon",
                    "Custom horizon must be X% in 0–100 and Y% in 0–90 (from top).",
                )
                return

        result["value"] = LaunchConfig(
            width=width,
            height=height,
            fullscreen=bool(fullscreen_var.get()),
            source=source,
            midi_port=midi_port,
            midi_file=midi_file,
            scroll_speed=speed,
            perspective=perspective,
            horizon_mode=horizon_mode,
            horizon_x_pct=horizon_x_pct,
            horizon_y_pct=horizon_y_pct,
            horizon_width_pct=horizon_width_pct,
            background_motion=motion_path["value"],
            background_image=image_path["value"],
            show_fps=bool(show_fps_var.get()),
            show_keyboard=bool(show_keyboard_var.get()),
            midi_out_enabled=midi_out_enabled,
            midi_out_port=midi_out_port,
            real_key_size=bool(real_key_var.get()),
            display_dpi=display_dpi,
        )
        _unbind_wheel()
        root.destroy()

    def on_cancel() -> None:
        _unbind_wheel()
        root.destroy()

    btn_row = ttk.Frame(frm)
    btn_row.pack(fill="x", pady=(16, 0))
    ttk.Button(btn_row, text="Cancel", command=on_cancel).pack(side="right")
    ttk.Button(
        btn_row,
        text="Apply" if editing else "Start",
        command=on_start,
    ).pack(side="right", padx=(0, 8))

    root.protocol("WM_DELETE_WINDOW", on_cancel)
    root.mainloop()
    return result["value"]
