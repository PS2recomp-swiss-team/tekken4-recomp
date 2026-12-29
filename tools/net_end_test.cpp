// The end of a netplay game, with the real runtime/tekken4_net.cpp. Built and run by tools/test_net_end.py.
//   net_end_test log <log file>                 no session: lines in the async log, then the normal end
//   net_end_test idle <log file>                the same, with everything already written before the end
//   net_end_test host <port> <net log>          P1 of a keyed session: says why and how fast it lost the other game
//   net_end_test close <port> <log> <net log>   P2: 90 frames, then the player closes the window (quick_exit)
//   net_end_test hang <port> <log> <net log>    the same, but a later exit step never returns
//   net_end_test stand <port> <net log>         P2: 60 frames, then it waits for an input that never comes ("waiting");
//                                               a line on stdin closes its window
//   net_end_test alone <port> <net log>         P2 without an opponent: the same while it waits for the handshake
//   net_end_test mute <port> <net log>          P1 whose game hangs after 60 frames; its connection still answers
#include "../runtime/tekken4_net.h"

#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <thread>

using Clock = std::chrono::steady_clock;

static std::atomic<bool> g_closing{false}; // PS2Runtime::isStopRequested() in the game

static bool session(bool host, int port, const char *netLog)
{
    t4net::Config c;
    c.role = host ? t4net::Role::Host : t4net::Role::Join;
    c.port = static_cast<uint16_t>(host ? port : 0);
    if (!host)
        c.peer = "127.0.0.1:" + std::to_string(port);
    c.bind = "127.0.0.1";
    c.delaySetting = 2;
    c.buildId = 0x7e57;
    c.key = "the key of a lobby match";
    c.connectTimeoutS = 30;
    c.logPath = netLog;
    c.closing = [] { return g_closing.load(); };
    if (!t4net::start(c) || !t4net::waitConnected())
    {
        std::printf("no session: %s\n", t4net::failure() ? t4net::failure() : "?");
        return false;
    }
    t4net::setInputBase(static_cast<uint32_t>(t4net::agreeDelay(300)));
    return true;
}

int main(int argc, char **argv)
{
    const char *mode = argc > 1 ? argv[1] : "";
    const bool stand = !std::strcmp(mode, "stand"), mute = !std::strcmp(mode, "mute");
    if ((stand || !std::strcmp(mode, "alone")) && argc == 4)
    {
        // As in PS2Runtime::run(): closing the window asks the game thread to stop, then waits for it.
        const auto waiting = [] { std::printf("waiting\n"), std::fflush(stdout); };
        if (!stand)
            waiting();
        std::thread game([&]
        {
            if (!session(false, std::atoi(argv[2]), argv[3]))
                return;
            for (uint32_t f = 2; f < 62; ++f)
            {
                t4net::setLocal(f, {});
                t4net::waitRemote(f - 2, UINT32_MAX);
                std::this_thread::sleep_for(std::chrono::milliseconds(8));
            }
            waiting();
            for (uint32_t f = 62; !g_closing && !t4net::peerLost(); ++f)
            {
                t4net::setLocal(f, {});
                t4net::waitRemote(f, UINT32_MAX);
            }
        });
        std::getchar();
        std::printf("closing\n");
        std::fflush(stdout);
        g_closing = true;
        game.join();
        std::quick_exit(0);
    }
    if ((mute || !std::strcmp(mode, "host")) && argc == 4)
    {
        if (!session(true, std::atoi(argv[2]), argv[3]))
            return 2;
        auto heard = Clock::now();
        uint32_t known = 0;
        for (uint32_t f = 2; !t4net::peerLost(); ++f)
        {
            if (!mute || f < 62)
                t4net::setLocal(f, {});
            if (t4net::remoteContig() != known)
                known = t4net::remoteContig(), heard = Clock::now();
            std::this_thread::sleep_for(std::chrono::milliseconds(16));
        }
        const auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(Clock::now() - heard).count();
        std::printf("lost %s after %lld ms\n", t4net::lostReason(), static_cast<long long>(ms));
        std::fflush(stdout);
        std::_Exit(0);
    }
    const bool idle = !std::strcmp(mode, "idle");
    const bool log = (idle || !std::strcmp(mode, "log")) && argc == 3;
    const bool hang = !std::strcmp(mode, "hang") && argc == 5;
    if (!log && !hang && !(!std::strcmp(mode, "close") && argc == 5))
        return 1;
    if (hang)
        std::at_quick_exit([] { std::this_thread::sleep_for(std::chrono::hours(1)); }); // registered first: runs last
    FILE *out = t4net::openAsyncLog(argv[log ? 2 : 3]);
    if (!out || (!log && !session(false, std::atoi(argv[2]), argv[4])))
        return 2;
    for (uint32_t f = 2; f < 92; ++f)
    {
        if (!log)
            t4net::setLocal(f, {});
        std::fprintf(out, "f=%u\n", f);
        if (f % 30 == 0)
            std::fflush(out);
        std::this_thread::sleep_for(std::chrono::milliseconds(8));
    }
    const bool written = idle || !std::strcmp(mode, "close");
    if (!written)
        std::fflush(out);
    else
        std::fprintf(out, "the last line\n"), std::fflush(out);
    std::this_thread::sleep_for(std::chrono::milliseconds(300)); // the log writer has nothing left and waits
    if (!written)
        std::fprintf(out, "the last line\n"); // still in the stream's buffer
    std::printf("closing\n");
    std::fflush(stdout);
    std::quick_exit(0);
}
