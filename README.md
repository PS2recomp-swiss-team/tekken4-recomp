# Tekken 4 Recomp

A static recompilation of **Tekken 4** (PlayStation 2) into a native Windows program, built on
[PS2Recomp](https://github.com/ran-j/PS2Recomp). The game's MIPS code is translated to C++ ahead of time and
linked against PS2Recomp's runtime, which stands in for the PS2 hardware.

Target: **NTSC-U (USA), v1.00, SLUS-20328** on branch `us-slus20328` (PAL SCES-50878 v2.00 on `master`). Addresses only match that build.

> This repo holds **no game data**: no ELF, no disc files, no BIOS, no generated C++ from the game.
> You need your own Tekken 4 USA ISO. No BIOS is needed.

## Choose a download for 0.1.7

- **Tekken4-Online-v0.1.7-Windows-x64.zip** includes Tekken 4's own launcher. Choose it for
  RecompLauncher or to run `Tekken4.cmd` without OpenRecomp-FGC.
- **OpenRecomp-Tekken4-v0.1.7.zip** includes OpenRecomp-FGC and Tekken 4. Choose it to manage
  your games in OpenRecomp-FGC. Its updater uses this file.

Also works with RecompLauncher (a launcher by another team).

Choose your USA ISO during setup and keep it where it is. Play opens Tekken 4's launcher with
that disc selected so you can play offline or open Online. Both players need the same version
for online play. See the [player guide](docs/PLAYER_README.md) and [0.1.7 notes](docs/RELEASE_NOTES_0.1.7.md).

## Status

Scope: offline play and rollback online play by direct IP or VPN, built on each player's PC from their own USA ISO.
This release has no lobby, matchmaking or ranked play of its own (the launcher's Online page can use a T4 lobby
server where one is set up; that server is not part of this release). The game does not set up your router or
firewall: both players need a UDP port the other can reach.

Known problems (the same list as in the release notes, details in [docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md)):
the intro opens with about 2 seconds of black while its music already plays (that is how the movie on the disc is
made; `TEKKEN4_MOVIE_AUDIO_DELAY_MS=1770` shifts the sound); online, one side can stall (seen with two games on one PC, not yet
checked between two real PCs); short loading pauses at startup and after character select; bright dots on the beach
stage in the sand at high resolution; in widescreen, objects at the sides pop in; there is no measured minimum PC for
60 fps online yet (a stand-in for a 2-core PC from 2012 ran fights at about 50-55 fps); every online match with a new
opponent starts the game again (about 20 seconds). The rematch question in the game is off by default.

## PC requirements

What today's build needs (checked in the code and the built program, 2026-11-04; measured on one fast PC with
stand-ins for slower ones, not yet on real old hardware -- [docs/PERF.md](docs/PERF.md) "Old PCs";
the 2-core / 4 GB "toaster" stand-in of 2026-11-10: [docs/TOASTER.md](docs/TOASTER.md)):

| | minimum | safer choice for 60 fps in fights (estimate) |
|---|---|---|
| Processor | any 64-bit x86 CPU. BUILD GAME makes an SSE2-only program on a CPU without SSSE3/SSE4.1 (AMD Phenom II / Athlon II, first Core 2), same results online | **Estimate, not a measured minimum:** 6 cores from about 2018, or 4 cores from about 2016 with a high clock |
| Graphics | OpenGL 4.3 with glBufferStorage and texture barrier for the normal renderer | at 480p (Settings: "Low") any of these |
| Memory | 4 GB | 4 GB |
| System | Windows 10/11 64-bit | |

The launcher lists the normal renderer's requirements. There is also an OpenGL 3.3 fallback
for older graphics chips. It still needs testing on real old hardware. See the [player guide](docs/PLAYER_README.md).

Only stand-ins on a fast PC were measured. A 4-core processor from about 2012-2014 can drop below 60 fps on
heavy stages (Mall, Arena, Building). The safer CPU choice above is an estimate; real old PCs still need testing.

No AVX, AVX2 or FMA is needed. On a weak PC choose Internal resolution "Low: 480p native, no smoothing" (Tekken 4's
own launcher picks it on PCs with at most 4 logical processors; in OpenRecomp-FGC choose Low yourself).

Normal logs now record fight speed every 30 seconds and at fight end. The small launcher shows a short result
after play and can save a problem report. See [fight speed logs](docs/FIGHT_SPEED_LOG.md).

Recorded developer-build results for SLUS-20328, 2026-10-29/30. These are
historical reports; their logs and game data are absent from this review copy:

| Milestone | State |
|---|---|
| Function map (headless Ghidra, 4454 + 359 functions), 40 jump tables, recompiles with 0 errors | done |
| Boot, Namco logo, intro movie, difficulty, mode select, character select, Story prologue | done |
| A fight (Story Battle, Kazuya vs Paul), native VU1, OpenGL renderer | reported working; the E2E run reached a fight but did not measure frame-accurate speed |
| Sound incl. background music (real Namco driver on the emulated IOP) | done (confirmed by ear); the intro movie opens on 1.77 s of black while its music plays (as on the disc) |
| Other modes, stability | mode checks and a 7-minute run reported; long sessions remain unproved; all fighters unlocked by default |
| PC picture: progressive, resolution steps to 4K, FXAA, fullscreen; XInput pads | developer checks reported; the [stage sweep](docs/PERF.md) records 60 fps on its test machine, not a minimum-PC guarantee |
| Build from the player's own ISO (no BIOS): `tools/build_game.ps1` | [developer E2E steps](docs/E2E_BUILD.md) reached a fight using installed VS Build Tools; a single invocation of all steps was not checked in that run |
| Rollback netplay (GGPO-style, UDP, build id, hash checks) | recorded local-pair tests had 0 mismatches; two-PC direct-IP/VPN acceptance still pending; lobby outside beta scope |

