"""Offline drill. Run python -B tools/test_recomplauncher.py -v.

For the release gate set T4_RECL_SCHEMA to the local recomplauncher.schema.json
and T4_RECL_ZIP to the standalone archive. By default use a sibling docs
checkout and a tiny zip of the player scripts with the host interpreter.
No real disc, account, game, compiler, or downloads.
"""
import ctypes
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from iso_extract import Iso
from test_launcher_iso import make_iso


ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT.parent / "recomplauncher_docs/recomplauncher.schema.json"
MANIFEST = "recomplauncher.json"
RUNTIME = "deps/ps2recomp/out/runtime/ps2xRuntime"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def validate(value, schema, root, path="$"):
    """Check the schema keywords used by this manifest, offline."""
    def require(ok, rule):
        if not ok:
            raise AssertionError(f"{path}: {rule}")

    def matches(rule):
        try:
            validate(value, rule, root, path)
            return True
        except AssertionError:
            return False

    if "$ref" in schema:
        ref = schema["$ref"]
        require(ref.startswith("#/definitions/"), ref)
        validate(value, root["definitions"][ref.split("/")[-1]], root, path)
    if "type" in schema:
        kind = {"boolean": bool, "integer": int, "string": str, "object": dict, "array": list}[schema["type"]]
        require(type(value) is kind, schema["type"])
    if "enum" in schema:
        require(value in schema["enum"], schema["enum"])
    if "const" in schema:
        require(type(value) is type(schema["const"]) and value == schema["const"], schema["const"])
    for rule in schema.get("allOf", []):
        validate(value, rule, root, path)
    if "anyOf" in schema:
        require(any(map(matches, schema["anyOf"])), "anyOf")
    if "not" in schema:
        require(not matches(schema["not"]), "not")
    if "if" in schema and matches(schema["if"]):
        validate(value, schema["then"], root, path)
    if isinstance(value, dict):
        missing = set(schema.get("required", [])) - value.keys()
        require(not missing, f"missing {missing}")
        for key, item in value.items():
            validate(key, schema.get("propertyNames", {}), root, f"{path}.{key}")
            rule = schema.get("properties", {}).get(key, schema.get("additionalProperties", {}))
            require(rule is not False, f"unexpected {key}")
            if rule is not True:
                validate(item, rule, root, f"{path}.{key}")
    elif isinstance(value, list):
        require(schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", sys.maxsize), "length")
        for index, item in enumerate(value):
            require(not schema.get("uniqueItems") or item not in value[:index], "duplicate")
            validate(item, schema.get("items", {}), root, f"{path}[{index}]")
    elif isinstance(value, str):
        require(len(value) >= schema.get("minLength", 0), "minLength")
        require(re.search(schema.get("pattern", ""), value), "pattern")


def small_zip(path):
    with zipfile.ZipFile(path, "w") as archive:
        prefix = "Tekken4-Online-v1/"
        for name in (MANIFEST, "launcher/t4_launcher.pyw", "launcher/t4core.py", "launcher/t4_report.py",
                     "launcher/t4_cli.py", "tools/iso_extract.py", "tools/player_common.py", "tools/build_game.py"):
            archive.write(ROOT / name, prefix + name)
        archive.writestr(prefix + "release.json", '{"package":"standalone","version":"1"}')
        archive.writestr(prefix + "bin/runtime/support.dll", "support")
        for name in ("toolchain/toolchain.json", "bin/runtime/ps2EntryRunner.exe", "bin/tools/ps2_recomp.exe"):
            archive.writestr(prefix + name, "{}")
    return path


# Keep build_game's parser, loop, state writer, logging and process tree.
# Substitute only the work of individual steps in the disposable install.
BUILD = """
def step(self):
    return "stand-in"

def extract(self):
    partial = self.disc / "TEKKEN/DATA.BIN.part"
    partial.parent.mkdir(exist_ok=True, parents=True)
    if (self.root / "cancel").exists():
        partial.write_text("incomplete")
        time.sleep(60)
    if partial.exists():
        raise ValueError("partial extraction survived cancellation")
    for file in (*GAME_FILES, "SYSTEM.CNF"):
        path = self.disc / file
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text("fixture")
    return "extracted"

def runtime(self):
    self.runner.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(self.root / "bin/runtime/ps2EntryRunner.exe", self.runner)
    self.runner.with_name("ps2_game.dll").write_text("fixture")
    self.runner.with_name("t4net_build.txt").write_text("fixture")
    self.runner.with_name("t4net_build.json").write_text('{"build_id":"fixture"}')
    for dll in (self.root / "bin/runtime").glob("*.dll"):
        shutil.copyfile(dll, self.runner.parent / dll.name)
    self.record("runtime", exe=str(self.runner), fingerprint="fixture")
    return "built"

Build.prereq = Build.verify = Build.fork = Build.tools = Build.recompile = Build.stage = step
Build.extract, Build.runtime = extract, runtime
"""


# Keep GameRun and its child process. Substitute only the native binary.
# Exercise the real Tk window's ISO field and Play and Stop handlers off screen.
OBSERVE = """
from pathlib import Path
def _offline(event, arguments):
    if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto"):
        raise OSError("network disabled for this test")
sys.addaudithook(_offline)
# asyncio on Windows subclasses Popen when the lobby modules load.
class _ProbeProcess(subprocess.Popen):
    def __init__(self, command, *a, **kw):
        if Path(command[0]).name == "ps2EntryRunner.exe":
            command = [player_python(), "-I", str(Path(ROOT) / "probe.py"), *command[1:]]
        super().__init__(command, *a, **kw)
subprocess.Popen = _ProbeProcess
if "tkinter" in sys.modules:
    import tkinter as tk
    local_ipv4_addresses = lambda: []
    kill_tree = lambda proc: proc.kill()  # the probe has no children
    _init = tk.Tk.__init__
    def _hidden(self, *a, **kw):
        _init(self, *a, **kw)
        self.withdraw()
    tk.Tk.__init__ = _hidden
    def _start(app):
        import updater
        assert not updater.enabled()
        app.settings["controls_hint_shown"] = True
        Path(ROOT, "selected.txt").write_text(app.var_iso.get(), encoding="utf-8")
        app.on_play()
        def _stop():
            if not Path(SAVE_DIR, "probe.json").is_file():
                app.after(50, _stop)
                return
            app.on_stop()
            app.game.proc.wait(timeout=10)
            app.destroy()
        app.after(50, _stop)
        tk.Misc.mainloop(app)
    tk.Tk.mainloop = _start
"""


GAME = """
import json, os, sys, time
from pathlib import Path
assert Path(sys.argv[1]).is_file()
env = {k:v for k,v in os.environ.items() if k.startswith("TEKKEN4_")}
for key in ("APPDATA", "LOCALAPPDATA", "OPENRECOMP_HOME", "TEMP", "USERPROFILE"):
    path = Path(os.environ[key])
    path.mkdir(exist_ok=True, parents=True)
    (path / "probe").touch()
print("mock runtime", flush=True)
Path("probe.tmp").write_text(json.dumps(env))
os.replace("probe.tmp", "probe.json")
if "HOLD_GAME" in os.environ:
    time.sleep(60)
sys.exit(37)
"""


class RecompLauncherTests(unittest.TestCase):
    def test_a_new_packager_keeps_the_built_game(self):
        sys.path.insert(0, str(ROOT / "launcher"))
        import t4_cli
        with tempfile.TemporaryDirectory() as temp, unittest.mock.patch.object(t4_cli, "ROOT", Path(temp)):
            tools = Path(temp, "tools")
            tools.mkdir()
            iso = Path(temp, "a.iso")
            iso.write_bytes(b"x")
            (tools / "package_release.py").write_bytes(b"0.1.7")
            (tools / "build_game.py").write_bytes(b"1")
            before = t4_cli.build_inputs(iso)
            (tools / "package_release.py").write_bytes(b"0.1.8")
            self.assertEqual(before, t4_cli.build_inputs(iso))
            (tools / "build_game.py").write_bytes(b"2")
            self.assertNotEqual(before, t4_cli.build_inputs(iso))

    def test_schema(self):
        if "T4_RECL_SCHEMA" not in os.environ and not SCHEMA.is_file():
            self.skipTest("Set T4_RECL_SCHEMA for the offline schema check")
        schema = read(Path(os.environ.get("T4_RECL_SCHEMA", SCHEMA)))
        manifest = read(ROOT / MANIFEST)
        validate(manifest, schema, schema)
        for invalid in (dict(manifest, format=2), dict(manifest, unknown=True),
                        dict(manifest, inputs=[{"id": "game", "label": "Missing formats"}])):
            with self.assertRaises(AssertionError):
                validate(invalid, schema, schema)

    def test_managed_exports_and_run_lock(self):
        # Import in a child so managed-mode initialization cannot change the test runner's profile.
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            install = base / "install"
            launcher = install / "launcher"
            launcher.mkdir(parents=True)
            for name in ("t4core.py", "t4_report.py", "t4_cli.py"):
                shutil.copy2(ROOT / "launcher" / name, launcher / name)
            data = base / "data"
            env = dict(os.environ, RECOMPLAUNCHER="1", RECOMPLAUNCHER_DATA=str(data))
            check = """
import os, sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd() / 'launcher'))
import t4core, t4_report, t4_cli
outside = Path.cwd().parent / 'outside.zip'
try:
    t4_report.create_report(outside)
except ValueError:
    pass
else:
    raise AssertionError('report escaped managed folders')
assert not outside.exists()
for folder in (Path.cwd(), Path(os.environ['RECOMPLAUNCHER_DATA'])):
    t4_report.create_report(folder / 'report.zip')
    assert (folder / 'report.zip').is_file()
t4_cli.RUNTIME.mkdir(parents=True)
(t4_cli.RUNTIME / 'ps2_game.dll').touch()
t4core.play_problems = lambda settings: []
t4core.run_lock_holder = lambda: 'another game'
assert t4_cli.play(Path('disc.iso'), {}) == 24
"""
            subprocess.run([sys.executable, "-I", "-B", "-c", check], cwd=install, env=env, check=True,
                           capture_output=True, timeout=45)

    def test_contract(self):
        manifest = read(ROOT / MANIFEST)
        disc, = manifest["inputs"]
        self.assertEqual(disc["id"], "game")
        self.assertFalse(disc.get("optional"))
        self.assertEqual(disc["formats"], [{"type": "file", "extensions": ["iso"]}])
        self.assertEqual(disc["check"]["iso9660"], "SLUS_203.28")
        self.assertNotIn("dumps", disc)  # no verified whole-disc CRC32
        self.assertFalse(manifest["prepare"].get("keeps_copy"))
        self.assertEqual(manifest["start"]["opens"], "launcher")
        self.assertEqual(manifest["start"]["program"], ["python/pythonw.exe"])
        self.assertEqual(manifest["prepare"]["program"], ["python/python.exe"])
        for stage in ("prepare", "start"):
            self.assertEqual(manifest[stage]["args"][0], "-I")
        for code in ("2", "20", "21", "22", "23"):
            self.assertEqual(len(manifest["exit_codes"][code].splitlines()), 1)
        self.assertIn("windows", manifest["system"])
        self.assertEqual(set(manifest["saves"]), {
            "{install}/save", "{install}/launcher/settings.json",
            "{install}/game/disc/mc0", "{install}/game/disc/mc1",
        })
        folders = manifest["folders"]
        self.assertEqual(folders["logs"], [{"path": "{install}/logs"}])
        # "Open offline saves": memory card 1 once the game has saved, before that the folder it will appear in
        card = "{install}/game/disc/mc0"
        self.assertEqual(folders["saves"], [{"path": card, "if": card}, {"path": "{install}/game/disc"}])
        self.assertEqual(folders["controls"], [{"path": "{install}/save"}])      # controls.ini, online logs
        self.assertEqual([(a["label"], a["open"]) for a in manifest["actions"]], [
            ("Open logs", "logs"), ("Open offline saves", "saves"), ("Open controls and online logs", "controls")])

    def expand(self, value):
        return value.replace("{install}", str(self.root)).replace("{input:game}", str(self.iso)).replace(
            "{data}", str(self.data))

    def launch(self, stage, *extra, code=0, cancel=False):
        spec = self.manifest["prepare" if stage == "play" else stage]
        exe = self.root / spec["program"][0]
        args = [self.expand(a) for a in spec["args"]]
        if stage == "play":
            args = ["-I", str(self.root / "launcher/t4_cli.py"), "play", "--iso=" + str(self.iso), *extra]
        env = dict(self.env, **{k: self.expand(v) for k, v in spec.get("env", {}).items()})
        if stage == "start":
            env["HOLD_GAME"] = "1"
            env["TEMP"] = env["TMP"] = str(self.profile / "Temp")
        if not self.packaged:
            exe.parent.mkdir(exist_ok=True)
        command = [exe if self.packaged else sys.executable, *args]
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        with subprocess.Popen(command, cwd=exe.parent, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              start_new_session=os.name != "nt", creationflags=flags) as p:
            job = None
            try:
                if cancel:
                    if os.name == "nt":
                        # Like RecompLauncher, terminate a job containing the CLI
                        # and its builder, even when taskkill is unavailable.
                        api = ctypes.WinDLL("kernel32", use_last_error=True)
                        api.CreateJobObjectW.restype = ctypes.c_void_p
                        job = ctypes.c_void_p(api.CreateJobObjectW(None, None))
                        if not api.AssignProcessToJobObject(job, ctypes.c_void_p(int(p._handle))):
                            p.kill()
                            raise ctypes.WinError(ctypes.get_last_error())
                    limit = time.monotonic() + 30
                    while not self.partial.exists() and p.poll() is None and time.monotonic() < limit:
                        time.sleep(.05)
                    if p.poll() is not None:
                        self.fail(p.communicate()[0].decode("utf-8"))
                    self.assertTrue(self.partial.exists(), "prepare never reached extraction")
                else:
                    output = p.communicate(timeout=45)[0].decode("utf-8", "replace" if stage == "start" else "strict")
                    self.assertEqual(p.returncode, code, output)
                    return output
            finally:
                if job:
                    if p.poll() is None:
                        api.TerminateJobObject(job, 1)
                    api.CloseHandle(job)
                if p.poll() is None:
                    if os.name == "nt":
                        p.kill()
                    else:
                        os.killpg(p.pid, signal.SIGKILL)
                    p.communicate(timeout=10)

    def install(self, archive):
        with zipfile.ZipFile(archive) as package:
            prefix, = {name.split("/")[0] for name in package.namelist()}
            package.extractall(self.base)
        self.root = self.base / prefix
        (self.root / "bin/runtime/ps2EntryRunner.exe").write_text(
            "TEKKEN4_FULLSCREEN TEKKEN4_WIDESCREEN TEKKEN4_AA TEKKEN4_PROGRESSIVE")
        self.manifest = read(self.root / MANIFEST)
        self.assertEqual(self.manifest, read(ROOT / MANIFEST))
        script = self.root / "tools/build_game.py"
        source, entry = script.read_text(encoding="utf-8").rsplit('if __name__ == "__main__":', 1)
        script.write_text(source + BUILD + '\nif __name__ == "__main__":' + entry, encoding="utf-8")
        with (self.root / "launcher/t4core.py").open("a", encoding="utf-8") as stream:
            stream.write(OBSERVE)
        (self.root / "probe.py").write_text(GAME, encoding="utf-8")

    def test_install_cancel_prepare_start_backup_update(self):
        with tempfile.TemporaryDirectory(prefix="T4 ä 日本 ") as temp:
            self.base = Path(temp).resolve()
            self.packaged = "T4_RECL_ZIP" in os.environ
            archive = Path(os.environ["T4_RECL_ZIP"]) if self.packaged else small_zip(self.base / "small.zip")
            self.install(archive)
            # Simulate a previous release with identical build inputs.
            version = self.root / "release.json"
            version.write_text(json.dumps(dict(read(version), version="0.0.0-old")), encoding="utf-8")
            self.data = self.base / "data"
            self.data.mkdir()
            self.profile = self.base / "profile"
            for child in ("AppData", "Local", "OpenRecomp", "Documents", "Temp"):
                (self.profile / child).mkdir(parents=True)
            self.env = {k: v for k, v in os.environ.items() if not k.startswith(("TEKKEN4_", "PS2X_", "T4_"))}
            tmp = self.root / "temp"
            tmp.mkdir()
            self.env.update(RECOMPLAUNCHER="1", RECOMPLAUNCHER_DATA=str(self.data),
                            TEKKEN4_LOBBY_SERVER="127.0.0.1:9",
                            TEKKEN4_HUD_BADGE_SHEET=str(self.profile / "sheet"),
                            USERPROFILE=str(self.profile), HOME=str(self.profile), APPDATA=str(self.profile / "AppData"),
                            LOCALAPPDATA=str(self.profile / "Local"), OPENRECOMP_HOME=str(self.profile / "OpenRecomp"),
                            TEMP=str(tmp), TMP=str(tmp), PATH=str(Path(os.environ.get("SystemRoot", "/")) / "System32"))
            before = set(self.profile.rglob("*"))
            exe = self.root / "python/python.exe" if self.packaged else sys.executable
            version_line = subprocess.check_output(
                [exe, "-I", "-B", self.root / "launcher/t4_cli.py", "--version"],
                cwd=self.root, env=self.env, text=True, timeout=20)
            self.assertEqual(version_line.strip(), "0.0.0-old")
            self.iso = self.base / "Meine Disc 日本.iso"
            self.prepare()
            self.start()
            self.update(archive)
            self.assertEqual(before, set(self.profile.rglob("*")))

    def prepare(self):
        serial = self.manifest["inputs"][0]["check"]["iso9660"]
        for boot in ("SCES_508.78", "SLPS_251.00", "SLUS_212.34", serial):
            make_iso(self.iso, boot=boot)
            image = Iso(self.iso)
            try:
                self.assertEqual(bool(image.find(serial)), boot == serial)
            finally:
                image.f.close()
            if boot != serial:
                self.assertRegex(self.launch("prepare", code=20), r"(?m)^wrong-input game .+SLUS-20328")
        self.assertNotIn("Traceback", self.launch("play", code=22))
        self.partial = self.root / "game/disc/TEKKEN/DATA.BIN.part"
        cancel = self.root / "cancel"
        cancel.touch()
        self.launch("prepare", cancel=True)
        cancel.unlink()
        output = self.launch("prepare")
        self.assertFalse(self.partial.exists())
        progress = [float(x) for x in re.findall(r"(?m)^progress ([0-9.]+) .+", output)]
        self.assertGreaterEqual(len(set(progress)), 8, output)
        self.assertEqual(progress, sorted(progress))
        self.assertTrue(0 <= progress[0] < progress[-1] == 1)
        for path in self.manifest["prepare"]["done"]:
            self.assertTrue(Path(self.expand(path)).is_file(), path)
        self.log = self.root / "logs/build_game.log"
        self.build = self.log.read_bytes()
        self.assertEqual(self.launch("prepare").strip(), "progress 1 Already built")
        self.assertEqual(self.build, self.log.read_bytes())

    def start(self):
        config, = self.manifest["config"]
        self.assertEqual(config["game_path"], "iso")
        self.assertEqual(config["format"], "json")
        settings = Path(self.expand(config["file"][0]["path"]))
        selected = {"resolution": "1440p", "fullscreen": "true", "sound": "false", "widescreen": "true"}
        defaults = {"resolution": "auto", "fullscreen": "false", "sound": "true", "widescreen": "false"}
        values = read(settings)
        self.assertEqual(values["iso"], str(self.iso))
        values[config["game_path"]] = str(self.iso)
        for row in self.manifest["settings"]:
            key = row["id"]
            self.assertEqual(row.get("in", "main"), config.get("id", "main"))
            self.assertEqual(row["defaults"], {key: defaults[key]})
            self.assertIn({key: selected[key]}, [c["set"] for c in row["choices"]])
            values[key] = selected.pop(key)
        self.assertFalse(selected)
        settings.write_text(json.dumps(values), encoding="utf-8")
        probe = self.root / "save/probe.json"
        if self.packaged:
            self.launch("start")
            self.assertEqual(Path((self.root / "selected.txt").read_text(encoding="utf-8")), self.iso)
        else:
            self.launch("play", code=37)
        env = read(probe)
        self.assertNotIn("TEKKEN4_HUD_BADGE_SHEET", env)
        self.assertEqual(env["TEKKEN4_ISO"], str(self.iso))
        self.assertEqual(env["TEKKEN4_INTERNAL_RES"], "1440p")
        self.assertEqual(env["TEKKEN4_FULLSCREEN"], "1")
        self.assertEqual(env["TEKKEN4_SOUND"], "0")
        self.assertEqual(env["TEKKEN4_WIDESCREEN"], "1")
        probe.unlink()
        self.launch("play", "--resolution=1080p", "--no-fullscreen", "--sound", "--no-widescreen", code=37)
        env = read(probe)
        self.assertEqual(env["TEKKEN4_ISO"], str(self.iso))
        self.assertEqual(env["TEKKEN4_INTERNAL_RES"], "1080p")
        self.assertEqual(env["TEKKEN4_SOUND"], "1")
        self.assertEqual(env["TEKKEN4_WIDESCREEN"], "0")
        self.assertNotIn("TEKKEN4_FULLSCREEN", env)
        self.assertIn(b"mock runtime", (self.root / "logs/launcher/last_run.log").read_bytes())

    def update(self, archive):
        paths = [Path(self.expand(s)) for s in self.manifest["saves"]]
        settings = self.root / "launcher/settings.json"
        controls = self.root / "save/controls.ini"
        controls.write_bytes(b"custom keys")
        cards = [self.root / f"game/disc/mc{slot}/game/data" for slot in (0, 1)]
        for slot, card in enumerate(cards):
            card.parent.mkdir(parents=True, exist_ok=True)
            card.write_bytes(f"my save {slot}".encode())
        login = self.data / "login.test"
        login.write_bytes(b"fake login")
        dll = self.root / RUNTIME / "ps2_game.dll"
        original = {p: p.read_bytes() for p in (settings, controls, *cards, login, dll)}
        with zipfile.ZipFile(self.base / "backup.zip", "w") as backup:
            for path in paths:
                for file in path.rglob("*") if path.is_dir() else [path]:
                    backup.write(file, file.relative_to(self.root))
        for path in (settings, controls, *cards):
            path.unlink()
        with zipfile.ZipFile(self.base / "backup.zip") as backup:
            backup.extractall(self.root)
        self.assertEqual(original, {p: p.read_bytes() for p in original})
        self.install(archive)
        self.assertNotEqual(read(self.root / "release.json")["version"], "0.0.0-old")
        self.assertEqual(original, {p: p.read_bytes() for p in original})
        self.assertEqual(self.launch("prepare").strip(), "progress 1 Already built")
        self.assertEqual(self.build, self.log.read_bytes())

        # A real source change or missing runtime dependency must invalidate the cache.
        source = self.root / "runtime/foo.cpp"
        source.parent.mkdir(exist_ok=True)
        source.write_text("// changed")
        self.assertIn("progress 0 ", self.launch("prepare"))
        support = self.root / RUNTIME / next((self.root / "bin/runtime").glob("*.dll")).name
        support.unlink()
        self.assertIn("progress 0 ", self.launch("prepare"))
        self.assertTrue(support.is_file())

        # Ignore package metadata changes but honor a changed compiler receipt.
        receipt = self.root / "SHA256SUMS"
        with receipt.open("ab") as stream:
            stream.write(b"0" * 64 + b"  docs/example.md\n")
        self.assertEqual(self.launch("prepare").strip(), "progress 1 Already built")
        with receipt.open("ab") as stream:
            stream.write(b"1" * 64 + b"  toolchain/llvm/bin/test-compiler.exe\n")
        self.assertIn("progress 0 ", self.launch("prepare"))


if __name__ == "__main__":
    unittest.main()
