#!/usr/bin/env python3
"""Build a standalone Windows .exe with PyInstaller."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def main() -> int:
    root = Path(__file__).resolve().parent
    entry = root / "piano_visualizer.py"
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name",
        "PianoVisualizer",
        "--hidden-import",
        "pygame.midi",
        "--hidden-import",
        "cv2",
        "--hidden-import",
        "PIL",
        str(entry),
    ]
    print("Running:", " ".join(cmd))
    return subprocess.call(cmd, cwd=root)


if __name__ == "__main__":
    raise SystemExit(main())
