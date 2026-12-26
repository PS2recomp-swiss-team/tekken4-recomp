"""Compile exact 99s/99t code and test Enter chords, hot-plug and worker exit.

--compile-helper accepts a local native_compile.py exposing compile(args, **kw).
--runtime-source names an already patched PS2Recomp source tree (for the full
host implementation test); no game code, window, or controller is required.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent.parent


def added_file(patch, name):
    text = patch.read_text(encoding="utf-8")
    section = text.split("+++ b/" + name + "\n", 1)[1].split("diff --git", 1)[0]
    return "\n".join(line[1:] for line in section.splitlines() if line.startswith("+")) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--compile-helper", type=Path, required=True)
    ap.add_argument("--runtime-source", type=Path)
    ap.add_argument("--before-latency", type=Path, help="pre-99s ps2_input_latency.cpp for a measured leak comparison")
    ap.add_argument("--out", type=Path, default=ROOT / "build/input/tests")
    args = ap.parse_args()
    out = args.out.resolve(); out.mkdir(parents=True, exist_ok=True)
    include = out / "include/runtime"; include.mkdir(parents=True, exist_ok=True)
    for patch, name in [("99s-Keyboard-consumes-fullscreen-Enter.patch", "ps2_host_enter.h"),
                        ("99t-Stable-pad-ports-and-worker-shutdown.patch", "ps2_host_pad_order.h")]:
        (include / name).write_text(added_file(ROOT / "patches" / patch,
                                               "ps2xRuntime/include/runtime/" + name), encoding="utf-8")
    spec = importlib.util.spec_from_file_location("native_compile", args.compile_helper.resolve())
    native = importlib.util.module_from_spec(spec); spec.loader.exec_module(native)
    results = []
    tests = [("input_review", ROOT / "tools/input_review_test.cpp", [])]
    if args.runtime_source:
        runtime = args.runtime_source.resolve() / "ps2xRuntime"
        source = runtime / "src/lib/ps2_host_pad.cpp"
        # A tiny generated wrapper avoids compiler command-line quote differences.
        wrapper = out / "host_wrapper.cpp"
        wrapper.write_text('#define PS2_HOST_PAD_SOURCE "' + source.as_posix() + '"\n#include "' +
                           (ROOT / "tools/host_pad_review_test.cpp").as_posix() + '"\n', encoding="utf-8")
        tests.append(("host_pad_review", wrapper, ["/I" + str(runtime / "include")]))
        wrapper = out / "keyboard_wrapper.cpp"
        wrapper.write_text('#define PS2_LATENCY_SOURCE "' +
                           (runtime / "src/lib/ps2_input_latency.cpp").as_posix() + '"\n#include "' +
                           (ROOT / "tools/keyboard_review_test.cpp").as_posix() + '"\n', encoding="utf-8")
        tests.append(("keyboard_review", wrapper, ["/I" + str(runtime / "include")]))
        if args.before_latency:
            wrapper = out / "keyboard_before_wrapper.cpp"
            wrapper.write_text('#define PS2_LATENCY_SOURCE "' + args.before_latency.resolve().as_posix() +
                               '"\n#include "' + (ROOT / "tools/keyboard_review_test.cpp").as_posix() + '"\n', encoding="utf-8")
            tests.append(("keyboard_before", wrapper, ["/I" + str(runtime / "include")]))
    for name, source, extra in tests:
        exe = out / (name + ".exe")
        result = native.compile(["/I" + str(include.parent), str(source), "/Fe:" + str(exe),
                                 "/Fo:" + str(out / (name + ".obj")), *extra],
                                cwd=out, capture_output=True, text=True, timeout=120)
        (out / (name + "-compile.log")).write_text(result.stdout + result.stderr, encoding="utf-8")
        if result.returncode:
            raise RuntimeError(name + " compile failed: " + result.stdout + result.stderr)
        for mode in ([[], ["quick"]] if name == "host_pad_review" else [["before"]] if name == "keyboard_before" else [[]]):
            run = subprocess.run([str(exe), *mode], cwd=out, capture_output=True, text=True, timeout=10)
            label = name + ("-quick" if mode == ["quick"] else "")
            (out / (label + ".log")).write_text(run.stdout + run.stderr, encoding="utf-8")
            results.append({"test": label, "exit": run.returncode, "stdout": run.stdout.strip()})
            if run.returncode:
                raise RuntimeError(label + " failed: " + run.stdout + run.stderr)
    (out / "results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
