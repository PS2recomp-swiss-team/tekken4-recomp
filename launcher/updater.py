"""Signed standalone releases. The swap worker also runs from a private recovery copy.

All network activity requires a player click. An interrupted swap leaves plan.json
in place. Both entry points then use the untouched recovery Python, even if the
installed interpreter is between renames. The exe and cmd are replaced atomically.
See LICENSES/t4-launcher.txt in the release for upstream sources and licence.
"""
import hashlib
import http.client
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IS_WIN = os.name == "nt"
OWNER, REPO_NAME = "TheWishin", "Tekken4Recomp"
REPO_ID = "1435747302"
API = f"https://api.github.com/repos/{OWNER}/{REPO_NAME}/releases"
RELEASE_PUBLIC_KEYS = ("19f5844ad99435605c4fc6585dbb87a5e620b672c81537830878ed3f2da4a79f",)
TIMEOUT = 15
MAX_SIG = 4096
MAX_SUMS = 64 * 1024
MAX_ZIP = 1_500_000_000
MAX_UNPACKED = 5_000_000_000
DOWNLOAD_RETRY_DELAYS = (2, 5)
WORK = ".t4-update"
EXE = "Tekken 4 Online.exe"
REQUIRED = (EXE, "Tekken4.cmd", "python/pythonw.exe", "launcher/t4_launcher.pyw",
            "launcher/updater.py", "launcher/release_sig.py", "online/t4lobby/__init__.py")
_PROTECTED = {"save", "game", "generated", "build", "out", "logs", "settings.json", "deps", WORK}
ASSET_HOSTS = ("objects.githubusercontent.com", "release-assets.githubusercontent.com")
RE_ASSET_PATH = re.compile(r"^/github-production-release-asset(?:-[0-9a-z]+)?/(\d+)/[^/]+$")

RE_BAD_CHARS = re.compile(r'[<>:"|?*\x00-\x1f\\]')
_WIN_DEVICES = frozenset(["CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"] + [f"COM{i}" for i in range(10)]
                         + [f"LPT{i}" for i in range(10)] + ["COM¹", "COM²", "COM³", "LPT¹", "LPT²", "LPT³"])


class UpdateError(Exception):
    """A plain sentence for the player; nothing was changed."""


class Cancelled(UpdateError):
    pass


RE_VERSION = re.compile(r"^[vV]?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z]+(?:\.[0-9A-Za-z]+)*))?(?:\+[0-9A-Za-z.-]+)?$")


def _natural(s):
    return tuple((0, int(p), "") if p.isdigit() else (1, 0, p.lower()) for p in re.findall(r"\d+|\D+", s))


def version_key(v):
    """Sort key of a version (SemVer order; 1.0.0-preview < 1.0.0-rc2 < 1.0.0-rc10 < 1.0.0), or None."""
    m = RE_VERSION.match(str(v or "").strip())
    if not m:
        return None
    core = tuple(int(x) for x in m.group(1, 2, 3))
    if m.group(4) is None:
        return core, (1,)                     # a release sorts after all its pre-releases
    ids = tuple((0, int(p), ()) if p.isdigit() else (1, 0, _natural(p)) for p in m.group(4).split("."))
    return core, (0, ids)


def is_newer(remote, local):
    """True when `remote` is a later version than `local`. A development checkout ("dev") or an
    unreadable version is never offered anything."""
    r, l_ = version_key(remote), version_key(local)
    return bool(r and l_ and r > l_)


def local_version(root=ROOT):
    try:
        with open(os.path.join(root, "release.json"), encoding="utf-8") as f:
            return str(json.load(f).get("version") or "dev")
    except (OSError, ValueError, AttributeError):
        return "dev"


