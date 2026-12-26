# Adapted from OpenRecomp-FGC t4_controls_ini.py at cc0b036e6a0af65b563b2918ab52d53a7a88acec.
# MIT License
#
# Copyright (c) 2026 TheWishin
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

"""Tekken 4's controls.ini: the file the T4 runtime reads for its pad bindings (PS2Recomp patch 99-ps2xRuntime-pad-bindings,
ps2_pad_bindings.h; docs/INPUT.md section 4 of the Tekken 4 repo). No Qt, no game install, no devices: text in, text out.

    [player1]            ; player1 = pad port 1, player2 = port 2
    device = auto        ; auto | none | keyboard | xinput | xinput:0..3, joined with + (keyboard+xinput:1)
    [player1.pad]        ; XInput bindings: TARGET = SOURCE SOURCE ... (a button that is not listed keeps its default)
    1 = X LB
    [player1.keys]       ; keyboard bindings, same rules (player 2 has no default keys)
    1 = U

Only which physical input is which PS2 button is stored here; the game, its state and netplay's data never see the file.
The launcher stores overrides only, so a file that lists nothing and says `device = auto` is the game's fixed layout.
"""
import os
import re
import copy
import json
import tempfile



PLAYERS = 2
KIND_PAD, KIND_KEYS = "pad", "keys"
KINDS = (KIND_PAD, KIND_KEYS)
FILE_NAME = "controls.ini"
PRESET_DEFAULT = "default"
AUTO_PAD = -1                      # `xinput`: the next free XInput pad in order

# (slot the Pad bindings page shows, group, target written to the file). 1 2 3 4 are Tekken's names for the four attacks.
SLOTS = (("1", "attack", "1"), ("2", "attack", "2"), ("3", "attack", "3"), ("4", "attack", "4"),
         ("START", "menu", "START"), ("SELECT", "menu", "SELECT"), ("L1", "menu", "L1"), ("R1", "menu", "R1"),
         ("L2", "menu", "L2"), ("R2", "menu", "R2"), ("L3", "menu", "L3"), ("R3", "menu", "R3"),
         ("UP", "dir", "UP"), ("DOWN", "dir", "DOWN"), ("LEFT", "dir", "LEFT"), ("RIGHT", "dir", "RIGHT"))
SLOT_IDS = tuple(s for s, _g, _t in SLOTS)
GROUP = {s: g for s, g, _t in SLOTS}
# Combo slots: one source pressing several attacks at once. The file has no such thing: the runtime presses every target
# a source is listed under, so a combo is "this source is in the lists of 1 and 3 and 4". Page slot id = "1+3+4".
COMBO_IDS = ("1+2", "3+4", "1+3", "2+4", "1+2+3+4", "1+4", "2+3", "1+2+3", "1+3+4", "2+3+4", "1+2+4")
COMBO_TARGETS = {c: tuple(c.split("+")) for c in COMBO_IDS}
COMBO_BY_SET = {frozenset(t): c for c, t in COMBO_TARGETS.items()}
PAGE_SLOT_IDS = SLOT_IDS + COMBO_IDS               # what the page shows and edits (the file only has SLOT_IDS)
GROUP.update({c: "macro" for c in COMBO_IDS})
# the PS2 button each slot presses (the page's input test names)
PS2_BUTTON = {"1": "SQUARE", "2": "TRIANGLE", "3": "CROSS", "4": "CIRCLE"}
TARGET_SLOT = {"1": "1", "2": "2", "3": "3", "4": "4", "LP": "1", "RP": "2", "LK": "3", "RK": "4",
               "SQUARE": "1", "TRIANGLE": "2", "CROSS": "3", "CIRCLE": "4"}
for _slot in SLOT_IDS:
    TARGET_SLOT.setdefault(_slot, _slot)

# The runtime's fixed layout (patch 60 fromXInput, patch 31 asyncPadMask): what an unlisted button does.
PAD_DEFAULT = {"1": ("X",), "2": ("Y",), "3": ("A",), "4": ("B",), "START": ("START",), "SELECT": ("BACK",),
               "L1": ("LB",), "R1": ("RB",), "L2": ("LT",), "R2": ("RT",), "L3": ("LS",), "R3": ("RS",),
               "UP": ("DUP", "LUP"), "DOWN": ("DDOWN", "LDOWN"), "LEFT": ("DLEFT", "LLEFT"), "RIGHT": ("DRIGHT", "LRIGHT")}
