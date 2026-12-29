"""Rebuild the public T4 Tk client from a T5DR checkout. No network or server sources.

python tools/sync_lobby_client.py [--source ../padreader] [--check | --record-launcher]
Check uses the checkout when available, otherwise verifies the recorded output hashes.
After intentionally changing a launcher module, use --record-launcher to capture
the T4 changes against the same upstream revision. Review the resulting diffs.
"""
import argparse
import ast
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "online" / "t4lobby"
DELTA = ROOT / "tools" / "lobby_changes"
# Closed list. In particular, never recursively copy a lobby source directory.
MODULES = """__init__ auto_spectate buildid chat client compatibility dialogs fwcheck handover netinfo tk_search
i18n i18n_known i18n_de i18n_es i18n_fr i18n_ja i18n_ko i18n_pt_br lag nat notify padmap padnav
portmap private_chat proto ranks report_upload servers sets spectate theme tklist tk_challenges
tk_private_chat tk_ranked_chars tk_rooms tk_spectate tk_stats tk_tab tk_tour tk_views tour_client
tour_text winfront""".split()
RENAMES = {"t5lobby": "t4lobby"}
MANIFEST = "SOURCE.json"
LAUNCHER = ROOT / "launcher"
# Destination -> upstream path. T4-specific modules with no T5DR origin are not generated.
LAUNCHER_SOURCES = {
    "t4_launcher.pyw": "t5dr_launcher.pyw",
    "tab_look.py": "tab_look.py",
    "scroll_area.py": "scroll_area.py",
    "first_start.py": "first_start.py",
    "controls_ui.py": "controls_ui.py",
    "problem_report_ui.py": "problem_report_ui.py",
    "problem_check_ui.py": "problem_check_ui.py",
    "problem_check.py": "problem_check.py",
    "updater.py": "updater.py",
    "release_sig.py": "release_sig.py",
    "stub/t4_stub.c": "stub/t5dr_stub.c",
    "stub/t4_stub.manifest": "stub/t5dr_stub.manifest",
}
RECIPES = DELTA / "launcher.json.in"


def digest(data):
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def read(path):
    return path.read_text(encoding="utf-8-sig")


def delta_hashes():
    paths = [Path(__file__), *sorted(DELTA.glob("*.diff")), *sorted(DELTA.glob("*.in"))]
    return {p.relative_to(ROOT).as_posix(): digest(read(p)) for p in paths}


def patch(text, diff):
    """Apply ordinary unified diff hunks exactly. No path from a patch is opened."""
    original = text.splitlines(keepends=True)
    out, index = [], 0
    for line in diff.splitlines(keepends=True)[2:]:
        if line.startswith("@@ "):
            target = max(0, int(re.match(r"@@ -(\d+)", line)[1]) - 1)
            if target < index:
                raise ValueError("overlapping hunks")
            out.extend(original[index:target])
            index = target
            continue
        if line[0] in " -":
            if original[index:index + 1] != [line[1:]]:
                raise ValueError(f"upstream changed at line {index + 1}")
            index += 1
        if line[0] in " +":
            out.append(line[1:])
    return "".join(out + original[index:])


def launcher_diff(name):
    return DELTA / ("launcher." + name.replace("/", ".") + ".diff")


def record_launcher(checkout):
    """Explicit maintainer operation. Never include launcher state or unlisted modules."""
    recipes = {}
    for dst, src in LAUNCHER_SOURCES.items():
        if not (LAUNCHER / dst).is_file():
            continue
        base = read(checkout / "launcher" / src)
        replacement = read(LAUNCHER / dst)
        path = launcher_diff(dst)
        if base != replacement:
            lines = difflib.unified_diff((base.rstrip("\n") + "\n").splitlines(True),
                                         (replacement.rstrip("\n") + "\n").splitlines(True),
                                         "a/launcher/" + src, "b/launcher/" + dst)
            path.write_bytes("".join(lines).encode("utf-8"))
        else:
            path.unlink(missing_ok=True)
        recipes[dst] = {"from": src, "ending": len(replacement) - len(replacement.rstrip("\n"))}
    RECIPES.write_bytes((json.dumps(recipes, indent=2, sort_keys=True) + "\n").encode("utf-8"))


def launcher_files(checkout):
    recipes = json.loads(read(RECIPES))
    for name, recipe in recipes.items():
        source = LAUNCHER_SOURCES[name]
        if recipe["from"] != source:
            raise ValueError(f"invalid launcher origin for {name}")
        original = read(checkout / "launcher" / source)
        data = original
        diff = launcher_diff(name)
        if diff.is_file():
            data = patch(data.rstrip("\n") + "\n", read(diff)).rstrip("\n") + "\n" * recipe["ending"]
        yield name, source, digest(original), data


