// Tekken 4 online session report + the match result. No game-state address is read here: the match comes from
// tekken4_match_state.h (decided on confirmed frames only) through matchEnded().
// TEKKEN4_NET_RESULT=<path> opts in; unset/empty/0 disables it.
// Every match of the session gets its own file: match 1 is <path> with the lobby id TEKKEN4_NET_MATCH; match k >= 2
// (a rematch in the running session, docs/DIRECTFIGHT_T4.md "Rematch question in the game") is <stem>-m<k><ext>,
// its lobby id comes later from the launcher (readNext()). A result is written once the match's deciding frame is
// confirmed and the state hash of the first hashed frame at or after it has been compared with the peer's (or after
// a bound). A session that plays one match writes what it always wrote, plus match_index and rematch.
// No disk access on the caller's thread: a "t4-result" thread writes the files and reads the launcher's -next file
// (a single result write with MOVEFILE_WRITE_THROUGH held the game thread for 0.4-6 s on a busy PC, and the peer
// waited for this side's input meanwhile). At process exit the queued files are written out (up to 3 s).
#pragma once

#include "tekken4_match_state.h"
#include <vector>

#include <cmath>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <deque>
#include <fstream>
#include <mutex>
#include <thread>
#include <iomanip>
#include <locale>
#include <sstream>
#include <string>

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#define TEKKEN4_RESULT_UNDEF_LEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#define TEKKEN4_RESULT_UNDEF_NOMINMAX
#endif
#include <windows.h>
#ifdef TEKKEN4_RESULT_UNDEF_LEAN
#undef WIN32_LEAN_AND_MEAN
#undef TEKKEN4_RESULT_UNDEF_LEAN
#endif
#ifdef TEKKEN4_RESULT_UNDEF_NOMINMAX
#undef NOMINMAX
#undef TEKKEN4_RESULT_UNDEF_NOMINMAX
#endif
#endif

namespace tekken4_online_result
{
    struct MatchRec
    {
        uint32_t index = 1;               // 1 = the session's first match
        std::string matchId;              // the lobby's match id, "" when unknown (offline, or not named yet)
        std::string path;
        bool haveMatch = false, matchFinal = false;
        tekken4_match::MatchEnd match;
        uint64_t matchHashTarget = 0;     // first hashed frame >= the deciding frame
        bool haveMatchHash = false;
        uint64_t matchHash = 0;
        int matchHashAgreement = 0;       // t4net::hashAgreement of that frame (1 equal, -1 different, 0/2 unknown)
        uint32_t desync = 0, hashesCompared = 0;
        // The rematch question after this match: "off" (not asked in this session), "pending", "rematch",
        // "declined", "timeout".
        std::string rematch = "off";
    };

    struct State
    {
        std::string path;
        std::string runId, detail;
        int slot = -1;
        bool configured = false, connected = false, ended = false;
        bool haveFrame = false, haveFps = false, haveHash = false;
        bool hashIncludesIop = false;
        uint64_t frame = 0, hashFrame = 0, hash = 0;
        double fps = 0;
        std::string reason = "session_configured";
        std::vector<MatchRec> recs;       // in match order; recs[0] exists once configured
    };

    // The rollback thread owns this cache. The exit callback uses only cached host
    // data; it never dereferences the runtime or waits for the hash worker.
    inline State &state()
    {
        static State s;
        return s;
    }

    inline bool enabled() { return !state().path.empty(); }

    inline std::string jsonString(const std::string &value)
    {
        std::string result = "\"";
        const char hex[] = "0123456789abcdef";
        for (unsigned char c : value)
        {
            if (c == '"' || c == '\\')
            {
                result += '\\';
                result += static_cast<char>(c);
            }
            else if (c < 0x20u)
            {
                result += "\\u00";
                result += hex[c >> 4u];
                result += hex[c & 15u];
            }
            else
                result += static_cast<char>(c);
        }
        result += '"';
        return result;
    }

    // base with `tag` put before its extension: out/t4_result.json + "-m2" -> out/t4_result-m2.json
    inline std::string taggedPath(const std::string &base, const std::string &tag)
    {
        if (base.empty())
            return base;
        const size_t slash = base.find_last_of("/\\");
        const size_t dot = base.find_last_of('.');
        if (dot == std::string::npos || (slash != std::string::npos && dot < slash))
            return base + tag;
        return base.substr(0, dot) + tag + base.substr(dot);
    }

