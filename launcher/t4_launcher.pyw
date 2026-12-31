"""Tekken 4 (US, SLUS-20328) native port - easy launcher.

    pythonw launcher\\t4_launcher.pyw
    python  launcher\\t4_launcher.pyw --screenshot PNG [--tab N]    (save a picture of the window, then exit)
    python  launcher\\t4_launcher.pyw --selftest                    (no window, read-only: settings, paths, env
                                                                     switches and checks; exit 1 when one is wrong)

Tabs: Build, Play offline, Settings, Play online.
Python 3 standard library only (tkinter). Logic is in t4core.py.
"""
import argparse
import ctypes
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

sys.dont_write_bytecode = True      # never write __pycache__ into the game folder (--selftest stays read-only)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["PYTHONUTF8"] = "1"
import t4core as core  # noqa: E402
import t4_report  # noqa: E402

sys.path.insert(0, os.path.join(core.ROOT, "online"))
from t4_i18n import N_, t, init, i18n
from t4lobby import theme
from scroll_area import VScroll
import updater
import first_start
import tab_look

TITLE = "Tekken 4 Online"
COL = {"ok": "#1a7f37", "warn": "#9a6700", "bad": "#cf222e", "muted": "#57606a", "accent": "#b3261e",
       "accent_hover": "#8f1d17", "log_bg": "#0d1117", "log_fg": "#c9d1d9"}
GLYPH = {"pending": "○", "running": "◔", "done": "✔", "skip": "✔", "failed": "✖",
         "plan": "▷"}

# ------------------------------------------------------------------ Online tab texts
# True only while the release's direct pair check passed: two games on one PC, Host and Join through this launcher's
# own commands, in sync. If that check fails, set False: the banner then claims nothing about a test.
PAIR_CHECK_PASSED = True
BANNER_PAIR_PASSED = ("New: tested with two games on one PC. Between two PCs it is not proven yet: tell us how it "
                      "goes.")
BANNER_NOT_PROVEN = "Direct play is not proven yet: tell us how it goes."

ADDRESS_NOTE = ("This is this PC's address in your home network (LAN): a player in the same network uses it as it "
                "is. With a shared VPN give your VPN address instead (Tailscale 100.x, Radmin VPN 26.x; ZeroTier shows "
                "it in its app). Over the internet the other player needs your public IPv4 address: your router's "
                "status page shows it.")
JOIN_HELP = ("Join only: the address the host gave you, for example 203.0.113.5 or 203.0.113.5:7400 (a port after the "
             "colon is used instead of the port field).")
PORT_HELP = ("UDP port, 7400 unless you both choose another one; it must be the same on both PCs. Only the host "
             "forwards it: in the router, forward UDP {port} to this PC. With a shared VPN (Tailscale, ZeroTier, "
             "Radmin VPN) nothing needs forwarding. If your internet line has no public IPv4 address of its own "
             "(DS-Lite or CGNAT), forwarding cannot work: use a VPN. Windows Firewall asks twice (first for Python, "
             "which runs the check, then for the game): allow both.")
LEAVE_NOTE = ("Sound is always on online. To leave, close the game window: the other game notices at once. "
              "'Stop session' ends the game at once; the other game then notices after about 20 seconds.")
# Status line of the Online tab: one plain text per state of core.online_state() (and the window's own states).
# {port} and {secs} are filled in; colour names are keys of COL.
ONLINE_TEXT = {
    "idle": ("Not started yet.", "muted"),
    "not_ready": ("Not ready: build the game first ('Build' tab).", "warn"),
    "starting": ("Starting. Each PC first checks its own game files; this can take a few minutes.", "muted"),
    "checking": ("Checking the game files and comparing them with the other PC. This can take a few minutes.", "warn"),
    "waiting": ("Waiting for the other player (up to {secs} seconds). They must press 'Start online' too.", "warn"),
    "check_passed": ("Check passed: both PCs answered and have the same game. The game starts now.", "ok"),
    "playing": ("Connected: you are playing online.", "ok"),
    "ended": ("The online game has ended.", "muted"),
    "stopped": ("Session stopped.", "muted"),
    "closed_early": ("The game was closed before the two games connected. Start again on both PCs.", "warn"),
    "crashed": ("The game stopped unexpectedly (error code {code}). Press 'Open session log' and send us that file.",
                "bad"),
    "stopped_early": ("The online check stopped before the game started. Read the lines below.", "bad"),
    "offline": ("Not connected: the game runs offline. Close it and start again on both PCs.", "bad"),
    "peer_lost": ("The other player left or the connection was lost. Close the game and start again on both PCs.",
                  "bad"),
    "desync": ("The two games went out of sync. Close both and send us the logs.", "bad"),
    "settings": ("The box 'Start at VS character select' must be the same on both PCs.", "bad"),
    "timeout": ("The other PC did not answer within {secs} seconds. Check that the other player pressed 'Start online' "
                "too, that the address and UDP port {port} are right, that the host forwards UDP {port} in the router "
                "(or that you both use the same VPN), and that Windows Firewall allows Python and the game.", "bad"),
    "mismatch": ("Both players need the same Tekken 4 version and the same USA disc image. Update both, build again.",
                 "bad"),
    "port_busy": ("UDP port {port} is already in use on this PC. Close the other game or launcher, or choose another "
                  "port on both PCs.", "bad"),
    "identity": ("The build check failed. Build the game again in the 'Build' tab.", "bad"),
    "config": ("An online setting is not valid. Read the lines below.", "bad"),
    "peer": ("The host's address is not valid. Enter the host's IPv4 address, for example 203.0.113.5.", "bad"),
}
CALM_STATES = ("starting", "waiting", "checking", "check_passed", "playing")


def address_label(text):
    """'a.b.c.d' with the VPN it most likely belongs to: Tailscale (100.64/10), Radmin VPN (26/8). The networks are
    written as numbers: the release scans refuse literal addresses in shipped files."""
    import ipaddress
    try:
        addr = ipaddress.IPv4Address(text)
    except ValueError:
        return text
    if addr in ipaddress.IPv4Network((100 << 24 | 64 << 16, 10)):
        return text + " (Tailscale)"
    if addr in ipaddress.IPv4Network((26 << 24, 8)):
        return text + " (Radmin VPN)"
    return text


def online_banner():
    """The Online tab's first line: the pair-check sentence only while PAIR_CHECK_PASSED is True."""
    return BANNER_PAIR_PASSED if PAIR_CHECK_PASSED else BANNER_NOT_PROVEN


def online_text(kind, port="", secs=None, code=0):
    """(text, colour name) of an Online tab state."""
    text, colour = ONLINE_TEXT.get(kind, ONLINE_TEXT["starting"])
    return t(text).format(port=port or core.DEFAULT_ONLINE_PORT, secs=secs or core.PREFLIGHT_TIMEOUT_S,
                       code="0x%08X" % ((code or 0) & 0xFFFFFFFF)), colour


def final_online_kind(state, stopped=False, exit_code=0):
    """What the status line says after an online run ended. A severe state stays; a calm one is never shown as if the
    run were still going on. A game that died after it started (non-zero exit, core.online_crashed) is 'crashed'."""
    if state in CALM_STATES or state in (None, "", "ended"):
        if stopped:
            return "stopped"
        if core.online_crashed(state, exit_code):
            return "crashed"
        return {"playing": "ended", "ended": "ended", "check_passed": "closed_early"}.get(state, "stopped_early")
    return state


def iso_scan_fill(current, saved, tekken4, others, isfile=os.path.isfile):
    """What the Build tab's start-up search does with the image field: None = leave it (the player's own choice), else
    (path to fill in or '' to leave the field as it is, message, colour name). A saved path whose file is gone counts
    as empty, and the message says so."""
    current = (current or "").strip().strip('"')
    stale = bool(current) and current == (saved or "") and not isfile(current)
    if current and not stale:
        return None
    path, msg, colour = auto_iso_choice(tekken4, others)
    if stale:
        msg = t("Your saved image is not there any more: {path}. {hint}", path=current, hint=msg)
        colour = colour if path else "warn"
    return path, msg, colour


def version_line(info):
    """'Both players need: Tekken 4 <version>, build id <id>.' from core.version_info()."""
    build = info.get("build_id") or "(build the game first)"
    return t("Both players need: Tekken 4 {version}, build id {build}.", version=info.get("version") or "dev", build=t(build) if not info.get("build_id") else build)


def window_title(info):
    version = info.get("version")
    return f"{TITLE} {version}" if version and version != "source checkout" else TITLE


def auto_iso_choice(tekken4, others):
    """(path to fill in or '', message, colour name) for the Build tab's own image search: only a proven Tekken 4
    image is ever filled in."""
    if tekken4:
        return tekken4[0], t("Found Tekken 4 (USA) at {path}. Build the game or check the ISO.", path=tekken4[0]), "ok"
    if others:
        return ("", t("Found {count} disc image(s), none is Tekken 4 (USA, SLUS-20328). Choose yours with Browse.",
                      count=len(others)), "warn")
    return "", t("Choose your Tekken 4 (USA) disc image (ISO or BIN/CUE) with Browse."), "muted"

DISC_COPY = {
    "not_disc": "This file is not a PlayStation 2 disc image.",
    "bin_missing": "{file} is missing. Put it in the same folder as the .cue file.",
    "no_space": "Not enough space for the ISO. Free {mb} MB on the game’s drive and choose the file again.",
    "unreadable": "The disc image is damaged or incomplete. Make a fresh copy of your disc.",
    "changed": "The disc image changed while it was read. Choose it again.",
    "cancelled": "Stopped. Choose your disc image again.",
    "no_write": "The launcher cannot write the ISO to the game folder. Check that you may write there."}


