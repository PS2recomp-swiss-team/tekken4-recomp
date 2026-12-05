"""release_hygiene.py: every rule, the skipped and limited folders, both kinds of allow entries, notes, inventory."""
import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import release_hygiene as rh

# Synthetic terms only: the tool and its test hold no real person's name.
NAME = "Zorblax"
TOOL = "Quuxbot"


def write_tree(root, files):
    for rel, data in files.items():
        p = Path(root) / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))


def write_zip(path, files, prefix=""):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for rel, data in files.items():
            z.writestr(prefix + rel, data)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def tree(self, files, name="T4"):
        root = self.dir / name
        write_tree(root, files)
        return str(root)

    def terms(self, text):
        p = self.dir / "terms.txt"
        p.write_text(text, encoding="utf-8")
        return rh.load_terms(str(p))

    def rules(self, result, failing=True):
        return sorted((f["path"], f["rule"]) for f in result["failing" if failing else "findings"])


class Rules(Base):
    def test_mail(self):
        r = rh.scan(self.tree({"docs/A.md": "write to someone@example.org please\n@staticmethod\n"}))
        self.assertEqual(self.rules(r), [("docs/A.md", "mail")])
        self.assertEqual(r["failing"][0]["line"], 1)

    def test_private_ip_ranges(self):
        text = ("a 10.1.2.3\nb 172.16.0.1\nc 172.31.255.255\nd 192.168.1.20\ne 100.64.0.1\nf 100.127.1.1\n"
                "# not private or not an address:\n172.15.0.1 172.32.0.1 100.63.0.1 100.128.0.1 8.8.8.8 127.0.0.1\n"
                "SDK 10.0.19041.0 and CRT 14.44.17.14 and v1.10.1.2.3 and 10.300.1.1\n")
        r = rh.scan(self.tree({"docs/ROLLBACK.md": text}))
        self.assertEqual([f["line"] for f in r["failing"]], [1, 2, 3, 4, 5, 6])
        self.assertTrue(all(f["rule"] == "private-ip" for f in r["failing"]))

    def test_work_path(self):
        text = ("C:\\Users\\someone\\Desktop\nD:/t4-night/w016/perf016\n/d/night-1205/t4\nD:\\tekken4-fork-net2\n"
                "\"E:\\\\T5DROnline\\\\build\"\n"
                "fine: C:\\Windows\\System32 and tools\\build_game.py and https://example.org/tekken4-x\n")
        r = rh.scan(self.tree({"docs/NETPLAY_FPS.md": text}))
        self.assertEqual([(f["line"], f["rule"]) for f in r["failing"]],
                         [(1, "work-path"), (2, "work-path"), (3, "work-path"), (4, "work-path"), (5, "work-path")])

    def test_internal_doc_as_file(self):
        files = {"docs/HANDOFF_X.md": "x\n", "docs/REVIEW_Y.md": "x\n", "docs/status.md": "x\n",
                 "docs/SESSIONS.md": "x\n", "docs/PROJECT_MAP.md": "x\n", "docs/NETPLAY_CHECK_Z.md": "x\n",
                 "TEST_ONLINE_DE.txt": "x\n", "launcher/COPIED_FROM_T5DR.txt": "x\n", "docs/ai/log.md": "x\n",
                 "docs/KNOWN_ISSUES.md": "x\n"}
        r = rh.scan(self.tree(files))
        hit = sorted(f["path"] for f in r["failing"])
        self.assertEqual(hit, sorted(p for p in files if p != "docs/KNOWN_ISSUES.md"))
        self.assertTrue(all(f["rule"] == "internal-doc" and f["line"] == 0 for f in r["failing"]))

    def test_internal_doc_named_in_text(self):
        text = ("see docs/HANDOFF_ME.md\nREVIEW_THEM\nstatus.md\nsee SESSIONS.md and PROJECT_MAP.md\nNETPLAY_CHECK_A\n"
                "TEST_ONLINE_DE.txt\nCOPIED_FROM_T5DR.txt\ndocs\\ai\\notes\nnot: my_status.md, status_md, docs/air.md\n")
        r = rh.scan(self.tree({"README.md": text}))
        lines = [f["line"] for f in r["failing"] if f["rule"] == "internal-doc"]
        self.assertEqual(lines, [1, 2, 3, 4, 4, 5, 6, 7, 8])

    def test_terms_case_insensitive_in_text_and_path(self):
        terms, allows = self.terms("# private names\n%s\n%s  # a tool name\n" % (NAME, TOOL))
        self.assertEqual(terms, [NAME, TOOL])
        r = rh.scan(self.tree({"docs/A.md": "made with %s\n%s said hi\n" % (TOOL.lower(), NAME.upper()),
                               "tools/%s_notes.py" % NAME.lower(): "x = 1\n"}), terms, allows)
        got = sorted((f["path"], f["line"], f["term"]) for f in r["failing"])
        self.assertEqual(got, [("docs/A.md", 1, 1), ("docs/A.md", 2, 0), ("tools/%s_notes.py" % NAME.lower(), 0, 0)])

    def test_binary_files_are_not_read(self):
        r = rh.scan(self.tree({"tools/gamedll/x.bin": b"MZ\0\0someone@example.org 192.168.0.1"}))
        self.assertEqual(r["failing"], [])
        self.assertEqual(r["counts"]["binary"], 1)


