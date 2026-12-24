@echo off
rem Stop the service that start.bat started from this directory. Double-click this file,
rem or run it from any directory. It ends only the process recorded in data\server.pid,
rem never a process chosen by port number or by program name.
rem Every message is printed by service.py, so this file stays plain ASCII and the
rem Chinese text shows correctly whatever code page the cmd window uses.
rem "stop.bat nopause" skips the final key press, for scheduled tasks.
setlocal EnableExtensions
set "SELF=%~nx0"
set "ACTION=stop"
cd /d "%~dp0"

set "PY="
for %%C in ("python" "python3" "py -3") do if not defined PY call :try_python %%C
if not defined PY goto no_python

%PY% service.py %ACTION%
set "RC=%ERRORLEVEL%"
goto finish

:no_python
rem Says in Chinese: Python 3.10 or later was not found, install Python first.
powershell -NoProfile -Command "$t = -join [char[]](0x6CA1,0x6709,0x627E,0x5230); $t += ' Python 3.10 '; $t += -join [char[]](0x6216,0x4EE5,0x4E0A,0x7248,0x672C,0xFF0C,0x8BF7,0x5148,0x5B89,0x88C5); $t += ' Python' + [char]0x3002; [Console]::WriteLine($t)"
echo Python 3.10 or later was not found. Install Python first.
set "RC=1"

:finish
if /i not "%~1"=="nopause" call :pause_if_double_clicked
exit /b %RC%

:try_python
%~1 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if not errorlevel 1 set "PY=%~1"
exit /b 0

:pause_if_double_clicked
rem A double-click runs "cmd /c <this file>", and the window would close before it can be read.
setlocal EnableDelayedExpansion
set "LINE=!CMDCMDLINE!"
if not "!LINE:%SELF%=!"=="!LINE!" pause
endlocal
exit /b 0