def url_allowed(url, kind="download"):
    """kind 'api': GitHub's REST API for this repository. 'download': this repository's release
    files on github.com and GitHub's file storage for this repository's ID. 'page': this
    repository's pages on github.com (opened in the browser). https only, no user name, no port."""
    try:
        u = urllib.parse.urlsplit(str(url))
        port = u.port
    except ValueError:
        return False
    if u.scheme != "https" or u.username is not None or u.password is not None or port not in (None, 443):
        return False
    host = (u.hostname or "").lower().rstrip(".")
    path = urllib.parse.unquote(u.path)
    if "\\" in path or any(p in (".", "..") for p in path.split("/")):
        return False
    repo = f"/{OWNER}/{REPO_NAME}/".lower()
    if kind == "api":
        return host == "api.github.com" and path.lower().startswith("/repos" + repo)
    if kind == "page":
        return host == "github.com" and (path.lower() + "/").startswith(repo)
    if kind == "download":
        if host == "github.com":
            return path.lower().startswith(repo + "releases/download/")
        if host in ASSET_HOSTS:
            m = RE_ASSET_PATH.match(path)
            return bool(m and m.group(1) == REPO_ID)
    return False


def _host(url):
    try:
        return urllib.parse.urlsplit(url).hostname or url
    except ValueError:
        return url


