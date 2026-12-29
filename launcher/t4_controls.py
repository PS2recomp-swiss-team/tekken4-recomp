"""Bindings for the Controls window and T4 controls.ini."""
import copy
import os
import queue
import time
from tkinter import ttk

import t4core
import t4_controls_ini as ini
from t4_i18n import t, N_
from t4_pads import Reader, PS_NAMES, padnav, route
from t4lobby import theme
from controls_ui import ControlsLayout


LABELS = {
    "1": N_("1 · Left punch"), "2": N_("2 · Right punch"),
    "3": N_("3 · Left kick"), "4": N_("4 · Right kick"),
    "START": N_("Start"), "SELECT": N_("Select"),
    "UP": N_("Up"), "DOWN": N_("Down"), "LEFT": N_("Left"), "RIGHT": N_("Right"),
}
MODES = {
    "one": N_("One player"), "keyboard_controller": N_("Keyboard + pad"),
    "controller_keyboard": N_("Pad + keyboard"), "two_keyboards": N_("Shared keyboard"),
    "two_controllers": N_("Two pads"), "custom": N_("Custom"),
}
PRESETS = {
    "default": N_("Default"), "t4_arcade": N_("Arcade"), "t4_combos": N_("Combos"),
    "numpad": N_("Number pad"), "custom": N_("Custom"),
}
KEY_NAMES = {"Shift_L": "LSHIFT", "Shift_R": "RSHIFT", "Control_L": "LCTRL",
             "Control_R": "RCTRL", "Alt_L": "LALT", "Alt_R": "RALT"}


def label(slot):
    return t(LABELS[slot]) if slot in LABELS else slot


def sources(model, player, kind, action):
    return model.plain_sources(player, kind, action)


def bind(model, player, kind, action, button, add=False, swap=False):
    """Move a physical input once, even for a combination of several attacks."""
    old = sources(model, player, kind, action)
    others = [s for s in model.holders(player, kind, button) if s != action]
    if button in old and not others:
        return

    def put(slot, buttons):
        if slot in ini.COMBO_TARGETS:
            model.bind_combo(player, kind, slot, buttons)
        else:
            model.set_plain(player, kind, slot, buttons)

    model.release(player, kind, button)
    put(action, (old if add else []) + [button])
    if swap and not add and len(others) == 1:
        given = [b for b in old if b != button]
        put(others[0], sources(model, player, kind, others[0]) + given)


def keyboard_overlap(model):
    if not all(p.keyboard for p in model.players):
        return False
    a, b = ({key for group in model.effective(p, ini.KIND_KEYS).values() for key in group} for p in (0, 1))
    return bool(a & b)


