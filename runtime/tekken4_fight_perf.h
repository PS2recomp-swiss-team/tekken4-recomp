// Host-only, bounded fight windows. No guest writes, allocations, sorting or per-draw timers.
// Windows are disjoint: the end record contains only the tail after the last interval record.
#pragma once

#include "tekken4_match_state.h"

#include <algorithm>
#include <array>
#include <atomic>
#include <cstdint>
#include <cstring>

namespace tekken4_fight_perf
{
    // Read-only game-state gate, shared with native tests. Story's prologue also uses scene 4, so
    // require an advancing round timer there. Other modes may have an infinite/disabled timer.
    class FightGate
    {
    public:
        bool sample(const tekken4_match::Sample &state, uint32_t type, bool movie)
        {
            const bool plausible = !movie && tekken4_match::plausible(state) &&
                state.round >= 1u && state.round <= 99u &&
                (type != 2 || (state.timer >= 0 && state.timer <= 36000)) &&
                state.health[0] >= 0 && state.health[0] <= 165 * 65536 &&
                state.health[1] >= 0 && state.health[1] <= 165 * 65536;
            if (!plausible || type != m_previousType) m_armed = false;
            if (plausible && type == m_previousType && m_previousTimer > 0 && state.timer < m_previousTimer)
                m_armed = true;
            if (plausible && type != 2) m_armed = true;
            m_previousTimer = plausible ? state.timer : -1;
            m_previousType = type;
            // The game's own decision and round wins end a match even if a same-stage rematch
            // never gives the sound hook an intervening menu sample. Remain false throughout its win pose.
            const bool decided = (state.code == 1 && state.wins[0] >= static_cast<int>(state.roundsToWin)) ||
                                 (state.code == 2 && state.wins[1] >= static_cast<int>(state.roundsToWin)) ||
                                 (state.code == 3 && state.wins[0] == state.wins[1] &&
                                  state.wins[0] >= static_cast<int>(state.roundsToWin));
            return plausible && m_armed && !decided;
        }

    private:
        int32_t m_previousTimer = -1;
        uint32_t m_previousType = ~0u;
        bool m_armed = false;
    };

    constexpr double kTargetFps = 59.94;
    constexpr uint64_t kReportNs = 30000000000ull;
    struct Counters
    {
        uint64_t presents = 0;
        std::array<uint64_t, 4> cycles{}; // EE, VU1, GS frontend, GL backend CPU thread counters
    };
    struct Window
    {
        uint64_t fight = 0, beginNs = 0, lastNs = 0, frames = 0, over20 = 0, over33 = 0, maxNs = 0;
        int stage = -1;
        const char *mode = "unknown";
        Counters begin{};

        double seconds() const { return (lastNs - beginNs) / 1e9; }
        double fps() const { return seconds() > 0 ? frames / seconds() : 0; }
        double speed() const { return 100.0 * fps() / kTargetFps; }
        double presentFps(const Counters &end) const
        {
            return seconds() > 0 ? (end.presents - begin.presents) / seconds() : 0;
        }
        // This is a coarse CPU-thread indication, not GPU hardware utilization. Similar costs are mixed;
        // a healthy/paced fight has no limit. Missing thread counters must never blame a processor.
        const char *limit(const Counters &end) const
        {
            if (speed() >= 97.0) return "none";
            // The peer/network can hold an online frame. Relative local CPU cycles cannot prove that
            // this PC caused the slowdown; the existing NETSUMMARY lines carry session waits separately.
            if (std::strcmp(mode, "online") == 0) return "unknown";
            std::array<uint64_t, 4> work{};
            for (size_t i = 0; i < work.size(); ++i)
                work[i] = end.cycles[i] >= begin.cycles[i] ? end.cycles[i] - begin.cycles[i] : 0;
            const auto best = std::max_element(work.begin(), work.end());
            if (*best == 0) return "unknown";
            const auto index = static_cast<size_t>(best - work.begin());
            // Do not mistake a tiny sample or a tie for evidence of one slow component.
            uint64_t second = 0;
            for (size_t i = 0; i < work.size(); ++i)
                if (i != index) second = std::max(second, work[i]);
            if (second > *best * 9u / 10u) return "mixed";
            constexpr const char *names[] = {"EE", "VU1", "GS", "GL"};
            return names[index];
        }
    };

    struct ReportRecord
    {
        Window window{};
        Counters end{};
        std::array<char, 16> mode{};
        bool ending = false;
    };

