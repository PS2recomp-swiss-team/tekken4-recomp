// Include the real host implementation to exercise public reads and worker joins
// with deterministic backend slots. The runner supplies PS2_HOST_PAD_SOURCE.
#include PS2_HOST_PAD_SOURCE
#include <chrono>
#pragma comment(lib, "user32.lib")

namespace ps2_runahead { bool speculative() noexcept { return false; } }
namespace ps2_input_latency { void openTestPress(uint32_t, uint16_t) {} }

static unsigned connected = 3;
static DWORD WINAPI getTestState(DWORD slot, XINPUT_STATE *state)
{
    if (slot >= 4 || !(connected & (1u << slot)))
        return ERROR_DEVICE_NOT_CONNECTED;
    *state = XINPUT_STATE{};
    state->Gamepad.wButtons = slot == 0 ? XINPUT_GAMEPAD_A : slot == 1 ? XINPUT_GAMEPAD_B : XINPUT_GAMEPAD_X;
    return ERROR_SUCCESS;
}

#define CHECK(x) do { if (!(x)) { std::printf("FAIL %d: %s\n", __LINE__, #x); return 1; } } while (false)
int main(int argc, char **)
{
    _putenv_s("TEKKEN4_PAD_TEST", "start=3600,count=1");
    _putenv_s("TEKKEN4_PAD_HID", "0");
    _putenv_s("TEKKEN4_CONTROLS", "absent-review-controls.ini");
    ensureInit();
    CHECK(g_pollWorker.joinable()); CHECK(g_testWorker.joinable());
    if (argc > 1)
        std::quick_exit(0); // run the registered real cleanup, not static destruction
    const auto before = std::chrono::steady_clock::now();
    stopWorkers();
    const double ms = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - before).count();
    CHECK(!g_pollWorker.joinable()); CHECK(!g_testWorker.joinable()); CHECK(!g_hidScanWorker.joinable());
    CHECK(g_stopEvent == nullptr); CHECK(ms < 1000.0); // a one-hour test wait is interrupted

    // No workers are left, so supply deterministic backend state to the public API.
    g_getState = getTestState;
    for (int i = 0; i < kXSlots; ++i) g_x[i].connected.store(i < 2);
    ps2_host_pad::State a, b;
    CHECK(ps2_host_pad::read(0, a)); CHECK(a.buttons == kCross);
    CHECK(ps2_host_pad::read(1, b)); CHECK(b.buttons == kCircle);
    connected = 2; g_x[0].connected.store(false);
    CHECK(!ps2_host_pad::read(0, a)); CHECK(!ps2_host_pad::present(0));
    CHECK(ps2_host_pad::read(1, b)); CHECK(b.buttons == kCircle);
    connected = 6; g_x[2].connected.store(true); // another pad cannot replace P1
    CHECK(!ps2_host_pad::read(0, a)); CHECK(ps2_host_pad::read(1, b)); CHECK(b.buttons == kCircle);
    connected = 7; g_x[0].connected.store(true);
    CHECK(ps2_host_pad::read(0, a)); CHECK(a.buttons == kCross);
    CHECK(ps2_host_pad::read(1, b)); CHECK(b.buttons == kCircle);
    pb::Config cfg;
    cfg.p[0].xslot = 1;
    CHECK(resolvePlayer(cfg, 0).slot == 1); CHECK(resolvePlayer(cfg, 1).slot == 0);

    // A Sony pad may first be seen by GLFW, before HID's first input report.
    // Backend discovery must preserve the port, with a second generic pad present.
    g_order = ps2_host_pad_order::Order<kXSlots + kRaylibPads>{};
    for (int i = 0; i < kXSlots; ++i) g_x[i].connected.store(false);
    g_r[0].present = true; g_r[0].st.buttons = kSquare;
    std::snprintf(g_r[0].name, sizeof(g_r[0].name), "Wireless Controller");
    g_r[1].present = true; g_r[1].st.buttons = kCircle;
    std::snprintf(g_r[1].name, sizeof(g_r[1].name), "Generic gamepad");
    CHECK(ps2_host_pad::read(0, a)); CHECK(a.buttons == kSquare);
    CHECK(ps2_host_pad::read(1, b)); CHECK(b.buttons == kCircle);
    g_hid[0].used.store(true); // device opened, first report still pending
    CHECK(ps2_host_pad::read(0, a)); CHECK(a.buttons == kSquare);
    CHECK(ps2_host_pad::read(1, b)); CHECK(b.buttons == kCircle);
    g_hid[0].active = true; g_hid[0].cur.buttons = XINPUT_GAMEPAD_A;
    g_hidActive.store(1); g_x[4].connected.store(true);
    CHECK(ps2_host_pad::read(0, a)); CHECK(a.buttons == kCross);
    CHECK(ps2_host_pad::read(1, b)); CHECK(b.buttons == kCircle);
    g_r[0].present = false; // GLFW duplicate disappears
    CHECK(ps2_host_pad::read(0, a)); CHECK(a.buttons == kCross);
    CHECK(ps2_host_pad::read(1, b)); CHECK(b.buttons == kCircle);
    g_x[4].connected.store(false); g_hid[0].active = false; // Sony unplugged; P2 stays P2
    g_hid[0].dead.store(true); g_r[0].present = true; // stale/reused GLFW slot must not take over P1
    CHECK(!ps2_host_pad::present(0)); CHECK(!ps2_host_pad::read(0, a));
    CHECK(ps2_host_pad::read(1, b)); CHECK(b.buttons == kCircle);
    g_x[4].connected.store(true); g_hid[0].active = true; g_hid[0].dead.store(false); // same HID backend returns
    CHECK(ps2_host_pad::read(0, a)); CHECK(a.buttons == kCross);
    CHECK(ps2_host_pad::read(1, b)); CHECK(b.buttons == kCircle);
    std::printf("all passed: public hot-plug reads, pins, worker shutdown %.3f ms\n", ms);
    return 0;
}
