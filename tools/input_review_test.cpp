// Review 3/4: the exact header implementations added by patches 99s/99t.
#include "runtime/ps2_host_enter.h"
#include "runtime/ps2_host_pad_order.h"
#include <cstdio>
#include <cstdlib>

static int checks = 0;
#define CHECK(x) do { ++checks; if (!(x)) { std::printf("FAIL %d: %s\n", __LINE__, #x); return 1; } } while (false)

int main()
{
    ps2_host_enter::Latch enter;
    CHECK(!enter.forGame(false, false));
    CHECK(enter.forGame(true, false)); // plain Enter remains Start
    CHECK(!enter.forGame(false, false));
    CHECK(!enter.forGame(true, true)); // Alt+Enter is consumed
    CHECK(!enter.forGame(true, false)); // Alt released first
    CHECK(!enter.forGame(true, false)); // held/repeated Enter stays consumed
    CHECK(!enter.forGame(false, false));
    CHECK(enter.forGame(true, false)); // next fresh Enter works
    CHECK(!enter.forGame(true, true)); // Alt pressed while Enter is held
    CHECK(!enter.forGame(false, true)); // Enter released first
    CHECK(!enter.forGame(true, true)); // repeated chord
    CHECK(!enter.forGame(false, false));
    CHECK(enter.forGame(true, false));

    using Order = ps2_host_pad_order::Order<12>;
    Order pads;
    pads.observe((1u << 1) | (1u << 3) | (1u << 4) | (1u << 8));
    CHECK(pads.at(0) == 1); CHECK(pads.at(1) == 3);
    CHECK(pads.at(2) == 4); CHECK(pads.at(3) == 8); // fresh backend order
    pads.observe(1u << 3); // P1 disconnects; P2 never moves
    CHECK(pads.at(0) == 1); CHECK(pads.at(1) == 3);
    pads.observe((1u << 0) | (1u << 3)); // a new lower-numbered pad arrives
    CHECK(pads.at(0) == 1); CHECK(pads.at(1) == 3); CHECK(pads.at(4) == 0);
    pads.observe((1u << 1) | (1u << 3)); // original P1 returns
    CHECK(pads.at(0) == 1); CHECK(pads.at(1) == 3);
    CHECK(pads.at(0, 1u << 1) == 3); // explicit pin omitted from auto pool
    CHECK(pads.at(1, 1u << 1) == 4);
    CHECK(pads.at(-1) == -1); CHECK(pads.at(12) == -1);
    for (unsigned mask = 0; mask < (1u << 12); ++mask)
    {
        pads.observe(mask);
        CHECK(pads.at(0) == 1); CHECK(pads.at(1) == 3);
    }
    Order fresh;
    fresh.observe(1u << 3); // a fresh process has no stale reservations
    CHECK(fresh.at(0) == 3); CHECK(fresh.at(1) == -1);
    Order sony;
    sony.observe((1u << 8) | (1u << 9)); // two GLFW pads before direct discovery
    sony.alias(8, 4); // same first pad is now read directly
    sony.observe((1u << 4) | (1u << 9));
    CHECK(sony.at(0) == 4); CHECK(sony.at(1) == 9); CHECK(sony.at(2) == -1);
    sony.observe(1u << 9); // first pad absent; second cannot take its port
    CHECK(sony.at(0) == 4); CHECK(sony.at(1) == 9);
    sony.alias(8, 4); sony.observe((1u << 4) | (1u << 9));
    CHECK(sony.at(0) == 4); CHECK(sony.at(1) == 9);
    Order overlap;
    overlap.observe((1u << 4) | (1u << 8) | (1u << 9));
    overlap.alias(8, 4); // collapse an already observed duplicate
    CHECK(overlap.at(0) == 4); CHECK(overlap.at(1) == 9); CHECK(overlap.at(2) == -1);
    std::printf("all passed: %d checks\n", checks);
    return 0;
}
