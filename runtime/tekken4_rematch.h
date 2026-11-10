// Tekken 4 online: the rematch question in the game (docs/DIRECTFIGHT_T4.md "Rematch question in the game").
//
// After a match both players are asked "Rematch?" over the game's picture. The answer is not a message of its own:
// it is read from the two players' pad inputs that netplay exchanges for every frame anyway, on frames whose inputs
// both games have (confirmed frames). The same match end, the same inputs and the same rule give the same outcome
// on both PCs, at the same frame, with no clock and no extra packet involved.
//
// This header is the rule and nothing else: no game address, no netplay call, no drawing. The rollback loop
// (tekken4_rollback_overrides.cpp) feeds it; tools/rematch_question_test.cpp checks it without the game.
//
//   E            the frame the match was decided on (tekken4_match_state.h, confirmed frames only)
//   open         E + openDelay: the question shows; from here the frames run in lockstep and both players' inputs
//                reach the game as neutral (the answer buttons must not act in the game)
//   open + lock  the first frame an answer counts (a player still mashing after the KO does not answer by accident);
//                a button held since before must be let go first
//   deadline     open + answerFrames: no decision by then = no rematch (time out), the same on both PCs
//   D            the decision frame: the first frame after whose inputs a No exists, both said Yes, or the deadline
//   gate end     D + 1 + close: lockstep and the neutral inputs end (rematch), or the session ends (no rematch)
#pragma once

#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <mutex>

namespace tekken4_rematch
{
    // TEKKEN4_INGAME_REMATCH=1 (set by the launcher, on unless its own switch says 0) in a netplay session: this
    // game offers the question. It is used only when the peer's game offers it too (t4net::agreedFeatures).
    inline bool wantedByEnv()
    {
        const char *on = std::getenv("TEKKEN4_INGAME_REMATCH");
        const char *net = std::getenv("TEKKEN4_NET");
        return on && std::strcmp(on, "1") == 0 && net && *net;
    }

    constexpr uint16_t kYesButton = 1u << 14; // Cross (libpad order, active high: t4net::PadInput::buttons)
    constexpr uint16_t kNoButton = 1u << 13;  // Circle

    enum class Answer : uint8_t
    {
        None,
        Yes,
        No,
    };

    enum class Outcome : uint8_t
    {
        None,     // no question, or not decided yet
        Rematch,  // both said yes
        Declined, // a player said no
        TimedOut, // the deadline passed without a decision
    };

    inline const char *outcomeName(Outcome o)
    {
        return o == Outcome::Rematch ? "rematch" : o == Outcome::Declined ? "declined" : o == Outcome::TimedOut ? "timeout" : "none";
    }
    inline const char *answerName(Answer a) { return a == Answer::Yes ? "yes" : a == Answer::No ? "no" : "none"; }

    // Frames (59.94 per second). openDelay must stay above the largest prediction window plus input delay (12 + 15):
    // the match end is always confirmed long before a live frame reaches the question.
    struct Timing
    {
        uint32_t openDelay = 120;    // 2 s after the deciding frame
        uint32_t inputLock = 42;     // 0.7 s
        uint32_t answerFrames = 450; // 7.5 s to answer, counted from the opening
        uint32_t closeRematch = 60;  // "Rematch!" stays 1 s, then the players have their pads back
        uint32_t closeEnd = 150;     // "No rematch" stays 2.5 s, then the session ends
    };

    class Question
    {
    public:
        explicit Question(const Timing &timing = Timing()) : t_(timing) {}

        // A match was decided on confirmed frame `end`. Ignored while a question is still running.
        bool open(uint64_t end, uint32_t matchIndex)
        {
            if (have_ && !over_)
                return false;
            have_ = true;
            over_ = false;
            index_ = matchIndex;
            end_ = end;
            open_ = end + t_.openDelay;
            deadline_ = open_ + t_.answerFrames;
            decision_ = gateEnd_ = 0;
            outcome_ = Outcome::None;
            for (int p = 0; p < 2; ++p)
            {
                answer_[p] = Answer::None;
                answerFrame_[p] = 0;
                armedYes_[p] = armedNo_[p] = false;
            }
            next_ = open_;
            return true;
        }