class Exemptions(Base):
    BAD = "a@example.org 192.168.0.7 C:\\Users\\x status.md %s\n" % NAME

    def test_skipped_folders_are_not_read(self):
        files = {p + "/x.txt": self.BAD for p in ("python/Lib", "toolchain/llvm", "bin/runtime", "LICENSES",
                                                     "source/fetch/raylib")}
        terms, allows = self.terms(NAME + "\n")
        r = rh.scan(self.tree(files), terms, allows)
        self.assertEqual(r["findings"], [])
        self.assertEqual(r["counts"]["skipped"], 5)

    def test_skip_is_by_top_folder_only(self):
        r = rh.scan(self.tree({"docs/python/x.md": "a@example.org\n", "tools/bin/y.txt": "a@example.org\n"}))
        self.assertEqual(len(r["failing"]), 2)

    def test_vendored_tree_only_terms_and_private_addresses(self):
        terms, allows = self.terms(NAME + "\n")
        r = rh.scan(self.tree({"source/ps2recomp/src/a.cpp": self.BAD, "source/ps2recomp/docs/status.md": "x\n",
                               "source/ps2recomp/REVIEW_x.md": "docs/MISSING.md\n"}), terms, allows)
        self.assertEqual(sorted(f["rule"] for f in r["failing"]), ["private-ip", "term"])
        self.assertEqual(r["notes"], [])


class AllowEntries(Base):
    def test_term_allow_by_glob(self):
        terms, allows = self.terms("%s | allow: patches/*.patch\n" % TOOL)
        r = rh.scan(self.tree({"patches/01-a.patch": "Co-authored-by: %s\n%s\n" % (TOOL, TOOL),
                               "docs/A.md": "%s\n" % TOOL}), terms, allows)
        self.assertEqual(self.rules(r), [("docs/A.md", "term")])
        self.assertEqual(allows[0].hits, 2)
        self.assertEqual(dict(allows[0].files), {"patches/01-a.patch": 2})

    def test_term_allow_does_not_cover_other_terms_or_rules(self):
        terms, allows = self.terms("%s\n%s | allow: patches/*.patch\n" % (NAME, TOOL))
        r = rh.scan(self.tree({"patches/01-a.patch": "%s %s x@example.org\n" % (NAME, TOOL)}), terms, allows)
        self.assertEqual(sorted((f["rule"], f["term"]) for f in r["failing"]), [("mail", None), ("term", 0)])

    def test_rule_allow_by_glob(self):
        terms, allows = self.terms("rule:mail | allow: patches/*.patch\nrule:work-path | allow: tools/one.cmd\n")
        self.assertEqual(terms, [])
        r = rh.scan(self.tree({"patches/01-a.patch": "From: X <x@example.org>\n",
                               "tools/one.cmd": "D:\\t4-night\\a\n", "tools/two.cmd": "D:\\t4-night\\a\n",
                               "docs/A.md": "y@example.org\n"}), terms, allows)
        self.assertEqual(self.rules(r), [("docs/A.md", "mail"), ("tools/two.cmd", "work-path")])
        self.assertEqual([a.hits for a in allows], [1, 1])

    def test_max_count_fails_when_exceeded(self):
        terms, allows = self.terms("%s | allow: tools/b.cmd | max: 1\n" % TOOL)
        root = self.tree({"tools/b.cmd": "if %s\n" % TOOL})
        self.assertEqual(rh.scan(root, terms, allows)["failing"], [])
        terms, allows = self.terms("%s | allow: tools/b.cmd | max: 1\n" % TOOL)
        write_tree(root, {"tools/b.cmd": "rem %s\nif %s\n" % (TOOL, TOOL)})
        r = rh.scan(root, terms, allows)
        self.assertEqual([f["rule"] for f in r["failing"]], ["allow-count"])

    def test_terms_file_errors(self):
        for bad in ("rule:nope | allow: *\n", "rule:mail\n", "%s | deny: x\n" % NAME, "%s | max: 3\n" % NAME,
                    "rule:allow-count | allow: *\n"):
            with self.assertRaises(ValueError, msg=bad):
                self.terms(bad)

    def test_comments_and_duplicate_terms(self):
        terms, allows = self.terms("# header\n\n%s  # reason\n%s | allow: patches/* # reviewed\n" % (NAME, NAME.lower()))
        self.assertEqual(terms, [NAME])
        self.assertEqual((allows[0].key, allows[0].glob), (0, "patches/*"))


