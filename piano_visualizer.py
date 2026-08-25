#!/usr/bin/env python3
"""
Piano Visualizer — rising-bar MIDI visualizer.

Run:
    python piano_visualizer.py

Build a Windows executable:
    python build_exe.py
"""

from __future__ import annotations

import sys


def main() -> int:
    # Import after potential PyInstaller path setup
    from startup_dialog import prompt_launch_config
    from visualizer import run_visualizer

    config = prompt_launch_config()
    if config is None:
        return 0
    run_visualizer(config)
    return 0


if __name__ == "__main__":
    sys.exit(main())
