@echo off
rem SaeimaRead launcher: runs the web app in Docker and opens http://localhost:8731
rem   launch.cmd            start; this window stays open with the app's log while it runs
rem   launch.cmd --update   fetch new sittings for every term and rebuild the database, then start
rem   launch.cmd --back     go back to the database from before the last update (once more: forward again), then start
rem   launch.cmd --stop     stop the app
rem Close the window, or press Ctrl+C in it, to stop the app.
setlocal
cd /d "%~dp0"
set "URL=http://localhost:8731"
if "%~1"=="--open-when-ready" goto open_when_ready

title SaeimaRead
where docker >nul 2>nul || (echo Docker is not installed or not on PATH: https://docs.docker.com/get-docker/ & pause & exit /b 1)
docker info >nul 2>nul || (echo Docker is not running. Start Docker Desktop and try again. & pause & exit /b 1)

if /i "%~1"=="--stop" (docker compose down & exit /b)
if /i "%~1"=="--update" goto update
if /i "%~1"=="--back" goto back
if exist "data\saeima.db" goto start
echo No database yet: downloading and processing the Saeima sittings.
echo The first run takes about an hour; later updates only fetch new sittings.

:update
docker compose build || (pause & exit /b 1)
docker compose run --rm update || (pause & exit /b 1)
goto start

:back
docker compose build || (pause & exit /b 1)
docker compose run --rm update python -m saeimaread.db --back || (pause & exit /b 1)

:start
docker compose build web || (pause & exit /b 1)
rem stop the app if this window is closed instead of Ctrl+C
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\stop-when-closed.ps1"
rem "Ask Claude" runs Claude Code on this computer (your Claude plan); this bridge serves it while the window is open
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\claude-bridge.ps1"
rem open the browser once the app answers, while this window follows the container
start "" /b cmd /c call "%~f0" --open-when-ready
echo.
echo SaeimaRead runs while this window is open. Close it, or press Ctrl+C, to stop it.
echo.
docker compose up web
docker compose stop web >nul 2>nul
echo.
echo SaeimaRead has stopped.
pause
exit /b

:open_when_ready
for /l %%i in (1,1,90) do (
  curl -s -o nul -f "%URL%/api/meta" && goto ready
  ping -n 2 127.0.0.1 >nul
)
echo The app did not answer within 90 seconds; see the log above.
exit /b 1
:ready
echo.
echo   SaeimaRead is running at %URL%
echo.
start "" "%URL%"
exit /b 0
