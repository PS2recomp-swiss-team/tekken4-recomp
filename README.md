# Tekken 4 Recomp

A static recompilation of **Tekken 4** (PlayStation 2) into a native Windows program, built on
[PS2Recomp](https://github.com/ran-j/PS2Recomp). The game's MIPS code is translated to C++ ahead of time and
linked against PS2Recomp's runtime, which stands in for the PS2 hardware.

Target: **NTSC-U (USA), v1.00, SLUS-20328** on branch `us-slus20328` (PAL SCES-50878 v2.00 on `master`). Addresses only match that build.

> This repo holds **no game data**: no ELF, no disc files, no BIOS, no generated C++ from the game.
> You need your own Tekken 4 USA ISO. No BIOS is needed.

## Status

The Sunday beta target was 2026-11-01. Status on 2026-11-02: **NO-GO pending
acceptance evidence**. Scope remains offline play and online by direct IP or VPN,
inside the new launcher, built from each player's own ISO. No lobby or ranked;
T5DR 1.2.0 is outside this release.
Release is conditional on the owner's two-PC test and the
[go/no-go checklist](docs/BETA_GO_NO_GO.md). Shared-launcher integration and a
clean-PC path-B build are not proved by this source copy.
The new launcher's install/build/play/return flow, including pad navigation,
still needs the owner's hands-on check.

See the [beta notes](docs/BETA_RELEASE_NOTES.md),
[known issues](docs/KNOWN_ISSUES.md) and
[announcement drafts](docs/BETA_ANNOUNCEMENTS.md). The intro's music starts before its video;
one-sided stalls occurred with two games on one PC and are not proved fixed.
Online still boots a new game for each match; persistent sessions and automatic
VS entry are not release promises. `TEKKEN4_NET_AUTO_VS` stays off without its
own passed pair test.

The supplied 2026-11-02 report for build `943fc4631acf2c13` reached 6000 frames
with two games on one PC, 199 hash comparisons per side and zero mismatches.
Both sides averaged 50.4 fps over the run and had long frame-time spikes. That
report does not prove a playable 15-minute internet session, a clean-PC build
or the current edited tree. It was not reproduced here.

## PC requirements

What today's build needs (checked in the code and the built program, 2026-11-04; measured on one fast PC with
stand-ins for slower ones, not yet on real old hardware -- [docs/PERF.md](docs/PERF.md) "Old PCs";
the 2-core / 4 GB "toaster" stand-in of 2026-11-10: [docs/TOASTER.md](docs/TOASTER.md)):

| | minimum | for a steady 60 fps in fights |
|---|---|---|
| Processor | any 64-bit x86 CPU. BUILD GAME makes an SSE2-only program on a CPU without SSSE3/SSE4.1 (AMD Phenom II / Athlon II, first Core 2), same results online | 4 cores / 4 threads of about 2012 or newer; 2 cores run the game but drop below 60 in fights |
| Graphics | OpenGL 4.3 with glBufferStorage and texture barrier: GeForce GTX 400 (2010) or newer, Radeon HD 5000/6000 (last drivers) or HD 7000 (2012) or newer, Intel HD 4600 (2013) probably; Intel HD 2000-4000 (2nd/3rd gen Core) cannot run it (the game says so and ends) | at 480p (Settings: "Low") any of these |
| Memory | 4 GB | 4 GB |
| System | Windows 10/11 64-bit | |

No AVX, AVX2 or FMA is needed. On a weak PC choose Internal resolution "Low: 480p native, no smoothing" (the
launcher picks it on PCs with at most 4 logical processors).

Recorded developer-build results for SLUS-20328, 2026-10-29/30. These are
historical reports; their logs and game data are absent from this review copy:

| Milestone | State |
|---|---|
| Function map (headless Ghidra, 4454 + 359 functions), 40 jump tables, recompiles with 0 errors | done |
| Boot, Namco logo, intro movie, difficulty, mode select, character select, Story prologue | done |
| A fight (Story Battle, Kazuya vs Paul), native VU1, OpenGL renderer | reported working; the E2E run reached a fight but did not measure frame-accurate speed |
| Sound incl. background music (real Namco driver on the emulated IOP) | done (confirmed by ear); the intro movie's music starts before its video |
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

Player zip (path B, pending clean-PC validation): extract everything into a new writable folder and
use the matching new launcher's T4 entry. The included `Tekken4.cmd` is the standalone T4
starter; it does not establish shared-launcher integration. Private Python, LLVM, CMake, Ninja
and vendored sources need no separate installation.
The standalone T4 Online tab now has Host/Join controls for an IPv4 address and UDP
port. Those controls have not been run here; they are not the external shared launcher.
Since 0.1.4 BUILD GAME fetches nothing and shows no licence screen: the game program comes prebuilt in the release.
The three programs in `bin\` contain Microsoft's static C/C++ runtime; both Microsoft licence texts are in `LICENSES\`
for that reason (see [docs/MSVC_SYSROOT.md](docs/MSVC_SYSROOT.md)). 0.1.3 and older fetched Microsoft's build libraries after you accepted their terms.
Nothing from the game or a BIOS ships. The scripts are implemented; no portable zip or portable game build was tested here.
Release preparation and the remaining gates: [docs/RELEASE_PATH_B.md](docs/RELEASE_PATH_B.md).
The maintainer's player-package entry point is `tools/make_player_zip.ps1`
with `-Inputs`, `-Version`, `-Stage` and `-Zip`. It requires reviewed path-B payloads.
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