Earlier PAL development results are recorded in [docs/status.md](docs/status.md).
They do not validate the US beta candidate.

What it took to reach the main loop (PAL, carried over):
- **Functions Ghidra never found** (C++ static constructors and vtable methods, only reachable through
  pointer tables): `tools/find_missing_functions.py` adds 350 of them.
- **The sound driver** (Namco's IOP module, SIF RPC 0x12345) is answered by a silent stand-in in
  `runtime/tekken4_overrides.cpp` until the real module runs on PS2Recomp's emulated IOP.
- **MFIFO**: the game streams its GS packets through a scratchpad -> ring buffer -> VIF1 DMA ring.
  `patches/01-ps2xRuntime-dmac-mfifo.patch` adds that to the runtime (plus D_ENABLER readback).

The day-to-day log, findings and next steps are in [docs/status.md](docs/status.md).

## Layout

| Path | What |
|---|---|
| `config/` | PS2Recomp TOML and function maps (`function_map.csv` = Ghidra functions + `extra_functions.csv`) |
| `patches/` | Changes to PS2Recomp itself (hardware behaviour), applied automatically by the build script |
| `runtime/` | Game overrides for this ELF (`PS2_REGISTER_GAME_OVERRIDE`) |
| `tools/` | Helper scripts: ELF inspection, Ghidra helpers, missing-function finder, build/run scripts, PCSX2 PINE reader |
| `launcher/` | Standalone T4 launcher: Play, Build game, Settings, Controls, direct-IP Host/Join (new controls not run here) |
| `docs/PROJECT_MAP.md`, `docs/SESSIONS.md` | Where everything is, who works on what |
| `docs/status.md` | Current state, findings, next steps |
| `game/`, `ghidra/`, `generated/`, `external/` | Local only, gitignored |

## Building (Windows)

For a manual install, extract one complete zip into a new, empty folder. Start `Tekken4.cmd` in the
standalone folder or `Start OpenRecomp-FGC.cmd` in the bundle. Choose your USA ISO and build once.
The first build takes a few minutes. Both files include private Python, clang-cl and lld-link.
No Visual Studio, Git, BIOS or internet connection is needed to build. The programs in `bin\`
use Microsoft's static C/C++ runtime. Both Microsoft licence texts are in `LICENSES\`.

For maintainers, [making and checking both downloads](docs/RECOMPLAUNCHER.md) covers
`tools/package_release.py`, the reviewed inputs and the two release checksums.

If those are unavailable, `tools/make_test_zip.ps1` makes a **source test zip**:
each tester must install the developer tools below. That fallback is not a portable player release.

Developer checkout or source test zip (without `toolchain/toolchain.json`): you need your own
Tekken 4 USA ISO (SLUS-20328), Visual Studio 2022 Build Tools with C++, MSVC and the Windows SDK,
CMake, Ninja, Git and Python 3 with tkinter. No BIOS, no Ghidra.
Unpack into a new, empty folder (the build uses the folder next to it for PS2Recomp).
The source test zip is a CLI test kit; follow its `TEST_ONLINE_DE.txt`. A full
developer checkout also includes the standalone launcher:

```
python launcher\t4_launcher.pyw
```

or `powershell -ExecutionPolicy Bypass -File tools\build_game.ps1 -Iso "C:\path\Tekken 4 (USA).iso"`, then set `TEKKEN4_ISO` and run `tools\run_game.cmd`.
The recorded developer build used about 5.4 GB plus the ISO and took about 8.6 minutes
on its test machine; allow more space and time for a different PC or build configuration.
Details: `START_HIER.txt`, `docs/E2E_BUILD.md`. Project overview: `docs/PROJECT_MAP.md`.

## Thanks

- [ran-j/PS2Recomp](https://github.com/ran-j/PS2Recomp): the recompiler and runtime everything here builds on.
- [Waffle565/God-Of-War-Native-Port](https://github.com/Waffle565/God-Of-War-Native-Port): a reference port
  whose notes saved a lot of guesswork.
- [PCSX2](https://pcsx2.net/): the ground truth for how the hardware behaves.
- [chaoticgd/ghidra-emotionengine-reloaded](https://github.com/chaoticgd/ghidra-emotionengine-reloaded) and
  GhidraMCP.

## License

GPL-3.0, like PS2Recomp (the patches and overrides are derived from its code). See [LICENSE](LICENSE).
Copied components and unresolved provenance are listed in [docs/THIRD_PARTY.md](docs/THIRD_PARTY.md).
The VU1 generator (`tools/vu1/vu1n_gen.py`, from the God of War native port) is used under GPL-3.0 with its author's
permission (2026-11-10); it is not part of the player zip.
Tekken is a trademark of Bandai Namco Entertainment; this project is not affiliated with or endorsed by them.
