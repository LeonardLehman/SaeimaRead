@echo off
rem SaeimaRead launcher: starts the web app in Docker and opens it at http://localhost:8731
rem   launch.cmd            start (builds the database first if there is none)
rem   launch.cmd --update   download new sittings, rebuild the database, then start
rem   launch.cmd --stop     stop the app
setlocal
cd /d "%~dp0"
set "URL=http://localhost:8731"

where docker >nul 2>nul || (echo Docker is not installed or not on PATH: https://docs.docker.com/get-docker/ & exit /b 1)
docker info >nul 2>nul || (echo Docker is not running. Start Docker Desktop and try again. & exit /b 1)

if /i "%~1"=="--stop" (docker compose down & exit /b)
if /i "%~1"=="--update" goto update
if exist "data\saeima.db" goto start
echo No database yet: downloading and processing the Saeima sittings.
echo The first run takes about an hour; later updates only fetch new sittings.

:update
docker compose build || exit /b 1
docker compose run --rm update || exit /b 1

:start
docker compose up -d --build || exit /b 1
echo Waiting for the app to start...
for /l %%i in (1,1,60) do (
  curl -s -o nul -f "%URL%/api/meta" && goto ready
  ping -n 2 127.0.0.1 >nul
)
echo The app did not answer within a minute. See the logs with: docker compose logs web
exit /b 1

:ready
echo SaeimaRead is running at %URL%  (stop it with: launch.cmd --stop)
start "" "%URL%"
