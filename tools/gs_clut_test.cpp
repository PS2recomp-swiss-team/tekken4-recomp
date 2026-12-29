// Standalone comparison using the GL texture store, without creating a window.
// Link this with gs_texture_store.cpp and ps2_gs_memory.cpp from a prepared
// PS2Recomp runtime. Add ps2xRuntime/include and src/lib/gs/gpu to the include path.
// Optional argument: binary trace to compare against the pre-optimization build.
#include "gs_texture_store.h"
#include "runtime/gs/ps2_gs_memory.h"

#include <array>
#include <cstdio>
#include <cstdlib>
#include <vector>

// The CPU renderer normally provides this dependency of ReadTexture. The GL
// path under test must never consult the CPU renderer's private page cache.
void GSMem::CopyStablePage(uint8_t *, const uint8_t *, uint32_t) noexcept
{
    std::abort();
}

namespace
{
    unsigned checks = 0, steps = 0;
    void check(bool ok, int line)
    {
        ++checks;
        if (!ok)
        {
            std::fprintf(stderr, "CLUT mismatch at operation %u, test line %d\n", steps, line);
            std::exit(1);
        }
    }
#define CHECK(condition) check((condition), __LINE__)

    using Palette = std::array<uint32_t, 256>;
    struct Test
    {
        // Unaligned VRAM exercises all unaligned loads, including the last group.
        std::vector<uint8_t> storage = std::vector<uint8_t>(GSMem::MEMORY_SIZE + 1);
        uint8_t *vram = storage.data() + 1;
        GSTextureStore fast, scalar;
        GSTex0Reg t{};
        GSTexClutReg tc{};
        std::FILE *trace = nullptr;

        explicit Test(std::FILE *out) : trace(out)
        {
            uint32_t seed = 0x513d897au;
            for (uint8_t &byte : storage)
            {
                seed = seed * 1664525u + 1013904223u;
                byte = static_cast<uint8_t>(seed >> 24);
            }
            fast.Initialize(vram, GSMem::MEMORY_SIZE);
            scalar.Initialize(vram, GSMem::MEMORY_SIZE);
            t.psm = GS_PSM_T8;
            t.cld = 1;
        }

        uint64_t compare()
        {
            GSDrawState view{};
            // CT32 with no CSA offset exposes all 512 half-words, including
            // untouched CLUT banks after a partial load or a format switch.
            view.context.tex0.psm = GS_PSM_T8;
            view.context.tex0.cpsm = GS_PSM_CT32;
            Palette a{}, b{};
            fast.BuildPalette(view, a.data());
            scalar.BuildPalette(view, b.data());
            CHECK(a == b);
            const uint64_t h = fast.ClutHash();
            CHECK(h == scalar.ClutHash());
            CHECK(h == fast.ClutHash());
            if (trace)
            {
                CHECK(std::fwrite(&h, sizeof(h), 1, trace) == 1);
                CHECK(std::fwrite(a.data(), sizeof(a[0]), a.size(), trace) == a.size());
            }
            view.context.tex0 = t;
            view.texa.ta0 = 7;
            view.texa.ta1 = 123;
            view.texa.aem = true;
            fast.BuildPalette(view, a.data());
            scalar.BuildPalette(view, b.data());
            CHECK(a == b);
            return h;
        }

        uint64_t load(bool expected = true)
        {
            ++steps;
            // A nonempty callback that declines the read forces the original
            // scalar lookup on the second store. No duplicated swizzle table.
            bool called = false;
            const auto decline = [&](const GSTex0Reg &, uint32_t, const uint16_t *, uint32_t, uint32_t *)
            {
                called = true;
                return false;
            };
            CHECK(fast.LoadClut(t, tc) == expected);
            CHECK(scalar.LoadClut(t, tc, decline) == expected);
            CHECK(called == expected);
            return compare();
        }

