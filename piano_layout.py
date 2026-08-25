"""88-key piano geometry: MIDI note -> screen x/width."""

from __future__ import annotations

from dataclasses import dataclass

# Standard acoustic piano range
LOWEST_NOTE = 21  # A0
HIGHEST_NOTE = 108  # C8

WHITE_NOTES = {0, 2, 4, 5, 7, 9, 11}  # C D E F G A B (pitch class)

# Modern acoustic piano (~164–165 mm octave → ~23.5 mm white key)
WHITE_KEY_WIDTH_MM = 23.5
BLACK_KEY_WIDTH_MM = 14.0
# Center the visible window around middle C when the full keyboard doesn't fit
CENTER_NOTE = 60  # C4


@dataclass(frozen=True)
class KeyGeom:
    midi_note: int
    is_black: bool
    x: float
    width: float
    # Black keys sit on top of white keys; white_index used for coloring groups
    white_index: int


def is_black_key(midi_note: int) -> bool:
    return (midi_note % 12) not in WHITE_NOTES


def white_key_count(low: int = LOWEST_NOTE, high: int = HIGHEST_NOTE) -> int:
    return sum(1 for n in range(low, high + 1) if not is_black_key(n))


def mm_to_pixels(mm: float, dpi: float) -> float:
    return mm * (dpi / 25.4)


def detect_display_dpi(fallback: float = 96.0) -> float:
    """Best-effort physical DPI for the current display (Windows-aware)."""
    try:
        import ctypes

        # Prefer per-monitor DPI when available (Win10+)
        user32 = ctypes.windll.user32
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass
        hdc = user32.GetDC(0)
        try:
            dpi = int(ctypes.windll.gdi32.GetDeviceCaps(hdc, 88))  # LOGPIXELSX
        finally:
            user32.ReleaseDC(0, hdc)
        if dpi >= 72:
            return float(dpi)
    except Exception:
        pass
    return max(72.0, float(fallback))


def white_keys_in_range(low: int = LOWEST_NOTE, high: int = HIGHEST_NOTE) -> list[int]:
    return [n for n in range(low, high + 1) if not is_black_key(n)]


def visible_note_range_for_width(
    screen_width: float,
    white_key_px: float,
    *,
    low: int = LOWEST_NOTE,
    high: int = HIGHEST_NOTE,
    center_note: int = CENTER_NOTE,
) -> tuple[int, int, int]:
    """
    Pick a contiguous MIDI range centered on center_note that fits on screen.

    Returns (low_note, high_note, white_key_count).
    """
    whites = white_keys_in_range(low, high)
    if not whites or white_key_px <= 1:
        return low, high, len(whites)

    max_whites = max(1, int(screen_width // white_key_px))
    if max_whites >= len(whites):
        return low, high, len(whites)

    # Index of white key nearest the desired center
    center_idx = min(range(len(whites)), key=lambda i: abs(whites[i] - center_note))
    half = max_whites // 2
    start = center_idx - half
    end = start + max_whites  # exclusive
    if start < 0:
        start = 0
        end = max_whites
    if end > len(whites):
        end = len(whites)
        start = end - max_whites

    vis_whites = whites[start:end]
    return vis_whites[0], vis_whites[-1], len(vis_whites)


def build_piano_layout(
    keyboard_width: float,
    low: int = LOWEST_NOTE,
    high: int = HIGHEST_NOTE,
    black_width_ratio: float = 0.58,
    x_offset: float = 0.0,
) -> dict[int, KeyGeom]:
    """Map each MIDI note in range to x/width within the keyboard span."""
    whites = white_keys_in_range(low, high)
    if not whites:
        return {}

    white_w = keyboard_width / len(whites)
    black_w = white_w * black_width_ratio

    layout: dict[int, KeyGeom] = {}
    for i, note in enumerate(whites):
        layout[note] = KeyGeom(
            midi_note=note,
            is_black=False,
            x=x_offset + i * white_w,
            width=white_w,
            white_index=i,
        )

    # Black keys: centered in the gap between neighboring white keys
    for note in range(low, high + 1):
        if not is_black_key(note):
            continue
        left = note - 1
        right = note + 1
        if left not in layout or right not in layout:
            nearest_white = note - 1
            while nearest_white >= low and is_black_key(nearest_white):
                nearest_white -= 1
            if nearest_white not in layout:
                continue
            wx = layout[nearest_white].x + layout[nearest_white].width * 0.65
            layout[note] = KeyGeom(
                midi_note=note,
                is_black=True,
                x=wx - black_w / 2,
                width=black_w,
                white_index=layout[nearest_white].white_index,
            )
            continue

        gap_center = layout[left].x + layout[left].width
        layout[note] = KeyGeom(
            midi_note=note,
            is_black=True,
            x=gap_center - black_w / 2,
            width=black_w,
            white_index=layout[left].white_index,
        )

    return layout


def build_real_size_layout(
    screen_width: float,
    dpi: float,
    *,
    low: int = LOWEST_NOTE,
    high: int = HIGHEST_NOTE,
    center_note: int = CENTER_NOTE,
) -> tuple[dict[int, KeyGeom], int, int, float]:
    """
    Layout keys at real-world widths, centered on screen.

    Returns (layout, low_note, high_note, white_key_px).
    """
    dpi = max(72.0, float(dpi))
    white_px = mm_to_pixels(WHITE_KEY_WIDTH_MM, dpi)
    black_ratio = BLACK_KEY_WIDTH_MM / WHITE_KEY_WIDTH_MM

    note_low, note_high, n_white = visible_note_range_for_width(
        screen_width, white_px, low=low, high=high, center_note=center_note
    )
    keyboard_width = n_white * white_px
    x_offset = max(0.0, (screen_width - keyboard_width) * 0.5)
    layout = build_piano_layout(
        keyboard_width,
        note_low,
        note_high,
        black_width_ratio=black_ratio,
        x_offset=x_offset,
    )
    return layout, note_low, note_high, white_px


def estimate_real_size_fit(
    screen_width: float,
    dpi: float,
) -> tuple[int, int, bool]:
    """Return (visible_white_keys, total_white_keys, fits_full_piano)."""
    white_px = mm_to_pixels(WHITE_KEY_WIDTH_MM, max(72.0, dpi))
    total = white_key_count()
    visible = min(total, max(1, int(screen_width // white_px)))
    return visible, total, visible >= total


def midi_note_name(midi_note: int) -> str:
    names = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
    name = names[midi_note % 12]
    octave = (midi_note // 12) - 1
    return f"{name}{octave}"


def midi_to_freq(midi_note: int) -> float:
    """A4 (MIDI 69) = 440 Hz."""
    return 440.0 * (2.0 ** ((midi_note - 69) / 12.0))
