"""Locate Wallpaper Engine workshop folders and list playable backgrounds."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

VIDEO_EXTS = {".mp4", ".webm", ".mov", ".mkv", ".avi"}
GIF_EXTS = {".gif"}
MEDIA_EXTS = VIDEO_EXTS | GIF_EXTS
PREVIEW_NAMES = ("preview.gif", "preview.jpg", "preview.jpeg", "preview.png", "preview.webp")


@dataclass(frozen=True)
class WorkshopMedia:
    title: str
    media_path: Path
    preview_path: Path | None
    source: str  # "wallpaper_engine" | "manual"
    workshop_id: str | None = None
    media_kind: str = "video"  # "video" | "gif"

    @property
    def label(self) -> str:
        kind = self.media_kind.upper()
        if self.workshop_id:
            return f"{self.title}  [{kind}]"
        return f"{self.title}  [{kind}]"


def find_workshop_roots() -> list[Path]:
    """Common Steam + Wallpaper Engine workshop content locations."""
    candidates = [
        Path(r"C:\Program Files (x86)\Steam\steamapps\workshop\content\431960"),
        Path(r"C:\Program Files\Steam\steamapps\workshop\content\431960"),
        Path(r"D:\SteamLibrary\steamapps\workshop\content\431960"),
        Path(r"E:\SteamLibrary\steamapps\workshop\content\431960"),
        Path.home() / "SteamLibrary" / "steamapps" / "workshop" / "content" / "431960",
    ]
    # Also scan other drive letters for SteamLibrary workshop path
    for letter in "CDEFGHI":
        candidates.append(
            Path(f"{letter}:/SteamLibrary/steamapps/workshop/content/431960")
        )
        candidates.append(
            Path(f"{letter}:/Steam/steamapps/workshop/content/431960")
        )

    found: list[Path] = []
    seen: set[Path] = set()
    for path in candidates:
        try:
            resolved = path.resolve()
        except OSError:
            continue
        if resolved in seen or not resolved.is_dir():
            continue
        seen.add(resolved)
        found.append(resolved)
    return found


def _read_project(folder: Path) -> dict | None:
    project = folder / "project.json"
    if not project.is_file():
        return None
    try:
        return json.loads(project.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError):
        return None


def _find_preview(folder: Path) -> Path | None:
    for name in PREVIEW_NAMES:
        candidate = folder / name
        if candidate.is_file():
            return candidate
    # Fallback: any image in folder
    for ext in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
        for path in folder.glob(f"*{ext}"):
            if path.name.lower().startswith("preview"):
                return path
    return None


def _is_preview_media(path: Path) -> bool:
    return path.name.lower().startswith("preview.")


def _classify(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in GIF_EXTS:
        return "gif"
    return "video"


def _media_from_project(folder: Path, data: dict) -> Path | None:
    """Resolve the playable file from project.json when possible."""
    wtype = str(data.get("type", "")).lower()
    file_field = data.get("file")
    if isinstance(file_field, str) and file_field:
        candidate = folder / file_field
        if candidate.is_file() and candidate.suffix.lower() in MEDIA_EXTS:
            return candidate

    if wtype == "video":
        # Prefer non-preview video files
        videos = [
            p
            for p in folder.iterdir()
            if p.is_file() and p.suffix.lower() in VIDEO_EXTS and not _is_preview_media(p)
        ]
        if videos:
            return max(videos, key=lambda p: p.stat().st_size)

    return None


def _media_from_folder(folder: Path) -> Path | None:
    """Fallback: largest non-preview playable media in the folder."""
    media = [
        p
        for p in folder.iterdir()
        if p.is_file() and p.suffix.lower() in MEDIA_EXTS and not _is_preview_media(p)
    ]
    if not media:
        return None
    return max(media, key=lambda p: p.stat().st_size)


def scan_workshop_media(roots: list[Path] | None = None) -> list[WorkshopMedia]:
    """Return viable video/gif backgrounds found under Wallpaper Engine workshop dirs."""
    roots = roots if roots is not None else find_workshop_roots()
    results: list[WorkshopMedia] = []
    seen_media: set[Path] = set()

    for root in roots:
        try:
            children = sorted(root.iterdir(), key=lambda p: p.name)
        except OSError:
            continue

        for folder in children:
            if not folder.is_dir():
                continue
            data = _read_project(folder)
            media: Path | None = None
            title = folder.name

            if data is not None:
                title = str(data.get("title") or title)
                wtype = str(data.get("type", "")).lower()
                # Scene / web packages are not directly playable
                if wtype in {"scene", "web"}:
                    # Still allow if a real non-preview video/gif sits beside the scene
                    media = _media_from_folder(folder)
                else:
                    media = _media_from_project(folder, data) or _media_from_folder(folder)
            else:
                media = _media_from_folder(folder)

            if media is None:
                continue
            try:
                resolved = media.resolve()
            except OSError:
                continue
            if resolved in seen_media:
                continue
            seen_media.add(resolved)

            results.append(
                WorkshopMedia(
                    title=title,
                    media_path=resolved,
                    preview_path=_find_preview(folder),
                    source="wallpaper_engine",
                    workshop_id=folder.name,
                    media_kind=_classify(resolved),
                )
            )

    results.sort(key=lambda m: m.title.lower())
    return results


def workshop_media_from_path(path: str | Path) -> WorkshopMedia | None:
    """Wrap a user-picked video/gif as WorkshopMedia."""
    media = Path(path)
    if not media.is_file() or media.suffix.lower() not in MEDIA_EXTS:
        return None
    return WorkshopMedia(
        title=media.stem,
        media_path=media.resolve(),
        preview_path=media if media.suffix.lower() in GIF_EXTS else None,
        source="manual",
        workshop_id=None,
        media_kind=_classify(media),
    )
