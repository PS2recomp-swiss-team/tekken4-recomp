"""Release catalog checks. No builds, game launches, downloads or Git writes.

Run only in an owner-authorized validation session:
python -B -m unittest discover -s tools -p test_release_catalogs.py -v
"""
import hashlib
from pathlib import Path
import unittest
from unittest.mock import patch

import package_release
import release_payload
import test_zip


ROOT = Path(__file__).resolve().parent.parent


class ReleaseCatalogTests(unittest.TestCase):
    def test_portable_bundle_contains_online_launcher_dependencies(self):
        for name in ("net_play.ps1", "net_preflight.ps1", "collect_test_logs.ps1", "t4_buildid.py",
                     "build_game.py", "net_play.py", "net_preflight.py", "player_common.py",
                     "player_python.ps1", "us_tree.py", "us_tree.ps1", "us_tree.cmd"):
            with self.subTest(name=name):
                self.assertIn(name, package_release.TOOLS)

    def test_every_catalog_tool_exists_and_names_are_unique(self):
        for catalog in (package_release.TOOLS, test_zip.TOOLS):
            self.assertEqual(len(catalog), len(set(catalog)))
            for name in catalog:
                with self.subTest(name=name):
                    self.assertTrue((ROOT / "tools" / name).is_file(), name)

    def test_source_fallback_has_instructions_and_no_incomplete_portable_wrapper(self):
        self.assertIn("TEST_ONLINE_DE.txt", test_zip.ROOT_FILES)
        self.assertIn("docs/THIRD_PARTY.md", test_zip.ROOT_FILES)
        self.assertNotIn("make_player_zip.ps1", test_zip.TOOLS)
        for name in ("build_game.ps1", "net_play.ps1", "net_preflight.ps1", "t4_buildid.py",
                     "build_game.py", "net_play.py", "net_preflight.py", "player_common.py",
                     "player_python.ps1", "us_tree.py"):
            self.assertIn(name, test_zip.TOOLS)
        for name in test_zip.ROOT_FILES:
            with self.subTest(name=name):
                self.assertTrue((ROOT / name).is_file(), name)

    def test_source_zip_ships_the_t4_launcher_and_not_the_pal_camera_log(self):
        names = {name for name, _ in test_zip.source_entries(ROOT)}
        for name in ("Tekken4.cmd", "launcher/t4_launcher.pyw", "launcher/t4core.py", "tools/net_play.ps1"):
            self.assertIn(name, names)
        for folder, catalog in (("launcher", package_release.LAUNCHER_FILES), ("online", package_release.ONLINE_FILES)):
            self.assertTrue({folder + "/" + item for item in catalog} <= names)
        self.assertFalse(any(name.startswith("runtime/pal/") for name in names))
        self.assertIn("runtime/tekken4_overrides.cpp", names)
        self.assertEqual(test_zip.NOT_SHIPPED_DIRS, ("runtime/pal",))

    def test_source_kit_review_is_bound_to_exact_client_bytes(self):
        for name in test_zip.REVIEWED_CLIENT:
            with self.subTest(name=name):
                data = (ROOT / name).read_bytes()
                self.assertFalse(test_zip.source_findings(name, data))
                self.assertTrue(test_zip.source_findings(name, data + b"\n# changed\n"))
                self.assertTrue(test_zip.source_findings("other.py", data))

    def test_starter_launcher_and_beta_documents_exist(self):
        for name in ("Tekken4.cmd", "launcher/t4core.py", "launcher/t4_launcher.pyw",
                     "docs/BETA_RELEASE_NOTES.md", "docs/KNOWN_ISSUES.md", "docs/BETA_GO_NO_GO.md",
                     "docs/THIRD_PARTY.md"):
            with self.subTest(name=name):
                self.assertTrue((ROOT / name).is_file(), name)


