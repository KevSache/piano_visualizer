"""Live MIDI port, MIDI file playback, and MIDI note/CC output helpers."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import mido
import pygame.midi

NoteCallback = Callable[[int, int, bool], None]
# args: midi_note, velocity, is_on

CcCallback = Callable[[int, int], None]
# args: controller, value  (sustain = 64, sostenuto = 66, soft = 67, …)

# Common piano pedals — released on shutdown
PEDAL_CONTROLLERS = (64, 66, 67)

_midi_users = 0


@dataclass
class MidiPortInfo:
    index: int
    name: str


def acquire_midi() -> None:
    """Shared pygame.midi init (ref-counted for input + output)."""
    global _midi_users
    if not pygame.midi.get_init():
        pygame.midi.init()
    _midi_users += 1


def release_midi() -> None:
    global _midi_users
    _midi_users = max(0, _midi_users - 1)
    if _midi_users == 0 and pygame.midi.get_init():
        pygame.midi.quit()


def _decode_name(name: object) -> str:
    if isinstance(name, bytes):
        return name.decode("utf-8", errors="replace")
    return str(name)


def _collect_ports(*, inputs: bool) -> list[MidiPortInfo]:
    ports: list[MidiPortInfo] = []
    for i in range(pygame.midi.get_count()):
        info = pygame.midi.get_device_info(i)
        # info: (interf, name, is_input, is_output, opened)
        is_input = bool(info[2])
        is_output = bool(info[3])
        if inputs and not is_input:
            continue
        if not inputs and not is_output:
            continue
        ports.append(MidiPortInfo(index=i, name=_decode_name(info[1])))
    return ports


def list_input_ports() -> list[MidiPortInfo]:
    """List hardware/virtual MIDI input ports via pygame.midi."""
    acquire_midi()
    try:
        return _collect_ports(inputs=True)
    finally:
        release_midi()


def list_output_ports() -> list[MidiPortInfo]:
    """List hardware/virtual MIDI output ports via pygame.midi."""
    acquire_midi()
    try:
        return _collect_ports(inputs=False)
    finally:
        release_midi()


def _port_index_for_name(name: str, *, inputs: bool) -> Optional[int]:
    for port in _collect_ports(inputs=inputs):
        if port.name == name:
            return port.index
    return None


def _dispatch_raw(
    data: list[int],
    on_note: NoteCallback,
    on_cc: CcCallback | None = None,
) -> None:
    status = data[0] & 0xF0
    data1 = data[1]
    data2 = data[2]
    if status == 0x90:  # note on
        if data2 > 0:
            on_note(data1, data2, True)
        else:
            on_note(data1, 0, False)
    elif status == 0x80:  # note off
        on_note(data1, data2, False)
    elif status == 0xB0 and on_cc is not None:  # control change (pedals, etc.)
        on_cc(data1, data2)


class LiveMidiListener:
    """Poll a MIDI input port on the main thread (pygame.midi-safe)."""

    def __init__(
        self,
        port_name: str,
        on_note: NoteCallback,
        on_cc: CcCallback | None = None,
    ) -> None:
        self.port_name = port_name
        self.on_note = on_note
        self.on_cc = on_cc
        self._midi_in: pygame.midi.Input | None = None

    def start(self) -> None:
        acquire_midi()
        index = _port_index_for_name(self.port_name, inputs=True)
        if index is None:
            release_midi()
            raise RuntimeError(f"MIDI input port not found: {self.port_name}")
        self._midi_in = pygame.midi.Input(index)

    def poll(self) -> None:
        if self._midi_in is None or not self._midi_in.poll():
            return
        for event in self._midi_in.read(256):
            _dispatch_raw(event[0], self.on_note, self.on_cc)

    def stop(self) -> None:
        if self._midi_in is not None:
            try:
                self._midi_in.close()
            except Exception:
                pass
            self._midi_in = None
            release_midi()


class MidiNoteOut:
    """Send notes + CC to a MIDI output port (e.g. virtual cable → DAW/VST)."""

    def __init__(self, port_name: str, channel: int = 0) -> None:
        self.port_name = port_name
        self.channel = max(0, min(15, channel))
        self._midi_out: pygame.midi.Output | None = None
        self._active: set[int] = set()

    def start(self) -> None:
        acquire_midi()
        index = _port_index_for_name(self.port_name, inputs=False)
        if index is None:
            release_midi()
            raise RuntimeError(f"MIDI output port not found: {self.port_name}")
        self._midi_out = pygame.midi.Output(index)

    def note_on(self, note: int, velocity: int = 100) -> None:
        if self._midi_out is None:
            return
        vel = max(1, min(127, int(velocity)))
        self._midi_out.note_on(note, vel, self.channel)
        self._active.add(note)

    def note_off(self, note: int, velocity: int = 0) -> None:
        if self._midi_out is None:
            return
        vel = max(0, min(127, int(velocity)))
        self._midi_out.note_off(note, vel, self.channel)
        self._active.discard(note)

    def send(self, note: int, velocity: int, is_on: bool) -> None:
        if is_on:
            self.note_on(note, velocity)
        else:
            self.note_off(note, velocity)

    def control_change(self, control: int, value: int) -> None:
        if self._midi_out is None:
            return
        cc = max(0, min(127, int(control)))
        val = max(0, min(127, int(value)))
        try:
            self._midi_out.write_short(0xB0 | self.channel, cc, val)
        except Exception:
            pass

    def release_pedals(self) -> None:
        for cc in PEDAL_CONTROLLERS:
            self.control_change(cc, 0)

    def all_notes_off(self) -> None:
        if self._midi_out is None:
            return
        for note in list(self._active):
            self.note_off(note, 0)
        self._active.clear()
        self.release_pedals()
        # CC 123 all notes off
        self.control_change(123, 0)

    def stop(self) -> None:
        self.all_notes_off()
        if self._midi_out is not None:
            try:
                self._midi_out.close()
            except Exception:
                pass
            self._midi_out = None
            release_midi()


class MidiFilePlayer:
    """Play a .mid file in real time, invoking note + CC callbacks."""

    def __init__(
        self,
        path: str | Path,
        on_note: NoteCallback,
        on_cc: CcCallback | None = None,
    ) -> None:
        self.path = Path(path)
        self.on_note = on_note
        self.on_cc = on_cc
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def poll(self) -> None:
        """No-op; file player pushes events from its thread via callbacks."""

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1.5)
            self._thread = None

    def _run(self) -> None:
        try:
            mid = mido.MidiFile(self.path)
            for msg in mid.play():
                if self._stop.is_set():
                    break
                if msg.type in ("note_on", "note_off"):
                    if msg.type == "note_on" and msg.velocity > 0:
                        self.on_note(msg.note, msg.velocity, True)
                    else:
                        self.on_note(msg.note, getattr(msg, "velocity", 0), False)
                elif msg.type == "control_change" and self.on_cc is not None:
                    self.on_cc(msg.control, msg.value)
        except Exception as exc:
            print(f"MIDI file playback error: {exc}")