class ControlsPage(ControlsLayout, ttk.Frame):
    def __init__(self, parent, running, *, path=None, reader=None, track_parent=None):
        super().__init__(parent)
        self.running = running
        self.path = path or os.path.join(t4core.SAVE_DIR, ini.FILE_NAME)
        self.reader = reader or Reader()
        self.root = self.winfo_toplevel()
        self.front = padnav.ForegroundCheck(self.root)
        self.parent_front = padnav.ForegroundCheck(track_parent) if track_parent is not None else None
        if track_parent is not None:
            track_parent.bind("<KeyPress>", self._remember_keyboard, add="+")
        self.visible = False
        self.last = self.chosen = self.pending = self.conflict = None
        self.known = ()
        self.last_time = 0
        self.key_reader = padnav.KeyboardSource()
        self.model = ini.Controls(self.path)
        self.px = theme.get(self).px
        self._build()
        self._key_id = self.root.bind("<KeyPress>", self._remember_keyboard, add="+")
        self.bind("<Map>", self._open)
        self.bind("<Unmap>", self._hide)
        self.bind("<Destroy>", self._close)
        self.timer = self.after(30, self._tick)
        self.reader.thread.start()

    def _buttons(self, items):
        buttons = []
        for i, (text, command) in enumerate(items):
            button = ttk.Button(self.actions, text=text, command=command,
                                style="TButton" if i else "Accent.TButton")
            button.bind("<Escape>", lambda e: (self._cancel(), "break")[1])
            button.bind("<Return>", lambda e, b=button: b.invoke())
            buttons.append(button)
        return buttons

    def _select(self, action):
        self.list.selection_set(action)
        self.list.focus(action)
        self.list.see(action)

    def _remember_keyboard(self, event):
        self.last_time = time.monotonic()
        self.last = self.chosen if self.chosen in ("k0", "k1") else "k0"

    def _open(self, event):
        if event.widget is not self:
            return
        self.visible = True
        if not self.dirty:
            self.chosen = self.last
            self._reload()

    def _reload(self, message=None):
        try:
            self.model = ini.Controls.load(self.path)
            self.stamp = self._stamp()
        except (OSError, UnicodeError):
            self.stamp = None
            message = t("Cannot read controls.ini. Check file permissions.")
        self._refresh(message)

    def _stamp(self):
        try:
            stat = os.stat(self.path)
            return stat.st_size, stat.st_mtime_ns
        except FileNotFoundError:
            return 0, 0

    def _hide(self, event):
        if event.widget is self:
            self.visible = False
            if self.pending:
                self._cancel()

    def _close(self, event):
        if event.widget is self:
            self.after_cancel(self.timer)
            self.reader.stop()
            self.root.unbind("<KeyPress>", self._key_id)

    def _save(self, edit, message=None):
        if self.running():
            self._refresh(t("Close the game to change controls."))
            return
        try:
            if self.stamp is None or self.stamp != self._stamp():
                self._refresh(t("Controls changed. Try again."))
                return
            updated = copy.deepcopy(self.model)
            edit(updated)
            self.dirty = True
            self.model = updated
        except (OSError, UnicodeError):
            self._refresh(t("Could not save controls.ini. Check file permissions."))
            return
        except RuntimeError:
            self._refresh(t("Both players use the same keys. Change one layout."))
            return
        except (ValueError, KeyError, TypeError, IndexError):
            self._refresh(t("Cannot use this setup. Disconnect other pads or choose another player."))
            return
        self._refresh(message or t("Choose a game button to change or add a binding."))

    def _refresh(self, message=None):
        m = self.model
        pads = self.reader.devices
        self.known = tuple((d.key, d.slot) for d in pads)
        self.slots = [d.slot for d in pads]
        players = m.resolve(self.slots)
        # Keyboard layouts and disconnected pad layouts stay editable.
        rows = {f"k{p}": (p, "keys", None, f"P{p+1} · " + t("Keyboard")) for p in (0, 1)}
        for d in pads:
            p = players.get(d.slot)
            rows[d.key] = (p, "pad", d.slot, (f"P{p+1} · " if p is not None else "") + d.name)
        for p in (0, 1):
            if p not in players.values():
                rows[f"p{p}"] = (p, "pad", None, f"P{p+1} · " + t("No pad"))
        self.rows = rows
        if self.chosen not in rows or (self.last is None and pads):
            self.chosen = pads[0].key if pads else "k0"
        self.player, self.kind, self.slot, _ = rows[self.chosen]
        self.keyboard = self.kind == "keys"
        self._fill_devices()
        self.sony = self.slot is not None and self.slot >= 4
        self.modes = [s for s in MODES if s != "custom" or m.custom_available() or m.local_setup() == "custom"]
        self.mode.configure(values=[t(MODES[s]) for s in self.modes])
        self.mode.current(self.modes.index(m.local_setup()))
        self.presets = [s for s, _ in ini.presets_for(self.kind)]
        selected = m.current_preset(self.player or 0, self.kind)
        if selected == "custom":
            self.presets.append(selected)
        self.preset.configure(values=[t(PRESETS[s]) for s in self.presets])
        self.preset.current(self.presets.index(selected))
        self.role_title.configure(text=t("Keyboard") if self.keyboard else t("Plays as"))
        if self.keyboard:
            self.role.configure(values=[t("Off"), t("On")])
            self.role.current(int(m.players[self.player].keyboard))
        else:
            pinned = m.pinned_player(self.slot) if self.slot is not None else None
            self.role.configure(values=[t("Auto"), "P1", "P2"])
            self.role.current(0 if pinned is None else pinned + 1)
        self._show(self.normal)
        if self.player is None:
            self.preset.configure(state="disabled")
            message = message or t("Cannot use this setup. Disconnect other pads or choose another player.")
        if not self.keyboard and self.slot is None:
            self.role.configure(state="disabled")
        for i, button in enumerate(self.normal):
            disabled = self.player is None or (i in (0, 1, 4) and not self.keyboard and self.slot is None)
            button.state(["disabled" if disabled else "!disabled"])
        for action in ini.PAGE_SLOT_IDS:
            buttons = sources(m, self.player, self.kind, action) if self.player is not None else ()
            self.list.set(action, "input", " / ".join(self._source_name(s) for s in buttons) or "—")
        for button in (self.btn_all, self.btn_dirs):
            button.state(["disabled" if self.btn_one.instate(["disabled"]) else "!disabled"])
        self._preset_state()
        if keyboard_overlap(m):
            warning = t("Both players use the same keys. Change one layout.")
            message = warning if not message or message == warning else message + " " + warning
        if not message and self.slot is not None:
            message = (f"↑ ↓ · {t('Select')}     {self._source_name('A')} · {t('Change')}     "
                       f"{self._source_name('Y')} · {t('Clear')}")
        self.status.configure(text=message or t("Choose a game button to change or add a binding."))

    def _source_name(self, source):
        return PS_NAMES.get(source, source) if self.sony else source

    def _mode(self):
        name = self.modes[self.mode.current()]
        if name != self.model.local_setup():
            self._save(lambda m: m.set_local_setup(name))

    def _preset_state(self):
        disabled = self.player is None or self.presets[self.preset.current()] == "custom"
        self.btn_apply.state(["disabled" if disabled else "!disabled"])

    def _preset(self):
        name = self.presets[self.preset.current()]
        if name != "custom":
            self._save(lambda m: m.apply_preset(self.player, self.kind, name))

    def _role(self):
        index = self.role.current()
        if self.keyboard:
            self._save(lambda m: setattr(m.players[self.player], "keyboard", bool(index)))
        else:
            self._save(lambda m: route(m, self.slots, self.slot, index - 1 if index else None))

    def _reset(self):
        self._save(lambda m: m.reset(self.player, self.kind))

    def _clear(self):
        if self.pending or self.player is None:
            return
        action = self.list.focus()
        if action not in ini.PAGE_SLOT_IDS:
            return
        if action in ini.COMBO_TARGETS:
            self._save(lambda m: m.clear_combo(self.player, self.kind, action))
        else:
            self._save(lambda m: m.set_plain(self.player, self.kind, action, []))

    def _begin(self, add=False):
        if self.pending or self.player is None or (not self.keyboard and self.slot is None):
            return
        if self.running():
            self.status.configure(text=t("Close the game to change controls."))
            return
        if self.list.focus() not in ini.PAGE_SLOT_IDS:
            return
        self.pending = self.list.focus()
        self.adding = add
        self.started = time.monotonic()
        self._show(self.capture)
        prompt = t("Press a key") if self.keyboard else t("Press a pad button")
        self.status.configure(text=f"{prompt} · {label(self.pending)}   (Esc)")
        self.status.focus_set()

    def _test(self):
        self._begin()
        if self.pending:
            self.pending = "test"
            self._test_input()

    def _test_input(self):
        if self.keyboard:
            read = self.key_reader.get_state
            held = {name for vk, name in ini.VK_NAME.items() if read and self.front() and read(vk) & 0x8000}
        else:
            held = next((d.held for d in self.reader.devices if d.key == self.chosen), ())
        slots = [s for s in ini.SLOT_IDS if set(self.model.sources(self.player, self.kind, s)).intersection(held)]
        text = " + ".join(label(s) for s in slots) or (t("Press a key") if self.keyboard else t("Press a pad button"))
        self.status.configure(text=f"{t('Test')} · {text}   (Esc)")

    def _capture_key(self, event):
        if not self.pending:
            return
        if event.keysym == "Escape":
            self._cancel()
        elif self.keyboard and not self.conflict and self.pending != "test":
            key = KEY_NAMES.get(event.keysym) or ini.VK_NAME.get(event.keycode)
            if key and key not in ini.GAME_KEYS:
                self._captured(key)
            else:
                self.status.configure(text=t("Choose another key."))
        return "break"

    def _captured(self, source):
        self.source = source
        owners = self.model.holders(self.player, self.kind, source)
        if self.pending in owners:
            self._skip()
            return
        if not owners:
            self._accept(False)
            return
        self.conflict = owners
        can_swap = not self.adding and len(owners) == 1 and sources(
            self.model, self.player, self.kind, self.pending)
        self.available = self.choices if can_swap else self.choices[1:]
        self._show(self.available)
        self.default = self.available[0]
        self.default.focus_set()
        self.status.configure(text=f"{self._source_name(source)} · {', '.join(map(label, owners))} → {label(self.pending)}")

    def _accept(self, swap):
        action, owners = self.pending, self.conflict
        self.pending = self.conflict = None
        message = (t("Swapped") + f" · {label(action)} ↔ {label(owners[0])}" if swap
                   else t("Changed") + f" · {label(action)} ← {self._source_name(self.source)}")
        self._save(lambda m: bind(m, self.player, self.kind, action, self.source, self.adding, swap), message)
        self.list.focus_set()
        self._advance()

    def _cancel(self, message=None):
        self.sequence = []
        self.pending = self.conflict = None
        self._refresh(message or t("Nothing changed."))
        if self.visible and self.front():
            self.list.focus_set()

    def _press(self, now, key, pressed):
        if now > self.last_time:
            self.last, self.last_time = key, now
        if not self.visible or self.running() or key not in self.rows:
            return
        if self.pending:
            if key != self.chosen or now <= self.started:
                return
            if self.pending == "test":
                return
            if self.conflict:
                if "B" in pressed:
                    self._cancel()
                elif "A" in pressed:
                    self.default.invoke()
                elif pressed & {"DLEFT", "LLEFT", "DRIGHT", "LRIGHT"}:
                    step = -1 if pressed & {"DLEFT", "LLEFT"} else 1
                    idx = (self.available.index(self.default) + step) % len(self.available)
                    self.default = self.available[idx]
                    self.default.focus_set()
            elif len(pressed) == 1:
                self._captured(next(iter(pressed)))
            else:
                self.status.configure(text=t("Press one button at a time."))
            return
        if self.chosen != key:
            self.chosen = key
            self._refresh()
            return
        if not self.pad_var.get():
            return
        if pressed & {"DUP", "LUP", "DDOWN", "LDOWN"}:
            index = ini.PAGE_SLOT_IDS.index(self.list.focus()) if self.list.focus() in ini.PAGE_SLOT_IDS else 0
            index += -1 if pressed & {"DUP", "LUP"} else 1
            self._select(ini.PAGE_SLOT_IDS[index % len(ini.PAGE_SLOT_IDS)])
        elif pressed == {"A"}:
            self._begin()
        elif pressed == {"Y"}:
            self._clear()

    def _tick(self):
        front = self.front if self.visible or not self.parent_front else self.parent_front
        self.reader.hwnd = front.hwnd if not self.running() else 0
        active = front() and not self.running()
        if self.visible:
            if self.pending and (not active or self.pending != "test" and not self.conflict
                                 and time.monotonic() - self.started > 12):
                self._cancel()
            elif self.pending == "test":
                self._test_input()
            if self.known != tuple((d.key, d.slot) for d in self.reader.devices):
                if self.pending:
                    self._cancel()
                else:
                    self._refresh()
            self._live()
        while True:
            try:
                event = self.reader.presses.get_nowait()
            except queue.Empty:
                break
            if active:
                self._press(*event)
        self.timer = self.after(30 if self.visible else 90, self._tick)