KEYS_DEFAULT = ({"1": ("LEFT", "Z", "NUM0"), "2": ("UP", "V", "NUM1"), "3": ("DOWN", "X", "SPACE"),
                 "4": ("RIGHT", "C", "ESC"), "START": ("ENTER",), "SELECT": ("TAB",), "L1": ("Q",), "R1": ("E",),
                 "L2": ("LSHIFT",), "R2": ("RSHIFT",), "L3": (), "R3": (),
                 "UP": ("W",), "DOWN": ("S",), "LEFT": ("A",), "RIGHT": ("D",)},
                {slot: () for slot in SLOT_IDS})                       # player 2 has no keyboard by default

PAD_SOURCES = ("A", "B", "X", "Y", "LB", "RB", "LT", "RT", "BACK", "START", "LS", "RS", "DUP", "DDOWN", "DLEFT",
               "DRIGHT", "LUP", "LDOWN", "LLEFT", "LRIGHT", "RUP", "RDOWN", "RLEFT", "RRIGHT")
# Keyboard names -> virtual-key codes (ps2_pad_bindings.h kKeyNames; the first name of a code is the one written).
KEY_NAMES = (
    ("UP", 0x26), ("DOWN", 0x28), ("LEFT", 0x25), ("RIGHT", 0x27), ("SPACE", 0x20), ("ENTER", 0x0D), ("RETURN", 0x0D),
    ("TAB", 0x09), ("ESC", 0x1B), ("ESCAPE", 0x1B), ("BACKSPACE", 0x08), ("LSHIFT", 0xA0), ("RSHIFT", 0xA1),
    ("LCTRL", 0xA2), ("RCTRL", 0xA3), ("LALT", 0xA4), ("RALT", 0xA5), ("CAPSLOCK", 0x14), ("INSERT", 0x2D),
    ("DELETE", 0x2E), ("HOME", 0x24), ("END", 0x23), ("PGUP", 0x21), ("PGDN", 0x22),
    ("NUM0", 0x60), ("NUM1", 0x61), ("NUM2", 0x62), ("NUM3", 0x63), ("NUM4", 0x64), ("NUM5", 0x65), ("NUM6", 0x66),
    ("NUM7", 0x67), ("NUM8", 0x68), ("NUM9", 0x69), ("NUMADD", 0x6B), ("NUMSUB", 0x6D), ("NUMMUL", 0x6A),
    ("NUMDIV", 0x6F), ("NUMDEC", 0x6E), ("SEMICOLON", 0xBA), ("EQUALS", 0xBB), ("COMMA", 0xBC), ("MINUS", 0xBD),
    ("PERIOD", 0xBE), ("SLASH", 0xBF), ("GRAVE", 0xC0), ("LBRACKET", 0xDB), ("BACKSLASH", 0xDC), ("RBRACKET", 0xDD),
    ("APOSTROPHE", 0xDE), ("QUOTE", 0xDE),
    ("F1", 0x70), ("F2", 0x71), ("F3", 0x72), ("F4", 0x73), ("F5", 0x74), ("F6", 0x75), ("F7", 0x76), ("F8", 0x77),
    ("F9", 0x78), ("F10", 0x79), ("F11", 0x7A), ("F12", 0x7B))
KEY_VK = {name: vk for name, vk in KEY_NAMES}
KEY_VK.update({chr(c): c for c in range(ord("A"), ord("Z") + 1)})
KEY_VK.update({chr(c): c for c in range(ord("0"), ord("9") + 1)})
VK_NAME = {}
for _name, _vk in KEY_NAMES:
    VK_NAME.setdefault(_vk, _name)
VK_NAME.update({vk: name for name, vk in KEY_VK.items() if len(name) == 1})
GAME_KEYS = ("F11",)               # the game window's fullscreen key: never a game button