class Notes(Base):
    def test_missing_doc_is_a_note_not_a_failure(self):
        root = self.tree({"README.md": "see docs/KNOWN_ISSUES.md and docs\\GONE.md and docs/rollback/x.md\n",
                          "docs/KNOWN_ISSUES.md": "x\n"})
        r = rh.scan(root)
        self.assertEqual(r["failing"], [])
        self.assertEqual(sorted(n["value"] for n in r["notes"]), ["docs/GONE.md", "docs/rollback/x.md"])
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(rh.main(["scan", root]), 0)
        self.assertIn("NOTES (not failures): 2", out.getvalue())
        self.assertIn("RESULT: PASS", out.getvalue())


class ZipsAndPrefix(Base):
    FILES = {"docs/A.md": "x@example.org\n", "python/Lib/a.py": "y@example.org\n", "docs/status.md": "x\n"}

    def test_zip_with_prefix_equals_folder(self):
        folder = rh.scan(self.tree(self.FILES))
        z = self.dir / "bundle.zip"
        write_zip(z, self.FILES, "T4/")
        with zipfile.ZipFile(z, "a") as zz:
            zz.writestr("OpenRecomp-FGC/x.txt", "z@example.org\n")
        zipped = rh.scan(str(z), prefix="T4/")
        self.assertEqual(self.rules(folder), self.rules(zipped))
        # No prefix: the whole zip, so T4/python/ is no longer a skipped top folder and OpenRecomp-FGC/ is read too.
        self.assertEqual(len(rh.scan(str(z))["failing"]), len(folder["failing"]) + 2)

    def test_folder_prefix_and_missing_prefix(self):
        self.tree(self.FILES, "pkg/T4")
        self.assertEqual(len(rh.scan(str(self.dir / "pkg"), prefix="T4")["failing"]), 2)
        err = io.StringIO()
        with redirect_stderr(err), redirect_stdout(io.StringIO()):
            self.assertEqual(rh.main(["scan", str(self.dir / "pkg"), "--prefix", "NOPE/"]), 2)
            self.assertEqual(rh.main(["scan", str(self.dir / "nothing-here")]), 2)


