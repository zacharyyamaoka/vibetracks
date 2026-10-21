@echo off
rem Vibe Tracks, one line on Windows, the same in cmd.exe and in PowerShell 5.1 (PEP 0011 section 8):
rem
rem   cmd /c "cd /d %USERPROFILE% && curl.exe -fsSLo vt-install.cmd https://vibetracks.dev/install.cmd && vt-install.cmd"
rem
rem WHY cd /d and not a quoted path: PowerShell 5.1 mangles nested quotes, and a profile path may contain a space.
rem WHY no PowerShell in here: a batch file is not a script that AllSigned checks. uv comes as its standalone zip,
rem unpacked with Windows' own curl.exe and tar.exe (Windows 10 1803 and later).
rem Everything lands under %USERPROFILE%\.vibetracks, never AppData: uv, the tools, the Python uv installs, its cache.
rem It runs `vibetracks install` (which refuses inside a packaged app's process, such as Claude Desktop's terminal),
rem puts the tool folder on your PATH, and deletes itself at the end. Run the line again to upgrade.
rem
rem   VT_INSTALL_FROM    what to install: a PyPI name (default vibetracks), a wheel, a checkout or a git URL
rem   VT_NO_MODIFY_PATH  1: leave your PATH alone
rem Arguments go to `vibetracks install`, for example: vt-install.cmd --no-service

setlocal EnableExtensions DisableDelayedExpansion
set "VT_DIR=%USERPROFILE%\.vibetracks"
set "UV_TOOL_DIR=%VT_DIR%\tools"
set "UV_TOOL_BIN_DIR=%VT_DIR%\bin"
set "UV_PYTHON_INSTALL_DIR=%VT_DIR%\python"
set "UV_CACHE_DIR=%VT_DIR%\cache"
if not defined VT_INSTALL_FROM set "VT_INSTALL_FROM=vibetracks"
set "RC=0"

set "UV=%VT_DIR%\uv\uv.exe"
if exist "%UV%" goto :have_uv
set "UV="
for %%U in (uv.exe) do set "UV=%%~$PATH:U"
if defined UV goto :have_uv
set "UV=%VT_DIR%\uv\uv.exe"
set "ARCH=x86_64"
if /i "%PROCESSOR_ARCHITECTURE%"=="ARM64" set "ARCH=aarch64"
if /i "%PROCESSOR_ARCHITEW6432%"=="ARM64" set "ARCH=aarch64"
echo vibetracks: fetching uv for %ARCH% into %VT_DIR%\uv
if not exist "%VT_DIR%\uv" mkdir "%VT_DIR%\uv" || goto :failed
curl.exe -fsSLo "%VT_DIR%\uv\uv.zip" "https://github.com/astral-sh/uv/releases/latest/download/uv-%ARCH%-pc-windows-msvc.zip" || goto :failed
tar.exe -xf "%VT_DIR%\uv\uv.zip" -C "%VT_DIR%\uv" || goto :failed
del "%VT_DIR%\uv\uv.zip"
if not exist "%UV%" goto :failed

:have_uv
echo vibetracks: uv is %UV%; installing %VT_INSTALL_FROM%
"%UV%" tool run --from "%VT_INSTALL_FROM%" vibetracks install --from "%VT_INSTALL_FROM%" %* || goto :failed
if "%VT_NO_MODIFY_PATH%"=="1" goto :done
"%UV%" tool update-shell || echo vibetracks: put %UV_TOOL_BIN_DIR% on your PATH yourself
:done
echo vibetracks: open a new terminal, then run: vt serve
goto :cleanup

:failed
set "RC=%ERRORLEVEL%"
if "%RC%"=="0" set "RC=1"
echo vibetracks: the install stopped (exit %RC%); the lines above say why
:cleanup
rem WHY this idiom: a batch file can't delete itself while cmd is still reading it. "(goto)" ends the batch first,
rem then del and the exit code run from the line cmd has already read (%RC% and %~f0 were expanded when it was read).
(goto) 2>nul & del "%~f0" & cmd /c exit %RC%
