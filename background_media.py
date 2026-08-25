"""Play looping video/GIF or show a static image behind the note field."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import pygame

VIDEO_EXTS = {".mp4", ".webm", ".mov", ".mkv", ".avi"}
GIF_EXTS = {".gif"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}


def _cover_blit(
    source: pygame.Surface,
    target: pygame.Surface,
    dest: pygame.Rect,
) -> None:
    """Scale source to cover dest (center-crop), then blit."""
    sw, sh = source.get_size()
    if sw <= 0 or sh <= 0 or dest.width <= 0 or dest.height <= 0:
        return
    scale = max(dest.width / sw, dest.height / sh)
    tw, th = max(1, int(sw * scale)), max(1, int(sh * scale))
    scaled = pygame.transform.smoothscale(source, (tw, th))
    x = dest.x + (dest.width - tw) // 2
    y = dest.y + (dest.height - th) // 2
    target.blit(scaled, (x, y))


class _GifPlayer:
    def __init__(self, path: Path) -> None:
        from PIL import Image

        self._frames: list[tuple[pygame.Surface, float]] = []
        self._index = 0
        self._accum = 0.0
        with Image.open(path) as im:
            n = getattr(im, "n_frames", 1)
            for i in range(n):
                im.seek(i)
                duration_ms = im.info.get("duration", 100)
                duration = max(0.02, float(duration_ms) / 1000.0)
                frame = im.convert("RGB")
                mode, size, data = frame.mode, frame.size, frame.tobytes()
                surf = pygame.image.fromstring(data, size, mode).convert()
                self._frames.append((surf, duration))
        if not self._frames:
            raise RuntimeError(f"No frames in GIF: {path}")

    def update(self, dt: float) -> None:
        if len(self._frames) <= 1:
            return
        self._accum += dt
        while self._accum >= self._frames[self._index][1]:
            self._accum -= self._frames[self._index][1]
            self._index = (self._index + 1) % len(self._frames)

    def surface(self) -> pygame.Surface:
        return self._frames[self._index][0]

    def close(self) -> None:
        self._frames.clear()


class _VideoPlayer:
    def __init__(self, path: Path) -> None:
        import cv2

        self._cv2 = cv2
        self._cap = cv2.VideoCapture(str(path))
        if not self._cap.isOpened():
            raise RuntimeError(f"Could not open video: {path}")
        fps = float(self._cap.get(cv2.CAP_PROP_FPS) or 30.0)
        self._frame_dt = 1.0 / max(1.0, fps)
        self._accum = 0.0
        self._surf: pygame.Surface | None = None
        self._read_frame(force=True)

    def _read_frame(self, force: bool = False) -> None:
        ok, frame = self._cap.read()
        if not ok:
            self._cap.set(self._cv2.CAP_PROP_POS_FRAMES, 0)
            ok, frame = self._cap.read()
            if not ok:
                return
        # BGR -> RGB
        frame = self._cv2.cvtColor(frame, self._cv2.COLOR_BGR2RGB)
        # Swap axes for pygame surfarray (width, height, c)
        frame = frame.swapaxes(0, 1)
        self._surf = pygame.surfarray.make_surface(frame).convert()

    def update(self, dt: float) -> None:
        self._accum += dt
        # Catch up at most a few frames per tick to avoid stalls
        steps = 0
        while self._accum >= self._frame_dt and steps < 3:
            self._accum -= self._frame_dt
            self._read_frame()
            steps += 1

    def surface(self) -> pygame.Surface | None:
        return self._surf

    def close(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None


class BackgroundMedia:
    """Optional motion (video/gif) and/or static image under the playfield."""

    def __init__(
        self,
        motion_path: Optional[str] = None,
        image_path: Optional[str] = None,
        dim: float = 0.55,
    ) -> None:
        self.dim = max(0.0, min(0.9, dim))
        self._motion: _GifPlayer | _VideoPlayer | None = None
        self._image: pygame.Surface | None = None
        self._motion_label = ""
        self._image_label = ""

        if motion_path:
            path = Path(motion_path)
            ext = path.suffix.lower()
            if ext in GIF_EXTS:
                self._motion = _GifPlayer(path)
                self._motion_label = path.name
            elif ext in VIDEO_EXTS:
                self._motion = _VideoPlayer(path)
                self._motion_label = path.name
            else:
                raise RuntimeError(f"Unsupported motion media: {path}")

        if image_path:
            path = Path(image_path)
            if path.suffix.lower() not in IMAGE_EXTS:
                raise RuntimeError(f"Unsupported image: {path}")
            self._image = pygame.image.load(str(path)).convert()
            self._image_label = path.name

    @property
    def active(self) -> bool:
        return self._motion is not None or self._image is not None

    @property
    def label(self) -> str:
        parts = []
        if self._motion_label:
            parts.append(self._motion_label)
        if self._image_label and not self._motion_label:
            parts.append(self._image_label)
        return " · ".join(parts)

    def update(self, dt: float) -> None:
        if self._motion is not None:
            self._motion.update(dt)

    def draw(self, target: pygame.Surface, dest: pygame.Rect) -> bool:
        """Draw media into dest. Returns True if something was drawn."""
        drawn = False
        # Prefer motion; fall back to static image
        if self._motion is not None:
            surf = self._motion.surface()
            if surf is not None:
                _cover_blit(surf, target, dest)
                drawn = True
        elif self._image is not None:
            _cover_blit(self._image, target, dest)
            drawn = True

        if drawn and self.dim > 0:
            overlay = pygame.Surface((dest.width, dest.height), pygame.SRCALPHA)
            alpha = int(255 * self.dim)
            overlay.fill((0, 0, 0, alpha))
            target.blit(overlay, dest.topleft)
        return drawn

    def close(self) -> None:
        if self._motion is not None:
            self._motion.close()
            self._motion = None
        self._image = None
