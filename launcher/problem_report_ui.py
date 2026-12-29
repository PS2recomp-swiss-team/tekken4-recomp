"""T5DR report dialog with T4's local log selection and redaction rules."""
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4
import zipfile
import os
import queue
import shutil
import tempfile
import threading
import tkinter as tk
from tkinter import ttk

import t4_report as report
import t4core as core
from t4_help import Sender
from t4_i18n import N_, t, i18n
from scroll_area import VScroll

NOTE_MAX = 2000
CONTACT_MAX = 80
PRIVACY = N_("Reports contain cleaned game and build logs. No saves, disc data or passwords.")
SEND_NOTICE = N_("Send your note, cleaned logs, language, Windows and game versions to the developer?")


@dataclass
class Group:
    key: str
    title: str
    size: int


@dataclass
class Result:
    path: str
    zip_size: int
    members: list


def discover(root):
    groups = []
    titles = (N_("Last run"), N_("Previous run"), N_("Build log"), N_("Last online match"),
              N_("Last online match, frame by frame"))
    assert len(titles) == len(report.LOG_FILES)
    for name, title in zip(report.LOG_FILES, titles):
        path = report.source_path(root, name)
        report._no_links(path)
        if path.is_file() and path.stat().st_size <= report.MAX_LOG_BYTES:
            groups.append(Group(name, title, path.stat().st_size))
    return groups


def make_zip(root, dest, note, enabled):
    dest = Path(dest)
    report._no_links(dest)
    dest.mkdir(parents=True, exist_ok=True)
    path = report.create_report(dest / ("Tekken4-report-" + uuid4().hex[:8] + ".zip"), root,
                                selected=enabled, note=note, include_index=True)
    with zipfile.ZipFile(path) as archive:
        members = [(i.filename, i.file_size) for i in archive.infolist()]
    return Result(path, os.path.getsize(path), members)


def human(n):
    """A size for reading (report.human with the language's decimal sign)."""
    if n < 1024:
        return t("{count} bytes", count=n)
    if n < 1 << 20:
        return f"{n / 1024:.0f} KB"
    return (i18n.num(n / (1 << 20), 1) if i18n else f"{n / (1 << 20):.1f}") + " MB"


def _work(q, make_context, dest_dir, note, enabled):
    """Worker thread body (a module function: it holds no Tk object)."""
    try:
        q.put(("ok", make_zip(make_context(), dest_dir, note, enabled)))
    except Exception as e:      # noqa: BLE001 -- shown to the player
        q.put(("err", e))


def _send_work(q, make_context, sender, note, contact, enabled):
    """Make the zip in a folder of its own, send it, remove it. Puts ("sent", (Result, reply)) or ("send_err", e)."""
    tmp = None
    try:
        report._no_links(Path(core.LOG_DIR))
        os.makedirs(core.LOG_DIR, exist_ok=True)
        tmp = tempfile.mkdtemp(prefix="t4-report-", dir=core.LOG_DIR)
        res = make_zip(make_context(), tmp, note, enabled)
        q.put(("progress", (0, res.zip_size)))
        reply = sender.send(res.path, note, contact, progress=lambda a, b: q.put(("progress", (a, b))))
        q.put(("sent", (res, reply)))
    except Exception as e:      # noqa: BLE001 -- shown to the player, who can still save it
        q.put(("send_err", e))
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


def _probe_work(q, sender):
    try:
        q.put(("probe", sender.probe()))
    except Exception:          # offline: keep Save available
        q.put(("probe", None))


def send_error_text(e):
    """What the player reads when sending did not work (report_upload.ReportError codes)."""
    code = getattr(e, "code", "")
    if code == "unsupported" or code == "reports_off":
        return t("The server cannot take reports yet. Save the zip and send it yourself.")
    if code == "rate_limited":
        return t("Enough reports from this PC for today. Save the zip and send it yourself.")
    if code in ("report_size",):
        return t("The report is too big to send. Save the zip and send it yourself.")
    if code in ("connect_failed", "timeout", "disconnected", "tls_mismatch"):
        return t("The server could not be reached. Check the internet connection, or save the zip.")
    return t("The report could not be sent: {error}", error=getattr(e, "msg", "") or e)