class _CheckedRedirects(urllib.request.HTTPRedirectHandler):
    """Follow a redirect only to an allowed URL (https, this repository's files)."""
    max_redirections = 5

    def __init__(self, kind):
        super().__init__()
        self.kind = kind

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        newurl = urllib.parse.urljoin(req.full_url, newurl)
        if not url_allowed(newurl, self.kind):
            raise UpdateError(f"The download was sent to {_host(newurl)}, which is not GitHub's storage for "
                              "this project. Nothing was changed.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def user_agent():
    return f"Tekken4-Online-launcher/{local_version()}"


def open_url(url, headers=None, kind="download", timeout=TIMEOUT):
    """urlopen for allowed URLs only, redirects checked. Raises UpdateError, urllib errors, OSError."""
    if not url_allowed(url, kind):
        raise UpdateError(f"Refused to download from {_host(url)}: not this project's GitHub releases.")
    req = urllib.request.Request(url, headers={"User-Agent": user_agent(), **(headers or {})})
    r = urllib.request.build_opener(_CheckedRedirects(kind)).open(req, timeout=timeout)
    if not url_allowed(r.geturl(), kind):         # belt and braces: where the bytes really came from
        r.close()
        raise UpdateError(f"The download came from {_host(r.geturl())}. Nothing was changed.")
    return r


def is_transient_download_error(error):
    """Retry timeouts, resets, aborts and incomplete reads, including urllib's wrapper."""
    if isinstance(error, (urllib.error.HTTPError, UpdateError)):
        return False
    if isinstance(error, urllib.error.URLError):
        return is_transient_download_error(error.reason)
    return (isinstance(error, (TimeoutError, ConnectionResetError, ConnectionAbortedError,
                              http.client.IncompleteRead))
            or isinstance(error, OSError) and (
                getattr(error, "winerror", None) in (10060, 10054, 10053)
                or error.errno in (10060, 10054, 10053)))


def wait_download_retry(delay, cancel=None):
    """Replaceable retry wait, waking immediately when the player cancels."""
    if cancel is not None:
        if cancel.wait(delay):
            raise Cancelled("Cancelled.")
    else:
        time.sleep(delay)


def download(url, dest, opener=None, max_bytes=MAX_ZIP, expect_size=None, progress=None, cancel=None,
             retry=None):
    """Stream url to dest; return SHA-256, calling retry() before each transient retry wait."""
    opener = opener or open_url
    tmp = dest + ".part"
    reported = 0
    for attempt in range(len(DOWNLOAD_RETRY_DELAYS) + 1):
        h = hashlib.sha256()
        n = 0
        try:
            if cancel is not None and cancel.is_set():
                raise Cancelled("Cancelled.")
            with opener(url, {"Accept": "application/octet-stream"}, "download", timeout=60) as r, open(tmp, "wb") as f:
                total = expect_size or int(r.headers.get("Content-Length") or 0)
                if total > max_bytes:
                    raise UpdateError("The download is far bigger than a release should be. Nothing was changed.")
                while True:
                    if cancel is not None and cancel.is_set():
                        raise Cancelled("Cancelled.")
                    b = r.read(1 << 18)
                    if not b:
                        break
                    n += len(b)
                    if n > max_bytes:
                        raise UpdateError("The download is far bigger than a release should be. Nothing was changed.")
                    h.update(b)
                    f.write(b)
                    if progress:
                        # A restarted transfer must catch up before the bar moves again.
                        reported = max(reported, n)
                        progress(reported, total)
            if cancel is not None and cancel.is_set():
                raise Cancelled("Cancelled.")
            if total and n < total:
                # read(amt) can return clean EOF without raising IncompleteRead.
                raise http.client.IncompleteRead(b"", total - n)
            if total and n > total:
                raise UpdateError("The download is far bigger than a release should be. Nothing was changed.")
            os.replace(tmp, dest)
            return h.hexdigest()
        except BaseException as error:
            try:
                os.remove(tmp)
            except OSError:
                pass
            if cancel is not None and cancel.is_set():
                raise Cancelled("Cancelled.") from None
            if not is_transient_download_error(error):
                raise
            if attempt == len(DOWNLOAD_RETRY_DELAYS):
                raise UpdateError("Download interrupted.") from error
            if retry:
                retry()
            wait_download_retry(DOWNLOAD_RETRY_DELAYS[attempt], cancel)


def parse_sums(text, name):
    """SHA-256 for `name` from a SHA256SUMS text ('<hex>  <name>' or '<hex> *<name>'), or None."""
    for line in str(text).splitlines():
        m = re.match(r"^([0-9a-fA-F]{64})\s+\*?(.+?)\s*$", line)
        if m and m.group(2) == name:
            return m.group(1).lower()
    return None


def _member_problem(name, top):
    if not name or "\\" in name or name.startswith("/") or RE_BAD_CHARS.search(name.replace("/", "")):
        return "not a plain relative path"
    parts = name.rstrip("/").split("/")
    if any(p in ("", ".", "..") for p in parts):
        return "'.', '..' or an empty part"
    for p in parts:
        # Windows drops trailing dots and spaces ("native." is "native") and opens devices for these names
        if p != p.rstrip(". ") or p.split(".", 1)[0].rstrip(" ").upper() in _WIN_DEVICES:
            return "a name Windows does not keep as written"
    if parts[0] != top:
        return f"outside the folder {top}"
    if len(parts) > 1 and parts[1].lower() in _PROTECTED:
        return "named like the player's own files"
    return None


def unpack(zip_path, dest, version, progress=None, cancel=None):
    """Unpack the release zip into dest after checking every path; returns the single package root."""
    dest = os.path.abspath(dest)
    try:
        zf = zipfile.ZipFile(zip_path)
    except (OSError, zipfile.BadZipFile) as e:
        raise UpdateError(f"The download is not a readable zip ({e}). Nothing was changed.")
    with zf:
        infos = zf.infolist()
        top = infos[0].filename.split("/")[0] if infos else ""
        total = 0
        for i in infos:
            why = _member_problem(i.filename, top)
            if i.filename.lower().startswith(top.lower()+"/launcher/settings.json"):
                why = "launcher settings"
            if why is None and (i.external_attr >> 16) & 0o170000 == 0o120000:
                why = "a symbolic link"
            if why:
                raise UpdateError(f"The download contains an unexpected path ({i.filename!r}: {why}). "
                                  "Nothing was changed.")
            total += i.file_size
        if total > MAX_UNPACKED:
            raise UpdateError("The download unpacks to far more than a release should. Nothing was changed.")
        done = 0
        for i in infos:
            if cancel is not None and cancel.is_set():
                raise Cancelled("Cancelled.")
            target = os.path.abspath(os.path.join(dest, *i.filename.rstrip("/").split("/")))
            if not target.startswith(dest + os.sep):
                raise UpdateError(f"The download contains an unexpected path ({i.filename!r}). Nothing was changed.")
            if i.is_dir():
                os.makedirs(target, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(target), exist_ok=True)
            try:
                with zf.open(i) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
            except zipfile.BadZipFile as e:
                raise UpdateError(f"The download is damaged ({e}). Nothing was changed.")
            done += i.file_size
            if progress:
                progress(done, total)


    new = Path(dest) / top
    if not top or not complete(new, version):
        raise UpdateError("Incomplete or mismatched standalone release.")
    return new


def processes_under(dirs, exclude=()):
    """[(pid, exe path)] of the processes whose program lies in one of dirs (Windows; else [])."""
    if not IS_WIN:
        return []
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class PE(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("pid", wintypes.DWORD),
                    ("heap", ctypes.c_size_t), ("module", wintypes.DWORD), ("threads", wintypes.DWORD),
                    ("ppid", wintypes.DWORD), ("prio", ctypes.c_long), ("flags", wintypes.DWORD),
                    ("exe", ctypes.c_wchar * 260)]
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k32.Process32FirstW.argtypes = k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PE)]
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                               ctypes.POINTER(wintypes.DWORD)]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    prefixes = [os.path.normcase(os.path.abspath(d)).rstrip("\\/") + os.sep for d in dirs if d]
    snap = k32.CreateToolhelp32Snapshot(2, 0)              # TH32CS_SNAPPROCESS
    if not snap or snap == ctypes.c_void_p(-1).value:
        return []
    found = []
    try:
        pe = PE()
        pe.dwSize = ctypes.sizeof(PE)
        ok = k32.Process32FirstW(snap, ctypes.byref(pe))
        while ok:
            pid = pe.pid
            if pid and pid not in exclude:
                h = k32.OpenProcess(0x1000, False, pid)    # PROCESS_QUERY_LIMITED_INFORMATION
                if h:
                    buf = ctypes.create_unicode_buffer(32768)
                    n = wintypes.DWORD(32768)
                    if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
                        p = os.path.normcase(buf.value)
                        if any(p.startswith(x) for x in prefixes):
                            found.append((pid, buf.value))
                    k32.CloseHandle(h)
            ok = k32.Process32NextW(snap, ctypes.byref(pe))
    finally:
        k32.CloseHandle(snap)
    return found


