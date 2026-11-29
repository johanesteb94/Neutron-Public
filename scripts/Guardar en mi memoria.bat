@echo off
chcp 65001 >nul
setlocal
rem Guarda «Neutron para llevar» (instalador + código de Neutron) en tu memoria USB.
rem Primero pone al día la carpeta con la versión más reciente; luego la copia a la memoria.
rem Uso: doble clic (pregunta la letra) o  "Guardar en mi memoria.bat" E   (o una carpeta, para probar).
set "AQUI=%~dp0"
set "PS1=%AQUI%..\Orquestador Ia\scripts\armar_usb.ps1"
echo.
echo   Neutron: guardar una copia en tu memoria USB
echo   =============================================
if exist "%PS1%" (
  echo   Poniendo al dia la copia con lo mas reciente...
  "%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%PS1%" -Destino "%AQUI:~0,-1%"
  if errorlevel 1 ( echo   No se pudo poner al dia: se copia la ultima que hay. )
)
if not exist "%AQUI%Neutron para llevar\" ( echo   No encuentro la carpeta «Neutron para llevar». & pause & exit /b 1 )

set "DEST=%~1"
if "%DEST%"=="" set /p "DEST=  Letra de tu memoria USB (por ejemplo E): "
if "%DEST%"=="" ( echo   No escribiste nada. & pause & exit /b 1 )
rem Una letra sola (E o E:) se vuelve E:\ ; una ruta completa se usa tal cual.
if "%DEST:~1%"=="" set "DEST=%DEST%:\"
if "%DEST:~1%"==":" set "DEST=%DEST%\"
if /i "%DEST:~0,2%"=="C:" ( echo   C: es el disco del sistema, no tu memoria. & pause & exit /b 1 )
if not exist "%DEST%" ( echo   No encuentro %DEST% : conecta la memoria y vuelve a intentarlo. & pause & exit /b 1 )

echo   Copiando a %DEST%Neutron para llevar ...
robocopy "%AQUI%Neutron para llevar" "%DEST%Neutron para llevar" /MIR /R:1 /W:1 /NFL /NDL /NJH /NJS /NP >nul
if errorlevel 8 ( echo   La copia fallo: revisa que la memoria tenga espacio. & pause & exit /b 1 )
echo.
echo   Listo. En tu memoria quedo «Neutron para llevar»:
type "%DEST%Neutron para llevar\VERSION.txt"
echo.
if "%~1"=="" pause
exit /b 0
