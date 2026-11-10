#!/usr/bin/env python3
"""Smoothness report of local netplay pairs (netsmooth-015, docs/NETPLAY_FPS.md "2026-11-10").

    python -I tools/net_smooth_report.py RUN [RUN ...] [--from 3300] [--ref RUN]

RUN is a pair directory with host/ and join/ (rb_frames.log, stderr.txt with TEKKEN4_PRESENT_LOG=1 lines), as written
by tools/net_pair.ps1 or tools/net_smooth_pair.py. Per side, over the live frames from logical frame --from on:
game frames per wall second; live frame period p50/p99/max (sum of the boundary walls since the previous live
boundary: rollback work included); frames > 25 / 34 ms and their cause (rollback of depth d, a VU1/GS wait at the
vblank sync > 8 ms, a time-sync give next to it, or other: stalls on the peer, log flushes, loads); rollbacks per
second and depth; EE-thread Mcycles per re-simulated and per live frame; capture/restore averages, rebases and the
longest log flush (NETSUMMARY final); presented-picture swap gaps ([present] lines): share over 25 ms and p99.
--ref: NETHASH (the final state of every 30th frame) of both sides of every RUN against the reference run's host;
a scripted session (TEKKEN4_NET_LOCALPAD=0) is the same game in every run, so every common frame must agree.
"""
import os
import re
import statistics as st
import sys

BOUNDARY = re.compile(r"^f=(\d+) .*? wall=([\d.\-]+) .*? p=(\S+)")
PRESENT = re.compile(r"\[present\] tick=(\d+) vb=\d+ latch=\d+ swap=(\d+) qpc_freq=(\d+)")


def pct(values, q):
    if not values:
        return float("nan")
    s = sorted(values)
    return s[min(len(s) - 1, int(q * (len(s) - 1) + 0.5))]


def side(path, first):
    log = os.path.join(path, "rb_frames.log")
    if not os.path.exists(log):
        return None
    out = dict(periods=[], causes={}, depths=[], rmcyc=[], nmcyc=[], summary="", flush="", hashes={}, ts=0)
    lines = open(log, errors="replace").read().splitlines()
    syncs = {int(l.split()[1][2:]) for l in lines if l.startswith("NETTS f=")}
    acc, resim, seen_live = 0.0, 0, False
    for line in lines:
        if line.startswith("f="):
            m = BOUNDARY.match(line)
            if not m:
                continue
            f, wall, kind = int(m.group(1)), float(m.group(2)), m.group(3)
            acc += wall
            cyc = re.search(r" mcyc=([\d.]+)", line)
            asw = re.search(r" asw=([\d.]+)", line)
            if f >= first and cyc:
                (out["rmcyc"] if kind.startswith("R") else out["nmcyc"]).append(float(cyc.group(1)))
            if kind.startswith("R"):
                resim += 1
                continue
            if kind != "N":
                acc, resim = 0.0, 0
                continue
            if f >= first and seen_live:
                out["periods"].append(acc)
                if resim:
                    out["depths"].append(resim)
                if acc > 25.0:
                    if resim:
                        cause = "rollback d%d" % min(resim, 4)
                    elif asw and float(asw.group(1)) > 8.0:
                        cause = "vu1/gs wait"
                    elif syncs & {f - 2, f - 1, f}:
                        cause = "time sync"
                    else:
                        cause = "other"
                    n, ms = out["causes"].get(cause, (0, 0.0))
                    out["causes"][cause] = (n + 1, ms + acc)
            seen_live = True
            acc, resim = 0.0, 0
        elif line.startswith("NETTS f=") and int(line.split()[1][2:]) >= first:
            out["ts"] += 1
        elif line.startswith("NETSUMMARY final"):
            parts = line.split("; NETFLUSH")
            out["summary"] = parts[0]
            out["flush"] = parts[1].split(";")[0] if len(parts) > 1 else ""
        elif line.startswith("NETHASH "):
            kv = dict(x.split("=", 1) for x in line.split()[1:])
            out["hashes"][int(kv["f"])] = kv["h"]
    swaps = []
    for name in ("stderr.txt", "stdout.txt"):
        p = os.path.join(path, name)
        if os.path.exists(p):
            for line in open(p, errors="replace"):
                m = PRESENT.match(line)
                if m and int(m.group(1)) >= first:
                    swaps.append(int(m.group(2)) * 1000.0 / int(m.group(3)))
    out["gaps"] = [b - a for a, b in zip(swaps, swaps[1:])]
    return out