def wait_for_exit(pid, timeout):
    """True once process pid has ended (or cannot be seen), False after timeout seconds."""
    if not pid:
        return True
    if IS_WIN:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        h = k32.OpenProcess(0x00100000, False, int(pid))        # SYNCHRONIZE
        if not h:
            return True
        try:
            return k32.WaitForSingleObject(h, int(timeout * 1000)) == 0
        finally:
            k32.CloseHandle(h)
    end = time.time() + timeout
    while time.time() < end:
        try:
            os.kill(int(pid), 0)
        except OSError:
            return True
        time.sleep(0.2)
    return False


def standalone(root=ROOT):
    try:
        info = json.loads((Path(root) / "release.json").read_text("utf-8"))
        return info.get("package") == "standalone" and version_key(info.get("version")) is not None
    except (OSError, ValueError, AttributeError):
        return False


def enabled(root=ROOT):
    return (os.environ.get("RECOMPLAUNCHER") != "1"
            and not (Path(root) / "openrecomp-release.json").exists() and standalone(root))


def complete(root, version):
    return (standalone(root) and local_version(root) == version
            and all((root / name).is_file() for name in REQUIRED))


def asset_name(version):
    return f"Tekken4-Online-v{version}-Windows-x64.zip"


def parse_release(data):
    """A finished release or None. A pre-release is still being tested: it is offered once it is promoted.
    Only the tag determines the version."""
    tag = str(data.get("tag_name", ""))
    version = tag[1:] if tag.startswith("v") else tag
    if data.get("draft") or data.get("prerelease") or not version_key(version) or version[:1].lower() == "v":
        return None
    assets = {a.get("name"): a for a in data.get("assets", [])}
    if asset_name(version) not in assets:
        return None
    return dict(version=version, assets=assets)


def check_latest(root=ROOT, opener=None):
    if not enabled(root):
        return None
    with (opener or open_url)(API, kind="api") as response:
        data = json.loads(response.read(8 << 20))
    current = local_version(root)
    releases = [r for r in map(parse_release, data) if r and is_newer(r["version"], current)]
    return max(releases, key=lambda r: version_key(r["version"]), default=None)