def generate(checkout):
    source = checkout / "lobby" / "t5lobby"
    files, inputs = {}, {}
    for name in [m + ".py" for m in MODULES] + ["LICENSE"]:
        path = checkout / name if name == "LICENSE" else source / name
        data = read(path)
        inputs[name] = digest(data)
        for before, after in RENAMES.items():
            data = data.replace(before, after)
        diff = DELTA / (name + ".diff")
        if diff.exists():
            try:
                data = patch(data, read(diff))
            except ValueError as exc:
                raise ValueError(f"{name}: {exc}") from exc
        files[name] = data
    for path in sorted(DELTA.glob("*.py.in")):
        files[path.stem] = read(path)
    trim_catalogs(files)
    for name, data in files.items():
        if name.endswith(".py"):
            ast.parse(data, name)
    commit = subprocess.check_output(["git", "-c", "safe.directory=" + checkout.as_posix(),
                                      "-C", str(checkout), "rev-parse", "HEAD"], text=True).strip()
    launcher = {name: dict(source="launcher/" + src, source_sha256=sha, sha256=digest(data))
                for name, src, sha, data in launcher_files(checkout)}
    manifest = dict(source="T5DR Online / lobby/t5lobby", commit=commit, renames=RENAMES, launcher=launcher,
                    encoding="UTF-8, LF", source_sha256=inputs, changes=delta_hashes(),
                    servers_sha256=digest(read(OUT.parent / "servers.json")),
                    files={name: digest(data) for name, data in files.items()})
    files[MANIFEST] = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    return files


def trim_catalogs(files):
    """Drop T5DR-only screens and their translations, while keeping lobby protocol messages."""
    used = set()
    for name, data in files.items():
        if name.startswith("i18n_") and name != "i18n_known.py":
            continue
        if name.endswith(".py"):
            for node in ast.walk(ast.parse(data)):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    used.add(node.value)
    extra = json.loads(read(DELTA / "translations.json.in"))
    for code in ("de", "es", "fr", "ja", "ko", "pt_br"):
        name = f"i18n_{code}.py"
        tree = ast.parse(files[name])
        catalog = {}
        for node in tree.body:
            if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "MESSAGES":
                catalog.update(ast.literal_eval(node.value))
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
                call = node.value
                if getattr(call.func, "attr", "") == "update" and call.args:
                    catalog.update(ast.literal_eval(call.args[0]))
        out = {k: v for k, v in catalog.items() if k in used}
        out.update(extra.get(code, {}))
        files[name] = "# Generated by tools/sync_lobby_client.py\nMESSAGES = " + json.dumps(
            out, ensure_ascii=False, sort_keys=True, indent=4) + "\n"


def check(expected=None):
    manifest = json.loads(read(OUT / MANIFEST))
    actual = {p.relative_to(OUT).as_posix() for p in OUT.rglob("*")
              if p.is_file() and "__pycache__" not in p.parts}
    wanted = set(manifest["files"]) | {MANIFEST} if expected is None else set(expected)
    changes = set(actual ^ wanted)
    if expected is None:
        if manifest["changes"] != delta_hashes() or manifest["servers_sha256"] != digest(read(OUT.parent / "servers.json")):
            changes.add(MANIFEST)
    for name in actual & wanted:
        if expected is None and name == MANIFEST:
            continue
        if expected is None:
            same = digest(read(OUT / name)) == manifest["files"][name]
        else:
            same = read(OUT / name) == expected[name]
        if not same:
            changes.add(name)
    if (OUT / "server").exists():
        changes.add("server/")
    for name, item in manifest.get("launcher", {}).items():
        if (name not in LAUNCHER_SOURCES or not (LAUNCHER / name).is_file()
                or digest(read(LAUNCHER / name)) != item["sha256"]):
            changes.add("launcher/" + name)
    if changes:
        raise ValueError("client differs: " + ", ".join(sorted(changes)))
    print("OK", len(manifest["files"]), "client files", manifest["commit"],
          "(recorded hashes)" if expected is None else "(regenerated)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="T5DR checkout (default: T5DR_SOURCE or ../padreader)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--record-launcher", action="store_true")
    args = parser.parse_args()
    checkout = (args.source or Path(os.environ.get("T5DR_SOURCE", ROOT.parent / "padreader"))).resolve()
    if args.check and not args.source and not checkout.is_dir():
        check()
        return
    if args.record_launcher:
        record_launcher(checkout)
    files = generate(checkout)
    if not args.check:
        OUT.mkdir(parents=True, exist_ok=True)
        if not args.record_launcher:
            for name, _, _, data in launcher_files(checkout):
                target = LAUNCHER / name
                target.parent.mkdir(exist_ok=True, parents=True)
                target.write_bytes(data.encode("utf-8"))
        for name, data in files.items():
            (OUT / name).write_bytes(data.encode("utf-8"))
    check(files)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
