// Checks runtime/ps2_hid_pad.h (patch 99c): every report mode of a DualShock 4, DualSense and DualSense Edge -> the
// XInput-shaped pad the runtime reads. Reports are built here by a writer that works from the layouts alone (not from
// the parser), so a wrong offset in the parser shows up. No pad, no window.
#include "runtime/ps2_hid_pad.h"

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <random>
#include <vector>

namespace hp = ps2_hid_pad;

static int g_fail = 0;
#define CHECK(c)                                                                                                       \
    do                                                                                                                 \
    {                                                                                                                  \
        if (!(c))                                                                                                      \
        {                                                                                                              \
            std::printf("FAIL line %d: %s\n", __LINE__, #c);                                                           \
            ++g_fail;                                                                                                  \
        }                                                                                                              \
    } while (0)

// What a pad is doing, in the pad's own terms.
struct Held
{
    int hat = 8; // 0 up .. 7, 8 = centred
    bool square = false, cross = false, circle = false, triangle = false;
    bool l1 = false, r1 = false, share = false, options = false, l3 = false, r3 = false, ps = false, touch = false;
    uint8_t lx = 128, ly = 128, rx = 128, ry = 128, l2 = 0, r2 = 0;
};

static void buttons(const Held &h, uint8_t *b)
{
    b[0] = static_cast<uint8_t>(h.hat | (h.square ? 0x10 : 0) | (h.cross ? 0x20 : 0) | (h.circle ? 0x40 : 0) |
                                (h.triangle ? 0x80 : 0));
    b[1] = static_cast<uint8_t>((h.l1 ? 0x01 : 0) | (h.r1 ? 0x02 : 0) | (h.l2 > 0 ? 0x04 : 0) | (h.r2 > 0 ? 0x08 : 0) |
                                (h.share ? 0x10 : 0) | (h.options ? 0x20 : 0) | (h.l3 ? 0x40 : 0) | (h.r3 ? 0x80 : 0));
    b[2] = static_cast<uint8_t>((h.ps ? 1 : 0) | (h.touch ? 2 : 0));
}

static void putCrc(std::vector<uint8_t> &r, size_t len)
{
    const uint8_t hdr = 0xA1;
    uint32_t c = hp::crc32(hp::crc32(0, &hdr, 1), r.data(), len - 4);
    for (int i = 0; i < 4; ++i)
        r[len - 4 + i] = static_cast<uint8_t>(c >> (8 * i));
}

enum Layout
{
    DS4_USB,
    DS4_BT_SIMPLE,
    DS4_BT_EXT,
    DS4_BT_EXT_AUDIO,
    DS_USB,
    DS_BT_SIMPLE,
    DS_BT_EXT
};

static std::vector<uint8_t> write(Layout l, const Held &h, size_t padTo = 0)
{
    std::vector<uint8_t> r;
    uint8_t b[3];
    buttons(h, b);
    switch (l)
    {
    case DS4_USB:
    case DS4_BT_SIMPLE:
        r.assign(l == DS4_USB ? 64 : 78, 0);
        r[0] = 0x01;
        r[1] = h.lx; r[2] = h.ly; r[3] = h.rx; r[4] = h.ry;
        std::memcpy(&r[5], b, 3);
        r[8] = h.l2; r[9] = h.r2;
        break;
    case DS4_BT_EXT:
    case DS4_BT_EXT_AUDIO:
    {
        const uint8_t id = l == DS4_BT_EXT ? 0x11 : 0x15;
        const size_t len = hp::crcLength(hp::kDS4, id);
        r.assign(len, 0);
        r[0] = id;
        r[1] = 0xC0;
        r[3] = h.lx; r[4] = h.ly; r[5] = h.rx; r[6] = h.ry;
        std::memcpy(&r[7], b, 3);
        r[10] = h.l2; r[11] = h.r2;
        putCrc(r, len);
        break;
    }
    case DS_USB:
        r.assign(64, 0);
        r[0] = 0x01;
        r[1] = h.lx; r[2] = h.ly; r[3] = h.rx; r[4] = h.ry;
        r[5] = h.l2; r[6] = h.r2; r[7] = 77;
        std::memcpy(&r[8], b, 3);
        break;
    case DS_BT_SIMPLE:
        r.assign(78, 0);
        r[0] = 0x01;
        r[1] = h.lx; r[2] = h.ly; r[3] = h.rx; r[4] = h.ry;
        std::memcpy(&r[5], b, 3);
        r[8] = h.l2; r[9] = h.r2;
        break;
    case DS_BT_EXT:
        r.assign(78, 0);
        r[0] = 0x31;
        r[1] = 9;
        r[2] = h.lx; r[3] = h.ly; r[4] = h.rx; r[5] = h.ry;
        r[6] = h.l2; r[7] = h.r2; r[8] = 5;
        std::memcpy(&r[9], b, 3);
        putCrc(r, 78);
        break;
    }
    if (padTo > r.size())
        r.resize(padTo, 0);
    return r;
}

static int16_t expectAxis(uint8_t v, bool up)
{
    int x = (static_cast<int>(v) - 128) * 256;
    if (up)
        x = -x;
    return static_cast<int16_t>(x > 32767 ? 32767 : x);
}

// The XInput pad a Held should give (independent of the parser: from the PS -> Xbox naming only).
static uint16_t expectButtons(const Held &h)
{
    uint16_t w = 0;
    static const uint16_t hat[8] = {0x1, 0x1 | 0x8, 0x8, 0x8 | 0x2, 0x2, 0x2 | 0x4, 0x4, 0x4 | 0x1};
    if (h.hat < 8)
        w |= hat[h.hat];
    if (h.cross) w |= 0x1000;    // A
    if (h.circle) w |= 0x2000;   // B
    if (h.square) w |= 0x4000;   // X
    if (h.triangle) w |= 0x8000; // Y
    if (h.l1) w |= 0x0100;
    if (h.r1) w |= 0x0200;
    if (h.share) w |= 0x0020;   // BACK
    if (h.options) w |= 0x0010; // START
    if (h.l3) w |= 0x0040;
    if (h.r3) w |= 0x0080;
    return w;
}

static void expectPad(const Held &h, const hp::Pad &p, int line)
{
    if (p.buttons != expectButtons(h) || p.lt != h.l2 || p.rt != h.r2 || p.lx != expectAxis(h.lx, false) ||
        p.ly != expectAxis(h.ly, true) || p.rx != expectAxis(h.rx, false) || p.ry != expectAxis(h.ry, true))
    {
        std::printf("FAIL line %d: buttons %04x/%04x lt %d/%d rt %d/%d lx %d/%d ly %d/%d\n", line, p.buttons,
                    expectButtons(h), p.lt, h.l2, p.rt, h.r2, p.lx, expectAxis(h.lx, false), p.ly, expectAxis(h.ly, true));
        ++g_fail;
    }
}

struct Combo
{
    Layout l;
    int model, bt;
    int mode;
    size_t padTo;
};

static const Combo kCombos[] = {
    {DS4_USB, hp::kDS4, 0, hp::kDS4Usb, 0},
    {DS4_USB, hp::kDS4, -1, hp::kDS4Usb, 0}, // link not known: the 64 byte length says USB
    {DS4_BT_SIMPLE, hp::kDS4, 1, hp::kDS4Simple, 0},
    {DS4_BT_SIMPLE, hp::kDS4, -1, hp::kDS4Simple, 0},
    {DS4_BT_EXT, hp::kDS4, 1, hp::kDS4Ext, 0},
    {DS4_BT_EXT, hp::kDS4, 1, hp::kDS4Ext, 547}, // Windows pads every report to the longest one
    {DS4_BT_EXT_AUDIO, hp::kDS4, 1, hp::kDS4Ext, 547},
    {DS_USB, hp::kDualSense, 0, hp::kDSUsb, 0},
    {DS_USB, hp::kDualSense, -1, hp::kDSUsb, 0},
    {DS_USB, hp::kEdge, 0, hp::kDSUsb, 0},
    {DS_BT_SIMPLE, hp::kDualSense, 1, hp::kDSSimple, 0},
    {DS_BT_SIMPLE, hp::kDualSense, -1, hp::kDSSimple, 0},
    {DS_BT_EXT, hp::kDualSense, 1, hp::kDSExt, 0}, // what Steam / DS4Windows switch a Bluetooth DualSense to
    {DS_BT_EXT, hp::kEdge, 1, hp::kDSExt, 0},
};

int main()
{
    // model table
    CHECK(hp::modelOf(0x054C, 0x05C4) == hp::kDS4 && hp::modelOf(0x054C, 0x09CC) == hp::kDS4);
    CHECK(hp::modelOf(0x054C, 0x0CE6) == hp::kDualSense && hp::modelOf(0x054C, 0x0DF2) == hp::kEdge);
    CHECK(hp::modelOf(0x054C, 0x0268) == hp::kNone); // DualShock 3 is not read here
    CHECK(hp::modelOf(0x045E, 0x0CE6) == hp::kNone);

    // known vector: DualSense Bluetooth extended report, cross + d-pad up-right + left stick full right
    {
        Held h;
        h.cross = true; h.hat = 1; h.lx = 255; h.ly = 128; h.r2 = 200;
        std::vector<uint8_t> r = write(DS_BT_EXT, h);
        CHECK(r[0] == 0x31 && r[9] == (0x01 | 0x20) && r[2] == 255);
        hp::Pad p;
        CHECK(hp::parse(hp::kDualSense, 1, r.data(), r.size(), &p) == hp::kDSExt);
        CHECK(p.buttons == (0x1000 | 0x1 | 0x8));
        CHECK(p.lx == 32512 && p.ly == 0 && p.rt == 200 && p.lt == 0);
    }

    // every mode x one button / direction / axis at a time x a few stick values
    for (const Combo &c : kCombos)
    {
        for (int step = 0; step < 40; ++step)
        {
            Held h;
            switch (step)
            {
            case 0: break;
            case 1: h.square = true; break;
            case 2: h.cross = true; break;
            case 3: h.circle = true; break;
            case 4: h.triangle = true; break;
            case 5: h.l1 = true; break;
            case 6: h.r1 = true; break;
            case 7: h.share = true; break;
            case 8: h.options = true; break;
            case 9: h.l3 = true; break;
            case 10: h.r3 = true; break;
            case 11: h.l2 = 255; break;
            case 12: h.r2 = 40; break;
            case 13: h.ps = true; h.touch = true; break; // no XInput equivalent: nothing happens
            default:
                if (step < 22)
                    h.hat = step - 14; // 0..7
                else if (step < 30)
                {
                    h.lx = static_cast<uint8_t>(step * 9); h.ly = static_cast<uint8_t>(255 - step * 7);
                    h.rx = static_cast<uint8_t>(step * 3); h.ry = static_cast<uint8_t>(step * 11);
                }
                else
                {
                    h.hat = step & 7; h.cross = step & 1; h.circle = step & 2; h.l1 = step & 4; h.options = step & 8;
                    h.lx = 0; h.ly = 255; h.rx = 255; h.ry = 0; h.l2 = static_cast<uint8_t>(step); h.r2 = 255;
                }
            }
            std::vector<uint8_t> r = write(c.l, h, c.padTo);
            hp::Pad p;
            CHECK(hp::crcOk(c.model, r.data(), r.size()));
            const int m = hp::parse(c.model, c.bt, r.data(), r.size(), &p);
            if (m != c.mode)
            {
                std::printf("FAIL mode layout %d model %d bt %d step %d: got %d want %d\n", c.l, c.model, c.bt, step, m,
                            c.mode);
                ++g_fail;
                continue;
            }
            expectPad(h, p, __LINE__);
        }
    }

    // sticks: centre is zero, ends are the XInput ends
    CHECK(hp::stickAxis(128, false) == 0 && hp::stickAxis(0, false) == -32768 && hp::stickAxis(255, false) == 32512);
    CHECK(hp::stickAxis(0, true) == 32767 && hp::stickAxis(255, true) == -32512 && hp::stickAxis(128, true) == 0);

    // reports with no input state
    {
        hp::Pad p;
        uint8_t feature[78] = {0x05};
        CHECK(hp::parse(hp::kDualSense, 1, feature, sizeof(feature), &p) == hp::kNoInput);
        uint8_t shortr[8] = {0x01};
        CHECK(hp::parse(hp::kDualSense, 0, shortr, sizeof(shortr), &p) == hp::kNoInput);
        CHECK(hp::parse(hp::kDualSense, 0, nullptr, 64, &p) == hp::kNoInput);
        Held h;
        std::vector<uint8_t> r = write(DS4_BT_EXT, h);
        r[1] = 0x40; // bit 7 = input data present is clear
        CHECK(hp::parse(hp::kDS4, 1, r.data(), r.size(), &p) == hp::kNoInput);
        // a DS4 report id on a DualSense and the other way round is not parsed
        r = write(DS_BT_EXT, h);
        CHECK(hp::parse(hp::kDS4, 1, r.data(), r.size(), &p) == hp::kNoInput);
        r = write(DS4_BT_EXT, h);
        CHECK(hp::parse(hp::kDualSense, 1, r.data(), r.size(), &p) == hp::kNoInput);
    }

    // CRC: known value (zlib crc32("123456789") = CBF43926) and the Bluetooth rule
    {
        const uint8_t s[] = {'1', '2', '3', '4', '5', '6', '7', '8', '9'};
        CHECK(hp::crc32(0, s, 9) == 0xCBF43926u);
        CHECK(hp::crc32(hp::crc32(0, s, 4), s + 4, 5) == 0xCBF43926u);
        Held h;
        h.cross = true;
        std::vector<uint8_t> r = write(DS_BT_EXT, h);
        CHECK(hp::crcOk(hp::kDualSense, r.data(), r.size()));
        r[20] ^= 0x01;
        CHECK(!hp::crcOk(hp::kDualSense, r.data(), r.size()));
        r = write(DS_BT_EXT, h);
        r[77] ^= 0x80;
        CHECK(!hp::crcOk(hp::kDualSense, r.data(), r.size()));
        CHECK(!hp::crcOk(hp::kDualSense, r.data(), 40)); // cut short
        // USB and simple reports carry no CRC
        r = write(DS_USB, h);
        CHECK(hp::crcOk(hp::kDualSense, r.data(), r.size()));
    }

    // CRC gate: a bad report is dropped; 20 bad ones in a row = a pad that never sends a good CRC, used from then on;
    // one good report ends that
    {
        hp::CrcGate g;
        for (int i = 0; i < 19; ++i)
            CHECK(!g.accept(false));
        CHECK(g.accept(false) && g.lenient);
        CHECK(g.accept(false));
        CHECK(g.accept(true) && !g.lenient);
        CHECK(!g.accept(false));
    }

    // random reports: never reads outside the buffer (run under /fsanitize=address when available), every parse
    // result equals the writer's
    {
        std::mt19937 rng(12345);
        for (int i = 0; i < 30000; ++i)
        {
            Held h;
            h.hat = static_cast<int>(rng() % 9);
            h.square = rng() & 1; h.cross = rng() & 1; h.circle = rng() & 1; h.triangle = rng() & 1;
            h.l1 = rng() & 1; h.r1 = rng() & 1; h.share = rng() & 1; h.options = rng() & 1; h.l3 = rng() & 1;
            h.r3 = rng() & 1;
            h.lx = static_cast<uint8_t>(rng()); h.ly = static_cast<uint8_t>(rng());
            h.rx = static_cast<uint8_t>(rng()); h.ry = static_cast<uint8_t>(rng());
            h.l2 = static_cast<uint8_t>(rng()); h.r2 = static_cast<uint8_t>(rng());
            const Combo &c = kCombos[rng() % (sizeof(kCombos) / sizeof(kCombos[0]))];
            std::vector<uint8_t> r = write(c.l, h, c.padTo);
            hp::Pad p;
            if (hp::parse(c.model, c.bt, r.data(), r.size(), &p) != c.mode)
            {
                ++g_fail;
                continue;
            }
            expectPad(h, p, __LINE__);
            // truncated garbage must not crash
            std::vector<uint8_t> g(rng() % 80);
            for (uint8_t &x : g)
                x = static_cast<uint8_t>(rng());
            hp::Pad q;
            hp::parse(c.model, c.bt, g.data(), g.size(), &q);
            if (!g.empty())
                hp::crcOk(c.model, g.data(), g.size());
        }
    }

    if (g_fail)
    {
        std::printf("%d failed\n", g_fail);
        return 1;
    }
    std::printf("all passed\n");
    return 0;
}