# Presets: (id, label key, hint key, {kind: {slot: sources}}). `default` is "no overrides at all".
PRESETS = (
    ("default", "@controls.preset.default", "@controls.preset.default_hint", {"pad": {}, "keys": {}}),
    ("t4_arcade", "@controls.preset.t4_arcade", "@controls.preset.t4_arcade_hint", {
        # 1 2 3 4 in a row: X Y RB RT; the face buttons A B and the bumpers' neighbours stay useful as R1 R2
        "pad": {"1": ("X",), "2": ("Y",), "3": ("RB",), "4": ("RT",), "L1": ("LB",), "R1": ("A",), "L2": ("LT",),
                "R2": ("B",)},
        "keys": {"1": ("U",), "2": ("I",), "3": ("J",), "4": ("K",), "L1": ("Y",), "R1": ("P",), "L2": ("H",),
                 "R2": ("SEMICOLON",), "START": ("ENTER",), "SELECT": ("BACKSPACE",), "UP": ("W",), "DOWN": ("S",),
                 "LEFT": ("A",), "RIGHT": ("D",)}}),
    ("t4_combos", "@controls.preset.t4_combos", "@controls.preset.t4_combos_hint", {
        # 1 2 on X Y and 3 4 on A B as before; 1+2 on RB, 3+4 on RT (they stop being R1 / R2), 1+3+4 left for you
        "pad": {"1+2": ("RB",), "3+4": ("RT",)},
        "keys": {"1": ("U",), "2": ("I",), "3": ("J",), "4": ("K",), "1+2": ("O",), "3+4": ("L",), "START": ("ENTER",),
                 "SELECT": ("BACKSPACE",), "UP": ("W",), "DOWN": ("S",), "LEFT": ("A",), "RIGHT": ("D",)}}),
    ("numpad", "@controls.preset.numpad", "@controls.preset.numpad_hint", {
        "keys": {"1": ("NUM4",), "2": ("NUM5",), "3": ("NUM1",), "4": ("NUM2",), "L1": ("NUM7",), "R1": ("NUM8",),
                 "L2": ("NUM9",), "R2": ("NUM0",), "START": ("NUMADD",), "SELECT": ("NUMSUB",), "UP": ("UP",),
                 "DOWN": ("DOWN",), "LEFT": ("LEFT",), "RIGHT": ("RIGHT",)}}),
)
PRESET_BY_ID = {p[0]: p for p in PRESETS}

LOCAL_MODES = ("one", "keyboard_controller", "controller_keyboard", "two_keyboards", "two_controllers")
HISTORY_PREFIX = "; OpenRecomp local setup: "
DIRECTION_BLOCKS = (("UP", "DOWN", "LEFT", "RIGHT"), ("W", "S", "A", "D"),
                    ("I", "K", "J", "L"), ("T", "G", "F", "H"), ("NUM8", "NUM5", "NUM4", "NUM6"))
ATTACK_BLOCKS = (("U", "I", "J", "K"), ("A", "S", "Z", "X"), ("Y", "U", "H", "J"),
                 ("O", "P", "L", "SEMICOLON"), ("T", "Y", "G", "H"), ("NUM4", "NUM5", "NUM1", "NUM2"))
# The same two complete layouts as T5DR's local-player setup. Combos deliberately share a source within a player.
LOCAL_KEYS = (
    {"1": ("U", "O"), "2": ("I", "O"), "3": ("J", "L"), "4": ("K", "L"),
     "UP": ("W",), "DOWN": ("S",), "LEFT": ("A",), "RIGHT": ("D",),
     "L1": ("Y",), "R1": ("P",), "L2": ("H",), "R2": ("SEMICOLON",),
     "START": ("ENTER",), "SELECT": ("BACKSPACE",), "L3": (), "R3": ()},
    {"1": ("NUM4", "NUM6"), "2": ("NUM5", "NUM6"), "3": ("NUM1", "NUM3"), "4": ("NUM2", "NUM3"),
     "UP": ("UP",), "DOWN": ("DOWN",), "LEFT": ("LEFT",), "RIGHT": ("RIGHT",),
     "L1": ("NUM7",), "R1": ("NUM8",), "L2": ("NUM9",), "R2": ("NUM0",),
     "START": ("NUMADD",), "SELECT": ("NUMSUB",), "L3": (), "R3": ()})


def presets_for(kind):
    return [(pid, label) for pid, label, _hint, plans in PRESETS if kind in plans]


def preset_hint(preset_id):
    return PRESET_BY_ID[preset_id][2]


def _upper(text):
    return str(text).strip().upper()


def key_ok(name):
    return _upper(name) in KEY_VK


def canonical_key(name):
    """A key name as the file writes it (the first name of its code): RETURN -> ENTER, QUOTE -> APOSTROPHE."""
    return VK_NAME.get(KEY_VK.get(_upper(name), -1), _upper(name))


