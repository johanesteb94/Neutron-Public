@echo off
chcp 65001 >nul
title NEUTRON - poner al dia este equipo
REM Para una copia de Neutron que todavia no sabe encontrarse (no trae puente\encuentro.py):
REM le trae el codigo desde este disco con git (se fusiona, no se copia encima) y luego sincroniza todo.

set "AQUI=%~dp0"
set "BARE=%AQUI%repos\orquestador.git"
set "SEGURO=%BARE:\=/%"
set "NEUTRON="
if exist "%AQUI%carpetas.txt" (
  for /f "usebackq tokens=1,* delims==" %%a in ("%AQUI%carpetas.txt") do if /i "%%a"=="%COMPUTERNAME%" set "NEUTRON=%%b"
)
if not defined NEUTRON if exist "%~d0\Orquestador\Orquestador Ia\.git" set "NEUTRON=%~d0\Orquestador\Orquestador Ia"
if not defined NEUTRON set /p "NEUTRON=  Carpeta de Neutron en este equipo (por ejemplo D:\Neutron): "
if not exist "%NEUTRON%\.git" (
  echo.
  echo   No encuentro Neutron en "%NEUTRON%".
  pause
  exit /b 1
)
cd /d "%NEUTRON%"
echo.
echo   Neutron en %NEUTRON%

if exist "puente\encuentro.py" if exist ".venv\Scripts\python.exe" goto :sincronizar

echo   Esta copia aun no sabe encontrarse: le traigo el codigo primero.
REM TABLERO.md se regenera solo: su version de aqui no debe frenar la fusion.
git checkout -- TABLERO.md >nul 2>&1
git -c "safe.directory=%SEGURO%" pull --no-rebase --no-edit "%BARE%" main
if errorlevel 1 (
  echo.
  echo   No se pudo traer el codigo: mira el mensaje de arriba. Nada se piso.
  echo   Si hay cambios sin commit, haz commit ^(o pidele a Claude^) y vuelve a abrir esto.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo.
  echo   Codigo al dia. Abre Neutron-app.bat: prepara el entorno y termina de sincronizar.
  pause
  exit /b 0
)

:sincronizar
".venv\Scripts\python.exe" -m puente.encuentro
echo.
echo   Listo. Si llegaron herramientas nuevas, abre Neutron de nuevo para usarlas.
pause
