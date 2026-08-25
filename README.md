<<<<<<< HEAD
# Piano Visualizer

Live (or recorded) MIDI rising-bar visualizer. Press a key and a colored bar grows upward at the width of that piano key; when you release, the bar keeps scrolling up at the same speed until it leaves the screen.

## Requirements

- Python 3.10+
- A MIDI keyboard / controller, or a virtual MIDI port
- Windows, macOS, or Linux

## Install

```bash
pip install -r requirements.txt
```

## Run

```bash
python piano_visualizer.py
```

A setup window appears first:

1. **Resolution** — native monitor size, common presets, or custom W×H  
2. **Fullscreen** — optional borderless / fullscreen output  
3. **MIDI source** — live input port, a `.mid` file, or computer-keyboard demo  
4. **MIDI out (VST)** — optional; forward every played note to a MIDI output port so a DAW/VST host can sound them  
5. **Scroll speed** — vertical pixels per second  
6. **Horizon perspective** — optional; notes taper toward a horizon *line* (default ~48% screen width) instead of a point, which avoids a speed-up look. Customize width %, or set a custom center X%/Y%  
7. **Background video / GIF** — opens a browser of Wallpaper Engine workshop wallpapers (playable `.mp4` / `.gif` with previews), or browse manually  
8. **Background image** — optional static image (manual file pick). Ignored if a video/GIF is also set  
9. **Show FPS** — optional top-left framerate readout  
10. **Show piano keyboard** — uncheck to hide the keyboard strip; notes rise from the bottom of the screen  
11. **Real piano key size** — optional; white keys ≈ 23.5 mm using your monitor DPI. If the full 88-key span doesn’t fit (needs roughly a 56″ 16:9 display), only a window of keys is shown and it **pans to follow** notes you play  

### Hearing notes through a VST

This app does not host VST plugins directly. Instead it sends MIDI out to a port your DAW (or a VST host) listens on:

1. Install a virtual MIDI cable (e.g. [loopMIDI](https://www.tobias-erichsen.de/software/loopmidi.html) on Windows) and create a port.  
2. In the visualizer setup, enable **Send notes to MIDI out** and select that port.  
3. In your DAW, set the track/VST MIDI input to the same virtual port and arm monitoring.  
4. Play via live MIDI, a MIDI file, or the keyboard demo — notes visualize here and sound in the VST.  
5. Sustain / soft / sostenuto pedals (and other CC) from a live controller or MIDI file are forwarded on that same MIDI out.

Controls in the visualizer:

| Key | Action        |
|-----|---------------|
| Esc | Quit          |
| F11 | Toggle fullscreen |
| F1 | Toggle top-left HUD / info |
| F2 | Open settings (edit while running) |
| A–K row | Keyboard demo notes (C4–C5) |

## How it works

- MIDI note numbers map to an 88-key piano layout (A0–C8). White and black keys get different widths so each bar matches its key.
- While a note is held, the bar’s bottom stays on the hit line above the keyboard and the top rises.
- On note-off, growth stops; the whole bar continues upward at the same speed until it scrolls off the top.

## Build a Windows executable

```bash
pip install -r requirements.txt
python build_exe.py
```

The binary is written to `dist/PianoVisualizer.exe`.

## Troubleshooting

- **No MIDI ports found** — plug in the controller, install its driver, or use a virtual MIDI cable (e.g. loopMIDI on Windows). Restart the app after connecting.
- **Bars don’t appear** — confirm the selected port is receiving notes (check your DAW or MIDI monitor). Only notes in the piano range A0–C8 are drawn.
- Live MIDI uses `pygame.midi` (no native MIDI compiler required). File playback uses `mido`.
=======

>>>>>>> 99e9aa592678927861085c7ad4b061682755fad3