        bool have() const { return have_; }
        uint32_t matchIndex() const { return index_; }
        uint64_t matchEnd() const { return end_; }
        uint64_t openFrame() const { return open_; }
        uint64_t deadline() const { return deadline_; }
        bool decided() const { return outcome_ != Outcome::None; }
        Outcome outcome() const { return outcome_; }
        uint64_t decisionFrame() const { return decision_; }
        uint64_t gateEnd() const { return gateEnd_; } // 0 until decided
        Answer answer(int player) const { return answer_[player & 1]; }
        uint64_t answerFrame(int player) const { return answerFrame_[player & 1]; }
        const Timing &timing() const { return t_; }

        // Frame g runs in lockstep with neutral inputs for both players. A pure function of g once the inputs of
        // every frame <= g of the window were fed (lockstep guarantees that before g runs).
        bool gated(uint64_t g) const { return have_ && g >= open_ && (gateEnd_ == 0 || g < gateEnd_); }

        // The next frame whose inputs input() wants (frames before the opening are not needed).
        uint64_t nextFrame() const { return next_; }
        bool wantsInput() const { return have_ && !decided(); }

        // The confirmed inputs of frame g (buttons active high), frames in order, each once. Frames before
        // nextFrame() and anything after the decision are ignored. True when the decision fell on this frame.
        bool input(uint64_t g, uint16_t p1, uint16_t p2)
        {
            if (!wantsInput() || g < next_)
                return false;
            next_ = g + 1u;
            const uint16_t in[2] = {p1, p2};
            const bool counts = g >= open_ + t_.inputLock;
            for (int p = 0; p < 2; ++p)
            {
                const bool yes = (in[p] & kYesButton) != 0, no = (in[p] & kNoButton) != 0;
                if (answer_[p] == Answer::None && counts)
                {
                    // No wins over Yes on the same frame: nobody is taken into a rematch by a slip.
                    if (no && armedNo_[p])
                        answer_[p] = Answer::No;
                    else if (yes && armedYes_[p])
                        answer_[p] = Answer::Yes;
                    if (answer_[p] != Answer::None)
                        answerFrame_[p] = g;
                }
                if (!yes)
                    armedYes_[p] = true;
                if (!no)
                    armedNo_[p] = true;
            }
            if (answer_[0] == Answer::No || answer_[1] == Answer::No)
                outcome_ = Outcome::Declined;
            else if (answer_[0] == Answer::Yes && answer_[1] == Answer::Yes)
                outcome_ = Outcome::Rematch;
            else if (g >= deadline_)
                outcome_ = Outcome::TimedOut;
            if (outcome_ == Outcome::None)
                return false;
            decision_ = g;
            gateEnd_ = g + 1u + (outcome_ == Outcome::Rematch ? t_.closeRematch : t_.closeEnd);
            return true;
        }

        // The gate is over at frame g: the question is done (a new match end may open the next one).
        void finishAt(uint64_t g)
        {
            if (have_ && decided() && g >= gateEnd_)
                over_ = true;
        }
        bool over() const { return over_; }

        // Whole seconds left for an answer at frame g (0 once the deadline passed or it is decided).
        uint32_t secondsLeft(uint64_t g) const
        {
            if (!have_ || decided() || g >= deadline_)
                return 0;
            return static_cast<uint32_t>((deadline_ - g + 59u) / 60u);
        }

    private:
        Timing t_;
        bool have_ = false, over_ = false;
        uint32_t index_ = 0;
        uint64_t end_ = 0, open_ = 0, deadline_ = 0, decision_ = 0, gateEnd_ = 0, next_ = 0;
        Outcome outcome_ = Outcome::None;
        Answer answer_[2] = {Answer::None, Answer::None};
        uint64_t answerFrame_[2] = {0, 0};
        bool armedYes_[2] = {false, false}, armedNo_[2] = {false, false};
    };

    // What the presenter draws (written by the game thread at live boundaries only, read by the window thread).
    struct Ui
    {
        bool visible = false;
        int localSlot = 0;          // 0 = this PC is P1
        int winner = -1;            // of the match just played (0 P1, 1 P2, -1 draw)
        uint32_t secondsLeft = 0;
        float fraction = 0.0f;      // of the answer time left (the bar)
        bool locked = false;        // answers do not count yet
        Answer answer[2] = {Answer::None, Answer::None};
        Outcome outcome = Outcome::None;
        bool peerLeft = false;      // the opponent's game is gone: nobody can answer
    };

    inline std::mutex &uiMutex()
    {
        static std::mutex m;
        return m;
    }
    inline Ui &uiState()
    {
        static Ui u;
        return u;
    }
}
