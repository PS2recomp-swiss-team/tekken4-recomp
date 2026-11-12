// Tests runtime/ps2_thread_placement.h (patch 99m, ps2xRuntime/include/runtime/ps2_thread_placement.h) on its own:
// the plan for mocked processor layouts of real PCs (players' 2-core and 4-core PCs, the 2-core and 4-core stand-ins
// on the 7950X, hybrid laptops, big desktops) and 4,000 random layouts against the plan's rules. No game, no OS calls.
// tools/test_thread_placement.py extracts the header from the patch and builds this.
#include "runtime/ps2_thread_placement.h"

#include <cstdio>
#include <random>
#include <set>
#include <string>
#include <vector>

namespace tp = ps2_thread_placement;

static int g_failed = 0;
static int g_checks = 0;
#define CHECK(cond) ((void)(++g_checks), (cond) ? (void)0 : (void)(++g_failed, std::printf("FAIL line %d: %s\n", __LINE__, #cond)))

namespace
{
    constexpr int G = static_cast<int>(tp::Role::Game), V = static_cast<int>(tp::Role::Vu1),
                  R = static_cast<int>(tp::Role::GsRender), F = static_cast<int>(tp::Role::GsFront);

    // cores x threads per core, logical processors numbered core by core (Intel and AMD: siblings adjacent),
    // efficiency class per core from `eff` (empty = all 0).
    std::vector<tp::Lp> layout(int cores, int smt, std::vector<int> eff = {}, int firstLp = 0, uint16_t group = 0)
    {
        std::vector<tp::Lp> out;
        for (int c = 0; c < cores; ++c)
            for (int t = 0; t < smt; ++t)
            {
                tp::Lp lp;
                lp.group = group;
                lp.number = static_cast<uint8_t>(firstLp + c * smt + t);
                lp.core = static_cast<uint32_t>((firstLp / smt) + c);
                lp.efficiency = static_cast<uint8_t>(eff.empty() ? 0 : eff[c]);
                out.push_back(lp);
            }
        return out;
    }

    // Only the logical processors of an affinity mask (as the runtime filters with GetProcessAffinityMask).
    std::vector<tp::Lp> masked(const std::vector<tp::Lp> &all, uint64_t mask)
    {
        std::vector<tp::Lp> out;
        for (const tp::Lp &lp : all)
            if (mask >> lp.number & 1)
                out.push_back(lp);
        return out;
    }

    tp::Plan plan(const std::vector<tp::Lp> &lps, tp::Mode mode = tp::Mode::Auto, bool pri = true)
    {
        tp::Options o;
        o.mode = mode;
        o.priorities = pri;
        return tp::makePlan(lps, o);
    }

    uint32_t coreOf(const std::vector<tp::Lp> &lps, const tp::Choice &c)
    {
        for (const tp::Lp &lp : lps)
            if (lp.group == c.group && lp.number == c.number)
                return lp.core;
        return 0xFFFFFFFFu;
    }

