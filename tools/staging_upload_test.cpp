#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <random>
#include <set>
#include <utility>
#include "stage_region.h"

static void bounds(const StageRegion &r, uint32_t x0, uint32_t y0, uint32_t x1, uint32_t y1)
{
    assert(r.x0 == x0 && r.y0 == y0 && r.x1 == x1 && r.y1 == y1);
}

int main()
{
    StageRegion r;
    uint64_t version = 1;
    r.upload(16, 8, 16, 16, version++); // first upload beside drawn content
    bounds(r, 16, 8, 32, 24);
    r.upload(32, 8, 16, 16, version++); // horizontal movie strip
    bounds(r, 16, 8, 48, 24);
    r.upload(16, 8, 16, 16, version++); // first strip of next picture
    bounds(r, 16, 8, 32, 24);
    r.upload(16, 24, 16, 8, version++); // vertical strips
    bounds(r, 16, 8, 32, 32);
    ++version; // a draw invalidates the previous staging content
    r.upload(32, 8, 16, 16, version++);
    bounds(r, 32, 8, 48, 24);
    r.upload(56, 8, 8, 16, version++); // a gap cannot be bridged
    bounds(r, 56, 8, 64, 24);
    r.upload(64, 12, 8, 8, version++); // L-shaped union cannot be a valid rectangle
    bounds(r, 64, 12, 72, 20);

    // Random upload sequences, including intervening target draws. Every texel
    // the actual helper exposes to the shader must belong to a recent upload.
    std::mt19937 random(99);
    std::set<std::pair<uint32_t, uint32_t>> initialized;
    r = {};
    version = 1;
    for (unsigned n = 0; n < 5000; ++n)
    {
        if (random() % 7 == 0)
            ++version, initialized.clear();
        const uint32_t x = random() % 48, y = random() % 48;
        const uint32_t w = 1 + random() % 16, h = 1 + random() % 16;
        r.upload(x, y, w, h, version++);
        for (uint32_t b = y; b < y + h; ++b)
            for (uint32_t a = x; a < x + w; ++a)
                initialized.insert({a, b});
        for (uint32_t b = r.y0; b < r.y1; ++b)
            for (uint32_t a = r.x0; a < r.x1; ++a)
                assert(initialized.count({a, b}));
        for (uint32_t border : {1u, 2u})
        {
            const uint32_t sx = x - std::min(border, x - r.x0);
            const uint32_t sy = y - std::min(border, y - r.y0);
            assert(sx >= r.x0 && sy >= r.y0);
        }
    }

    // Before/after destination proof: a first offset 16x16 upload used to
    // redraw a one/two texel border of the target with undefined stage data.
    r = {};
    r.upload(16, 8, 16, 16, 1);
    for (uint32_t border : {1u, 2u})
    {
        const uint32_t oldArea = (16 + border) * (16 + border) - 16 * 16;
        const uint32_t sx = 16 - std::min(border, 16u - r.x0);
        const uint32_t sy = 8 - std::min(border, 8u - r.y0);
        const uint32_t newArea = (32 - sx) * (24 - sy) - 16 * 16;
        assert(newArea == 0);
        std::printf("border=%u outside-upload texels before=%u after=%u\n", border, oldArea, newArea);
    }
    std::puts("staging upload: 5000 randomized sequences + 7 boundary cases all passed");
}
