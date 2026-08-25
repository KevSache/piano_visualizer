"""Horizon-line perspective: playfield tapers to a segment, not a point."""

from __future__ import annotations

from dataclasses import dataclass

# Default far-edge width as a fraction of the near (keyboard) width.
# Wide enough that notes don't collapse to a point (which reads as speeding up).
DEFAULT_HORIZON_WIDTH_PCT = 48.0


@dataclass(frozen=True)
class HorizonLine:
    """Perspective frustum that shrinks toward a horizontal segment."""

    # Horizon segment center and half-extent in screen pixels
    x: float
    y: float
    width: float
    hit_line_y: float
    screen_width: float

    @property
    def left(self) -> float:
        return self.x - self.width * 0.5

    @property
    def right(self) -> float:
        return self.x + self.width * 0.5

    @property
    def far_scale(self) -> float:
        if self.screen_width <= 1e-6:
            return 1.0
        return max(0.05, min(1.0, self.width / self.screen_width))

    def depth_t(self, y: float) -> float:
        """0 at the hit line (near), 1 at the horizon (far)."""
        denom = self.hit_line_y - self.y
        if denom <= 1e-6:
            return 0.0
        if y >= self.hit_line_y:
            return 0.0
        if y <= self.y:
            return 1.0
        return (self.hit_line_y - y) / denom

    def scale_at(self, y: float) -> float:
        """Width scale: 1.0 near the keyboard, far_scale at the horizon."""
        t = self.depth_t(y)
        return 1.0 + (self.far_scale - 1.0) * t

    def _edges_at(self, y: float) -> tuple[float, float]:
        t = self.depth_t(y)
        left = 0.0 + (self.left - 0.0) * t
        right = self.screen_width + (self.right - self.screen_width) * t
        return left, right

    def project_x(self, x: float, y: float) -> float:
        left, right = self._edges_at(y)
        if self.screen_width <= 1e-6:
            return x
        return left + (x / self.screen_width) * (right - left)

    def project_y(self, y: float) -> float:
        return max(y, self.y + 0.5)

    def project_point(self, x: float, y: float) -> tuple[float, float]:
        py = self.project_y(y)
        return self.project_x(x, py), py


def default_ground_horizon(width: float, hit_line_y: float) -> tuple[float, float]:
    """Centered horizon above the keyboard — ground-plane look."""
    return width * 0.5, max(8.0, hit_line_y * 0.12)


def resolve_horizon(
    *,
    enabled: bool,
    mode: str,
    width: float,
    height: float,
    hit_line_y: float,
    x_pct: float,
    y_pct: float,
    width_pct: float,
) -> HorizonLine | None:
    if not enabled:
        return None

    if mode == "custom":
        hx = width * (x_pct / 100.0)
        hy = height * (y_pct / 100.0)
    else:
        hx, hy = default_ground_horizon(width, hit_line_y)

    max_y = hit_line_y - 24.0
    hy = min(max(4.0, hy), max_y)
    # Width is always user-configurable; default mode only fixes position
    hw_pct = max(5.0, min(100.0, width_pct))
    hw = width * (hw_pct / 100.0)

    return HorizonLine(
        x=hx,
        y=hy,
        width=hw,
        hit_line_y=hit_line_y,
        screen_width=width,
    )