    // The rules every plan must keep, whatever the layout.
    void checkRules(const std::vector<tp::Lp> &lps, const tp::Plan &p, tp::Mode mode, bool pri)
    {
        std::set<uint32_t> cores;
        std::set<uint32_t> effs;
        std::set<uint16_t> groups;
        bool hasLp0 = false;
        uint32_t lp0Core = 0;
        for (const tp::Lp &lp : lps)
        {
            cores.insert(lp.core);
            groups.insert(lp.group);
            if (lp.group == 0 && lp.number == 0)
            {
                hasLp0 = true;
                lp0Core = lp.core;
            }
        }
        for (uint32_t c : cores)
        {
            uint8_t e = 0;
            for (const tp::Lp &lp : lps)
                if (lp.core == c && lp.efficiency > e)
                    e = lp.efficiency;
            effs.insert(e);
        }
        CHECK(p.cores == static_cast<int>(cores.size()));
        CHECK(p.lps == static_cast<int>(lps.size()));
        CHECK(p.hybrid == (effs.size() > 1));
        const bool expectActive = mode != tp::Mode::Off && cores.size() >= 2 && groups.size() == 1 &&
                                  (mode == tp::Mode::Force || (cores.size() <= 2 && effs.size() == 1));
        CHECK(p.active == expectActive);
        if (!p.active)
        {
            for (const tp::Choice &c : p.role)
                CHECK(!c.setIdeal && !c.setPriority);
            CHECK(!p.reason.empty());
            return;
        }
        // Every placed thread on its own physical core, on a processor the process may use.
        std::set<uint32_t> used;
        int placed = 0;
        for (int i = 0; i < 4; ++i)
        {
            const tp::Choice &c = p.role[i];
            if (!c.setIdeal)
            {
                CHECK(!c.setPriority);
                continue;
            }
            ++placed;
            const uint32_t core = coreOf(lps, c);
            CHECK(core != 0xFFFFFFFFu);
            CHECK(used.insert(core).second); // never the sibling of another placed thread
        }
        CHECK(placed == std::min<int>(4, static_cast<int>(cores.size())));
        // Placed in role order: GameThread and VU1Worker always get a core.
        CHECK(p.role[G].setIdeal && p.role[V].setIdeal);
        for (int i = 0; i + 1 < 4; ++i)
            if (!p.role[i].setIdeal)
                CHECK(!p.role[i + 1].setIdeal);
        // Logical processor 0's core is used only when every core (of its efficiency class, forced hybrid) is.
        if (hasLp0 && static_cast<int>(cores.size()) > placed && !p.hybrid)
            CHECK(!used.count(lp0Core));
        // Priorities: only GameThread and VU1Worker, only with 4+ logical processors, never when switched off.
        const bool raise = pri && lps.size() >= 4;
        CHECK(p.role[G].setPriority == raise && p.role[V].setPriority == raise);
        if (raise)
            CHECK(p.role[G].priority == 2 && p.role[V].priority == 2);
        CHECK(!p.role[R].setPriority && !p.role[F].setPriority);
        // With hybrid cores (forced) the placed threads take the fastest class first.
        if (p.hybrid)
        {
            uint8_t best = 0;
            for (const tp::Lp &lp : lps)
                best = std::max(best, lp.efficiency);
            for (const tp::Lp &lp : lps)
                if (lp.group == p.role[G].group && lp.number == p.role[G].number)
                    CHECK(lp.efficiency == best);
        }
    }

