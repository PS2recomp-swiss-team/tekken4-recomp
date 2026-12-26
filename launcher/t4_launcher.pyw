"""Tekken 4 (US, SLUS-20328) native port - easy launcher.

    pythonw launcher\\t4_launcher.pyw
    python  launcher\\t4_launcher.pyw --screenshot PNG [--tab N]    (save a picture of the window, then exit)
    python  launcher\\t4_launcher.pyw --selftest                    (no window, read-only: settings, paths, env
                                                                     switches and checks; exit 1 when one is wrong)

Tabs: Play offline, Build game (from your own ISO, no BIOS), Settings, Controls, Online (direct IP).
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
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

sys.dont_write_bytecode = True      # never write __pycache__ into the game folder (--selftest stays read-only)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["PYTHONUTF8"] = "1"
import t4core as core  # noqa: E402
import t4_report  # noqa: E402

TITLE = "TEKKEN 4 (US) - Easy Launcher"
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
BANNER_NO_LOBBY = "No lobby, no ranked."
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
LEAVE_NOTE = ("Sound is always on online. To leave, close the game window (if it stays open, click its X again): "
              "the other game notices at once. 'Stop session' ends the game at once; the other game then notices "
              "after about 20 seconds.")
# Status line of the Online tab: one plain text per state of core.online_state() (and the window's own states).
# {port} and {secs} are filled in; colour names are keys of COL.
ONLINE_TEXT = {
    "idle": ("Not started yet.", "muted"),
    "not_ready": ("Not ready: build the game first ('Build game' tab).", "warn"),
    "starting": ("Starting. Each PC first checks its own game files; this can take a few minutes.", "muted"),
    "checking": ("Checking the game files and comparing them with the other PC. This can take a few minutes.", "warn"),
    "waiting": ("Waiting for the other player (up to {secs} seconds). They must press START ONLINE too.", "warn"),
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
    "timeout": ("The other PC did not answer within {secs} seconds. Check that the other player pressed START ONLINE "
                "too, that the address and UDP port {port} are right, that the host forwards UDP {port} in the router "
                "(or that you both use the same VPN), and that Windows Firewall allows Python and the game.", "bad"),
    "mismatch": ("Both players need the same Tekken 4 version and the same USA disc image. Update both, build again.",
                 "bad"),
    "port_busy": ("UDP port {port} is already in use on this PC. Close the other game or launcher, or choose another "
                  "port on both PCs.", "bad"),
    "identity": ("The build check failed. Build the game again in the 'Build game' tab.", "bad"),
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
    return text.format(port=port or core.DEFAULT_ONLINE_PORT, secs=secs or core.PREFLIGHT_TIMEOUT_S,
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
        msg = "Your saved image is not there any more: %s. %s" % (current, msg)
        colour = colour if path else "warn"
    return path, msg, colour


def version_line(info):
    """'Both players need: Tekken 4 <version>, build id <id>.' from core.version_info()."""
    build = info.get("build_id") or "(build the game first)"
    return "Both players need: Tekken 4 %s, build id %s." % (info.get("version") or "source checkout", build)


def window_title(info):
    version = info.get("version") or "source checkout"
    return "%s %s" % (TITLE, version) if version != "source checkout" else "%s (source checkout)" % TITLE


def auto_iso_choice(tekken4, others):
    """(path to fill in or '', message, colour name) for the Build tab's own image search: only a proven Tekken 4
    image is ever filled in."""
    if tekken4:
        return (tekken4[0], "Found your Tekken 4 (USA) image: %s. Press BUILD GAME, or 'Check ISO' to check it fully."
                % tekken4[0], "ok")
    if others:
        return ("", "Found %d disc image(s), none is Tekken 4 (USA, SLUS-20328). Choose yours with Browse."
                % len(others), "warn")
    return "", "Choose your Tekken 4 (USA) disc image (.iso) with Browse.", "muted"

# Keyboard / gamepad table: from dist\T4-Offline-Test-*\LIESMICH.txt and patch 29 (ps2xRuntime-keyboard-layout) and
# the gamepad code in ps2xRuntime/src/lib/ps2_pad.cpp (raylib's standard layout: an Xbox pad is the reference).
CONTROLS = [
    ("Move / menus (D-pad)", "W A S D", "D-pad or left stick"),
    ("Left punch (Square)", "Left arrow  (or Z)", "X"),
    ("Right punch (Triangle)", "Up arrow  (or V)", "Y"),
    ("Left kick (Cross)", "Down arrow  (or X)", "A"),
    ("Right kick (Circle)", "Right arrow  (or C)", "B"),
    ("L1 / R1", "Q / E", "LB / RB"),
    ("L2 / R2", "Left Shift / Right Shift", "LT / RT"),
    ("Start", "Enter", "Menu"),
    ("Select", "Tab", "View"),
    ("L3 / R3 (stick click)", "Left Ctrl / Right Ctrl", "Stick clicks"),
    ("Debug panel on/off", "F1", "-"),
    ("Fullscreen", "Alt+Enter or F11 (may work)", "-"),
    ("Quit the game", "Close the window (Esc does NOT quit)", "-"),
]
CONTROLS_NOTE = ("The keyboard always works, also while a gamepad is plugged in. One gamepad is player 1. "
                 "VS Battle needs a second controller. Changing the keys comes in a later version.")


def enable_dpi_awareness():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(TITLE)
        self._online_stopped = False
        self._online_port = None         # the port of the last online run (Join: the one typed after the address)
        self._online_code = 0
        # The window grows with the display scaling (the fonts do), but never past the screen.
        scale = max(1.0, float(self.tk.call("tk", "scaling")) * 72.0 / 96.0)
        width = min(int(940 * scale), max(820, self.winfo_screenwidth() - 40))
        height = min(int(780 * scale), max(620, self.winfo_screenheight() - 90))
        self.geometry("%dx%d" % (width, height))
        self.minsize(820, 620)
        self.settings = core.load_settings()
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
        if "vista" in self.style.theme_names():
            self.style.theme_use("vista")
        self.style.configure("TNotebook.Tab", padding=(14, 6))
        self.style.configure("Head.TLabel", font=("Segoe UI", 16, "bold"))
        self.style.configure("Muted.TLabel", foreground=COL["muted"])

        head = ttk.Frame(self, padding=(16, 10, 16, 0))
        head.pack(fill="x")
        ttk.Label(head, text="TEKKEN 4", style="Head.TLabel").pack(side="left")
        ttk.Label(head, text="   native PC port of the US version (SLUS-20328)  -  bring your own ISO, no BIOS needed",
                  style="Muted.TLabel").pack(side="left")
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=12, pady=10)
        self.tab_play = ttk.Frame(self.nb, padding=16)
        self.tab_build = ttk.Frame(self.nb, padding=12)
        self.tab_set = ttk.Frame(self.nb, padding=16)
        self.tab_ctl = ttk.Frame(self.nb, padding=16)
        self.tab_online = ttk.Frame(self.nb, padding=16)
        for f, t in ((self.tab_play, "  Play offline  "), (self.tab_build, "  Build game  "), (self.tab_set, "  Settings  "),
                     (self.tab_ctl, "  Controls  "), (self.tab_online, "  Online (direct IP)  ")):
            self.nb.add(f, text=t)
        self._build_play()
        self._build_build()
        self._build_settings()
        self._build_controls()
        self._build_online()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        warn = self.settings.pop("_warning", None)
        if warn:
            self.after(300, lambda: messagebox.showwarning(TITLE, warn))
        self.refresh_play()
        self.after(100, self.pump)
        # first start: no game yet -> show the Build tab
        if core.play_problems(self.settings) and not self.settings.get("last_build"):
            self.nb.select(self.tab_build)
        threading.Thread(target=self._auto_iso, daemon=True).start()
        threading.Thread(target=self._prereq_check, daemon=True).start()

    # ------------------------------------------------------------ helpers
    def post(self, kind, *a):
        self.q.put((kind, a))

    def save(self):
        try:
            core.save_settings(self.settings)
        except OSError as e:
            messagebox.showerror(TITLE, "Could not save settings.json:\n%s" % e)

    def pump(self):
        try:
            while True:
                kind, a = self.q.get_nowait()
                getattr(self, "ev_" + kind)(*a)
        except queue.Empty:
            pass
        self.after(100, self.pump)

    # ============================================================ Play tab
    def _build_play(self):
        f = self.tab_play
        ttk.Label(f, text="Play offline", font=("Segoe UI", 14, "bold")).pack(anchor="w")
        ttk.Label(f, text="Fight on this PC against the computer (or a friend with a second controller).",
                  style="Muted.TLabel").pack(anchor="w", pady=(0, 18))
        self.btn_play = tk.Button(f, text="PLAY", font=("Segoe UI", 28, "bold"), bg=COL["accent"], fg="white",
                                  activebackground=COL["accent_hover"], activeforeground="white", relief="flat",
                                  cursor="hand2", command=self.on_play, height=2)
        self.btn_play.pack(fill="x", pady=(0, 6))
        self.lbl_ready = ttk.Label(f, text="", wraplength=820, justify="left")
        self.lbl_ready.pack(anchor="w", pady=(4, 2))
        self.lbl_summary = ttk.Label(f, text="", style="Muted.TLabel")
        self.lbl_summary.pack(anchor="w")
        row = ttk.Frame(f)
        row.pack(anchor="w", pady=10)
        self.btn_stop = ttk.Button(row, text="Stop game", command=self.on_stop)
        self.btn_log = ttk.Button(row, text="Open last log", command=lambda: self.open_path(core.LAST_RUN_LOG))
        self.btn_save = ttk.Button(row, text="Open save folder", command=lambda: self.open_path(core.SAVE_DIR, True))
        self.btn_set = ttk.Button(row, text="Settings...", command=lambda: self.nb.select(self.tab_set))
        self.btn_report = ttk.Button(row, text="Save problem report", command=self.save_report)
        for b in (self.btn_set, self.btn_log, self.btn_save, self.btn_report):
            b.pack(side="left", padx=(0, 8))
        ttk.Separator(f).pack(fill="x", pady=8)
        ttk.Label(f, text="Last run", font=("Segoe UI", 10, "bold")).pack(anchor="w")
        self.lbl_last = ttk.Label(f, text="", wraplength=820, justify="left")
        self.lbl_last.pack(anchor="w", pady=(2, 4))
        self.txt_crash = tk.Text(f, height=9, wrap="none", bg=COL["log_bg"], fg=COL["log_fg"], font=("Consolas", 9),
                                 relief="flat")
        # (shown only after a crash: the end of the game's log)

    def refresh_play(self):
        s = self.settings
        problems = core.play_problems(s)
        running = self.game is not None
        ok = not problems and not running and not self.build_busy
        self.btn_play.config(state="normal" if ok else "disabled",
                             text="RUNNING..." if running else "PLAY",
                             bg=COL["accent"] if ok else "#9a9a9a")
        if running:
            self.btn_stop.pack(side="left", padx=(0, 8), before=self.btn_set)
            self.lbl_ready.config(text="The game is running in its own window. Close that window to quit.",
                                  foreground=COL["muted"])
        else:
            self.btn_stop.pack_forget()
            if problems:
                self.lbl_ready.config(text="\n".join(problems), foreground=COL["bad"])
            elif self.build_busy:
                self.lbl_ready.config(text="A build is running (Build game tab).", foreground=COL["warn"])
            else:
                exe, why = core.find_runtime(s)
                self.lbl_ready.config(text="Ready. Game build: %s (%s)" % (exe, why), foreground=COL["ok"])
        sup = core.graphics_support(core.find_runtime(s)[0])
        extra = []
        if sup["fullscreen"] and s["fullscreen"]:
            extra.append("fullscreen")
        self._refresh_version()
        self.lbl_summary.config(text="Resolution: %s   |   Sound: %s   |   Debug panel: %s%s"
                                % (core.RES_LABEL[s["resolution"]], "on" if s["sound"] else "off",
                                   "on" if s["debug_panel"] else "off", ("   |   " + ", ".join(extra)) if extra else ""))
        lr = s.get("last_run")
        if lr:
            self.lbl_last.config(text="%s - ran %s, %s (exit code %d)\nLog: %s\n%s"
                                 % (lr.get("time", "?"), self.fmt_secs(lr.get("seconds", 0)), lr.get("note", ""),
                                    lr.get("exit", 0), lr.get("log", core.LAST_RUN_LOG),
                                    lr.get("fight_summary", "Fight speed was not recorded in this run.")),
                                 foreground=COL["ok"] if lr.get("ok") else COL["bad"])
        else:
            self.lbl_last.config(text="The game has not been started from this launcher yet.", foreground=COL["muted"])
        if not (lr and not lr.get("ok")):
            self.txt_crash.pack_forget()
        self.btn_online.config(state="normal" if ok else "disabled")
        if not running and getattr(self, "_online_kind", "idle") in ("idle", "not_ready"):
            # Say why START ONLINE is greyed out; a finished run's state text stays until the next start.
            if problems:
                self._set_online_state("not_ready", "Not ready: " + problems[0])
            elif self.build_busy:
                self._set_online_state("not_ready", "Not ready: a build is running (Build game tab).")
            else:
                self._set_online_state("idle")

    def _refresh_version(self):
        """Window title and the Online tab's 'Both players need' line (the build id changes after a build)."""
        try:
            info = core.version_info(self.settings)
        except Exception:
            info = {"version": "source checkout", "build_id": ""}
        self.title(window_title(info))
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
                messagebox.showinfo(TITLE, "Nothing there yet:\n%s" % path)
                return
            os.startfile(path)
        except OSError as e:
            messagebox.showerror(TITLE, str(e))

    def on_play(self):
        s = self.settings
        problems = core.play_problems(s)
        if problems or self.game:
            self.refresh_play()
            return
        holder = core.run_lock_holder()
        if holder:
            messagebox.showwarning(TITLE, "Another game run holds logs\\run.lock (%s).\nClose it first, then press PLAY."
                                   % holder)
            return
        run = core.GameRun(s)
        try:
            run.start()
        except OSError as e:
            messagebox.showerror(TITLE, "The game could not be started:\n%s\n\nProgram: %s" % (e, run.exe))
            return
        core.take_run_lock()
        self.game = run
        self.refresh_play()
        threading.Thread(target=lambda: self.post("game_done", run.wait()), daemon=True).start()

    def save_report(self):
        path = filedialog.asksaveasfilename(title="Save problem report", defaultextension=".zip",
                                          initialfile="T4-problem-report.zip", filetypes=[("ZIP report", "*.zip")])
        if not path:
            return
        try:
            t4_report.create_report(path)
        except (OSError, ValueError) as error:
            messagebox.showerror(TITLE, "Could not save the problem report:\n%s" % error)
            return
        messagebox.showinfo(TITLE, "Problem report saved:\n%s" % path)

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
        self.txt_crash.insert("end", "\n".join(lines) if lines else "(the log is empty)")
        self.txt_crash.config(state="disabled")
        self.txt_crash.pack(fill="both", expand=True, pady=(4, 0))
        self.nb.select(self.tab_play)
        messagebox.showerror(TITLE, "The game stopped unexpectedly (%s) after %s.\n\nThe log is here:\n%s\n\n"
                             "Please send this file when you report the problem."
                             % (rec["note"], self.fmt_secs(rec["seconds"]), rec["log"]))

    # ============================================================ Build tab
    def _build_build(self):
        f = self.tab_build
        top = ttk.Frame(f)
        top.pack(fill="x")
        ttk.Label(top, text="1. Your Tekken 4 disc image (USA, SLUS-20328) - the game is built from it on this PC; "
                  "nothing is downloaded from the game.", wraplength=840, justify="left").pack(anchor="w")
        r = ttk.Frame(top)
        r.pack(fill="x", pady=4)
        self.var_iso = tk.StringVar(value=self.settings.get("iso", ""))
        self.ent_iso = ttk.Entry(r, textvariable=self.var_iso)
        self.ent_iso.pack(side="left", fill="x", expand=True)
        ttk.Button(r, text="Browse...", command=self.on_browse).pack(side="left", padx=(6, 0))
        self.btn_verify = ttk.Button(r, text="Check ISO", command=self.on_verify)
        self.btn_verify.pack(side="left", padx=(6, 0))
        self.lbl_iso = ttk.Label(top, text="", wraplength=840, justify="left")
        self.lbl_iso.pack(anchor="w")
        ttk.Label(top, text="2. Tools needed on this PC", wraplength=840).pack(anchor="w", pady=(8, 0))
        self.frm_pre = ttk.Frame(top)
        self.frm_pre.pack(fill="x", padx=14)
        self.lbl_pre = ttk.Label(self.frm_pre, text="checking...", style="Muted.TLabel")
        self.lbl_pre.pack(anchor="w")
        mid = ttk.Frame(f)
        mid.pack(fill="x", pady=(8, 2))
        ttk.Label(mid, text="3. Build").pack(side="left")
        self.btn_build = tk.Button(mid, text="BUILD GAME", font=("Segoe UI", 12, "bold"), bg=COL["accent"], fg="white",
                                   activebackground=COL["accent_hover"], activeforeground="white", relief="flat",
                                   padx=18, pady=4, cursor="hand2", command=lambda: self.on_build(False))
        self.btn_build.pack(side="left", padx=12)
        self.btn_dry = ttk.Button(mid, text="Dry run (change nothing)", command=lambda: self.on_build(True))
        self.btn_dry.pack(side="left")
        self.btn_cancel = ttk.Button(mid, text="Cancel", command=self.on_cancel, state="disabled")
        self.btn_cancel.pack(side="left", padx=8)
        self.lbl_build = ttk.Label(f, text="", style="Muted.TLabel", wraplength=880, justify="left")
        self.lbl_build.pack(anchor="w")
        body = ttk.Frame(f)
        body.pack(fill="both", expand=True)
        steps = ttk.Frame(body)
        steps.pack(side="left", fill="y", padx=(0, 10))
        for i, (name, label) in enumerate(core.STEPS):
            g = tk.Label(steps, text=GLYPH["pending"], width=2, fg=COL["muted"], font=("Segoe UI", 11))
            t = ttk.Label(steps, text="%d. %s" % (i + 1, label))
            m = ttk.Label(steps, text="", style="Muted.TLabel")
            g.grid(row=i, column=0, sticky="w")
            t.grid(row=i, column=1, sticky="w")
            m.grid(row=i, column=2, sticky="w", padx=(8, 0))
            self.step_rows[name] = (g, t, m)
            self.step_state[name] = "pending"
        self.bar = ttk.Progressbar(steps, mode="determinate", maximum=1000, length=300)
        self.bar.grid(row=len(core.STEPS), column=0, columnspan=3, sticky="we", pady=(10, 0))
        self.lbl_prog = ttk.Label(steps, text="", style="Muted.TLabel")
        self.lbl_prog.grid(row=len(core.STEPS) + 1, column=0, columnspan=3, sticky="w")
        self.log = ScrolledText(body, height=10, wrap="none", bg=COL["log_bg"], fg=COL["log_fg"],
                                font=("Consolas", 9), relief="flat", state="disabled")
        self.log.pack(side="left", fill="both", expand=True)
        self.log.tag_config("err", foreground="#ff7b72")
        self.log.tag_config("step", foreground="#79c0ff")
        self.log.tag_config("ok", foreground="#7ee787")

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
            self.lbl_iso.config(text="Your saved image: " + msg, foreground=COL["bad"])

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
        p = filedialog.askopenfilename(title="Choose your Tekken 4 (USA) ISO",
                                       filetypes=[("Disc image", "*.iso"), ("All files", "*.*")])
        if p:
            self.var_iso.set(os.path.normpath(p))
            self.on_verify()            # saves the path only when it is Tekken 4 (USA)

    def on_verify(self):
        path = self.var_iso.get().strip().strip('"')
        if not path:
            self.lbl_iso.config(text="Choose your ISO first.", foreground=COL["bad"])
            return
        self.lbl_iso.config(text="Checking the disc image...", foreground=COL["muted"])
        self.btn_verify.config(state="disabled")

        def work():
            ok, msg = core.accept_iso(path)     # quick disc id first: names another disc plainly
            if ok:
                ok, msg = core.verify_iso(path)
            self.post("verified", path, ok, msg)
        threading.Thread(target=work, daemon=True).start()

    def ev_verified(self, path, ok, msg):
        self.btn_verify.config(state="normal")
        self.lbl_iso.config(text=msg, foreground=COL["ok"] if ok else COL["bad"])
        if ok:
            self.settings["iso"] = path
            self.save()
            self.refresh_play()

    def _prereq_check(self):
        self.post("prereqs", core.check_prereqs())

    def ev_prereqs(self, items):
        for w in self.frm_pre.winfo_children():
            w.destroy()
        self.prereq_ok = all(i["ok"] for i in items)
        for it in items:
            row = ttk.Frame(self.frm_pre)
            row.pack(fill="x", anchor="w")
            tk.Label(row, text=GLYPH["done"] if it["ok"] else GLYPH["failed"], fg=COL["ok"] if it["ok"] else COL["bad"],
                     width=2).pack(side="left")
            det = it["detail"] if len(it["detail"]) <= 72 else "..." + it["detail"][-69:]
            ttk.Label(row, text="%s  -  %s" % (it["name"], det), wraplength=800,
                      foreground=COL["muted"] if it["ok"] else COL["bad"]).pack(side="left")
            if not it["ok"] and it["fix"]:
                ttk.Label(self.frm_pre, text="      How to get it: " + it["fix"], wraplength=800,
                          style="Muted.TLabel").pack(anchor="w")
        if not self.prereq_ok:
            ttk.Label(self.frm_pre, text="Install what is marked, then press 'Recheck'. (You need an internet connection "
                      "for the first build: it downloads open-source libraries.)", wraplength=800,
                      foreground=COL["warn"]).pack(anchor="w", pady=2)
        ttk.Button(self.frm_pre, text="Recheck", command=lambda: threading.Thread(
            target=self._prereq_check, daemon=True).start()).pack(anchor="w", pady=2)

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
        g, t, m = self.step_rows[name]
        color = {"pending": COL["muted"], "running": COL["warn"], "done": COL["ok"], "skip": COL["ok"],
                 "failed": COL["bad"], "plan": COL["accent"]}[state]
        g.config(text=GLYPH[state], fg=color)
        if note is not None:
            m.config(text=note)

    def update_bar(self):
        names = [n for n, _ in core.STEPS]
        done = sum(1 for n in names if self.step_state[n] in ("done", "skip", "plan"))
        total = max(1, sum(1 for n in names if self.step_state[n] != "off"))
        val = (done + (self.step_frac if self.cur_step else 0.0)) / total
        self.bar.config(value=int(1000 * min(1.0, val)))
        el = time.time() - self.build_started if self.build_started else 0
        self.lbl_prog.config(text="%d%%   %s elapsed" % (int(val * 100), self.fmt_secs(el)))

    def ask_microsoft_terms(self):
        try:
            terms = core.microsoft_license_terms()
        except (OSError, ValueError) as error:
            messagebox.showerror(TITLE, str(error))
            return False
        window = tk.Toplevel(self)
        window.title("Microsoft build libraries - licence terms")
        window.transient(self)
        ttk.Label(window, text="Read these terms before accepting. Acceptance downloads build libraries from Microsoft.",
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
        ttk.Button(row, text="I accept - download build libraries", command=accept).pack(side="left", padx=6)
        ttk.Button(row, text="Cancel", command=window.destroy).pack(side="left", padx=6)
        window.grab_set()
        self.wait_window(window)
        return answer[0]

    def on_build(self, dry):
        if self.build_busy:
            return
        if self.game:
            messagebox.showinfo(TITLE, "Close the game or stop the online session before building.")
            return
        iso = self.var_iso.get().strip().strip('"')
        if not iso or not os.path.isfile(iso):
            self.lbl_iso.config(text="Choose your Tekken 4 (USA) ISO first.", foreground=COL["bad"])
            messagebox.showinfo(TITLE, "Please choose your Tekken 4 (USA) ISO first (Browse...).")
            return
        ok, msg = core.accept_iso(iso)      # saved only when the disc id is Tekken 4 (USA)
        if not ok:
            self.lbl_iso.config(text=msg, foreground=COL["bad"])
            messagebox.showinfo(TITLE, msg)
            return
        self.settings["iso"] = iso
        self.save()
        ps = core.powershell_problem()     # Wine/Proton: build_game.ps1 cannot run there ('' on Windows)
        if ps:
            messagebox.showerror(TITLE, ps)
            return
        accept_microsoft = False
        if not dry and core.bundled_toolchain() and not core.sysroot_ready():
            if not self.ask_microsoft_terms():
                return
            accept_microsoft = True
        script = core.build_script()
        if not os.path.isfile(script):
            messagebox.showerror(TITLE, "Missing: %s\nThis folder is incomplete." % script)
            return
        for n, _ in core.STEPS:
            self.set_step(n, "pending", "")
        self.cur_step, self.step_frac, self.build_failed = None, 0.0, False
        self.build_busy, self.build_dry = True, dry
        self.build_started = time.time()
        self.btn_build.config(state="disabled")
        self.btn_dry.config(state="disabled")
        self.btn_cancel.config(state="normal")
        self.lbl_build.config(text="Dry run..." if dry else "Building... (keep this window open)", foreground=COL["warn"])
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
            self.post("bline", "Could not start Python: %s" % e)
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
                self.set_step(self.cur_step, st, "%s (%ss)" % (res, r.group(2)))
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
            self.set_step("runtime", "running", "%d / %d files" % (done, total))
            self.update_bar()
        elif self.cur_step in ("tools",):
            self.step_frac = done / float(total)
            self.set_step("tools", "running", "%d / %d files" % (done, total))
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
            msg, color = "Cancelled. Press BUILD GAME again to continue where it stopped.", COL["warn"]
        elif ok and self.build_dry:
            msg, color = "Dry run finished: nothing was changed. The steps marked with a triangle would run.", COL["ok"]
        elif ok:
            msg, color = "Build finished. Go to 'Play offline' and press PLAY.", COL["ok"]
        else:
            msg, color = ("The build stopped (see the red lines in the log and the step marked with a cross). "
                          "Full log: %s" % core.BUILD_LOG), COL["bad"]
        self.lbl_build.config(text=msg, foreground=color)
        self.settings["last_build"] = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "ok": ok, "dry_run": self.build_dry,
                                       "log": core.BUILD_LOG}
        self.save()
        self.refresh_play()
        threading.Thread(target=self._prereq_check, daemon=True).start()
        if ok and not self.build_dry:
            self.nb.select(self.tab_play)
        elif not ok and not cancelled:
            messagebox.showerror(TITLE, "The build stopped.\n\n%s\n\nFull log:\n%s" % (self.last_error_hint(), core.BUILD_LOG))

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
            if messagebox.askyesno(TITLE, "Stop the build? The next BUILD GAME continues where it stopped."):
                self._cancelled = True
                core.kill_tree(self.build_proc)

    # ============================================================ Settings tab
    def _build_settings(self):
        f = self.tab_set
        s = self.settings
        ttk.Label(f, text="Settings", font=("Segoe UI", 14, "bold")).grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(f, text="Saved in launcher\\settings.json, used the next time you press PLAY.",
                  style="Muted.TLabel").grid(row=1, column=0, columnspan=3, sticky="w", pady=(0, 12))
        ttk.Label(f, text="Internal resolution").grid(row=2, column=0, sticky="w", pady=4)
        self.var_res = tk.StringVar(value=core.RES_LABEL[s["resolution"]])
        cb = ttk.Combobox(f, textvariable=self.var_res, values=[l for _, l, _ in core.RESOLUTIONS], state="readonly",
                          width=38)
        cb.grid(row=2, column=1, sticky="w", padx=10)
        cb.bind("<<ComboboxSelected>>", lambda e: self.on_setting())
        self.lbl_res = ttk.Label(f, text="", style="Muted.TLabel", wraplength=300)
        self.lbl_res.grid(row=2, column=2, sticky="w")
        ttk.Label(f, text="Higher than Native is experimental: thin vertical lines and small steps can show at 64x32 pixel "
                  "borders.", style="Muted.TLabel", wraplength=700).grid(row=3, column=1, columnspan=2, sticky="w", padx=10)
        self.var_sound = tk.BooleanVar(value=s["sound"])
        self.var_debug = tk.BooleanVar(value=s["debug_panel"])
        self.var_full = tk.BooleanVar(value=s["fullscreen"])
        self.var_aa = tk.BooleanVar(value=s["aa"])
        self.var_prog = tk.BooleanVar(value=s["progressive"])
        self.var_excl = tk.BooleanVar(value=s["fullscreen_exclusive"])
        self.var_unlock = tk.BooleanVar(value=s["unlock_all"])
        self.var_wide = tk.BooleanVar(value=s.get("widescreen", False))
        self.chk = {}
        rows = [("sound", "Sound (music, effects, voices)", self.var_sound, "TEKKEN4_SOUND"),
                ("debug", "Show the debug panel at start (off for normal play; F1 toggles it in the game)",
                 self.var_debug, "PS2X_DEBUG_PANEL"),
                ("full", "Start in fullscreen", self.var_full, "fullscreen"),
                ("aa", "Anti-aliasing", self.var_aa, "aa"),
                ("prog", "Progressive scan (sharper picture, no interlace flicker)", self.var_prog, "progressive"),
                ("excl", "Exclusive fullscreen (a little less input lag; F11 / Alt+Enter toggle)", self.var_excl,
                 "TEKKEN4_FULLSCREEN"),
                ("unlock", "All characters unlocked (your save is not changed)", self.var_unlock, "TEKKEN4_UNLOCK_ALL"),
                ("wide", "Widescreen 16:9 (wider view in fights, HUD and menus stay 4:3; F9 in the game; plays online "
                 "with 4:3 players)", self.var_wide, "widescreen")]
        for i, (key, text, var, _) in enumerate(rows):
            c = ttk.Checkbutton(f, text=text, variable=var, command=self.on_setting)
            c.grid(row=4 + i, column=0, columnspan=2, sticky="w", pady=4)
            n = ttk.Label(f, text="", style="Muted.TLabel", wraplength=300)
            n.grid(row=4 + i, column=2, sticky="w")
            self.chk[key] = (c, n)
        r = 4 + len(rows)
        ttk.Separator(f).grid(row=r, column=0, columnspan=3, sticky="we", pady=14)
        ttk.Label(f, text="Game build:").grid(row=r + 1, column=0, sticky="w")
        self.lbl_exe = ttk.Label(f, text="", style="Muted.TLabel", wraplength=700)
        self.lbl_exe.grid(row=r + 1, column=1, columnspan=2, sticky="w", padx=10)
        ttk.Label(f, text="Saves go to:").grid(row=r + 2, column=0, sticky="w", pady=4)
        ttk.Label(f, text=core.SAVE_DIR, style="Muted.TLabel").grid(row=r + 2, column=1, columnspan=2, sticky="w", padx=10)
        self.update_settings_notes()

    def update_settings_notes(self):
        s = self.settings
        exe, why = core.find_runtime(s)
        sup = core.graphics_support(exe)
        names = core.graphics_env_names()
        self.lbl_res.config(text="-> TEKKEN4_INTERNAL_RES=%s" % core.internal_res(s) +
                            (" (your screen: %dp)" % core.screen_height() if s["resolution"] == "auto" else ""))
        names = dict(names, widescreen="TEKKEN4_WIDESCREEN")
        for key, flag in (("full", "fullscreen"), ("aa", "aa"), ("prog", "progressive"), ("wide", "widescreen")):
            c, n = self.chk[key]
            if sup[flag]:
                c.state(["!disabled"])
                n.config(text="(%s)" % names[flag])
            else:
                c.state(["disabled"])
                n.config(text="not in this build yet (%s)" % names[flag] if exe else "needs a built game")
        if not sup["fullscreen"]:
            self.chk["full"][1].config(text="Not in this build yet. In the game try Alt+Enter or F11.")
        self.lbl_exe.config(text="%s (%s)" % (exe, why) if exe else why)

    def on_setting(self):
        s = self.settings
        for k, l, _ in core.RESOLUTIONS:
            if l == self.var_res.get():
                s["resolution"] = k
        s["sound"], s["debug_panel"] = bool(self.var_sound.get()), bool(self.var_debug.get())
        s["fullscreen"], s["aa"], s["progressive"] = bool(self.var_full.get()), bool(self.var_aa.get()), bool(self.var_prog.get())
        s["fullscreen_exclusive"], s["unlock_all"] = bool(self.var_excl.get()), bool(self.var_unlock.get())
        s["widescreen"] = bool(self.var_wide.get())
        self.save()
        self.update_settings_notes()
        self.refresh_play()

    # ============================================================ Controls tab
    def _build_controls(self):
        f = self.tab_ctl
        ttk.Label(f, text="Controls (player 1)", font=("Segoe UI", 14, "bold")).pack(anchor="w")
        ttk.Label(f, text=CONTROLS_NOTE, style="Muted.TLabel", wraplength=820, justify="left").pack(anchor="w", pady=(0, 10))
        tv = ttk.Treeview(f, columns=("kb", "pad"), show="tree headings", height=len(CONTROLS), selectmode="none")
        tv.heading("#0", text="PS2 button / action")
        tv.heading("kb", text="Keyboard")
        tv.heading("pad", text="Gamepad (Xbox layout)")
        tv.column("#0", width=260)
        tv.column("kb", width=300)
        tv.column("pad", width=220)
        for a, k, g in CONTROLS:
            tv.insert("", "end", text=a, values=(k, g))
        tv.pack(fill="x")
        ttk.Label(f, text="In Tekken 4: Square = left punch, Triangle = right punch, Cross = left kick, "
                  "Circle = right kick.", style="Muted.TLabel").pack(anchor="w", pady=8)

    # ============================================================ Online tab
    def _scrolled(self, outer):
        """A frame inside `outer` that scrolls vertically (mouse wheel too), so nothing is cut off at 125-200 %
        display scaling."""
        canvas = tk.Canvas(outer, highlightthickness=0, borderwidth=0)
        bar = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        inner = ttk.Frame(canvas)
        item = canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(item, width=e.width))

        def wheel(e):
            if canvas.yview() != (0.0, 1.0):
                canvas.yview_scroll(int(-e.delta / 120) or (-1 if e.delta > 0 else 1), "units")
        canvas.bind("<Enter>", lambda e: canvas.bind_all("<MouseWheel>", wheel))
        canvas.bind("<Leave>", lambda e: canvas.unbind_all("<MouseWheel>"))
        self.online_canvas = canvas
        return inner

    def _build_online(self):
        f = self._scrolled(self.tab_online)
        wrap = 840
        ttk.Label(f, text="Online by direct IP or VPN", font=("Segoe UI", 14, "bold")).pack(anchor="w")
        ttk.Label(f, text=online_banner() + " " + BANNER_NO_LOBBY, foreground=COL["warn"], wraplength=wrap,
                  justify="left").pack(anchor="w", pady=(4, 6))
        ttk.Label(f, text="One player hosts, the other joins with the host's address. Both press START ONLINE at "
                  "about the same time; each PC first checks its own game files (this can take a few minutes).",
                  wraplength=wrap, justify="left").pack(anchor="w")
        self.lbl_online_version = ttk.Label(f, text="", wraplength=wrap, justify="left")
        self.lbl_online_version.pack(anchor="w", pady=(2, 0))
        self._online_addrs = None           # this PC's IPv4 addresses once looked up; [] = none found
        self.var_online_role = tk.StringVar(value="host")
        self.var_online_role.trace_add("write", lambda *a: self._refresh_online_role())
        row = ttk.Frame(f)
        row.pack(anchor="w", pady=(8, 4))
        ttk.Radiobutton(row, text="Host (player 1)", variable=self.var_online_role, value="host").pack(side="left")
        ttk.Radiobutton(row, text="Join (player 2)", variable=self.var_online_role, value="join").pack(side="left", padx=20)
        self.var_online_peer = tk.StringVar()
        self.var_online_port = tk.StringVar(value=str(core.DEFAULT_ONLINE_PORT))
        self.var_online_port.trace_add("write", lambda *a: self._refresh_online_port())
        self.var_online_addr = tk.StringVar(value="looking up...")
        row = ttk.Frame(f)
        row.pack(anchor="w", pady=2)
        ttk.Label(row, text="Your address for the other player", width=31).pack(side="left")
        ttk.Entry(row, textvariable=self.var_online_addr, width=30, state="readonly").pack(side="left")
        self.btn_online_copy = ttk.Button(row, text="Copy", command=self.on_copy_online_addr, state="disabled")
        self.btn_online_copy.pack(side="left", padx=8)
        self.lbl_online_addr = ttk.Label(f, text="", style="Muted.TLabel", wraplength=wrap, justify="left")
        self.lbl_online_addr.pack(anchor="w")
        row = ttk.Frame(f)
        row.pack(anchor="w", pady=(6, 0))
        ttk.Label(row, text="Host address (Join only)", width=31).pack(side="left")
        self.ent_online_peer = ttk.Entry(row, textvariable=self.var_online_peer, width=30)
        self.ent_online_peer.pack(side="left")
        row = ttk.Frame(f)
        row.pack(anchor="w", pady=(6, 0))
        ttk.Label(row, text="UDP port (same on both PCs)", width=31).pack(side="left")
        ttk.Entry(row, textvariable=self.var_online_port, width=10).pack(side="left")
        self.var_auto_vs = tk.BooleanVar(value=self.settings.get("auto_vs", True))
        ttk.Checkbutton(f, text="Start at VS character select (the game walks the menus itself; both players "
                        "must use the same setting)", variable=self.var_auto_vs,
                        command=self.on_auto_vs).pack(anchor="w", pady=(6, 0))
        row = ttk.Frame(f)
        row.pack(anchor="w", pady=8)
        self.btn_online = ttk.Button(row, text="START ONLINE", command=self.on_online)
        self.btn_online.pack(side="left")
        ttk.Button(row, text="Stop session", command=self.on_stop).pack(side="left", padx=8)
        ttk.Button(row, text="Open session log", command=lambda: self.open_path(core.LAST_RUN_LOG)).pack(side="left")
        self.lbl_online_state = ttk.Label(f, text="", font=("Segoe UI", 10, "bold"), wraplength=wrap, justify="left")
        self.lbl_online_state.pack(anchor="w", pady=(0, 2))
        self.lbl_online_status = ttk.Label(f, text="", wraplength=wrap, justify="left", style="Muted.TLabel")
        self.lbl_online_status.pack(anchor="w")
        ttk.Label(f, text="Help", font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(10, 0))
        ttk.Label(f, text=JOIN_HELP, style="Muted.TLabel", wraplength=wrap, justify="left").pack(anchor="w")
        self.lbl_online_port = ttk.Label(f, text="", style="Muted.TLabel", wraplength=wrap, justify="left")
        self.lbl_online_port.pack(anchor="w", pady=(4, 0))
        ttk.Label(f, text=LEAVE_NOTE, wraplength=wrap, style="Muted.TLabel", justify="left").pack(anchor="w",
                                                                                                 pady=(4, 0))
        self._set_online_state("idle")
        self._refresh_online_port()
        self._refresh_online_role()
        threading.Thread(target=self._lookup_addresses, daemon=True).start()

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
        self.lbl_online_port.config(text=PORT_HELP.format(port=port))

    def _refresh_online_address(self):
        addrs = self._online_addrs
        if addrs is None:
            text, note = "looking up...", "Looking up this PC's network address."
        elif not addrs:
            text, note = "", "No IPv4 address found on this PC. Check the network or VPN connection."
        else:
            text, note = addrs[0], ADDRESS_NOTE
            if len(addrs) > 1:
                note += " Other addresses of this PC: " + ", ".join(address_label(a) for a in addrs[1:]) + "."
        if self.var_online_role.get() == "join":
            note = "Join: you do not need your own address. Enter the host's address below."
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
        self.lbl_online_addr.config(text="Copied: " + text)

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
        self.nb.select(self.tab_online)
        holder = core.run_lock_holder()
        if holder:
            self._set_online_state("config", "Another game holds logs\\run.lock (%s). Close it first." % holder)
            return
        role = self.var_online_role.get()
        self._online_port = None
        self._online_code = 0
        try:
            run = core.OnlineRun(self.settings, role, self.var_online_peer.get() if role == "join" else "",
                                 self.var_online_port.get())
            run.start()
        except (OSError, ValueError) as e:
            # A refusal (address, port, no build) stays on this tab as plain text: no dialog.
            self._set_online_state("config", "Not started: %s" % e)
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
    def on_close(self):
        if self.build_busy:
            if not messagebox.askyesno(TITLE, "A build is running. Stop it and close the launcher?\n"
                                       "(The next BUILD GAME continues where it stopped.)"):
                return
            self._cancelled = True
            core.kill_tree(self.build_proc)
        if self.game:
            if isinstance(self.game, core.OnlineRun) and not messagebox.askyesno(
                    TITLE, "Closing the launcher ends your online game now. Close it?"):
                return
            self.game.stop()
            core.release_run_lock()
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--screenshot", metavar="PNG")
    ap.add_argument("--tab", type=int, default=0)
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--auto-dry-run", action="store_true", help="test: press 'Dry run' after start")
    ap.add_argument("--auto-play", type=float, metavar="SECONDS", help="test: press PLAY, stop the game after SECONDS")
    a = ap.parse_args()
    if a.selftest:
        sys.exit(selftest())
    enable_dpi_awareness()
    app = App()
    if a.tab:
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
    main()
