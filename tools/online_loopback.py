"""Loopback only. Drive two isolated Tk launchers or one and the OpenRecomp T4 client."""
import argparse
import hashlib
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import queue
import secrets
import shutil
import socket
import subprocess
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
LOOP = "127.0.0.1"
FLAGS = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
BUILDER = """
from pathlib import Path
import hashlib, json
root = Path(__file__).resolve().parents[1]
exe = root/'bin/ps2EntryRunner.exe'
exe.touch()
for name in ('SLUS_203.28','TEKKEN/DATA.BIN','IRX/IOPRP243.IMG'):
    file = root/'game/disc'/name
    file.parent.mkdir(parents=True,exist_ok=True)
    file.write_bytes(name.encode())
elf = hashlib.sha1(b'SLUS_203.28').hexdigest()
code = '1'*40
build = hashlib.sha1(f't4dr-build:{elf}:{code}:1'.encode()).hexdigest()[:16]
(exe.parent/'t4net_build.txt').write_text(f'{build} {elf} {code} 1')
(exe.parent/'t4net_build.json').write_text(json.dumps(dict(toolchain=['CXX_ID=Test','CXX_VERSION=1'])))
print('Build complete')
"""


def environment(home):
    home.mkdir(parents=True, exist_ok=True)
    tmp = home / "tmp"
    tmp.mkdir(exist_ok=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith(
        ("TEKKEN4_", "T5", "OPENRECOMP", "RECOMPLAUNCHER", "T4_", "PS2X_", "PS3_", "PYTHON", "TCL_", "TK_"))}
    env.update(dict.fromkeys(["USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA", "OPENRECOMP_HOME"], str(home)))
    env.update(TEMP=str(tmp), TMP=str(tmp), TEKKEN4_ONLINE_DIR=str(home/"online"), T5_UI_CACHE="0",
               T5_NET_BIND=LOOP, T5_PORTMAP="0", T5_FW_CHECK="0", T5_PAD_NAV="0", T5_NOTIFY="0", PS3_AUDIO_MUTE="1", PS3_WINDOW_BACKGROUND="1",
               PS3_SAVEDATA_DIR=str(home/"saves"), PYTHONDONTWRITEBYTECODE="1",
               T5L_STATUS_PORT="0", T5L_PAIR_COOLDOWN="0", T5L_MIN_MATCH_SECONDS="0",
               T5L_RANKED_SAME_IP="1", T5L_MIN_FPS="0", T5L_WARN_FPS="0", T5L_SET_NEXT_SECONDS="2", T5L_SCRYPT_N="4096",
               TEKKEN4_STUB_FRAMES="135", TEKKEN4_STUB_RESULT="0,2,0,1,2,1")
    return env


def prepare(args, who):
    root = args.out / who / "Tekken 4 ü 日本"
    for sub in ("launcher", "online"):
        shutil.copytree(ROOT/sub, root/sub, ignore=shutil.ignore_patterns("__pycache__", "settings.json*", "save"))
    shutil.copytree(args.python, root/"python")
    (root/"tools").mkdir()
    shutil.copy2(ROOT/"tools/iso_extract.py", root/"tools")
    (root/"release.json").write_text(json.dumps(dict(package="standalone", version="0.1.7-beta")))
    if args.real:
        game = args.real/"deps/ps2recomp/out/runtime/ps2xRuntime"
        shutil.copytree(game, root/"bin")
        (root/"launcher/settings.json").write_text(json.dumps(dict(iso=str(args.iso), resolution="low",
                                                                  sound=False, language="en")))
    else:
        sys.path.insert(0, str(ROOT/"tools"))
        from test_launcher_iso import make_iso
        make_iso(root/"test.iso")
        (root/"tools/build_game.py").write_text(BUILDER)
        for name in ("bin/runtime/ps2EntryRunner.exe", "bin/tools/ps2_recomp.exe", "toolchain/toolchain.json",
                     "toolchain/llvm/bin/lld-link.exe", "toolchain/llvm/bin/clang-cl.exe"):
            file = root/name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.touch()
    return root


def check_game_endpoint(env):
    # The Python socket guard cannot see sockets opened in the native game.
    target = env["TEKKEN4_NET"]
    if target.startswith("host:"):
        target = env["TEKKEN4_NET_PEER"]
    elif target.startswith("join:"):
        target = target[5:]
    else:
        raise ValueError("Invalid game role")
    if env.get("TEKKEN4_NET_BIND") != LOOP or target.rpartition(":")[0] != LOOP:
        raise ValueError("Refusing non-loopback game endpoint")


