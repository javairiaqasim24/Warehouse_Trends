@echo off
REM Stops all containers. Data is kept in the "pgdata" Docker volume.
cd /d "%~dp0"
docker compose down