def report(name, r):
    pe = r["periods"]
    if not pe:
        return "  %s: no live frames in the window" % name
    total = sum(pe)
    lines = ["  %s: %.1f game f/s, frame p50 %.1f p99 %.1f max %.0f ms, >25 ms %.1f %% >34 ms %.1f %%" % (
        name, len(pe) * 1000.0 / total, pct(pe, .5), pct(pe, .99), max(pe),
        100.0 * sum(x > 25 for x in pe) / len(pe), 100.0 * sum(x > 34 for x in pe) / len(pe))]
    d = r["depths"]
    lines.append("     rollbacks %.1f/s depth %.2f; Mcycles per frame resim %.1f live %.1f; time-sync gives %d" % (
        len(d) * 1000.0 / total, st.mean(d) if d else 0.0, st.mean(r["rmcyc"]) if r["rmcyc"] else 0.0,
        st.mean(r["nmcyc"]) if r["nmcyc"] else 0.0, r["ts"]))
    causes = ", ".join("%s %d (avg %.0f ms)" % (k, n, ms / n) for k, (n, ms) in sorted(r["causes"].items()))
    lines.append("     frames > 25 ms by cause: " + (causes or "none"))
    s = r["summary"]
    m = re.search(r"rebases (\d+).*?rtt (\d+) ms \(\d+\) delay (\d+); hashes compared (\d+) mismatches (\d+)", s)
    c = re.search(r"capture avg ([\d.]+) restore avg ([\d.]+)", s)
    f = re.search(r"live_max_ms=([\d.]+).*?replay_max_ms=([\d.]+)", r["flush"])
    if m:
        lines.append("     rtt %s delay %s rebases %s; capture %s restore %s ms; longest log flush %s ms; hashes %s, mismatches %s" % (
            m.group(2), m.group(3), m.group(1), c.group(1) if c else "?", c.group(2) if c else "?",
            max(float(f.group(1)), float(f.group(2))) if f else "?", m.group(4), m.group(5)))
    g = r["gaps"]
    if len(g) > 10:
        lines.append("     pictures: swap gaps > 25 ms %.1f %%, p99 %.1f ms" % (100.0 * sum(x > 25 for x in g) / len(g), pct(g, .99)))
    return "\n".join(lines)


def main(argv):
    first, ref, runs = 3300, None, []
    i = 0
    while i < len(argv):
        if argv[i] == "--from":
            first = int(argv[i + 1]); i += 2
        elif argv[i] == "--ref":
            ref = argv[i + 1]; i += 2
        else:
            runs.append(argv[i]); i += 1
    if not runs:
        print(__doc__)
        return 2
    refh = side(os.path.join(ref, "host"), 0)["hashes"] if ref else None
    compared = differ = 0
    for run in runs:
        print(os.path.basename(os.path.normpath(run)))
        for name in ("host", "join"):
            r = side(os.path.join(run, name), first)
            if r is None:
                print("  %s: no rb_frames.log" % name)
                continue
            print(report(name, r))
            if refh is not None:
                common = sorted(set(r["hashes"]) & set(refh))
                bad = [f for f in common if r["hashes"][f] != refh[f]]
                compared += len(common)
                differ += len(bad)
                print("     state hashes vs reference: %d frames, %d differ%s" % (len(common), len(bad),
                                                                                   " (first %d)" % bad[0] if bad else ""))
    if refh is not None:
        print("state hashes: %d frames compared, %d differ" % (compared, differ))
        return 1 if differ else 0
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
