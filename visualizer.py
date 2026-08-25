"""Pygame render loop: piano keyboard + rising MIDI note bars."""

from __future__ import annotations

import queue
from typing import Optional

import pygame

from background_media import BackgroundMedia
from midi_input import LiveMidiListener, MidiFilePlayer, MidiNoteOut
from note_bars import NoteBarManager, color_for_note
from perspective import resolve_horizon
from piano_layout import (
    CENTER_NOTE,
    HIGHEST_NOTE,
    LOWEST_NOTE,
    build_piano_layout,
    build_real_size_layout,
    detect_display_dpi,
    midi_note_name,
)
from startup_dialog import LaunchConfig, prompt_launch_config


# Event queue payloads from MIDI thread: (note, velocity, is_on)
MidiEvent = tuple[int, int, bool]
# Control-change queue: (controller, value) — sustain=64, etc.
CcEvent = tuple[int, int]

# Computer-keyboard demo: one octave starting at C4 (MIDI 60)
_KEY_TO_NOTE = {
    pygame.K_a: 60,  # C
    pygame.K_w: 61,  # C#
    pygame.K_s: 62,  # D
    pygame.K_e: 63,  # D#
    pygame.K_d: 64,  # E
    pygame.K_f: 65,  # F
    pygame.K_t: 66,  # F#
    pygame.K_g: 67,  # G
    pygame.K_y: 68,  # G#
    pygame.K_h: 69,  # A
    pygame.K_u: 70,  # A#
    pygame.K_j: 71,  # B
    pygame.K_k: 72,  # C5
}