class Player:
    """One player's devices and overrides. `pad`: None = no pad, AUTO_PAD (-1) = the next free one, 0..3 = that slot."""

    def __init__(self, index):
        self.index = index
        self.keyboard = index == 0
        self.pad = AUTO_PAD
        self.maps = {"pad": {}, "keys": {}}      # slot -> list of sources; only the overrides

    def default_device(self):
        return self.keyboard == (self.index == 0) and self.pad == AUTO_PAD

    def device_text(self):
        if self.default_device():
            return "auto"
        parts = []
        if self.keyboard:
            parts.append("keyboard")
        if self.pad is not None:
            parts.append("xinput" if self.pad == AUTO_PAD else "xinput:%d" % self.pad)
        return "+".join(parts) or "none"

    def set_device(self, text):
        """Parses a `device =` value like the runtime: unknown words leave the device as it is."""
        tokens = [t for t in re.split(r"[\s+,]+", str(text).strip()) if t]
        if not tokens:
            return False
        keyboard, pad, auto = False, None, False
        for token in tokens:
            t = token.upper()
            if t == "AUTO":
                auto = True
            elif t == "NONE":
                pass
            elif t == "KEYBOARD":
                keyboard = True
            elif t == "XINPUT":
                pad = AUTO_PAD
            elif re.fullmatch(r"XINPUT:[0-3]", t):
                pad = int(t[-1])
            else:
                return False
        if auto:
            keyboard, pad = self.index == 0, AUTO_PAD
        self.keyboard, self.pad = keyboard, pad
        return True


