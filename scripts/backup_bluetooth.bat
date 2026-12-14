@echo off
setlocal
set "BASH_EXE="
for /f "delims=" %%i in ('where bash 2^>nul') do if not defined BASH_EXE set "BASH_EXE=%%i"
if not defined BASH_EXE goto NO_BASH
"%BASH_EXE%" "%~dp0backup_bluetooth.sh" %*
exit /b %ERRORLEVEL%
:NO_BASH
echo [ERROR] Git Bash not found in PATH.
echo Install Git for Windows and make sure bash.exe is available in PATH,
echo or run: bash scripts\backup_bluetooth.sh
exit /b 1
