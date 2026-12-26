// Real posted-key and mapped-key functions, with an inert window handle.
#include PS2_LATENCY_SOURCE
#pragma comment(lib, "user32.lib")
namespace ps2_perf_stats
{
    bool enabled() noexcept { return false; }
    void noteDisplayCopy(uint64_t, uint32_t, double) noexcept {}
    void notePresentQpc(uint64_t, uint64_t, uint64_t, uint64_t, uint64_t) noexcept {}
}
#define CHECK(x) do { if (!(x)) { std::printf("FAIL %d: %s\n", __LINE__, #x); return 1; } } while (false)
int main(int argc, char **)
{
    _putenv_s("TEKKEN4_INPUT_LEGACY", "0");
    _putenv_s("TEKKEN4_INPUT_LAG", "0");
    const bool before = argc > 1;
    const HWND inert = reinterpret_cast<HWND>(static_cast<uintptr_t>(1));
    g_hwnd.store(1);
    uint16_t mask = 0;
    const uint16_t vk = VK_RETURN, bit = kSquare;
    wndProc(inert, WM_SYSKEYDOWN, VK_RETURN, static_cast<LPARAM>(1) << 29);
    CHECK(ps2_input_latency::sampleKeyboard(mask)); CHECK(((mask & kStart) != 0) == before);
    CHECK(ps2_input_latency::sampleKeys(&vk, &bit, 1, mask)); CHECK(((mask & kSquare) != 0) == before);
    wndProc(inert, WM_KEYDOWN, VK_RETURN, static_cast<LPARAM>(1) << 30); // Alt released first
    CHECK(ps2_input_latency::sampleKeyboard(mask)); CHECK(((mask & kStart) != 0) == before);
    wndProc(inert, WM_KEYUP, VK_RETURN, 0);
    CHECK(ps2_input_latency::sampleKeyboard(mask)); CHECK((mask & kStart) == 0);
    wndProc(inert, WM_KEYDOWN, VK_RETURN, 0); // fresh Enter alone still works
    CHECK(ps2_input_latency::sampleKeyboard(mask)); CHECK((mask & kStart) != 0);
    CHECK(ps2_input_latency::sampleKeys(&vk, &bit, 1, mask)); CHECK((mask & kSquare) != 0);
    wndProc(inert, WM_KEYUP, VK_RETURN, 0);
    std::printf("all passed: Alt+Enter Start leak %s, mapped-key leak %s, plain Enter preserved\n",
                before ? "observed before" : "absent after", before ? "observed before" : "absent after");
    return 0;
}
