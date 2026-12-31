# Tekken 4 downloads and RecompLauncher

Both downloads come from one reviewed T4 stage. Build on Windows x64 with Python 3.12.
Use the local input lock and reviewed dependencies described in [Release downloads](RELEASE_DOWNLOADS.md).
Use a new work folder, stage, internal zip and release directory for each attempt.
The release directory must be outside the stage.

## Make both files

Run from the checkout in PowerShell. Supply local paths for the reviewed inputs, Microsoft
build sysroot and the signed OpenRecomp-FGC 0.1.13 release folder. Set `$launcherRelease` to the folder
with `OpenRecomp-v0.1.13.zip`, `SHA256SUMS` and `SHA256SUMS.sig`. The packager checks the signed
checksums and launcher contents before including them. Use `--rehearsal` only for unsigned local tests.

```powershell
$version = '0.1.10'
$out = "build/release-$version"
$release = "$out/downloads"
python -I -B tools/package_release.py --version $version --min-launcher 0.1.3 `
  --inputs $inputs --sysroot $sysroot --work "$out/work" --stage "$out/T4" `
  --zip "$out/T4-$version.zip" --standalone-dir $release --launcher-release $launcherRelease
```

The PowerShell wrapper accepts `-Inputs`, `-Version`, `-Sysroot`, `-Work`, `-Stage`, `-Zip`,
`-ReleaseDir` and `-LauncherRelease`. To repeat just the archive step with an already checked,
unchanged stage, use `--standalone-from "$out/T4" --standalone-dir $release --launcher-release $launcherRelease`
in a fresh output directory. Omitting the launcher folder produces just the standalone download and its
checksum in that directory. The flat `T4-<version>.zip` and its sidecar are intermediate files.

The two public files for the same release tag are

- `OpenRecomp-Tekken4-v0.1.10.zip` with the start files, `OpenRecomp-FGC/` and `T4/`.
  The T4 release metadata says `"package": "bundle"`.
- `Tekken4-Online-v0.1.10-Windows-x64.zip` with just `Tekken4-Online-v0.1.10/`. It has the same
  T4 payload plus `README.txt` and `recomplauncher.json`. Its metadata says `"package": "standalone"`.

Each payload has its own SHA256SUMS. The outer SHA256SUMS lists both zip files. The release owner
signs **that final list** with the normal Tekken 4 signing process. Keep both archives, SHA256SUMS
and SHA256SUMS.sig together. Never reuse the previous signature or publish the intermediate zip.
OpenRecomp-FGC 0.1.13 looks for the exact name `OpenRecomp-Tekken4-{tag}.zip` before considering
its broader fallback pattern. Use tag `v0.1.10`. Sign version `0.1.10`. Both manifests say `0.1.10` even after promotion to latest.
The packager copies `Tekken 4 Online.exe` from the staged Python: it is the signed `pythonw.exe`, unchanged.

## Check a candidate

The packager checks the input locks, notices, private Python/Tk, runtime imports, paths, game
data and private key exclusions, then reads back the archives and verifies payload checksums.
Reusing a stage assumes it already passed the input and interpreter checks. Check it against
its vendored patch receipt too. Never mix patches from a newer build with an older program.

Use local copies of the format schema and OpenRecomp-FGC 0.1.13, a disposable test profile,
and the reviewed private hygiene terms file for the release. No network or account is needed.

```powershell
$env:OPENRECOMP_CHECKOUT = $fgcCheckout
$env:T4_RECL_SCHEMA = $localSchema
$env:T4_RECL_ZIP = "$release/Tekken4-Online-v$version-Windows-x64.zip"
python -I -B tools/package_release.py --scan-only $env:T4_RECL_ZIP
python -I -B tools/release_hygiene.py scan "$release/OpenRecomp-Tekken4-v$version.zip" --prefix T4/ --terms $terms
python -I -B tools/release_hygiene.py scan $env:T4_RECL_ZIP --prefix "Tekken4-Online-v$version/" --terms $terms
python -I -B -m unittest discover -s tools -p test_standalone_zip.py -v
python -I -B -m unittest discover -s tools -p test_recomplauncher.py -v
```

Require the schema and real OpenRecomp-FGC checks to run without skips. The latter exercises
both asset orders, parses the checksum and extracts the selected T4 tree. The setup drill
uses a disposable install, a simulated disc and game, and the release's own Python. It kills
setup midway, retries, verifies cached setup, exercises the window and offline CLI, restores a
backup, and overlays an update. Also test setup and Play with a real US disc on the target PC.

## What Play does

RecompLauncher is by another team. It passes the ISO to setup and also supplies it at launch.
The disc serial and ISO9660 file name are checked. The builder checks the executable against
the known US SHA-1. That hash describes one file on the disc, so there is no whole-disc
`dumps` claim. Keep the ISO available while playing.

Play opens Tekken 4's launcher to keep Online available. Format 1 actions only open or clear
folders. To play offline immediately, run the second command below from the unwrapped folder.

```powershell
.\python\python.exe -I launcher\t4_cli.py prepare "--iso=$iso"
.\python\python.exe -I launcher\t4_cli.py play "--iso=$iso" --resolution=1080p --fullscreen
```

Settings live in `launcher/settings.json`. The manifest writes the launcher's own resolution keys
and boolean text. In managed mode the loader accepts both those strings and JSON booleans.
Backups include `save/` for controls, `game/disc/mc0/` and `game/disc/mc1/` for offline
memory cards, and `launcher/settings.json`. "Open offline saves" opens `game/disc/mc0` (before the first save,
`game/disc`); "Open controls and online logs" opens `save/`. Logs go under `logs/`. The setup cache compares build inputs,
disc identity and installed outputs. It keeps completed steps across cancellation and removes
unfinished extraction and replacement files on retry. Personal files, including the setup cache,
settings and `recompdata/`, stay out of the zip. RecompLauncher handles updates in this mode.
