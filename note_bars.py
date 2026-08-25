"""Rising note bars that grow while held and scroll off after release."""

from __future__ import annotations

import colorsys
import math
import random
from dataclasses import dataclass

import pygame

from perspective import HorizonLine
from piano_layout import KeyGeom

# Fade toward the horizon (depth_t: 0 at hit line, 1 at horizon).
# Soft early decay (high power) keeps notes dense longer; alpha hits 0 before
# the horizon so bars don't pop off at the line.
HORIZON_FADE_K = 4.2
HORIZON_FADE_POWER = 2.4
HORIZON_FADE_END = 0.82  # fully transparent at this fraction of the way to horizon


# Base hues (0–1) per pitch class — warm amber / teal family
_NOTE_HUES = [
    0.09,  # C  amber
    0.05,  # C# orange-red
    0.00,  # D  red
    0.92,  # D# magenta-rose
    0.52,  # E  teal
    0.45,  # F  green-teal
    0.38,  # F# green
    0.28,  # G  yellow-green
    0.18,  # G# gold
    0.12,  # A  amber-gold
    0.07,  # A# orange
    0.03,  # B  warm orange
]


def color_for_note(
    midi_note: int,
    velocity: int = 100,
    *,
    noise_sigma: float = 0.035,
) -> tuple[int, int, int]:
    """Map pitch + velocity to RGB.

    Soft hits (low velocity) -> lighter hues.
    Hard hits (high velocity) -> darker, more saturated hues.
    Gaussian noise jitters hue/saturation/value per note-on.
    """
    hue = _NOTE_HUES[midi_note % 12]
    vel = max(0.0, min(1.0, velocity / 127.0))

    # Soft -> light (high value, lower sat); hard -> dark (low value, richer sat)
    saturation = 0.42 + 0.48 * vel
    value = 0.92 - 0.55 * vel

    # Per-note Gaussian noise on HSV channels
    hue = (hue + random.gauss(0.0, noise_sigma)) % 1.0
    saturation = max(0.15, min(1.0, saturation + random.gauss(0.0, noise_sigma * 1.2)))
    value = max(0.18, min(1.0, value + random.gauss(0.0, noise_sigma * 1.4)))

    r, g, b = colorsys.hsv_to_rgb(hue, saturation, value)
    return (int(r * 255), int(g * 255), int(b * 255))


def _edge_color(color: tuple[int, int, int]) -> tuple[int, int, int]:
    return (
        min(255, color[0] + 40),
        min(255, color[1] + 40),
        min(255, color[2] + 40),
    )


def _horizon_alpha(
    depth_t: float,
    *,
    k: float = HORIZON_FADE_K,
    power: float = HORIZON_FADE_POWER,
    fade_end: float = HORIZON_FADE_END,
) -> int:
    """Opacity: dense near the keys, exponential falloff, 0 before the horizon."""
    t = max(0.0, min(1.0, depth_t))
    if t >= fade_end:
        return 0
    # Normalize so u=1 exactly at fade_end (before horizon)
    u = t / fade_end
    # u^power > 1 keeps early values small → stays denser longer
    return max(0, min(255, int(255.0 * math.exp(-k * (u**power)))))


