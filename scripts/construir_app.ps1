<#
Arma Neutron empaquetado: Neutron.exe (la app) y neutron-mcp.exe (el MCP para Claude Code y
OpenCode), sobre la misma base _neutron\. No necesita .venv para correr: al cambiar de equipo no hay
entorno que reparar.

  powershell -ExecutionPolicy Bypass -File scripts\construir_app.ps1            para tu uso diario: app\
  powershell -ExecutionPolicy Bypass -File scripts\construir_app.ps1 -Repartir  para otros: dist\Neutron

- Uso diario: queda en app\ dentro de esta carpeta y usa TUS datos, proyectos y memorias (los de esta
  carpeta). Neutron-app.bat lo abre solo; al abrirlo, Claude Code y OpenCode pasan a usar su MCP.
  Si ya había un app\, se aparta (aunque esté abierto) y se borra cuando nada lo use.
- Repartir: dist\Neutron con config, plantillas y skill al lado, y un proyectos.yaml de ejemplo, sin
  nada tuyo. Se copia la carpeta entera; el .exe solo no funciona.

PyInstaller es herramienta de construcción: no va en requirements.txt. Si falta, se instala aquí.
#>
param([switch]$Repartir)

$ErrorActionPreference = "Stop"
$raiz = Split-Path $PSScriptRoot -Parent
Set-Location $raiz
$py = ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { throw "Falta el entorno para construir: corre Neutron.bat una vez." }

# En PowerShell 5.1, con "Stop", lo que un .exe escribe en stderr corta el script aunque se redirija.
$ErrorActionPreference = "Continue"
& $py -c "import PyInstaller.building.build_main" *> $null
$hayPyInstaller = ($LASTEXITCODE -eq 0)
$ErrorActionPreference = "Stop"
if (-not $hayPyInstaller) {
    Write-Host "  Instalando PyInstaller (solo para construir)..."
    if (Get-Command uv -ErrorAction SilentlyContinue) { uv pip install -q -p .venv --reinstall pyinstaller altgraph }
    else { & $py -m pip install -q pyinstaller }
}

Write-Host "  Armando el panel y empaquetando (unos minutos)..."
& $py scripts\armar_panel.py | Out-Null
$ErrorActionPreference = "Continue"   # PyInstaller escribe su avance en stderr
& $py -m PyInstaller --noconfirm --clean --log-level WARN scripts\neutron.spec
$codigo = $LASTEXITCODE
$ErrorActionPreference = "Stop"
if ($codigo -ne 0) { throw "PyInstaller falló: mira el mensaje de arriba." }
$dist = Join-Path $raiz "dist\Neutron"

function Probar($carpeta) {
    # Sin consola: el resultado es el código de salida. Se prueba donde va a vivir, con su config.
    $p = Start-Process -FilePath (Join-Path $carpeta "Neutron.exe") -ArgumentList "--probar" -Wait -PassThru -WindowStyle Hidden
    return ($p.ExitCode -eq 0)
}

if ($Repartir) {
    # opencode: su opencode.json (proveedores por el broker). Sin él, el .exe instalado no arrancaba (2026-11-07).
    foreach ($cosa in "config", "opencode", "plantillas", "skill", ".env.ejemplo", "LICENSE") {
        if ($cosa -eq ".env.ejemplo" -and -not (Test-Path (Join-Path $raiz $cosa))) { continue }  # la copia pública no lo trae
        Copy-Item (Join-Path $raiz $cosa) $dist -Recurse -Force
    }
    # El proyectos.yaml del dueño no se copia: llevaría sus rutas y su privacidad.
    Set-Content (Join-Path $dist "proyectos.yaml") -Encoding utf8 -Value @"
# Proyectos que conoce Neutron. Agrega los tuyos desde el panel (Proyectos) o pídele a
# Claude: «registra mi proyecto D:\MiProyecto en Neutron».
# privacidad: solo_local  -> nada de su contenido sale a la nube (APIs ni IAs web)
#             permite_nube
orquestador:
  ruta: .
  privacidad: permite_nube
"@
    if (-not (Probar $dist)) { throw "La prueba del panel empaquetado falló: mira dist\Neutron\datos\app.log." }
    Write-Host ""
    Write-Host "  Prueba del panel: OK. Listo para repartir: dist\Neutron (copia la carpeta entera)."
    exit 0
}

# Uso diario: dist\Neutron pasa a app\. Renombrar funciona aunque el app\ viejo esté abierto.
$app = Join-Path $raiz "app"
$viejo = $null
if (Test-Path $app) {
    $viejo = "app-viejo-" + (Get-Date -Format "yyyyMMdd-HHmmss")
    Rename-Item $app $viejo
}
Move-Item $dist $app
# Anoto el commit con el que se empaquetó: Neutron-app.bat lo usa para no abrir un .exe viejo.
$commit = $null
if (Get-Command git -ErrorAction SilentlyContinue) {
    $ErrorActionPreference = "Continue"
    $commit = & git rev-parse --short HEAD 2>$null
    $codigoGit = $LASTEXITCODE
    $ErrorActionPreference = "Stop"
    if ($codigoGit -ne 0) { $commit = $null }
}
if ($commit) {
    [System.IO.File]::WriteAllText((Join-Path $app "version.txt"), (("$commit").Trim() + "`n"))
} else {
    Write-Host "  Aviso: no se pudo leer el commit (git); no se escribe app\version.txt."
}
if (-not (Probar $app)) {  # no dejar un .exe roto en lugar del que servía
    Remove-Item $app -Recurse -Force
    if ($viejo) { Rename-Item (Join-Path $raiz $viejo) "app" }
    throw "La prueba del panel empaquetado falló (mira datos\app.log): se dejó el app\ anterior."
}
Write-Host "  Prueba del panel: OK"
Get-ChildItem $raiz -Directory -Filter "app-viejo-*" |
    ForEach-Object { try { Remove-Item $_.FullName -Recurse -Force -ErrorAction Stop } catch { } }
Write-Host ""
Write-Host "  Listo: app\Neutron.exe (Neutron-app.bat lo abre). Al abrirlo, Claude Code y OpenCode"
Write-Host "  pasan a usar app\neutron-mcp.exe: en Claude Code, /mcp y reconectar."
