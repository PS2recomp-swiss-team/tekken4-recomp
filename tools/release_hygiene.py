"""Release hygiene scan and inventory diff for the T4 folder of a release (maintainer tool, never shipped).

  python -I -B tools/release_hygiene.py scan <stage folder | zip> [--terms FILE] [--prefix T4/] [--lines] [--show]
  python -I -B tools/release_hygiene.py inventory --old <folder | zip> --new <folder | zip> [--prefix T4/]

scan reads our own text files of the T4 part. Not read: python/, toolchain/, bin/, LICENSES/, source/fetch/ (other
people's programs and licence texts). Inside source/ps2recomp/ (the vendored upstream tree) only the private terms
and private addresses are checked. Failing rules:

  mail          a mail address
  private-ip    an address of 10/8, 172.16/12, 192.168/16, 100.64/10
  work-path     a drive path into a user or work folder (X:\\Users\\, t4-night, night-1205, tekken4-, T5DROnline)
  internal-doc  an internal document present as a file or named in a text
  term          a line of the terms file (private names, tool names); the tool holds no name itself
  allow-count   an allow entry with "max: N" matched more than N findings

Note only (never a failure): a docs/<name>.md named in a text that is not in the scanned tree.

Terms file (private, never in the repository): one term per line, '#' starts a comment. Reviewed exceptions:
  <term> | allow: <glob> [| max: N]        that term is allowed in paths matching the glob
  rule:<id> | allow: <glob> [| max: N]     findings of rule <id> are allowed in paths matching the glob
Globs match the path inside the T4 part with '/' separators (fnmatch). An allow line also declares its term.
Output names files, rules and counts. Matched text (a name, an address) is printed only with --show.
Exit code: 0 pass (notes allowed), 1 a failing finding outside the allow entries, 2 a usage or input error.
"""
import argparse
import fnmatch
import json
import os
import re
import sys
import zipfile
import zlib
from collections import Counter, defaultdict

SKIP_TOP = ("python/", "toolchain/", "bin/", "LICENSES/", "source/fetch/")
LIMITED = ("source/ps2recomp/",)            # vendored upstream tree: terms and private addresses only
LIMITED_RULES = ("term", "private-ip")
RULES = ("mail", "private-ip", "work-path", "internal-doc", "term", "allow-count")

MAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
IPV4 = re.compile(r"(?<![\d.])(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?!\.?\d)")
WORK_PATH = re.compile(
    r"(?i)(?<![A-Za-z])(?:[A-Z]:[\\/]{1,2}|/[a-z]/)"
    r"(?:Users[\\/]|[^\s\"'<>|*?]*?(?:t4-night|night-1205|tekken4-|T5DROnline))")
INTERNAL_TEXT = (
    re.compile(r"HANDOFF_|REVIEW_|NETPLAY_CHECK_|TEST_ONLINE_DE|COPIED_FROM_T5DR"),
    re.compile(r"(?i)(?<![\w-])(?:status|sessions|project_map)\.md\b"),
    re.compile(r"(?i)\bdocs[\\/]{1,2}ai(?:[\\/]|\b)"),
)
INTERNAL_FILE = re.compile(r"(?i)^(?:HANDOFF_.*|REVIEW_.*|NETPLAY_CHECK_.*|TEST_ONLINE_DE.*|COPIED_FROM_T5DR.*"
                           r"|status\.md|SESSIONS\.md|PROJECT_MAP\.md)$")
DOC_REF = re.compile(r"(?<![\w.-])docs[\\/]{1,2}((?:[\w.+-]+[\\/]{1,2})*[\w.+-]+\.md)\b")
BINARY_PROBE = 8192


def private_ip(a, b, c, d):
    if max(a, b, c, d) > 255:
        return False
    return a == 10 or a == 192 and b == 168 or a == 172 and 16 <= b <= 31 or a == 100 and 64 <= b <= 127


class Allow:
    def __init__(self, line_no, kind, key, glob, limit):
        self.line_no, self.kind, self.key, self.glob, self.limit = line_no, kind, key, glob, limit
        self.hits = 0
        self.files = Counter()

    def matches(self, rule, term_index, path):
        if self.kind == "rule" and rule != self.key:
            return False
        if self.kind == "term" and (rule != "term" or term_index != self.key):
            return False
        return fnmatch.fnmatchcase(path, self.glob)

    def label(self):
        what = "rule:" + self.key if self.kind == "rule" else "term#%d" % (self.key + 1)
        limit = "" if self.limit is None else " | max: %d" % self.limit
        return "line %d: %s | allow: %s%s" % (self.line_no, what, self.glob, limit)


