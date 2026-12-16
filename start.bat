@echo off
rem SCRAPSCRAP level editor for Windows: double-click to start it. The first run sets up Python packages in .venv,
rem and a start after an update of the editor installs what its requirements.txt adds.
rem Arguments are passed to editor\server.py (for example: start.bat --port 8766).
setlocal
title SCRAPSCRAP level editor
cd /d "%~dp0"

rem Python 3.12 or later: the py launcher first, then python (the Microsoft Store stub fails this check).
set "PY="
py -3 -c "import sys; sys.exit(sys.version_info < (3, 12))" >NUL 2>&1 && set "PY=py -3"
if not defined PY python -c "import sys; sys.exit(sys.version_info < (3, 12))" >NUL 2>&1 && set "PY=python"
if defined PY goto havepython
echo Python 3.12 or later was not found.
echo Install Python 3.13 from https://www.python.org/downloads/ and in the installer tick
echo "Add python.exe to PATH". Then double-click start.bat again.
pause
exit /b 1

:havepython
if not exist ".venv\Scripts\python.exe" goto setup
rem After an update of the editor: the packages requirements.txt now lists (.venv keeps a copy of the one installed).
.venv\Scripts\python.exe -c "import sys; sys.exit(open('requirements.txt', 'rb').read() != open(r'.venv\requirements.txt', 'rb').read())" >NUL 2>&1 && goto run
echo Updating the Python packages for this version of the editor...
.venv\Scripts\python.exe -m pip install --disable-pip-version-check -r requirements.txt && copy /y requirements.txt .venv\requirements.txt >NUL && goto run
echo.
echo Updating the packages failed, see the message above. The editor starts with the packages it has, and
echo start.bat tries again next time. Check your internet connection.
echo.
goto run

:setup
echo Setting up (first run only, takes a minute or two)...
%PY% -m venv .venv || goto setupfailed
.venv\Scripts\python.exe -m pip install --disable-pip-version-check -r requirements.txt || goto setupfailed
copy /y requirements.txt .venv\requirements.txt >NUL
goto run

:setupfailed
echo.
echo Setting up failed, see the message above. Check your internet connection and run start.bat again.
if exist .venv rmdir /s /q .venv
pause
exit /b 1

:run
rem The editor's port: --port in the arguments, else the port in editor\config.json, else 8765.
set "PORT=8765"
for /f %%p in ('.venv\Scripts\python.exe -c "import json; print(int(json.load(open(r'editor\config.json')).get('port', 8765)))" 2^>NUL') do set "PORT=%%p"
:args
if "%~1"=="" goto argsdone
if /i "%~1"=="--port" set "PORT=%~2"
shift
goto args
:argsdone
set "URL=http://127.0.0.1:%PORT%/"
echo.
echo Starting the editor at %URL%, your browser opens it when it is ready.
echo To stop the editor, close this window or press Ctrl+C.
echo.
rem Open the browser once the port answers (waits up to 2 minutes, in the background).
start "" /b .venv\Scripts\python.exe -c "import socket, time, webbrowser; up = lambda: socket.socket().connect_ex(('127.0.0.1', %PORT%)) == 0; any(up() or time.sleep(1) for _ in range(120)) and webbrowser.open('%URL%')" >NUL 2>&1
.venv\Scripts\python.exe editor\server.py --no-browser %*
if not errorlevel 1 exit /b 0
echo.
echo The editor stopped with an error, see the message above.
pause
exit /b 1