class ReportDialog:
    def __init__(self, parent, make_context, dest_dir, reveal=None, issues_url="", log=None, visible=True,
                 sender=None):
        self.parent = parent
        self.make_context = make_context
        self.dest_dir = dest_dir
        self.reveal = reveal
        self.issues_url = issues_url
        self.log = log or (lambda _m: None)
        self.sender = sender
        self.ready = False
        self.result = None
        self.error = None
        self.sent = None                     # the server's reply after Send: {"id", "webhook"}
        self.send_error = None
        self.opened = 0                      # how many times the folder was opened (tests read it)
        self.q = queue.Queue()
        self.pending = 0                     # worker threads whose last message has not come yet
        self.vars = {}
        self.top = tk.Toplevel(parent)
        if not visible:
            self.top.withdraw()              # tests: never mapped, never takes the focus
        self.top.title(t("Report a problem"))
        px = getattr(parent, "px", int)
        width, height = self.top.winfo_screenwidth() - 36, self.top.winfo_screenheight() - 86
        self.top.minsize(min(px(710), width), min(px(520), height))
        self.top.geometry("%dx%d" % (min(px(748), width), min(px(705), height)))
        self.wrap = px(620)
        self.top.protocol("WM_DELETE_WINDOW", self.close)
        self.scroll = VScroll(self.top, px)
        self.body = self.scroll.inner
        self.body.configure(padding=px(16))
        try:
            self.groups = discover(self.make_context())
        except Exception as e:      # noqa: BLE001 -- the window must open even when a folder is odd
            self.groups = []
            self.error = e
        self._form()
        self.scroll.adopt()
        if self.sender is not None:
            self.pending += 1
            threading.Thread(target=_probe_work, args=(self.q, self.sender), daemon=True).start()
            self._start_poll()

    # ---------------------------------------------------------------- form
    def _form(self):
        b = self.body
        b.columnconfigure(0, weight=1)
        ttk.Label(b, text=t("Report a problem"), style="H1.TLabel").grid(row=0, column=0, sticky="w")
        self.lead = ttk.Label(b, wraplength=self.wrap, justify="left", text=self._lead())
        self.lead.grid(row=1, column=0, sticky="w", pady=(4, 10))

        note_header = ttk.Frame(b)
        note_header.grid(row=2, column=0, sticky="we")
        ttk.Label(note_header, text=t("What happened? (optional)"), style="H2.TLabel").pack(anchor="w")
        ttk.Label(note_header, wraplength=self.wrap, justify="left",
                  text=t("Include the date and time, online or offline, fighter and stage, what you expected, "
                         "and what happened instead.")).pack(anchor="w", pady=(0, 4))
        self.note = tk.Text(b, height=3, width=40, wrap="word",
                            font=(i18n.ui_family() if i18n else "Segoe UI", 10))
        self.note.grid(row=3, column=0, sticky="we", pady=(2, 6))
        crow = self.contact_row = ttk.Frame(b)
        crow.grid(row=4, column=0, sticky="we", pady=(0, 8))
        ttk.Label(crow, text=t("Contact (optional, e.g. your Discord name):")).pack(side="left")
        self.contact = ttk.Entry(crow, width=32)
        self.contact.pack(side="left", padx=(8, 0), fill="x", expand=True)

        self.notice = ttk.Label(b, wraplength=self.wrap, justify="left", style="Muted.TLabel", text=t(SEND_NOTICE))
        self.notice.grid(row=5, column=0, sticky="w")
        self.status_var = tk.StringVar()
        ttk.Label(b, textvariable=self.status_var, style="Muted.TLabel", wraplength=self.wrap, justify="left").grid(
            row=6, column=0, sticky="w")
        row = ttk.Frame(b)
        row.grid(row=7, column=0, sticky="we", pady=(6, 10))
        self.send_btn = ttk.Button(row, text=t("Send to the developer"), command=self.send, default="active",
                                   state="disabled")
        self.save_btn = ttk.Button(row, text=t("Save report"), command=self.save)
        self.cancel_btn = ttk.Button(row, text=t("Cancel"), command=self.close)
        if self.sender is not None:
            self.send_btn.pack(side="left")
            self.save_btn.pack(side="left", padx=8)
        else:
            self.save_btn.pack(side="left")
            self.notice.grid_remove()
            crow.grid_remove()
        self.cancel_btn.pack(side="left", padx=8)
        self.top.bind("<Return>", self._enter)
        self.top.bind("<Escape>", lambda _e: self.close())
        (self.send_btn if self.sender is not None else self.save_btn).focus_set()

        box = ttk.LabelFrame(b, text="  " + t("What goes into the zip") + "  ", padding=(10, 6))
        box.grid(row=8, column=0, sticky="we")
        box.columnconfigure(0, weight=1)
        for r, g in enumerate(self.groups):
            v = tk.BooleanVar(value=True)
            self.vars[g.key] = v
            names = g.key
            cb = ttk.Checkbutton(box, text=f"{t(g.title)}  ({human(g.size)})", variable=v,
                                 command=self._total)
            cb.grid(row=r * 2, column=0, sticky="w")
            ttk.Label(box, text=(names if len(names) < 110 else names[:107] + "..."), style="Muted.TLabel").grid(
                row=r * 2 + 1, column=0, sticky="w", padx=(24, 0), pady=(0, 3))
        if not self.groups:
            ttk.Label(box, text=t("Nothing found yet: no game log, no build log.") if not self.error else
                      t("Could not look at the files: {error}", error=self.error)).grid(row=0, column=0, sticky="w")
        self.total_var = tk.StringVar()
        ttk.Label(b, textvariable=self.total_var, style="Muted.TLabel").grid(row=9, column=0, sticky="w", pady=(4, 0))
        ttk.Label(b, wraplength=self.wrap, justify="left", text=t("What happened? Leave out personal details.")).grid(row=10, column=0, sticky="w", pady=(8, 0))
        self._total()

    def _lead(self):
        return t(PRIVACY)

    def _enter(self, event):
        if isinstance(event.widget, (tk.Text, ttk.Entry)):
            return None                      # (a new line in the note)
        if isinstance(event.widget, ttk.Button):
            event.widget.invoke()
        elif self.sender is None:
            self.save()
        return "break"

    def enabled(self):
        return {k: bool(v.get()) for k, v in self.vars.items()}

    def _total(self):
        on = self.enabled()
        size = sum(g.size for g in self.groups if on.get(g.key))
        txt = t("About {size} before it is packed (a zip is smaller).", size=human(size))
        self.total_var.set(txt)

    def _busy(self, on):
        for w in (self.send_btn, self.save_btn):
            try:
                w.configure(state="disabled" if on or w is self.send_btn and not self.ready else "normal")
            except tk.TclError:
                pass

    # ---------------------------------------------------------------- send
    def _note(self):
        return self.note.get("1.0", "end").strip()[:NOTE_MAX]

    def send(self):
        if self.sender is None:
            return self.save()
        if not self.ready or self.send_btn.instate(["disabled"]):
            return
        self._busy(True)
        self.send_error = None
        self.status_var.set(t("Making the report and sending it..."))
        self.pending += 1
        threading.Thread(target=_send_work, args=(self.q, self.make_context, self.sender, self._note(),
                                                  self.contact.get().strip()[:CONTACT_MAX], self.enabled()),
                         daemon=True).start()
        self._start_poll()

    def _hide_send(self, why):
        """The server takes no reports: Save is the way (the window keeps its fields)."""
        self.sender = None
        self.ready = False
        self.send_btn.pack_forget()
        self.notice.grid_remove()
        self.contact_row.grid_remove()
        self.save_btn.configure(text=t("Save report"))
        self.save_btn.focus_set()
        self.lead.configure(text=why)

    # ---------------------------------------------------------------- save
    def save(self):
        if self.save_btn.instate(["disabled"]):
            return
        self._busy(True)
        self.status_var.set(t("Making the report..."))
        self.pending += 1
        threading.Thread(target=_work, args=(self.q, self.make_context, self.dest_dir, self._note(), self.enabled()),
                         daemon=True).start()
        self._start_poll()

    def _start_poll(self):
        if not getattr(self, "_polling", False):
            self._polling = True
            self.top.after(100, self._poll)

    def _poll(self):
        self._polling = False
        while True:
            try:
                kind, val = self.q.get_nowait()
            except queue.Empty:
                break
            if self._handle(kind, val):
                return
        try:
            if self.pending > 0:
                self._start_poll()
        except tk.TclError:
            pass                              # the window was closed meanwhile

    def _handle(self, kind, val):
        """One message from a worker; True: the window changed to its end page (no more polling)."""
        if kind != "progress":
            self.pending = max(0, self.pending - 1)
        try:
            if not self.top.winfo_exists():
                return True
        except tk.TclError:
            return True
        if kind == "probe":
            if val and self.sender is not None:
                self.ready = True
                if not self.pending:
                    self.send_btn.configure(state="normal")
            elif val is None:
                self._hide_send(t("The server could not be reached. Check the internet connection, or save the zip."))
            elif val == 0 and self.sent is None:
                self._hide_send(t("The server cannot take reports yet. Save the zip and send it yourself: to the "
                                  "person who gave you the game, or attach it to an issue."))
            return False
        if kind == "progress":
            done, total = val
            if total:
                self.status_var.set(t("Sending... {done} of {total}", done=human(done), total=human(total)))
            return False
        if kind == "send_err":
            self.send_error = val
            self.status_var.set(send_error_text(val))
            self._busy(False)
            self.save_btn.focus_set()
            self.log(f"report not sent: {getattr(val, 'code', '')} {val}")
            if getattr(val, "code", "") in ("unsupported", "reports_off"):
                self._hide_send(send_error_text(val))
            return False
        if kind == "sent":
            res, reply = val
            self.sent = reply
            self.log(f"report sent: #{reply.get('id')} ({human(res.zip_size)}), {len(res.members)} files")
            self._done_sent(res, reply)
            self.scroll.adopt()
            return True
        if kind == "err":
            self.error = val
            self.status_var.set(t("The report could not be made: {error}", error=val))
            self._busy(False)
            self.log(f"report failed: {val}")
            return False
        self.result = val
        self.log(f"report saved: {val.path} ({human(val.zip_size)}), {len(val.members)} files")
        self._done(val)
        self.scroll.adopt()
        self.open_folder()
        return True

    # ---------------------------------------------------------------- done
    def _clear(self):
        for w in self.body.winfo_children():
            w.destroy()
        self.top.unbind("<Return>")
        self.scroll.scroll_to(0)
        b = self.body
        b.columnconfigure(0, weight=1)
        return b

    def _member_lines(self, res):
        return [f"{name}   {human(size)}" for name, size in res.members]

    def _done_sent(self, res, reply):
        b = self._clear()
        ttk.Label(b, text=t("Sent, thanks (report #{id})", id=reply.get("id", "?")), style="H1.TLabel").grid(
            row=0, column=0, sticky="w")
        ttk.Label(b, wraplength=self.wrap, justify="left", text=(
            t("The developer has your report ({size}). If you asked for an answer, it comes to the contact you gave.",
              size=human(res.zip_size)))).grid(row=1, column=0, sticky="w", pady=(8, 8))
        box = tk.Text(b, height=12, width=54, wrap="word", font=("Consolas", 9))
        box.insert("1.0", "\n".join(self._member_lines(res)))
        box.configure(state="disabled")
        box.grid(row=2, column=0, sticky="nsew")
        b.rowconfigure(2, weight=1)
        self.close_btn = ttk.Button(b, text=t("Close"), command=self.close)
        self.close_btn.grid(row=3, column=0, sticky="w", pady=(8, 0))
        self.close_btn.focus_set()
        self.top.bind("<Return>", lambda _e: self.close())

    def _done(self, res):
        b = self._clear()
        ttk.Label(b, text=t("Report saved"), style="H1.TLabel").grid(row=0, column=0, sticky="w")
        e = ttk.Entry(b, width=54)
        e.insert(0, res.path)
        e.configure(state="readonly")
        e.grid(row=1, column=0, sticky="we", pady=(6, 2))
        ttk.Label(b, style="Muted.TLabel", text=t("{size}. Its folder is open.", size=human(res.zip_size))).grid(
            row=2, column=0, sticky="w")
        ttk.Label(b, wraplength=self.wrap, justify="left", text=(
            t("Send this zip to the person who gave you the game, or attach it to an issue at {url}.",
              url=self.issues_url) if self.issues_url
            else t("Send this zip to the person who gave you the game."))).grid(
            row=3, column=0, sticky="w", pady=(8, 8))
        box = tk.Text(b, height=14, width=54, wrap="word", font=("Consolas", 9))
        box.insert("1.0", "\n".join(self._member_lines(res)))
        box.configure(state="disabled")
        box.grid(row=4, column=0, sticky="nsew")
        b.rowconfigure(4, weight=1)
        row = ttk.Frame(b)
        row.grid(row=5, column=0, sticky="we", pady=(8, 0))
        ttk.Button(row, text=t("Open folder"), command=self.open_folder).pack(side="left")
        ttk.Button(row, text=t("Close"), command=self.close).pack(side="left", padx=8)

    def open_folder(self):
        if self.result and self.reveal:
            try:
                self.reveal(self.result.path)
                self.opened += 1
            except OSError as e:
                self.log(f"could not open the folder: {e}")

    def close(self):
        try:
            self.top.destroy()
        except tk.TclError:
            pass


def report_problem(app):
    dlg = getattr(app, "_report_dlg", None)
    if dlg is not None and dlg.top.winfo_exists():
        dlg.top.deiconify()
        dlg.top.lift()
        return dlg.top
    try:
        sender = Sender(app.settings)
    except (ValueError, OSError):
        sender = None
    folder = Path(core.LOG_DIR) / "reports"
    app._report_dlg = ReportDialog(app, lambda: core.ROOT, folder,
                                   reveal=lambda path: os.startfile(os.path.dirname(path)), sender=sender)
    return app._report_dlg.top
