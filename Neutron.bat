@echo off
chcp 65001 >nul
title NEUTRON - orquestador multiagente
cd /d "%~dp0"

REM Un solo paso para todo: setup.ps1 revisa y repara lo que falte (entorno de
REM Python, OpenCode, sandbox, conexion con Claude Code), tambien si la carpeta
REM llego en una USB desde otro equipo. Si todo esta bien tarda unos segundos y
REM solo muestra lo que arregla o lo que falta.
echo.
echo   Revisando el equipo...
powershell -NoProfile -ExecutionPolicy Bypass -File "scripts\setup.ps1" -Silencioso
if errorlevel 1 (
  echo.
  echo   No se pudo preparar el entorno. Mira el mensaje de arriba.
  pause
  exit /b 1
)

".venv\Scripts\python.exe" -m puente.arranque

echo.
echo   NEUTRON se apago.
pause
