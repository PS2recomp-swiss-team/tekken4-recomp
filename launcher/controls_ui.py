"""T5DR controls window. T4 uses per-player controls.ini and XInput/Sony HID."""
import time
import tkinter as tk
from tkinter import ttk

from scroll_area import VScroll
from t4_i18n import t
from t4lobby import theme, dialogs
import t4_controls_ini as ini


class ControlsLayout:
    def _build(self):
        from t4_controls import label
        top, px = self, self.px
        top.columnconfigure(0, weight=1)
        top.rowconfigure(2, weight=1)
        heading = ttk.Frame(top)
        heading.grid(row=0, column=0, sticky="we", padx=16, pady=(12, 0))
        ttk.Label(heading, text=t("Controls"), style="H1.TLabel").pack(side="left")
        self.intro_var = tk.StringVar(value=t(
            "Press a button on a controller to pick it, then set its buttons. The game reads the file when it starts."))
        intro = ttk.Frame(top)
        intro.grid(row=1, column=0, sticky="we", padx=16, pady=(0, 6))
        intro.columnconfigure(0, weight=1)
        ttk.Label(intro, textvariable=self.intro_var, style="Muted.TLabel", wraplength=px(800), justify="left").grid(
            row=0, column=0, sticky="we")
        ttk.Label(intro, text=t("Online, only player 1 plays"), style="Muted.TLabel", wraplength=px(800), justify="left").grid(
            row=1, column=0, sticky="we", pady=(4, 0))
        setup = ttk.Frame(heading)
        setup.pack(side="right")
        ttk.Label(setup, text=t("Players on this PC")).pack(side="left")
        self.mode = ttk.Combobox(setup, state="readonly", width=22)
        self.mode.pack(side="left", padx=8)
        self.mode.bind("<<ComboboxSelected>>", lambda _: self._mode())
        self.btn_swap = ttk.Button(setup, text=t("Swap players"), command=self._swap_players)
        self.btn_swap.pack(side="left")
        body = ttk.Frame(top)
        body.grid(row=2, column=0, sticky="nsew", padx=12)
        body.columnconfigure(0, weight=3)
        body.columnconfigure(1, weight=2, minsize=px(380))
        body.rowconfigure(1, weight=1)

        # --- players
        pl = ttk.LabelFrame(body, text="  " + t("Controllers") + "  ", padding=(8, 4))
        pl.grid(row=0, column=0, columnspan=2, sticky="we", pady=(0, 6))
        pl.columnconfigure(0, weight=1)
        self.tv_players = ttk.Treeview(pl, columns=("lamp", "player", "device", "state"), show="headings", height=3,
                                       selectmode="browse")
        for col, head, w, stretch in (("lamp", "", 28, False), ("player", t("Player"), 80, False),
                                      ("device", t("Controller"), 380, True), ("state", t("Pressed now"), 320, True)):
            self.tv_players.heading(col, text=head)
            self.tv_players.column(col, width=px(w), stretch=stretch, anchor="center" if col == "lamp" else "w")
        self.tv_players.tag_configure("lit", foreground=theme.C["ok"])
        self.tv_players.grid(row=0, column=0, sticky="we")
        self.tv_players.bind("<<TreeviewSelect>>", self._choose)
        scroll = ttk.Scrollbar(pl, orient="vertical", command=self.tv_players.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.tv_players.configure(yscrollcommand=scroll.set)
        self.pad_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(pl, text=t("Move through this window with the controller"), variable=self.pad_var).grid(
            row=1, column=0, sticky="w", pady=4)
        # --- the buttons
        bt = ttk.LabelFrame(body, text="  " + t("Buttons") + "  ", padding=(8, 4))
        bt.grid(row=1, column=0, sticky="nsew", padx=(0, 8))
        bt.columnconfigure(0, weight=1)
        bt.rowconfigure(1, weight=1)
        self.head_var = tk.StringVar()
        ttk.Label(bt, textvariable=self.head_var, style="H2.TLabel").grid(row=0, column=0, columnspan=2, sticky="w")
        self.list = ttk.Treeview(bt, columns=("input",), show="tree headings", selectmode="browse", height=10)
        self.list.heading("#0", text=t("Game button"))
        self.list.column("#0", width=px(235), minwidth=px(155))
        self.list.column("input", width=px(180), minwidth=px(110))
        self.list.tag_configure("live", background=theme.C["sel"])
        for gid, title in (("attack", t("Attack buttons")), ("macro", t("Several buttons with one press (macros)")),
                           ("menu", t("Start, Select and the other buttons")), ("dir", t("Directions"))):
            group = "g:" + gid
            self.list.insert("", "end", iid=group, text=title, open=True)
            for slot in ini.PAGE_SLOT_IDS:
                if ini.GROUP[slot] == gid:
                    self.list.insert(group, "end", iid=slot, text=label(slot), values=("-",))
        self._select("1")
        self.list.bind("<Double-1>", lambda e: self._begin() if self.list.identify_row(e.y) in ini.PAGE_SLOT_IDS else None)
        self.list.bind("<Return>", lambda _: self._begin())
        self.list.bind("<Delete>", lambda _: self._clear())
        sb = ttk.Scrollbar(bt, orient="vertical", command=self.list.yview)
        self.list.configure(yscrollcommand=sb.set)
        self.list.grid(row=1, column=0, sticky="nsew", pady=(4, 0))
        sb.grid(row=1, column=1, sticky="ns", pady=(4, 0))
        row = ttk.Frame(bt)                 # two rows of two: narrow enough in every language
        row.grid(row=2, column=0, columnspan=2, sticky="we", pady=(6, 0))
        self.btn_all = ttk.Button(row, text=t("Set up all buttons"), command=self.start_all)
        self.btn_all.grid(row=0, column=0, sticky="we")
        self.btn_dirs = ttk.Button(row, text=t("Set up directions"), command=self.start_directions)
        self.btn_dirs.grid(row=0, column=1, sticky="we", padx=(6, 0))
        self.btn_one = ttk.Button(row, text=t("Set selected"), command=self._begin)
        self.btn_one.grid(row=1, column=0, sticky="we", pady=(4, 0))
        self.btn_clear = ttk.Button(row, text=t("Clear"), command=self._clear)
        self.btn_clear.grid(row=1, column=1, sticky="we", padx=(6, 0), pady=(4, 0))

        # --- options
        options = ttk.Frame(body)
        options.grid(row=1, column=1, sticky="nsew")
        self.options_scroll = VScroll(options, px)
        op = self.options_scroll.inner
        op.columnconfigure(0, weight=1)
        lay = ttk.LabelFrame(op, text="  " + t("Layout") + "  ", padding=(8, 4))
        lay.grid(row=0, column=0, sticky="we")
        lay.columnconfigure(0, weight=1)
        self.preset = ttk.Combobox(lay, state="readonly", width=20)
        self.preset.grid(row=0, column=0, sticky="we")
        self.preset.bind("<<ComboboxSelected>>", lambda _: self._preset_state())
        r2 = ttk.Frame(lay)
        r2.grid(row=1, column=0, sticky="we", pady=6)
        self.btn_apply = ttk.Button(r2, text=t("Use this layout"), command=self._preset)
        self.btn_apply.pack(side="left")
        self.btn_reset = ttk.Button(r2, text=t("Reset to defaults"), command=self._reset)
        self.btn_reset.pack(side="left", padx=6)
        pt = ttk.LabelFrame(op, text="  " + t("Player") + "  ", padding=(8, 6))
        pt.grid(row=1, column=0, sticky="we", pady=6)
        pt.columnconfigure(1, weight=1)
        self.role_title = ttk.Label(pt)
        self.role_title.grid(row=0, column=0, sticky="w", padx=(0, 8))
        self.role = ttk.Combobox(pt, state="readonly", width=10)
        self.role.grid(row=0, column=1, sticky="we")
        self.role.bind("<<ComboboxSelected>>", lambda _: self._role())
        self.options = [self.mode, self.preset, self.role]
        for box in self.options:
            for event in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                box.bind(event, lambda _e: "break")
        self.btn_add = ttk.Button(pt, text=t("Add"), command=lambda: self._begin(True))
        self.btn_add.grid(row=1, column=0, pady=(6, 0), sticky="we")
        self.btn_test = ttk.Button(pt, text=t("Test"), command=self._test)
        self.btn_test.grid(row=1, column=1, pady=(6, 0), sticky="we", padx=(8, 0))
        self.options_scroll.adopt()
        self.options_scroll.refresh()
        self.normal = [self.btn_one, self.btn_add, self.btn_clear, self.btn_reset, self.btn_test]
        self.actions = ttk.Frame(top)
        self.actions.grid(row=3, column=0, sticky="we", padx=16, pady=(4, 0))
        self.capture = self._buttons([(t("Skip"), self._skip), (t("Cancel"), self._cancel)])
        self.choices = self._buttons([(t("Swap"), lambda: self._accept(True)),
                                      (t("Replace"), lambda: self._accept(False)), (t("Cancel"), self._cancel)])
        bar = ttk.Frame(top, padding=(16, 6))
        bar.grid(row=4, column=0, sticky="we")
        bar.columnconfigure(0, weight=1)
        self.status = ttk.Label(bar, style="Muted.TLabel", width=1, wraplength=px(545), justify="left")
        self.status.grid(row=0, column=0, sticky="we")
        self.status.bind("<KeyPress>", self._capture_key)
        self.btn_save = ttk.Button(bar, text=t("Save"), command=self.do_save)
        self.btn_save.grid(row=0, column=1, padx=4)
        self.btn_revert = ttk.Button(bar, text=t("Revert"), command=self.do_revert)
        self.btn_revert.grid(row=0, column=2, padx=4)
        ttk.Button(bar, text=t("Close"), command=self.close).grid(row=0, column=3, padx=(4, 0))
        self.dirty = False
        self.sequence = []
        self._show(self.normal)

    def _show(self, buttons):
        normal = buttons is self.normal
        for b in self.actions.winfo_children():
            b.pack_forget()
        if not normal:
            for b in buttons:
                b.pack(side="left", padx=(0, self.px(6)))
        for box in self.options:
            box.configure(state="readonly" if normal else "disabled")
        for widget in (*self.normal, self.btn_swap, self.btn_apply, self.btn_all, self.btn_dirs,
                       self.list, self.tv_players):
            widget.state(["!disabled" if normal else "disabled"])
        for widget in (self.btn_save, self.btn_revert):
            widget.state(["!disabled" if normal and self.dirty else "disabled"])

    def _choose(self, event):
        keys = self.tv_players.selection()
        if self.pending or not keys or keys[0] == self.chosen or keys[0] not in self.rows:
            return
        self.last = self.chosen = keys[0]
        self.last_time = time.monotonic()
        self._refresh()

    def _fill_devices(self):
        self.list.heading("input", text=t("Key") if self.keyboard else t("Controller button"))
        for key in self.tv_players.get_children():
            if key not in self.rows:
                self.tv_players.delete(key)
        for i, (key, (p, kind, slot, name)) in enumerate(self.rows.items()):
            if not self.tv_players.exists(key):
                self.tv_players.insert("", "end", iid=key)
            self.tv_players.move(key, "", i)
            self.tv_players.item(key, values=("", f"P{p + 1}" if p is not None else "—",
                                              name.split(" · ", 1)[-1], ""))
        if self.tv_players.selection() != (self.chosen,):
            self.tv_players.selection_set(self.chosen)
            self.tv_players.see(self.chosen)
        self.head_var.set(self.rows[self.chosen][-1])
        self._held = None

    def _live(self):
        active = {d.key: d.held for d in self.reader.devices}
        if self.front():
            read = self.key_reader.get_state
            keys = {name for vk, name in ini.VK_NAME.items() if read and read(vk) & 0x8000}
            for p in (0, 1):
                active[f"k{p}"] = keys.intersection(set().union(*self.model.effective(p, "keys").values()))
        if self._held == active:
            return
        self._held = active
        for key in self.rows:
            held = active.get(key, ())
            self.tv_players.set(key, "lamp", "●" if held else "")
            self.tv_players.set(key, "state", " + ".join(sorted(held)))
            self.tv_players.item(key, tags=("lit",) if held else ())
        held = active.get(self.chosen, ())
        for action in ini.PAGE_SLOT_IDS:
            lit = self.player is not None and set(held).intersection(
                self.model.plain_sources(self.player, self.kind, action))
            self.list.item(action, tags=("live",) if lit else ())

    def _swap_players(self):
        def swap(model):
            # Controls.ini's defaults differ for P1 and P2. Preserve effective keys, including unbound ones.
            mappings = [model.effective(p, "keys") for p in (0, 1)]
            old = model.resolve(self.slots)
            model.players.reverse()
            for p, player in enumerate(model.players):
                player.index = p
                player.maps["keys"] = mappings[1 - p]
            # Auto slots otherwise keep their old order even after the swap.
            for slot, player in old.items():
                if slot < 4:
                    model.assign_pad(slot, 1 - player)
            if any(model.resolve(self.slots).get(slot) != 1 - p for slot, p in old.items()):
                raise ValueError("fixed controller order")
        self._save(swap)

    def start_all(self):
        self.sequence = list(ini.SLOT_IDS)
        self._advance()

    def start_directions(self):
        self.sequence = [s for s in ini.SLOT_IDS if ini.GROUP[s] == "dir"]
        self._advance()

    def _advance(self):
        if self.sequence:
            self._select(self.sequence.pop(0))
            self._begin()

    def _skip(self):
        self.pending = self.conflict = None
        self._refresh()
        self._advance()

    def do_save(self):
        if self.running():
            self.status.configure(text=t("Close the game to change controls."))
            return False
        try:
            if self.stamp is None or self._stamp() != self.stamp:
                self.status.configure(text=t("Controls changed. Try again."))
                return False
            self.model.save()
            self.stamp = self._stamp()
        except (OSError, UnicodeError):
            self.status.configure(text=t("Could not save controls.ini. Check file permissions."))
            return False
        self.dirty = False
        self._reload(t("Controls saved."))
        return True

    def do_revert(self):
        self.dirty = False
        self._reload(t("Changes undone."))

    def close(self):
        if self.pending:
            self._cancel()
        if self.dirty:
            answer = dialogs.ask_yes_no_cancel(t("Controls"), t("Save the changes to controls.ini?"), parent=self.root)
            if answer is None or (answer and not self.do_save()):
                return
            self.dirty = False
        self.root.withdraw()


def install(app):
    """Keep the last input source even before the player opens the controls dialog."""
    if getattr(app, "_controls_dlg", None) is not None:
        return app._controls_dlg
    from t4_controls import ControlsPage
    top = tk.Toplevel(app)
    top.withdraw()
    top.transient(app)
    px = theme.apply(app).px
    top.title(t("Controls") + " - Tekken 4 Online")
    sw, sh = top.winfo_screenwidth(), top.winfo_screenheight()
    w, h = min(px(1040), sw - 40), min(px(880), sh - 80)      # (room for the longer languages)
    top.minsize(min(px(880), w), min(px(640), h))
    top.geometry("%dx%d" % (w, h))
    top.update_idletasks()
    page = ControlsPage(top, app.busy, track_parent=app)
    page.pack(fill="both", expand=True)
    top.protocol("WM_DELETE_WINDOW", page.close)
    top.bind("<Escape>", lambda _e: page._cancel() if page.pending else page.close())
    app._controls_dlg = page
    return page


def open_controls(app):
    page = install(app)
    top = page.root
    if not top.winfo_ismapped():
        x = min(max(app.winfo_rootx() + 30, 0), max(0, app.winfo_screenwidth() - top.winfo_width() - 30))
        y = min(max(app.winfo_rooty() + 30, 0), max(0, app.winfo_screenheight() - top.winfo_height() - 75))
        top.geometry("+%d+%d" % (x, y))
        top.deiconify()
    top.lift()
    top.focus_set()
    return top
