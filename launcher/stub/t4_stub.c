/* Tekken 4 Online. Adapted from T5DR Online, see ../COPIED_FROM_T5DR.txt.
   Wide paths, no console, never fall back to an interpreter on PATH. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>

#define CAP 32768
static wchar_t dir[CAP], py[CAP], script[CAP], plan[CAP], cmd[CAP];

static int fail(void) {
    MessageBoxW(NULL, L"Could not start Tekken 4 Online.\n"
                L"Extract the complete zip to a folder you can write to.",
                L"Tekken 4 Online", MB_ICONERROR);
    return 1;
}

int WINAPI wWinMain(HINSTANCE inst, HINSTANCE prev, PWSTR args, int show) {
    (void)inst; (void)prev; (void)show;
    DWORD n = GetModuleFileNameW(NULL, dir, CAP);
    if (n == 0 || n >= CAP) return fail();
    while (n && dir[n - 1] != L'\\') --n;
    dir[n] = 0;
    if (!n || n + 64 >= CAP) return fail();
    swprintf_s(plan, CAP, L"%ls.t4-update\\plan.json", dir);
    BOOL recover = GetFileAttributesW(plan) != INVALID_FILE_ATTRIBUTES;
    swprintf_s(py, CAP, L"%ls%lspython\\pythonw.exe", dir, recover ? L".t4-update\\" : L"");
    swprintf_s(script, CAP, L"%ls%ls", dir,
               recover ? L".t4-update\\updater.py" : L"launcher\\t4_launcher.pyw");
    if (GetFileAttributesW(script) == INVALID_FILE_ATTRIBUTES) return fail();
    if (_snwprintf_s(cmd, CAP, _TRUNCATE, L"\"%ls\" -I %ls\"%ls\" %ls",
                     py, recover ? L"-B " : L"", script, recover ? L"--recover" : args) < 0)
        return fail();
    STARTUPINFOW si = {0};
    PROCESS_INFORMATION pi;
    si.cb = sizeof si;
    if (!CreateProcessW(py, cmd, NULL, NULL, FALSE, 0, NULL, dir, &si, &pi))
        return fail();
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return 0;
}