def _blit_poly_horizon_fade(
    surface: pygame.Surface,
    color: tuple[int, int, int],
    edge: tuple[int, int, int],
    points: list[tuple[float, float]],
    horizon: HorizonLine,
) -> None:
    """Draw one trapezoid with a smooth exponential alpha gradient by screen y."""
    if len(points) < 3:
        return
    int_points = [(int(px), int(py)) for px, py in points]
    xs = [p[0] for p in int_points]
    ys = [p[1] for p in int_points]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    w = max_x - min_x + 1
    h = max_y - min_y + 1
    if w <= 0 or h <= 0:
        return

    tmp = pygame.Surface((w, h), pygame.SRCALPHA)
    local = [(x - min_x, y - min_y) for x, y in int_points]
    pygame.draw.polygon(tmp, (*color, 255), local)
    pygame.draw.polygon(tmp, (*edge, 255), local, width=1)

    # Smooth per-scanline exponential mask (1px rows → no strip rectangles)
    gradient = pygame.Surface((w, h), pygame.SRCALPHA)
    for row in range(h):
        alpha = _horizon_alpha(horizon.depth_t(float(min_y + row)))
        if alpha <= 0:
            continue
        pygame.draw.line(gradient, (255, 255, 255, alpha), (0, row), (w - 1, row))

    tmp.blit(gradient, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    surface.blit(tmp, (min_x, min_y))


@dataclass
class NoteBar:
    midi_note: int
    x: float
    width: float
    # Screen y: smaller is higher. Bottom of bar starts at hit_line_y.
    top: float
    bottom: float
    held: bool
    color: tuple[int, int, int]
    is_black: bool

    def update(self, dt: float, speed: float, hit_line_y: float) -> None:
        """Grow upward while held; after release, translate whole bar upward."""
        dy = speed * dt
        if self.held:
            self.bottom = hit_line_y
            self.top -= dy
        else:
            self.top -= dy
            self.bottom -= dy

    def off_screen(self, horizon: HorizonLine | None = None) -> bool:
        if horizon is None:
            return self.bottom < 0
        # Gone once the whole bar has crossed (or nearly crossed) the horizon
        return self.bottom <= horizon.y + 1.0

    def draw(self, surface: pygame.Surface, horizon: HorizonLine | None = None) -> None:
        height = self.bottom - self.top
        if height <= 0:
            return

        if horizon is None:
            rect = pygame.Rect(
                int(self.x), int(self.top), max(1, int(self.width)), int(height)
            )
            pygame.draw.rect(surface, self.color, rect)
            pygame.draw.rect(surface, _edge_color(self.color), rect, width=1)
            return

        # Clip to just below the horizon so trapezoids don't invert
        top = max(self.top, horizon.y + 0.5)
        bottom = self.bottom
        if bottom - top <= 0.5:
            return

        left = self.x
        right = self.x + self.width
        points = [
            horizon.project_point(left, bottom),
            horizon.project_point(right, bottom),
            horizon.project_point(right, top),
            horizon.project_point(left, top),
        ]
        _blit_poly_horizon_fade(
            surface,
            self.color,
            _edge_color(self.color),
            points,
            horizon,
        )


class NoteBarManager:
    def __init__(self, layout: dict[int, KeyGeom], speed: float = 280.0) -> None:
        self.layout = layout
        self.speed = speed
        self.bars: list[NoteBar] = []
        # Active note -> bar still growing
        self._active: dict[int, NoteBar] = {}
        self.horizon: HorizonLine | None = None

    def note_on(
        self,
        midi_note: int,
        velocity: int,
        hit_line_y: float,
        color: tuple[int, int, int] | None = None,
    ) -> None:
        if midi_note in self._active:
            # Retrigger: release previous then start new
            self.note_off(midi_note)
        geom = self.layout.get(midi_note)
        if geom is None:
            return
        # Slight inset so bars don't bleed into neighbors
        inset = 1.5 if not geom.is_black else 0.5
        bar = NoteBar(
            midi_note=midi_note,
            x=geom.x + inset,
            width=max(1.0, geom.width - inset * 2),
            top=hit_line_y,
            bottom=hit_line_y,
            held=True,
            color=color if color is not None else color_for_note(midi_note, velocity),
            is_black=geom.is_black,
        )
        self.bars.append(bar)
        self._active[midi_note] = bar

    def note_off(self, midi_note: int) -> None:
        bar = self._active.pop(midi_note, None)
        if bar is not None:
            bar.held = False

    def relayout(self, layout: dict[int, KeyGeom]) -> None:
        """Update bar x/width after the keyboard window pans (real-size mode)."""
        self.layout = layout
        for bar in self.bars:
            geom = layout.get(bar.midi_note)
            if geom is None:
                continue
            inset = 1.5 if not geom.is_black else 0.5
            bar.x = geom.x + inset
            bar.width = max(1.0, geom.width - inset * 2)
            bar.is_black = geom.is_black

    def update(self, dt: float, hit_line_y: float) -> None:
        for bar in self.bars:
            bar.update(dt, self.speed, hit_line_y)
        self.bars = [b for b in self.bars if not b.off_screen(self.horizon)]

    def draw(self, surface: pygame.Surface) -> None:
        horizon = self.horizon
        # Far bars first so nearer notes occlude correctly under perspective
        ordered = sorted(self.bars, key=lambda b: b.bottom)
        whites = [b for b in ordered if not b.is_black]
        blacks = [b for b in ordered if b.is_black]
        for bar in whites:
            bar.draw(surface, horizon)
        for bar in blacks:
            bar.draw(surface, horizon)
