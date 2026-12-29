// Unit test of runtime/tekken4_rematch.h (the rematch question's rule) and of the per-match result files of
// runtime/tekken4_online_result.h. No game, no network: two "PCs" are fed the same confirmed inputs in different
// chunkings (as netplay delivers them) and must decide the same thing on the same frame.
// Built and run by tools/test_rematch_question.py.
#include "../runtime/tekken4_online_result.h"
#include "../runtime/tekken4_rematch.h"

#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <functional>
#include <string>
#include <thread>
#include <vector>

namespace
{
    using namespace tekken4_rematch;
    int g_failures = 0;
#define CHECK(c)                                                                                                     \
    do                                                                                                               \
    {                                                                                                                \
        if (!(c))                                                                                                    \
        {                                                                                                            \
            std::printf("FAIL line %d: %s\n", __LINE__, #c);                                                         \
            ++g_failures;                                                                                            \
        }                                                                                                            \
    } while (0)

    using Pad = std::function<uint16_t(uint64_t)>;
    uint16_t none(uint64_t) { return 0; }

    // Feeds frames first..last (inclusive) and returns the decision frame (0 = none).
    uint64_t run(Question &q, uint64_t first, uint64_t last, const Pad &p1, const Pad &p2)
    {
        for (uint64_t g = first; g <= last; ++g)
            if (q.input(g, p1(g), p2(g)))
                return g;
        return 0;
    }

    Pad press(uint64_t at, uint16_t button, uint64_t hold = 4)
    {
        return [=](uint64_t g) { return static_cast<uint16_t>(g >= at && g < at + hold ? button : 0); };
    }

    void testBothYes()
    {
        Question q;
        CHECK(!q.have() && !q.gated(5000));
        CHECK(q.open(5000, 1));
        const Timing t;
        CHECK(q.openFrame() == 5000 + t.openDelay && q.deadline() == q.openFrame() + t.answerFrames);
        CHECK(!q.gated(q.openFrame() - 1) && q.gated(q.openFrame()) && q.gated(q.deadline() + 100000));
        const uint64_t o = q.openFrame();
        const uint64_t d = run(q, o, o + 2000, press(o + 100, kYesButton), press(o + 160, kYesButton));
        CHECK(d == o + 160);
        CHECK(q.outcome() == Outcome::Rematch && q.answer(0) == Answer::Yes && q.answer(1) == Answer::Yes);
        CHECK(q.answerFrame(0) == o + 100 && q.answerFrame(1) == o + 160);
        CHECK(q.gateEnd() == d + 1 + t.closeRematch);
        CHECK(q.gated(d) && q.gated(q.gateEnd() - 1) && !q.gated(q.gateEnd()));
        CHECK(!q.input(d + 1, kNoButton, kNoButton)); // nothing counts after the decision
        CHECK(q.outcome() == Outcome::Rematch);
        q.finishAt(q.gateEnd() - 1);
        CHECK(!q.over());
        q.finishAt(q.gateEnd());
        CHECK(q.over());
        // the next match of the session asks again
        CHECK(q.open(9000, 2));
        CHECK(q.matchIndex() == 2 && !q.decided() && q.answer(0) == Answer::None && q.gated(9000 + t.openDelay));
    }

    void testDeclineAndTimeout()
    {
        const Timing t;
        {
            Question q;
            q.open(100, 1);
            const uint64_t o = q.openFrame();
            // P1 says yes first, P2 says no: over at P2's frame, at once
            const uint64_t d = run(q, o, o + 2000, press(o + 50, kYesButton), press(o + 90, kNoButton));
            CHECK(d == o + 90 && q.outcome() == Outcome::Declined);
            CHECK(q.gateEnd() == d + 1 + t.closeEnd);
        }
        {
            Question q;
            q.open(100, 1);
            const uint64_t o = q.openFrame();
            // a single no is enough, the other player never answered
            const uint64_t d = run(q, o, o + 2000, none, press(o + 60, kNoButton));
            CHECK(d == o + 60 && q.outcome() == Outcome::Declined && q.answer(0) == Answer::None);
        }
        {
            Question q;
            q.open(100, 1);
            const uint64_t o = q.openFrame();
            // nobody answers: the deadline decides, on the deadline frame
            CHECK(q.secondsLeft(o) == (t.answerFrames + 59) / 60);
            const uint64_t d = run(q, o, o + 5000, none, none);
            CHECK(d == q.deadline() && q.outcome() == Outcome::TimedOut);
            CHECK(q.secondsLeft(d) == 0);
        }
        {
            Question q;
            q.open(100, 1);
            const uint64_t o = q.openFrame();
            // one yes alone is no rematch either
            const uint64_t d = run(q, o, o + 5000, press(o + 70, kYesButton), none);
            CHECK(d == q.deadline() && q.outcome() == Outcome::TimedOut && q.answer(0) == Answer::Yes);
        }
        {
            Question q;
            q.open(100, 1);
            const uint64_t o = q.openFrame();
            // a yes on the very last frame still counts
            const uint64_t d = run(q, o, o + 5000, press(o + 60, kYesButton), press(q.deadline(), kYesButton));
            CHECK(d == q.deadline() && q.outcome() == Outcome::Rematch);
        }
    }

    void testLockAndHeldButtons()
    {
        const Timing t;
        {
            Question q;
            q.open(100, 1);
            const uint64_t o = q.openFrame();
            // presses during the lock do not answer; the same button pressed again later does
            Pad p1 = [=](uint64_t g) { return static_cast<uint16_t>((g >= o + 5 && g < o + 9) || (g >= o + 80 && g < o + 84) ? kYesButton : 0); };
            const uint64_t d = run(q, o, o + 2000, p1, press(o + 100, kYesButton));
            CHECK(q.answerFrame(0) == o + 80 && d == o + 100);
        }
        {
            Question q;
            q.open(100, 1);
            const uint64_t o = q.openFrame();
            // a button held from before the opening through the lock answers only after it was let go
            Pad held = [=](uint64_t g) { return static_cast<uint16_t>(g < o + 200 || (g >= o + 230 && g < o + 234) ? kNoButton : 0); };
            const uint64_t d = run(q, o, o + 2000, held, none);
            CHECK(d == o + 230 && q.outcome() == Outcome::Declined);
        }
        {
            Question q;
            q.open(100, 1);
            const uint64_t o = q.openFrame();
            // exactly the first frame that counts
            const uint64_t d = run(q, o, o + 2000, press(o + t.inputLock, kNoButton, 1), none);
            CHECK(d == o + t.inputLock);
        }
        {
            Question q;
            q.open(100, 1);
            const uint64_t o = q.openFrame();
            // other buttons never answer; yes and no together is a no
            Pad junk = [](uint64_t) { return static_cast<uint16_t>(0x9FFFu & ~kYesButton & ~kNoButton); };
            Pad both = press(o + 120, static_cast<uint16_t>(kYesButton | kNoButton));
            const uint64_t d = run(q, o, o + 2000, junk, both);
            CHECK(d == o + 120 && q.outcome() == Outcome::Declined && q.answer(0) == Answer::None);
        }
    }

    // Two PCs: the same confirmed inputs, delivered in different chunks and with frames before the opening offered
    // too (ignored). Random mashing on both pads.
    void testTwoSidesAgree()
    {
        uint64_t x = 0x1234567u;
        const auto rnd = [&x]()
        {
            x ^= x << 13;
            x ^= x >> 7;
            x ^= x << 17;
            return x;
        };
        int outcomes[4] = {0, 0, 0, 0};
        for (int round = 0; round < 3000; ++round)
        {
            const uint64_t end = 1000 + rnd() % 100000;
            std::vector<uint16_t> p1(2000), p2(2000);
            const uint64_t density = 1 + rnd() % 400;
            for (size_t i = 0; i < p1.size(); ++i)
            {
                p1[i] = static_cast<uint16_t>(rnd() % density == 0 ? (rnd() & 0xFFFFu) : 0);
                p2[i] = static_cast<uint16_t>(rnd() % density == 0 ? (rnd() & 0xFFFFu) : 0);
                if (i && rnd() % 3 == 0)
                    p1[i] |= p1[i - 1]; // some held buttons
            }
            Question a, b;
            a.open(end, 1);
            b.open(end, 1);
            const uint64_t base = a.openFrame() - 50;
            // PC a: frame by frame from before the opening; PC b: late start, bursts
            for (uint64_t g = base; g < base + p1.size(); ++g)
                a.input(g, p1[g - base], p2[g - base]);
            uint64_t g = b.nextFrame();
            while (g < base + p1.size())
            {
                const uint64_t burst = 1 + rnd() % 40;
                for (uint64_t k = 0; k < burst && g < base + p1.size(); ++k, ++g)
                    b.input(g, p1[g - base], p2[g - base]);
            }
            CHECK(a.decided() && b.decided());
            CHECK(a.outcome() == b.outcome() && a.decisionFrame() == b.decisionFrame() && a.gateEnd() == b.gateEnd());
            CHECK(a.answer(0) == b.answer(0) && a.answer(1) == b.answer(1));
            CHECK(a.decisionFrame() >= a.openFrame() + a.timing().inputLock && a.decisionFrame() <= a.deadline());
            ++outcomes[static_cast<int>(a.outcome())];
        }
        CHECK(outcomes[1] > 0 && outcomes[2] > 0 && outcomes[3] > 0); // every outcome was reached
        std::printf("two sides: rematch %d, declined %d, timeout %d\n", outcomes[1], outcomes[2], outcomes[3]);
    }

    // The files are written by the result writer's own thread: wait for it, then read.
    std::string slurp(const std::string &path)
    {
        tekken4_online_result::drain();
        std::ifstream in(path, std::ios::binary);
        std::ostringstream all;
        all << in.rdbuf();
        return all.str();
    }

    // The launcher's -next file is read by the same thread four times a second: poll like the game does.
    bool nextWithin(int ms, uint32_t *k, std::string *id)
    {
        for (int waited = 0; waited <= ms; waited += 20)
        {
            if (tekken4_online_result::readNext(k, id))
                return true;
            std::this_thread::sleep_for(std::chrono::milliseconds(20));
        }
        return false;
    }

    void testResultFiles(const std::string &dir)
    {
        namespace r = tekken4_online_result;
        CHECK(r::pathFor("C:\\a.b\\t4_result.json", 1) == "C:\\a.b\\t4_result.json");
        CHECK(r::pathFor("C:\\a.b\\t4_result.json", 2) == "C:\\a.b\\t4_result-m2.json");
        CHECK(r::pathFor("C:\\a.b\\result", 3) == "C:\\a.b\\result-m3");
        CHECK(r::nextPath("x/t4_result.json") == "x/t4_result-next.json");
        uint32_t k = 0;
        std::string id;
        CHECK(r::parseNext("{\"index\": 2, \"match\": \"m6208516c8782\"}", &k, &id) && k == 2 && id == "m6208516c8782");
        CHECK(r::parseNext("{\"match\":\"A_b-9\",\"index\":3}\n", &k, &id) && k == 3 && id == "A_b-9");
        CHECK(!r::parseNext("{\"index\": 1, \"match\": \"x\"}", &k, &id));          // match 1 comes from the environment
        CHECK(!r::parseNext("{\"index\": 2, \"match\": \"..\\\\evil\"}", &k, &id)); // only plain ids
        CHECK(!r::parseNext("{\"index\": 2, \"match\": \"\"}", &k, &id));
        CHECK(!r::parseNext("{\"index\": 2}", &k, &id) && !r::parseNext("", &k, &id));

        const std::string base = dir + "/t4_result.json";
#ifdef _WIN32
        _putenv_s("TEKKEN4_NET_RESULT", base.c_str());
        _putenv_s("TEKKEN4_NET_MATCH", "first");
#else
        setenv("TEKKEN4_NET_RESULT", base.c_str(), 1);
        setenv("TEKKEN4_NET_MATCH", "first", 1);
#endif
        r::configure(0);
        r::started(0);
        CHECK(slurp(base).find("\"match\": \"first\"") != std::string::npos);
        CHECK(slurp(base).find("\"rematch\": \"off\"") != std::string::npos);
        tekken4_match::MatchEnd end;
        end.frame = 4000;
        end.winner = 0;
        end.score[0] = 2;
        end.score[1] = 1;
        end.consistent = true;
        CHECK(r::matchEnded(end, 30) == 1 && r::matchPending() && r::matchHashTarget() == 4020);
        r::confirmedHash(4020, 0xABCDu, true);
        r::finalizeMatch(1, 0, 100);
        CHECK(!r::matchPending());
        r::rematchState(1, "pending");
        CHECK(slurp(base).find("\"rematch\": \"pending\"") != std::string::npos);
        r::rematchState(1, "rematch");
        std::string one = slurp(base);
        CHECK(one.find("\"match_result_proven\": true") != std::string::npos && one.find("\"score\": [2, 1]") != std::string::npos);
        CHECK(one.find("\"rematch\": \"rematch\"") != std::string::npos && one.find("\"match_index\": 1") != std::string::npos);
        // the second match ends before the launcher named it: held, then written with the id
        end.frame = 9000;
        end.winner = 1;
        end.score[0] = 0;
        end.score[1] = 2;
        CHECK(r::matchEnded(end, 30) == 2);
        r::confirmedHash(9000, 0x1234u, true);
        r::finalizeMatch(1, 0, 250);
        const std::string second = r::pathFor(base, 2);
        CHECK(slurp(second).find("\"match\": null") != std::string::npos);
        CHECK(!r::readNext(&k, &id)); // no file yet
        {
            std::ofstream next(r::nextPath(base), std::ios::binary);
            next << "{\"index\": 2, \"match\": \"second\"}";
        }
        CHECK(nextWithin(3000, &k, &id) && k == 2 && id == "second");
        CHECK(!nextWithin(600, &k, &id)); // the same name again is not news
        std::string two = slurp(second);
        CHECK(two.find("\"match\": \"second\"") != std::string::npos && two.find("\"score\": [0, 2]") != std::string::npos);
        CHECK(two.find("\"match_index\": 2") != std::string::npos && two.find("\"winner\": 1") != std::string::npos);
        // match 1's file was not touched by match 2
        CHECK(slurp(base) == one);
        // a third match named before it ends
        {
            std::ofstream next(r::nextPath(base), std::ios::binary);
            next << "{\"index\": 3, \"match\": \"third\"}";
        }
        CHECK(nextWithin(3000, &k, &id) && k == 3);
        CHECK(slurp(r::pathFor(base, 3)).find("\"match\": \"third\"") != std::string::npos);
        r::rematchState(2, "declined");
        r::finish("rematch_declined", 9500);
        CHECK(slurp(second).find("\"rematch\": \"declined\"") != std::string::npos);
        CHECK(slurp(r::pathFor(base, 3)).find("\"reason\": \"rematch_declined\"") != std::string::npos);
        CHECK(r::matchEnded(end, 30) == 0); // the report is closed
    }
}

// The window is closed right after the deciding round: main() ends with std::quick_exit (patch 99o). The result must
// still reach the file (tools/test_rematch_question.py reads it after this process has ended).
void closeRightAfterTheEnd(const std::string &dir, bool decided)
{
    namespace r = tekken4_online_result;
#ifdef _WIN32
    _putenv_s("TEKKEN4_NET_RESULT", (dir + "/closed.json").c_str());
    _putenv_s("TEKKEN4_NET_MATCH", "closed");
#else
    setenv("TEKKEN4_NET_RESULT", (dir + "/closed.json").c_str(), 1);
    setenv("TEKKEN4_NET_MATCH", "closed", 1);
#endif
    r::configure(1);
    r::started(0);
    if (decided)
    {
        tekken4_match::MatchEnd end;
        end.frame = 4000;
        end.winner = 1;
        end.score[0] = 1;
        end.score[1] = 3;
        end.consistent = true;
        r::matchEnded(end, 30); // its state hash has not been compared yet
    }
    std::quick_exit(0);
}

int main(int argc, char **argv)
{
    if (argc > 2)
        closeRightAfterTheEnd(argv[1], std::string(argv[2]) == "decided");
    testBothYes();
    testDeclineAndTimeout();
    testLockAndHeldButtons();
    testTwoSidesAgree();
    if (argc > 1)
        testResultFiles(argv[1]);
    if (g_failures)
    {
        std::printf("%d check(s) failed\n", g_failures);
        return 1;
    }
    std::printf("all passed\n");
    return 0;
}