def load_terms(path):
    """Terms file -> (terms, allows). Terms are numbered in order of first appearance (term#1, term#2 ...)."""
    terms, allows = [], []
    with open(path, encoding="utf-8") as f:
        lines = f.read().splitlines()
    for no, raw in enumerate(lines, 1):
        line = raw.split(" #", 1)[0] if not raw.lstrip().startswith("#") else ""
        line = line.strip()
        if not line:
            continue
        parts = [p.strip() for p in line.split("|")]
        head, glob, limit = parts[0], None, None
        for p in parts[1:]:
            key, _, value = p.partition(":")
            key, value = key.strip().lower(), value.strip()
            if key == "allow" and value:
                glob = value
            elif key == "max" and value.isdigit():
                limit = int(value)
            else:
                raise ValueError("%s:%d: unknown field %r (use 'allow: <glob>' or 'max: N')" % (path, no, key))
        if head.lower().startswith("rule:"):
            rule = head[5:].strip()
            if rule not in RULES or rule == "allow-count":
                raise ValueError("%s:%d: unknown rule %r" % (path, no, rule))
            if glob is None:
                raise ValueError("%s:%d: a rule line needs 'allow: <glob>'" % (path, no))
            allows.append(Allow(no, "rule", rule, glob, limit))
            continue
        if not head:
            raise ValueError("%s:%d: empty term" % (path, no))
        key = head.lower()
        if key not in [t.lower() for t in terms]:
            terms.append(head)
        if glob is not None:
            allows.append(Allow(no, "term", [t.lower() for t in terms].index(key), glob, limit))
        elif limit is not None:
            raise ValueError("%s:%d: 'max' needs 'allow'" % (path, no))
    return terms, allows


def read_file(path):
    with open(path, "rb") as f:
        return f.read()


def entries(src, prefix):
    """Yield (path inside the part, reader) for every file of a folder or a zip, optionally under `prefix`."""
    prefix = (prefix or "").replace("\\", "/")
    if prefix and not prefix.endswith("/"):
        prefix += "/"
    if os.path.isdir(src):
        base = os.path.join(src, prefix) if prefix else src
        if not os.path.isdir(base):
            raise ValueError("no folder %s in %s" % (prefix, src))
        for d, dirs, files in os.walk(base):
            dirs.sort()
            for name in sorted(files):
                full = os.path.join(d, name)
                rel = os.path.relpath(full, base).replace("\\", "/")
                yield rel, os.path.getsize(full), (lambda full=full: read_file(full)), None
    elif zipfile.is_zipfile(src):
        with zipfile.ZipFile(src) as z:
            found = False
            for info in z.infolist():
                name = info.filename.replace("\\", "/")
                if info.is_dir() or (prefix and not name.startswith(prefix)):
                    continue
                found = True
                rel = name[len(prefix):]
                yield rel, info.file_size, (lambda info=info: z.read(info)), info.CRC
            if prefix and not found:
                raise ValueError("no entries under %s in %s" % (prefix, src))
    else:
        raise ValueError("not a folder or a zip: " + src)


def area(path):
    if path.startswith(SKIP_TOP):
        return "skip"
    if path.startswith(LIMITED):
        return "limited"
    return "full"


def scan(src, terms=(), allows=(), prefix=None):
    """Scan a folder or zip. Returns a dict with findings, notes, allow results and counters."""
    term_res = [re.compile(re.escape(t), re.IGNORECASE) for t in terms]
    findings, notes = [], []
    doc_refs = []                            # (path, line, ref) to check once every path is known
    present = set()
    counts = Counter()

    def add(path, line, rule, value, term_index=None):
        findings.append({"path": path, "line": line, "rule": rule, "value": value, "term": term_index})

    for path, size, read, _ in entries(src, prefix):
        present.add(path)
        where = area(path)
        if where == "skip":
            counts["skipped"] += 1
            continue
        rules = RULES if where == "full" else LIMITED_RULES
        base = path.rsplit("/", 1)[-1]
        if "internal-doc" in rules and (INTERNAL_FILE.match(base) or path.startswith("docs/ai/")):
            add(path, 0, "internal-doc", path)
        for i, rx in enumerate(term_res):
            for m in rx.finditer(path):
                add(path, 0, "term", m.group(0), i)
        data = read()
        if b"\0" in data[:BINARY_PROBE]:
            counts["binary"] += 1
            continue
        counts["text"] += 1
        text = data.decode("utf-8", "replace")
        for no, line in enumerate(text.splitlines(), 1):
            if "mail" in rules:
                for m in MAIL.finditer(line):
                    add(path, no, "mail", m.group(0))
            if "private-ip" in rules:
                for m in IPV4.finditer(line):
                    if private_ip(*(int(g) for g in m.groups())):
                        add(path, no, "private-ip", m.group(0))
            if "work-path" in rules:
                for m in WORK_PATH.finditer(line):
                    add(path, no, "work-path", m.group(0))
            if "internal-doc" in rules:
                seen = set()
                for rx in INTERNAL_TEXT:
                    for m in rx.finditer(line):
                        if m.start() not in seen:
                            seen.add(m.start())
                            add(path, no, "internal-doc", m.group(0))
            for i, rx in enumerate(term_res):
                for m in rx.finditer(line):
                    add(path, no, "term", m.group(0), i)
            if where == "full":
                for m in DOC_REF.finditer(line):
                    doc_refs.append((path, no, "docs/" + re.sub(r"[\\/]+", "/", m.group(1))))
    for path, no, ref in doc_refs:
        if ref not in present:
            notes.append({"path": path, "line": no, "rule": "missing-doc", "value": ref})
    failing = []
    for f in findings:
        allow = next((a for a in allows if a.matches(f["rule"], f["term"], f["path"])), None)
        if allow is None:
            failing.append(f)
        else:
            allow.hits += 1
            allow.files[f["path"]] += 1
            f["allow"] = allow.line_no
    for a in allows:
        if a.limit is not None and a.hits > a.limit:
            failing.append({"path": a.glob, "line": a.line_no, "rule": "allow-count",
                            "value": "%d hits, max %d" % (a.hits, a.limit), "term": None})
    return {"findings": findings, "failing": failing, "notes": notes, "allows": list(allows), "counts": counts,
            "terms": len(terms)}