class PianoVisualizer:
    def __init__(self, config: LaunchConfig) -> None:
        self.config = config
        self.events: queue.Queue[MidiEvent] = queue.Queue()
        self.cc_events: queue.Queue[CcEvent] = queue.Queue()
        self.listener: Optional[LiveMidiListener] = None
        self.player: Optional[MidiFilePlayer] = None
        self.midi_out: Optional[MidiNoteOut] = None
        self.sustain_down = False

        pygame.init()
        flags = pygame.FULLSCREEN if config.fullscreen else 0
        self.screen = pygame.display.set_mode((config.width, config.height), flags)
        pygame.display.set_caption("Piano Visualizer")
        self.clock = pygame.time.Clock()
        self.font = pygame.font.SysFont("segoeui", 18)
        self.small_font = pygame.font.SysFont("segoeui", 14)

        self.width, self.height = self.screen.get_size()
        # Prefer the DPI of the display actually driving the pygame window
        if config.real_key_size:
            self.config.display_dpi = detect_display_dpi(config.display_dpi)
        self._apply_geometry()
        self.note_low = LOWEST_NOTE
        self.note_high = HIGHEST_NOTE
        self._view_center_note = CENTER_NOTE
        self.layout = self._build_layout()
        self.bars = NoteBarManager(self.layout, speed=config.scroll_speed)
        # note -> color frozen at note-on (matches bar; avoids noise flicker)
        self.active_keys: dict[int, tuple[int, int, int]] = {}
        self.running = True
        self.background: BackgroundMedia | None = None
        if config.background_motion or config.background_image:
            try:
                self.background = BackgroundMedia(
                    motion_path=config.background_motion,
                    image_path=config.background_image,
                    dim=0.55,
                )
            except Exception as exc:
                print(f"Background media failed to load: {exc}")
                self.background = None
        self._fps = 0.0
        self._fps_accum = 0.0
        self._fps_frames = 0
        self.show_hud = True
        self._settings_open = False
        self._refresh_horizon()

    def _apply_geometry(self) -> None:
        """Keyboard strip vs full-bleed notes from the bottom edge."""
        if self.config.show_keyboard:
            self.keyboard_height = max(90, int(self.height * 0.14))
            self.hit_line_y = self.height - self.keyboard_height
        else:
            self.keyboard_height = 0
            self.hit_line_y = self.height

    def _build_layout(self):
        if self.config.real_key_size:
            layout, low, high, _white_px = build_real_size_layout(
                float(self.width),
                self.config.display_dpi,
                center_note=self._view_center_note,
            )
            self.note_low, self.note_high = low, high
            return layout
        self.note_low, self.note_high = LOWEST_NOTE, HIGHEST_NOTE
        return build_piano_layout(float(self.width), LOWEST_NOTE, HIGHEST_NOTE)

    def _ensure_note_visible(self, note: int) -> None:
        """Pan the real-size keyboard window so the played note is on-screen."""
        if not self.config.real_key_size:
            return
        if note < LOWEST_NOTE or note > HIGHEST_NOTE:
            return
        if note in self.layout:
            return
        self._view_center_note = note
        self.layout = self._build_layout()
        self.bars.relayout(self.layout)

    def _refresh_horizon(self) -> None:
        self.bars.horizon = resolve_horizon(
            enabled=self.config.perspective,
            mode=self.config.horizon_mode,
            width=float(self.width),
            height=float(self.height),
            hit_line_y=float(self.hit_line_y),
            x_pct=self.config.horizon_x_pct,
            y_pct=self.config.horizon_y_pct,
            width_pct=self.config.horizon_width_pct,
        )

    def _on_midi(self, note: int, velocity: int, is_on: bool) -> None:
        self.events.put((note, velocity, is_on))

    def _on_cc(self, control: int, value: int) -> None:
        self.cc_events.put((control, value))

    def start_midi(self) -> None:
        if self.config.midi_out_enabled and self.config.midi_out_port:
            try:
                self.midi_out = MidiNoteOut(self.config.midi_out_port)
                self.midi_out.start()
            except Exception as exc:
                print(f"MIDI output failed to open: {exc}")
                self.midi_out = None

        if self.config.source == "live":
            assert self.config.midi_port is not None
            self.listener = LiveMidiListener(
                self.config.midi_port, self._on_midi, on_cc=self._on_cc
            )
            self.listener.start()
        elif self.config.source == "file":
            assert self.config.midi_file is not None
            self.player = MidiFilePlayer(
                self.config.midi_file, self._on_midi, on_cc=self._on_cc
            )
            self.player.start()
        # keyboard demo: handled in the event loop

    def stop_midi(self) -> None:
        if self.listener:
            self.listener.stop()
        if self.player:
            self.player.stop()
        if self.midi_out:
            self.midi_out.stop()
            self.midi_out = None

    def _poll_midi(self) -> None:
        if self.listener:
            self.listener.poll()
        if self.player:
            self.player.poll()

    def _drain_events(self) -> None:
        while True:
            try:
                note, velocity, is_on = self.events.get_nowait()
            except queue.Empty:
                break
            if is_on:
                self._ensure_note_visible(note)
                color = color_for_note(note, velocity)
                self.active_keys[note] = color
                self.bars.note_on(note, velocity, float(self.hit_line_y), color=color)
            else:
                self.active_keys.pop(note, None)
                self.bars.note_off(note)
            if self.midi_out is not None:
                self.midi_out.send(note, velocity, is_on)

        while True:
            try:
                control, value = self.cc_events.get_nowait()
            except queue.Empty:
                break
            if control == 64:
                self.sustain_down = value >= 64
            if self.midi_out is not None:
                self.midi_out.control_change(control, value)

    def _draw_background(self) -> None:
        play_h = self.hit_line_y if self.config.show_keyboard else self.height
        play_rect = pygame.Rect(0, 0, self.width, play_h)
        drew_media = False
        if self.background is not None:
            drew_media = self.background.draw(self.screen, play_rect)

        if not drew_media:
            # Soft vertical gradient (charcoal → deep teal), not flat
            for y in range(play_h):
                t = y / max(1, play_h - 1)
                r = int(18 + (28 - 18) * t)
                g = int(22 + (42 - 22) * t)
                b = int(28 + (48 - 28) * t)
                pygame.draw.line(self.screen, (r, g, b), (0, y), (self.width, y))

        # Hit line only when the keyboard is shown
        if self.config.show_keyboard:
            pygame.draw.line(
                self.screen,
                (210, 180, 120),
                (0, self.hit_line_y),
                (self.width, self.hit_line_y),
                2,
            )

    def _draw_keyboard(self) -> None:
        if not self.config.show_keyboard or self.keyboard_height <= 0:
            return
        ky = self.hit_line_y
        kh = self.keyboard_height
        black_h = int(kh * 0.62)

        # Side margins when real-size keyboard is narrower than the screen
        pygame.draw.rect(self.screen, (22, 22, 26), (0, ky, self.width, kh))

        # White keys first
        for note, geom in self.layout.items():
            if geom.is_black:
                continue
            fill = self.active_keys.get(note, (245, 240, 230))
            rect = pygame.Rect(int(geom.x), ky, max(1, int(geom.width)), kh)
            pygame.draw.rect(self.screen, fill, rect)
            pygame.draw.rect(self.screen, (40, 40, 40), rect, 1)
            # Octave markers on C
            if note % 12 == 0:
                label = self.small_font.render(midi_note_name(note), True, (90, 90, 90))
                self.screen.blit(
                    label,
                    (rect.x + 3, rect.bottom - label.get_height() - 4),
                )

        # Black keys
        for note, geom in self.layout.items():
            if not geom.is_black:
                continue
            fill = self.active_keys.get(note, (28, 28, 32))
            rect = pygame.Rect(int(geom.x), ky, max(1, int(geom.width)), black_h)
            pygame.draw.rect(self.screen, fill, rect)
            pygame.draw.rect(self.screen, (10, 10, 10), rect, 1)

    def _draw_hud(self) -> None:
        if not self.show_hud:
            return
        if self.config.source == "live":
            src = f"Live: {self.config.midi_port}"
        elif self.config.source == "file":
            src = f"File: {self.config.midi_file}"
        else:
            src = "Keyboard demo: A W S E D F T G Y H U J K  (C4–C5)"
        if self.bars.horizon is None:
            persp_label = "perspective off"
        elif self.config.horizon_mode == "custom":
            persp_label = (
                f"horizon {self.config.horizon_width_pct:.0f}% @ "
                f"({self.config.horizon_x_pct:.0f}%, {self.config.horizon_y_pct:.0f}%)"
            )
        else:
            persp_label = f"horizon {self.config.horizon_width_pct:.0f}% wide"
        bg = (
            f"bg: {self.background.label}"
            if self.background is not None and self.background.active
            else "bg: default"
        )
        if self.midi_out is not None:
            out_label = f"MIDI out: {self.config.midi_out_port}"
        elif self.config.midi_out_enabled:
            out_label = "MIDI out: failed to open"
        else:
            out_label = "MIDI out: off"
        if self.config.real_key_size:
            keys_label = (
                f"keys: real size · {midi_note_name(self.note_low)}–"
                f"{midi_note_name(self.note_high)} @ {self.config.display_dpi:.0f} DPI"
            )
        else:
            keys_label = "keys: fit screen (full 88)"
        lines: list[tuple[str, tuple[int, int, int]]] = []
        if self.config.show_fps:
            lines.append((f"{self._fps:.0f} FPS", (230, 220, 160)))
        lines.extend(
            [
                (
                    "Esc quit  |  F11 fullscreen  |  F1 HUD  |  F2 settings",
                    (200, 200, 190),
                ),
                (src, (200, 200, 190)),
                (
                    f"{self.width}×{self.height}  ·  speed {self.config.scroll_speed:.0f} px/s  ·  {persp_label}",
                    (200, 200, 190),
                ),
                (bg, (200, 200, 190)),
                (out_label, (200, 200, 190)),
                (keys_label, (200, 200, 190)),
            ]
        )
        y = 10
        for text, color in lines:
            surf = self.font.render(text, True, color)
            shadow = self.font.render(text, True, (0, 0, 0))
            self.screen.blit(shadow, (12, y + 1))
            self.screen.blit(surf, (11, y))
            y += 22

    def _toggle_fullscreen(self) -> None:
        self.config.fullscreen = not self.config.fullscreen
        self._apply_display()

    def _apply_display(self) -> None:
        flags = pygame.FULLSCREEN if self.config.fullscreen else 0
        self.screen = pygame.display.set_mode(
            (self.config.width, self.config.height), flags
        )
        self.width, self.height = self.screen.get_size()
        self._apply_geometry()
        if self.config.real_key_size:
            self.config.display_dpi = detect_display_dpi(self.config.display_dpi)
        self.layout = self._build_layout()
        self.bars.relayout(self.layout)
        self._refresh_horizon()

    def _reload_background(self) -> None:
        if self.background is not None:
            self.background.close()
            self.background = None
        if self.config.background_motion or self.config.background_image:
            try:
                self.background = BackgroundMedia(
                    motion_path=self.config.background_motion,
                    image_path=self.config.background_image,
                    dim=0.55,
                )
            except Exception as exc:
                print(f"Background media failed to load: {exc}")
                self.background = None

    def apply_config(self, new: LaunchConfig) -> None:
        """Hot-apply settings from the in-session settings dialog."""
        old = self.config
        midi_changed = (
            new.source != old.source
            or new.midi_port != old.midi_port
            or new.midi_file != old.midi_file
            or new.midi_out_enabled != old.midi_out_enabled
            or new.midi_out_port != old.midi_out_port
        )
        display_changed = (
            new.width != old.width
            or new.height != old.height
            or new.fullscreen != old.fullscreen
        )
        bg_changed = (
            new.background_motion != old.background_motion
            or new.background_image != old.background_image
        )
        layout_changed = (
            display_changed
            or new.real_key_size != old.real_key_size
            or new.show_keyboard != old.show_keyboard
            or abs(new.display_dpi - old.display_dpi) > 0.01
        )

        self.config = new
        self.bars.speed = new.scroll_speed

        if display_changed or layout_changed:
            self._apply_display()
        else:
            self._apply_geometry()
            self._refresh_horizon()

        # Horizon / perspective may change without a layout rebuild
        if not layout_changed:
            self._refresh_horizon()

        if bg_changed:
            self._reload_background()

        if midi_changed:
            self.stop_midi()
            # Release held keys visually; bars already released keep scrolling
            for note in list(self.active_keys):
                self.bars.note_off(note)
            self.active_keys.clear()
            self.start_midi()

    def open_settings(self) -> None:
        """Pause rendering briefly and show the settings dialog over the session."""
        if self._settings_open:
            return
        self._settings_open = True
        try:
            # Leave exclusive fullscreen so the Tk dialog is visible
            if self.config.fullscreen:
                self.screen = pygame.display.set_mode(
                    (self.config.width, self.config.height), 0
                )
            pygame.event.clear()
            updated = prompt_launch_config(initial=self.config)
            if updated is not None:
                self.apply_config(updated)
            # Re-sync display (restores fullscreen after the dialog)
            self._apply_display()
            pygame.event.clear()
        finally:
            self._settings_open = False

    def run(self) -> None:
        self.start_midi()
        try:
            while self.running:
                dt = self.clock.tick(60) / 1000.0
                for event in pygame.event.get():
                    if event.type == pygame.QUIT:
                        self.running = False
                    elif event.type == pygame.KEYDOWN:
                        if event.key == pygame.K_ESCAPE:
                            self.running = False
                        elif event.key == pygame.K_F11:
                            self._toggle_fullscreen()
                        elif event.key == pygame.K_F1:
                            self.show_hud = not self.show_hud
                        elif event.key == pygame.K_F2:
                            self.open_settings()
                        elif self.config.source == "keyboard" and event.key in _KEY_TO_NOTE:
                            if not event.repeat:
                                self._on_midi(_KEY_TO_NOTE[event.key], 100, True)
                    elif event.type == pygame.KEYUP:
                        if self.config.source == "keyboard" and event.key in _KEY_TO_NOTE:
                            self._on_midi(_KEY_TO_NOTE[event.key], 0, False)

                self._poll_midi()
                self._drain_events()
                self.bars.update(dt, float(self.hit_line_y))
                if self.background is not None:
                    self.background.update(dt)

                self._fps_accum += dt
                self._fps_frames += 1
                if self._fps_accum >= 0.5:
                    self._fps = self._fps_frames / self._fps_accum
                    self._fps_accum = 0.0
                    self._fps_frames = 0

                self._draw_background()
                self.bars.draw(self.screen)
                self._draw_keyboard()
                self._draw_hud()
                pygame.display.flip()
        finally:
            self.stop_midi()
            if self.background is not None:
                self.background.close()
            pygame.quit()


def run_visualizer(config: LaunchConfig) -> None:
    PianoVisualizer(config).run()
