#include "runtime/ps2_host_wait.h"
#include <cassert>
#include <chrono>
#include <cstdio>
#include <thread>
#include <cstdlib>
#include <cstring>
#define NOMINMAX
#define WIN32_LEAN_AND_MEAN
#include <windows.h>

// Inject the failure that older Windows versions return for HIGH_RESOLUTION.
// Leave the fallback timer, event, waits and scheduler policy intact.
static bool forceCoarse, highResolution;
static unsigned attempts;
static HANDLE createTimer(LPSECURITY_ATTRIBUTES attrs, LPCWSTR name, DWORD flags, DWORD access)
{
    assert(flags == 0x2);
    ++attempts;
    HANDLE h = forceCoarse ? nullptr : CreateWaitableTimerExW(attrs, name, flags, access);
    highResolution = h != nullptr;
    return h;
}
#define CreateWaitableTimerExW createTimer
#include "ps2_host_wait.cpp"
#undef CreateWaitableTimerExW

using namespace std::chrono_literals;
int main(int argc, char **argv)
{
    assert(argc == 2);
    forceCoarse = std::strcmp(argv[1], "coarse") == 0;
    assert(_putenv_s("PS2X_PACING_SPIN_US", "") == 0);
    const auto tail = ps2_host_wait::pacingTail();
    assert(attempts == 1);
    assert(tail == (highResolution ? 100us : 1500us));
    assert(_putenv_s("PS2X_PACING_SPIN_US", "5000") == 0);
    assert(ps2_host_wait::pacingTail() == tail);
    assert(_putenv_s("PS2X_PACING_SPIN_US", "0") == 0);
    assert(ps2_host_wait::pacingTail() == 0us);
    std::printf("%s pacing tail=%lld us\n", argv[1], static_cast<long long>(tail.count()));
    using Clock = std::chrono::steady_clock;
    ps2_host_wait::WakeEvent wake;
    wake.notify(); // signal before the caller starts waiting must not be lost
    auto start = Clock::now();
    assert(wake.waitUntil(start + 1s));
    assert(Clock::now() - start < 500ms);
    std::thread sender([&] { std::this_thread::sleep_for(10ms); wake.notify(); });
    start = Clock::now();
    assert(wake.waitUntil(start + 1s));
    sender.join();
    assert(Clock::now() - start < 500ms);
    start = Clock::now();
    assert(!wake.waitUntil(start + 20ms));
    const auto elapsed = Clock::now() - start;
    assert(elapsed >= 19ms && elapsed < 500ms);
    assert(!wake.waitUntil(Clock::now() - 1ms));
    for (unsigned i = 0; i < 100; ++i)
    {
        std::thread racing([&] { wake.notify(); });
        assert(wake.waitUntil(Clock::now() + 1s));
        racing.join();
    }
    assert(attempts == 1); // Capability check and all sleeps used the same timer.
    std::printf("host wait: pre-signal, interrupt, timeout, past deadline, 100 handoff races all passed; 20ms timer=%.3fms\n",
                std::chrono::duration<double, std::milli>(elapsed).count());
}