class Output(Base):
    def test_cli_exit_codes_and_no_matched_text_by_default(self):
        terms_file = self.dir / "terms.txt"
        terms_file.write_text("%s\n%s | allow: patches/*\nrule:mail | allow: patches/*\n" % (NAME, TOOL), encoding="utf-8")
        root = self.tree({"docs/A.md": "%s at 192.168.1.20\n" % NAME, "patches/01.patch": "%s a@example.org\n" % TOOL})
        out = io.StringIO()
        with redirect_stdout(out):
            code = rh.main(["scan", root, "--terms", str(terms_file), "--lines", "--json", str(self.dir / "r.json")])
        text = out.getvalue()
        self.assertEqual(code, 1)
        for secret in (NAME, TOOL, "192.168.1.20", "a@example.org"):
            self.assertNotIn(secret, text)
            self.assertNotIn(secret, (self.dir / "r.json").read_text(encoding="utf-8"))
        self.assertIn("docs/A.md: private-ip 1, term#1 1", text)
        self.assertIn("line 2: term#2 | allow: patches/* -> 1 hits", text)
        self.assertIn("line 3: rule:mail | allow: patches/* -> 1 hits", text)
        data = json.loads((self.dir / "r.json").read_text(encoding="utf-8"))
        self.assertEqual(data["result"], "FAIL")
        self.assertEqual(len(data["allowed"]), 2)
        out = io.StringIO()
        with redirect_stdout(out):
            rh.main(["scan", root, "--terms", str(terms_file), "--show"])
        self.assertIn(NAME, out.getvalue())

    def test_clean_tree_passes(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(rh.main(["scan", self.tree({"README.md": "Tekken 4 recomp.\n"})]), 0)
        self.assertIn("FAILING: 0 findings", out.getvalue())


class Inventory(Base):
    def test_added_removed_changed_by_top_folder(self):
        old = {"docs/A.md": "a\n", "docs/OLD.md": "old\n", "tools/x.py": "1\n", "README.md": "r\n"}
        new = {"docs/A.md": "a\n", "docs/NEW.md": "new!\n", "tools/x.py": "2\n", "README.md": "r\n",
               "Tekken4.cmd": "@echo off\n"}
        old_zip = self.dir / "old.zip"
        write_zip(old_zip, old, "T4/")
        g = rh.inventory(str(old_zip), self.tree(new, "new"), old_prefix="T4/")
        self.assertEqual([p for p, _ in g["docs/"]["added"]], ["docs/NEW.md"])
        self.assertEqual([p for p, _ in g["docs/"]["removed"]], ["docs/OLD.md"])
        self.assertEqual([p for p, _, _ in g["tools/"]["changed"]], ["tools/x.py"])
        self.assertEqual([p for p, _ in g["(top)"]["added"]], ["Tekken4.cmd"])
        self.assertEqual((g["docs/"]["old_files"], g["docs/"]["new_files"], g["docs/"]["new_bytes"]), (2, 2, 7))
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(rh.main(["inventory", "--old", str(old_zip), "--old-prefix", "T4/",
                                      "--new", str(self.dir / "new"), "--list"]), 0)
        self.assertIn("+ docs/NEW.md (5)", out.getvalue())
        self.assertIn("- docs/OLD.md (4)", out.getvalue())
        self.assertIn("~ tools/x.py (2 -> 2)", out.getvalue())

    def test_same_content_folder_and_zip_have_no_changes(self):
        files = {"a/b.txt": "x" * 100, "c.txt": b"\0\1\2"}
        z = self.dir / "same.zip"
        write_zip(z, files)
        g = rh.inventory(self.tree(files, "same"), str(z))
        self.assertTrue(all(not v["added"] and not v["removed"] and not v["changed"] for v in g.values()))

    def test_depth(self):
        g = rh.inventory(self.tree({"source/ps2recomp/a.h": "1"}, "o"), self.tree({"source/fetch/b.h": "2"}, "n"), depth=2)
        self.assertEqual(sorted(g), ["source/fetch/", "source/ps2recomp/"])


class OwnShippedFiles(Base):
    """The repo's own files on the stage lists (package_release.own_files) carry no internal-doc name, work path or
    private address: the same rules gate G6 runs on a stage, without the private terms file."""

    def test_own_files_pass_the_structural_rules(self):
        import shutil
        import package_release
        root = Path(__file__).resolve().parent.parent
        notes = sorted((root / "docs").glob("RELEASE_NOTES_*.md"))
        self.assertTrue(notes, "no release notes in docs")
        version = notes[-1].stem[len("RELEASE_NOTES_"):]
        view = self.dir / "T4"
        for src, dst in package_release.own_files(root, version):
            target = view / dst
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, target)
        result = rh.scan(str(view))
        bad = [(f["path"], f["line"], f["rule"]) for f in result["failing"]
               if f["rule"] in ("internal-doc", "work-path", "private-ip")]
        self.assertEqual(bad, [])


class NoBuiltInTerms(Base):
    def test_without_a_terms_file_no_term_finding(self):
        # Private names and tool names live only in the private terms file, never in the tool.
        r = rh.scan(self.tree({"docs/A.md": "%s %s Alice Bob\n" % (NAME, TOOL)}))
        self.assertEqual(r["findings"], [])


if __name__ == "__main__":
    unittest.main()
