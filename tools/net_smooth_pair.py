#!/usr/bin/env python3
"""Local Tekken 4 rollback pair for smoothness measurements (netsmooth-015, docs/NETPLAY_FPS.md "2026-11-10").

    python -I tools/net_smooth_pair.py --exe <dir with ps2EntryRunner.exe + ps2_game.dll> --elf <SLUS_203.28>
        --iso "<Tekken 4 (USA).iso>" --out <runs dir> --name N [--rtt 150 --jitter 5 --loss 3 --end 6000]
        [--env "K=V;K=V"] [--henv ...] [--jenv ...] [--stage laboratory]

Host (P1) on logical processors 16-23, joiner (P2) on 24-31 (--host-mask / --join-mask), both BelowNormal and muted,
sound on (the IOP is in the rollback state, as players run it); the in-process network simulator on both sides' sends
(one way = RTT/2). The session is scripted (TEKKEN4_NET_LOCALPAD=0, TEKKEN4_NET_AUTO_VS=0): VS Battle, Kazuya vs
Paul on --stage, both pads fuzzed from frame 2700, so every run is the same game and the NETHASH lines of all runs
can be compared (tools/net_smooth_report.py --ref). TEKKEN4_PRESENT_LOG=1 writes the swap times. Both games are
closed once both logs say NETEND. Output: <out>/<name>/{host,join}/ (rb_frames.log, net.log, stdout.txt, stderr.txt).
The input delay: --env TEKKEN4_NET_DELAY=<n> (the launcher picks it for players; the game's own auto table differs).
"""
import argparse
import ctypes
import ctypes.wintypes as W
import json
import msvcrt
import os
import shutil
import time

LEFT = {"parking": 3, "laboratory": 4, "mall": 8, "arena": 1, "jungle": 0}
k32 = ctypes.WinDLL("kernel32", use_last_error=True)


class STARTUPINFO(ctypes.Structure):
    _fields_ = [("cb", W.DWORD), ("lpReserved", W.LPWSTR), ("lpDesktop", W.LPWSTR), ("lpTitle", W.LPWSTR),
                ("dwX", W.DWORD), ("dwY", W.DWORD), ("dwXSize", W.DWORD), ("dwYSize", W.DWORD),
                ("dwXCountChars", W.DWORD), ("dwYCountChars", W.DWORD), ("dwFillAttribute", W.DWORD),
                ("dwFlags", W.DWORD), ("wShowWindow", W.WORD), ("cbReserved2", W.WORD), ("lpReserved2", ctypes.c_void_p),
                ("hStdInput", W.HANDLE), ("hStdOutput", W.HANDLE), ("hStdError", W.HANDLE)]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("hProcess", W.HANDLE), ("hThread", W.HANDLE), ("dwProcessId", W.DWORD), ("dwThreadId", W.DWORD)]


def start(exe, elf, rundir, env, mask):
    """Suspended start, affinity, BelowNormal (0x4000), then resume; stdout/stderr into the run dir."""
    os.makedirs(rundir, exist_ok=True)
    block = "".join("%s=%s\0" % (k, v) for k, v in env.items()) + "\0"
    out = open(os.path.join(rundir, "stdout.txt"), "wb")
    err = open(os.path.join(rundir, "stderr.txt"), "wb")
    si = STARTUPINFO()
    si.cb = ctypes.sizeof(si)
    si.dwFlags = 0x100

    def inheritable(f):
        h = W.HANDLE(msvcrt.get_osfhandle(f.fileno()))
        k32.SetHandleInformation(h, 1, 1)
        return h
    si.hStdOutput, si.hStdError, si.hStdInput = inheritable(out), inheritable(err), None
    pi = PROCESS_INFORMATION()
    cmd = '"%s" "%s"' % (os.path.join(exe, "ps2EntryRunner.exe"), elf)
    if not k32.CreateProcessW(None, ctypes.create_unicode_buffer(cmd), None, None, True, 0x4 | 0x400 | 0x4000,
                              ctypes.create_unicode_buffer(block, len(block)), rundir, ctypes.byref(si), ctypes.byref(pi)):
        raise OSError(ctypes.get_last_error())
    k32.SetProcessAffinityMask(pi.hProcess, ctypes.c_size_t(mask))
    k32.ResumeThread(pi.hThread)
    return pi