def describe(f, show):
    what = f["rule"] if f["term"] is None else "term#%d" % (f["term"] + 1)
    if f["rule"] == "allow-count" or show:
        what += " " + repr(f["value"])
    return what


def print_scan(result, lines=False, show=False, out=None):
    out = out or sys.stdout
    c = result["counts"]
    out.write("Scanned %d text files (%d binary, %d in skipped folders), %d terms.\n"
              % (c["text"], c["binary"], c["skipped"], result["terms"]))
    by_file = defaultdict(list)
    for f in result["failing"]:
        by_file[f["path"]].append(f)
    out.write("FAILING: %d findings in %d files\n" % (len(result["failing"]), len(by_file)))
    for path in sorted(by_file):
        group = Counter(describe(f, False) if f["rule"] != "allow-count" else "allow-count" for f in by_file[path])
        out.write("  %s: %s\n" % (path, ", ".join("%s %d" % kv for kv in sorted(group.items()))))
        if lines or show:
            for f in sorted(by_file[path], key=lambda f: f["line"]):
                out.write("    line %d: %s\n" % (f["line"], describe(f, show)))
    out.write("ALLOWED (reviewed entries of the terms file):\n")
    if not result["allows"]:
        out.write("  none\n")
    for a in result["allows"]:
        files = ", ".join("%s %d" % kv for kv in sorted(a.files.items()))
        out.write("  %s -> %d hits in %d files%s\n" % (a.label(), a.hits, len(a.files),
                                                       (": " + files) if files and (lines or len(a.files) <= 6) else ""))
    notes = defaultdict(list)
    for n in result["notes"]:
        notes[n["path"]].append(n)
    out.write("NOTES (not failures): %d docs named but not in the tree, in %d files\n" % (len(result["notes"]), len(notes)))
    for path in sorted(notes):
        refs = Counter(n["value"] for n in notes[path])
        out.write("  %s: %s\n" % (path, ", ".join("%s %d" % kv for kv in sorted(refs.items()))))
    out.write("RESULT: %s\n" % ("FAIL" if result["failing"] else "PASS"))


def scan_json(result, show=False):
    def clean(f):
        d = {k: f[k] for k in ("path", "line", "rule")}
        if f.get("term") is not None:
            d["term"] = f["term"] + 1
        if show or f["rule"] in ("allow-count", "missing-doc"):
            d["value"] = f["value"]
        if "allow" in f:
            d["allow_line"] = f["allow"]
        return d
    return {"result": "FAIL" if result["failing"] else "PASS",
            "counts": dict(result["counts"]),
            "failing": [clean(f) for f in result["failing"]],
            "allowed": [clean(f) for f in result["findings"] if "allow" in f],
            "allows": [{"line": a.line_no, "kind": a.kind, "glob": a.glob, "max": a.limit, "hits": a.hits,
                        "files": dict(a.files)} for a in result["allows"]],
            "notes": [clean(n | {"term": None}) for n in result["notes"]]}


def listing(src, prefix):
    """path -> (size, crc32) of every file."""
    out = {}
    for path, size, read, crc in entries(src, prefix):
        if crc is None:
            crc = zlib.crc32(read()) & 0xFFFFFFFF
        out[path] = (size, crc)
    return out