    void named()
    {
        // i3-3240 (2 cores / 4 threads), the slow player of issue #12: GameThread and VU1Worker on different cores,
        // LP 0's core last, both at highest; GSThread and GSFrontWorker left to Windows.
        {
            auto l = layout(2, 2);
            auto p = plan(l);
            CHECK(p.active && p.cores == 2 && p.lps == 4 && p.smt && !p.hybrid);
            CHECK(p.role[G].setIdeal && p.role[G].number == 2 && p.role[G].setPriority && p.role[G].priority == 2);
            CHECK(p.role[V].setIdeal && p.role[V].number == 0 && p.role[V].setPriority);
            CHECK(!p.role[R].setIdeal && !p.role[F].setIdeal);
            checkRules(l, p, tp::Mode::Auto, true);
            CHECK(tp::describe(p) == "2 cores / 4 logical processors, hyper-threading: placed, GameThread and VU1Worker at "
                                     "highest priority | GameThread 0:2 highest | VU1Worker 0:0 highest | GSThread - | GSFrontWorker -");
        }
        // Core 2 Duo / Pentium G (2 cores, no hyper-threading): ideal processors only.
        {
            auto l = layout(2, 1);
            auto p = plan(l);
            CHECK(p.active && !p.smt);
            CHECK(p.role[G].number == 1 && p.role[V].number == 0);
            CHECK(!p.role[G].setPriority && !p.role[V].setPriority);
            checkRules(l, p, tp::Mode::Auto, true);
        }
        // Phenom II X3 (3 cores): left to Windows; forced: three placed, no priority (3 logical processors).
        {
            auto l = layout(3, 1);
            CHECK(!plan(l).active && plan(l).reason == "3 or more cores: left to Windows");
            auto p = plan(l, tp::Mode::Force);
            CHECK(p.active && p.role[G].number == 1 && p.role[V].number == 2 && p.role[R].number == 0 && !p.role[F].setIdeal);
            CHECK(!p.role[G].setPriority);
            checkRules(l, p, tp::Mode::Force, true);
        }
        // i5-2500 (4 cores / 4 threads): left to Windows (4-core stand-in: no gain measured); forced: all four on their
        // own core, LP 0's core for GSFrontWorker.
        {
            auto l = layout(4, 1);
            CHECK(!plan(l).active);
            checkRules(l, plan(l), tp::Mode::Auto, true);
            auto p = plan(l, tp::Mode::Force);
            CHECK(p.active && p.role[G].number == 1 && p.role[V].number == 2 && p.role[R].number == 3 && p.role[F].number == 0);
            CHECK(p.role[G].setPriority && p.role[V].setPriority && !p.role[R].setPriority && !p.role[F].setPriority);
            checkRules(l, p, tp::Mode::Force, true);
        }
        // i7-2600 (4 cores / 8 threads): left to Windows; forced: first thread of each core.
        {
            auto l = layout(4, 2);
            CHECK(!plan(l).active);
            auto p = plan(l, tp::Mode::Force);
            CHECK(p.active && p.role[G].number == 2 && p.role[V].number == 4 && p.role[R].number == 6 && p.role[F].number == 0);
            checkRules(l, p, tp::Mode::Force, true);
        }
        // Ryzen 5 / i5 with 6 cores and 12 threads, 7950X (16 / 32): left to Windows; force plans anyway.
        {
            auto l = layout(6, 2);
            auto p = plan(l);
            CHECK(!p.active && p.reason == "3 or more cores: left to Windows");
            checkRules(l, p, tp::Mode::Auto, true);
            auto f = plan(l, tp::Mode::Force);
            CHECK(f.active);
            checkRules(l, f, tp::Mode::Force, true);
            auto big = layout(16, 2);
            CHECK(!plan(big).active);
        }
        // The 7950X stand-ins: 2 cores / 4 threads = mask 0x000F0000, 4 cores / 4 threads = 0x00550000.
        {
            auto l = masked(layout(16, 2), 0x000F0000ull);
            auto p = plan(l);
            CHECK(p.active && p.cores == 2 && p.lps == 4 && p.smt);
            CHECK(p.role[G].number == 16 && p.role[V].number == 18 && p.role[G].setPriority);
            checkRules(l, p, tp::Mode::Auto, true);
            auto q = masked(layout(16, 2), 0x00550000ull);
            CHECK(!plan(q).active);
            auto pq = plan(q, tp::Mode::Force);
            CHECK(pq.active && pq.cores == 4 && pq.lps == 4 && !pq.smt);
            CHECK(pq.role[G].number == 16 && pq.role[V].number == 18 && pq.role[R].number == 20 && pq.role[F].number == 22);
            CHECK(pq.role[G].setPriority);
            checkRules(q, pq, tp::Mode::Force, true);
        }
        // Hybrid: i5-1215U (2 P-cores with HT + 4 E-cores), i7-12700H (6P + 8E), a 1P + 4E Pentium: left to Windows.
        {
            std::vector<tp::Lp> u = layout(2, 2, {1, 1});
            for (int i = 0; i < 4; ++i)
                u.push_back(tp::Lp{0, static_cast<uint8_t>(4 + i), static_cast<uint32_t>(2 + i), 0});
            auto p = plan(u);
            CHECK(!p.active && p.hybrid);
            checkRules(u, p, tp::Mode::Auto, true);
            std::vector<tp::Lp> s = layout(1, 2, {1});
            for (int i = 0; i < 4; ++i)
                s.push_back(tp::Lp{0, static_cast<uint8_t>(2 + i), static_cast<uint32_t>(1 + i), 0});
            auto ps = plan(s);
            CHECK(!ps.active && ps.cores == 5 && ps.hybrid);
            checkRules(s, ps, tp::Mode::Auto, true);
            std::vector<tp::Lp> h2 = layout(2, 1, {1, 0});
            auto ph = plan(h2);
            CHECK(!ph.active && ph.reason == "performance and efficiency cores: left to Windows");
            checkRules(h2, ph, tp::Mode::Auto, true);
            // forced: GameThread and VU1Worker on the two P-cores, never on an E-core.
            auto f = plan(u, tp::Mode::Force);
            CHECK(f.active && f.role[G].number == 2 && f.role[V].number == 0);
            checkRules(u, f, tp::Mode::Force, true);
        }
        // One core, nothing known, switched off, priorities off, two processor groups.
        {
            auto one = layout(1, 2);
            CHECK(!plan(one).active);
            checkRules(one, plan(one), tp::Mode::Auto, true);
            CHECK(!plan({}).active && plan({}).reason == "processor layout unknown");
            auto l = layout(2, 2);
            auto off = plan(l, tp::Mode::Off);
            CHECK(!off.active && off.reason == "off (TEKKEN4_THREAD_PLACE=0)");
            checkRules(l, off, tp::Mode::Off, true);
            auto np = plan(l, tp::Mode::Auto, false);
            CHECK(np.active && !np.role[G].setPriority && !np.role[V].setPriority && np.role[G].setIdeal);
            checkRules(l, np, tp::Mode::Auto, false);
            auto two = layout(2, 1);
            auto more = layout(2, 1, {}, 0, 1);
            for (auto &lp : more)
                lp.core += 2;
            two.insert(two.end(), more.begin(), more.end());
            auto pg = plan(two);
            CHECK(!pg.active);
            checkRules(two, pg, tp::Mode::Auto, true);
        }
        // Switch parsing.
        CHECK(tp::parseMode(nullptr) == tp::Mode::Auto && tp::parseMode("") == tp::Mode::Auto);
        CHECK(tp::parseMode("0") == tp::Mode::Off && tp::parseMode("1") == tp::Mode::Auto);
        CHECK(tp::parseMode("force") == tp::Mode::Force && tp::parseMode("00") == tp::Mode::Auto);
    }

