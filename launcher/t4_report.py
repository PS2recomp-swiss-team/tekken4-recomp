"""Small, local problem report: selected text logs only, with common privacy scrubbing.

No game files, saves, screenshots, environment dump or network access. Can also be
used from a shell: python launcher/t4_report.py --output <report.zip>.
"""
import argparse
from pathlib import Path
import re
import stat
import zipfile


ROOT = Path(__file__).resolve().parent.parent
# save/ is the game's working folder in a lobby match: the game writes net.log and rb_frames.log there (Play by IP
# keeps its own under logs/net). Neither holds a player name; scrub_text takes the addresses out.
LOG_FILES = ("logs/launcher/last_run.log", "logs/launcher/previous_run.log", "logs/build_game.log",
             "save/net.log", "save/rb_frames.log")
MAX_LOG_BYTES = 64 * 1024 * 1024


def scrub_text(text):
    """The same rules apply to every included text log and the report summary."""
    safe = []
    for line in text.splitlines():
        if len(line) > 16384 or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", line):
            continue
        if re.search(r"PRIVATE KEY|(?:TEKKEN4_NET_KEY|\b(?:password|secret|token|api[_-]?key|access[_-]?token|authorization))\b[\"']?\s*[:=]", line, re.I):
            safe.append("[diagnostic record omitted: credential-like content]")
            continue
        line = re.sub(r"(?:\b[a-z]:[\\/]|\\\\)[^\"<>|]*", "[path]", line, flags=re.I)
        line = re.sub(r"/(?:home|users)/[^\"<>|]*", "[path]", line, flags=re.I)
        line = re.sub(r"\b(?:https?|wss?|udp|tcp)://[^\s\"<>]*", "[endpoint]", line, flags=re.I)
        line = re.sub(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?(?![\w.])", "[address]", line)
        line = re.sub(r"(?<![\w:])(?:[0-9a-f]{0,4}:){2,}[0-9a-f:.%]+", "[address]", line, flags=re.I)
        line = re.sub(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", "[email]", line, flags=re.I)
        safe.append(line)
    return "\n".join(safe) + ("\n" if safe else "")


def source_path(root, name):
    """Where the log `name` is on disk. A source checkout keeps save/ in launcher/ (t4core.SAVE_DIR)."""
    path = Path(root) / name
    if name.startswith("save/") and not path.is_file() and (Path(root) / "launcher" / name).is_file():
        return Path(root) / "launcher" / name
    return path


def _no_links(path):
    for item in (path, *path.parents):
        if item.exists() and (item.is_symlink() or
                              getattr(item.lstat(), "st_file_attributes", 0) &
                              getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)):
            raise ValueError("Links/reparse points are not report sources.")


def create_report(output, root=None, *, selected=None, note="", include_index=False):
    """Write a new zip; return its path. A missing log is stated, never invented."""
    root = Path(root or ROOT).absolute()
    output = Path(output).absolute()
    _no_links(root)
    _no_links(output.parent)
    entries = {}
    notes = []
    if note.strip():
        entries["note.txt"] = scrub_text(note[:2000])
    for name in LOG_FILES:
        if selected is not None and not selected.get(name, False):
            continue
        path = source_path(root, name)
        _no_links(path)
        if not path.is_file():
            notes.append(name + ": not found.")
            continue
        if path.stat().st_size > MAX_LOG_BYTES:
            notes.append(name + ": omitted (over 64 MiB).")
            continue
        entries[name] = scrub_text(path.read_text(encoding="utf-8", errors="replace"))
    # Import by file location as well as ordinary import: external launchers can
    # load t4core under a generated name without adding this folder to sys.path.
    import importlib.util
    spec = importlib.util.spec_from_file_location("_t4_report_core", Path(__file__).with_name("t4core.py"))
    core = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(core)
    core.check_output_path(output)
    performance = core.fight_performance(entries.get("logs/launcher/last_run.log", "").splitlines())
    entries["report.txt"] = scrub_text("Tekken 4 problem report\n" + core.fight_performance_sentence(performance) +
                                     "\nSelected text logs only; paths and addresses are redacted.\n" + "\n".join(notes))
    # Exclusive creation prevents silently overwriting another report or a log.
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        # The shared upload format includes an index of the cleaned members.
        # Only the fixed archive names go here, never the source paths.
        if include_index:
            archive.writestr("contents.txt", "Tekken 4 problem report\n\n" + "\n".join(entries) + "\n")
        for name, text in entries.items():
            archive.writestr(name, text.encode("utf-8"))
    return str(output)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Save a local Tekken 4 problem report with private paths removed.")
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    try:
        print(create_report(args.output))
    except (OSError, ValueError) as error:
        parser.exit(1, "Could not save the problem report: %s\n" % error)


if __name__ == "__main__":
    main()