    // The file of match `index` of the session: the configured path for match 1, <stem>-m<k><ext> for a later one.
    inline std::string pathFor(const std::string &base, uint32_t index)
    {
        return index <= 1u ? base : taggedPath(base, "-m" + std::to_string(index));
    }

    // Where the launcher names the lobby match of a later match of the session: <stem>-next<ext> (readNext()).
    inline std::string nextPath(const std::string &base) { return taggedPath(base, "-next"); }

    // {"index": k, "match": "<id>"}; the id is letters, digits, '-' and '_' only (it goes into a file as it is).
    inline bool parseNext(const std::string &text, uint32_t *index, std::string *matchId)
    {
        const size_t ik = text.find("\"index\"");
        const size_t mk = text.find("\"match\"");
        if (ik == std::string::npos || mk == std::string::npos)
            return false;
        size_t p = text.find(':', ik);
        if (p == std::string::npos)
            return false;
        const unsigned long k = std::strtoul(text.c_str() + p + 1u, nullptr, 10);
        p = text.find(':', mk);
        const size_t q0 = p == std::string::npos ? p : text.find('"', p);
        const size_t q1 = q0 == std::string::npos ? q0 : text.find('"', q0 + 1u);
        if (q1 == std::string::npos || k < 2u || k > 64u)
            return false;
        const std::string id = text.substr(q0 + 1u, q1 - q0 - 1u);
        if (id.empty() || id.size() > 64u)
            return false;
        for (unsigned char c : id)
            if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || c == '-' || c == '_'))
                return false;
        *index = static_cast<uint32_t>(k);
        *matchId = id;
        return true;
    }

    // ---- the file thread
    struct Io
    {
        std::mutex mu;
        std::condition_variable work, idle;
        std::deque<std::pair<std::string, std::string>> queue; // path, text (in order)
        bool started = false, busy = false;
        std::string nextFile;                                   // "" = not asked for yet
        bool haveNext = false;
        uint32_t nextIndex = 0, seenIndex = 0;
        std::string nextId, seenId;
    };
    inline Io &io()
    {
        static Io *x = new Io; // never destroyed: the exit callback and the detached thread use it
        return *x;
    }

    // Write beside the destination, then replace it. A failed replacement leaves the previous report intact and
    // retains the temporary file.
    inline bool writeFile(const std::string &path, const std::string &text)
    {
        const std::string temporary = path + ".tmp";
        std::ofstream file(temporary, std::ios::binary | std::ios::trunc);
        file << text;
        file.close();
        if (!file)
        {
            std::fprintf(stderr, "[T4 result] cannot write %s\n", temporary.c_str());
            return false;
        }
#ifdef _WIN32
        const bool replaced = MoveFileExA(temporary.c_str(), path.c_str(), MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH) != 0;
#else
        const bool replaced = std::rename(temporary.c_str(), path.c_str()) == 0;
#endif
        if (!replaced)
            std::fprintf(stderr, "[T4 result] cannot replace %s (temporary retained)\n", path.c_str());
        return replaced;
    }

    inline std::string readSmall(const std::string &path)
    {
        std::string text;
#ifdef _WIN32
        // Shared for delete as well: the launcher replaces the file while the game may be reading it.
        const HANDLE h = CreateFileA(path.c_str(), GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                                     nullptr, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr);
        if (h == INVALID_HANDLE_VALUE)
            return text;
        char buffer[512];
        DWORD got = 0;
        if (ReadFile(h, buffer, sizeof buffer, &got, nullptr))
            text.assign(buffer, got);
        CloseHandle(h);
#else
        std::ifstream in(path, std::ios::binary);
        std::ostringstream all;
        all << in.rdbuf();
        text = all.str().substr(0, 512);
#endif
        return text;
    }

    inline void ioLoop()
    {
        Io &x = io();
        std::unique_lock<std::mutex> lk(x.mu);
        for (;;)
        {
            x.work.wait_for(lk, std::chrono::milliseconds(250), [&x] { return !x.queue.empty(); });
            while (!x.queue.empty())
            {
                const std::pair<std::string, std::string> job = std::move(x.queue.front());
                x.queue.pop_front();
                x.busy = true;
                lk.unlock();
                writeFile(job.first, job.second);
                lk.lock();
                x.busy = false;
            }
            x.idle.notify_all();
            if (!x.nextFile.empty())
            {
                const std::string path = x.nextFile;
                lk.unlock();
                uint32_t k = 0;
                std::string id;
                const bool ok = parseNext(readSmall(path), &k, &id);
                lk.lock();
                if (ok && (k != x.seenIndex || id != x.seenId))
                {
                    x.seenIndex = x.nextIndex = k;
                    x.seenId = x.nextId = id;
                    x.haveNext = true;
                }
            }
        }
    }

    inline void ioStartLocked(Io &x)
    {
        if (x.started)
            return;
        x.started = true;
        std::thread(ioLoop).detach();
    }

    // Everything queued so far is on disk (or ms passed).
    inline bool drain(uint32_t ms = 3000)
    {
        Io &x = io();
        std::unique_lock<std::mutex> lk(x.mu);
        if (!x.started)
            return true;
        x.work.notify_all();
        return x.idle.wait_for(lk, std::chrono::milliseconds(ms), [&x] { return x.queue.empty() && !x.busy; });
    }

    inline MatchRec &rec(uint32_t index)
    {
        State &s = state();
        while (s.recs.size() < index)
        {
            MatchRec r;
            r.index = static_cast<uint32_t>(s.recs.size() + 1u);
            r.path = pathFor(s.path, r.index);
            s.recs.push_back(r);
        }
        return s.recs[index - 1u];
    }

    inline bool write(const MatchRec &r)
    {
        const State &s = state();
        if (s.path.empty() || r.path.empty())
            return false;
        std::ostringstream out;
        out.imbue(std::locale::classic());
        // winner 0 = P1, 1 = P2, null = draw or no result: read it only when match_result_proven is true.
        const bool proven = r.matchFinal && r.match.consistent;
        out << "{\n  \"schema\": \"tekken4-online-session-v2\",\n"
               "  \"run_id\": " << jsonString(s.runId) << ",\n"
               "  \"match\": " << (r.matchId.empty() ? std::string("null") : jsonString(r.matchId)) << ",\n"
               "  \"match_index\": " << r.index << ",\n"
               "  \"rematch\": " << jsonString(r.rematch) << ",\n"
               "  \"reporting_finished\": " << (s.ended ? "true" : "false") << ",\n"
               "  \"connected\": " << (s.connected ? "true" : "false") << ",\n"
               "  \"local_slot\": " << (s.slot >= 0 ? std::to_string(s.slot + 1) : "null") << ",\n"
               "  \"match_result_proven\": " << (proven ? "true" : "false") << ",\n"
               "  \"winner\": " << (proven && r.match.winner >= 0 ? std::to_string(r.match.winner) : "null") << ",\n"
               "  \"draw\": " << (proven && r.match.winner < 0 ? "true" : "false") << ",\n"
               "  \"score\": ";
        if (proven)
            out << "[" << r.match.score[0] << ", " << r.match.score[1] << "]";
        else
            out << "null";
        if (r.matchFinal)
        {
            const tekken4_match::MatchEnd &m = r.match;
            out << ",\n  \"chars\": [" << m.chars[0] << ", " << m.chars[1] << "],\n"
                   "  \"costumes\": [" << m.costumes[0] << ", " << m.costumes[1] << "],\n"
                   "  \"stage\": " << m.stage << ",\n"
                   "  \"rounds_to_win\": " << m.roundsToWin << ",\n"
                   "  \"match_code\": " << m.code << ",\n"
                   "  \"match_start_frame\": " << m.startFrame << ",\n"
                   "  \"match_end_frame\": " << m.frame << ",\n"
                   "  \"frames\": " << m.frame << ",\n"
                   "  \"rounds\": [";
            for (size_t i = 0; i < m.rounds.size(); ++i)
            {
                const tekken4_match::Round &round = m.rounds[i];
                out << (i ? ", " : "") << "{\"frame\": " << round.frame << ", \"winner\": "
                    << (round.winner >= 0 ? std::to_string(round.winner) : std::string("null")) << ", \"by\": \""
                    << (round.timeOut ? "time" : "ko") << "\", \"health\": [" << (round.health[0] >> 16) << ", "
                    << (round.health[1] >> 16) << "]}";
            }
            out << "],\n  \"hash\": ";
            if (r.haveMatchHash)
            {
                char hash[17];
                std::snprintf(hash, sizeof(hash), "%016llx", static_cast<unsigned long long>(r.matchHash));
                out << "\"" << hash << "\",\n  \"hash_frame\": " << r.matchHashTarget << ",\n  \"hash_agreed\": "
                    << (r.matchHashAgreement == 1 ? "true" : (r.matchHashAgreement == -1 ? "false" : "null"));
            }
            else
                out << "null,\n  \"hash_frame\": null,\n  \"hash_agreed\": null";
            out << ",\n  \"desync\": " << r.desync << ",\n  \"hashes_compared\": " << r.hashesCompared;
        }
        out << ",\n  \"frame\": " << (s.haveFrame ? std::to_string(s.frame) : "null") << ",\n"
               "  \"final_hash\": ";
        if (s.haveHash)
        {
            char hash[17];
            std::snprintf(hash, sizeof(hash), "%016llx", static_cast<unsigned long long>(s.hash));
            out << "{\"value\": \"" << hash << "\", \"frame\": " << s.hashFrame
                << ", \"kind\": \"latest_confirmed_sampled_boundary\", \"peer_agreement_proven\": false}";
        }
        else
            out << "null";
        out << ",\n  \"hash_scope\": \"RDRAM, scratchpad, VU0 data, EE cycle; excludes VU1 and GS\",\n"
               "  \"hash_includes_iop_state\": " << (s.haveHash ? (s.hashIncludesIop ? "true" : "false") : "null") << ",\n"
               "  \"fps\": ";
        if (s.haveFps)
            out << std::fixed << std::setprecision(3) << s.fps;
        else
            out << "null";
        out << ",\n  \"fps_basis\": \"live frame intervals per wall second since handshake; includes waits; excludes resimulation; not fight-only\",\n"
               "  \"reason\": " << jsonString(s.reason) << ",\n"
               "  \"reason_detail\": " << jsonString(s.detail) << "\n}\n";

        // The text is complete here; the file thread puts it on disk (in the order queued).
        Io &x = io();
        std::lock_guard<std::mutex> lk(x.mu);
        ioStartLocked(x);
        x.queue.emplace_back(r.path, out.str());
        x.work.notify_all();
        return true;
    }

    // The file a session-level change belongs in: the newest match's (the only one in a one-match session).
    inline bool writeLatest()
    {
        State &s = state();
        return !s.recs.empty() && write(s.recs.back());
    }

    // The oldest match that ended and is not written yet (nullptr: none).
    inline MatchRec *pending()
    {
        for (MatchRec &r : state().recs)
            if (r.haveMatch && !r.matchFinal)
                return &r;
        return nullptr;
    }

    inline void finish(const char *reason, uint64_t frame, const char *detail = nullptr)
    {
        State &s = state();
        if (!enabled() || s.ended)
            return;
        s.frame = frame;
        s.haveFrame = true;
        s.reason = reason ? reason : "unknown_session_end";
        s.detail = detail ? detail : "";
        s.ended = true;
        writeLatest();
    }

    inline void atExit()
    {
        State &s = state();
        if (!enabled() || s.ended)
            return;
        s.reason = "process_exit";
        s.ended = true;
        for (MatchRec &r : s.recs)
            if (r.haveMatch && !r.matchFinal)
            {
                r.matchFinal = true; // decided on confirmed frames; the hash comparison just did not finish
                if (&r != &s.recs.back())
                    write(r);
            }
        writeLatest();
        drain(3000); // the process is ending: nothing may stay in the queue
    }

    inline void configure(int slot)
    {
        State &s = state();
        if (s.configured)
            return;
        s.configured = true;
        const char *path = std::getenv("TEKKEN4_NET_RESULT");
        if (!path || !*path || std::string(path) == "0")
            return;
        s.path = path;
        s.slot = slot;
        MatchRec &first = rec(1);
        if (const char *match = std::getenv("TEKKEN4_NET_MATCH"))
            first.matchId = std::string(match).substr(0, 64);
        // Local invocation identity only, not a shared match/session identifier.
        std::ostringstream id;
        id.imbue(std::locale::classic());
        id << std::hex << std::chrono::system_clock::now().time_since_epoch().count() << '-'
           << std::chrono::steady_clock::now().time_since_epoch().count();
        s.runId = id.str();
        // The runner's normal end (window closed) is std::quick_exit since patch 99o, which skips atexit handlers:
        // a match decided a moment before the window was closed would stay without a result.
        if (std::atexit(atExit) != 0 || std::at_quick_exit(atExit) != 0)
            std::fprintf(stderr, "[T4 result] cannot register process-exit report\n");
        write(first); // Supersede a stale report even if this process is later killed.
        drain(2000);  // at start-up the caller waits for the file, as it always did (nothing is running yet)
    }

    inline void started(int slot)
    {
        State &s = state();
        if (!enabled() || s.ended)
            return;
        s.slot = slot;
        s.connected = true;
        s.reason = "session_started";
        writeLatest();
        drain(2000); // the handshake's end, before the first frame: wait for the file as before
    }

    inline void liveFrame(uint64_t frame, double fps)
    {
        State &s = state();
        if (!enabled() || s.ended)
            return;
        s.frame = frame;
        s.haveFrame = true;
        s.haveFps = std::isfinite(fps) && fps >= 0;
        s.fps = fps;
    }

    inline void confirmedHash(uint64_t frame, uint64_t hash, bool includesIop)
    {
        State &s = state();
        if (!enabled())
            return;
        for (MatchRec &r : s.recs)
            if (r.haveMatch && !r.haveMatchHash && frame == r.matchHashTarget)
            {
                r.haveMatchHash = true;
                r.matchHash = hash;
            }
        if (s.ended || (s.haveHash && frame < s.hashFrame))
            return;
        s.hashFrame = frame;
        s.hash = hash;
        s.hashIncludesIop = includesIop;
        s.haveHash = true;
    }

    // A match of the session ended on a confirmed frame (the k-th call is match k). hashEvery: the netplay hash
    // interval (0 = none). Returns the match's index (0 when reporting is off or the session report is closed).
    inline uint32_t matchEnded(const tekken4_match::MatchEnd &end, uint64_t hashEvery)
    {
        State &s = state();
        if (!enabled() || s.ended)
            return 0;
        uint32_t index = 1;
        for (const MatchRec &r : s.recs)
            if (r.haveMatch)
                index = r.index + 1u;
        MatchRec &r = rec(index);
        r.haveMatch = true;
        r.match = end;
        r.matchHashTarget = hashEvery ? (end.frame + hashEvery - 1u) / hashEvery * hashEvery : 0u;
        return index;
    }

    inline bool matchPending() { return enabled() && pending() != nullptr; }
    inline uint64_t matchHashTarget()
    {
        const MatchRec *r = pending();
        return r ? r->matchHashTarget : 0u;
    }
    inline bool matchHashKnown()
    {
        const MatchRec *r = pending();
        return r && r->haveMatchHash;
    }
    inline uint64_t matchFrame()
    {
        const MatchRec *r = pending();
        return r ? r->match.frame : 0u;
    }

    // Writes the oldest pending match's result (once). agreement: t4net::hashAgreement(target), desync/compared:
    // totals so far.
    inline void finalizeMatch(int agreement, uint32_t desync, uint32_t compared)
    {
        MatchRec *r = enabled() ? pending() : nullptr;
        if (!r)
            return;
        r->matchFinal = true;
        r->matchHashAgreement = agreement;
        r->desync = desync;
        r->hashesCompared = compared;
        write(*r);
    }

    // The rematch question after match `index`: "pending" / "rematch" / "declined" / "timeout". The launcher reads
    // it from that match's file.
    inline void rematchState(uint32_t index, const char *value)
    {
        State &s = state();
        if (!enabled() || index == 0u || index > s.recs.size())
            return;
        MatchRec &r = s.recs[index - 1u];
        if (r.rematch == value)
            return;
        r.rematch = value;
        write(r);
    }

    // The launcher named the lobby match of the session's match `index` (>= 2). Order independent: a match that
    // already ended is rewritten with its id, a later one starts its file with it.
    inline bool assign(uint32_t index, const std::string &matchId)
    {
        State &s = state();
        if (!enabled() || s.ended || index < 2u || index > 64u || matchId.empty() || matchId.size() > 64u)
            return false;
        MatchRec &r = rec(index);
        if (r.matchId == matchId)
            return false;
        r.matchId = matchId;
        write(r);
        return true;
    }

    // The launcher's <stem>-next<ext>, read by the file thread four times a second from the first call on. No disk
    // access and no game state here: call it from live frame boundaries. True when a new name was taken.
    inline bool readNext(uint32_t *index = nullptr, std::string *matchId = nullptr)
    {
        State &s = state();
        if (!enabled() || s.ended)
            return false;
        uint32_t k = 0;
        std::string id;
        {
            Io &x = io();
            std::lock_guard<std::mutex> lk(x.mu);
            if (x.nextFile.empty())
            {
                x.nextFile = nextPath(s.path);
                ioStartLocked(x);
            }
            if (!x.haveNext)
                return false;
            x.haveNext = false;
            k = x.nextIndex;
            id = x.nextId;
        }
        if (!assign(k, id))
            return false;
        if (index)
            *index = k;
        if (matchId)
            *matchId = id;
        return true;
    }
}
