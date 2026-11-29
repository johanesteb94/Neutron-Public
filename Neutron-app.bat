@echo off
chcp 65001 >nul
title NEUTRON - app de escritorio
cd /d "%~dp0"

REM Que se abre: el codigo (lo ultimo) o el .exe empaquetado (una FOTO del codigo).
REM
REM Antes se abria app\Neutron.exe en cuanto existia, y ese .exe es una FOTO del codigo: los
REM arreglos posteriores no llegan a la app (paso el 2026-10-28). La regla de ahora:
REM   - sin .venv y con app\Neutron.exe: se abre el .exe (carpeta repartida en otra maquina).
REM   - con .venv, app\Neutron.exe y app\version.txt igual al commit corto actual: se abre el .exe.
REM   - cualquier otro caso (version distinta, sin version.txt o git que falla): se corre el codigo.
if exist ".venv\Scripts\python.exe" goto :con_venv
if exist "app\Neutron.exe" (
  echo   Abriendo la app empaquetada: app\Neutron.exe
  start "" "app\Neutron.exe"
  exit /b 0
)
goto :codigo

:con_venv
REM Con .venv, el .exe solo si coincide con el commit actual (para no abrir un .exe viejo).
if not exist "app\Neutron.exe" goto :codigo
set "commit="
for /f "delims=" %%c in ('git rev-parse --short HEAD 2^>nul') do set "commit=%%c"
if not defined commit goto :codigo
if not exist "app\version.txt" goto :codigo
set /p guardado=<"app\version.txt"
if not "%commit%"=="%guardado%" goto :codigo
echo   Abriendo la app empaquetada: app\Neutron.exe
start "" "app\Neutron.exe"
exit /b 0

:codigo
REM Igual que Neutron.bat, pero el panel se abre en una ventana nativa (pywebview)
REM en vez de en el navegador. Si la ventana no esta disponible, cae al navegador.

REM Un solo paso para todo: setup.ps1 revisa y repara lo que falte (entorno de
REM Python, OpenCode, sandbox, conexion con Claude Code), tambien si la carpeta
REM llego en una USB desde otro equipo.
REM Encuentro entre equipos (puente\encuentro.py): si esta el disco, primero trae lo del otro equipo,
REM asi setup.ps1 instala de una vez las dependencias que hayan llegado. Al cerrar deja lo de este.
if exist ".venv\Scripts\python.exe" ".venv\Scripts\python.exe" -m puente.encuentro --al-arrancar

echo.
echo   Revisando el equipo...
powershell -NoProfile -ExecutionPolicy Bypass -File "scripts\setup.ps1" -Silencioso
if errorlevel 1 (
  echo.
  echo   No se pudo preparar el entorno. Mira el mensaje de arriba.
  pause
  exit /b 1
)

".venv\Scripts\python.exe" -m puente.escritorio

".venv\Scripts\python.exe" -m puente.encuentro --al-arrancar
echo.
echo   NEUTRON se apago.
pause
