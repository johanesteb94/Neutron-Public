@echo off
chcp 65001 >nul
title NEUTRON - sincronizar con el otro equipo
cd /d "%~dp0"
REM Trae lo del otro equipo y deja lo de este en el disco del encuentro (puente\encuentro.py).
REM La primera vez, con la letra del disco: Sincronizar.bat --crear E
if not exist ".venv\Scripts\python.exe" (
  echo   Primero abre Neutron-app.bat una vez: prepara el entorno de este equipo.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m puente.encuentro %*
echo.
pause