class StageListTests(unittest.TestCase):
    """0.1.6 (task T6): the stage lists against this repository."""

    def test_the_toml_names_only_listed_config_files(self):
        used = package_release.config_names_used(ROOT)
        self.assertEqual(used, ["function_map.csv"])
        for name in used:
            self.assertIn(name, package_release.CONFIG_FILES)
        for name in package_release.CONFIG_FILES:
            with self.subTest(name=name):
                self.assertTrue((ROOT / "config" / name).is_file(), name)
        # the recompile step reads exactly this toml (build_game.py runs ps2_recomp.exe on it)
        self.assertIn("config/ghidra_export.toml", (ROOT / "tools" / "build_game.py").read_text(encoding="utf-8"))

    def test_the_maintainer_tables_are_not_listed(self):
        for name in ("ghidra_functions.csv", "ghidra_functions_only.csv", "extra_functions.csv", "analyzer_seed.toml"):
            self.assertNotIn(name, package_release.CONFIG_FILES)
        for name in ("status.md", "SESSIONS.md", "PROJECT_MAP.md", "HANDOFF_WISHIN.md", "REVIEW_WISHIN.md",
                     "NETPLAY_CHECK_PABLO_PC.md", "HANDOFF_T4_TO_MAIN.md", "ROLLBACK_PHASE3.md", "GRAPHICS.md"):
            self.assertNotIn(name, package_release.DOCS_FILES)
        self.assertNotIn("COPIED_FROM_T5DR.txt", package_release.LAUNCHER_FILES)

    def test_launcher_catalog_matches_client_sources(self):
        modules = {p.name for p in (ROOT / "launcher").glob("*.py*") if p.suffix in (".py", ".pyw")}
        modules.update(p.name for p in (ROOT / "launcher").glob("*languages.json"))
        self.assertEqual(set(package_release.LAUNCHER_FILES), modules)
        client = {"t4lobby/" + p.name for p in (ROOT / "online/t4lobby").glob("*.py")}
        self.assertEqual(set(package_release.ONLINE_FILES), client | {"servers.json", "t4lobby/SOURCE.json", "t4lobby/LICENSE"})
        self.assertFalse(any("server/" in n for n in package_release.ONLINE_FILES))

    def test_listed_repository_files_exist(self):
        # docs/PLAYER_README.md and docs/RELEASE_NOTES_<version>.md are written for each release (own_files checks)
        for name in (*package_release.TOP_FILES, *("docs/" + n for n in package_release.DOCS_FILES),
                     *("launcher/" + n for n in package_release.LAUNCHER_FILES)):
            with self.subTest(name=name):
                self.assertTrue((ROOT / name).is_file(), name)
        self.assertIn("Tekken4.cmd", package_release.TOP_FILES)

    def test_the_skipped_vu_files_are_developer_tests_and_the_lifter_ships(self):
        vu = sorted(p.name for p in (ROOT / "tools" / "vu").glob("*") if p.is_file())
        shipped = [n for n in vu if not package_release.path_skipped(n, package_release.VU_SKIP)]
        self.assertIn("vu_lift.py", shipped)
        self.assertIn("vu_isa.py", shipped)
        for name in shipped:
            self.assertNotIn("test", name.lower())
            self.assertNotIn("fuzz", name.lower())


class ReleaseInputTests(unittest.TestCase):
    def test_missing_scan_directory_is_refused(self):
        with patch.object(Path, "is_file", return_value=False), \
                patch.object(Path, "is_dir", return_value=False):
            with self.assertRaisesRegex(ValueError, "existing directory or zip"):
                package_release.scan(ROOT / "missing-release-input")

    def test_missing_input_directory_cannot_match_an_empty_tree_digest(self):
        record = {"path": str(ROOT / "missing-release-input"), "source": "synthetic fixture",
                  "version": "test", "sha256": hashlib.sha256(b"").hexdigest()}
        with patch.object(Path, "is_dir", return_value=False):
            with self.assertRaisesRegex(ValueError, "existing directory"):
                release_payload.checked_input(record, directory=True)


if __name__ == "__main__":
    unittest.main()