def wait_for_result(game, read, update, limit):
    # A real game stays open after the result. Waiting for process exit here
    # deadlocks the set because the lobby still needs both result reports.
    deadline = time.monotonic() + limit
    while True:
        result = read()
        if result:
            return result
        if not game.running():
            result = read()
            if result:
                return result
            raise RuntimeError("Game exited without a proven result")
        if time.monotonic() > deadline:
            raise TimeoutError("Game result")
        update()
        time.sleep(.1)


def check_ranked(results):
    info = results[-1].get("set") or {}
    if (len(results) < 2 or info.get("state") != "ended" or
            (info.get("result") or {}).get("status") != "confirmed" or
            any(r["status"] != "confirmed" or (r.get("set") or {}).get("id") != info["id"]
                for r in results)):
        raise RuntimeError("Ranked set did not finish with confirmed games")
    print("confirmed set", info["id"], info.get("wins"))


def parent(args):
    args.out.mkdir(parents=True, exist_ok=False)
    with socket.socket() as s:
        s.bind((LOOP, 0))
        port = s.getsockname()[1]
    children = []
    roots = {who: prepare(args, who) for who in ("Alice", "Bobby")}

    def server():
        cmd = [sys.executable, "-I", "-B", str(args.lobby/"run.py"), "server", "--host", LOOP,
               "--port", str(port), "--udp-port", str(port), "--udp-port2", str(port+1),
               "--db", str(args.out/"lobby.db")]
        with (args.out/"server.log").open("ab") as log:
            return subprocess.Popen(cmd, env=environment(args.out/"server"), cwd=args.out,
                                    stdout=log, stderr=subprocess.STDOUT, creationflags=FLAGS)

    lobby = server()
    try:
        # Wait for the local service to bind even on a busy machine.
        deadline = time.monotonic() + 60
        while True:
            if lobby.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError("Local lobby did not start")
            try:
                with socket.create_connection((LOOP, port), timeout=.5):
                    break
            except OSError:
                time.sleep(.2)
        for who, root in roots.items():
            env = environment(args.out/who/"profile")
            env.update(TEKKEN4_LOBBY_SERVER=f"{LOOP}:{port}", PATH=os.path.join(os.environ["SystemRoot"], "System32"))
            cmd = [str(root/"python/python.exe"), "-I", "-B", "-X", "utf8", "-u", str(Path(__file__).resolve()),
                   "--lobby", str(args.lobby.resolve()), "--python", str(args.python.resolve()),
                   "--out", str(args.out.resolve()), "--mode", args.mode, "--child", who, "--options", args.options]
            for key in ("or2p", "real", "iso"):
                value = getattr(args, key)
                if value:
                    cmd.extend(("--"+key, str(value.resolve())))
            with (args.out/(who+".log")).open("wb") as log:
                children.append(subprocess.Popen(cmd, cwd=root, env=env, stdout=log,
                                                 stderr=subprocess.STDOUT, creationflags=FLAGS))
        deadline = time.monotonic() + (2700 if args.real else 200)
        restarted = False
        while any(p.poll() is None for p in children):
            if any(p.poll() not in (None, 0) for p in children) or time.monotonic() > deadline:
                raise RuntimeError(f"See {args.out}")
            if not restarted and (args.out/"restart").exists():
                lobby.terminate()
                lobby.wait(10)
                time.sleep(2)
                lobby = server()
                restarted = True
            time.sleep(.25)
        assert all(p.returncode == 0 for p in children)
        print("PASS", args.out)
    finally:
        for proc in [*children, lobby]:
            if proc.poll() is None:
                if os.name == "nt" and proc is not lobby:
                    subprocess.run(["taskkill.exe", "/F", "/T", "/PID", str(proc.pid)], creationflags=FLAGS,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                if proc.poll() is None:
                    proc.terminate()
                proc.wait(10)


def child(args):
    if sys.stdout is not None:
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    who = args.child
    other = "Bobby" if who == "Alice" else "Alice"
    root = Path.cwd()
    sys.path[:0] = [str(root/"launcher"), str(root/"online")]
    server = os.environ["TEKKEN4_LOBBY_SERVER"]
    assert server.startswith("127.0.0.1:")
    assert not shutil.which("winget") and not shutil.which("python")
    import t4core as core
    import t4_online
    import tkinter as tk
    from tkinter import messagebox

    def guard(event, values):
        if event in ("socket.connect", "socket.sendto", "socket.bind"):
            if values[1][0] not in ("", LOOP, "0.0.0.0"):
                raise RuntimeError("non-loopback socket refused")

    sys.addaudithook(guard)
    core.local_ipv4_addresses = lambda: []
    core.weak_pc = lambda: False
    if args.real:
        core.GAME_ELF = str(args.real/"game/disc/SLUS_203.28")
        hash_files = t4_online.game_files_sha256
        t4_online.game_files_sha256 = lambda _: hash_files(args.real)
    loader = importlib.machinery.SourceFileLoader("window", str(root/"launcher/t4_launcher.pyw"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    window = importlib.util.module_from_spec(spec)
    loader.exec_module(window)
    app = window.App()
    app.geometry("+4000+4000")
    app.settings.update(background=True, sound=False)
    errors, events = [], []

    def failure(*exc):
        traceback.print_exception(*exc)
        errors.append(exc[1])

    app.report_callback_exception = failure
    messagebox.showinfo = lambda *a, **kw: print("info", a[0])
    messagebox.showerror = lambda *a, **kw: errors.append(RuntimeError(str(a)))
    messagebox.askyesno = lambda *a, **kw: True
    vendor = bool(args.or2p and who == "Bobby")
    pending = queue.Queue()
    run = None

    def wait(check, label, limit=45):
        start = time.monotonic()
        while True:
            app.update()
            if errors:
                raise errors[0]
            if vendor:
                while not pending.empty():
                    consume(pending.get())
            if check():
                print("OK", label)
                return
            if time.monotonic()-start > limit:
                raise TimeoutError(label)
            time.sleep(.04)

    def sync(key):
        (args.out/(who+key)).touch()
        wait(lambda: (args.out/(other+key)).exists(), key)

    if not args.real:
        app.first_start_hint()
        assert app.settings.get("controls_hint_shown")
        assert app.nb.select() == str(app.tab_build)
        window.filedialog.askopenfilename = lambda **kw: str(root/"test.iso")
        # The miniature ISO contains the boot record only. Keep the real disc-ID check.
        core.verify_iso = core.accept_iso
        app.on_browse()
        wait(lambda: app.settings.get("iso") == str(root/"test.iso"), "disc selected")
        app.btn_build.invoke()
        wait(lambda: not app.build_busy, "Build")
        assert not core.play_problems(app.settings), app.lbl_build.cget("text")
    info = t4_online.build_info(app.settings)
    print("built", info.build_id)
    if args.mode == "wrong" and who == "Bobby":
        info.code_id = "a"*40
        info = type(info)(info.elf_sha1, info.code_id, info.release, info.net)
        t4_online.build_info = lambda _: info

    def launch(env):
        nonlocal run
        if run and run.running():
            raise RuntimeError("Previous game is still running")
        proc = t4_online.LobbyGame(app.settings)
        Path(core.SAVE_DIR).mkdir(exist_ok=True)
        if args.real:
            env.update(TEKKEN4_SOUND="0", TEKKEN4_NET_BIND=LOOP, TEKKEN4_AUDIO_MUTE="1", TEKKEN4_MOVIE_GAIN="0", TEKKEN4_UNLOCK_ALL="1", TEKKEN4_AA="off",
                       TEKKEN4_INTERNAL_RES="native", TEKKEN4_PROGRESSIVE="1",
                       PS2X_NO_MESSAGE_BOX="1", TEKKEN4_NET_LOCALPAD="0",
                       TEKKEN4_RB_INPUT="500:Start,800:Start,1100:Down,1140:Down,1180:Cross,1500:Cross,1700:Cross",
                       TEKKEN4_RB_INPUT2="1560:Cross,1700:Cross,2000:Left,2050:Left,2100:Left,2150:Left,2500:Cross",
                       TEKKEN4_RB_FUZZ="2700", TEKKEN4_RB_FUZZ2="2700")
            env.update(json.loads(args.options).get(who, {}))
            check_game_endpoint(env)
            run = proc.start_match(env)
            print("game started", run.proc.pid, env["TEKKEN4_NET_MATCH"])
        else:
            env["TEKKEN4_STUB_RESULT"] = f"0,{env['TEKKEN4_NET_ROUNDS']},0,1,2,1"
            command = [sys.executable, "-I", "-B", str(args.lobby/"tools/t4_stub_game.py")]
            proc.proc = subprocess.Popen(command, cwd=core.SAVE_DIR, creationflags=FLAGS,
                                         env=dict(os.environ, **env))
            run = proc
        return run

    def note(ev):
        kind = ev["t"]
        if kind not in ("lobby_state", "pong", "presence"):
            print("event", kind, ev.get("status"), ev.get("winner"), ev.get("reason"))
        events.append(ev)
        if kind == "match_result" and run:
            if vendor and run.running():
                run.stop()
            run.proc.wait(10)
            if args.real:
                # A rematch uses the same save directory and overwrites both logs.
                dest = args.out / who / ("game-" + str(sum(e["t"] == kind for e in events)))
                dest.mkdir()
                for name in ("rb_frames.log", "net.log"):
                    shutil.copy2(Path(core.SAVE_DIR) / name, dest)
                (dest / "match.txt").write_text(ev["match"], encoding="utf-8")
                print("game stopped", run.proc.pid, run.proc.returncode, dest)

    def consume(ev):
        note(ev)
        if ev["t"] == "match_start":
            ticket = ev["ticket"]
            target = root/"save"/("t4_result-" + ticket.match_id + ".json")
            env = t4game.game_env(ticket, result_file=str(target))
            env.update(TEKKEN4_NET_AUTO_VS="1", TEKKEN4_NET_DELAY_MATCH="0", TEKKEN4_NET_STRICT_HELLO="0")
            env.update(t4game.hud_env(ticket.slot, ev.get("you") or c.me, ticket.opponent))
            proc = launch(env)
            c.game_started(ticket.match_id)
            res = wait_for_result(proc, lambda: t4game.read_game_result(target, ticket.match_id),
                                  app.update, 800 if args.real else 65)
            c.report_result(res["winner"], res["score"], match_id=ticket.match_id,
                            **t4game.game_result_report(res))
        if ev["t"] == "match_result" and (ev.get("set") or {}).get("next"):
            c.set_next(ev["match"])

    guest = who == "Bobby" and args.mode not in ("ranked", "friend")
    if vendor:
        sys.path.insert(0, str(args.or2p))
        from openrecomp.vendor.t4lobby import t4game, client, buildid
        from openrecomp.adapters import t4_online as adapter
        stamp = buildid.BuildInfo.from_out_dir(str(root/"bin"), "0.1.7-beta")
        code = adapter.lobby_code(stamp.code_id, adapter.stamp_compiler(root/"bin/t4net_build.json"),
                                  adapter.game_files_sha256(args.real or root))
        build = buildid.BuildInfo(stamp.elf_sha1, code, stamp.release, stamp.net)
        if args.mode == "wrong":
            build = buildid.BuildInfo(stamp.elf_sha1, "a"*40)
        assert build.build_id == info.build_id
        c = client.LobbyClient(server, build, on_event=pending.put, blind_ready=True, sets=True, port_mapping=False)
        c.connect()
        if guest:
            c.login_guest(who)
        else:
            c.register(who, secrets.token_hex(10))
    else:
        app.start_lobby_game = launch
        app.nb.select(app.tab_online)
        wait(lambda: app.online is not None, "mounted")
        tab = app.online
        assert tab.server_var.get() == server, tab.server_var.get()
        tab._confirm_password = lambda pw: True
        tab.show_codes = lambda *a, **kw: None
        tab._come_forward = tab._game_forward = lambda *a, **kw: None
        handle = tab.on_event
        tab.on_event = lambda ev: (note(ev), handle(ev))[-1]
        status = tab.status
        tab.status = lambda text, *a, **kw: (print("status", text), status(text, *a, **kw))[-1]
        tab.name_var.set(who)
        tab.pw_var.set("" if guest else secrets.token_hex(10))
        tab.do_login("guest" if guest else "register")
        wait(lambda: tab.client and tab.client.me and tab.driver, "login")
        c = tab.client
    sync("login")
    wait(lambda: any(p["name"] == other for p in c.players), "peer")
    peer = next(p for p in c.players if p["name"] == other)
    if args.mode == "wrong":
        assert not c.compatible(peer)
        print("PASS incompatible build")
        sync("incompatible")
    elif args.mode == "restart":
        if who == "Alice":
            (args.out/"restart").touch()
        wait(lambda: any(e["t"] == "reconnecting" for e in events), "disconnected")
        wait(lambda: any(e["t"] in ("reconnected", "disconnected") for e in events), "resume response", 90)
        if any(e["t"] == "disconnected" for e in events):
            # An in-memory reconnect token dies with the server. Only a remembered account can auto-login.
            if vendor:
                c = client.LobbyClient(server, build, on_event=pending.put, blind_ready=True, sets=True,
                                       port_mapping=False)
                c.connect()
                c.login_guest(who)
            else:
                if guest:
                    tab.do_login("guest")
                wait(lambda: tab.client and tab.client is not c and tab.client.me, "login again", 90)
                c = tab.client
        wait(lambda: any(p["name"] == other for p in c.players), "recovered", 90)
        sync("recovered")
    else:
        if args.mode == "friend":
            assert c.has_friends() and c.private_chat_ok()
            c.chat_checked("Hello from " + who)
            wait(lambda: any(e["t"] == "chat" and e.get("text") == "Hello from " + other
                             for e in events), "public chat")
            c.private_message(other, "Good luck " + other)
            wait(lambda: any(e["t"] == "private_message" for e in events), "private chat")
            if who == "Alice":
                c.add_friend(other)
            else:
                wait(lambda: (c.friend_list or {}).get("incoming"), "friend request")
                c.answer_friend(other)
            wait(lambda: any(row["name"] == other for row in (c.friend_list or {}).get("friends") or []),
                 "friends")
            c.profile(other)
            c.leaderboard()
            c.stats()
            print("OK profile, leaderboard, stats")
            sync("friends")
            if who == "Alice":
                c.invite(other)
            else:
                wait(lambda: any(e["t"] == "invited" for e in events), "friend invitation")
                if vendor:
                    c.answer_invite(next(e["invite"] for e in events if e["t"] == "invited"))
                else:
                    tab._answer_invite(True)
        elif args.mode == "room":
            if who == "Alice":
                c.create_room("Local")
            else:
                wait(lambda: c.rooms, "room")
                c.join_room(c.rooms[0]["id"])
        elif args.mode == "challenge":
            if who == "Alice":
                c.challenge(peer["id"])
            else:
                wait(lambda: any(e["t"] == "challenged" for e in events), "challenge")
                c.answer_challenge(next(e["challenge"] for e in events if e["t"] == "challenged"))
        elif vendor:
            (c.ranked_match if args.mode == "ranked" else c.quick_match)()
        else:
            tab.do_queue("ranked" if args.mode == "ranked" else "quick")
        wait(lambda: any(e["t"] == "match_found" for e in events), "match")
        if args.mode == "close":
            if who == "Alice":
                wait(lambda: any(e["t"] == "match_cancel" for e in events), "opponent left")
        else:
            def accept():
                offer = next(e for e in reversed(events) if e["t"] == "match_found")
                if offer.get("ready_check"):
                    if vendor:
                        c.ready(True, offer["match"])
                    else:
                        tab._ready(True)
            accept()
            for i in range(1, 4):
                results = lambda: [e for e in events if e["t"] == "match_result"]
                wait(lambda: len(results()) >= i or sum(e["t"] == "match_found" for e in events)>i,
                     "game or new offer", 830 if args.real else 75)
                if len(results()) < i:
                    accept()
                    wait(lambda: len(results()) >= i, "result", 830 if args.real else 75)
                res = results()[-1]
                print("result", res.get("winner"), res.get("score"), res.get("status"))
                assert res["status"] == "confirmed"
                if args.real and args.mode != "ranked":
                    break
                if args.mode == "quick" and i == 1:
                    if vendor:
                        c.rematch(res["match"], True)
                    else:
                        tab._rematch(True)
                elif not (res.get("set") or {}).get("next"):
                    break
            if args.mode == "ranked":
                check_ranked(results())
            if args.mode == "quick" and not args.real:
                assert len(results()) >= 2
            sync("finished")
    if vendor:
        c.close()
    app.on_close()
    if run and run.running():
        run.stop()
        run.proc.wait(10)
    print("PASS", who, args.mode)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--lobby", type=Path, required=True)
    parser.add_argument("--python", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--or2p", type=Path)
    parser.add_argument("--child")
    parser.add_argument("--real", type=Path)
    parser.add_argument("--iso", type=Path)
    parser.add_argument("--options", default="{}")
    parser.add_argument("--mode", choices=("quick", "ranked", "room", "challenge", "friend", "wrong", "restart", "close"),
                        default="quick")
    opts = parser.parse_args()
    (child if opts.child else parent)(opts)