    void randomLayouts()
    {
        std::mt19937 rng(20261111u);
        for (int n = 0; n < 4000; ++n)
        {
            const int cores = 1 + static_cast<int>(rng() % 20);
            std::vector<tp::Lp> l;
            const bool hybrid = rng() % 4 == 0;
            const bool twoGroups = rng() % 25 == 0;
            int lpNo = 0;
            for (int c = 0; c < cores; ++c)
            {
                const int smt = 1 + static_cast<int>(rng() % 2);
                const uint8_t eff = hybrid ? static_cast<uint8_t>(rng() % 2) : 0;
                const uint16_t group = (twoGroups && c >= cores / 2) ? 1 : 0;
                for (int t = 0; t < smt; ++t)
                    l.push_back(tp::Lp{group, static_cast<uint8_t>(lpNo++ % 64), static_cast<uint32_t>(c * 3 + 7), eff});
            }
            // an affinity mask: drop some processors (never all)
            if (rng() % 3 == 0 && l.size() > 1)
            {
                std::vector<tp::Lp> kept;
                for (const tp::Lp &lp : l)
                    if (rng() % 3)
                        kept.push_back(lp);
                if (!kept.empty())
                    l = kept;
            }
            std::shuffle(l.begin(), l.end(), rng);
            const tp::Mode mode = static_cast<tp::Mode>(rng() % 3);
            const bool pri = rng() % 5 != 0;
            checkRules(l, plan(l, mode, pri), mode, pri);
        }
    }
}

int main()
{
    named();
    randomLayouts();
    std::printf("%d checks, %d failed\n", g_checks, g_failed);
    if (g_failed)
        return 1;
    std::printf("all passed\n");
    return 0;
}
