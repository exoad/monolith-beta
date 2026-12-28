@echo off
rem Hands over to `setup`, which is shared with macOS, with the first Python that is new enough. A .cmd file needs no change of the execution policy.
setlocal
set args=%*
set code=
call :try py -3
if not defined code call :try python
if not defined code call :try python3
if defined code exit /b %code%
echo Monolith needs Python 3.11 or newer. Get it from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
echo Then open a new window and run setup.cmd again.
if defined args echo {"ok": false, "error": "python"}
exit /b 3

:try
where %1 >nul 2>nul || exit /b
%* -X utf8 "%~dp0setup" %args%
rem 88: it is too old, 103: py found none, 9009: only the sign to the Store is there
if %errorlevel% neq 88 if %errorlevel% neq 103 if %errorlevel% neq 9009 set code=%errorlevel%
exit /b
