"""Tekken 4 port numbers and source names over the shared launcher's pad reader.

Only XInput and Sony HID devices can be remapped by T4 (runtime patches 99
and 99c). Other DirectInput devices use the runtime's fixed GLFW layout.
"""
from dataclasses import dataclass
import os
import queue
import threading
import time

from t4lobby import padnav


HID = {
    "B1": "X", "B2": "A", "B3": "B", "B4": "Y", "B5": "LB", "B6": "RB",
    "B7": "LT", "B8": "RT", "B9": "BACK", "B10": "START", "B11": "LS", "B12": "RS",
    "RX+": "LT", "RY+": "RT", "X-": "LLEFT", "X+": "LRIGHT", "Y-": "LUP", "Y+": "LDOWN",
    "Z-": "RLEFT", "Z+": "RRIGHT", "RZ-": "RUP", "RZ+": "RDOWN",
    "HAT_UP": "DUP", "HAT_DOWN": "DDOWN", "HAT_LEFT": "DLEFT", "HAT_RIGHT": "DRIGHT",
}
PS_NAMES = {"X": "□", "Y": "△", "A": "×", "B": "○", "LB": "L1", "RB": "R1",
            "LT": "L2", "RT": "R2", "LS": "L3", "RS": "R3", "BACK": "Share", "START": "Options"}


@dataclass(frozen=True)
class Pad:
    key: str
    name: str
    slot: int
    held: frozenset


def translate(devices):
    """Give Sony pads the runtime's positions after the four hardware slots."""
    sony = 4
    for d in devices:
        if d.kind == padnav.XINPUT:
            yield Pad(d.key, f"XInput #{d.slot + 1}", d.slot, d.pressed)
        elif d.key.startswith("hid:") and sony < 8:
            yield Pad(d.key, d.name, sony, frozenset(HID[b] for b in d.pressed if b in HID))
            sony += 1


def route(model, slots, slot, player):
    """Route a connected pad without writing a pin the runtime cannot read.

    Sony pads only have automatic routing. For an Xbox pad and a DualSense,
    pin the Xbox pad to the other player and leave the DualSense on auto.
    """
    if slot < 4:
        model.assign_pad(slot, player)
        return
    if player is None or model.resolve(slots).get(slot) == player:
        return
    others = sorted(s for s in slots if s < 4)
    model.players[player].pad = -1
    if others:
        model.assign_pad(others[0], 1 - player)
    else:
        model.players[1 - player].pad = -1
        if player == 1 and slot == 4:
            model.players[0].pad = None
            model.players[0].keyboard = True
    if model.resolve(slots).get(slot) != player:
        raise ValueError("automatic port unavailable")


class Reader:
    """One owner thread for device handles. No Tk objects or keyboard polling."""
    def __init__(self, sources=None):
        if sources is None:
            if os.environ.get("T5_PAD_FILE"):
                sources = [padnav.FileSource(os.environ["T5_PAD_FILE"])]
            else:
                xi = padnav.XInputSource()
                sources = [xi]
                if os.environ.get("TEKKEN4_PAD_HID") != "0":
                    sources.append(padnav.HidSource(xinput_present=lambda: bool(xi.slots)))
        self.sources = sources
        self.hwnd = 0
        self.devices = ()
        self.presses = queue.SimpleQueue()
        self._stop = threading.Event()
        self.thread = threading.Thread(target=self._run, name="T4 controls", daemon=True)

    def stop(self):
        self._stop.set()
        if self.thread.is_alive():
            self.thread.join(.05)

    def _pause(self):
        for source in self.sources:
            try:
                source.pause()
            except OSError:
                pass

    def _run(self):
        known, scan = {}, 0
        try:
            while not self._stop.is_set():
                if not self.hwnd or self.hwnd != padnav.foreground_window():
                    if scan:
                        known, scan = {}, 0
                        self._pause()
                    self._stop.wait(.08)
                    continue
                now, found = time.monotonic(), []
                for source in self.sources:
                    try:
                        if now >= scan:
                            source.scan()
                        found.extend(source.read())
                    except (OSError, ValueError, AttributeError):
                        continue
                if now >= scan:
                    scan = now + padnav.SCAN_S
                self.devices = tuple(translate(found))
                for d in self.devices:
                    # On focus return or reconnect, wait for a fresh press.
                    pressed = d.held - known.get(d.key, d.held)
                    if pressed:
                        self.presses.put((now, d.key, pressed))
                known = {d.key: d.held for d in self.devices}
                self._stop.wait(1 / padnav.POLL_HZ)
        finally:
            self._pause()