        void partial()
        {
            for (const uint32_t bp : {0u, 1u, 30u, 31u, 32u, 16380u, 16381u, 16382u, 16383u})
            for (const auto psm : {GS_PSM_T4, GS_PSM_T4HL, GS_PSM_T4HH, GS_PSM_T8, GS_PSM_T8H})
            for (unsigned bank = 0; bank < 32; ++bank)
            {
                t.cbp = bp;
                t.psm = psm;
                t.csa = static_cast<uint8_t>(bank);
                const uint64_t before = load();
                CHECK(before == load());
                const bool eight = psm == GS_PSM_T8 || psm == GS_PSM_T8H;
                // The final entry is always loaded. Change just one half
                // at a time, including sign bits lost by saturating casts.
                const unsigned x = eight ? 15 : 7, y = eight ? 15 : 1;
                uint32_t word = GSMem::ReadCT32(vram, bp, 1, x, y);
                GSMem::WriteCT32(vram, bp, 1, x, y, word ^ 0x80000000u);
                const uint64_t upper = load();
                CHECK(upper != before);
                CHECK(upper == load());
                GSMem::WriteCT32(vram, bp, 1, x, y, word ^ 0x80008000u);
                const uint64_t lower = load();
                CHECK(lower != upper);
                if (eight && (bank & 15))
                {
                    const uint32_t prefix = GSMem::ReadCT32(vram, bp, 1, 0, 0);
                    GSMem::WriteCT32(vram, bp, 1, 0, 0, ~prefix);
                    CHECK(load() == lower);
                }
            }
        }

        void fallback()
        {
            t.psm = GS_PSM_T8;
            t.cbp = 16383;
            t.csa = 7;
            t.cld = 1;
            tc.cbw = 3;
            tc.cou = 5;
            tc.cov = 19;
            for (unsigned mode = 0; mode < 2; ++mode)
            for (const auto format : {GS_PSM_CT16, GS_PSM_CT16S, GS_PSM_CT24, GS_PSM_CT32})
            {
                t.csm = static_cast<uint8_t>(mode);
                t.cpsm = format;
                load();
                const auto supply = [](const GSTex0Reg &, uint32_t, const uint16_t *xy,
                                       uint32_t n, uint32_t *out)
                {
                    for (uint32_t i = 0; i < n; ++i)
                        out[i] = 0x8000ffffu ^ (uint32_t(xy[2*i]) << 16) ^ xy[2*i+1];
                    return true;
                };
                const uint64_t before = fast.ClutHash();
                ++steps;
                CHECK(fast.LoadClut(t, tc, supply));
                CHECK(scalar.LoadClut(t, tc, supply));
                CHECK(compare() != before);
                CHECK(load() == before);
            }
            t.csm = 0;
            t.cpsm = GS_PSM_CT32;
            for (const unsigned bank : {0u, 1u})
            {
                t.cld = static_cast<uint8_t>(2 + bank);
                t.cbp = 31;
                const uint64_t before = load();
                t.cld = static_cast<uint8_t>(4 + bank);
                CHECK(load(false) == before);
                t.cbp = 32;
                load();
                load(false);
                // Even a rejected colour format updates the CLD bank.
                t.cpsm = 15;
                t.cbp = 77;
                load(false);
                t.cpsm = GS_PSM_CT32;
                load(false);
            }
            for (const unsigned cld : {0u, 6u, 7u})
            {
                t.cld = static_cast<uint8_t>(cld);
                load(false);
            }
            t.cld = 1;
            t.psm = GS_PSM_CT32;
            load(false);
        }
    };
}

int main(int argc, char **argv)
{
    std::FILE *out = argc > 1 ? std::fopen(argv[1], "wb") : nullptr;
    CHECK(argc == 1 || out);
    Test test(out);
    const uint64_t empty = test.compare();
    test.partial();
    test.fallback();
    test.fast.Reset();
    test.scalar.Reset();
    CHECK(test.compare() == empty);
    if (out) CHECK(std::fclose(out) == 0);
    std::printf("CLUT differential passed: %u operations, %u checks\n", steps, checks);
}