class Controls:
    """The whole file. `load` never fails on a missing file (that is the default layout); `save` writes atomically."""

    def __init__(self, path=None):
        self.path = path
        self.players = [Player(i) for i in range(PLAYERS)]
        self.extra = []                    # lines of sections this launcher does not know, kept as they are
        self.warnings = []
        self._source_text = ""
        self._source_state = self._state()
        self._history = None
        self._parsed = False

    # ------------------------------------------------------------------ reading
    @classmethod
    def load(cls, path):
        controls = cls(path)
        try:
            with open(path, "r", encoding="utf-8", newline="") as stream:
                controls.parse(stream.read())
        except FileNotFoundError:
            pass
        return controls

    def parse(self, text):
        self._parsed = True
        self.__dict__.pop("_minimum_ports", None)
        self.players = [Player(i) for i in range(PLAYERS)]
        self._history = None
        clean = []
        for line in text.splitlines(keepends=True):
            if line.startswith(HISTORY_PREFIX):
                try:
                    history = json.loads(line[len(HISTORY_PREFIX):])
                    if isinstance(history, dict) and isinstance(history.get("text"), str) and isinstance(history.get("expected"), list):
                        self._history = history
                except (ValueError, TypeError):
                    pass
            else:
                clean.append(line)
        text = "".join(clean)
        self.warnings = []
        player, part = None, None
        extra, in_extra = [], False
        for number, raw in enumerate(text.splitlines(), 1):
            line = re.split(r"[;#]", raw.lstrip("\ufeff"), 1)[0].strip()
            if not line:
                if in_extra:
                    extra.append(raw)
                continue
            if line.startswith("["):
                name = line[1:line.find("]")].strip().upper() if "]" in line else ""
                m = re.fullmatch(r"PLAYER([12])(?:\.(PAD|KEYS))?", name)
                in_extra = not m
                if m:
                    player, part = self.players[int(m.group(1)) - 1], (m.group(2) or "device").lower()
                else:
                    player, part = None, None
                    if in_extra:
                        extra.append(raw)
                continue
            if player is None:
                if in_extra:
                    extra.append(raw)
                continue
            if "=" not in line:
                self.warnings.append((number, raw))
                continue
            key, value = (s.strip() for s in line.split("=", 1))
            if part == "device":
                if key.upper() == "DEVICE" and not player.set_device(value):
                    self.warnings.append((number, raw))
                continue
            slot = TARGET_SLOT.get(key.upper())
            if slot is None:
                self.warnings.append((number, raw))
                continue
            kind = "pad" if part == "pad" else "keys"
            names = []
            for word in re.split(r"[\s,]+", value):
                if not word or word.upper() == "NONE":
                    continue
                if kind == "pad" and word.upper() in PAD_SOURCES:
                    names.append(word.upper())
                elif kind == "keys" and key_ok(word):
                    names.append(canonical_key(word))
                else:
                    self.warnings.append((number, raw))
            player.maps[kind][slot] = list(dict.fromkeys(names))
        self.extra = extra
        self._source_text, self._source_state = text, self._state()
        return self

    # ------------------------------------------------------------------ what the buttons do
    def sources(self, player, kind, slot):
        """The sources that press `slot` for this player: the file's list, else the fixed layout's. A combo slot id
        ("1+3+4") answers with the sources that press exactly those attacks together."""
        if slot in COMBO_TARGETS:
            return self.combo_sources(player, kind, slot)
        p = self.players[player]
        if slot in p.maps[kind]:
            return list(p.maps[kind][slot])
        return list((PAD_DEFAULT if kind == "pad" else KEYS_DEFAULT[player])[slot])

    # ------------------------------------------------------------------ combos
    def attack_set(self, player, kind, source):
        """The attacks (1 2 3 4) this source presses now."""
        return frozenset(t for t in ("1", "2", "3", "4") if source in self.sources(player, kind, t))

    def _attack_sources(self, player, kind):
        out = []
        for t in ("1", "2", "3", "4"):
            out += [s for s in self.sources(player, kind, t) if s not in out]
        return out

    def combo_sources(self, player, kind, combo):
        want = frozenset(COMBO_TARGETS[combo])
        return [s for s in self._attack_sources(player, kind) if self.attack_set(player, kind, s) == want]

    def is_combo_source(self, player, kind, source):
        return len(self.attack_set(player, kind, source)) > 1

    def plain_sources(self, player, kind, slot):
        """What the page shows for a plain slot: its sources without the ones that are a combo."""
        return [s for s in self.sources(player, kind, slot) if not (slot in ("1", "2", "3", "4")
                                                                     and self.is_combo_source(player, kind, s))]

    def holders(self, player, kind, source):
        """The page slots this source presses now (a combo counts once, as its own slot)."""
        attacks = self.attack_set(player, kind, source)
        out = []
        for slot in SLOT_IDS:
            if slot in attacks and len(attacks) > 1:
                continue
            if source in self.sources(player, kind, slot):
                out.append(slot)
        if len(attacks) > 1 and attacks in COMBO_BY_SET:
            out.append(COMBO_BY_SET[attacks])
        return out

    def bind_combo(self, player, kind, combo, sources):
        """Makes `sources` press exactly the attacks of `combo`: each is added to those targets' lists (the targets' other
        sources stay, defaults written out) and taken off every other slot. Sources the combo had before are dropped."""
        targets = COMBO_TARGETS[combo]
        for old in self.combo_sources(player, kind, combo):
            if old not in sources:
                self.unbind_source(player, kind, old, targets)
        for source in dict.fromkeys(sources):
            self.release(player, kind, source, keep=None, except_slots=targets)
            for t in targets:
                have = self.sources(player, kind, t)
                if source not in have:
                    self.bind(player, kind, t, have + [source])

    def unbind_source(self, player, kind, source, slots):
        for t in slots:
            self.bind(player, kind, t, [s for s in self.sources(player, kind, t) if s != source])

    def clear_combo(self, player, kind, combo):
        """The combo's sources stop pressing those attacks; nothing else changes."""
        for source in self.combo_sources(player, kind, combo):
            self.unbind_source(player, kind, source, COMBO_TARGETS[combo])

    def set_plain(self, player, kind, slot, sources):
        """bind() for a plain slot that keeps the combo sources listed under it (a combo is not this slot's)."""
        keep = [s for s in self.sources(player, kind, slot) if slot in ("1", "2", "3", "4")
                and self.is_combo_source(player, kind, s)]
        self.bind(player, kind, slot, list(sources) + [s for s in keep if s not in sources])

    def overridden(self, player, kind, slot):
        return slot in self.players[player].maps[kind]

    def is_default(self):
        return all(p.default_device() and not p.maps["pad"] and not p.maps["keys"] for p in self.players)

    def users(self, player, kind, source, exclude=None):
        """The slots (other than `exclude`) that `source` presses now."""
        return [slot for slot in SLOT_IDS if slot != exclude and source in self.sources(player, kind, slot)]

    # ------------------------------------------------------------------ editing
    def bind(self, player, kind, slot, sources):
        self.players[player].maps[kind][slot] = list(dict.fromkeys(sources))

    def clear(self, player, kind, slot):
        self.players[player].maps[kind][slot] = []

    def release(self, player, kind, source, keep=None, except_slots=()):
        """Takes `source` off every slot but `keep` / `except_slots` (a binding moved to another slot)."""
        for slot in SLOT_IDS:
            if slot != keep and slot not in except_slots and source in self.sources(player, kind, slot):
                self.bind(player, kind, slot, [s for s in self.sources(player, kind, slot) if s != source])

    def reset(self, player, kind):
        self.players[player].maps[kind] = {}

    def apply_preset(self, player, kind, preset_id):
        plans = PRESET_BY_ID[preset_id][3]
        if kind not in plans:
            raise KeyError(preset_id)
        self.reset(player, kind)
        for slot, sources in plans[kind].items():
            if slot not in COMBO_TARGETS:
                self.bind(player, kind, slot, sources)
        for slot, sources in plans[kind].items():
            if slot in COMBO_TARGETS:
                self.bind_combo(player, kind, slot, sources)

    def effective(self, player, kind):
        return {slot: self.sources(player, kind, slot) for slot in SLOT_IDS}

    def current_preset(self, player, kind):
        """The preset this player's bindings equal now, or "custom"."""
        mine = self.effective(player, kind)
        for pid, _label, _hint, plans in PRESETS:
            if kind in plans:
                probe = Controls()
                probe.apply_preset(player, kind, pid)
                if probe.effective(player, kind) == mine:
                    return pid
        return "custom"

    # ------------------------------------------------------------------ devices
    def resolve(self, connected):
        """{XInput slot: player} for the connected slots, the way the runtime orders them: pinned slots first, the
        auto players take the free slots in player order. (keyboard player = keyboard_player())"""
        connected = sorted(set(connected))
        pinned = {p.pad for p in self.players if isinstance(p.pad, int) and p.pad >= 0}
        free = [s for s in connected if s not in pinned]
        out, rank = {}, 0
        for p in self.players:
            if p.pad is None:
                continue
            if p.pad >= 0:
                if p.pad in connected:
                    out[p.pad] = p.index
            else:
                if rank < len(free):
                    out[free[rank]] = p.index
                rank += 1
        return out

    def keyboard_player(self):
        return next((p.index for p in self.players if p.keyboard), None)

    def local_setup(self):
        p1, p2 = self.players
        if any(p.pad is not None and p.pad >= 0 for p in self.players):
            return "custom"
        pads = (p1.pad is not None, p2.pad is not None)
        keys = (p1.keyboard, p2.keyboard)
        if keys == (True, False) and (not pads[1] or pads[0] and p2.default_device()):
            return "two_controllers" if self._min_ports() == 2 and all(pads) else "one"
        if keys == (True, False) and pads == (False, True):
            return "keyboard_controller"
        if keys == (False, True) and pads == (True, False) and any(self.effective(1, KIND_KEYS).values()):
            return "controller_keyboard"
        if keys == (False, False) and pads == (True, True) and not (p1.pad >= 0 and p1.pad == p2.pad):
            return "two_controllers"
        if keys == (True, True) and pads == (False, False):
            used = [set(s for sources in self.effective(p, KIND_KEYS).values() for s in sources) for p in range(2)]
            if all(used) and not used[0] & used[1]:
                return "two_keyboards"
        return "custom"

    def _min_ports(self):
        if hasattr(self, "_minimum_ports"):
            return self._minimum_ports
        marker = re.search(r"^; OpenRecomp minimum controllers: ([12])\r?$", self._source_text, re.M)
        return int(marker[1]) if marker else 1

    def _state(self):
        return [dict(keyboard=p.keyboard, pad=p.pad, maps=copy.deepcopy(p.maps)) for p in self.players]

    def custom_available(self):
        return bool(self._history and self._history.get("mode") == "custom")

    def _local_keys(self, players, generate=None):
        """Keep effective existing keys and generate whole direction and attack blocks for a missing layout."""
        explicit = [bool(p.maps[KIND_KEYS]) for p in self.players]
        if not any(explicit) and generate is None:
            for player in players:
                self.players[player].maps[KIND_KEYS] = {slot: list(keys) for slot, keys in LOCAL_KEYS[player].items()}
            return
        existing = [self.effective(p, KIND_KEYS) if p != generate and explicit[p] else {} for p in players]
        used = [{key for keys in plan.values() for key in keys} for plan in existing]
        if used[0] & used[1]:
            raise RuntimeError("@controls.keyboard_overlap")
        blocked = used[0] | used[1]
        for player in sorted(players, key=lambda p: not bool(existing[p])):
            mandatory = ("UP", "DOWN", "LEFT", "RIGHT", "1", "2", "3", "4", "L1", "R1", "L2", "R2", "START", "SELECT")
            missing = [slot for slot in mandatory if not existing[player].get(slot)
                       and slot not in self.players[player].maps[KIND_KEYS]]
            if existing[player] and not missing:
                self.players[player].maps[KIND_KEYS] = copy.deepcopy(existing[player])
                continue
            plan = copy.deepcopy(existing[player])
            if not existing[player]:
                missing = list(mandatory)
            for slots, blocks in ((("UP", "DOWN", "LEFT", "RIGHT"), DIRECTION_BLOCKS),
                                  (("1", "2", "3", "4"), ATTACK_BLOCKS)):
                if not any(slot in missing for slot in slots):
                    continue
                block = next((block for block in blocks if all(
                    plan.get(slot) == [key] if plan.get(slot) else key not in blocked
                    for slot, key in zip(slots, block))), None)
                if block is None and slots[0] == "UP" and any(plan.get(slot) for slot in slots):
                    raise RuntimeError("@controls.keyboard_overlap")
                if block is None:
                    block = next((block for block in blocks if not set(block) & blocked), None)
                if block is None:
                    raise RuntimeError("@controls.keyboard_overlap")
                for slot, key in zip(slots, block):
                    if slot in missing:
                        plan[slot] = [key]
                        blocked.add(key)
            pool = ("O", "P", "L", "SEMICOLON", "Y", "H", "N", "M", "COMMA", "PERIOD", "SLASH",
                    "U", "I", "J", "K", "R", "V", "B", "C", "T", "F", "G", "E", "Q", "Z", "X",
                    "ENTER", "BACKSPACE", "TAB", "SPACE", "LBRACKET", "RBRACKET", "APOSTROPHE")
            pool += tuple("NUM%d" % i for i in range(10)) + ("NUMADD", "NUMSUB", "NUMMUL", "NUMDIV", "NUMDEC")
            pool += ("F5", "F6", "F7", "F8", "F9", "F12")
            for slot in ("L1", "R1", "L2", "R2", "START", "SELECT"):
                if slot not in missing:
                    continue
                key = next((key for key in pool if key not in blocked), None)
                if key is None:
                    raise RuntimeError("@controls.keyboard_overlap")
                plan[slot] = [key]
                blocked.add(key)
            plan.update(L3=[], R3=[])
            self.players[player].maps[KIND_KEYS] = plan

    def set_local_setup(self, mode):
        before = copy.deepcopy(self.__dict__)
        try:
            self._apply_local_setup(mode)
        except Exception:
            self.__dict__.clear()
            self.__dict__.update(before)
            raise

    def _apply_local_setup(self, mode):
        if mode not in (*LOCAL_MODES, "custom"):
            raise ValueError("@controls.unsupported")
        if mode == "custom" and not self.custom_available():
            raise ValueError("@controls.unsupported")
        if self._history is None:
            self._history = dict(text=self.text(), mode=self.local_setup(), expected=self._state(), edits={})
        history = self._history
        current, expected = self._state(), history["expected"]
        for player in range(PLAYERS):
            for kind in KINDS:
                before, after = expected[player]["maps"][kind], current[player]["maps"][kind]
                for slot in before.keys() | after.keys():
                    if before.get(slot) != after.get(slot):
                        owner = player
                        if kind == KIND_KEYS and history.get("active") == "controller_keyboard" and player == 1:
                            owner = history.get("keyboard", 0)
                        history.setdefault("edits", {})["%d:%s:%s" % (owner, kind, slot)] = after.get(slot)
        original = Controls(self.path).parse(history["text"])
        for key, sources in history.get("edits", {}).items():
            player, kind, slot = key.split(":")
            mapping = original.players[int(player)].maps[kind]
            if sources is None:
                mapping.pop(slot, None)
            else:
                mapping[slot] = list(sources)
        self.players = original.players
        self._source_text, self._source_state = original._source_text, original._source_state
        self._minimum_ports = original._min_ports()
        if mode == history["mode"] or mode == "custom":
            if mode in ("one", "two_controllers"):
                # Read earlier launcher routes, but selecting them writes the shipped routing again.
                for player in self.players:
                    player.keyboard, player.pad = player.index == 0, AUTO_PAD
                self._minimum_ports = 2 if mode == "two_controllers" else 1
            self._history = None
            return
        owner = original.keyboard_player()
        history["keyboard"] = 0 if owner is None else owner
        if mode == "two_keyboards":
            self._local_keys((0, 1))
        elif mode == "controller_keyboard":
            # Player 2 has no implicit keys: move the keyboard player's effective keys, including defaults.
            self.players[1].maps[KIND_KEYS] = copy.deepcopy(self.effective(history["keyboard"], KIND_KEYS))
        elif mode in ("keyboard_controller", "one", "two_controllers") and owner == 1:
            self.players[0].maps[KIND_KEYS] = copy.deepcopy(self.effective(1, KIND_KEYS))
        devices = {"one": ((True, AUTO_PAD), (False, AUTO_PAD)),
                   "keyboard_controller": ((True, None), (False, AUTO_PAD)),
                   "controller_keyboard": ((False, AUTO_PAD), (True, None)),
                   "two_keyboards": ((True, None), (True, None)),
                   "two_controllers": ((True, AUTO_PAD), (False, AUTO_PAD))}
        for player, (keyboard, pad) in zip(self.players, devices[mode]):
            player.keyboard, player.pad = keyboard, pad
        self._minimum_ports = 2 if mode == "two_controllers" else 1
        history["expected"] = self._state()
        history["active"] = mode
        self._history = history

    def pinned_player(self, slot):
        return next((p.index for p in self.players if p.pad == slot), None)

    def assign_keyboard(self, player):
        """None: the game's own order (player 1). Otherwise only that player has the keyboard."""
        target = 0 if player is None else player
        for p in self.players:
            p.keyboard = p.index == target

    def assign_pad(self, slot, player):
        """Pins XInput slot `slot` to `player`; None frees it again (a player pinned to it goes back to `next free`)."""
        for p in self.players:
            if p.pad == slot and p.index != player:
                p.pad = AUTO_PAD
        if player is not None:
            self.players[player].pad = slot

    # ------------------------------------------------------------------ writing
    def text(self):
        """Patch only changed values; keep comments, spelling and unrelated lines."""
        current, baseline = self._state(), self._source_state
        newline = "\r\n" if not self._source_text or "\r\n" in self._source_text else "\n"
        changes = {}
        for player in range(PLAYERS):
            if (current[player]["keyboard"], current[player]["pad"]) != (baseline[player]["keyboard"], baseline[player]["pad"]):
                changes[("player%d" % (player + 1), "device")] = self.players[player].device_text()
            for kind in KINDS:
                before, after = baseline[player]["maps"][kind], current[player]["maps"][kind]
                for slot in before.keys() | after.keys():
                    if before.get(slot) != after.get(slot):
                        changes[("player%d.%s" % (player + 1, kind), slot)] = (" ".join(after[slot]) or "NONE") if slot in after else None
        out, section, handled = [], "", set()
        source = self._source_text
        if not self._source_text and not self._parsed:
            source = "[player1]" + newline + "device = auto" + newline + "[player2]" + newline + "device = auto" + newline
        for raw in source.splitlines(keepends=True):
            if raw.startswith("; OpenRecomp minimum controllers: "):
                continue
            heading = re.match(r"\s*\[([^]]+)\]", raw.lstrip("\ufeff"))
            if heading:
                section = heading[1].lower()
            match = re.match(r"(\s*[^=;#]+?\s*=\s*)([^;#\r\n]*)(.*)", raw.rstrip("\r\n"))
            if match:
                name = match[1].split("=", 1)[0].strip()
                slot = TARGET_SLOT.get(name.upper(), name.lower()) if "." in section else name.lower()
                key = (section, slot)
                if key in changes:
                    value = changes[key]
                    handled.add(key)
                    if value is not None:
                        out.append(match[1] + value + (" " if match[3] else "") + match[3] + newline)
                    continue
            out.append(raw)
        for section in dict.fromkeys(key[0] for key in changes):
            if out and not out[-1].endswith(("\n", "\r")):
                out[-1] += newline
            heading = next((i for i, line in enumerate(out) if re.match(r"\s*\[" + re.escape(section) + r"\]", line, re.I)), None)
            additions = ["%s = %s%s" % (key, value, newline) for (part, key), value in changes.items()
                         if part == section and value is not None and (part, key) not in handled]
            if not additions:
                continue
            if heading is None:
                out.extend(["[%s]%s" % (section, newline)] + additions)
            else:
                out[heading + 1:heading + 1] = additions
        if self._min_ports() == 2:
            out.append("; OpenRecomp minimum controllers: 2" + newline)
        if self._history is not None:
            if out and not out[-1].endswith(("\n", "\r")):
                out[-1] += newline
            out.append(HISTORY_PREFIX + json.dumps(self._history, ensure_ascii=True, separators=(",", ":")) + newline)
        return "".join(out)

    def save(self, path=None):
        """Writes the file through a temporary one and a rename, so the game never reads half of it."""
        path = path or self.path
        folder = os.path.dirname(os.path.abspath(path))
        os.makedirs(folder, exist_ok=True)
        handle, temporary = tempfile.mkstemp(dir=folder, prefix=".controls-", suffix=".tmp")
        try:
            with os.fdopen(handle, "w", encoding="utf-8", newline="") as stream:
                stream.write(self.text())
            os.replace(temporary, path)
        except Exception:
            if os.path.exists(temporary):
                os.unlink(temporary)
            raise
        self.path = path
