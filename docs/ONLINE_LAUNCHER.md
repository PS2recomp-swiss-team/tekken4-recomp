# Maintaining Tekken 4 Online

For setup and play, see [the player guide](PLAYER_README.md).

## Installation and startup

A standalone release contains one directory. Its root holds `Tekken 4 Online.exe`,
`Tekken4.cmd`, `README.txt` and `release.json`. The manifest must have
`"package": "standalone"` and a version such as `0.1.11`. Both entry points
use the installation's `python/pythonw.exe -I launcher/t4_launcher.pyw`.
The installation must be writable for building, saving and updating.
The application uses the Python standard library and the included Tcl/Tk.
It requires no other launcher or system Python.

`Tekken 4 Online.exe` is Python's own signed `pythonw.exe`, byte for byte `python/pythonw.exe`. We compile no
start program. `PYTHON312._pth` beside it limits Python to the folder `Start`, whose `start.zip` holds
[our start file](../launcher/start/sitecustomize.py) and the few library files it needs. It finishes or undoes an
interrupted update, opens the launcher and ends. The icon is Python's. `tools/package_release.py` makes these
files from the staged Python (`add_starter`) and refuses any other `pythonw.exe` (`STARTER_SHA256`; when the Python
version changes, check the signature of the new file first). The spelling of the file names matters: an update swaps
them in this order, so a double click works during the swap.

Ship the start files, the launcher Python files and JSON catalogs, notices,
`online/servers.json` and `online/t4lobby/` alongside the usual T4 build inputs.
The developer checkout, synchronization patches, test server and test profiles have no runtime role.

## T5DR source and T4 differences

`tools/sync_lobby_client.py` reads only the listed public T5DR files and its license.
The input commit, file hashes, rename rules, launcher mapping, server list hash and
change hashes are in [SOURCE.json](../online/t4lobby/SOURCE.json). Hashes use UTF-8
and LF. The tool applies exact unified diffs in `tools/lobby_changes/`, inserts
the T4-specific client modules from `*.py.in` and filters the upstream message
catalogs. An upstream context mismatch stops the sync. Review upstream changes
before adjusting a hunk. Keep the controller reader from this source together
with its matching pad map.

```powershell
python -I -B tools/sync_lobby_client.py --source ../padreader --check
python -I -B tools/sync_lobby_client.py --source ../padreader
```

The first command compares the checkout with a fresh regeneration. The second
**replaces the generated launcher modules and client files**. Work in a clean tree.
For intentional local launcher edits, use `--record-launcher` instead of a plain
sync and review the resulting diffs. Edit client changes in the generation inputs.
Then repeat the check. Without a source checkout, plain `--check` verifies the
recorded file list, digests and absence of a server directory. Set `T5DR_SOURCE`
to locate a different checkout.

The shell uses the T5DR theme, tab decoration, scrolling, first-run hint, controller
and support dialogs. The Play online tab uses its lobby widgets and state changes.
The game has no T5DR replay, spectating, handicap, edition or stage selection
interface. Its own disc check, build steps, graphics settings and direct IP
preflight stay in the T4 launcher. The UI catalogs in `launcher/*languages.json`
and the generated lobby catalogs cover seven languages. Keep format fields
consistent and mark new player strings with `t()` or `N_()`.

## Network and storage

`launcher/t4_online.py` verifies the local build stamp and ELF, then derives
the same lobby identity as the T4 adapter in OpenRecomp-FGC from the code ID,
compiler version and three game file digests. Never add UI files to
`tools/t4_buildid.py`. The lobby uses the shared T4 server entry. Optional
account and matchmaking controls depend on the server greeting.

Each accepted match gets its own punched ticket and result file in the
installation's save folder, where the game writes its logs. The online memory
cards there (`save/mc0`, `save/mc1`) start empty: one that holds something is
moved aside. Offline play uses the cards beside the game program. The game's
sound always runs online because both PCs compare its state. Turning Sound off
only silences this PC. The generated
`match_driver.py` gives the game the ticket through `t4game.game_env`,
monitors its logs and reports the verified result for that match. A rematch or
another game of a set starts a new process. No player enters a match key.

Standalone and RecompLauncher settings remain in `launcher/settings.json`.
OpenRecomp-FGC 0.1.10 moves the old settings to `T4/settings.json` when updating the bundle.
The game reads and writes this protected file. On a manual overlay it can still read the old path.
Online preferences and
remembered session tokens go to `%APPDATA%\Tekken4Online` or
`TEKKEN4_ONLINE_DIR`. In managed mode (`RECOMPLAUNCHER=1`), set
`RECOMPLAUNCHER_DATA` to the managed data directory. Its `online` subdirectory
takes precedence. RecompLauncher redirects APPDATA, so the saved T5DR login
button stays hidden there. Elsewhere the button is available only for the
approved shared service. Passwords are never saved. Never attach profile files to issue reports.
The support dialog builds a filtered log archive and offers upload only when
the pinned service advertises `problem_reports`.

## Update and recovery

A manual check reads releases of `TheWishin/Tekken4Recomp`. Only a newer
`Tekken4-Online-v<version>-Windows-x64.zip` is eligible. The updater verifies
the T4 signature over the version and `SHA256SUMS`, then checks the archive hash,
member paths and package manifest. The tag without its leading `v` supplies the version for both assets, the signature and both manifests.
A GitHub pre-release is still being tested: the launcher offers it once it is promoted, under the same tag.
A suffix in the tag stays in the version.
The launcher compares the manifest versions numerically. Bundle and managed
installs disable this path.

The verified payload, recovery Python, worker and backups live in `.t4-update`.
An atomic journal precedes replacement. While it exists, both entry points start
recovery. A Tk startup acknowledgement makes the update final. Without it,
recovery restores the previous files. Do not remove the journal or its directory
manually. When another program of the folder is still running, nothing is moved: the helper says so and
starts the launcher again. Built output under `deps`, disc files, saves, logs and settings stay
outside the swap. If the installed runner no longer matches either bundled
CPU variant, Build must run again before Play.

## Local verification

Use a fresh writable test profile. Redirect APPDATA, LOCALAPPDATA, HOME,
USERPROFILE, OPENRECOMP_HOME, TEMP and TMP there before running any tests.
Use the shipped interpreter and its Tcl/Tk. Disable port mapping, notifications
and firewall queries and set `TEKKEN4_LOBBY_SERVER=127.0.0.1:9` for UI tests.
Run these suites separately.

```powershell
python -I -B -X utf8 -m unittest discover -s tools -p "test_launcher_*.py" -v
python -I -B -X utf8 -m unittest discover -s tools -p "test_online_*.py" -v
python -I -B -X utf8 tools/test_online_layout.py --shots build/online/screens
```

`tools/online_loopback.py` takes `--lobby` (external local T4 lobby checkout),
`--python` (shipped Python directory), a fresh `--out` under build and
`--mode quick|ranked|room|challenge|friend|wrong|restart|close`. Add `--or2p` pointing
to the other launcher's checkout to substitute its public T4 client for the
second peer. It creates disposable accounts and profiles and uses a synthetic
disc, builder and game by default. For a local ranked game use `--real` with
a built T4 directory and `--iso` with the matching original disc image.
Reserve a heavy slot before each pair, use background, muted, below-normal
processes and release the slot in a finally block. Never test against a public
service or ship test logs, databases or game data.
