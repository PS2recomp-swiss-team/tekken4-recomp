# Third-party sources and credits

Updated for Tekken 4 Online 0.1.11. This page lists what the project took from others, where it came from and under
which licence, as far as it is recorded in the source. It is not a legal opinion. Where a source revision or a
notice is not recorded, the page says so.

The project's own code is GPL-3.0: [LICENSE](../LICENSE) holds the GNU GPL version 3 text. That does not change the
licences of the items below; their notices are kept.

## Material in this project

| Item | Source | Licence and notes |
|---|---|---|
| `LICENSE` | Free Software Foundation, GNU GPL v3, 29 June 2007 | The licence text itself (verbatim copying permitted, changes not allowed). |
| Original PAL port and inherited Tekken 4 groundwork | [Lautreck/tekken4-recomp](https://github.com/Lautreck/tekken4-recomp), the PAL `master` line | GPL-3.0. The US port (SLUS-20328) grew from it; PAL config and tooling were later adapted to the US version. No per-file authorship map exists. |
| Changes to PS2Recomp in `patches/`, PS2Recomp-derived overrides under `runtime/` | [ran-j/PS2Recomp](https://github.com/ran-j/PS2Recomp), base `eb8688b2fd191129f103a39543002c005b33409c`; each patch header names the upstream paths it changes | GPL-3.0, derived from PS2Recomp. The origins in the following rows are kept separately. |
| Readback fallback in `patches/87-Shared-present-readback-fallback.patch` | Patch 44 of the `Lautreck/PS2Recomp` fork, commit `ebae275` | GPL-3.0; the patch keeps its author headers. |
| One-step netplay staging and build-id work in `tools/stage_generated.cmd`, `tools/build_game.ps1` | [PS2recomp-swiss-team/tekken4-recomp](https://github.com/PS2recomp-swiss-team/tekken4-recomp), branch `us-iso`, commit `aff2a4c` | GPL-3.0. |
| Native VU1 runtime, diagnostics and tests in `patches/11-native-vu1.patch` | [Waffle565/God-Of-War-Native-Port](https://github.com/Waffle565/God-Of-War-Native-Port), `runtime` branch | GPL-3.0. Whole files taken over: `ps2_vu1.h`, `ps2_vu1_native.h`, `ps2_perf.h`, `ps2_vu1_core.cpp`, `ps2_vu1_lower.cpp`, `ps2_vu1_upper.cpp`, `ps2_vu1_step.inl`, `ps2_vu1_native.inl`, `ps2_vu1_tests.cpp`, plus runtime and CMake adaptations. The exact import revision is not recorded. |
| VU1 generator `tools/vu1/vu1n_gen.py` (source repository only, not in the release zip) | Same repository, `main` at `b76921c`, path `tools/vu1/vu1n_gen.py` (stated in its first lines) | GPL-3.0, used with its author's permission (Waffle565, 2026-11-10). Changed for Tekken 4: native OPMULA/OPMSUB generation for `xyz`. |
| Sound mixer `sound_engine.cpp` / `sound_engine.h` in `patches/19-ps2xIOP-sound-and-scheduler.patch` | God of War Native Port, `runtime` branch, `ps2xIOP/src/emulator/core/sound_engine.{cpp,h}`; the file comments name that origin | GPL-3.0 per the file comments. The exact import revision is not recorded. |
| Reverb preset table `kEffectPacked[10][16]` in patch 19 | PS2SDK `iop/sound/libsd/src/effect.c` (named in a comment); the table expands packed halves into SPU register words | The exact PS2SDK revision and its file notice are not recorded yet. |
| OpenGL GS backend and supporting code in `patches/22-ps2xRuntime-gs-gl-backend.patch` | God of War Native Port runtime; comments credit **Taylor N. Albarnaz / LightVelox** and PS2Recomp `sotc-port` at `ac9efa070638ad3b3accd284de6f898d5ab271d1` | GPL-3.0 per the added file headers. Both credits are kept. File list below. |
| FXAA shader `kFxaaFs` in `patches/71-Graphics-options-internal-resolution-steps-FXAA-SSAA.patch` | FXAA 3.11, quality preset, "after Timothy Lottes" (comment) | An algorithm credit. Whether shader code was copied, and from which source, is not recorded. |
| `runtime/tekken4_net.cpp`, `runtime/tekken4_net.h` (UDP transport, SipHash) | Adapted from T5DR Online `src/netplay/netplay_core.cpp` (stated in both headers) | **MIT**: both files keep the full permission notice and "Copyright (c) 2026 TheWishin and the T5DR Online contributors". |
| "Based on Blackline Interactive implementation" context in patches 15 and 40 | A comment inherited from PS2Recomp's VIF code | No separate revision or licence is recorded for that earlier implementation; these are context lines of the upstream code. |
| `config/ghidra_export.toml`, `config/function_map.csv` | Our own analysis of the Tekken 4 (USA) program with Ghidra and the PS2Recomp analyzer, with SDK symbol matching | Addresses, function names and sizes, and jump-table targets of the game's program, not the program itself. The build reads them to translate the player's own copy. |
| Game-specific addresses, instruction descriptions and constants in `runtime/`, `tools/vu1_micro_from_elf.py` and `config/` | Our own analysis of Tekken 4 USA SLUS-20328 (and earlier of PAL SCES-50878) | Project source, GPL-3.0. The scripts read the player's own game on the player's PC. No Tekken 4 code, data or picture ships. |

Patch 22's file scope is its `diff --git` list: CMake; `ThreadPriority.h`; GS headers `gs_backend.h`,
`gs_backend_state.h`, `gs_hw_backend.h`, `gs_shared_present.h`, `gs_swizzle.h`, `gs_threaded_backend.h`,
`gs_types.h`, `gs_upload24.h`, `ps2_gs_memory.h`; GPU files `gs_gl.cpp`, `gs_gl.h`, `gs_hw_backend.cpp`,
`gs_texture_store.cpp`, `gs_texture_store.h`; helpers `gs_gpu_helpers.h`, `gs_inventory.h`; and implementation files
`gs_frontend.cpp`, `gs_swizzle.cpp`, `gs_threaded_backend.cpp`, `ps2_gs_memory.cpp`.

## Programs and libraries in the release zip

The release zip carries the programs it needs to build and run the game. Their licence texts and notices are in the
zip's `LICENSES\` folder; the source of PS2Recomp (with our patches applied) is in `source\ps2recomp`, and the
source of the libraries compiled into the shipped programs is in `source\fetch`. The versions below are the ones
recorded for the release inputs (`tools/release_toolchain.json` for LLVM, CMake and Ninja).

| Dependency | Source and version | Licence |
|---|---|---|
| LLVM (clang-cl, lld-link) | `llvm/llvm-project`, 23.1.3 | Apache-2.0 WITH LLVM-exception |
| CPython with Tcl/Tk | python.org Windows x64 distribution. `Tekken 4 Online.exe` is its unchanged, signed `pythonw.exe` under another name; `PYTHON312.dll`, `VCRUNTIME140.dll` and the library files in `Start/` are copies from it too | PSF licence, Tcl/Tk licence and the notices of their bundled components |
| PS2Recomp | `ran-j/PS2Recomp`, `eb8688b2fd191129f103a39543002c005b33409c` plus the patches in `patches/` | GPL-3.0 |
| raylib | `raysan5/raylib`, 5.5 | zlib |
| imgui | `ocornut/imgui`, v1.92.7-docking | MIT |
| rlImGui | `raylib-extras/rlImGui`, Raylib_5_5 | zlib |
| sse2neon | `DLTcollab/sse2neon`, v1.9.1 | MIT |
| ELFIO | `serge1/ELFIO`, Release_3.12 | MIT |
| toml11 | `ToruNiina/toml11`, v4.4.0 | MIT |
| fmt | `fmtlib/fmt`, 12.1.0 | MIT with optional exception |
| libdwarf | `davea42/libdwarf-code`, v2.2.0 | LGPL-2.1 library, GPL-2.0 dwarfdump, some BSD / public-domain files |
| Rabbitizer | `Decompollaborate/rabbitizer`, 1.14.3 | MIT |
| FFmpeg (shared, prebuilt) | `System233/ffmpeg-msvc-prebuilt`, n7.1-241205, LGPL amd64 shared | LGPL; the notices of the libraries inside the bundle are in `LICENSES\` |
| Microsoft C/C++ runtime | Microsoft Visual Studio 17 build libraries and Windows SDK | Microsoft's terms (both licence texts are in `LICENSES\`). The three programs in `bin\` contain Microsoft's static C/C++ runtime. The player's PC downloads nothing from Microsoft. |

Used to build the programs in `bin\`, not in the zip: CMake (`Kitware/CMake`, 4.4.4, BSD-3-Clause) and Ninja
(`ninja-build/ninja`, 1.13.2, Apache-2.0).

## References (no code copied)

* The launcher and lobby client include MIT-licensed code adapted from T5DR Online.
  See `LICENSES/t4-launcher.txt`, `online/t4lobby/LICENSE` and `online/t4lobby/SOURCE.json` in the release.
  The control file reader retains the OpenRecomp-FGC notice in `launcher/t4_controls_ini.py`.
* **PCSX2** and **psx-spx** are hardware and algorithm references, among them for the sound DSP in patch 19 and VU
  behaviour. No PCSX2 source checkout or psx-spx document is part of this project; code that came through the God
  of War Native Port runtime is listed above.
* `tools/pine.py` (source repository only) speaks PCSX2's PINE memory and register protocol with Python's socket
  and struct modules; no client code was copied.
* **Ghidra**, `chaoticgd/ghidra-emotionengine-reloaded` v2.1.38 and GhidraMCP are analysis tools. They are not part
  of this project; our scripts call their APIs.
* `Jake-Shadle/xwin` was read for the layout of Microsoft's packages; no xwin source is part of this project.
* Pillow, NumPy, capstone and other optional helpers of maintainer scripts are not part of this project. The small
  launcher uses Python's standard library only.

## Thanks

[ran-j/PS2Recomp](https://github.com/ran-j/PS2Recomp), the recompiler and runtime everything here builds on;
[Lautreck/tekken4-recomp](https://github.com/Lautreck/tekken4-recomp), the original port;
[Waffle565/God-Of-War-Native-Port](https://github.com/Waffle565/God-Of-War-Native-Port), whose runtime and notes
saved a lot of guesswork; Taylor N. Albarnaz / LightVelox for the OpenGL GS backend;
[PCSX2](https://pcsx2.net/), the ground truth for how the hardware behaves.

Tekken is a trademark of Bandai Namco Entertainment. This project is not affiliated with or endorsed by them. The
GPL covers the project's own source; it grants no rights to the game's code, pictures or sound.
