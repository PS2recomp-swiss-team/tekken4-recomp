@echo off
rem Builds PS2Recomp's host tool ps2_recomp in Release with MSVC + Ninja. The analyzer is a maintainer tool
rem (not in the release source) and stays off.
rem Output: <tree>\out\tools (default tree: the fork clone, TEKKEN4_SRC overrides, see build_runtime.cmd)
setlocal
if exist "%~dp0..\toolchain\toolchain.json" (
  call "%~dp0build_ps2recomp_tools_portable.cmd"
  exit /b
)
for /f "usebackq delims=" %%i in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VSDIR=%%i"
if not defined VSDIR (echo MSVC not found & exit /b 1)
call "%VSDIR%\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
set "PATH=%ProgramFiles%\CMake\bin;%LOCALAPPDATA%\Microsoft\WinGet\Links;%PATH%"
call "%~dp0us_tree.cmd" || exit /b 1
set "SRC=%TEKKEN4_SRC%"
cmake -S "%SRC%" -B "%SRC%\out\tools" -G Ninja -DCMAKE_BUILD_TYPE=Release ^
  -DPS2X_BUILD_RUNTIME=OFF -DPS2X_BUILD_TEST=OFF -DPS2X_BUILD_STUDIO=OFF -DPS2X_BUILD_ANALYZER=OFF || exit /b 1
cmake --build "%SRC%\out\tools" || exit /b 1