def prepare_update(release, root=ROOT, opener=None, progress=None, cancel=None):
    """Download and verify before writing any file outside WORK."""
    import release_sig
    root = Path(root)
    work = root / WORK
    version = release["version"]
    if not enabled(root) or not is_newer(version, local_version(root)) or not re.fullmatch(
            r"[0-9][0-9A-Za-z.+-]*", version):
        raise UpdateError("Update disabled or version not newer.")
    if (work / "plan.json").exists():
        raise UpdateError("Another update is in progress.")
    if work.exists():
        if not (work / "owned").is_file():
            raise UpdateError("Update folder busy.")
        shutil.rmtree(work)
    work.mkdir()
    (work / "owned").touch()

    def fetch(name, limit, report=None):
        asset = release["assets"].get(name, {})
        url = asset.get("browser_download_url", "")
        if not url_allowed(url):
            raise UpdateError("Missing or untrusted release asset.")
        digest = download(url, str(work / name), opener, limit, asset.get("size"), report, cancel)
        if asset.get("digest") and asset["digest"] != "sha256:" + digest:
            raise UpdateError("Release digest mismatch.")
        return digest

    fetch("SHA256SUMS", MAX_SUMS)
    fetch("SHA256SUMS.sig", MAX_SIG)
    sums = (work / "SHA256SUMS").read_bytes()
    try:
        release_sig.check_sig_file((work / "SHA256SUMS.sig").read_bytes(), version, sums, RELEASE_PUBLIC_KEYS)
    except ValueError as exc:
        raise UpdateError("Release signature failed.") from exc
    name = asset_name(version)
    expected = parse_sums(sums.decode("utf-8"), name)
    if not expected or fetch(name, MAX_ZIP, progress) != expected:
        raise UpdateError("Release checksum failed.")
    staged = unpack(work / name, work / "extract", version, cancel=cancel)
    (work / name).unlink()
    staged.rename(work / "new")
    shutil.copytree(root / "python", work / "python", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copyfile(root / "launcher/updater.py", work / "updater.py")
    return version


def begin(root, version):
    """Publish an immutable journal before the first rename. Keep launcher settings in place."""
    work = root / WORK
    new = work / "new"
    if not enabled(root) or not is_newer(version, local_version(root)) or not complete(new, version):
        raise UpdateError("Invalid staged version.")
    old = work / "old"
    (old / "launcher").mkdir(parents=True)
    names = [p.name for p in new.iterdir() if p.name != "launcher"]
    names += ["launcher/" + p.name for p in (new / "launcher").iterdir()]
    entries = []
    for name in sorted(names):
        dst = root / name
        if name.lower() in _PROTECTED or name.lower().startswith("launcher/settings.json"):
            raise UpdateError("Player files cannot be replaced.")
        if dst.is_symlink() or (dst.exists() and dst.is_dir() != (new / name).is_dir()):
            raise UpdateError("Unexpected program path.")
        if dst.is_file():
            # Neither a running stub nor a second start may find a missing exe or cmd.
            shutil.copy2(dst, old / name)
        entries.append([name, dst.exists()])
    tmp = work / "journal.tmp"
    with open(tmp, "w", encoding="utf-8") as stream:
        json.dump(entries, stream)
        stream.flush()
        os.fsync(stream.fileno())       # on the disk before the first move: a power cut must not leave it empty
    tmp.replace(work / "plan.json")
    return entries


def swap(root, version):
    work = root / WORK
    for name, existed in begin(root, version):
        if existed and (root / name).is_dir():
            os.replace(root / name, work / "old" / name)
        os.replace(work / "new" / name, root / name)
    if not complete(root, version):
        raise UpdateError("Incomplete new installation.")


def recover(root):
    """Idempotent, including an interruption during rollback itself. True when the previous version was put back."""
    work = root / WORK
    plan = work / "plan.json"
    if not plan.exists():
        return False
    undo = not (work / "started").exists()
    if undo:
        for name, existed in reversed(json.loads(plan.read_text("utf-8"))):
            if _member_problem("top/" + name, "top") or name.lower().startswith("launcher/settings.json"):
                raise UpdateError("Invalid journal entry.")
            dst, new, old = root / name, work / "new" / name, work / "old" / name
            if (old.is_dir() or not existed) and dst.exists():
                os.replace(dst, new)
            if old.exists():
                os.replace(old, dst)
    plan.unlink()
    return undo


def _key(root):
    return "Tekken4Online-" + hashlib.sha256(os.path.normcase(str(root.resolve())).encode()).hexdigest()


def _claim(key):
    """One instance per install and desktop session. Lifetime is this process."""
    if not IS_WIN:
        return True
    import ctypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype = ctypes.c_void_p
    handle = k.CreateMutexW(None, False, "Local\\" + key)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    if ctypes.get_last_error() == 183:
        k.CloseHandle(ctypes.c_void_p(handle))
        return False
    return True


def _raise_window(key):
    import ctypes
    user = ctypes.windll.user32
    found = False

    @ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_ssize_t)
    def visit(hwnd, _):
        nonlocal found
        handle = ctypes.c_void_p(hwnd)
        if user.GetPropW(handle, key):
            if user.IsIconic(handle):
                user.ShowWindowAsync(handle, 9)  # SW_RESTORE
            user.SetForegroundWindow(handle)
            found = True
            return 0
        return 1

    for _ in range(50):
        user.EnumWindows(visit, 0)
        if found:
            break
        time.sleep(.1)
    return found