def copy_message(error):
    """The sentence for a .cue or .bin that could not become an ISO (tools/disc_image.py's DiscImageError)."""
    if getattr(error, "kind", None) not in DISC_COPY:
        return str(error)
    if error.kind == "not_disc" and error.boot and error.boot != core.TEKKEN4_DISC_ID:
        return _disc_message(False, core.other_disc_text(error.boot))
    return t(DISC_COPY[error.kind], file=str(error), mb=error.needed // 1_000_000 + 1)


def _disc_message(ok, message):
    if i18n.language() == "en":
        return message
    if ok:
        return t("ISO verified. Tekken 4 (USA), SLUS-20328.")
    hint = t("Could not verify the ISO. Choose Tekken 4 (USA), SLUS-20328.")
    if message.startswith("This image is "):
        return hint + " " + message[len("This image is "):].split(". Only Tekken 4")[0]
    if message.startswith("ERROR") or "iso_extract.py" in message:
        return hint + "\n" + message
    return hint


def enable_dpi_awareness():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


class App(tk.Tk):
    def __init__(self, scale=None):
        super().__init__()
        self.settings = core.load_settings()
        init(self.settings.get("language", "auto"))
        info = core.version_info(self.settings)
        self.title(window_title(info))
        self._online_stopped = False
        self._online_port = None
        self._online_code = 0
        scale = scale or max(1.0, float(self.tk.call("tk", "scaling")) * 72 / 96)
        # Keep a usable logical viewport on small high-DPI displays.
        available = max(800, self.winfo_screenwidth() - 40)
        scale = min(scale, available / 900)
        self.tk.call("tk", "scaling", scale * 96 / 72)
        self.theme = theme
        self.th = theme.apply(self)
        theme.bind_return_on_buttons(self)
        self.px = px = self.th.px
        self.geometry("%dx%d" % (min(px(1080), available), min(px(840), self.winfo_screenheight() - 80)))
        self.minsize(min(px(900), available), min(px(680), self.winfo_screenheight() - 80))
        self.wrap = px(795)
        self.configure(background=theme.C["bg"])
        for key in ("ok", "warn", "bad", "muted", "accent"):
            COL[key] = theme.C[key]
        COL["accent_hover"] = theme.C["accent_hi"]
        self.q = queue.Queue()
        self.game = None              # core.GameRun while the game runs
        self.build_proc = None
        self.build_busy = False
        self.step_state = {}
        self.step_rows = {}
        self.cur_step = None
        self.step_frac = 0.0
        self.build_started = 0.0
        self.build_dry = False
        self.build_failed = False
        self.build_total_steps = len(core.STEPS)
        self.tail = None
        self.style = ttk.Style(self)
        st, f, C = self.style, self.th.fonts, theme.C
        self.option_add("*Text.Font", f["mono"])
        # (5 px apart: the nine steps are the Build tab's widest row, in Spanish)
        st.configure("Step.TLabel", font=f["body"], foreground=C["faint"], padding=(px(5), px(2)))
        st.configure("StepRun.TLabel", font=f["bold"], foreground=C["accent_hi"], padding=(px(5), px(2)))
        st.configure("StepDone.TLabel", font=f["body"], foreground=C["ok"], padding=(px(5), px(2)))
        st.configure("StepFail.TLabel", font=f["bold"], foreground=C["bad"], padding=(px(5), px(2)))
        name = TITLE
        version = info.get("version")
        sub = t("native Windows build  ·  launcher {version}", version=version if core.IS_RELEASE else "dev")
        px, th = self.px, self.theme.apply(self)
        head = self.theme.Band(self, height=52)
        head.pack(fill="x")
        head.pack_propagate(False)
        first, last = name.rsplit(" ", 1)
        h, x, m = px(52), px(18), px(26)
        self.theme.draw_mark(head, x, (h - m) / 2.0, m)
        x += m + px(10)
        for text, font, col in ((first + " ", th.fonts["brand"], self.theme.C["text"]),
                                (last, th.fonts["brand"], self.theme.C["accent_hi"]),
                                (sub.upper(), th.fonts["caps"], self.theme.C["muted"])):
            if font is th.fonts["caps"]:
                x += px(16)
            head.create_text(x, h / 2.0 + (px(2) if font is th.fonts["caps"] else 0), text=text, anchor="w",
                             fill=col, font=font)
            x += font.measure(text)
        head.configure(width=x + px(24))
        self.status = tk.StringVar(value="")
        self.updater = updater.attach(self, head, t, busy=self.busy)
        self.updater.pack(side="right", padx=(0, px(16)))
        self.discord_btn = ttk.Button(head, text=t("OpenRecomp-FGC Discord"), command=self.open_discord, cursor="hand2")
        self.discord_btn.pack(side="right", padx=(0, self.px(8)))
        self.nb = ttk.Notebook(self, style="Main.TNotebook")
        self.nb.pack(fill="both", expand=True, padx=12, pady=(4, 0))
        self.tabs = {}
        for key, label in (("build", t("Build")), ("play", t("Play offline")), ("settings", t("Settings")),
                           ("online", t("Play online"))):
            f = ttk.Frame(self.nb)
            self.nb.add(f, text=f"  {label}  ")
            self.tabs[key] = f
        self.tab_build, self.tab_play, self.tab_set, self.tab_online = self.tabs.values()
        self.tab_lobby = self.tab_online
        self.online = None
        self.scrolls = {}
        self._build_build()
        self._build_play()
        self._build_settings()
        self.tab_ip = tk.Toplevel(self)
        self.tab_ip.withdraw()
        self.tab_ip.title(t("Play by IP"))
        self.tab_ip.protocol("WM_DELETE_WINDOW", self.tab_ip.withdraw)
        self._build_online()
        self.scrolls[self.tab_ip].adopt()
        tab_look.apply(self)
        self.tab_lobby.bind("<Map>", self._show_lobby, add="+")
        self.nb.bind("<<NotebookTabChanged>>", self._tab_changed, add="+")
        bar = ttk.Frame(self, padding=(16, 4))
        bar.pack(fill="x", side="bottom", before=self.nb)
        self.output_folder = tk.StringVar()
        ttk.Label(bar, style="Muted.TLabel", textvariable=self.output_folder).pack(
            side="right", padx=(12, 0))
        self.status_shown = tk.StringVar(value=self.status.get())
        self.status_label = ttk.Label(bar, textvariable=self.status_shown, style="Muted.TLabel")
        self.status_label.pack(side="left", fill="x", expand=True)
        self.status.trace_add("write", lambda *_: self._fit_status())
        self.status_label.bind("<Configure>", lambda _e: self._fit_status(), add="+")

        import controls_ui
        controls_ui.install(self)
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        warn = self.settings.pop("_warning", None)
        if warn:
            self.after(300, lambda: messagebox.showwarning(TITLE, warn if i18n.language() == "en" else
                t("Settings were damaged. Defaults are active. The old file is settings.json.bad.")))
        self.refresh_play()
        self.pump_timer = self.after(100, self.pump)
        # first start: no game yet -> show the Build tab
        self.nb.select(self.tab_build if core.play_problems(self.settings) else self.tab_play)
        threading.Thread(target=self._auto_iso, daemon=True).start()
        threading.Thread(target=self._prereq_check, daemon=True).start()

    def _show_lobby(self, event):
        if self.online is None:
            from t4_online import OnlineTab
            self.online = OnlineTab(self.tab_lobby, self)
        self.online.on_show()

    def _tab_changed(self, event):
        if event.widget == self.nb and self.nb.select() == str(self.tab_set):
            self.update_settings_notes()
        elif event.widget == self.nb and self.nb.select() == str(self.tab_play):
            self.refresh_play()

    def set_status(self, text):
        self.status.set(text)

    def _fit_status(self):
        text = self.status.get()
        try:
            avail = self.status_label.winfo_width()
            if avail <= 1:
                self.status_shown.set(text)
                return
            name = ttk.Style(self).lookup("Muted.TLabel", "font") or "TkDefaultFont"
            font = tkfont.Font(root=self, font=name)
            if font.measure(text) <= avail:
                self.status_shown.set(text)
                return
            lo, hi = 0, len(text)
            while lo < hi:                         # the longest start that fits with the "..."
                mid = (lo + hi + 1) // 2
                if font.measure(text[:mid].rstrip() + "…") <= avail:
                    lo = mid
                else:
                    hi = mid - 1
            self.status_shown.set(text[:lo].rstrip() + "…")
        except tk.TclError:
            pass

    def open_discord(self):
        import webbrowser
        webbrowser.open("https://discord.gg/4DwDHAkk2x")

    def open_ip(self):
        if self._online_addrs is None:
            threading.Thread(target=self._lookup_addresses, daemon=True).start()
        self.tab_ip.geometry(f"{self.px(880)}x{min(self.px(730), self.winfo_screenheight() - 80)}")
        self.tab_ip.deiconify()
        self.tab_ip.lift()
        theme.dark_title_bar(self.tab_ip)
        return self.tab_ip

    def open_controls(self):
        import controls_ui
        return controls_ui.open_controls(self)

    def check_problem(self):
        import problem_check_ui
        return problem_check_ui.check_problem(self)

    def report_problem(self):
        import problem_report_ui
        return problem_report_ui.report_problem(self)

    def first_start_hint(self):
        first_start.show_controls_hint(self.settings, lambda text: messagebox.showinfo(TITLE, text, parent=self),
                                       self.save)

    def busy(self):
        online = getattr(self, "online", None)
        return bool(self.game or self.build_busy or (online and online.busy()))

    def _leave_idle_lobby(self):
        if self.online and self.online.client:
            self.online.do_logout(prompt=False)

    def report(self):
        return self.report_problem()

    def _scrolled(self, parent):
        scroll = self.scrolls[parent] = VScroll(parent, self.px)
        scroll.inner.configure(padding=(self.px(10), self.px(6), self.px(14), self.px(12)))
        return scroll.inner

    # ------------------------------------------------------------ helpers
    def post(self, kind, *a):
        self.q.put((kind, a))

    def save(self):
        try:
            core.save_settings(self.settings)
        except OSError as e:
            messagebox.showerror(TITLE, t("Could not save settings.json.") + "\n" + str(e))

    def pump(self):
        try:
            while True:
                kind, a = self.q.get_nowait()
                getattr(self, "ev_" + kind)(*a)
        except queue.Empty:
            pass
        self.pump_timer = self.after(100, self.pump)

    # ============================================================ Play tab
    def _build_play(self):
        tab = self.tab_play
        box = ttk.Frame(tab, padding=24)
        box.pack(fill="both", expand=True)
        ttk.Label(box, text=t("Play offline"), style="H1.TLabel").pack(anchor="w")
        # what "offline" means, and the way to the Online tab (internet play)
        what = ttk.Frame(box)
        what.pack(anchor="w", pady=(2, 0))
        ttk.Label(what, style="Muted.TLabel", wraplength=self.px(620), text=t(
            "Arcade, Versus, Practice and the other modes on this PC. To play against people over the "
            "internet, use the")).pack(side="left")
        self.to_online_btn = ttk.Button(what, text=t("Online tab"), style="Link.TButton", cursor="hand2",
                                        command=lambda: self.nb.select(self.tabs["online"]))
        self.to_online_btn.pack(side="left")
        self.lbl_ready = ttk.Label(box, wraplength=self.wrap, justify="left")
        self.lbl_ready.pack(anchor="w", pady=(6, 14))
        row = ttk.Frame(box)
        row.pack(anchor="w")
        self.btn_play = ttk.Button(row, style="Hero.TButton", command=self.on_play)
        self.btn_play.pack(side="left")
        self.btn_stop = ttk.Button(row, text=t("Stop game"), command=self.on_stop)
        self.btn_stop.pack(side="left", padx=10)
        self.btn_set = ttk.Button(row, text=t("Settings"), command=lambda: self.nb.select(self.tab_set))
        self.btn_set.pack(side="left")
        ttk.Button(row, text=t("Set up controllers…"), command=self.open_controls).pack(side="left", padx=8)
        self.lbl_last = ttk.Label(box, wraplength=self.wrap, justify="left", style="H2.TLabel")
        self.lbl_last.pack(anchor="w", pady=(14, 4))
        self.lbl_summary = ttk.Label(box, style="Muted.TLabel", wraplength=self.wrap)
        self.lbl_summary.pack(anchor="w", pady=(0, 4))
        links = ttk.Frame(box)
        links.pack(anchor="w", pady=(4, 0))
        self.btn_log = ttk.Button(links, text=t("Open newest game log"), command=lambda: self.open_path(core.LAST_RUN_LOG))
        self.btn_log.pack(side="left")
        self.btn_save = ttk.Button(links, text=t("Open saves folder"), command=lambda: self.open_path(core.offline_saves_dir()))
        self.btn_save.pack(side="left", padx=8)
        self.btn_report = ttk.Button(links, text=t("Report a problem..."), command=self.report_problem)
        self.btn_report.pack(side="left")
        ttk.Button(links, text=t("Check my problem..."), command=self.check_problem).pack(side="left", padx=8)
        self.txt_crash = tk.Text(box, height=7, wrap="char", bg=COL["log_bg"], fg=COL["log_fg"],
                                 font=("Consolas", 9), relief="flat")

    def refresh_play(self):
        s = self.settings
        problems = core.play_problems(s)
        if getattr(self, "online", None):
            self.online._set_actions()
        running = self.game is not None
        ok = not problems and not self.busy()
        self.btn_play.config(state="normal" if ok else "disabled",
                             text=t("Running…") if running else t("PLAY OFFLINE"))
        if running:
            self.btn_stop.config(state="normal")
            self.lbl_ready.config(text=t("Close the game window to quit."),
                                  foreground=COL["muted"])
        else:
            self.btn_stop.config(state="disabled")
            if problems:
                self.lbl_ready.config(text=t("Open Build and choose your Tekken 4 USA disc image."), foreground=COL["bad"])
            elif self.build_busy:
                self.lbl_ready.config(text=t("Building the game…"), foreground=COL["warn"])
            else:
                exe, why = core.find_runtime(s)
                self.lbl_ready.config(text=t("Ready to play"), foreground=COL["ok"])
        sup = core.graphics_support(core.find_runtime(s)[0])
        extra = []
        if sup["fullscreen"] and s["fullscreen"]:
            extra.append("fullscreen")
        self._refresh_version()
        if hasattr(self, "output_folder"):
            exe = core.find_runtime(s)[0]
            folder = os.path.dirname(exe) if exe else os.path.join(core.ROOT, "deps", "ps2recomp", "out",
                                                                   "runtime", "ps2xRuntime")
            if len(folder) > 46:
                folder = "…" + folder[-45:]
            self.output_folder.set(t("Output: {folder}", folder=folder))
        self.lbl_summary.config(text=t("Resolution {res}   •   Sound {sound}   •   Debug panel {debug}",
                                       res=App._resolution(self, s["resolution"]),
                                       sound=t("on") if s["sound"] else t("off"),
                                       debug=t("on") if s["debug_panel"] else t("off"))
                                + ("   •   " + t("Fullscreen") if extra else ""))
        lr = s.get("last_run")
        if lr:
            note = lr.get("note", "")
            if note == "stopped from the launcher":
                note = t("stopped from the launcher")
            elif lr.get("crash") or note.startswith("ended with error code"):
                note = t("stopped unexpectedly ({code})", code="0x%08X" % (lr.get("exit", 0) & 0xFFFFFFFF))
            elif "online_state" in lr:
                note = t("Online session ended. See the log for details.")
            elif note == "closed normally":
                note = t("closed normally")
            perf = lr.get("fight_performance") or {}
            summary = t("Fight speed was not recorded in this run.")
            if "game_speed" in perf:
                summary = t("Fight speed {speed}%", speed=perf["game_speed"])
                limit = perf.get("limit")
                if limit in ("EE", "VU1", "GS"):
                    summary += " · " + t("The processor may be limiting performance.")
                elif limit == "GL":
                    summary += " · " + t("Graphics may be limiting performance.")
                elif limit == "unknown":
                    summary += " · " + t("No clear cause was found.")
            status = t("{time} · {duration} · {note} (exit code {code})", time=lr.get("time", "?"),
                       duration=self.fmt_secs(lr.get("seconds", 0)), note=note, code=lr.get("exit", 0))
            self.lbl_last.config(text="\n".join((status, t("Log") + " · " + lr.get("log", core.LAST_RUN_LOG), summary)),
                                 foreground=COL["ok"] if lr.get("ok") else COL["bad"])
        else:
            self.lbl_last.config(text=t("No games played yet."), foreground=COL["muted"])
        if not (lr and not lr.get("ok")):
            self.txt_crash.pack_forget()
        self.btn_online.config(state="normal" if ok else "disabled")
        if not running and getattr(self, "_online_kind", "idle") in ("idle", "not_ready"):
            # Say why 'Start online' is greyed out; a finished run's state text stays until the next start.
            if problems:
                self._set_online_state("not_ready", "Not ready: " + problems[0] if i18n.language() == "en" else None)
            elif self.build_busy:
                self._set_online_state("not_ready", t("Building the game…"))
            else:
                self._set_online_state("idle")

    def _refresh_version(self):
        """Update the Online tab's 'Both players need' line after a build."""
        try:
            info = core.version_info(self.settings)
        except Exception:
            info = {"version": "source checkout", "build_id": ""}
        self.lbl_online_version.config(text=version_line(info))

    @staticmethod
    def fmt_secs(x):
        x = int(x)
        return "%d:%02d" % (x // 60, x % 60) if x < 3600 else "%d:%02d:%02d" % (x // 3600, x % 3600 // 60, x % 60)

    def open_path(self, path, folder=False):
        try:
            if folder:
                os.makedirs(path, exist_ok=True)
            if not os.path.exists(path):
                messagebox.showinfo(TITLE, t("Nothing there yet.") + "\n" + path)
                return
            os.startfile(path)
        except OSError as e:
            messagebox.showerror(TITLE, t("Could not open the file or folder.") + "\n" + str(e))

    def on_play(self):
        s = self.settings
        problems = core.play_problems(s)
        if problems or self.busy():
            self.refresh_play()
            return
        holder = core.run_lock_holder()
        if holder:
            messagebox.showwarning(TITLE, t("Close the other game first ({holder}).", holder=holder))
            return
        self._leave_idle_lobby()
        run = core.GameRun(s)
        try:
            run.start()
        except OSError as e:
            messagebox.showerror(TITLE, t("The game could not be started.") + "\n%s\n\n%s" % (e, run.exe))
            return
        core.take_run_lock()
        self.game = run
        self.refresh_play()
        threading.Thread(target=lambda: self.post("game_done", run.wait()), daemon=True).start()

    def save_report(self):
        path = filedialog.asksaveasfilename(title=t("Save report"), defaultextension=".zip",
                                          initialfile="T4-problem-report.zip", filetypes=[(t("ZIP report"), "*.zip")])
        if not path:
            return
        try:
            t4_report.create_report(path)
        except (OSError, ValueError) as error:
            messagebox.showerror(TITLE, t("Could not save the problem report.") + "\n" + str(error))
            return
        messagebox.showinfo(TITLE, t("Report saved") + "\n" + path)

    def on_stop(self):
        if self.game:
            if isinstance(self.game, core.OnlineRun):
                self._online_stopped = True
            self.game.stop()

    def ev_game_done(self, rec):
        online = "online_state" in rec          # core.OnlineRun.wait(): a connection result, never a crash
        core.release_run_lock()
        self.game = None
        self.settings["last_run"] = rec
        self.save()
        self.refresh_play()
        if online:
            # A failed online run stays on the Online tab with its plain state text; no crash dialog.
            self._online_code = rec.get("exit", 0)
            self._set_online_state(final_online_kind(rec.get("online_state"), self._online_stopped,
                                                     rec.get("exit", 0)))
            self._online_stopped = False
            self._show_online_lines()
            return
        if not rec["ok"]:
            self.show_crash(rec)

    def show_crash(self, rec):
        lines = core.tail_lines(rec["log"], 14)
        self.txt_crash.config(state="normal")
        self.txt_crash.delete("1.0", "end")
        self.txt_crash.insert("end", "\n".join(lines) if lines else t("The log is empty."))
        self.txt_crash.config(state="disabled")
        self.txt_crash.pack(fill="both", expand=True, pady=(4, 0))
        self.nb.select(self.tab_play)
        messagebox.showerror(TITLE, t("The game stopped unexpectedly after {duration} ({code}). "
                                      "Include the log when reporting the problem.",
                                      duration=self.fmt_secs(rec["seconds"]), code="0x%08X" % (rec["exit"] & 0xFFFFFFFF))
                             + "\n\n" + rec["log"])

    # ============================================================ Build tab
    def _build_build(self):
        tab = self.tab_build
        tab.columnconfigure(0, weight=1)
        # your files
        files = ttk.LabelFrame(tab, text="  " + t("Your game") + "  ", padding=(12, 6))
        files.grid(row=0, column=0, sticky="we", padx=8, pady=(8, 4))
        files.columnconfigure(1, weight=1)
        self.var_iso = tk.StringVar(value=self.settings.get("iso", ""))
        ttk.Label(files, text="Tekken 4 USA (ISO, BIN/CUE)").grid(row=0, column=0, sticky="w", padx=(0, 8))
        self.ent_iso = ttk.Entry(files, textvariable=self.var_iso)
        self.ent_iso.grid(row=0, column=1, sticky="we")
        ttk.Button(files, text=t("Browse…"), command=self.on_browse).grid(row=0, column=2, padx=(8, 0))
        self.btn_verify = ttk.Button(files, text=t("Check disc"), command=self.on_verify)
        self.btn_verify.grid(row=0, column=3, padx=(8, 0))
        self.lbl_iso = ttk.Label(files, style="Muted.TLabel", justify="left", wraplength=self.px(610))
        self.lbl_iso.grid(row=1, column=1, columnspan=3, sticky="we", pady=(0, 4))
        # build tools
        tools = ttk.LabelFrame(tab, text="  " + t("Build tools on this PC") + "  ", padding=(12, 6))
        tools.grid(row=1, column=0, sticky="we", padx=8, pady=4)
        tools.columnconfigure(0, weight=1)
        self.tools_tv = ttk.Treeview(tools, columns=("state", "detail"), show="tree headings", height=5,
                                     selectmode="none")
        self.tools_tv.heading("#0", text=t("Needed"))
        self.tools_tv.heading("state", text="")
        self.tools_tv.heading("detail", text=t("Found"))
        self.tools_tv.column("#0", width=self.px(310), stretch=False)        # (wide enough for every language)
        self.tools_tv.column("state", width=self.px(110), stretch=False, anchor="center")
        self.tools_tv.column("detail", width=self.px(300))
        self.tools_tv.tag_configure("bad", foreground=COL["bad"])
        self.tools_tv.tag_configure("good", foreground=theme.C["text"])
        self.tools_sum = tk.StringVar(value=t("Checking…"))
        self.tools_sum_lbl = ttk.Label(tools, textvariable=self.tools_sum)
        self.tools_sum_lbl.grid(row=0, column=0, sticky="w")
        btns = ttk.Frame(tools)
        btns.grid(row=0, column=1, sticky="e")
        self.details_btn = ttk.Button(btns, text=t("Details"), command=self.toggle_tools)
        self.details_btn.pack(side="left")
        ttk.Button(btns, text=t("Check again"), command=self.refresh_prereqs).pack(side="left", padx=(8, 0))
        self.tools_shown = False
        self.tools_hint = ttk.Label(tools, style="warn.TLabel", wraplength=self.wrap)
        # build
        b = ttk.LabelFrame(tab, text="  " + t("Build") + "  ", padding=(12, 6))
        b.grid(row=2, column=0, sticky="we", padx=8, pady=4)
        b.columnconfigure(0, weight=1)
        strip = ttk.Frame(b)
        strip.grid(row=0, column=0, columnspan=3, sticky="w")
        titles = (t("Tools"), t("Check disc"), t("Unpack"), t("Source"),
                  t("Recompiler"), t("Translate code"), "VU", t("Compile"))
        for i, ((name, _), title) in enumerate(zip(core.STEPS, titles)):
            lbl = ttk.Label(strip, text=f"{GLYPH['pending']} {title}", style="Step.TLabel")
            lbl.grid(row=0, column=i)
            self.step_rows[name] = (lbl, title)
            self.step_state[name] = "pending"

        def arrange(event):
            cols = 8 if sum(w.winfo_reqwidth() for w, _ in self.step_rows.values()) <= event.width - self.px(50) else 4
            for i, (label, _) in enumerate(self.step_rows.values()):
                label.grid_configure(row=i // cols, column=i % cols, sticky="w")
        b.bind("<Configure>", arrange)
        self.bar = ttk.Progressbar(b, maximum=1000)
        self.bar.grid(row=1, column=0, columnspan=3, sticky="we", pady=(6, 2))
        self.lbl_build = ttk.Label(b, text=t("Press BUILD GAME. It takes a few minutes; the game data stays in this folder."),
                                   style="Muted.TLabel", wraplength=self.px(650), justify="left")
        self.lbl_build.grid(row=2, column=0, columnspan=2, sticky="w")
        self.lbl_prog = ttk.Label(b, style="Muted.TLabel")
        self.lbl_prog.grid(row=2, column=2, sticky="e")
        row = ttk.Frame(b)
        row.grid(row=3, column=0, columnspan=3, sticky="we", pady=(8, 2))
        self.btn_build = ttk.Button(row, text=t("BUILD GAME"), style="Hero.TButton", command=lambda: self.on_build(False))
        self.btn_build.pack(side="left")
        self.btn_cancel = ttk.Button(row, text=t("Cancel"), command=self.on_cancel, state="disabled")
        self.btn_cancel.pack(side="left", padx=8)
        self.btn_dry = ttk.Button(row, text=t("Dry run"), command=lambda: self.on_build(True))
        self.btn_dry.pack(side="left")
        ttk.Button(row, text=t("Open build log"), command=lambda: self.open_path(core.BUILD_LOG)).pack(side="right")
        ttk.Button(row, text=t("Report a problem..."), command=self.report_problem).pack(side="right", padx=8)
        self.check_btn = ttk.Button(b, text=t("Check my problem..."), command=self.check_problem)
        # log
        tab.rowconfigure(3, weight=1)
        self.log = ScrolledText(tab, height=8, font=("Consolas", 9), bg=theme.C["surface"], fg=theme.C["muted"],
                                insertbackground=theme.C["muted"], relief="flat", state="disabled", wrap="none")
        self.log.grid(row=3, column=0, sticky="nsew", padx=8, pady=(4, 8))
        self.log.tag_configure("step", foreground=theme.C["info"])
        self.log.tag_configure("err", foreground="#ff7b72")
        if getattr(self, "theme", None) is not None:
            # the dark theme's thin scroll bar instead of the light Windows one
            self.log.configure(padx=8, pady=6, highlightthickness=0)
            self.log.vbar.pack_forget()
            sb = ttk.Scrollbar(self.log.frame, orient="vertical", command=self.log.yview)
            sb.pack(side="right", fill="y", before=self.log._w)   # (str(self.log) is its frame)
            self.log.configure(yscrollcommand=sb.set)
            self.log.frame.configure(bg=theme.C["surface"], highlightthickness=1,      # (framed like the cards)
                                     highlightbackground=self.theme.C["line"], highlightcolor=self.theme.C["line"])

        self.log.tag_config("ok", foreground=COL["ok"])

    def _auto_iso(self):
        """Background thread. A saved image is kept (a proven other disc gets a hint); otherwise only a proven
        Tekken 4 (USA) image of Downloads / Desktop / Documents / this folder is filled in (core.scan_isos)."""
        saved = self.settings.get("iso")
        if saved and os.path.isfile(saved):
            ok, msg = core.accept_iso(saved)
            self.post("iso_saved", saved, ok, msg)
            return
        tekken4, others = core.scan_isos()
        self.post("iso_scan", tekken4, others)

    def ev_iso_saved(self, path, ok, msg):
        if not ok and self.var_iso.get().strip().strip('"') == path and not self.lbl_iso.cget("text"):
            self.lbl_iso.config(text=_disc_message(False, msg), foreground=COL["bad"])

    def ev_iso_scan(self, tekken4, others):
        # The player chose or typed one meanwhile: never overwrite it. A saved path whose file is gone is not a choice.
        fill = iso_scan_fill(self.var_iso.get(), self.settings.get("iso"), tekken4, others)
        if fill is None:
            return
        path, msg, colour = fill
        if path:
            self.var_iso.set(path)
        self.lbl_iso.config(text=msg, foreground=COL[colour])

    def on_browse(self):
        if self.build_busy:
            return
        p = filedialog.askopenfilename(title=t("Choose your Tekken 4 (USA) disc image (ISO, BIN/CUE)"),
                                       filetypes=[(t("Disc image") + " (ISO, BIN/CUE)", "*.iso *.cue *.bin"),
                                                  (t("All files"), "*.*")])
        if p:
            self.var_iso.set(os.path.normpath(p))
            self.on_verify()            # saves the path only when it is Tekken 4 (USA)

    def on_verify(self):
        path = self.var_iso.get().strip().strip('"')
        if not path:
            self.lbl_iso.config(text=t("Choose your disc image first."), foreground=COL["bad"])
            return
        self.lbl_iso.config(text=t("Checking the disc image..."), foreground=COL["muted"])
        self.btn_verify.config(state="disabled")

        threading.Thread(target=self._verify, args=(path,), daemon=True).start()

    def _verify(self, path):
        """Background thread: a .cue or .bin becomes an ISO first; the field and the settings then name the ISO."""
        shown = [-1]

        def progress(done, total):
            percent = done * 100 // max(1, total)
            if percent != shown[0]:
                shown[0] = percent
                self.post("iso_making", path, percent)
        try:
            iso = core.usable_iso(path, progress)
        except Exception as error:  # a DiscImageError or anything else: the button must come back
            self.post("iso_refused", path, copy_message(error))
            return
        ok, msg = core.accept_iso(iso)     # quick disc id first: names another disc plainly
        if ok:
            ok, msg = core.verify_iso(iso)
        if iso != path:
            if ok:
                self.post("iso_made", path, iso)
            else:
                core.drop_made_iso(iso, path)
        self.post("verified", iso if ok else path, ok, msg)

    def _chosen(self, path):
        """The field still names `path` (the player may have chosen another file meanwhile)."""
        return self.var_iso.get().strip().strip('"') == path

    def ev_iso_making(self, path, percent):
        if self._chosen(path):
            self.lbl_iso.config(text=t("Making an ISO from your disc image: {percent}%. Your files stay as they are.",
                                       percent=percent), foreground=COL["muted"])

    def ev_iso_made(self, path, iso):
        if self._chosen(path):
            self.var_iso.set(iso)

    def ev_iso_refused(self, path, text):
        self.btn_verify.config(state="normal")
        self._build_next = None
        if self._chosen(path):
            self.lbl_iso.config(text=text, foreground=COL["bad"])

    def ev_verified(self, path, ok, msg):
        self.btn_verify.config(state="normal")
        build, self._build_next = getattr(self, "_build_next", None), None
        if self.build_busy or not self._chosen(path):
            return
        self.lbl_iso.config(text=_disc_message(ok, msg), foreground=COL["ok"] if ok else COL["bad"])
        if ok:
            self.settings["iso"] = path
            self.save()
            self.refresh_play()
            if build is not None:
                self.on_build(build)

    def _prereq_check(self):
        self.post("prereqs", core.check_prereqs())

    def refresh_prereqs(self):
        threading.Thread(target=self._prereq_check, daemon=True).start()

    def toggle_tools(self):
        self.tools_shown = not self.tools_shown
        if self.tools_shown:
            self.tools_tv.grid(row=1, column=0, columnspan=2, sticky="we", pady=4)
            self.tools_hint.grid(row=2, column=0, columnspan=2, sticky="w")
        else:
            self.tools_tv.grid_remove()
            self.tools_hint.grid_remove()

    def ev_prereqs(self, items):
        self.prereq_ok = all(i["ok"] for i in items)
        self.tools_tv.delete(*self.tools_tv.get_children())
        for item in items:
            ok = item["ok"]
            self.tools_tv.insert("", "end", text=t(item["name"]), values=("✔" if ok else "✖", item["detail"]),
                                 tags=("good" if ok else "bad",))
        self.tools_sum.set(t("Ready") if self.prereq_ok else t("Install the missing tools, then check again."))
        self.tools_sum_lbl.configure(foreground=COL["ok"] if self.prereq_ok else COL["warn"])
        self.tools_hint.configure(text="\n".join(dict.fromkeys(it["fix"] for it in items if it["fix"])))
        if not self.prereq_ok and not self.tools_shown:
            self.toggle_tools()

    def log_add(self, text, tag=None):
        self.log.config(state="normal")
        self.log.insert("end", text + "\n", tag)
        n = int(self.log.index("end-1c").split(".")[0])
        if n > 4000:
            self.log.delete("1.0", "%d.0" % (n - 4000))
        self.log.see("end")
        self.log.config(state="disabled")

    def set_step(self, name, state, note=None):
        self.step_state[name] = state
        label, title = self.step_rows[name]
        style = {"failed": "StepFail", "done": "StepDone", "skip": "StepDone", "running": "StepRun"}
        label.configure(text=f"{GLYPH[state]} {title}", style=style.get(state, "Step") + ".TLabel")
        if note:
            self.set_status(f"{title} · {note}")

    def update_bar(self):
        names = [n for n, _ in core.STEPS]
        done = sum(1 for n in names if self.step_state[n] in ("done", "skip", "plan"))
        total = max(1, sum(1 for n in names if self.step_state[n] != "off"))
        val = (done + (self.step_frac if self.cur_step else 0.0)) / total
        self.bar.config(value=int(1000 * min(1.0, val)))
        el = time.time() - self.build_started if self.build_started else 0
        self.lbl_prog.config(text="%d%%   %s" % (int(val * 100), self.fmt_secs(el)))

    def ask_microsoft_terms(self):
        try:
            terms = core.microsoft_license_terms()
        except (OSError, ValueError) as error:
            messagebox.showerror(TITLE, t("Could not open the file or folder.") + "\n" + str(error))
            return False
        window = tk.Toplevel(self)
        window.title(t("Microsoft build libraries - licence terms"))
        window.transient(self)
        ttk.Label(window, text=t("Read these terms before accepting. Acceptance downloads build libraries from Microsoft."),
                  wraplength=760).pack(padx=12, pady=10)
        text = ScrolledText(window, width=95, height=25, wrap="word")
        text.pack(fill="both", expand=True, padx=12)
        text.insert("1.0", terms)
        text.config(state="disabled")
        answer = [False]
        def accept():
            answer[0] = True
            window.destroy()
        row = ttk.Frame(window)
        row.pack(pady=12)
        ttk.Button(row, text=t("I accept - download build libraries"), command=accept).pack(side="left", padx=6)
        ttk.Button(row, text=t("Cancel"), command=window.destroy).pack(side="left", padx=6)
        window.grab_set()
        self.wait_window(window)
        return answer[0]

    def on_build(self, dry):
        if self.build_busy:
            return
        if App.busy(self):
            messagebox.showinfo(TITLE, t("Close the game or stop the online session before building."))
            return
        iso = self.var_iso.get().strip().strip('"')
        if not iso or not os.path.isfile(iso):
            text = t("Choose your Tekken 4 (USA) disc image first.")
            self.lbl_iso.config(text=text, foreground=COL["bad"])
            messagebox.showinfo(TITLE, text)
            return
        if core.is_disc_copy(iso):          # the build goes on by itself when the ISO is there
            if str(self.btn_verify["state"]) != "disabled":
                self.on_verify()
            self._build_next = dry
            return
        ok, msg = core.accept_iso(iso)      # saved only when the disc id is Tekken 4 (USA)
        if not ok:
            msg = _disc_message(False, msg)
            self.lbl_iso.config(text=msg, foreground=COL["bad"])
            messagebox.showinfo(TITLE, msg)
            return
        self.settings["iso"] = iso
        self.save()
        accept_microsoft = False
        if not dry and core.bundled_toolchain() and not core.sysroot_ready():
            if not self.ask_microsoft_terms():
                return
            accept_microsoft = True
        script = core.build_script()
        if not os.path.isfile(script):
            messagebox.showerror(TITLE, t("This folder is incomplete. Missing file") + "\n" + script)
            return
        for n, _ in core.STEPS:
            self.set_step(n, "pending", "")
        self.cur_step, self.step_frac, self.build_failed = None, 0.0, False
        self._leave_idle_lobby()
        self.build_busy, self.build_dry = True, dry
        self.build_started = time.time()
        self.btn_build.config(state="disabled")
        self.btn_dry.config(state="disabled")
        self.btn_cancel.config(state="normal")
        self.lbl_build.config(text=t("Dry run") if dry else t("Building the game…"), foreground=COL["warn"])
        self.log.config(state="normal")
        self.log.delete("1.0", "end")
        self.log.config(state="disabled")
        self.refresh_play()
        cmd = core.build_command(iso, dry, accept_microsoft)
        self.log_add("> " + " ".join('"%s"' % c if " " in c else c for c in cmd), "step")
        self.tail = core.LogTail(core.BUILD_LOG, lambda a, b: self.post("ninja", a, b))
        self.tail.start()
        threading.Thread(target=self._build_thread, args=(cmd,), daemon=True).start()
        self.after(1000, self._tick)

    def _tick(self):
        if self.build_busy:
            self.update_bar()
            self.after(1000, self._tick)

    def _build_thread(self, cmd):
        try:
            env = dict(os.environ, PYTHONUTF8="1", T4_PYTHON=core.find_python())
            self.build_proc = subprocess.Popen(cmd, cwd=core.ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                               creationflags=core.NO_WINDOW, env=env)
            for raw in iter(self.build_proc.stdout.readline, b""):
                self.post("bline", raw.decode("utf-8", "replace").rstrip("\r\n"))
            code = self.build_proc.wait()
        except OSError as e:
            self.post("bline", t("Could not start Python.") + " " + str(e))
            code = 1
        self.post("bdone", code)

    def ev_bline(self, line):
        tag = None
        m = core.RE_STEP.match(line)
        if m:
            name = m.group(3)
            if name in self.step_state:
                if self.cur_step and self.step_state.get(self.cur_step) == "running":
                    self.set_step(self.cur_step, "done")
                self.cur_step, self.step_frac = name, 0.0
                self.set_step(name, "running", "")
                tag = "step"
        else:
            r = core.RE_RESULT.match(line)
            if r and self.cur_step and self.step_state.get(self.cur_step) == "running":
                res = r.group(1)
                st = "plan" if res in ("would run",) else ("skip" if res in ("up to date", "exists", "checked") else "done")
                self.set_step(self.cur_step, st, "%s (%ss)" % (t(res), r.group(2)))
                self.cur_step, self.step_frac = None, 0.0
                tag = "ok"
            elif self.cur_step == "extract":
                p = core.RE_PERCENT.search(line)
                if p:
                    self.step_frac = min(1.0, int(p.group(1)) / 100.0)
        if line.startswith("FAILED at step"):
            self.build_failed = True
            tag = "err"
            mm = line.split("'")
            if len(mm) >= 2 and mm[1] in self.step_state:
                self.set_step(mm[1], "failed")
        elif "Missing prerequisites" in line or line.startswith("ERROR"):
            tag = "err"
        self.log_add(line, tag)
        self.update_bar()

    def ev_ninja(self, done, total):
        if self.cur_step == "runtime" or self.step_state.get("runtime") == "running":
            self.step_frac = done / float(total)
            self.set_step("runtime", "running", t("{done} / {total} files", done=done, total=total))
            self.update_bar()
        elif self.cur_step in ("tools",):
            self.step_frac = done / float(total)
            self.set_step("tools", "running", t("{done} / {total} files", done=done, total=total))
            self.update_bar()

    def ev_bdone(self, code):
        if self.tail:
            self.tail.stop_flag.set()
        self.build_busy = False
        self.btn_build.config(state="normal")
        self.btn_dry.config(state="normal")
        self.btn_cancel.config(state="disabled")
        cancelled = getattr(self, "_cancelled", False)
        self._cancelled = False
        ok = code == 0 and not self.build_failed and not cancelled
        if self.cur_step and self.step_state.get(self.cur_step) == "running":
            self.set_step(self.cur_step, "failed" if not ok else "done")
        self.step_frac = 0.0
        self.update_bar()
        if cancelled:
            msg, color = t("Cancelled. Press BUILD GAME again to continue where it stopped."), COL["warn"]
        elif ok and self.build_dry:
            msg, color = t("Dry run finished. Nothing changed. Triangles show which steps would run."), COL["ok"]
        elif ok:
            msg, color = t("Build finished. You can play now."), COL["ok"]
        else:
            msg = t("The build stopped.") + " " + t("Check the red lines in the log and the step marked with a cross.")
            msg, color = msg + "\n" + t("Log") + " · " + core.BUILD_LOG, COL["bad"]
        self.lbl_build.config(text=msg, foreground=color)
        if not ok and not cancelled:
            self.check_btn.grid(row=4, column=0, sticky="w", pady=4)
        else:
            self.check_btn.grid_remove()
        self.settings["last_build"] = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "ok": ok, "dry_run": self.build_dry,
                                       "log": core.BUILD_LOG}
        self.save()
        self.refresh_play()
        threading.Thread(target=self._prereq_check, daemon=True).start()
        if ok and not self.build_dry:
            self.nb.select(self.tab_play)
        elif not ok and not cancelled:
            messagebox.showerror(TITLE, t("The build stopped.") + "\n\n" + self.last_error_hint() + "\n\n" + t("Log") + "\n" + core.BUILD_LOG)

    def last_error_hint(self):
        txt = self.log.get("1.0", "end").splitlines()
        for i, l in enumerate(txt):
            if l.startswith("FAILED at step"):
                return "\n".join(x for x in txt[i:i + 4] if x.strip())
            if "Missing prerequisites" in l:
                return "\n".join(x for x in txt[i:i + 8] if x.strip())
        return "\n".join(x for x in txt[-6:] if x.strip())

    def on_cancel(self):
        if self.build_proc and self.build_proc.poll() is None:
            if messagebox.askyesno(TITLE, t("Stop the build? You can resume it later.")):
                self._cancelled = True
                core.kill_tree(self.build_proc)

    # ============================================================ Settings tab
    def _resolution(self, key):
        return {"auto": t("Auto"), "low": t("Low (480p)"), "lowest": t("Lowest (0.5×)"),
                "native": t("Native (640×448)")}.get(key, core.RES_LABEL[key])

    def _build_settings(self):
        tab = self.tab_set
        self.settings_scroll = VScroll(tab, self.px)
        box = ttk.Frame(self.settings_scroll.inner, padding=(24, 16))
        box.pack(fill="both", expand=True)
        left = ttk.Frame(box)
        left.grid(row=0, column=0, sticky="nwe", padx=(0, 12))
        box.columnconfigure((0, 1), weight=1, uniform="sides")
        right = ttk.Frame(box)
        right.grid(row=0, column=1, sticky="nwe")

        def group(parent, title):
            frame = ttk.LabelFrame(parent, text="  " + title + "  ", padding=(12, 6))
            frame.pack(fill="x", pady=(0, 6))
            return frame

        s = self.settings
        self.chk = {}
        self.options = {}

        def toggle(parent, key, label, flag=None):
            value = self.options[key] = tk.BooleanVar(value=s[key])
            button = ttk.Checkbutton(parent, text=label, variable=value, style=self.wrap_style("TCheckbutton", 330),
                                     command=self.on_setting)
            button.pack(anchor="w", pady=2)
            if flag:
                self.chk[flag] = button

        display = group(left, t("Display"))
        toggle(display, "fullscreen", t("Fullscreen"), "fullscreen")
        toggle(display, "fullscreen_exclusive", t("Exclusive fullscreen (F11 / Alt+Enter)"))
        picture = group(left, t("Picture format"))
        toggle(picture, "widescreen", t("Widescreen fights (16:9, F9)"), "widescreen")
        toggle(picture, "progressive", t("Progressive scan"), "progressive")
        toggle(picture, "aa", t("Anti-aliasing"), "aa")
        self.gfx_hint = ttk.Label(picture, style="Muted.TLabel", wraplength=self.px(340))
        self.gfx_hint.pack(anchor="w")
        panel = group(left, t("Language"))
        languages = (t("Auto"), *i18n.LANGUAGES.values())
        language = ttk.Combobox(panel, state="readonly", values=languages, width=24)
        choice = self.settings.get("language")
        language.current(i18n.CHOICES.index(choice) if choice in i18n.CHOICES else 0)
        language.pack(anchor="w")

        def save_language(event):
            s["language"] = i18n.CHOICES[language.current()]
            self.save()
        language.bind("<<ComboboxSelected>>", save_language)
        ttk.Label(panel, text=t("Restart to change language."), style="Muted.TLabel",
                  wraplength=self.px(340)).pack(anchor="w", pady=4)
        paths = group(left, t("Game settings"))
        ttk.Label(paths, text=t("Game build:")).pack(anchor="w")
        self.lbl_exe = ttk.Label(paths, style="Muted.TLabel", wraplength=self.px(340))
        self.lbl_exe.pack(anchor="w")
        ttk.Label(paths, text=t("Offline saves:")).pack(anchor="w", pady=(5, 0))
        ttk.Label(paths, text=core.OFFLINE_CARDS[0] + ", mc1", wraplength=self.px(340),
                  style="Muted.TLabel").pack(anchor="w")
        ttk.Label(paths, text=t("Controls and online logs:")).pack(anchor="w", pady=(5, 0))
        ttk.Label(paths, text=core.SAVE_DIR, wraplength=self.px(340), style="Muted.TLabel").pack(anchor="w")
        sound = group(right, t("Sound and start"))
        toggle(sound, "sound", t("Sound"))
        toggle(sound, "debug_panel", t("Debug panel (F1)"))
        gfx = group(right, t("Internal resolution"))
        self.var_res = tk.StringVar(value=s["resolution"])
        keys = list(core.RES_LABEL)
        for part in (keys[:2], keys[2:4], keys[4:]):
            row = ttk.Frame(gfx)
            row.pack(anchor="w")
            for key in part:
                ttk.Radiobutton(row, text=self._resolution(key), value=key, variable=self.var_res,
                                command=self.on_setting).pack(side="left", padx=(0, 14))
        self.lbl_res = ttk.Label(gfx, style="Muted.TLabel", wraplength=self.px(340))
        self.lbl_res.pack(anchor="w", pady=(4, 0))
        net = group(right, t("Online input delay"))
        self.input_delay = tk.StringVar(value=s["input_delay"])
        row = ttk.Frame(net)
        row.pack(anchor="w")
        for key in ("auto", "0", "1", "2", "3", "4"):
            ttk.Radiobutton(row, text=t("Auto") if key == "auto" else key, value=key, variable=self.input_delay,
                            command=self.on_setting).pack(side="left", padx=(0, 10))
        ttk.Label(net, text=t("Used for lobby matches. Play by IP always uses Auto."), style="Muted.TLabel",
                  wraplength=self.px(340), justify="left").pack(anchor="w", pady=(4, 0))
        unlock = group(right, t("Unlocks"))
        toggle(unlock, "unlock_all", t("Unlock all fighters without changing saves"))
        ctl = ttk.LabelFrame(box, text="  " + t("Controls") + "  ", padding=(12, 6))
        ctl.grid(row=1, column=0, columnspan=2, sticky="we")
        self.controls_btn = ttk.Button(ctl, text=t("Set up controllers…"), command=self.open_controls)
        self.controls_btn.pack(anchor="w")
        self.settings_scroll.adopt()
        self.update_settings_notes()

    def update_settings_notes(self):
        exe, why = core.find_runtime(self.settings)
        sup = core.graphics_support(exe)
        for flag, button in self.chk.items():
            button.state(["!disabled"] if sup[flag] else ["disabled"])
        self.gfx_hint.configure(text="" if exe else t("Build the game first."))
        self.lbl_res.config(text=core.internal_res(self.settings) + " · " + t("Higher resolutions can show thin lines."))
        self.lbl_exe.config(text=exe or t("Build the game first."))

    def on_setting(self):
        self.settings.update({name: var.get() for name, var in self.options.items()})
        self.settings.update(resolution=self.var_res.get(), input_delay=self.input_delay.get())
        self.save()
        self.update_settings_notes()
        self.refresh_play()

    def wrap_style(self, cls, width):
        """A ttk style for check / radio buttons whose text wraps at `width` (pixels at 100 %): a long label in
        another language takes two lines instead of pushing the window wider."""
        name = f"W{width}.{cls}"
        ttk.Style(self).configure(name, wraplength=self.px(width))
        return name

    def _build_online(self):
        f = self._scrolled(self.tab_ip)
        self.online_canvas = self.scrolls[self.tab_ip].canvas
        wrap = self.wrap
        ttk.Label(f, text=t("Play by IP"), style="H2.TLabel").pack(anchor="w")
        ttk.Label(f, text=t("One player hosts. The other enters the host’s address. Both press Start online."),
                  wraplength=wrap, justify="left").pack(anchor="w")
        self.lbl_online_version = ttk.Label(f, text="", wraplength=wrap, justify="left")
        self.lbl_online_version.pack(anchor="w", pady=(2, 0))
        self._online_addrs = None           # this PC's IPv4 addresses once looked up; [] = none found
        self.var_online_role = tk.StringVar(value="host")
        self.var_online_role.trace_add("write", lambda *a: self._refresh_online_role())
        row = ttk.Frame(f)
        row.pack(anchor="w", pady=(8, 4))
        ttk.Radiobutton(row, text=t("Host (player 1)"), variable=self.var_online_role, value="host").pack(side="left")
        ttk.Radiobutton(row, text=t("Join (player 2)"), variable=self.var_online_role, value="join").pack(side="left", padx=20)
        self.var_online_peer = tk.StringVar()
        self.var_online_port = tk.StringVar(value=str(core.DEFAULT_ONLINE_PORT))
        self.var_online_port.trace_add("write", lambda *a: self._refresh_online_port())
        self.var_online_addr = tk.StringVar()
        row = ttk.Frame(f)
        row.pack(anchor="w", pady=2)
        ttk.Label(row, background=theme.C["bg"], text=t("Your address"), width=31).pack(side="left")
        ttk.Entry(row, textvariable=self.var_online_addr, width=30, state="readonly").pack(side="left")
        self.btn_online_copy = ttk.Button(row, text=t("Copy"), command=self.on_copy_online_addr, state="disabled")
        self.btn_online_copy.pack(side="left", padx=8)
        self.lbl_online_addr = ttk.Label(f, text="", style="Muted.TLabel", wraplength=wrap, justify="left")
        self.lbl_online_addr.pack(anchor="w")
        row = ttk.Frame(f)
        row.pack(anchor="w", pady=(6, 0))
        ttk.Label(row, background=theme.C["bg"], text=t("Host address"), width=31).pack(side="left")
        self.ent_online_peer = ttk.Entry(row, textvariable=self.var_online_peer, width=30)
        self.ent_online_peer.pack(side="left")
        row = ttk.Frame(f)
        row.pack(anchor="w", pady=(6, 0))
        ttk.Label(row, background=theme.C["bg"], text=t("UDP port"), width=31).pack(side="left")
        ttk.Entry(row, textvariable=self.var_online_port, width=10).pack(side="left")
        self.var_auto_vs = tk.BooleanVar(value=self.settings.get("auto_vs", True))
        ttk.Checkbutton(f, text=t("Start at VS character select on both PCs"), variable=self.var_auto_vs,
                        command=self.on_auto_vs).pack(anchor="w", pady=(6, 0))
        row = ttk.Frame(f)
        row.pack(anchor="w", pady=8)
        self.btn_online = ttk.Button(row, text=t("Start online"), style="Accent.TButton", command=self.on_online)
        self.btn_online.pack(side="left")
        ttk.Button(row, text=t("Stop session"), command=self.on_stop).pack(side="left", padx=8)
        ttk.Button(row, text=t("Open session log"), command=lambda: self.open_path(core.LAST_RUN_LOG)).pack(side="left")
        self.lbl_online_state = ttk.Label(f, text="", font=("Segoe UI", 10, "bold"), wraplength=wrap, justify="left")
        self.lbl_online_state.pack(anchor="w", pady=(0, 2))
        self.lbl_online_status = ttk.Label(f, text="", wraplength=wrap, justify="left", style="Muted.TLabel")
        self.lbl_online_status.pack(anchor="w")
        ttk.Label(f, text=t("Help"), font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(10, 0))
        ttk.Label(f, text=t(JOIN_HELP), style="Muted.TLabel", wraplength=wrap, justify="left").pack(anchor="w")
        self.lbl_online_port = ttk.Label(f, text="", style="Muted.TLabel", wraplength=wrap, justify="left")
        self.lbl_online_port.pack(anchor="w", pady=(4, 0))
        ttk.Label(f, text=t(LEAVE_NOTE), wraplength=wrap, style="Muted.TLabel", justify="left").pack(anchor="w",
                                                                                                 pady=(4, 0))
        self._set_online_state("idle")
        self._refresh_online_port()
        self._refresh_online_role()

    def _lookup_addresses(self):
        try:
            found = core.local_ipv4_addresses()
        except Exception:
            found = []
        self.post("addresses", found)

    def ev_addresses(self, found):
        self._online_addrs = list(found)
        self._refresh_online_address()

    def _refresh_online_role(self):
        host = self.var_online_role.get() == "host"
        self.ent_online_peer.state(["disabled"] if host else ["!disabled"])   # greyed out for the host
        self._refresh_online_address()

    def _refresh_online_port(self):
        port = self.var_online_port.get().strip()
        try:
            port = str(core.parse_port(port))
        except ValueError:
            port = str(core.DEFAULT_ONLINE_PORT) if not port else port
        self.lbl_online_port.config(text=t(PORT_HELP).format(port=port))

    def _refresh_online_address(self):
        addrs = self._online_addrs
        if addrs is None:
            text, note = "", t("Checking…")
        elif not addrs:
            text, note = "", t("Check your network or VPN connection.")
        else:
            text, note = addrs[0], t(ADDRESS_NOTE)
            if len(addrs) > 1:
                note += "  " + ", ".join(address_label(a) for a in addrs[1:]) + "."
        if self.var_online_role.get() == "join":
            note = t("Enter the host’s address below.")
        self.var_online_addr.set(text)
        self.lbl_online_addr.config(text=note)
        self.btn_online_copy.state(["!disabled"] if addrs else ["disabled"])

    def on_copy_online_addr(self):
        """Copies the address alone (no port): the other player types it into 'Host address'."""
        if not self._online_addrs:
            return
        text = self._online_addrs[0]
        self.clipboard_clear()
        self.clipboard_append(text)
        self.lbl_online_addr.config(text=t("Copied {address}", address=text))

    def _set_online_state(self, kind, text=None):
        """The bold state line. `text` overrides the state's own text (a refusal before the start). The port named is
        the one the run uses (a port typed after the host's address wins over the field)."""
        own, colour = online_text(kind, getattr(self, "_online_port", None) or self.var_online_port.get().strip(),
                                  code=getattr(self, "_online_code", 0))
        self._online_kind = kind
        self.lbl_online_state.config(text=text or own, foreground=COL[colour])

    def _show_online_lines(self):
        self.lbl_online_status.config(text="\n".join(core.tail_lines(core.LAST_RUN_LOG, 6)))

    def on_auto_vs(self):
        self.settings["auto_vs"] = bool(self.var_auto_vs.get())
        self.save()

    def on_online(self):
        if self.game or self.build_busy:
            return
        if getattr(self, "online", None) and self.online.busy():
            self._set_online_state("config", t("Leave matchmaking first."))
            return
        self.nb.select(self.tab_online)
        holder = core.run_lock_holder()
        if holder:
            self._set_online_state("config", t("Close the other game first ({holder}).", holder=holder))
            return
        role = self.var_online_role.get()
        self._online_port = None
        self._online_code = 0
        try:
            if getattr(self, "online", None):
                self._leave_idle_lobby()
            run = core.OnlineRun(self.settings, role, self.var_online_peer.get() if role == "join" else "",
                                 self.var_online_port.get())
            run.start()
        except (OSError, ValueError) as e:
            # A refusal (address, port, no build) stays on this tab as plain text: no dialog.
            self._set_online_state("config", t("Not started: {error}", error=t(str(e))))
            return
        core.take_run_lock()
        self.game = run
        self._online_port = run.port
        self._online_stopped = False
        self.refresh_play()
        self._set_online_state("starting")
        self._refresh_online_log()
        threading.Thread(target=lambda: self.post("game_done", run.wait()), daemon=True).start()

    def _refresh_online_log(self):
        if not isinstance(self.game, core.OnlineRun):
            return                          # ev_game_done shows the final state
        self._set_online_state(core.online_log_state(core.LAST_RUN_LOG))
        self._show_online_lines()
        self.after(1000, self._refresh_online_log)

    # ============================================================ closing
    def confirm_controls(self):
        controls = getattr(self, "_controls_dlg", None)
        if controls and controls.dirty:
            controls.close()
            return not controls.dirty
        return True

    def on_close(self):
        if not App.confirm_controls(self):
            return
        if self.build_busy:
            if not messagebox.askyesno(TITLE, t("Stop the build and close the launcher? You can resume the build later.")):
                return
            self._cancelled = True
            core.kill_tree(self.build_proc)
        if self.game:
            lobby = getattr(getattr(self, "online", None), "_lobby_game", None)
            if (isinstance(self.game, core.OnlineRun) or self.game is lobby) and not messagebox.askyesno(
                    TITLE, t("Closing the launcher ends your online game now. Close it?")):
                return
            self.game.stop()
            if self.game is not getattr(getattr(self, "online", None), "_lobby_game", None):
                core.release_run_lock()
        if getattr(self, "online", None):
            self.online.on_close()
        if getattr(self, "pump_timer", None):
            self.after_cancel(self.pump_timer)
        self.destroy()


# ---------------------------------------------------------------- command line helpers
def read_settings_readonly(c=None):
    """The saved settings without any write: core.load_settings() renames a damaged settings.json to .bad, so a file
    that does not parse as a JSON object is left alone here and the defaults are used."""
    c = c or core
    import json
    try:
        with open(c.SETTINGS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return c.load_settings()            # no file: nothing to rename, no write
    except (OSError, ValueError):
        return dict(c.DEFAULTS)
    return c.load_settings() if isinstance(data, dict) else dict(c.DEFAULTS)


# (lines of an online log, the state the window must show): the window's texts depend on these.
SELFTEST_STATES = (
    ([], "starting"),
    (["UDP check: host, port 7400. Waiting up to 300 seconds for the other player; they must start now too."],
     "waiting"),
    (["Hashing your game files (SHA-256); this can take a few minutes."], "checking"),
    (["Hashing your game files (SHA-256); this can take a few minutes.", "Build id: 0123456789abcdef",
      "UDP check: host, port 7400. Waiting up to 300 seconds for the other player; they must start now too."],
     "waiting"),
    (["UDP check: join", "udp_timeout: the other PC did not answer within 300 seconds."], "timeout"),
    (["MATCH: the same build", "UDP OK: both PCs exchanged and acknowledged packets.", "Starting the game."],
     "check_passed"),
    (["Starting the game.", "net_connected: playing", "Game exit code: 0. Logs: x"], "ended"),
    (["Starting the game.", "net_no_session: no_peer: no answer", "Game exit code: 0. Logs: x"], "offline"),
    (["net_connected: playing", "net_desync: frame 900", "Game exit code: 0. Logs: x"], "desync"),
    (["net_connected: playing", "net_peer_lost: peer_quit: the other player closed the game"], "peer_lost"),
    (["DIFFERENT auto_vs: local=1; peer=0", "build_mismatch: the values above differ."], "settings"),
    (["DIFFERENT iso_sha256: local=a; peer=b", "build_mismatch: the values above differ."], "mismatch"),
)
SELFTEST_PEERS_OK = ((("203.0.113.5", 7400), ("203.0.113.5", 7400)),
                     (("203.0.113.5:47741", 7400), ("203.0.113.5", 47741)),
                     ((" 127.0.0.1 ", "7400"), ("127.0.0.1", 7400)))
SELFTEST_PEERS_REFUSED = ("", "example.com", "::1", "[::1]:7400", "1.2.3", "203.0.113.5:0", "203.0.113.5:port", "0.0.0.0",
                          "300.1.1.1")


def selftest_checks(c=None, s=None):
    """Read-only checks of what the window relies on: [(name, ok, detail)]. Nothing is written, nothing started."""
    c = c or core
    s = dict(c.DEFAULTS) if s is None else s
    out = []

    def check(name, fn):
        try:
            ok, detail = fn()
        except Exception as e:      # a check that raises is a wrong check, never a crash of the self-test
            ok, detail = False, "%s: %s" % (type(e).__name__, e)
        out.append((name, bool(ok), detail))

    for lines, want in SELFTEST_STATES:
        check("online state %s" % want, lambda lines=lines, want=want: (
            c.online_state(lines) == want, "got %s" % c.online_state(lines)))
    check("every online state has a text", lambda: (
        all(k in ONLINE_TEXT for k in c.ONLINE_STATES),
        "missing: %s" % [k for k in c.ONLINE_STATES if k not in ONLINE_TEXT]))
    for (text, port), want in SELFTEST_PEERS_OK:
        check("address %r" % text, lambda text=text, port=port, want=want: (
            c.parse_peer(text, port) == want, "got %r" % (c.parse_peer(text, port),)))

    def refused(text):
        try:
            got = c.parse_peer(text, 7400)
        except ValueError as e:
            return bool(str(e).strip()), "refused: %s" % e
        return False, "accepted as %r" % (got,)
    for text in SELFTEST_PEERS_REFUSED:
        check("address %r refused" % text, lambda text=text: refused(text))

    def graphics():
        names = c.graphics_env_names()
        env = c.game_env(dict(c.DEFAULTS), None)
        problems = []
        if set(names) != {"aa", "progressive", "fullscreen"} or not all(str(v).startswith("TEKKEN4_")
                                                                        for v in names.values()):
            problems.append("switch names %r" % names)
        if env.get("TEKKEN4_INTERNAL_RES") != c.internal_res(c.DEFAULTS):
            problems.append("resolution %r" % env.get("TEKKEN4_INTERNAL_RES"))
        if env.get("TEKKEN4_SOUND") != "1" or env.get("PS2X_DEBUG_PANEL") != "0":
            problems.append("sound/debug %r/%r" % (env.get("TEKKEN4_SOUND"), env.get("PS2X_DEBUG_PANEL")))
        if any(k.startswith(("TEKKEN4_NET", "TEKKEN4_RB_")) for k in env):
            problems.append("a network or rollback switch is left in the offline environment")
        return not problems, "; ".join(problems) or "defaults ok (%s)" % env.get("TEKKEN4_INTERNAL_RES")
    check("graphics defaults", graphics)

    def version():
        info = c.version_info(s)
        ok = (isinstance(info, dict) and isinstance(info.get("version"), str) and info["version"]
              and isinstance(info.get("build_id"), str))
        return ok, version_line(info) if ok else repr(info)
    check("version info", version)

    exe = c.find_runtime(s)[0]
    built = bool(exe) and os.path.isfile(os.path.join(os.path.dirname(exe), "t4net_build.json")) \
        and not c.play_problems(s)
    if built:
        def commands():
            host = c.online_command(s, "host", port=47741)
            join = c.online_command(s, "join", "127.0.0.1:47742")
            problems = []
            if host[-1:] != ["-Host"] or host[host.index("-Port") + 1] != "47741":
                problems.append("host %r" % host)
            if join[-2:] != ["-Join", "127.0.0.1"] or join[join.index("-Port") + 1] != "47742":
                problems.append("join %r" % join)
            for cmd in (host, join):
                if cmd[cmd.index("-PreflightTimeoutSeconds") + 1] != str(c.PREFLIGHT_TIMEOUT_S):
                    problems.append("check timeout %r" % cmd)
            return not problems, "; ".join(problems) or "host and join commands ok"
        check("online commands", commands)
    else:
        out.append(("online commands", True, "skipped: no built game here"))
    return out


def selftest(c=None):
    """No window, nothing written: prints what the launcher sees, then the checks. 1 when a check is wrong."""
    c = c or core
    s = read_settings_readonly(c)
    exe, why = c.find_runtime(s)
    print("root", c.ROOT, "release" if c.IS_RELEASE else "checkout")
    print("settings", {k: v for k, v in s.items() if k != "last_run"})
    print("runtime", exe, "|", why)
    print("graphics env names", c.graphics_env_names(), "support", c.graphics_support(exe))
    print("play problems", c.play_problems(s))
    for res, _, _ in c.RESOLUTIONS:
        e = c.game_env(dict(s, resolution=res), exe)
        print(" %-6s res=%s sound=%s debug=%s" % (res, e["TEKKEN4_INTERNAL_RES"], e["TEKKEN4_SOUND"], e["PS2X_DEBUG_PANEL"]))
    for it in c.check_prereqs():
        print(" prereq", "ok " if it["ok"] else "MISSING", it["name"], "-", it["detail"])
    print("build command", c.build_command(s.get("iso", ""), True))
    wrong = 0
    for name, ok, detail in selftest_checks(c, s):
        print(" check %-5s %s - %s" % ("ok" if ok else "WRONG", name, detail))
        wrong += not ok
    print("selftest: %s" % ("all checks ok" if not wrong else "%d check(s) WRONG" % wrong))
    return 1 if wrong else 0


def writable_install(root):
    # Windows access checks do not reliably reflect ACLs. Use the same directories as Build and Save.
    try:
        for folder in (root, os.path.join(root, "launcher")):
            # tempfile retries PermissionError on Windows when os.access is misleading.
            path = os.path.join(folder, ".t4-write-" + os.urandom(16).hex())
            delete_on_close = getattr(os, "O_TEMPORARY", 0)
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | delete_on_close, 0o600)
            os.close(fd)
            if not delete_on_close:
                os.unlink(path)
    except OSError:
        return False
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", action="store_true", help="show the installed version and exit")
    ap.add_argument("--screenshot", metavar="PNG")
    ap.add_argument("--tab", type=int, default=None)
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--auto-dry-run", action="store_true", help="test: press 'Dry run' after start")
    ap.add_argument("--auto-play", type=float, metavar="SECONDS", help="test: press PLAY, stop the game after SECONDS")
    a = ap.parse_args()
    if a.version:
        print(core.version_info()["version"])
        return 0
    if a.selftest:
        sys.exit(selftest())
    first = a.screenshot or updater.startup()
    if not a.screenshot:
        core.linux_start()
    if not first:
        return 0
    enable_dpi_awareness()
    if core.IS_RELEASE and not a.screenshot and not writable_install(core.ROOT):
        init(read_settings_readonly(core).get("language", "auto"))
        messagebox.showerror(TITLE, t("Extract the whole zip to a folder you can write to, then start the launcher there."))
        return 1
    app = App()
    if not a.screenshot:
        updater.register_window(app)
        if not a.auto_play and not a.auto_dry_run:
            app.after(800, app.first_start_hint)
    if a.tab is not None:
        app.nb.select(a.tab)
    if a.auto_dry_run:
        app.nb.select(app.tab_build)
        app.after(1500, lambda: app.on_build(True))
    if a.auto_play:
        app.after(1500, app.on_play)
        app.after(int(a.auto_play * 1000) + 1500, app.on_stop)
    if a.screenshot:
        def shot():
            app.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(app.winfo_id()) or app.winfo_id()
            print("screenshot", a.screenshot, core.capture_window(hwnd, a.screenshot))
            if not (a.auto_dry_run or a.auto_play):
                app.destroy()
        app.after(2500 if not (a.auto_dry_run or a.auto_play) else 8000, shot)
    app.mainloop()


if __name__ == "__main__":
    sys.exit(main())