def ended(log):
    if not os.path.exists(log):
        return False
    with open(log, "rb") as f:
        f.seek(max(0, os.path.getsize(log) - 200000))
        return b"\nNETEND" in f.read()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--name", required=True)
    ap.add_argument("--exe", required=True)
    ap.add_argument("--elf", required=True)
    ap.add_argument("--iso", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--rtt", type=float, default=0)
    ap.add_argument("--jitter", type=float, default=0)
    ap.add_argument("--loss", type=float, default=0)
    ap.add_argument("--end", type=int, default=6000)
    ap.add_argument("--stage", default="laboratory", choices=sorted(LEFT))
    ap.add_argument("--seconds", type=int, default=400)
    ap.add_argument("--port", type=int, default=7460)
    ap.add_argument("--host-mask", default="0x00FF0000")
    ap.add_argument("--join-mask", default="0xFF000000")
    ap.add_argument("--env", default="")
    ap.add_argument("--henv", default="")
    ap.add_argument("--jenv", default="")
    a = ap.parse_args()
    base = os.path.join(a.out, a.name)
    if os.path.exists(base):
        shutil.rmtree(base)
    left = ",".join("%d:Left" % (1900 + 60 * i) for i in range(LEFT[a.stage]))
    common = {"PS2X_GS_BACKEND": "gl", "PS2X_GS_THREADS": "auto", "PS2X_DEBUG_PANEL": "0", "TEKKEN4_SOUND": "1",
              "TEKKEN4_INTERNAL_RES": "native", "TEKKEN4_ISO": a.iso, "TEKKEN4_UNLOCK_ALL": "1", "TEKKEN4_AA": "off",
              "TEKKEN4_PROGRESSIVE": "1", "TEKKEN4_AUDIO_MUTE": "1", "TEKKEN4_MOVIE_GAIN": "0", "TEKKEN4_RAND_SEED": "1",
              "TEKKEN4_NET_LOCALPAD": "0", "TEKKEN4_NET_AUTO_VS": "0", "TEKKEN4_NET_BIND": "127.0.0.1",
              "TEKKEN4_NET_END": str(a.end), "TEKKEN4_PRESENT_LOG": "1",
              "TEKKEN4_RB_INPUT": "500:Start,800:Start,1100:Down,1140:Down,1180:Cross,1500:Cross,1700:Cross",
              "TEKKEN4_RB_INPUT2": "1560:Cross,1700:Cross,%s,2500:Cross" % left,
              "TEKKEN4_RB_FUZZ": "2700", "TEKKEN4_RB_FUZZ2": "2700"}
    stamp = os.path.join(a.exe, "t4net_build.json")
    if os.path.exists(stamp):
        common["TEKKEN4_NET_BUILD"] = json.load(open(stamp))["id"]
    sim = "lat=%g,jitter=%g,loss=%g" % (a.rtt / 2.0, a.jitter, a.loss) if (a.rtt or a.jitter or a.loss) else ""
    sysenv = {k: v for k, v in os.environ.items() if not k.upper().startswith(("TEKKEN4_", "PS2X_", "GOW_"))}
    procs = []
    for side, net, extra, seed, mask in (("host", "host:%d" % a.port, a.henv, 11, int(a.host_mask, 0)),
                                         ("join", "join:127.0.0.1:%d" % a.port, a.jenv, 22, int(a.join_mask, 0))):
        d = os.path.join(base, side)
        env = dict(sysenv)
        env.update(common)
        for key in ("APPDATA", "LOCALAPPDATA", "OPENRECOMP_HOME"):
            p = os.path.join(d, "profile", key)
            os.makedirs(p, exist_ok=True)
            env[key] = p
        env["TEKKEN4_NET"] = net
        if sim:
            env["TEKKEN4_NET_SIM"] = sim + ",seed=%d" % seed
        for kv in [x for x in (a.env + ";" + extra).split(";") if x]:
            k, v = kv.split("=", 1)
            env[k] = v
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "params.txt"), "w") as f:
            for k in sorted(env):
                if k.startswith(("TEKKEN4_", "PS2X_")):
                    f.write("%s=%s\n" % (k, env[k]))
        procs.append((side, d, start(a.exe, a.elf, d, env, mask)))
        time.sleep(0.5)
    t0, done = time.time(), set()
    while time.time() - t0 < a.seconds and len(done) < 2:
        time.sleep(2)
        for side, d, pi in procs:
            if side not in done and ended(os.path.join(d, "rb_frames.log")):
                done.add(side)
            if k32.WaitForSingleObject(pi.hProcess, 0) == 0 and side not in done:
                print(side, "exited early")
                done.add(side)
    time.sleep(1)
    for side, d, pi in procs:
        k32.TerminateProcess(pi.hProcess, 0)
        k32.WaitForSingleObject(pi.hProcess, 5000)
    print("ran %.0f s, both NETEND: %s, output in %s" % (time.time() - t0, len(done) == 2, base))


if __name__ == "__main__":
    main()