def startup(root=ROOT):
    if not IS_WIN or "--screenshot" in sys.argv or "--selftest" in sys.argv:
        return True
    if not _claim(_key(root)):
        _raise_window(_key(root))
        return False
    return True


def register_window(app, root=ROOT):
    if not IS_WIN or "--screenshot" in sys.argv or "--selftest" in sys.argv:
        return
    import ctypes
    user = ctypes.windll.user32
    user.GetParent.restype = ctypes.c_void_p
    app.update_idletasks()
    hwnd = user.GetParent(ctypes.c_void_p(app.winfo_id())) or app.winfo_id()
    user.SetPropW(ctypes.c_void_p(hwnd), _key(root), 1)
    if os.environ.pop("T4_UPDATE_CONFIRM", "") == "1" and (root / WORK / "plan.json").is_file():
        app.after_idle(lambda: (root / WORK / "started").touch())


def start_swap(version, root=ROOT):
    if not enabled(root) or not is_newer(version, local_version(root)):
        raise UpdateError("Update disabled.")
    work = root / WORK
    subprocess.Popen([work / "python/pythonw.exe", "-I", "-B", work / "updater.py", "--apply",
                      version, str(os.getpid())], cwd=root, close_fds=True)


def _launch(root, confirm=False):
    env = os.environ.copy()
    if confirm:
        env["T4_UPDATE_CONFIRM"] = "1"
    return subprocess.Popen([root / "python/pythonw.exe", "-I", root / "launcher/t4_launcher.pyw"],
                            cwd=root, env=env, close_fds=True)


UNPACK_AGAIN = ("The last update was interrupted and cannot be undone automatically.\n\nUnpack the newest Tekken 4 "
                "Online zip into a new folder and use that one. To keep your saves and settings, copy save, "
                "game\\disc\\mc0, game\\disc\\mc1 and launcher\\settings.json from this folder into it. Then build "
                "the game again.")
FOLDER_IN_USE = ("The last update was interrupted. The previous version cannot be put back yet because another program "
                 "is using this folder.\n\nClose programs that use it, such as File Explorer or a virus scan, then "
                 "start Tekken 4 Online again.")
NOT_INSTALLED = ("The update was not installed, because a program from this folder is still running.\n\nClose the "
                 "game and every other window of Tekken 4 Online, then press Check for updates again.")


def _message(text):
    """The worker has no window: without this a failure would look as if nothing had happened."""
    if IS_WIN:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "Tekken 4 Online", 0x30)


def finish_recovery(root):
    """Undo an interrupted update and start the launcher, or say what the player can do."""
    work = root / WORK
    try:
        try:
            undone = recover(root)
        except (ValueError, TypeError, UpdateError):        # a damaged journal
            if not complete(root, local_version(root)):
                return _message(UNPACK_AGAIN)
            os.replace(work / "plan.json", work / "plan.bad")
            undone = False
        if undone:
            (work / "rolled-back").touch()
    except OSError:
        return _message(FOLDER_IN_USE)
    try:
        _launch(root)
    except OSError:
        _message(UNPACK_AGAIN)


