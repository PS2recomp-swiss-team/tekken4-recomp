#include "runtime/ps2_host_wait.h"
#include <cassert>
#include <chrono>
#include <cstdio>
#include <thread>
using namespace std::chrono_literals;
int main()
{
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
    std::printf("host wait: pre-signal, interrupt, timeout, past deadline, 100 handoff races all passed; 20ms timer=%.3fms\n",
                std::chrono::duration<double, std::milli>(elapsed).count());
}