    // One EE producer, one log writer. The fixed queue keeps output locks/allocation/file I/O off EE.
    // Close only after the producer has stopped; the consumer drains every published record first.
    template <size_t Capacity = 64>
    class ReportQueue
    {
    public:
        static_assert(Capacity > 0);
        bool tryPush(const char *event, const Window &window, const Counters &end) noexcept
        {
            if (m_closed.load(std::memory_order_acquire)) return false;
            const uint64_t head = m_head.load(std::memory_order_relaxed);
            if (head - m_tail.load(std::memory_order_acquire) == Capacity)
            {
                m_dropped.fetch_add(1, std::memory_order_relaxed);
                return false; // never wait for a slow or blocked output sink
            }
            ReportRecord &slot = m_records[head % Capacity];
            slot.window = window;
            slot.end = end;
            slot.ending = std::strcmp(event, "end") == 0;
            std::strncpy(slot.mode.data(), window.mode, slot.mode.size() - 1);
            slot.mode.back() = '\0';
            slot.window.mode = nullptr;
            m_head.store(head + 1, std::memory_order_release);
            m_wake.fetch_add(1, std::memory_order_release);
            m_wake.notify_one();
            return true;
        }
        bool tryPop(ReportRecord &record) noexcept
        {
            const uint64_t tail = m_tail.load(std::memory_order_relaxed);
            if (tail == m_head.load(std::memory_order_acquire)) return false;
            record = m_records[tail % Capacity];
            record.window.mode = record.mode.data(); // never retain a pointer to the reused queue slot
            m_tail.store(tail + 1, std::memory_order_release);
            return true;
        }
        bool waitPop(ReportRecord &record) noexcept
        {
            for (;;)
            {
                const uint64_t wake = m_wake.load(std::memory_order_acquire);
                if (tryPop(record)) return true;
                // Close may appear after the empty check, following a final tail publication.
                // Acquiring close then rechecking head drains that last record before exiting.
                if (m_closed.load(std::memory_order_acquire)) return tryPop(record);
                // Publication/close between the empty check and wait changes wake: no lost wakeup,
                // polling timeout, or recurring wake while a player is in menus.
                m_wake.wait(wake, std::memory_order_acquire);
            }
        }
        void close() noexcept
        {
            m_closed.store(true, std::memory_order_release);
            m_wake.fetch_add(1, std::memory_order_release);
            m_wake.notify_one();
        }
        uint64_t dropped() const noexcept { return m_dropped.load(std::memory_order_relaxed); }

    private:
        std::array<ReportRecord, Capacity> m_records{};
        std::atomic<uint64_t> m_head{0}, m_tail{0}, m_wake{0}, m_dropped{0};
        std::atomic<bool> m_closed{false};
    };

    class Tracker
    {
    public:
        bool active() const { return m_active; }
        const Window &window() const { return m_window; }
        // Save existing thread counters at live frame boundaries so an end record cannot charge a later
        // loading/menu/cleanup pause to the last fight window. There are no per-draw timing probes.
        template <class Take, class Emit>
        void sample(bool fighting, int stage, const char *mode, uint64_t now, Take take, Emit emit)
        {
            if (!fighting)
            {
                finish(take, emit);
                return;
            }
            if (m_active && ((stage >= 0 && m_window.stage >= 0 && stage != m_window.stage) ||
                             std::strcmp(mode, m_window.mode) != 0))
                finish(take, emit);
            m_end = take();
            if (!m_active)
            {
                m_active = true;
                m_window = {};
                m_window.fight = ++m_fights;
                m_window.beginNs = m_window.lastNs = now;
                m_window.stage = stage;
                m_window.mode = mode;
                m_window.begin = m_end;
                return; // first sample is a baseline, never count the stage loading interval
            }
            const uint64_t dt = now - m_window.lastNs;
            m_window.lastNs = now;
            ++m_window.frames;
            m_window.over20 += dt > 20000000ull;
            m_window.over33 += dt > 33000000ull;
            m_window.maxNs = std::max(m_window.maxNs, dt);
            if (stage >= 0) m_window.stage = stage;
            if (now - m_window.beginNs >= kReportNs)
            {
                const Counters end = m_end;
                emit("interval", m_window, end);
                const auto previous = m_window;
                m_window = {};
                m_window.fight = previous.fight;
                m_window.beginNs = m_window.lastNs = now;
                m_window.stage = previous.stage;
                m_window.mode = previous.mode;
                m_window.begin = end;
            }
        }
        template <class Take, class Emit>
        void finish(Take take, Emit emit)
        {
            (void)take;
            if (!m_active) return;
            // Ending at the last fight sample excludes the following loading/menu/cleanup pause.
            emit("end", m_window, m_end);
            m_active = false;
        }

    private:
        bool m_active = false;
        uint64_t m_fights = 0;
        Window m_window;
        Counters m_end{};
    };
}
