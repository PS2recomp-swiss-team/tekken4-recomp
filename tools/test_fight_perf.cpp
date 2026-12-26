// Native deterministic tests and the bounded normal-path microbenchmark. No game data required.
// clang++ -std=c++20 -O2 tools/test_fight_perf.cpp -o build/fight_perf_test.exe
#include "../runtime/tekken4_fight_perf.h"
#include "../runtime/tekken4_match_state.h"
#include <cassert>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <filesystem>
#include <mutex>
#include <thread>
#include <vector>
#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#endif

using namespace tekken4_fight_perf;
struct Record { const char *event; Window window; Counters end; };
int main(int argc, char **argv)
{
    FightGate gate;
    tekken4_match::Sample state;
    state.pointersOk = true; state.scene = 4; state.roundsToWin = 2; state.round = 1;
    state.timer = 3600; state.health[0] = state.health[1] = 165 * 65536;
    assert(gate.sample(state, 3, false));
    state.timer = -1;
    assert(gate.sample(state, 3, false)); // infinite VS timer is a fight
    assert(!gate.sample(state, 3, true)); // a movie is not a fight
    state.timer = 3600;
    assert(!gate.sample(state, 2, false)); // Story prologue with plausible but stale match objects
    --state.timer;
    assert(gate.sample(state, 2, false));
    state.health[0] = -1;
    assert(!gate.sample(state, 3, false));
    state.health[0] = 165 * 65536; state.round = 0;
    assert(!gate.sample(state, 3, false));
    state.round = 1; state.code = 1; state.wins[0] = 2;
    assert(!gate.sample(state, 3, false)); // match end before scene exit
    assert(!gate.sample(state, 3, false)); // win pose remains excluded
    state.code = 0; state.wins[0] = 0;
    assert(gate.sample(state, 3, false)); // rematch on same stage
    Tracker t;
    Counters counters;
    int takes = 0;
    std::vector<Record> records;
    auto take = [&] { ++takes; return counters; };
    auto emit = [&](const char *event, const Window &window, const Counters &end)
    { records.push_back({event, window, end}); };
    t.sample(false, -1, "VS", 0, take, emit);
    assert(takes == 0 && records.empty()); // menus are free and do not become a fight
    t.sample(true, 6, "VS", 1000000000, take, emit);
    for (int i = 1; i <= 1800; ++i)
    {
        counters.presents = i;
        counters.cycles[0] += 1000000;
        t.sample(true, 6, "VS", 1000000000ull + 16666667ull * i, take, emit);
    }
    assert(records.size() == 1 && records[0].window.frames == 1800);
    assert(records[0].window.speed() > 99 && records[0].window.speed() < 101);
    assert(records[0].window.over20 == 0 && records[0].window.over33 == 0);
    assert(std::string(records[0].window.limit(records[0].end)) == "none");
    counters.presents += 3;
    counters.cycles[0] += 3000000;
    const uint64_t begin = 1000000000ull + 16666667ull * 1800;
    t.sample(true, 6, "VS", begin + 20000000, take, emit);
    t.sample(true, 6, "VS", begin + 40000001, take, emit);
    t.sample(true, 6, "VS", begin + 80000001, take, emit);
    counters.presents += 900; // pretend menu/cleanup delay; finish must use the saved fight snapshot
    counters.cycles[0] += 900000000;
    t.sample(false, -1, "VS", begin + 5000000000ull, take, emit);
    assert(records.size() == 2 && records.back().window.frames == 3);
    assert(records.back().window.over20 == 2 && records.back().window.over33 == 1);
    assert(records.back().end.presents == 1803);
    assert(records.back().window.maxNs == 40000000);
    assert(records.back().window.seconds() < .081);
    assert(std::string(records.back().window.limit(records.back().end)) == "EE");
    t.finish(take, emit);
    assert(records.size() == 2); // shutdown after scene exit never duplicates the tail

    t.sample(true, 2, "VS", 100000000000, take, emit);
    t.sample(true, 2, "VS", 100025000000, take, emit);
    t.sample(true, 6, "VS", 100050000000, take, emit);
    assert(records.size() == 3 && records.back().window.stage == 2);
    assert(t.window().fight == 3 && t.window().stage == 6);
    t.sample(true, 6, "Story", 100075000000, take, emit);
    assert(records.size() == 4 && std::string(t.window().mode) == "Story");
    t.finish(take, emit);
    assert(records.size() == 5); // even a zero-duration fight has one end event

    Window slow;
    slow.frames = 100; slow.lastNs = 2500000000;
    Counters cost;
    assert(std::string(slow.limit(cost)) == "unknown");
    cost.cycles = {100, 200, 190, 0};
    assert(std::string(slow.limit(cost)) == "mixed");
    cost.cycles = {100, 400, 190, 0};
    assert(std::string(slow.limit(cost)) == "VU1");
    cost.cycles = {100, 200, 490, 0};
    assert(std::string(slow.limit(cost)) == "GS");
    cost.cycles = {100, 200, 190, 900};
    assert(std::string(slow.limit(cost)) == "GL");
    slow.mode = "online";
    assert(std::string(slow.limit(cost)) == "unknown");
    ReportQueue<2> queue;
    ReportRecord first, second, third;
    Window queued;
    char temporaryMode[] = "VS";
    queued.mode = temporaryMode; queued.fight = 7; queued.frames = 42;
    assert(queue.tryPush("interval", queued, counters));
    temporaryMode[0] = 'X';
    queued.mode = "Story"; queued.fight = 8;
    assert(queue.tryPush("end", queued, counters));
    assert(!queue.tryPush("end", queued, counters));
    assert(queue.dropped() == 1);
    assert(queue.tryPop(first));
    assert(first.window.fight == 7 && first.window.frames == 42 && !first.ending);
    assert(std::string(first.window.mode) == "VS");
    queued.mode = "online"; queued.fight = 9;
    assert(queue.tryPush("end", queued, counters));
    assert(std::string(first.window.mode) == "VS"); // popped copy survives queue-slot reuse
    queue.close();
    assert(queue.waitPop(second) && second.ending && second.window.fight == 8);
    assert(queue.waitPop(third) && third.window.fight == 9 && std::string(third.window.mode) == "online");
    assert(!queue.waitPop(third));
    assert(!queue.tryPush("end", queued, counters));
    queue.close();
    assert(!queue.waitPop(third));

    ReportQueue<8> concurrent;
    constexpr uint64_t totalRecords = 20000;
    uint64_t consumed = 0;
    bool ordered = true;
    std::thread reader([&]
    {
        ReportRecord record;
        while (concurrent.waitPop(record))
        {
            ++consumed;
            ordered &= record.window.fight == consumed && std::string(record.window.mode) == "VS";
            ordered &= record.ending == (consumed == totalRecords);
        }
    });
    queued.mode = "VS";
    for (uint64_t sequence = 1; sequence <= totalRecords; ++sequence)
    {
        queued.fight = sequence;
        while (!concurrent.tryPush(sequence == totalRecords ? "end" : "interval", queued, counters))
            std::this_thread::yield(); // test-only retry; real EE never waits for log output
    }
    concurrent.close(); // final publication may race the consumer's empty/closed check
    reader.join();
    assert(consumed == totalRecords);
    assert(ordered);
    std::puts("PASS: 47 native fight/queue assertions plus 20000 concurrent ordered records (drain, close, ownership, overflow)");

    if (argc == 1) return 0;
#ifdef _WIN32
    const bool cadence = std::strcmp(argv[1], "--benchmark-cadence") == 0;
    const bool crossThreads = std::strcmp(argv[1], "--benchmark-cross-threads") == 0;
    const bool enqueue = crossThreads || std::strcmp(argv[1], "--benchmark-enqueue") == 0;
    SetPriorityClass(GetCurrentProcess(), BELOW_NORMAL_PRIORITY_CLASS);
    void *handles[4]{};
    std::array<std::thread, 3> cpuWorkers;
    std::array<std::atomic<uint64_t>, 3> workerResults{};
    std::atomic<bool> stopCpuWorkers{false};
    std::atomic<unsigned> readyCpuWorkers{0};
    const auto stopWorkers = [&]
    {
        stopCpuWorkers.store(true, std::memory_order_release);
        for (auto &worker : cpuWorkers)
            if (worker.joinable()) worker.join();
    };
    assert(DuplicateHandle(GetCurrentProcess(), GetCurrentThread(), GetCurrentProcess(), &handles[0],
                           0, FALSE, DUPLICATE_SAME_ACCESS));
    if (crossThreads)
    {
        for (size_t workerIndex = 0; workerIndex < cpuWorkers.size(); ++workerIndex)
            cpuWorkers[workerIndex] = std::thread([&, workerIndex]
            {
                // The process is BelowNormal before these workers start. Three bounded busy workers
                // plus the sampler approximate querying active EE/VU1/GS/GL threads without a game.
                void *handle = nullptr;
                assert(DuplicateHandle(GetCurrentProcess(), GetCurrentThread(), GetCurrentProcess(), &handle,
                                       0, FALSE, DUPLICATE_SAME_ACCESS));
                handles[workerIndex + 1] = handle;
                readyCpuWorkers.fetch_add(1, std::memory_order_release);
                readyCpuWorkers.notify_one();
                uint64_t value = workerIndex + 1;
                while (!stopCpuWorkers.load(std::memory_order_acquire))
                    for (unsigned step = 0; step < 4096; ++step)
                    {
                        value ^= value << 13;
                        value ^= value >> 7;
                        value ^= value << 17;
                    }
                workerResults[workerIndex].store(value, std::memory_order_relaxed);
            });
        for (unsigned ready = readyCpuWorkers.load(std::memory_order_acquire); ready != cpuWorkers.size();
             ready = readyCpuWorkers.load(std::memory_order_acquire))
            readyCpuWorkers.wait(ready, std::memory_order_acquire);
        for (size_t part = 0; part < 4; ++part)
            for (size_t other = part + 1; other < 4; ++other)
                assert(GetThreadId(handles[part]) != GetThreadId(handles[other]));
    }
    else
        for (size_t part = 1; part < 4; ++part)
            assert(DuplicateHandle(GetCurrentProcess(), GetCurrentThread(), GetCurrentProcess(), &handles[part],
                               0, FALSE, DUPLICATE_SAME_ACCESS));
    std::mutex mutex;
    std::array<std::atomic<void *>, 4> publishedHandles{};
    for (size_t part = 0; part < 4; ++part) publishedHandles[part].store(handles[part]);
    std::atomic<uint64_t> presents{0};
    std::vector<uint8_t> ram(32u * 1024u * 1024u);
    const auto wr32 = [&](uint32_t address, uint32_t value) { std::memcpy(ram.data() + address, &value, 4); };
    wr32(tekken4_match::kScene, 4);
    wr32(tekken4_match::kRoundsToWin, 2);
    wr32(tekken4_match::kRoundNumber, 1);
    wr32(tekken4_match::kRoundTimer, 3600);
    wr32(tekken4_match::kGameState, 3);
    for (unsigned side = 0; side < 2; ++side)
    {
        wr32(tekken4_match::kPlayerTable + side * 4, tekken4_match::kPlayerStatic[side]);
        wr32(tekken4_match::kPlayerStatic[side] + tekken4_match::kOffSide, side);
        wr32(tekken4_match::kPlayerStatic[side] + tekken4_match::kOffHealth, 165 * 65536);
    }
    uint64_t emitted = 0;
    Tracker bench;
    FightGate benchGate;
    const auto clockNs = [] { return static_cast<uint64_t>(std::chrono::duration_cast<std::chrono::nanoseconds>(
        std::chrono::steady_clock::now().time_since_epoch()).count()); };
    std::FILE *cadenceLog = nullptr;
    if (cadence)
    {
        // The executable lives in the untracked build directory. This is ordinary launcher-style file
        // output: fprintf + fflush, without forcing physical disk persistence after every report.
        const auto path = std::filesystem::path(argv[0]).parent_path() / "fight_perf_benchmark_cadence.log";
        cadenceLog = std::fopen(path.string().c_str(), "w");
        if (!cadenceLog)
        {
            std::perror("opening cadence benchmark log");
            stopWorkers();
            for (auto handle : handles) CloseHandle(handle);
            return 3;
        }
    }
    uint64_t emissionNs = 0, maximumEmissionNs = 0;
    ReportQueue<> benchmarkReports;
    std::atomic<uint64_t> written{0};
    std::thread benchmarkWriter;
    if (enqueue)
        benchmarkWriter = std::thread([&]
        {
            ReportRecord record;
            while (benchmarkReports.waitPop(record)) written.fetch_add(1, std::memory_order_relaxed);
        });
    const auto takeBenchCounters = [&]
    {
        Counters end;
        end.presents = presents.load(std::memory_order_relaxed);
        std::unique_lock lock(mutex, std::defer_lock);
        if (!enqueue) lock.lock(); // retain the old baseline; async runtime samples published handles lock-free
        for (size_t part = 0; part < 4; ++part)
        {
            unsigned long long cycles = 0;
            void *handle = enqueue ? publishedHandles[part].load(std::memory_order_acquire) : handles[part];
            QueryThreadCycleTime(handle, &cycles);
            end.cycles[part] = cycles;
        }
        return end;
    };
    const auto emitBenchmark = [&](const char *event, const Window &w, const Counters &end)
    {
        ++emitted;
        if (enqueue)
        {
            const uint64_t enqueueStart = clockNs();
            benchmarkReports.tryPush(event, w, end);
            const uint64_t elapsed = clockNs() - enqueueStart;
            emissionNs += elapsed;
            maximumEmissionNs = std::max(maximumEmissionNs, elapsed);
            return;
        }
        if (!cadence) return;
        const uint64_t emissionStart = clockNs();
        const auto stageName = [](int stage)
        {
            constexpr const char *names[] = {"Airport", "Building", "Mall", "Jungle", "Shinjuku", "Beach",
                "Laboratory", "Parking_Area", "Underground", "Arena"};
            if (stage >= 0 && stage < 10) return names[stage];
            return stage == 16 ? "Hon-Maru" : "unknown";
        };
        if (!w.frames)
        {
            std::fprintf(cadenceLog, "[fight-perf] event=%s fight=%llu seconds=0 frames=0 stage=%s mode=%s empty_tail=1\n",
                event, static_cast<unsigned long long>(w.fight), stageName(w.stage), w.mode);
        }
        else
        {
            // Same field formatting and calculations as emitFight in patch 99p, with a private build file
            // instead of stdout so the measurement includes normal log writing and flushing.
            const double n = static_cast<double>(w.frames);
            double cycles[4]{};
            for (size_t part = 0; part < 4; ++part)
                cycles[part] = n && end.cycles[part] >= w.begin.cycles[part] ?
                    (end.cycles[part] - w.begin.cycles[part]) / (n * 1e6) : 0;
            std::fprintf(cadenceLog, "[fight-perf] event=%s fight=%llu seconds=%.3f frames=%llu game_fps=%.2f game_speed=%.0f "
                "present_fps=%.2f over20_pct=%.2f over33_pct=%.2f max_ms=%.2f stage=%s mode=%s limit=%s "
                "ee_mcyc=%.3f vu1_mcyc=%.3f gs_mcyc=%.3f gl_mcyc=%.3f limit_source=thread_cycles | game speed %.0f %%\n",
                event, static_cast<unsigned long long>(w.fight), w.seconds(), static_cast<unsigned long long>(w.frames),
                w.fps(), w.speed(), w.presentFps(end), n ? 100.0 * w.over20 / n : 0,
                n ? 100.0 * w.over33 / n : 0, w.maxNs / 1e6, stageName(w.stage), w.mode, w.limit(end),
                cycles[0], cycles[1], cycles[2], cycles[3], w.speed());
        }
        std::fflush(cadenceLog);
        const uint64_t elapsed = clockNs() - emissionStart;
        emissionNs += elapsed;
        maximumEmissionNs = std::max(maximumEmissionNs, elapsed);
    };
    const auto start = clockNs();
    constexpr unsigned iterations = 200000;
    for (unsigned i = 0; i < iterations; ++i)
    {
        // Same normal frame path: guest scene/selection reads, steady clock, relaxed present counter,
        // 4 existing OS thread-cycle counters and bounded window accounting. Async modes use published
        // handles without the old registration mutex; cross-thread mode samples three active workers.
        const auto state = tekken4_match::read(i, ram.data());
        const auto type = tekken4_match::rd32(ram.data(), tekken4_match::kGameState);
        const bool fight = benchGate.sample(state, type, false);
        const uint64_t observedNow = clockNs(); // retain the real steady-clock query in both modes
        constexpr uint64_t simulatedFrameNs = 16683350; // about 59.94 game frames per second
        const uint64_t frameNow = cadence || enqueue ? start + simulatedFrameNs * i : observedNow;
        bench.sample(fight, state.stage, "VS", frameNow, takeBenchCounters, emitBenchmark);
        presents.fetch_add(1, std::memory_order_relaxed);
    }
    if (cadence || enqueue) bench.finish(takeBenchCounters, emitBenchmark);
    const double msPerFrame = (clockNs() - start) / (1e6 * iterations);
    if (enqueue)
    {
        benchmarkReports.close();
        benchmarkWriter.join();
    }
    if (cadenceLog) std::fclose(cadenceLog);
    stopWorkers();
    for (auto handle : handles) CloseHandle(handle);
    if (enqueue)
    {
        std::printf("normal sampler async enqueue%s cost_ms_per_frame=%.6f iterations=%u threshold_ms=0.05 "
                    "reports=%llu written=%llu dropped=%llu enqueue_mean_ms=%.6f enqueue_max_ms=%.6f\n",
                    crossThreads ? " cross_threads=4 active_workers=3" : "",
                    msPerFrame, iterations, static_cast<unsigned long long>(emitted),
                    static_cast<unsigned long long>(written.load()),
                    static_cast<unsigned long long>(benchmarkReports.dropped()),
                    emitted ? emissionNs / (1e6 * emitted) : 0, maximumEmissionNs / 1e6);
        return msPerFrame < 0.05 && emitted > 0 && written.load() == emitted ? 0 : 2;
    }
    if (cadence)
    {
        std::printf("normal sampler with log cadence cost_ms_per_frame=%.6f iterations=%u threshold_ms=0.05 "
                    "reports=%llu emission_mean_ms=%.6f emission_max_ms=%.6f\n",
                    msPerFrame, iterations, static_cast<unsigned long long>(emitted),
                    emitted ? emissionNs / (1e6 * emitted) : 0, maximumEmissionNs / 1e6);
        return msPerFrame < 0.05 && emitted > 0 ? 0 : 2;
    }
    std::printf("normal sampler cost_ms_per_frame=%.6f iterations=%u threshold_ms=0.05 reports=%llu\n",
                msPerFrame, iterations, static_cast<unsigned long long>(emitted));
    return msPerFrame < 0.05 ? 0 : 2;
#endif
}