def _folder_free(root, seconds=10):
    """Nothing else runs from this folder. A program that is just closing gets a moment to end."""
    end = time.monotonic() + seconds
    while processes_under([root], exclude=(os.getpid(),)):
        if time.monotonic() > end:
            return False
        time.sleep(.2)
    return True


def _worker():
    # This copy lives at <root>/.t4-update/updater.py. No imports from the moving install.
    root = ROOT
    work = root / WORK
    if not _claim(_key(root) + "-worker"):
        return
    applying = sys.argv[1] == "--apply"
    if not applying and (sys.argv[1] != "--recover" or not (work / "plan.json").exists()):
        return
    if applying and not wait_for_exit(int(sys.argv[3]), 60) or not _folder_free(root):
        # A window of this folder comes to the front. Without one the player would see nothing at all.
        if not _raise_window(_key(root)):
            _message(NOT_INSTALLED if applying else FOLDER_IN_USE)
            if applying:                                    # nothing was moved yet
                _launch(root)
        return
    if applying:
        try:
            swap(root, sys.argv[2])
            process = _launch(root, True)
            deadline = time.monotonic() + 120
            while process.poll() is None and not (work / "started").exists():
                if time.monotonic() > deadline:
                    return  # Never roll back under a live process. Retry at the next start.
                time.sleep(.2)
            if (work / "started").exists():
                recover(root)
                return
        except (OSError, ValueError, UpdateError):
            pass
    finish_recovery(root)



def attach(app, parent, t, busy=lambda: False):
    """The settings panel owns this widget. All UI and launch decisions stay on Tk's thread."""
    from tkinter import messagebox, ttk
    frame = ttk.Frame(parent)
    if not enabled():
        if os.environ.get("RECOMPLAUNCHER") == "1":
            text = t("RecompLauncher handles updates.")
        elif (ROOT / "release.json").exists():
            text = t("OpenRecomp-FGC handles updates.")
        else:
            text = t("Updates require a standalone release.")
        ttk.Label(frame, text=text, wraplength=400).pack(anchor="w")
        return frame

    def status(text):
        app.set_status(text)
    events = queue.Queue()
    cancel = threading.Event()
    title = t("Check for updates")

    def run(action):
        cancel.clear()
        button.configure(state="disabled")
        status(t("Checking…") if action is None else t("Downloading and checking…"))
        if action:
            stop.pack(side="left", padx=4)
        def job():
            try:
                if action is None:
                    events.put(("offer", check_latest()))
                else:
                    def progress(n, total):
                        if total:
                            events.put(("progress", n * 100 // total))
                    events.put(("ready", prepare_update(action, progress=progress, cancel=cancel)))
            except Cancelled:
                events.put(("cancel", None))
            except Exception:
                events.put(("error", None))
        threading.Thread(target=job, daemon=True).start()
        frame.after(100, poll)

    def poll():
        while True:
            try:
                kind, value = events.get_nowait()
            except queue.Empty:
                frame.after(100, poll)
                return
            if kind != "progress":
                break
            status(t("Downloading and checking…") + f" {value}%")
        stop.pack_forget()
        button.configure(state="normal")
        status("")
        if cancel.is_set():
            return
        if kind == "error":
            status(t("Update failed. Check your connection and folder permissions."))
        elif not value:
            status(t("No update available."))
        elif busy():
            status(t("Finish playing, searching or building first."))
        elif kind == "offer":
            if messagebox.askyesno(title, t("Install {version} and restart?", version=value["version"]), parent=app):
                run(value)
        elif kind == "ready":
            if not app.confirm_controls() or busy():
                return
            try:
                start_swap(value)
            except (OSError, UpdateError):
                status(t("Update failed. Check your connection and folder permissions."))
                return
            app.destroy()

    button = ttk.Button(frame, text=title, command=lambda: run(None))
    stop = ttk.Button(frame, text=t("Cancel"), command=cancel.set)
    button.pack(side="left")
    if (ROOT / WORK / "rolled-back").exists():
        # attach() runs before the shell creates its footer.
        def restored():
            status(t("Previous version restored."))
            try:
                (ROOT / WORK / "rolled-back").unlink()
            except OSError:
                pass
        app.after_idle(restored)
    return frame


if __name__ == "__main__":
    _worker()