def top(path, depth):
    parts = path.split("/")
    return "/".join(parts[:depth]) + "/" if len(parts) > depth else "(top)"


def inventory(old_src, new_src, old_prefix=None, new_prefix=None, depth=1):
    old, new = listing(old_src, old_prefix), listing(new_src, new_prefix)
    groups = defaultdict(lambda: {"old_files": 0, "old_bytes": 0, "new_files": 0, "new_bytes": 0,
                                  "added": [], "removed": [], "changed": []})
    for path, (size, _) in old.items():
        g = groups[top(path, depth)]
        g["old_files"] += 1
        g["old_bytes"] += size
        if path not in new:
            g["removed"].append((path, size))
    for path, (size, crc) in new.items():
        g = groups[top(path, depth)]
        g["new_files"] += 1
        g["new_bytes"] += size
        if path not in old:
            g["added"].append((path, size))
        elif old[path] != (size, crc):
            g["changed"].append((path, old[path][0], size))
    return dict(groups)


def mb(n):
    return "%.2f MB" % (n / 1e6)


def print_inventory(groups, list_files=False, out=None):
    out = out or sys.stdout
    tot = Counter()
    out.write("%-24s %7s %12s %7s %12s %7s %7s %7s\n"
              % ("folder", "old", "old size", "new", "new size", "added", "removed", "changed"))
    for name in sorted(groups):
        g = groups[name]
        out.write("%-24s %7d %12s %7d %12s %7d %7d %7d\n"
                  % (name, g["old_files"], mb(g["old_bytes"]), g["new_files"], mb(g["new_bytes"]),
                     len(g["added"]), len(g["removed"]), len(g["changed"])))
        for k in ("old_files", "old_bytes", "new_files", "new_bytes"):
            tot[k] += g[k]
        for k in ("added", "removed", "changed"):
            tot[k] += len(g[k])
    out.write("%-24s %7d %12s %7d %12s %7d %7d %7d\n"
              % ("TOTAL", tot["old_files"], mb(tot["old_bytes"]), tot["new_files"], mb(tot["new_bytes"]),
                 tot["added"], tot["removed"], tot["changed"]))
    for name in sorted(groups):
        g = groups[name]
        added, removed = sum(s for _, s in g["added"]), sum(s for _, s in g["removed"])
        delta = sum(n - o for _, o, n in g["changed"])
        if g["added"] or g["removed"] or g["changed"]:
            out.write("%s: added %d (%s), removed %d (%s), changed %d (%+d bytes)\n"
                      % (name, len(g["added"]), mb(added), len(g["removed"]), mb(removed), len(g["changed"]), delta))
        if list_files:
            for p, s in sorted(g["added"]):
                out.write("  + %s (%d)\n" % (p, s))
            for p, s in sorted(g["removed"]):
                out.write("  - %s (%d)\n" % (p, s))
            for p, o, n in sorted(g["changed"]):
                out.write("  ~ %s (%d -> %d)\n" % (p, o, n))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan", help="hygiene scan of a stage folder or zip")
    s.add_argument("src")
    s.add_argument("--terms", help="private terms file with reviewed allow entries")
    s.add_argument("--prefix", help="only the part under this folder of the folder or zip, e.g. T4/")
    s.add_argument("--lines", action="store_true", help="also print the line numbers of each failing finding")
    s.add_argument("--show", action="store_true", help="also print the matched text (names, addresses): local use only")
    s.add_argument("--json", help="write the result as JSON to this file (matched text only with --show)")
    i = sub.add_parser("inventory", help="added, removed, changed files by top folder")
    i.add_argument("--old", required=True)
    i.add_argument("--new", required=True)
    i.add_argument("--prefix", help="prefix for both sides, e.g. T4/")
    i.add_argument("--old-prefix")
    i.add_argument("--new-prefix")
    i.add_argument("--depth", type=int, default=1, help="folder levels to group by (default 1)")
    i.add_argument("--list", action="store_true", help="also list every added, removed and changed file")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "scan":
            terms, allows = load_terms(a.terms) if a.terms else ([], [])
            result = scan(a.src, terms, allows, a.prefix)
            print_scan(result, a.lines, a.show)
            if a.json:
                with open(a.json, "w", encoding="utf-8") as f:
                    json.dump(scan_json(result, a.show), f, indent=1)
            return 1 if result["failing"] else 0
        groups = inventory(a.old, a.new, a.old_prefix or a.prefix, a.new_prefix or a.prefix, max(1, a.depth))
        print_inventory(groups, a.list)
        return 0
    except (OSError, ValueError, zipfile.BadZipFile) as e:
        sys.stderr.write("release_hygiene: %s\n" % e)
        return 2


if __name__ == "__main__":
    sys.exit(main())
