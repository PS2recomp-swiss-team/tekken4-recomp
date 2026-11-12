"""The runtime patch series applies in name order on the pinned PS2Recomp commit, and no patch needs
`git apply --ignore-whitespace` except the old ones listed here. A new patch that only applies with that option was
made in a tree whose files had other line endings (CRLF checkout) than the build's tree: its added lines then land
with stray CRs. Regenerate it from the tree the build makes (see docs/E2E_BUILD.md).

Needs a local PS2Recomp clone that has the pinned commit: TEKKEN4_PS2RECOMP_GIT=<folder> (or a local TEKKEN4_FORK_URL).
Without one the series test is skipped. No network, no build: a local clone and `git apply`, a few seconds."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_game

ROOT = Path(__file__).resolve().parent.parent
# Patches from before this check that need --ignore-whitespace (build_game.py retries them with it). Do not add to it.
LEGACY_WHITESPACE = {"18-ps2xRuntime-gs-throughput.patch", "19-ps2xIOP-sound-and-scheduler.patch",
                     "20-ps2xRuntime-gs-review-fixes-and-sound-merge.patch", "21-ps2xIOP-idle-skip-cache.patch",
                     "22-ps2xRuntime-gs-gl-backend.patch", "23-ps2xRuntime-gs-gl-tekken-fixes.patch",
                     "30-ps2xRuntime-audio-device-pull.patch", "97-iop-runtime-audit.patch"}


def source_clone():
    for name in ("TEKKEN4_PS2RECOMP_GIT", "TEKKEN4_FORK_URL"):
        path = os.environ.get(name, "")
        if path and Path(path).is_dir():
            done = subprocess.run(["git", "-C", path, "cat-file", "-t", build_game.PINNED], capture_output=True, text=True)
            if done.stdout.strip() == "commit":
                return path
    return None


def git(tree, *args):
    return subprocess.run(["git", "-C", str(tree), "-c", "core.autocrlf=false", *args], capture_output=True, text=True)


class PatchSeries(unittest.TestCase):
    def test_legacy_list_names_existing_patches(self):
        names = {p.name for p in (ROOT / "patches").glob("*.patch")}
        self.assertEqual(LEGACY_WHITESPACE - names, set())

    def test_series_applies_without_whitespace_option(self):
        source = source_clone()
        if not source:
            self.skipTest("set TEKKEN4_PS2RECOMP_GIT to a PS2Recomp clone with commit " + build_game.PINNED[:7])
        patches = sorted((ROOT / "patches").glob("*.patch"))  # the order build_game.py's fork step uses
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            tree = Path(tmp) / "tree"
            done = subprocess.run(["git", "-c", "core.autocrlf=false", "clone", "-q", "--no-checkout", source, str(tree)],
                                  capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(Path(git(tree, "rev-parse", "--show-toplevel").stdout.strip()).resolve(), tree.resolve())
            git(tree, "config", "core.autocrlf", "false")
            done = git(tree, "checkout", "-q", "-B", "t4-us", build_game.PINNED)
            self.assertEqual(done.returncode, 0, done.stderr)
            needs = set()
            for patch in patches:
                mode = []
                if git(tree, "apply", "--check", str(patch)).returncode:
                    mode = ["--ignore-whitespace"]
                    needs.add(patch.name)
                done = git(tree, "apply", *mode, str(patch))
                self.assertEqual(done.returncode, 0, f"{patch.name} does not apply in series order:\n{done.stderr}")
        self.assertEqual(needs - LEGACY_WHITESPACE, set(),
                         "these patches only apply with --ignore-whitespace: regenerate them from the build's tree")


if __name__ == "__main__":
    unittest.main()
