// Tekken 4 (SLUS-20328, NTSC-U v1.00): all fighters (and costumes) and the HON-MARU stage selectable from the start.
//
// ON by default; TEKKEN4_UNLOCK_ALL=0 turns it off (the game's own unlock rules apply again) offline only. Online
// (TEKKEN4_NET set) it is always on and TEKKEN4_UNLOCK_ALL is ignored: the selectable-fighter mask is guest RAM, so a
// peer with the game's own unlocks would desync after character select, and the build id / HELLO do not carry it.
//
// How the game decides (found with headless Ghidra, tools\ghidra_decomp.cmd):
//   0x30e100 is a table of 112 entries x 28 bytes, one per (fighter, costume): +0 u16 fighter, +2 u16 costume,
//   +4 name id, ..., +24 a callback "is this fighter/costume available?" (FUN_001e2da0(i) calls it).
//   Callback 0x1e2c88 = always 1, 0x1e2c80 = always 0, 0x1ec350 = checks the save profile: bit <costume> of
//   byte (0x36c2b8 + 0x60 + fighter) (FUN_001ec0a0). 0x1ec350 is the only entry that depends on save data.
//   FUN_001e2cc0 builds the selectable-fighter mask (gp-0x52d4) and per-fighter costume counts from the callbacks;
//   the character-select grid, Arcade/Story/VS lists all go through FUN_001e2da0 / that mask.
// This override replaces 0x1ec350 with "return 1": the save profile in RAM (and so the memory card) is never touched.
//
// The HON-MARU stage (stage id 16, the game's reward for clearing TEKKEN FORCE) is unlocked the same way:
//   0x2bc390 is the stage table, 26 entries x 12 bytes (ids 0..25 = the letters A..Z of the stage files; names at
//   0x2c8748): +0 number of variants, +4 a callback used for the Arcade order, +8 a callback "is this stage on the
//   VS/Practice stage select?" (FUN_001e9e60(id) calls it; FUN_001e3618 / FUN_001e5768 build the select's card list
//   from it: the stages that answer 1, then the random card 0x1a). Ids 0..9 (AIRPORT .. ARENA) answer 1 (0x1e9e98),
//   ids 11..15 and 17..25 answer 0 (0x1e9ea0, names "err(L)" ..), 10 STATUE asks 0x1e9ea8 and 16 HON-MARU 0x1e9ec8:
//   bit <stage id> of the u64 at save profile + 0x58 (FUN_001ec0e8). Bit 16 is set by FUN_001ec3b0, called when the
//   last TEKKEN FORCE stage is cleared (FUN_001e9808, the result handler of mode 9, and FUN_001be060); nothing in
//   this build sets bit 10, so STATUE stays as the game has it. The game's own CPU/demo stage draw (FUN_001e6fe0)
//   never picks HON-MARU; the stage select's random card can, like any card on the list.
// This override replaces 0x1e9ec8 with "return 1". Offline it follows TEKKEN4_UNLOCK_ALL like the fighters. Online
// the card list is guest RAM both PCs must agree on: the stage is on the list only when this game has a build id
// (TEKKEN4_NET_BUILD / t4net_build.txt, see tools/t4_buildid.py), because then HELLO refuses every peer whose build
// differs, i.e. every peer without this stage. Without a build id (tests) the game's own rule applies online.
#include "game_overrides.h"
#include "ps2_log.h"
#include "ps2_runtime.h"

#include <cstdlib>
#include <cstring>
#include <fstream>
#include <string>

namespace tekken4_unlock
{
    constexpr uint32_t kAvailableCheck = 0x001ec350u; // FUN_001ec350(entry): save-profile costume/fighter bit test
    constexpr uint32_t kHonmaruCheck = 0x001e9ec8u;   // stage table callback of HON-MARU: save-profile stage bit 16

    void alwaysAvailable(uint8_t *rdram, R5900Context *ctx, PS2Runtime *runtime)
    {
        (void)rdram;
        (void)runtime;
        SET_GPR_U32(ctx, 2, 1u); // v0 = 1
        ctx->pc = getRegU32(ctx, 31);
    }

    // The same sources as the netplay session's build id (tekken4_rollback_overrides.cpp parseBuildId).
    bool haveBuildId()
    {
        if (const char *id = std::getenv("TEKKEN4_NET_BUILD"); id && *id)
            return std::strtoull(id, nullptr, 16) != 0;
        std::ifstream in("t4net_build.txt");
        std::string text;
        return (in >> text) && std::strtoull(text.c_str(), nullptr, 16) != 0;
    }

    void apply(PS2Runtime &runtime)
    {
        const char *net = std::getenv("TEKKEN4_NET");
        const bool online = net && *net;
        const char *env = std::getenv("TEKKEN4_UNLOCK_ALL");
        const bool off = env && *env && std::strcmp(env, "0") == 0;
        if (off && !online)
        {
            RUNTIME_LOG("[tekken4] TEKKEN4_UNLOCK_ALL=0: the game's own unlocks apply\n");
            return;
        }
        runtime.registerFunction(kAvailableCheck, alwaysAvailable);
        if (!online || haveBuildId())
        {
            runtime.registerFunction(kHonmaruCheck, alwaysAvailable);
            RUNTIME_LOG("[tekken4] HON-MARU stage unlocked (override of 0x1e9ec8)\n");
        }
        else
            RUNTIME_LOG("[tekken4] HON-MARU stage: no build id, the game's own unlock applies online\n");
        if (online)
            RUNTIME_LOG("[tekken4] all fighters unlocked: always on online (TEKKEN4_NET)"
                        << (off ? ", TEKKEN4_UNLOCK_ALL=0 ignored" : "") << "\n");
        else
            RUNTIME_LOG("[tekken4] all fighters unlocked (override of 0x1ec350; TEKKEN4_UNLOCK_ALL=0 turns it off)\n");
    }
}

PS2_REGISTER_GAME_OVERRIDE("Tekken 4 unlock all (SLUS-20328 v1.00)", "SLUS_203.28", 0x00180088u, 0xB975F704u,
                           tekken4_unlock::apply)
